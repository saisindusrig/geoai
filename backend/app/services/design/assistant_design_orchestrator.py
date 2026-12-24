"""StruvoCivil Assistant Brief-to-Design Orchestrator (Plan 10 §10.2)."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS
from app.domain.routing_errors import AmbiguousStructureIntentError, UnsupportedStructureTypeError
from app.services.design.deliverables_package import build_synchronized_deliverables_package
from app.services.design.engineering_platform import ProjectEngineeringBrief
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)


class AssistantDesignRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    brief_text: str = Field(min_length=2)
    master_registry_id: str | None = None
    jurisdiction: str = "IN"
    soil_bearing_kpa: float | None = None
    wind_speed_ms: float | None = None
    seismic_zone: str | None = None
    floors: int | None = None
    span_m: float | None = None
    length_m: float | None = None
    width_m: float | None = None
    height_m: float | None = None
    foundation_type: str | None = None
    site_context: dict[str, Any] | None = None
    crs: str | None = None
    engineer_name: str | None = None
    engineer_license: str | None = None
    signoff_requested: bool = False
    include_binary_exports: bool = True
    bespoke_plan: dict[str, Any] | None = None
    allow_bespoke: bool = True
    allow_assumed_envelope: bool = False


def _orchestrate_bespoke_plan(
    req: AssistantDesignRequest,
    plan_obj: Any,
) -> dict[str, Any]:
    """Orchestrate a positive-admitted BespokeAssemblyPlan through compose_bespoke_assembly & deliverables."""
    from app.domain.universal_blueprint import BespokeAssemblyPlan
    from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

    plan = plan_obj if isinstance(plan_obj, BespokeAssemblyPlan) else BespokeAssemblyPlan.model_validate(plan_obj)
    comp_res = compose_bespoke_assembly(plan)
    model_doc = dict(comp_res.document or {})
    if req.site_context:
        origin = dict(model_doc.get("origin") or {})
        if req.site_context.get("origin_lat") is not None:
            origin["lat"] = req.site_context["origin_lat"]
        if req.site_context.get("origin_lng") is not None:
            origin["lng"] = req.site_context["origin_lng"]
        if req.site_context.get("ground_elevation_m") is not None:
            origin["elevation_m"] = req.site_context["ground_elevation_m"]
        if req.crs or req.site_context.get("crs"):
            origin["crs"] = req.crs or req.site_context.get("crs")
        model_doc["origin"] = origin

    brief = ProjectEngineeringBrief(
        project_name=f"{plan.title} (Bespoke Assistant)",
        jurisdiction=req.jurisdiction if req.jurisdiction in ("IN", "US", "EU", "UK") else "IN",  # type: ignore[arg-type]
        soil_bearing_kpa=req.soil_bearing_kpa or plan.blueprint.soil_bearing_kpa,
        wind_speed_ms=req.wind_speed_ms or plan.blueprint.wind_speed_m_s,
        seismic_zone=req.seismic_zone,
        engineer_name=req.engineer_name,
        engineer_license=req.engineer_license,
        signoff_requested=req.signoff_requested,
    )
    package = build_synchronized_deliverables_package(
        model_doc,
        brief,
        include_binary_exports=req.include_binary_exports,
    )
    return {
        "workflow": "struvocivil_assistant_orchestration",
        "admission_mode": "bespoke_first_principles",
        "interpretation": {
            "matched_registry_id": "ARCH-custom_parametric",
            "matched_label": plan.title,
            "category_number": 1,
            "category_title": "Bespoke First-Principles Architecture",
            "match_score": 92,
            "admission_mode": "bespoke_first_principles",
            "parsed_params": {
                "floors": req.floors,
                "span_m": req.span_m,
                "length_m": req.length_m,
                "height_m": req.height_m,
            },
        },
        "bespoke_plan": plan.model_dump(mode="json"),
        "zone_decomposition": list(comp_res.zone_decomposition),
        "specialist_review_badges": list(comp_res.specialist_review_badges),
        "shell_fea_summary": comp_res.shell_fea_summary,
        "dynamics_summary": comp_res.dynamics_summary,
        "geotech_summary": comp_res.geotech_summary,
        "mepf_summary": comp_res.mepf_summary,
        "bim_qa_report": comp_res.bim_qa_report,
        "compliance_claim_allowed": comp_res.compliance_claim_allowed,
        "compliance_blockers": list(comp_res.compliance_blockers),
        "readiness_state": comp_res.readiness_state,
        "readiness_blockers": list(comp_res.readiness_blockers),
        "code_coverage": list(comp_res.code_coverage),
        "independent_verification": comp_res.independent_verification,
        "dual_audience_report": comp_res.dual_audience_report,
        "governance": (model_doc.get("metadata") or {}).get("governance"),
        "solver_meta": (model_doc.get("metadata") or {}).get("solver_meta"),
        **package,
    }


def interpret_structure_request(
    brief_text: str,
    master_registry_id: str | None = None,
    *,
    allow_bespoke: bool = False,
    site_context: dict[str, Any] | None = None,
    jurisdiction: str = "IN",
    allow_assumed_envelope: bool = False,
) -> dict[str, Any]:
    """Resolve natural-language structure brief against UnifiedStructureRouter and positive capability admission."""
    from app.domain.structure_intent import StructureGenerationIntent
    from app.services.design.capability_admission import admit_capability
    from app.services.design.unified_router import UnifiedStructureRouter

    cat = build_master_structure_catalog()
    router = UnifiedStructureRouter()
    try:
        resolved_intent, cap = router.resolve_intent(
            StructureGenerationIntent(master_registry_id=master_registry_id, brief="" if master_registry_id else brief_text)
        )
    except AmbiguousStructureIntentError:
        if allow_bespoke and not master_registry_id:
            from app.services.assistant.bespoke_project_planner import plan_bespoke_project

            jur_eff = jurisdiction if jurisdiction in ("IN", "US", "EU", "UK") else "IN"
            bplan = plan_bespoke_project(
                brief_text,
                site_context=site_context,
                jurisdiction=jur_eff,  # type: ignore[arg-type]
                allow_assumed_envelope=allow_assumed_envelope,
            )
            return {
                "matched_registry_id": "ARCH-custom_parametric",
                "matched_label": bplan.title,
                "category_number": 1,
                "category_title": "Bespoke First-Principles Architecture",
                "match_score": 92,
                "admission_mode": "bespoke_first_principles",
                "bespoke_plan": bplan.model_dump(mode="json"),
                "parsed_params": {},
            }
        raise
    rid = resolved_intent.master_registry_id or cap.registry_id
    raw_bespoke = (resolved_intent.design_spec or {}).get("bespoke_plan") if isinstance(resolved_intent.design_spec, dict) else None
    adm = admit_capability(
        master_registry_id=rid if rid and rid.startswith("STRUC-") else master_registry_id,
        capability_id=cap.capability_id,
        brief="" if master_registry_id else brief_text,
        design_spec=resolved_intent.design_spec if isinstance(resolved_intent.design_spec, dict) else None,
        bespoke_plan=raw_bespoke,
        resolved_contract=REGISTRY_GENERATION_CONTRACTS.get(rid),
        resolved_capability=cap,
        context="assistant_design_orchestrator",
    )
    if adm.admission_mode == "bespoke_first_principles" and isinstance(raw_bespoke, dict):
        return {
            "matched_registry_id": "ARCH-custom_parametric",
            "matched_label": str(raw_bespoke.get("title") or "Bespoke First-Principles Assembly"),
            "category_number": 1,
            "category_title": "Bespoke First-Principles Architecture",
            "match_score": 92,
            "admission_mode": "bespoke_first_principles",
            "bespoke_plan": raw_bespoke,
            "parsed_params": {},
        }
    best_item = next((item for item in cat["items"] if item["registry_id"] == rid), None) if rid else None
    best_score = int(round((resolved_intent.resolution_confidence or 0.9) * 100))

    if best_item is None or best_score <= 0:
        raise AmbiguousStructureIntentError(
            "Select a generatable structure from the Master Structure catalog.",
            details={"candidates": [], "registry_id": rid},
        )

    q = brief_text.lower()
    # Extract optional geometric hints directly from natural-language prompt
    floors_m = re.search(r"(\d+)\s*[-\s]?(?:story|storey|stories|floor|floors)\b", q)
    span_m_match = re.search(r"(\d+(?:\.\d+)?)\s*m\s*(?:span|wide|width|diameter|dome)\b", q)
    len_m_match = re.search(r"(\d+(?:\.\d+)?)\s*m\s*(?:long|length|corridor|bridge|runway|tunnel)\b", q)
    h_m_match = re.search(r"(\d+(?:\.\d+)?)\s*m\s*(?:high|height|tall|clearance|overburden|deep)\b", q)

    return {
        "matched_registry_id": best_item["registry_id"],
        "matched_label": best_item["label"],
        "category_number": best_item["category_number"],
        "category_title": best_item["category_title"],
        "match_score": best_score,
        "parsed_params": {
            "floors": int(floors_m.group(1)) if floors_m else None,
            "span_m": float(span_m_match.group(1)) if span_m_match else None,
            "length_m": float(len_m_match.group(1)) if len_m_match else None,
            "height_m": float(h_m_match.group(1)) if h_m_match else None,
        },
    }


def orchestrate_structure_from_brief(req: AssistantDesignRequest) -> dict[str, Any]:
    """Full Plan 10 §10.2 workflow: interpret brief -> parametric spec -> 3D model -> engineering checks -> deliverables."""
    from app.services.design.capability_admission import admit_capability

    if req.bespoke_plan is not None:
        return _orchestrate_bespoke_plan(req, req.bespoke_plan)

    interp = interpret_structure_request(
        req.brief_text,
        req.master_registry_id,
        allow_bespoke=req.allow_bespoke,
        site_context=req.site_context,
        jurisdiction=req.jurisdiction,
        allow_assumed_envelope=req.allow_assumed_envelope,
    )
    if interp.get("admission_mode") == "bespoke_first_principles" and isinstance(interp.get("bespoke_plan"), dict):
        return _orchestrate_bespoke_plan(req, interp["bespoke_plan"])

    admit_capability(
        master_registry_id=interp["matched_registry_id"],
        brief="" if req.master_registry_id else req.brief_text,
        context="assistant_design_orchestrator.orchestrate",
    )
    params: dict[str, Any] = {k: v for k, v in interp["parsed_params"].items() if v is not None}
    for key in ("floors", "span_m", "length_m", "width_m", "height_m", "foundation_type", "soil_bearing_kpa", "wind_speed_ms", "seismic_zone", "jurisdiction"):
        val = getattr(req, key, None)
        if val is not None:
            params[key] = val

    model_doc = generate_master_structure(
        interp["matched_registry_id"],
        params,
        site_context=req.site_context,
    )
    if isinstance(model_doc.get("metadata"), dict):
        for gkey in (
            "governance",
            "independent_verification",
            "completeness_report",
            "code_coverage",
            "readiness_state",
            "dual_audience_report",
            "solver_meta",
            "expected_assembly_spec",
            "audit_trail",
        ):
            if model_doc.get(gkey) is not None and gkey not in model_doc["metadata"]:
                model_doc["metadata"][gkey] = model_doc[gkey]
    if req.site_context:
        origin = dict(model_doc.get("origin") or {})
        if req.site_context.get("origin_lat") is not None:
            origin["lat"] = req.site_context["origin_lat"]
        if req.site_context.get("origin_lng") is not None:
            origin["lng"] = req.site_context["origin_lng"]
        if req.site_context.get("ground_elevation_m") is not None:
            origin["elevation_m"] = req.site_context["ground_elevation_m"]
        if req.crs or req.site_context.get("crs"):
            origin["crs"] = req.crs or req.site_context.get("crs")
        model_doc["origin"] = origin

    steel_package_meta: dict[str, Any] | None = None
    _lower_brief = f"{req.brief_text or ''} {interp.get('matched_registry_id') or ''}".lower()
    if model_doc.get("governance") is None and any(
        kw in _lower_brief
        for kw in (
            "peb",
            "warehouse",
            "arched_glazed_hall",
            "hybrid_steel_frame",
            "crane bay",
            "steel frame",
            "industrial shed",
            "portal frame",
            "tubular truss",
        )
    ):
        try:
            from app.services.assistant.discipline_intelligence import get_discipline_adapter
            from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
            from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
            from app.services.governance.audit_trail import AuditTrailBuilder, attach_governance_metadata
            from app.services.governance.code_registry import build_code_coverage_records, evaluate_compliance_claim
            from app.services.governance.models import AuditInputItem, IndependentVerificationResult
            from app.services.governance.readiness import DesignReadinessStateMachine, evaluate_lod_status, readiness_label

            _adapter = get_discipline_adapter("steel")
            _basis = _adapter.infer_design_basis(
                prompt=req.brief_text,
                site_context=req.site_context,
                params={
                    **params,
                    "wind_speed_ms": req.wind_speed_ms,
                    "seismic_zone": req.seismic_zone,
                    "soil_sbc_kpa": req.soil_bearing_kpa,
                },
            )
            _pkg = _adapter.execute_deterministic_pipeline(_basis)
            _dual = _adapter.format_dual_audience_output(_pkg)

            # Evaluate governance against the ACTUAL generated model_doc rather than transplanting an unrelated doc's governance
            _actual_qa = evaluate_pre_save_bim_qa(model_doc, strict_catalog_identity=True)
            _actual_gates = evaluate_math_to_bim_gates(model_doc, require_completeness=False)
            _raw_max_ur = _actual_gates.get("max_ur")
            _actual_max_ur = (
                float(_raw_max_ur)
                if _raw_max_ur is not None and not isinstance(_raw_max_ur, bool)
                else None
            )
            _ab = AuditTrailBuilder(solver_version=_pkg.governance.solver_version)
            if _actual_max_ur is not None:
                _ab.add_check(
                    check_id="master_model_envelope_check",
                    discipline="STEEL",
                    title="Generated Master Model Envelope & Gate Check",
                    inputs=[
                        AuditInputItem(name="components_count", value=float(len(model_doc.get("components") or [])), unit="ea", source="CODE_TABLE"),
                        AuditInputItem(name="soil_bearing_kpa", value=float(req.soil_bearing_kpa or _basis.soil_bearing_kpa or 200.0), unit="kPa", source="USER" if req.soil_bearing_kpa else "ASSUMED"),
                    ],
                    formula="UR_max <= 1.00 and BIM_QA == PASS",
                    substitution=f"UR_max={_actual_max_ur:.4f}, qa_passed={bool(_actual_qa.get('passed'))}",
                    si_units="[N, mm, kPa]",
                    code_standard="IS 800:2007",
                    code_edition="3rd Revision",
                    code_clause="Sec. 7 & 8",
                    demand_value=_actual_max_ur,
                    capacity_value=1.0,
                    utilization_ratio=_actual_max_ur,
                    status="PASS" if _actual_max_ur <= 1.0 else "FAIL",
                    assumptions=list(_basis.assumed_inputs),
                )
            _recs = build_code_coverage_records(["IS_800_2007", "IS_875_PART_1_3_2015", "IS_1893_PART_1_2016", "IS_456_2000"])
            _comp_ok, _ = evaluate_compliance_claim(_recs, _ab.entries())
            _ind_raw = (model_doc.get("metadata") or {}).get("independent_verification")
            _ind_obj = IndependentVerificationResult.model_validate(_ind_raw) if isinstance(_ind_raw, dict) else None
            _lod_info = evaluate_lod_status(model_doc.get("components") or [])
            _so2 = (model_doc.get("solved_physics") or {}).get("second_order_solver")
            _solver_converged = (
                isinstance(_so2, dict)
                and _so2.get("converged") is True
                and _so2.get("equilibrium_verified") is True
                and not bool(_actual_gates.get("gate1_locked"))
            )
            _r_state, _r_blockers = DesignReadinessStateMachine.evaluate(
                has_geometry=bool(model_doc.get("components")),
                lod_detailed=bool(_lod_info.get("lod_detailed")),
                has_assumed_inputs=bool(_basis.assumed_inputs),
                bim_qa_passed=bool(_actual_qa.get("passed")),
                critical_clashes=int((_actual_qa.get("counts") or {}).get("bim_clashes", 0)),
                floating_parts=int((_actual_qa.get("counts") or {}).get("structural_connectivity", 0)),
                ids_passed=bool(((model_doc.get("metadata") or {}).get("ids_validation") or {}).get("passed", False)),
                solver_converged=_solver_converged,
                max_utilization=_actual_max_ur,
                independent_verification=_ind_obj,
                compliance_claim_allowed=_comp_ok,
            )
            _gov = _ab.build_report(
                readiness_state=_r_state,
                readiness_blockers=_r_blockers,
                compliance_claim_allowed=_comp_ok,
                compliance_disclaimer=f"{readiness_label(_r_state)}. Automated preliminary check requiring licensed PE/SE sign-off.",
                code_coverage=_recs,
                independent_verification=_ind_obj,
                extra_assumed_inputs=_basis.assumed_inputs,
            )
            model_doc = attach_governance_metadata(model_doc, _gov)
            steel_package_meta = {
                "governance": _gov.model_dump(mode="json"),
                "dual_audience_report": _dual.model_dump(mode="json"),
            }
        except Exception:
            steel_package_meta = None

    brief = ProjectEngineeringBrief(
        project_name=f"{interp['matched_label']} (Assistant)",
        jurisdiction=req.jurisdiction if req.jurisdiction in ("IN", "US", "EU", "UK") else "IN",  # type: ignore[arg-type]
        soil_bearing_kpa=req.soil_bearing_kpa,
        wind_speed_ms=req.wind_speed_ms,
        seismic_zone=req.seismic_zone,
        engineer_name=req.engineer_name,
        engineer_license=req.engineer_license,
        signoff_requested=req.signoff_requested,
    )

    package = build_synchronized_deliverables_package(
        model_doc,
        brief,
        include_binary_exports=req.include_binary_exports,
    )
    out: dict[str, Any] = {
        "workflow": "struvocivil_assistant_orchestration",
        "interpretation": interp,
        "resolved_params": params,
        **package,
    }
    if model_doc.get("solver_meta") is not None:
        out["solver_meta"] = model_doc["solver_meta"]
    if steel_package_meta is not None:
        out.setdefault("governance", steel_package_meta["governance"])
        out["dual_audience_report"] = steel_package_meta["dual_audience_report"]
    return out


def revise_orchestrated_project(
    previous_request: AssistantDesignRequest,
    revision_patch: dict[str, Any],
) -> dict[str, Any]:
    """Re-run parametric synthesis & review after manual or assistant parameter revisions."""
    merged = previous_request.model_dump()
    merged.update(revision_patch)
    return orchestrate_structure_from_brief(AssistantDesignRequest.model_validate(merged))
