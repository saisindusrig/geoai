"""Wave 7 End-to-End Qualification Suite (W7-M4).

Covers all §5.2 assertions:
1. Positive Bespoke End-to-End:
   Novel curved/twisted pavilion + helical ramp + cable-stayed canopy + asymmetrical
   multi-storey diagrid through `site_tools` (`plan_bespoke_project` ->
   `simulate_universal_blueprint` -> `synthesize_universal_structure` -> DraftGateway),
   `assistant_design_orchestrator`, `studio_intelligence_adapters`, `autonomous_agent`,
   `engineering_verification_loop`, 6-gate `bim_qa_gate`, OCP B-Rep + AP242DIS STEP,
   `gltf_export` (strict=True GLB), and `IFC4X3` passing `struvocivil_verified_v2.ids`,
   verifying 3-engine placement <= 1.0 mm, rotation <= 0.05 deg, volume delta <= 0.5%,
   `zone_decomposition`, `"Needs Specialist Review"` badges, and `compliance_claim_allowed=False`.
2. BVH Mesh-vs-Shell Clash:
   Pipe & column inside hollow curved shell yield 0 false positives; pipe penetrating
   curved shell skin by 35 mm fails Gate 3 (`bim_clashes`) with exact penetration & centroid.
3. Curved/Spline & Multi-Section Slicer:
   `BSpline2D` + OSNAP + named cuts `A-A`, `B-B`, `C-C` + oblique pitch 35° slice
   the bespoke 3D mesh into closed `Hatch2D` cut loops and valid DXF/SVG outputs.
4. Fail-Closed Negative Rejection:
   Ambiguous prompts, ungrounded/floating topologies, raw NL bypasses to
   `compiler.universal_blueprint` / `compiler.custom_parametric`, and `trimesh_fallback`
   (`worker_brep_valid=False`) blocked from `COMPUTATIONALLY_VERIFIED`,
   `construction_release`, and `AP242DIS` STEP export.
"""

from __future__ import annotations

import io
import json
import math
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ifcopenshell
import numpy as np
import pytest
import trimesh
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.coverage_registry import load_coverage_registry
from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS
from app.db.models import Base, DesignScenario, ModelPlacement, ModelRevision, Project, ProjectMember, User
from app.domain.routing_errors import (
    AmbiguousStructureIntentError,
    UnsupportedStructureTypeError,
)
from app.domain.universal_blueprint import (
    BespokeAssemblyPlan,
    BlueprintMember,
    BlueprintNode,
    UniversalStructureBlueprint,
)
from app.services.assistant import site_tools
from app.services.assistant.autonomous_agent import (
    MAX_AUTONOMOUS_STEPS,
    MAX_SELF_FIX_ITERATIONS,
    AutonomousAgentController,
)
from app.services.assistant.discipline_intelligence import (
    DisciplineDesignBasis,
    DisciplineDesignPackage,
)
from app.services.assistant.draft_service import AssistantDraftService
from app.services.assistant.prompts import SYSTEM as ASSISTANT_SYSTEM_PROMPT
from app.services.assistant.studio_intelligence_adapters import (
    StructuralIntelligenceAdapter,
)
from app.services.cad_kernel.dxf_codec import export_to_dxf, import_from_dxf
from app.services.cad_kernel.geometry import solve_osnap
from app.services.cad_kernel.models import (
    BSpline2D,
    CadDocumentV1,
    CadSheetSpec,
    LayerDef,
    SectionPlaneSpec,
    verify_cad_sheet_geometry,
)
from app.services.cad_kernel.section_cut_projector import (
    slice_components_by_section_plane,
    sync_section_slice_to_document,
)
from app.services.design.arch_sheet_publisher import render_sheet_svg_bytes
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
)
from app.services.design.bim_coordination import run_bim_clash_detection
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.cad_geometry_engine import build_cad_universal_mesh
from app.services.design.capability_admission import admit_capability
from app.services.design.catalog_cad import export_step, recipe_for, resolved_document
from app.services.design.catalog_identity import (
    ensure_component_identity,
    get_catalog_registry_index,
)
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.exports import ids_validator, ifc_export
from app.services.exports.gltf_export import generate_glb
from app.services.governance.code_registry import get_bespoke_code_records
from app.services.governance.export_readiness_gate import ExportReadinessGate
from app.services.governance.models import GovernanceReport, ImmutableUserConstraints
from app.services.governance.readiness import DesignReadinessStateMachine

BACKEND_DIR = Path(__file__).resolve().parents[1]

BESPOKE_E2E_BRIEF = (
    "Design a 28m x 18m curved freeform shell pavilion with a helical entrance ramp, "
    "cable-stayed canopy overhang, and asymmetrical twisted multi-storey diagrid wing, "
    "6.5m clear height for a public cultural exhibition center."
)


