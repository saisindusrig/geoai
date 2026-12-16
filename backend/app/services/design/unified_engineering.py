"""Preliminary checks for the unified generation result."""

import logging

from app.core.generator_capabilities import GeneratorCapability
from app.domain.routing_errors import InvalidDesignBasisError
from app.domain.structure_intent import ValidatedDesignBasis
from app.services.design.bbs_and_clash import check_internal_rebar_clearances
from app.services.design.code_checks import CONCRETE_FCK, REBAR_FY, SEISMIC_ZONE_Z, STEEL_FY
from app.services.design.engineering_platform import JURISDICTION_PROFILES

logger = logging.getLogger(__name__)

# Subsets implemented by the current calculation engine. Jurisdictional
# material grades outside these subsets require a separate material model.
_INDIA_GRADES = {
    "concrete_grade": frozenset(CONCRETE_FCK),
    "rebar_grade": frozenset(grade for grade in REBAR_FY if grade.startswith("Fe")),
    "structural_steel_grade": frozenset(grade for grade in STEEL_FY if grade.startswith("E")),
}
_MATERIALS = {
    "IN": _INDIA_GRADES,
    "US": {"structural_steel_grade": frozenset({"A36", "A992"}), "rebar_grade": frozenset({"Gr60"})},
    "EU": {"structural_steel_grade": frozenset({"S355"})},
    "UK": {"structural_steel_grade": frozenset({"S355"})},
}


def validate_design_basis(basis: ValidatedDesignBasis, capability: GeneratorCapability) -> None:
    grades = _MATERIALS[basis.jurisdiction]
    for family, grade in basis.materials.items():
        supported = grades.get(family, frozenset())
        if grade not in supported:
            raise InvalidDesignBasisError(
                "The specified material grade is unavailable for this jurisdiction in the calculation engine.",
                details={"jurisdiction": basis.jurisdiction, "material": family, "grade": grade,
                         "supported_grades": sorted(supported)},
            )
    if basis.jurisdiction == "IN" and basis.seismic_zone is not None and basis.seismic_zone not in SEISMIC_ZONE_Z:
        raise InvalidDesignBasisError(
            "Select a recognized Indian seismic zone.", details={"allowed_zones": sorted(SEISMIC_ZONE_Z)},
        )
    if basis.materials and capability.geometry_mode == "assembly":
        raise InvalidDesignBasisError(
            "This assembly's material grades are fixed by its component catalogs.",
            details={"capability_id": capability.capability_id},
        )


def _infer_catalog_materials(document: dict) -> dict[str, str]:
    found: dict[str, str] = {}
    for comp in document.get("components") or []:
        if not isinstance(comp, dict):
            continue
        mat = (comp.get("universal") or {}).get("material") or {}
        fam = str(comp.get("material_family") or mat.get("family") or "").lower()
        grade = str(mat.get("grade") or "").strip()
        if not grade:
            continue
        if "concrete" in fam and "concrete_grade" not in found:
            found["concrete_grade"] = grade
        elif ("rebar" in fam or "reinforc" in fam) and "rebar_grade" not in found:
            found["rebar_grade"] = grade
        elif "steel" in fam and "structural_steel_grade" not in found:
            found["structural_steel_grade"] = grade
        elif fam and "primary_catalog_grade" not in found:
            found["primary_catalog_grade"] = grade
    return found


