"""Comprehensive Wave 7 W7-M2 tests:
- Positive-admitted bespoke first-principles planner, 3D composer, general solvers,
  independent verification, BESPOKE_FREEFORM_SUPPLEMENT partial compliance,
  and fail-closed trimesh_fallback governance gates.
- Curved/spline OSNAP, oblique & multi-named 3D->2D section slicer, lossless DXF
  round-trip, transaction undo/redo, and cad2d /sections endpoints.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from app.domain.routing_errors import (
    AmbiguousStructureIntentError,
    UnsupportedStructureTypeError,
)
from app.services.assistant.bespoke_project_planner import (
    plan_bespoke_project,
)
from app.services.cad_kernel.dxf_codec import export_to_dxf, import_from_dxf
from app.services.cad_kernel.geometry import (
    closest_point_and_tangent_on_bspline,
    closest_point_and_tangent_on_ellipse,
    solve_osnap,
)
from app.services.cad_kernel.models import (
    AddBSplineOp,
    AddEllipseOp,
    AddSectionCutMarkerOp,
    BSpline2D,
    CadDocumentV1,
    CadSheetSpec,
    Ellipse2D,
    LayerDef,
    SectionCutMarker2D,
    SectionPlaneSpec,
    verify_cad_sheet_geometry,
)
from app.services.cad_kernel.section_cut_projector import (
    slice_components_by_section_plane,
    sync_section_slice_to_document,
)
from app.services.cad_kernel.transactions import CadCommandDispatcher
from app.services.design.bespoke_3d_composer import compose_bespoke_assembly
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.capability_admission import (
    UnsupportedStructureTypeError,
    admit_capability,
)
from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS
from app.services.design.catalog_identity import get_catalog_registry_index, resolve_catalog_identity
from app.services.design.mega_project_composer import (
    MegaProjectSpec,
    MegaProjectZoneSpec,
    compile_mega_project,
)
from app.services.design.unified_router import (
    AmbiguousStructureIntentError,
    StructureGenerationIntent,
    UnifiedStructureRouter,
)
from app.services.design.universal_compiler import compile_bespoke_first_principles
from app.services.governance.code_registry import (
    REGISTERED_CODES,
    evaluate_compliance_claim,
    get_bespoke_code_records,
)
from app.services.governance.export_readiness_gate import (
    ExportReadinessGate,
    resolve_export_tier_mode,
)
from app.services.governance.multidiscipline_verifiers import get_verifier
from app.services.governance.readiness import (
    DesignReadinessStateMachine,
    detect_trimesh_fallback_components,
)


# ---------------------------------------------------------------------------
# 1. Bespoke First-Principles Planner, 3D Composer, Solvers & Registry Parity
# ---------------------------------------------------------------------------


def test_bespoke_planner_decomposes_multi_zone_curved_brief() -> None:
    brief = (
        "Design a 28m x 18m curved freeform glulam timber shell pavilion with a "
        "helical entrance ramp, asymmetrical twisted diagrid wing, and cable-stayed "
        "canopy overhang, 6.5m clear height for a public cultural exhibition center."
    )
    plan = plan_bespoke_project(brief, jurisdiction="IN")

    assert len(plan.zones) >= 2
    morphologies = {z.morphology for z in plan.zones}
    assert len(morphologies) >= 2
    assert len(plan.freeform_recipes) >= 1
    assert len(plan.blueprint.nodes) >= 4
    assert len(plan.blueprint.members) >= 1 or len(plan.blueprint.surfaces) >= 1
    assert any("Needs Specialist Review" in b.label or "specialist" in b.code.lower() for b in plan.specialist_review_badges)
    # Plain-English clarifications only (no technical jargon leak)
    assert len(plan.clarification_questions) >= 1
    joined_q = " ".join(str(q).lower() for q in plan.clarification_questions)
    for jargon in ("ltb c1", "buckling class", "prying q"):
        assert jargon not in joined_q


def test_bespoke_composer_uses_registered_catalog_ids_runs_solvers_and_passes_bim_qa() -> None:
    brief = (
        "Create a 24m x 16m curved double-curved grid shell pavilion with a helical "
        "access ramp and cable-stayed canopy, 6m clear height, public exhibition hall."
    )
    plan = plan_bespoke_project(brief, jurisdiction="IN")
    res = compose_bespoke_assembly(plan)

    # Stage-1 invariants strictly preserved
    reg_index = get_catalog_registry_index()
    assert len(reg_index) == 155
    assert len(REGISTRY_GENERATION_CONTRACTS) == 775

    # Every emitted component must belong to a registered catalog_id
    reg_ids = set(reg_index.keys())
    components = list(res.document.get("components") or [])
    assert len(components) >= 6
    for comp in components:
        u = comp.get("universal") or {}
        cat_id = (
            comp.get("catalog_id")
            or (comp.get("metadata") or {}).get("catalog_id")
            or u.get("catalog_id")
            or (u.get("catalog") or {}).get("catalog_id")
            or resolve_catalog_identity(comp).get("catalog_id")
        )
        assert cat_id in reg_ids

    # All general solvers executed cleanly
    assert res.shell_fea_summary is not None
    assert res.dynamics_summary is not None
    # Geotech FEM settlement must report real mm values (never silent 0.0)
    assert res.geotech_summary is not None
    assert res.geotech_summary["max_settlement_mm"] > 0.0
    assert res.geotech_summary["analytical_settlement_mm"] > 0.0
    assert res.mepf_summary is not None

    # BESPOKE_FREEFORM_SUPPLEMENT forces partial/unsupported compliance flags
    assert "BESPOKE_FREEFORM_SUPPLEMENT" in REGISTERED_CODES
    records = get_bespoke_code_records("IN", [z.morphology for z in plan.zones])
    assert any(r.code_id == REGISTERED_CODES["BESPOKE_FREEFORM_SUPPLEMENT"].code_id for r in records)
    claim_allowed, claim_blockers = evaluate_compliance_claim(records)
    assert claim_allowed is False
    assert len(claim_blockers) >= 1
    assert res.compliance_claim_allowed is False

    # Independent verifier executed (strict assertion, no weakening fallback)
    verifier = get_verifier("bespoke")
    assert verifier is not None
    indep_passed = (
        res.independent_verification.get("passed")
        if isinstance(res.independent_verification, dict)
        else res.independent_verification.passed
    )
    assert indep_passed is True

    # Dual-audience report carries specialist review badges and zone decomposition
    assert len(res.dual_audience_report["specialist_review_badges"]) >= 1
    assert len(res.dual_audience_report["zone_decomposition"]) == len(plan.zones)

    # 6-gate Pre-Save BIM QA passes with 0 critical clashes and 0 floating parts
    assert res.bim_qa_report["passed"] is True
    doc_check = {
        "schema_version": 1,
        "project_type": "bespoke_pavilion",
        "components": components,
    }
    fresh_qa = evaluate_pre_save_bim_qa(doc_check, strict_catalog_identity=True)
    assert fresh_qa["passed"] is True


def test_bespoke_admission_router_and_mega_composer_and_fail_closed_bypasses() -> None:
    brief = (
        "26m x 18m bespoke freeform shell pavilion with asymmetrical cantilevered canopy "
        "and helical pedestrian ramp, 6m clear height."
    )
    plan = plan_bespoke_project(brief, jurisdiction="IN")

    # 1. Explicit admission via capability_admission
    adm = admit_capability(
        capability_id="compiler.universal_blueprint",
        brief=brief,
        bespoke_plan=plan,
        semantic_profile={"domain": "bespoke_pavilion"},
    )
    assert adm.admitted is True
    assert adm.admission_mode == "bespoke_first_principles"

    # 2. UnifiedStructureRouter supports bespoke_plan via design_spec
    router = UnifiedStructureRouter()
    resolution, capability = router.resolve_intent(
        StructureGenerationIntent(
            brief=brief,
            design_spec={"bespoke_plan": plan.model_dump(mode="json")},
        )
    )
    assert capability.capability_id == "compiler.universal_blueprint"
    assert isinstance((resolution.design_spec or {}).get("bespoke_plan"), dict)

    # 3. universal_compiler helper compiles bespoke plan cleanly
    compiled = compile_bespoke_first_principles(plan)
    assert compiled["geometry_spec"]["admission_mode"] == "bespoke_first_principles"
    assert len(compiled["geometry_spec"]["objects"]) >= 6

    # 4. MegaProjectComposer bespoke_first_principles zone
    mega = MegaProjectSpec(
        project_title="Bespoke Waterfront Cultural Complex",
        zones=[
            MegaProjectZoneSpec(
                zone_id="z_bespoke",
                title="Bespoke Cultural Pavilion",
                kind="bespoke_first_principles",
                origin_m=(0.0, 0.0, 0.0),
                bespoke_plan=plan.model_dump(mode="json"),
            )
        ],
    )
    mega_out = compile_mega_project(mega)
    mega_comps = mega_out.get("components") or (mega_out.get("document") or {}).get("components") or []
    assert len(mega_comps) >= 6

    # 5. Fail-closed checks: vague/empty/disallowed briefs MUST be rejected
    for bad_brief in ("", "build something cool", "quantum flux manifold", "unlicensed plutonium enrichment cascade"):
        with pytest.raises((AmbiguousStructureIntentError, UnsupportedStructureTypeError)):
            plan_bespoke_project(bad_brief)

    # Raw NL bypasses to compiler.universal_blueprint still raise UnsupportedStructureTypeError
    with pytest.raises(UnsupportedStructureTypeError):
        admit_capability(
            capability_id="compiler.universal_blueprint",
            brief="quantum flux manifold",
            semantic_profile={"domain": "unclassified"},
        )
    with pytest.raises(AmbiguousStructureIntentError):
        router.resolve_intent(StructureGenerationIntent(brief="quantum flux manifold"))


# ---------------------------------------------------------------------------
# 2. Fail-Closed Governance: trimesh_fallback & worker_brep_valid == False
# ---------------------------------------------------------------------------


def test_trimesh_fallback_strictly_blocks_verified_and_construction_release() -> None:
    fallback_comps = [
        {
            "id": "shell-1",
            "universal": {
                "catalog_id": "str_longspan_dome_shell",
                "geometry": {"geometry_backend": "trimesh_fallback"},
            },
            "diagnostics": {"worker_brep_valid": False, "geometry_backend": "trimesh_fallback"},
        }
    ]
    detected = detect_trimesh_fallback_components(fallback_comps)
    assert "shell-1" in detected

    # Even if verification, QA, and compliance claim were hypothetically True,
    # trimesh_fallback MUST block COMPUTATIONALLY_VERIFIED!
    sm = DesignReadinessStateMachine()
    state, blockers = sm.evaluate(
        lod_detailed=True,
        bim_qa_passed=True,
        critical_clashes=0,
        floating_parts=0,
        ids_passed=True,
        solver_converged=True,
        max_utilization=0.65,
        compliance_claim_allowed=True,
        components=fallback_comps,
    )
    assert state != "COMPUTATIONALLY_VERIFIED"
    assert state == "DETAILED"
    assert any("trimesh_fallback" in blocker for blocker in blockers)

    # ExportReadinessGate blocks construction_release and forces preliminary_preview tier
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.models import Base, DesignScenario, ModelRevision, Project

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        proj = Project(id=99, user_id=1, name="Fallback Test", project_type="bespoke_pavilion")
        scen = DesignScenario(id=199, project_id=99, name="Baseline")
        document = {
            "schema_version": 1,
            "project_type": "bespoke_pavilion",
            "components": fallback_comps,
            "metadata": {
                "readiness_state": "COMPUTATIONALLY_VERIFIED",
                "qa_passed": True,
                "independent_verification": {"status": "VERIFIED", "passed": True},
            },
        }
        rev = ModelRevision(
            id=299,
            project_id=99,
            design_scenario_id=199,
            revision_number=1,
            document_json=document,
            source="test",
            prompt="test fallback",
            user_id=1,
        )
        db.add_all([proj, scen, rev])
        db.commit()

        gate = ExportReadinessGate()
        eval_res = gate.evaluate_export_readiness(
            db,
            99,
            revision_id=299,
            export_tier="construction_release",
        )
        assert eval_res.eligible is False
        assert any(
            b.code == "TRIMESH_FALLBACK_BLOCKED_FOR_RELEASE"
            or "trimesh_fallback" in b.plain_english_reason.lower()
            for b in eval_res.blockers
        )
        assert eval_res.readiness_state != "COMPUTATIONALLY_VERIFIED"
        assert resolve_export_tier_mode(db, 99, revision_id=299) == "preliminary_preview"
    finally:
        db.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# 3. Curved/Spline OSNAP, Multi-Section 2D Slicer, DXF, Transactions & Routes
# ---------------------------------------------------------------------------


def test_bspline_and_ellipse_closest_point_and_tangent_osnap() -> None:
    bsp = BSpline2D(
        entity_id="bsp-1",
        layer="A-WALL",
        sheet_id="sheet-1",
        control_points=[(0.0, 0.0), (5.0, 4.0), (10.0, 4.0), (15.0, 0.0)],
        degree=3,
        closed=False,
    )
    pt_b, tan_b, _u_b, dist_b = closest_point_and_tangent_on_bspline(bsp, (7.5, 6.0))
    assert dist_b < 4.0
    assert math.isclose(math.hypot(tan_b[0], tan_b[1]), 1.0, rel_tol=1e-4)

    ell = Ellipse2D(
        entity_id="ell-1",
        layer="A-WALL",
        sheet_id="sheet-1",
        center=(0.0, 0.0),
        major_axis=(5.0, 0.0),
        ratio=0.6,
        start_param=0.0,
        end_param=2.0 * math.pi,
    )
    pt_e, tan_e, _t_e, dist_e = closest_point_and_tangent_on_ellipse(ell, (0.0, 6.0))
    assert abs(pt_e[0]) < 0.1
    assert abs(pt_e[1] - 3.0) < 0.1
    assert math.isclose(dist_e, 3.0, rel_tol=1e-2)
    assert abs(tan_e[0]) > 0.9

    doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="sheet-1", title="Plan", view_kind="plan", scale_label="1:100")],
        layers=[LayerDef(id="A-WALL", name="Walls", aci_color=7, lineweight_mm=0.35)],
        entities=[bsp, ell],
    )
    snap = solve_osnap(
        (7.5, 3.2),
        doc.entities,
        modes=("tangent", "nearest"),
        tolerance_m=3.0,
    )
    assert snap is not None
    assert snap.entity_id in ("bsp-1", "ell-1")


def _sample_3d_box_components() -> list[dict[str, Any]]:
    return [
        {
            "id": "slab-1",
            "center": [5.0, 5.0, 0.15],
            "dimensions": {"length_m": 10.0, "depth_m": 10.0, "height_m": 0.30},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
        {
            "id": "wall-west",
            "center": [0.2, 5.0, 2.0],
            "dimensions": {"length_m": 0.4, "depth_m": 10.0, "height_m": 3.4},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
        {
            "id": "wall-east",
            "center": [9.8, 5.0, 2.0],
            "dimensions": {"length_m": 0.4, "depth_m": 10.0, "height_m": 3.4},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
    ]


def test_multi_named_oblique_and_curved_bspline_section_slicer() -> None:
    comps = _sample_3d_box_components()

    # Section A-A: vertical cut across Y=5
    sec_aa = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-a",
            section_label="A-A",
            origin_xyz_m=(5.0, 5.0, 0.0),
            azimuth_deg=0.0,
            pitch_deg=90.0,
            cut_depth_m=12.0,
        ),
    )
    assert sec_aa.section_label == "A-A"
    assert len(sec_aa.cut_hatches) >= 2
    assert len(sec_aa.cut_polylines) >= 2
    assert sec_aa.total_cut_area_m2 > 1.0
    assert len(sec_aa.datum_texts) >= 2
    assert sec_aa.marker is not None

    # Section B-B: oblique cut (pitch=45 deg, azimuth=35 deg, flipped=True)
    sec_bb = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-b",
            section_label="B-B",
            origin_xyz_m=(5.0, 5.0, 1.0),
            azimuth_deg=35.0,
            pitch_deg=45.0,
            flipped=True,
            cut_depth_m=15.0,
        ),
    )
    assert sec_bb.section_label == "B-B"
    assert len(sec_bb.sliced_component_ids) >= 2
    assert sec_bb.marker is not None
    assert math.isclose(sec_bb.marker.pitch_deg, 45.0)
    assert sec_bb.marker.flipped is True

    # Section C-C: curved BSpline path cut across the building
    sec_cc = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-c",
            section_label="C-C",
            origin_xyz_m=(0.0, 0.0, 0.0),
            path_points_xy=[(0.0, 3.0), (3.5, 6.0), (7.0, 4.0), (10.0, 7.0)],
            is_curved=True,
            spline_degree=3,
            cut_depth_m=15.0,
        ),
    )
    assert sec_cc.section_label == "C-C"
    assert sec_cc.unfolded_length_m > 10.0
    assert len(sec_cc.curved_splines) == 1
    assert len(sec_cc.sliced_component_ids) >= 2
    assert sec_cc.marker is not None
    assert sec_cc.marker.is_curved is True

    # Sync all three named sections into CadDocumentV1 and verify geometry contract
    doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="sheet-plan-1", title="Floor Plan", view_kind="plan", scale_label="1:100")],
        layers=[
            LayerDef(id="A-SECT-PATT", name="Section Hatch", aci_color=8, lineweight_mm=0.18),
            LayerDef(id="A-SECT-MCUT", name="Section Cut", aci_color=7, lineweight_mm=0.50),
            LayerDef(id="A-ELEV-SILH", name="Silhouettes", aci_color=9, lineweight_mm=0.18),
            LayerDef(id="A-ANNO-TEXT", name="Annotations", aci_color=2, lineweight_mm=0.18),
            LayerDef(id="A-ANNO-SYMB", name="Symbols", aci_color=3, lineweight_mm=0.25),
        ],
    )
    for sres in (sec_aa, sec_bb, sec_cc):
        doc = sync_section_slice_to_document(doc, sres, plan_sheet_id="sheet-plan-1")

    sheet_ids = {s.sheet_id for s in doc.sheets}
    assert "sheet-sec-a-a" in sheet_ids
    assert "sheet-sec-b-b" in sheet_ids
    assert "sheet-sec-c-c" in sheet_ids
    qa_2d = verify_cad_sheet_geometry(doc)
    assert qa_2d["passed"] is True


def test_lossless_dxf_roundtrip_and_transaction_undo_redo_for_curved_sections_and_splines() -> None:
    marker = SectionCutMarker2D(
        entity_id="sec-marker-1",
        layer="A-ANNO-SYMB",
        sheet_id="sheet-plan-1",
        start=(0.0, 2.0),
        end=(10.0, 6.0),
        section_label="C-C",
        view_direction="left",
        path_points=[(0.0, 2.0), (4.0, 5.0), (7.0, 3.0), (10.0, 6.0)],
        is_curved=True,
        pitch_deg=55.0,
        azimuth_deg=25.0,
        flipped=True,
        cut_depth_m=18.5,
    )
    closed_bsp = BSpline2D(
        entity_id="bsp-closed-1",
        layer="A-WALL",
        sheet_id="sheet-plan-1",
        control_points=[(1.0, 1.0), (4.0, 1.0), (4.0, 4.0), (1.0, 4.0)],
        degree=3,
        closed=True,
    )
    doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="sheet-plan-1", title="Plan", view_kind="plan", scale_label="1:100")],
        layers=[
            LayerDef(id="A-ANNO-SYMB", name="Symbols", aci_color=3, lineweight_mm=0.25),
            LayerDef(id="A-WALL", name="Walls", aci_color=7, lineweight_mm=0.35),
        ],
        entities=[marker, closed_bsp],
    )

    dxf_bytes = export_to_dxf(doc)
    reimported = import_from_dxf(dxf_bytes, base_doc=doc)
    markers_out = [e for e in reimported.entities if isinstance(e, SectionCutMarker2D)]
    bsps_out = [e for e in reimported.entities if isinstance(e, BSpline2D)]
    assert len(markers_out) == 1
    assert markers_out[0].section_label == "C-C"
    assert markers_out[0].is_curved is True
    assert len(markers_out[0].path_points) == 4
    assert math.isclose(markers_out[0].pitch_deg, 55.0, abs_tol=1e-2)
    assert markers_out[0].flipped is True
    assert len(bsps_out) == 1
    assert bsps_out[0].closed is True

    # Transaction dispatcher undo/redo for curved section marker + BSpline + Ellipse
    empty_doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="sheet-plan-1", title="Plan", view_kind="plan", scale_label="1:100")],
        layers=[LayerDef(id="A-ANNO-SYMB", name="Symbols", aci_color=3, lineweight_mm=0.25)],
    )
    ops = [
        AddSectionCutMarkerOp(
            entity_id="m-tx-1",
            layer="A-ANNO-SYMB",
            sheet_id="sheet-plan-1",
            start=(0.0, 0.0),
            end=(8.0, 4.0),
            section_label="B-B",
            path_points=[(0.0, 0.0), (4.0, 3.0), (8.0, 4.0)],
            is_curved=True,
            pitch_deg=40.0,
            azimuth_deg=15.0,
            flipped=True,
            cut_depth_m=14.0,
        ),
        AddBSplineOp(
            entity_id="bsp-tx-1",
            layer="A-ANNO-SYMB",
            sheet_id="sheet-plan-1",
            control_points=[(0.0, 0.0), (3.0, 2.0), (6.0, 1.0), (9.0, 3.0)],
            degree=3,
        ),
        AddEllipseOp(
            entity_id="ell-tx-1",
            layer="A-ANNO-SYMB",
            sheet_id="sheet-plan-1",
            center=(5.0, 5.0),
            major_axis=(3.0, 0.0),
            ratio=0.5,
        ),
    ]
    dispatcher = CadCommandDispatcher()
    applied = dispatcher.dispatch(empty_doc, ops)
    assert len(applied.document.entities) == 3
    m_tx = next(e for e in applied.document.entities if isinstance(e, SectionCutMarker2D))
    assert m_tx.is_curved is True
    assert math.isclose(m_tx.pitch_deg, 40.0)
    assert m_tx.flipped is True

    # Inverse patch cleanly undoes all 3 entities, forward_patch restores them
    undone_doc = dispatcher.apply_patch(applied.document, applied.inverse_patch)
    assert len(undone_doc.entities) == 0
    redone_doc = dispatcher.apply_patch(undone_doc, applied.forward_patch)
    assert len(redone_doc.entities) == 3


def test_cad2d_section_slice_and_list_routes_registered() -> None:
    from app.api.routes.cad2d import router

    paths = {(r.path, tuple(sorted(r.methods or []))) for r in router.routes}
    assert any(p.endswith("/cad2d/sections") and "GET" in m for p, m in paths)
    assert any(p.endswith("/cad2d/sections/slice") and "POST" in m for p, m in paths)


def test_cad2d_service_section_slice_commit_and_list_sections() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.models import Base, Project, User
    from app.services.cad_kernel.service import Cad2DService

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        user = User(id=1, email="architect@struvocivil.local", password_hash="x", name="Arch User")
        proj = Project(id=101, user_id=1, name="Section Service Test", project_type="bespoke_pavilion")
        db.add_all([user, proj])
        db.commit()

        svc = Cad2DService()
        init_state = svc.get_document(db, 101, 1, studio_id="architecture")
        etag = init_state["cad_etag"]

        # Committed curved section slice
        res = svc.slice_section(
            db,
            101,
            1,
            plane_payload={
                "section_id": "sec-c",
                "section_label": "C-C",
                "origin_xyz_m": [0.0, 0.0, 0.0],
                "path_points_xy": [[0.0, 3.0], [3.5, 6.0], [7.0, 4.0], [10.0, 7.0]],
                "is_curved": True,
                "spline_degree": 3,
                "cut_depth_m": 15.0,
            },
            components_override=_sample_3d_box_components(),
            commit=True,
            if_match=etag,
            studio_id="architecture",
        )
        assert res["committed"] is True
        assert res["slice"]["section_label"] == "C-C"
        assert len(res["slice"]["cut_hatches"]) >= 1

        listed = svc.list_sections(db, 101, 1, studio_id="architecture")
        assert any(m["section_label"] == "C-C" and m["is_curved"] is True for m in listed["markers"])
        assert any(s["sheet_id"] == "sheet-sec-c-c" for s in listed["section_sheets"])
    finally:
        db.close()
        engine.dispose()


def test_curved_bspline_slice_on_freeform_shell_and_loft_closes_loops() -> None:
    shell_grid = [
        [(0.0 + i * 3.0, 0.0 + j * 2.5, 3.0 + 1.8 * (1.0 - 0.15 * ((i - 2) ** 2 + (j - 2) ** 2))) for j in range(5)]
        for i in range(5)
    ]
    comps = [
        {
            "id": "freeform-shell-1",
            "center": [6.0, 5.0, 0.0],
            "universal": {
                "catalog_id": "str_longspan_dome_shell",
                "geometry": {
                    "profile": "freeform_shell",
                    "freeform_recipe": {
                        "operation": "freeform_shell",
                        "shell_grid_m": [[(p[0] - 6.0, p[1] - 5.0, p[2]) for p in row] for row in shell_grid],
                        "shell_thickness_mm": 240.0,
                    },
                },
            },
        },
        {
            "id": "freeform-loft-1",
            "center": [6.0, 5.0, 0.0],
            "universal": {
                "catalog_id": "arch_curtain_wall",
                "geometry": {
                    "profile": "freeform_loft",
                    "freeform_recipe": {
                        "operation": "freeform_loft",
                        "profiles_xy_or_xyz_m": [
                            [[-5.0, -3.5], [5.0, -3.5], [5.0, 3.5], [-5.0, 3.5]],
                            [[-3.0, -2.0], [3.0, -2.0], [3.0, 2.0], [-3.0, 2.0]],
                        ],
                        "heights_m": [0.0, 3.2],
                        "closed": True,
                    },
                },
            },
        },
    ]
    plane = SectionPlaneSpec(
        section_id="sec-curved-shell-loft",
        section_label="D-D",
        origin_xyz_m=(0.0, 0.0, 0.0),
        path_points_xy=[(0.5, 2.0), (4.0, 7.5), (8.0, 3.0), (11.5, 8.0)],
        is_curved=True,
        spline_degree=3,
        cut_depth_m=15.0,
    )
    res = slice_components_by_section_plane(comps, plane)
    assert set(res.sliced_component_ids) == {"freeform-shell-1", "freeform-loft-1"}
    assert len(res.cut_hatches) >= 2
    assert sum(1 for p in res.cut_polylines if p.closed) >= 2
    assert res.total_cut_area_m2 > 5.0


def test_wood_armer_my_bot_negative_branch_and_dxf_entity_to_add_op_parity() -> None:
    from app.services.cad_kernel.dxf_codec import _entity_to_add_op, diff_dxf_against_kernel
    from app.services.design.structural_shell_fea import compute_wood_armer_moments

    # Case where myy + |mxy| < 0 triggers Wood-Armer my_bot=0 & mx_bot = mxx + mxy^2/|myy|
    mxx, myy, mxy = 40.0, -25.0, 10.0
    wa = compute_wood_armer_moments(mxx, myy, mxy)
    assert math.isclose(wa.my_bot_knm_m, 0.0, abs_tol=1e-9)
    assert math.isclose(wa.mx_bot_knm_m, 40.0 + 100.0 / 25.0, rel_tol=1e-6)

    verifier = get_verifier("bespoke")
    v_res = verifier.verify(
        {"components": []},
        {},
        {
            "global_equilibrium_residual_kn": 0.0,
            "shell_fea": {
                "global_equilibrium_residual_kn": 0.0,
                "applied_total_fz_kn": -100.0,
                "reaction_total_fz_kn": 100.0,
                "mxx_knm_m": mxx,
                "myy_knm_m": myy,
                "mxy_knm_m": mxy,
                "wood_armer_mx_bot": wa.mx_bot_knm_m,
                "wood_armer_my_bot": wa.my_bot_knm_m,
            },
        },
    )
    assert v_res.passed is True

    # _entity_to_add_op and diff_dxf_against_kernel preserve curved/oblique SectionCutMarker2D fields
    marker = SectionCutMarker2D(
        entity_id="sec-marker-op-1",
        layer="A-ANNO-SYMB",
        sheet_id="sheet-plan-0",
        start=(0.0, 2.0),
        end=(10.0, 6.0),
        section_label="E-E",
        view_direction="left",
        path_points=[(0.0, 2.0), (4.0, 5.0), (7.0, 3.0), (10.0, 6.0)],
        is_curved=True,
        pitch_deg=42.5,
        azimuth_deg=18.0,
        flipped=True,
        cut_depth_m=22.0,
    )
    add_op = _entity_to_add_op(marker)
    assert isinstance(add_op, AddSectionCutMarkerOp)
    assert add_op.path_points == marker.path_points
    assert add_op.is_curved is True
    assert math.isclose(add_op.pitch_deg, 42.5)
    assert math.isclose(add_op.azimuth_deg, 18.0)
    assert add_op.flipped is True
    assert math.isclose(add_op.cut_depth_m, 22.0)

    src_doc = CadDocumentV1(entities=[marker])
    dxf_bytes = export_to_dxf(src_doc)
    patch_ops = diff_dxf_against_kernel(dxf_bytes, CadDocumentV1())
    sec_ops = [op for op in patch_ops if isinstance(op, AddSectionCutMarkerOp)]
    assert len(sec_ops) == 1
    assert sec_ops[0].is_curved is True
    assert len(sec_ops[0].path_points) == 4
    assert math.isclose(sec_ops[0].pitch_deg, 42.5, abs_tol=1e-2)
    assert sec_ops[0].flipped is True
    assert math.isclose(sec_ops[0].cut_depth_m, 22.0, abs_tol=1e-2)