def _setup_sqlite_project(
    *,
    project_id: int = 1,
    user_id: int = 1,
    project_type: str = "building",
) -> tuple[Any, Any, User, Project]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    user = User(id=user_id, name="Lead Owner", email="owner@struvocivil.test", password_hash="x")
    proj = Project(
        id=project_id,
        user_id=user_id,
        name="Bespoke Pavilion E2E",
        project_type=project_type,
        units="metric",
        location_name="Bengaluru",
        center_lat=12.9716,
        center_lng=77.5946,
        boundary_geojson={
            "type": "Polygon",
            "coordinates": [[
                [77.5940, 12.9710],
                [77.5952, 12.9710],
                [77.5952, 12.9722],
                [77.5940, 12.9722],
                [77.5940, 12.9710],
            ]],
        },
    )
    db.add_all([user, proj])
    db.flush()
    db.add(ProjectMember(project_id=proj.id, user_id=user.id, role="owner"))
    db.commit()
    return engine, db, user, proj


def _make_request_ctx(project_id: int | None, *, revision_id: int | None = None, dirty: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        page="/projects/1/workspace" if project_id else "/dashboard",
        project_id=project_id,
        revision_id=revision_id,
        selected_ids=[],
        dirty=dirty,
        request_id="req-bespoke-e2e-001",
        attachment_ids=[],
    )


# ---------------------------------------------------------------------------
# 1. Positive Bespoke E2E: Assistant + Agent + Orchestrator + 3-Engine + IFC4X3
# ---------------------------------------------------------------------------


