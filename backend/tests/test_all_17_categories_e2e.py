"""Wave 6 Exit Gate — All 17 Discrete Category Examples (6-Step E2E Verification)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.generator_capabilities import (
    CATEGORY_EXAMPLE_IDS_17,
    GENERATOR_CAPABILITY_MATRIX,
    REGISTRY_GENERATION_CONTRACTS,
)
from app.db.models import AssistantDraftBlob, AssistantDraftSession, AssistantDraftVersion, Project, User
from app.domain.routing_errors import (
    DimensionOutOfEnvelopeError,
    UnsupportedStructureTypeError,
)
from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent, ValidatedDesignBasis
from app.services.assistant import site_tools
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_cad import export_step
from app.services.design.deliverables_package import build_synchronized_deliverables_package
from app.services.design.engineering_platform import ProjectEngineeringBrief
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.structure_assembly_catalog import generate_master_structure
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.governance.assembly_completeness import evaluate_assembly_completeness


# (cat_num, registry_id, base_params, changed_params, invalid_params)
CATEGORY_17_E2E_CASES: list[tuple[int, str, dict[str, Any], dict[str, Any], dict[str, Any]]] = [
    # 1. Residential: Single-family detached house — stair opening / floor expansion keeping footprint fixed
    (1, "STRUC-01-001", {"floors": 2, "width_m": 12.0, "depth_m": 10.0}, {"floors": 3, "width_m": 12.0, "depth_m": 10.0}, {"floors": 99}),
    # 2. Commercial: Office building — raise one floor (fixed STRUC-02-001 4D OBSTRUCTED_ACCESS!)
    (2, "STRUC-02-001", {"floors": 4, "width_m": 18.0, "depth_m": 14.0}, {"floors": 5, "width_m": 18.0, "depth_m": 14.0}, {"width_m": 120.0}),
    # 3. Institutional: School — classroom layout change
    (3, "STRUC-03-001", {"floors": 3, "width_m": 18.0, "depth_m": 14.0}, {"floors": 4, "width_m": 22.0, "depth_m": 14.0}, {"width_m": 150.0}),
    # 4. Sports: Indoor sports arena — extend arena roof
    (4, "STRUC-04-003", {"span_m": 42.0}, {"span_m": 48.0}, {"span_m": 120.0}),
    # 5. Industrial: Warehouse — increase span/bays holding clear height fixed
    (5, "STRUC-05-005", {"span_m": 24.0, "eave_height_m": 7.5, "bays": 5}, {"span_m": 30.0, "eave_height_m": 7.5, "bays": 6}, {"span_m": 120.0}),
    # 6. Bridges: Beam / Girder bridge — move support (span spacing)
    (6, "STRUC-06-002", {"span_length_m": 30.0, "length_m": 120.0, "deck_width_m": 12.5}, {"span_length_m": 36.0, "length_m": 144.0, "deck_width_m": 12.5}, {"span_length_m": 1.5}),
    # 7. Roads: Arterial road — change road level
    (7, "STRUC-07-004", {"length_m": 200.0, "ground_elevation_m": 0.0}, {"length_m": 200.0, "ground_elevation_m": 2.5}, {"lanes": 150}),
    # 8. Rail: Railway station / Terminal — extend platform
    (8, "STRUC-08-011", {"length_m": 180.0}, {"length_m": 225.0}, {"track_gauge_mm": 100.0}),
    # 9. Tunnels: Utility tunnel — move service route / overburden
    (9, "STRUC-09-004", {"length_m": 80.0, "overburden_depth_m": 18.0}, {"length_m": 110.0, "overburden_depth_m": 22.0}, {"outer_diameter_m": 6.0, "lining_thickness_m": 3.2}),
    # 10. Aviation: Aircraft apron — revise apron boundary
    (10, "STRUC-10-004", {"length_m": 150.0, "runway_width_m": 45.0}, {"length_m": 180.0, "runway_width_m": 54.0}, {"runway_width_m": 2.0}),
    # 11. Dams: Concrete gravity dam — revise ground survey / height
    (11, "STRUC-11-001", {"dam_height_m": 30.0, "water_depth_m": 27.0, "ground_elevation_m": 0.0}, {"dam_height_m": 35.0, "water_depth_m": 31.0, "ground_elevation_m": 4.0}, {"dam_height_m": 20.0, "water_depth_m": 25.0}),
    # 12. Water: Raw water pumping station — replace pump / tank sizing
    (12, "STRUC-12-004", {"tank_diameter_m": 12.4, "liquid_depth_m": 5.8}, {"tank_diameter_m": 15.0, "liquid_depth_m": 6.5}, {"tank_diameter_m": 1.0}),
    # 13. Marine: Pier — revise deck level / water depth
    (13, "STRUC-13-010", {"water_depth_m": 12.0, "sig_wave_height_m": 4.5}, {"water_depth_m": 15.0, "sig_wave_height_m": 5.2}, {"water_depth_m": 0.5}),
    # 14. Energy: Solar PV farm — reposition elevation & wind speed
    (14, "STRUC-14-005", {"ground_elevation_m": 0.0, "wind_speed_ms": 44.0}, {"ground_elevation_m": 1.5, "wind_speed_ms": 50.0}, {"wind_speed_ms": 180.0}),
    # 15. Geotech: Isolated pad footing — replace assumed soil SBC with confirmed data
    (15, "STRUC-15-001", {"soil_bearing_kpa": 150.0, "column_load_kn": 1200.0}, {"soil_bearing_kpa": 320.0, "column_load_kn": 1200.0}, {"soil_bearing_kpa": 5.0}),
    # 16. Agriculture: Barn — widen doorway / barn span
    (16, "STRUC-16-001", {"span_m": 18.0, "ground_elevation_m": 0.0}, {"span_m": 22.0, "ground_elevation_m": 0.5}, {"span_m": 120.0}),
    # 17. Emergency: Cyclone shelter — change occupancy / envelope dimensions
    (17, "STRUC-17-010", {"width_m": 18.0, "height_m": 4.5}, {"width_m": 24.0, "height_m": 5.5}, {"width_m": 150.0}),
]


def _make_doc(master_out: dict[str, Any], registry_id: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "project_id": 1,
        "scenario_id": 1,
        "project_type": master_out.get("project_type") or "building",
        "master_structure_id": registry_id,
        "structure_label": master_out.get("structure_label") or registry_id,
        "system": master_out.get("system") or master_out.get("project_type") or "building",
        "components": list(master_out["components"]),
        "solved_physics": master_out.get("solved_physics") or {},
        "metadata": {
            "registry_id": registry_id,
            "ifc_schema": "IFC4X3",
        },
    }


def test_17_discrete_category_ids_invariant() -> None:
    assert len(CATEGORY_EXAMPLE_IDS_17) == 17
    assert [(cat, rid) for cat, rid, *_ in CATEGORY_17_E2E_CASES] == sorted(CATEGORY_EXAMPLE_IDS_17.items())


@pytest.mark.parametrize("cat_num,registry_id,base_params,changed_params,invalid_params", CATEGORY_17_E2E_CASES)
def test_category_example_6_step_e2e(
    cat_num: int,
    registry_id: str,
    base_params: dict[str, Any],
    changed_params: dict[str, Any],
    invalid_params: dict[str, Any],
    db_session,
) -> None:
    contract = REGISTRY_GENERATION_CONTRACTS[registry_id]
    assert contract.category_number == cat_num
    assert contract.disposition == "generation"
    cap = GENERATOR_CAPABILITY_MATRIX[contract.capability_ids[0]]

    # Step 1: Starting point recorded (jurisdiction, code editions, assumptions, solver/readiness)
    base_out = generate_master_structure(registry_id, base_params)
    base_doc = _make_doc(base_out, registry_id)
    base_pkg = build_synchronized_deliverables_package(
        base_doc,
        ProjectEngineeringBrief(project_name=f"{registry_id} Base", jurisdiction="IN"),
        include_binary_exports=False,
    )
    assert base_pkg["governance"]["readiness_state"] != "PROFESSIONALLY_APPROVED"
    assert base_pkg["governance"]["code_coverage"]
    assert base_pkg["completeness_report"]["passed"] is True
    assert base_pkg["dual_audience_report"]["owner_summary"]["plain_english_overview"]
    assert base_pkg["dual_audience_report"]["engineer_deliverables"]["solver_version"]

    # Step 2: Parameter / natural-language change preserving fixed constraints
    chg_out = generate_master_structure(registry_id, changed_params)
    chg_doc = _make_doc(chg_out, registry_id)
    chg_pkg = build_synchronized_deliverables_package(
        chg_doc,
        ProjectEngineeringBrief(
            project_name=f"{registry_id} Changed",
            jurisdiction="IN",
            soil_bearing_kpa=float(changed_params.get("soil_bearing_kpa") or 240.0),
            wind_speed_ms=float(changed_params.get("wind_speed_ms") or 44.0),
        ),
        include_binary_exports=False,
    )
    assert (
        chg_pkg["boq_and_cost"] != base_pkg["boq_and_cost"]
        or chg_out["solved_physics"] != base_out["solved_physics"]
        or chg_out["components"] != base_out["components"]
    ), f"{registry_id} changed input produced no observable delta"

    # Also verify orchestrate_structure_from_brief resolves cleanly
    orch = orchestrate_structure_from_brief(
        AssistantDesignRequest(
            brief_text=f"Design {contract.label}",
            master_registry_id=registry_id,
            include_binary_exports=False,
        )
    )
    assert orch["interpretation"]["matched_registry_id"] == registry_id
    assert orch["completeness_report"]["passed"] is True
    assert orch["dual_audience_report"]["owner_summary"]["plain_english_overview"]

    # Step 3: Review boundary exercised (draft isolation & enforce BIM QA)
    user = User(name=f"Cat {cat_num}", email=f"w6cat{cat_num}@example.com", password_hash="x")
    db_session.add(user)
    db_session.flush()
    proj = Project(
        user_id=user.id,
        name=f"Cat {cat_num} {registry_id}",
        project_type="unclassified",
        center_lng=77.59,
        center_lat=12.97,
        alignment_geojson=(
            {"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.971]]}
            if cap.requires_alignment
            else None
        ),
    )
    db_session.add(proj)
    db_session.commit()
    req = SimpleNamespace(
        project_id=proj.id,
        page=f"/projects/{proj.id}/workspace",
        selected_ids=[],
        revision_id=None,
        dirty=False,
        request_id=f"req-cat-{cat_num}",
    )
    staged = site_tools.execute(
        "build_master_structure",
        {"project_id": proj.id, "registry_id": registry_id, "brief_text": contract.label},
        db_session,
        user.id,
        req,
    )
    assert staged["saved"] is False
    assert staged["requiresApproval"] is True
    assert staged["readinessState"] != "PROFESSIONALLY_APPROVED"
    from app.services.assistant.draft_service import _decompress_payload

    draft = db_session.get(AssistantDraftSession, staged["draftId"])
    assert draft is not None
    ver = (
        db_session.query(AssistantDraftVersion)
        .filter_by(draft_id=draft.id, version_number=draft.current_version)
        .one()
    )
    blob = db_session.get(AssistantDraftBlob, ver.blob_sha256)
    assert blob is not None
    assert _decompress_payload(blob)["bim_qa_mode"] == "enforce"

    # Step 4: Deterministic calculations, assembly completeness & 6-gate BIM QA (0 clashes, 0 floating, 0 4D)
    for label_tag, doc_check in (("base", base_doc), ("changed", chg_doc)):
        comp_rep = evaluate_assembly_completeness(doc_check["components"])
        assert comp_rep.passed is True, f"{registry_id} ({label_tag}) completeness failed: {comp_rep.reasons}"
        qa = evaluate_pre_save_bim_qa(
            doc_check,
            strict_catalog_identity=True,
            check_connectivity=True,
            check_clashes=True,
            check_rebar=True,
            check_4d=True,
        )
        assert qa["passed"] is True, f"{registry_id} ({label_tag}) BIM QA failed: {qa.get('violations')}"
        assert qa["floating_parts_count"] == 0, f"{registry_id} ({label_tag}) has floating parts"
        assert qa["critical_clash_count"] == 0, f"{registry_id} ({label_tag}) has critical clashes"
        assert qa["duplicate_id_count"] == 0

    # Step 5: Reopen artifacts (GLB, STEP, IFC4X3 + IDS v2, BOQ)
    glb_bytes = generate_glb(chg_doc, quality="final", strict=True)
    validate_generated_glb(glb_bytes)
    step_bytes = export_step(chg_doc)
    assert b"ISO-10303-21" in step_bytes and b"AP242" in step_bytes
    ifc_bytes = generate_ifc(chg_doc, schema="IFC4X3")
    assert b"IFC4X3" in ifc_bytes
    ids_res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
    assert ids_res["passed"] is True, f"{registry_id} IDS v2 failed: {ids_res.get('findings')}"
    assert chg_pkg["boq_and_cost"]["total_volume_m3"] > 0.0

    # Step 6: Incomplete / contradictory / out-of-envelope input fails closed without mutating passing model
    with pytest.raises((DimensionOutOfEnvelopeError, ValidationError, ValueError, UnsupportedStructureTypeError)):
        if any(k in invalid_params for k in ("width_m", "span_m", "span_length_m", "lanes", "track_gauge_mm", "runway_width_m", "tank_diameter_m", "water_depth_m", "wind_speed_ms", "soil_bearing_kpa", "dam_height_m", "outer_diameter_m")):
            router = UnifiedStructureRouter()
            site_proj = SimpleNamespace(
                id=proj.id,
                project_type="unclassified",
                center_lng=77.59,
                center_lat=12.97,
                origin_lng=None,
                origin_lat=None,
                offset_h_m=None,
                alignment_geojson=proj.alignment_geojson,
            )
            dim_vals = {
                k: v for k, v in invalid_params.items()
                if k not in ("soil_bearing_kpa", "wind_speed_ms") or k in cap.dimension_bounds
            }
            if dim_vals:
                router.prepare(
                    site_proj,
                    StructureGenerationIntent(
                        master_registry_id=registry_id,
                        dimensions=DimensionSpecification(values=dim_vals),
                    ),
                )
            else:
                router.prepare(
                    site_proj,
                    StructureGenerationIntent(
                        master_registry_id=registry_id,
                        design_basis=ValidatedDesignBasis(
                            soil_bearing_kpa=invalid_params.get("soil_bearing_kpa"),
                            wind_speed_ms=invalid_params.get("wind_speed_ms"),
                        ),
                    ),
                )
        else:
            generate_master_structure(registry_id, invalid_params)