def evaluate_unified_engineering(document, geometry, basis, capability) -> dict:
    from app.services.design.engineering_platform import ProjectEngineeringBrief, evaluate_project_engineering

    profile = JURISDICTION_PROFILES[basis.jurisdiction]
    checks = []

    def record(check_id, status, code=None, *, result=None, warnings=(), missing=()):
        checks.append({"check_id": check_id, "status": status, "applicable_code_and_edition": code,
                       "input_provenance": basis.provenance, "result": result,
                       "warnings": list(warnings), "failure_reasons": list(missing),
                       "required_engineering_review": True})

    record("editable_geometry", "PASS", result={"components": len(document["components"])})
    effective_materials = dict(basis.materials)
    if effective_materials:
        record("material_catalog", "PASS", result={"source": "design_basis", **effective_materials})
    elif capability.geometry_mode == "assembly":
        catalog_mats = _infer_catalog_materials(document)
        if catalog_mats:
            effective_materials = catalog_mats
            record("material_catalog", "PASS", result={"source": "component_catalog", **catalog_mats})
        else:
            record("material_catalog", "BLOCKED_MISSING_INPUT", missing=["Project material grades are required."])
    else:
        record("material_catalog", "BLOCKED_MISSING_INPUT", missing=["Project material grades are required."])

    for field, code in (("soil_bearing_kpa", "geotech_code"), ("wind_speed_ms", "wind_code"), ("seismic_zone", "seismic_code"),
                        ("live_load_kpa", None)):
        value = getattr(basis, field)
        record(f"input.{field}", "PASS" if value is not None else "BLOCKED_MISSING_INPUT",
               profile.get(code), result=value, missing=[] if value is not None else [field])

    components = document["components"]
    if any("rebar" in str(component.get("category") or "").lower() for component in components):
        try:
            clearance = check_internal_rebar_clearances(components)
            record("detailing_clearance", "PASS" if clearance.get("passed") is True else "FAIL",
                   profile["concrete_code"], result=clearance)
        except Exception:
            logger.exception("Unified generation reinforcement clearance evaluation failed")
            record("detailing_clearance", "NOT_RUN_ERROR", profile["concrete_code"],
                   warnings=["Reinforcement clearance could not be calculated."])
    else:
        record("detailing_clearance", "NOT_APPLICABLE", warnings=["No reinforcement elements in the model."])

    missing = [check["check_id"] for check in checks if check["status"] == "BLOCKED_MISSING_INPUT"]
    if missing:
        record("structural_and_discipline_utilization", "BLOCKED_MISSING_INPUT",
               warnings=["The automated checks require complete validated loads, support, and material inputs."],
               missing=missing)
        state = "preliminary"
    else:
        try:
            brief = ProjectEngineeringBrief(
                project_name=f"Unified {capability.structure_form}",
                jurisdiction=basis.jurisdiction,
                soil_bearing_kpa=basis.soil_bearing_kpa,
                wind_speed_ms=basis.wind_speed_ms,
                seismic_zone=basis.seismic_zone,
                concrete_grade=str(effective_materials.get("concrete_grade") or "M35"),
                steel_grade=str(effective_materials.get("structural_steel_grade") or "E350"),
                rebar_grade=str(effective_materials.get("rebar_grade") or "Fe500D"),
                signoff_requested=False,
            )
            platform_res = evaluate_project_engineering(document, brief)
            calcs = list(platform_res.get("calculations") or [])
            failed_calcs = [c.get("discipline") for c in calcs if str(c.get("status") or "").upper() == "FAIL"]
            overall_status = "FAIL" if failed_calcs else ("PASS" if calcs else "NOT_APPLICABLE")
            record(
                "structural_and_discipline_utilization",
                overall_status,
                code=(platform_res.get("jurisdiction") or {}).get("concrete_code") or profile.get("concrete_code"),
                result={
                    "calculations": calcs,
                    "signoff_status": platform_res.get("signoff_status"),
                    "revision_digest": platform_res.get("revision_digest"),
                },
                warnings=[] if overall_status == "PASS" else [f"Review required on: {', '.join(str(x) for x in failed_calcs)}"] if failed_calcs else [],
                missing=[f"Check failed: {d}" for d in failed_calcs],
            )
            state = "evaluated_preliminary"
        except Exception:
            logger.exception("Unified engineering evaluation failed for %s", capability.capability_id)
            record(
                "structural_and_discipline_utilization",
                "NOT_RUN_ERROR",
                profile.get("concrete_code"),
                warnings=["Engineering platform check failed during calculation."],
            )
            state = "preliminary"
    return {"jurisdiction": basis.jurisdiction, "audit_domain": capability.code_audit_domain,
            "state": state, "checks": checks, "requires_professional_signoff": True}