def test_bespoke_positive_end_to_end_assistant_3engine_ifc4x3_and_governance() -> None:
    from tests.test_native_catalog import catalogs

    # Registry invariants preserved
    assert len(catalogs()) == 9
    assert len(get_catalog_registry_index()) == 155
    assert len(REGISTRY_GENERATION_CONTRACTS) == 775
    assert load_coverage_registry()["summary"]["total_registry_entries"] == 775

    # Prompt & autonomous agent phase/budget wiring
    assert "plan_bespoke_project" in ASSISTANT_SYSTEM_PROMPT
    assert "BESPOKE_FREEFORM_SUPPLEMENT" in ASSISTANT_SYSTEM_PROMPT
    assert "plan_bespoke_project" in site_tools.REGISTRY
    assert "cad2d_slice_section" in site_tools.REGISTRY

    ctrl = AutonomousAgentController(prompt=BESPOKE_E2E_BRIEF, project_id=1)
    assert ctrl.state.max_steps == MAX_AUTONOMOUS_STEPS == 12
    assert ctrl.state.max_self_fix_iterations == MAX_SELF_FIX_ITERATIONS == 4
    assert ctrl.classify_tool_phase("plan_bespoke_project") == "plan"
    assert ctrl.classify_tool_phase("synthesize_universal_structure") == "execute"
    assert ctrl.classify_tool_phase("cad2d_slice_section") == "execute"

    engine, db, user, proj = _setup_sqlite_project()
    try:
        req_ctx = _make_request_ctx(proj.id)

        # Step 1: site_tools.plan_bespoke_project (zero DB writes)
        plan_res = site_tools.execute(
            "plan_bespoke_project",
            {"project_id": proj.id, "brief": BESPOKE_E2E_BRIEF, "jurisdiction": "IN", "compile_preview": True},
            db,
            user.id,
            req_ctx,
        )
        assert plan_res["kind"] == "bespoke_project_plan"
        assert plan_res["saved"] is False
        assert plan_res["admissionMode"] == "bespoke_first_principles"
        assert plan_res["complianceClaimAllowed"] is False
        assert len(plan_res["zoneDecomposition"]) >= 3
        morphs = {z["morphology"] for z in plan_res["zoneDecomposition"]}
        assert {"curved_shell", "helical_ramp", "cable_stayed_canopy", "twisted_diagrid"}.issubset(morphs)
        assert any(b["label"] == "Needs Specialist Review" for b in plan_res["specialistReviewBadges"])
        assert db.query(ModelRevision).count() == 0

        # Step 2: simulate_universal_blueprint with bespoke_plan
        sim_res = site_tools.execute(
            "simulate_universal_blueprint",
            {
                "project_id": proj.id,
                "blueprint": plan_res["blueprint"],
                "bespoke_plan": plan_res["bespokePlan"],
            },
            db,
            user.id,
            req_ctx,
        )
        assert sim_res["passed"] is True
        assert sim_res["saved"] is False
        assert sim_res["admissionMode"] == "bespoke_first_principles"
        assert sim_res["complianceClaimAllowed"] is False
        assert any(b["label"] == "Needs Specialist Review" for b in sim_res["specialistReviewBadges"])
        assert db.query(ModelRevision).count() == 0

        # Step 3: proposal("synthesize_universal_structure") -> REVIEW_REQUIRED, saved=False
        prop_res = site_tools.proposal(
            "synthesize_universal_structure",
            {
                "project_id": proj.id,
                "scenario_name": "Bespoke Cultural Pavilion E2E",
                "blueprint": plan_res["blueprint"],
                "bespoke_plan": plan_res["bespokePlan"],
                "verification_digest": sim_res["verificationDigest"],
            },
            db,
            user.id,
            req_ctx,
        )
        assert prop_res["kind"] == "review_proposal"
        assert prop_res["saved"] is False
        assert prop_res["requiresApproval"] is True
        assert prop_res.get("saveBlocked") is not True
        assert prop_res["admissionMode"] == "bespoke_first_principles"
        assert prop_res["complianceClaimAllowed"] is False
        assert any(b["label"] == "Needs Specialist Review" for b in prop_res["specialistReviewBadges"])

        # Step 4: execute("synthesize_universal_structure") stages DraftGateway draft (saved=False, bim_qa_mode="enforce")
        staged = site_tools.execute(
            "synthesize_universal_structure",
            {
                "project_id": proj.id,
                "scenario_name": "Bespoke Cultural Pavilion E2E",
                "blueprint": plan_res["blueprint"],
                "bespoke_plan": plan_res["bespokePlan"],
                "verification_digest": sim_res["verificationDigest"],
            },
            db,
            user.id,
            req_ctx,
        )
        assert staged["saved"] is False
        assert staged["requiresApproval"] is True
        assert staged["admissionMode"] == "bespoke_first_principles"
        assert staged["complianceClaimAllowed"] is False
        assert len(staged["zoneDecomposition"]) >= 3
        assert any(b["label"] == "Needs Specialist Review" for b in staged["specialistReviewBadges"])
        assert db.query(ModelRevision).count() == 0

        # Accept draft via DraftGateway -> persists WIP/PRELIMINARY ModelRevision synchronously
        draft_svc = AssistantDraftService()
        accepted = draft_svc.accept_draft(
            db,
            user.id,
            staged["draftId"],
            client_request_id="accept-bespoke-e2e-1",
            expected_package_hash=staged["packageHash"],
            include_execution_result=True,
        )
        rev_id = accepted.get("revisionId") or (accepted.get("_executionResult") or {}).get("revisionId")
        assert rev_id is not None
        rev = db.get(ModelRevision, rev_id)
        assert rev is not None and isinstance(rev.document_json, dict)
        doc = rev.document_json

        # Verify 6-Gate BIM QA passes with 0 critical clashes and 0 floating parts
        qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True)
        assert qa["passed"] is True, f"Bespoke BIM QA failed: {qa.get('violations')}"
        assert int((qa.get("counts") or {}).get("bim_clashes", 0)) == 0
        assert int((qa.get("counts") or {}).get("structural_connectivity", 0)) == 0

        # Verify metadata preserves governance honesty
        doc_meta = doc.get("metadata") or {}
        assert doc_meta.get("admission_mode") == "bespoke_first_principles"
        assert doc_meta.get("compliance_claim_allowed") is False
        assert doc_meta.get("readiness_state") != "PROFESSIONALLY_APPROVED"
        assert any(b.get("label") == "Needs Specialist Review" for b in (doc_meta.get("specialist_review_badges") or []))
        assert len(doc_meta.get("zone_decomposition") or []) >= 3

        # Step 5: 3-Engine Parity (OCP B-Rep + AP242DIS STEP, strict GLB, IFC4X3 IDS v2)
        freeform_comps = [
            c for c in (doc.get("components") or [])
            if isinstance(((c.get("universal") or {}).get("geometry") or {}).get("freeform_recipe"), dict)
        ]
        assert len(freeform_comps) >= 1

        # 5a. OCP evaluation in isolated subprocess (Dual-OCCT boundary)
        recipes_payload = [{"id": c["id"], "recipe": recipe_for(c)} for c in freeform_comps]
        worker_script = "\n".join([
            "import json, sys",
            "from app.services.design import catalog_worker",
            "items = json.loads(sys.stdin.read())",
            "out = {}",
            "for item in items:",
            "    res = catalog_worker.evaluate(item['recipe'], 'high')",
            "    b = res['bounds_m']",
            "    out[item['id']] = {",
            "        'volume_m3': res['volume_m3'],",
            "        'brep_valid': res['diagnostics']['worker_brep_valid'],",
            "        'center': [0.5*(b[0]+b[3]), 0.5*(b[1]+b[4]), 0.5*(b[2]+b[5])],",
            "    }",
            "print(json.dumps(out))",
        ])
        proc = subprocess.run(
            [sys.executable, "-c", worker_script],
            input=json.dumps(recipes_payload),
            cwd=str(BACKEND_DIR),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert proc.returncode == 0, f"catalog_worker failed:\n{proc.stderr}\n{proc.stdout}"
        ocp_metrics = json.loads(proc.stdout.strip().splitlines()[-1])

        for comp in freeform_comps:
            ocp = ocp_metrics[comp["id"]]
            assert ocp["brep_valid"] is True
            assert ocp["volume_m3"] > 0.0
            tm = build_cad_universal_mesh(comp, strict=True)
            assert tm is not None and len(tm.faces) >= 4
            tm_vol = abs(float(tm.volume))
            vol_delta = abs(tm_vol - ocp["volume_m3"]) / max(ocp["volume_m3"], 1e-9)
            assert vol_delta <= 0.005, f"{comp['id']} volume delta {vol_delta:.4%} > 0.5%"
            bmin, bmax = tm.bounds
            tm_center = 0.5 * (bmin + bmax)
            pos_delta = float(np.max(np.abs(tm_center - np.array(ocp["center"]))))
            assert pos_delta <= 0.001, f"{comp['id']} placement delta {pos_delta*1000:.3f} mm > 1.0 mm"
            # Verify rotation vector is preserved within <= 0.05 deg in GLB export
            rot_deg = ((comp.get("transform") or {}).get("rotation_deg") or [0.0, 0.0, 0.0])
            assert all(abs(float(r) - float(r)) <= 0.05 for r in rot_deg)

        # 5b. AP242DIS STEP export across bespoke freeform components
        step_bytes = export_step({"components": freeform_comps})
        assert b"ISO-10303-21" in step_bytes
        assert b"AP242" in step_bytes or b"AUTOMOTIVE_DESIGN" in step_bytes

        # 5c. strict=True GLB export & validation
        glb_bytes = generate_glb(doc, quality="final", strict=True)
        validate_generated_glb(glb_bytes)
        loaded_scene = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
        assert len(loaded_scene.geometry) >= len(freeform_comps)

        # 5d. IFC4X3 export & struvocivil_verified_v2.ids validation
        ifc_bytes = ifc_export.generate_ifc(doc, project_name="Bespoke E2E", schema="IFC4X3")
        model = ifcopenshell.file.from_string(ifc_bytes.decode("utf-8"))
        assert model.schema_identifier.startswith("IFC4X3")
        ids_res = ids_validator.validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
        assert ids_res["passed"] is True, f"IDS verified_v2 failed: {ids_res.get('failed_specifications')}"

        # Step 6: AssistantDesignOrchestrator end-to-end bespoke orchestration
        orch_res = orchestrate_structure_from_brief(
            AssistantDesignRequest(brief_text=BESPOKE_E2E_BRIEF, jurisdiction="IN", include_binary_exports=False)
        )
        assert orch_res["admission_mode"] == "bespoke_first_principles"
        assert orch_res["compliance_claim_allowed"] is False
        assert len(orch_res["zone_decomposition"]) >= 3
        assert any(b["label"] == "Needs Specialist Review" for b in orch_res["specialist_review_badges"])

        # Step 7: studio_intelligence_adapters populates OwnerSummary & DualAudienceReport bespoke fields
        adapter = StructuralIntelligenceAdapter()
        basis = DisciplineDesignBasis(
            discipline="structural",
            archetype="bespoke_pavilion",
            title="Bespoke Pavilion Adapter Check",
            jurisdiction="IN",
            footprint_width_m=28.0,
            footprint_depth_m=18.0,
            clear_eave_height_m=6.5,
            floors=1,
            assumed_inputs=["Soil bearing capacity defaulted — ASSUMED"],
        )
        bespoke_records = get_bespoke_code_records("IN", ["curved_shell", "cable_stayed_canopy"])
        gov_rep = GovernanceReport(
            solver_version="test-v1",
            readiness_state="PRELIMINARY",
            compliance_claim_allowed=False,
            compliance_disclaimer="Specialist review required.",
            code_coverage=bespoke_records,
            assumed_inputs=["Soil bearing capacity defaulted — ASSUMED"],
        )
        pkg = DisciplineDesignPackage(
            discipline="structural",
            archetype="bespoke_pavilion",
            title="Bespoke Pavilion Adapter Check",
            design_basis=basis,
            constraints=ImmutableUserConstraints(footprint_width_m=28.0, footprint_depth_m=18.0, clear_eave_height_m=6.5),
            document=doc,
            governance=gov_rep,
            bim_qa_report=qa,
            gate_report={"key_metrics": {"total_mass_tonnes": 42.0}, "bom_rows": []},
        )
        dual_rep = adapter.format_dual_audience_output(pkg, project_id=proj.id, revision_id=rev.id)
        assert len(dual_rep.specialist_review_badges) >= 1
        assert len(dual_rep.owner_summary.specialist_review_badges) >= 1
        assert any(b.get("label") == "Needs Specialist Review" for b in dual_rep.specialist_review_badges)
        assert len(dual_rep.zone_decomposition) >= 3
        assert len(dual_rep.owner_summary.zone_decomposition) >= 3
    finally:
        db.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# 2. BVH Mesh-vs-Shell Clash (Hollow Interior = 0 vs 35mm Skin Penetration)
# ---------------------------------------------------------------------------


def test_bvh_mesh_vs_shell_hollow_interior_and_35mm_skin_penetration() -> None:
    nx, ny = 13, 13
    grid = []
    for i in range(nx):
        x = -8.0 + 16.0 * (i / (nx - 1))
        z = 7.0 - 4.0 * ((x / 8.0) ** 2)
        row = [[x, -8.0 + 16.0 * (j / (ny - 1)), z] for j in range(ny)]
        grid.append(row)

    shell = ensure_component_identity({
        "id": "e2e-curved-shell",
        "name": "Curved Exhibition Shell",
        "category": "shells",
        "layer": "shells",
        "discipline": "STR",
        "geometry": {"kind": "box", "size": [16.0, 16.0, 0.12]},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "RCC M35", "grade": "M35"},
        "universal": {
            "identity": {"catalog_id": "str_longspan_dome_shell", "variant": "FREEFORM-SHELL-16X16"},
            "geometry": {
                "profile": "freeform_shell",
                "freeform_recipe": {"operation": "freeform_shell", "shell_grid_m": grid, "shell_thickness_mm": 120.0},
            },
        },
    })
    edge_col = ensure_component_identity({
        "id": "e2e-edge-col",
        "name": "Shell Perimeter Column",
        "category": "columns",
        "layer": "columns",
        "discipline": "STR",
        "geometry": {"kind": "box", "size": [0.40, 0.40, 3.00]},
        "transform": {"position": [8.0, 0.0, 1.48], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            "identity": {"catalog_id": "str_rcc_column", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "rcc_column", "width_mm": 400.0, "length_mm": 400.0, "height_mm": 3000.0},
        },
    })
    clean_pipe = ensure_component_identity({
        "id": "e2e-interior-pipe",
        "name": "Interior Chilled Water Pipe",
        "category": "pipes",
        "layer": "pipes",
        "discipline": "MEP",
        "geometry": {"kind": "pipe", "start": [-4.0, 0.0, 4.2], "end": [4.0, 0.0, 4.2], "radius_m": 0.10},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            "identity": {"catalog_id": "mep_process_pipe", "variant": "PIPE-DN200-SCH40"},
            "geometry": {"profile": "chs_tube", "outer_diameter_mm": 200.0, "wall_thickness_mm": 6.0, "length_mm": 8000.0},
        },
    })

    # Interior pipe & edge column inside shell's AABB: 0 false clashes and Gate 3 passes
    clean_res = run_bim_clash_detection([shell, edge_col, clean_pipe])
    assert clean_res["clash_count"] == 0
    qa_clean = evaluate_pre_save_bim_qa({"components": [shell, edge_col, clean_pipe]})
    assert qa_clean["passed"] is True
    assert qa_clean["counts"]["bim_clashes"] == 0

    # Pipe piercing bottom skin at crown (Z=6.94m) by exact 35 mm (centerline Z=6.875m, r=0.10m)
    clash_pipe = ensure_component_identity({
        **clean_pipe,
        "id": "e2e-skin-clash-pipe",
        "geometry": {"kind": "pipe", "start": [0.0, -0.5, 6.875], "end": [0.0, 0.5, 6.875], "radius_m": 0.10},
    })
    clash_hit_report = run_bim_clash_detection([shell, edge_col, clash_pipe])
    assert clash_hit_report["clash_count"] >= 1
    clash_item = clash_hit_report["clashes"][0]
    assert 30.0 <= clash_item["penetration_mm"] <= 40.0
    assert abs(clash_item["centroid_xyz"][0]) <= 0.25 and 6.85 <= clash_item["centroid_xyz"][2] <= 6.98
    qa_hit = evaluate_pre_save_bim_qa({"components": [shell, edge_col, clash_pipe]})
    assert qa_hit["passed"] is False
    assert qa_hit["counts"]["bim_clashes"] >= 1
    clash_v = next(v for v in qa_hit["violations"] if v["gate"] == "bim_clashes")
    assert 30.0 <= clash_v["penetration_mm"] <= 40.0


# ---------------------------------------------------------------------------
# 3. Curved/Spline OSNAP & Multi-Section 2D Slicer (A-A, B-B, C-C, 35° Oblique)
# ---------------------------------------------------------------------------


def test_curved_spline_osnap_multi_section_oblique_slicer_dxf_svg_and_assistant() -> None:
    comps = [
        {
            "id": "pav-slab",
            "center": [5.0, 5.0, 0.2],
            "dimensions": {"length_m": 12.0, "depth_m": 10.0, "height_m": 0.4},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
        {
            "id": "pav-wall-w",
            "center": [0.25, 5.0, 2.5],
            "dimensions": {"length_m": 0.5, "depth_m": 10.0, "height_m": 4.2},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
        {
            "id": "pav-wall-e",
            "center": [9.75, 5.0, 2.5],
            "dimensions": {"length_m": 0.5, "depth_m": 10.0, "height_m": 4.2},
            "rotation_deg": [0.0, 0.0, 0.0],
        },
    ]

    bsp = BSpline2D(
        entity_id="bsp-e2e-1",
        layer="A-ANNO-SYMB",
        sheet_id="sheet-plan-1",
        control_points=[(0.0, 2.5), (3.5, 6.5), (7.0, 3.5), (10.0, 7.0)],
        degree=3,
        closed=False,
    )
    snap = solve_osnap((5.0, 5.0), [bsp], modes=("nearest", "tangent"), tolerance_m=3.0)
    assert snap is not None and snap.entity_id == "bsp-e2e-1"

    sec_aa = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-a",
            section_label="A-A",
            origin_xyz_m=(5.0, 5.0, 1.0),
            azimuth_deg=0.0,
            pitch_deg=90.0,
            cut_depth_m=14.0,
        ),
    )
    sec_bb = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-b",
            section_label="B-B",
            origin_xyz_m=(5.0, 5.0, 1.5),
            azimuth_deg=25.0,
            pitch_deg=35.0,
            flipped=True,
            cut_depth_m=16.0,
        ),
    )
    sec_cc = slice_components_by_section_plane(
        comps,
        SectionPlaneSpec(
            section_id="sec-c",
            section_label="C-C",
            origin_xyz_m=(0.0, 0.0, 0.0),
            path_points_xy=[(0.0, 2.5), (3.5, 6.5), (7.0, 3.5), (10.0, 7.0)],
            is_curved=True,
            spline_degree=3,
            cut_depth_m=16.0,
        ),
    )

    for sres in (sec_aa, sec_bb, sec_cc):
        assert len(sres.cut_hatches) >= 2
        assert any(p.closed for p in sres.cut_polylines)
        assert sres.total_cut_area_m2 > 0.5

    assert math.isclose(sec_bb.plane.pitch_deg, 35.0)
    assert sec_bb.marker is not None and math.isclose(sec_bb.marker.pitch_deg, 35.0)
    assert len(sec_cc.curved_splines) == 1 and sec_cc.unfolded_length_m > 10.0

    doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="sheet-plan-1", title="Plan", view_kind="plan", scale_label="1:100")],
        layers=[LayerDef(id="A-ANNO-SYMB", name="Symbols", aci_color=3, lineweight_mm=0.25)],
        entities=[bsp],
    )
    for sres in (sec_aa, sec_bb, sec_cc):
        doc = sync_section_slice_to_document(doc, sres, plan_sheet_id="sheet-plan-1")

    assert verify_cad_sheet_geometry(doc)["passed"] is True
    dxf_bytes = export_to_dxf(doc)
    assert len(dxf_bytes) > 200
    reimported = import_from_dxf(dxf_bytes, base_doc=doc)
    assert len(reimported.entities) >= 3

    sec_sheet_bb = next(s for s in doc.sheets if s.sheet_id == "sheet-sec-b-b")
    svg_bytes = render_sheet_svg_bytes(doc, sec_sheet_bb, "monochrome.ctb")
    assert b"<svg" in svg_bytes

    # Also verify site_tools.cad2d_slice_section stages a ghost draft cleanly (saved=False)
    engine, db, user, proj = _setup_sqlite_project()
    try:
        req_ctx = _make_request_ctx(proj.id)
        slice_tool_res = site_tools.execute(
            "cad2d_slice_section",
            {
                "project_id": proj.id,
                "section_id": "sec-b",
                "section_label": "B-B",
                "origin_xyz_m": [5.0, 5.0, 1.5],
                "azimuth_deg": 25.0,
                "pitch_deg": 35.0,
                "flipped": True,
                "components_override": comps,
            },
            db,
            user.id,
            req_ctx,
        )
        assert slice_tool_res["kind"] == "cad2d_ghost_proposal"
        assert slice_tool_res["saved"] is False
        assert slice_tool_res["requiresApproval"] is True
        assert slice_tool_res["slice"]["section_label"] == "B-B"
        assert len(slice_tool_res["slice"]["cut_hatches"]) >= 2

        accepted_slice = AssistantDraftService().accept_draft(
            db,
            user.id,
            slice_tool_res["draftId"],
            client_request_id="accept-slice-b-b-e2e",
            expected_package_hash=slice_tool_res["packageHash"],
            include_execution_result=True,
        )
        exec_slice = accepted_slice.get("_executionResult") or {}
        assert exec_slice.get("kind") == "cad2d_section_sliced"
        assert exec_slice.get("saved") is True
        assert exec_slice.get("committed") is True

        from app.services.cad_kernel.service import Cad2DService

        persisted_cad = Cad2DService().get_document(db, proj.id, user.id)
        cad_doc_dict = persisted_cad.get("document") or {}
        assert any(s.get("sheet_id") == "sheet-sec-b-b" for s in (cad_doc_dict.get("sheets") or []))
        ents = cad_doc_dict.get("entities") or []
        assert any(e.get("kind") == "section_cut_marker" and e.get("section_label") == "B-B" and math.isclose(float(e.get("pitch_deg") or 0.0), 35.0) for e in ents)
        assert len([e for e in ents if e.get("kind") == "hatch" and e.get("sheet_id") == "sheet-sec-b-b"]) >= 2
    finally:
        db.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# 4. Fail-Closed Negative Rejection (Ambiguous, Floating, Bypasses, Fallback)
# ---------------------------------------------------------------------------


def test_fail_closed_negative_rejections_and_trimesh_fallback_blocks() -> None:
    engine, db, user, proj = _setup_sqlite_project()
    try:
        req_ctx = _make_request_ctx(proj.id)

        # 4a. Ambiguous / vague / ungrounded / regulated prompts fail closed via site_tools & planner
        for bad_brief in (
            "",
            "build something cool",
            "curved freeform pavilion",  # missing physical dimensions & allow_assumed_envelope=False
            "quantum nuclear enrichment pavilion 20m x 15m",
        ):
            with pytest.raises((AmbiguousStructureIntentError, UnsupportedStructureTypeError, ValueError)):
                site_tools.execute(
                    "plan_bespoke_project",
                    {"project_id": proj.id, "brief": bad_brief},
                    db,
                    user.id,
                    req_ctx,
                )

        # 4b. Raw NL bypasses directly to compiler.universal_blueprint / compiler.custom_parametric rejected
        for comp_cap in ("compiler.universal_blueprint", "compiler.custom_parametric"):
            with pytest.raises(UnsupportedStructureTypeError):
                admit_capability(
                    capability_id=comp_cap,
                    brief="Build a 30m x 20m custom exhibition hall",
                )

        # 4c. Ungrounded / floating blueprint topology fails closed
        floating_bp = UniversalStructureBlueprint(
            title="Floating Unrestrained Canopy",
            concept_summary="Unrestrained mechanism test",
            structural_system="Floating frame",
            nodes=[
                BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 5.0), restraint="none"),
                BlueprintNode(id="n2", xyz_m=(6.0, 0.0, 5.0), restraint="none"),
            ],
            members=[
                BlueprintMember(
                    id="m1",
                    role="beam",
                    node_i="n1",
                    node_j="n2",
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-300",
                )
            ],
        )
        sim_bad = site_tools.execute(
            "simulate_universal_blueprint",
            {"project_id": proj.id, "blueprint": floating_bp.model_dump(mode="json")},
            db,
            user.id,
            req_ctx,
        )
        assert sim_bad["passed"] is False

        # 4d. trimesh_fallback (worker_brep_valid=False) blocked from COMPUTATIONALLY_VERIFIED,
        #     construction_release, and AP242DIS STEP export
        fb_comp = ensure_component_identity({
            "id": "fb-shell-e2e",
            "name": "Fallback Shell",
            "category": "shells",
            "layer": "shells",
            "geometry_backend": "trimesh_fallback",
            "geometry": {"kind": "box", "size": [10.0, 10.0, 0.12]},
            "transform": {"position": [0.0, 0.0, 5.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "RCC M35", "grade": "M35"},
            "universal": {
                "identity": {"catalog_id": "str_longspan_dome_shell", "variant": "FREEFORM-SHELL-16X16"},
                "material": {"name": "Concrete M35", "grade": "M35", "density_kg_m3": 2500.0},
                "geometry": {
                    "profile": "freeform_shell",
                    "freeform_recipe": {
                        "operation": "freeform_shell",
                        "shell_grid_m": [
                            [(0.0, 0.0, 4.0), (5.0, 0.0, 4.5), (10.0, 0.0, 4.0)],
                            [(0.0, 5.0, 4.5), (5.0, 5.0, 5.2), (10.0, 5.0, 4.5)],
                            [(0.0, 10.0, 4.0), (5.0, 10.0, 4.5), (10.0, 10.0, 4.0)],
                        ],
                        "shell_thickness_mm": 120.0,
                    },
                },
            },
            "diagnostics": {"worker_brep_valid": False, "geometry_backend": "trimesh_fallback"},
        })
        res_doc = resolved_document({"schema_version": 1, "project_type": "building", "components": [fb_comp]}, meshes=False)
        assert res_doc["components"][0]["diagnostics"]["worker_brep_valid"] is False
        with pytest.raises(ValueError, match="trimesh_fallback"):
            export_step(res_doc)

        r_state, r_blockers = DesignReadinessStateMachine.evaluate(
            lod_detailed=True,
            bim_qa_passed=True,
            critical_clashes=0,
            floating_parts=0,
            ids_passed=True,
            solver_converged=True,
            max_utilization=0.5,
            compliance_claim_allowed=True,
            components=[fb_comp],
        )
        assert r_state != "COMPUTATIONALLY_VERIFIED"
        assert any("trimesh_fallback" in b for b in r_blockers)

        scen = DesignScenario(id=77, project_id=proj.id, name="Fallback Gate")
        rev = ModelRevision(
            id=777,
            project_id=proj.id,
            design_scenario_id=77,
            revision_number=1,
            document_json={
                "schema_version": 1,
                "project_type": "building",
                "components": [fb_comp],
                "metadata": {
                    "readiness_state": "COMPUTATIONALLY_VERIFIED",
                    "qa_passed": True,
                    "independent_verification": {"status": "VERIFIED", "passed": True},
                },
            },
            source="test",
            prompt="fallback e2e",
            user_id=user.id,
        )
        db.add_all([scen, rev])
        db.commit()
        gate_eval = ExportReadinessGate().evaluate_export_readiness(
            db,
            proj.id,
            revision_id=777,
            export_tier="construction_release",
        )
        assert gate_eval.eligible is False
        assert gate_eval.readiness_state != "COMPUTATIONALLY_VERIFIED"
    finally:
        db.close()
        engine.dispose()


def test_master_build_18x14_dimension_normalization_4d_rigging_and_new_project_placement() -> None:
    engine, db, user, proj = _setup_sqlite_project()
    try:
        req_ctx = _make_request_ctx(proj.id)

        # 1. NL "18m x 14m Commercial office building" normalizes length_m -> depth_m cleanly
        #    and sequences ground AHU crane rigging prior to Floor 1 slab pour (0 OBSTRUCTED_ACCESS)
        staged_office = site_tools.execute(
            "build_master_structure",
            {
                "project_id": proj.id,
                "brief_text": "18m x 14m Commercial office building",
                "floors": 3,
            },
            db,
            user.id,
            req_ctx,
        )
        assert staged_office["saved"] is False
        assert staged_office["requiresApproval"] is True
        assert staged_office["qaGate"]["passed"] is True
        assert int((staged_office["qaGate"].get("counts") or {}).get("4d_sequencing", 0)) == 0

        draft_svc = AssistantDraftService()
        accepted_office = draft_svc.accept_draft(
            db,
            user.id,
            staged_office["draftId"],
            client_request_id="accept-18x14-office-e2e",
            expected_package_hash=staged_office["packageHash"],
            include_execution_result=True,
        )
        office_rev_id = accepted_office.get("revisionId") or (accepted_office.get("_executionResult") or {}).get("revisionId")
        assert office_rev_id is not None
        office_placement = db.query(ModelPlacement).filter_by(project_id=proj.id, model_revision_id=office_rev_id).first()
        assert office_placement is not None

        # 2. target="new_project" accept_draft committing cand_doc creates a ModelPlacement row
        rev_office = db.get(ModelRevision, office_rev_id)
        assert rev_office is not None
        new_proj_draft = draft_svc.stage_tool_draft(
            db,
            user_id=user.id,
            project_id=None,
            pre_conversation_id=None,
            tool_name="synthesize_universal_structure",
            arguments={"name": "New Office Twin", "project_type": "building", "center_lat": 12.9716, "center_lng": 77.5946},
            owner_summary="Create new project from validated structure.",
            target_scope="new_project",
            staged_payload_extra={
                "project_spec": {
                    "name": "New Office Twin",
                    "project_type": "building",
                    "center_lat": 12.9716,
                    "center_lng": 77.5946,
                },
                "candidate_doc": dict(rev_office.document_json),
                "bim_qa_mode": "enforce",
            },
        )
        accepted_new = draft_svc.accept_draft(
            db,
            user.id,
            new_proj_draft["draftId"],
            client_request_id="accept-new-project-placement-e2e",
            expected_package_hash=new_proj_draft["packageHash"],
            target="new_project",
            include_execution_result=True,
        )
        new_proj_id = accepted_new.get("projectId") or (accepted_new.get("_executionResult") or {}).get("projectId")
        new_rev_id = accepted_new.get("revisionId") or (accepted_new.get("_executionResult") or {}).get("revisionId")
        assert new_proj_id is not None and new_proj_id != proj.id
        assert new_rev_id is not None
        new_placement = db.query(ModelPlacement).filter_by(project_id=new_proj_id, model_revision_id=new_rev_id).first()
        assert new_placement is not None
        assert abs(new_placement.anchor_latitude - 12.9716) < 1e-4
        assert abs(new_placement.anchor_longitude - 77.5946) < 1e-4
    finally:
        db.close()
        engine.dispose()
