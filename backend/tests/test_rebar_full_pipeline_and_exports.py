"""End-to-end integration tests: full building hybrid cages, BBS/CSV/DXF/IFC exports, explode API, and Assistant tool."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.routes.site_assistant import Context
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.main import app
from app.services.assistant import site_tools
from app.services.design.bbs_and_clash import (
    check_internal_rebar_clearances,
    export_bbs_csv,
    generate_bar_bending_schedule,
)
from app.services.design.deliverables_package import build_synchronized_deliverables_package
from app.services.design.editable_model import document_to_geometry_spec, geometry_spec_to_document
from app.services.design.rebar_member_integration import explode_member_cage_to_components
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import LayerFlags, SpecDimensions, UniversalStructuralSpec
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.ifc_export import generate_ifc


client = TestClient(app)


def test_full_building_cages_bbs_deliverables_ifc_dxf_and_explosion() -> None:
    spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        dimensions=SpecDimensions(width_m=12.0, depth_m=10.0, floors=2, floor_height_m=3.5, bay_spacing_m=6.0),
        layers=LayerFlags(include_rebar_detail=True),
    )
    compiled = compile_universal_design(spec)
    project = SimpleNamespace(
        id=99,
        name="RC Rebar Test Tower",
        project_type="building",
        origin_lng=77.6,
        origin_lat=12.97,
        center_lng=77.6,
        center_lat=12.97,
        offset_h_m=0.0,
    )
    scenario = SimpleNamespace(id=5, input_parameters_json={})
    doc = geometry_spec_to_document(project, scenario, compiled["geometry_spec"])

    rebar_objs = [c for c in doc["components"] if c["category"] == "rebar_cages"]
    assert rebar_objs, "Expected full-building rebar cages"
    with_rmodel = [c for c in rebar_objs if isinstance((c.get("metadata") or {}).get("reinforcement_model"), dict)]
    assert len(with_rmodel) == len(rebar_objs), "Every batched cage/mat should embed a typed reinforcement_model"

    col_cages = [c for c in rebar_objs if c["name"].startswith("col_rebar_")]
    assert col_cages and col_cages[0]["metadata"]["rebar_bar_count"] == 8

    # Traceable BBS + CSV export directly from full-structure document
    bbs = generate_bar_bending_schedule(doc["components"], code_profile_id="IN_IS456_2000_IS13920_2016")
    assert bbs["total_weight_kg"] > 500.0
    assert bbs["total_bar_segments"] > 20
    assert all("shape_diagram_svg" in row for row in bbs["rows"])
    csv_text = export_bbs_csv(bbs)
    assert "BarMark" in csv_text and "MandrelDiaMm" in csv_text

    # Clearance & Validation audit works end-to-end on full building
    audit = check_internal_rebar_clearances(doc["components"], code_profile_id="IN_IS456_2000_IS13920_2016")
    assert audit["release_status"] == "BLOCKED"  # no approved forces supplied on conceptual building
    assert audit["validation_summary"]["passed"] > 5

    # Explode first column cage into individual inspectable EditableModelComponent bars (idempotent)
    first_col_id = str(col_cages[0]["id"])
    exploded = explode_member_cage_to_components(doc, first_col_id)
    assert exploded["exploded_count"] >= 10
    doc_after = exploded["updated_document"]
    assert len(doc_after["components"]) == len(doc["components"]) + exploded["exploded_count"]
    exploded_again = explode_member_cage_to_components(doc_after, first_col_id)
    assert exploded_again["exploded_count"] == 0  # no duplicate bars created

    # IFC4 & DXF exports contain CodeProfile + BBS_SCHEDULE
    ifc_bytes = generate_ifc(doc_after, project_name="RC Rebar Test Tower")
    ifc_str = ifc_bytes.decode("utf-8", errors="replace")
    assert "Pset_StruvoCivil_UniversalComponent" in ifc_str
    assert "CodeProfileId" in ifc_str
    assert "ReinforcementCodeProfile" in ifc_str

    exp_spec = document_to_geometry_spec(doc_after)
    dxf_bytes = generate_dxf(exp_spec, project_name="RC Test", include_ga_sheet=True)
    dxf_str = dxf_bytes.decode("ascii", errors="replace")
    assert "BBS_SCHEDULE" in dxf_str
    assert "BAR BENDING SCHEDULE" in dxf_str

    # Synchronized deliverables package populates rebar_schedule & full binary exports (IFC4, GLB, DXF, BCF, STEP)
    pkg = build_synchronized_deliverables_package(doc_after)
    assert pkg["rebar_schedule"] is not None
    assert pkg["rebar_schedule"]["total_weight_kg"] > 500.0
    assert pkg["exports_summary"]["ifc4_valid"] is True
    assert pkg["exports_summary"]["glb_valid"] is True
    assert pkg["exports_summary"]["step_ap242"] is True


def test_catalog_detailing_endpoints_and_explode_route() -> None:
    prof_res = client.get("/api/catalog/detailing/code-profiles")
    assert prof_res.status_code == 200
    assert len(prof_res.json()["profiles"]) == 4

    calc_res = client.post(
        "/api/catalog/detailing/calc-anchorage-seismic",
        json={
            "code_profile_id": "US_ACI318_25_CRSI_31",
            "concrete_grade": "C35",
            "rebar_grade": "Gr60",
            "bar_dia_mm": 22.0,
            "member_type": "column",
            "seismic_zone": "IV",
        },
    )
    assert calc_res.status_code == 200
    assert calc_res.json()["tension"]["development_length_ld_mm"] > 400.0

    gen_res = client.post(
        "/api/catalog/detailing/generate",
        json={"kind": "shear_wall", "spec": {"assembly_id": "api-sw-1", "seismic_zone": "IV"}},
    )
    assert gen_res.status_code == 200
    comps = gen_res.json()["components"]
    assert len(comps) > 8

    doc = {"schema_version": 1, "project_id": 1, "scenario_id": 1, "components": comps}
    val_res = client.post(
        "/api/catalog/detailing/validate",
        json={"document": doc, "code_profile_id": "IN_IS456_2000_IS13920_2016", "seismic_zone": "IV"},
    )
    assert val_res.status_code == 200
    assert val_res.json()["release_status"] == "BLOCKED"

    exp_res = client.post(
        "/api/catalog/detailing/bbs-export",
        json={"document": doc, "code_profile_id": "IN_IS456_2000_IS13920_2016"},
    )
    assert exp_res.status_code == 200
    assert "BarMark" in exp_res.json()["csv"]

    # Pre-pour Hold-Point route verification (revision mismatch -> False, matching revision -> True)
    hp_stale = client.post(
        "/api/catalog/detailing/hold-point",
        json={
            "document": doc,
            "code_profile_id": "IN_IS456_2000_IS13920_2016",
            "design_revision": 2,
            "hold_points": [
                {
                    "hold_point_id": "hp-1",
                    "stage": "before_closing_formwork",
                    "member_id": "api-sw-1",
                    "approved_revision_id": 1,
                    "status": "PASSED",
                    "inspector": "QA-1",
                }
            ],
        },
    )
    assert hp_stale.status_code == 200
    assert hp_stale.json()["hold_points_ready"] is False

    hp_res = client.post(
        "/api/catalog/detailing/hold-point",
        json={
            "document": doc,
            "code_profile_id": "IN_IS456_2000_IS13920_2016",
            "design_revision": 2,
            "hold_points": [
                {
                    "hold_point_id": "hp-1",
                    "stage": "before_closing_formwork",
                    "member_id": "api-sw-1",
                    "approved_revision_id": 2,
                    "status": "PASSED",
                    "inspector": "QA-1",
                }
            ],
        },
    )
    assert hp_res.status_code == 200
    hp_body = hp_res.json()
    assert hp_body["release_status"] == "BLOCKED"
    assert hp_body["hold_points_ready"] is True

    # Explode Member FastAPI route verification (full-building column cage + idempotent repeat)
    spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        dimensions=SpecDimensions(width_m=10.0, depth_m=8.0, floors=1, floor_height_m=3.5, bay_spacing_m=5.0),
        layers=LayerFlags(include_rebar_detail=True),
    )
    compiled = compile_universal_design(spec)
    proj = SimpleNamespace(
        id=101,
        name="Explode Route Building",
        project_type="building",
        origin_lng=77.6,
        origin_lat=12.97,
        center_lng=77.6,
        center_lat=12.97,
        offset_h_m=0.0,
    )
    bldg_doc = geometry_spec_to_document(proj, SimpleNamespace(id=11, input_parameters_json={}), compiled["geometry_spec"])
    col_cages = [c for c in bldg_doc["components"] if c["category"] == "rebar_cages" and c["name"].startswith("col_rebar_")]
    assert col_cages

    ex_res = client.post(
        "/api/catalog/detailing/explode-member",
        json={"document": bldg_doc, "member_component_id": str(col_cages[0]["id"])},
    )
    assert ex_res.status_code == 200
    ex_body = ex_res.json()
    assert ex_body["exploded_count"] >= 10
    assert ex_body["components"][0]["universal"]["geometry"]["code_profile_id"]

    ex_again = client.post(
        "/api/catalog/detailing/explode-member",
        json={"document": ex_body["updated_document"], "member_component_id": str(col_cages[0]["id"])},
    )
    assert ex_again.status_code == 200
    assert ex_again.json()["exploded_count"] == 0


def test_assistant_audit_reinforcement_and_inspect_release_gate(db_session) -> None:
    user = User(email="rebar_assistant@test.com", name="Structural Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="Rebar Audit Tower", project_type="building")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        dimensions=SpecDimensions(width_m=12.0, depth_m=10.0, floors=2, floor_height_m=3.5, bay_spacing_m=6.0),
        layers=LayerFlags(include_rebar_detail=True),
    )
    compiled = compile_universal_design(spec)
    scen = DesignScenario(project_id=project.id, name="Rebar Audit", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)

    doc = geometry_spec_to_document(project, scen, compiled["geometry_spec"])
    rev = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc)
    db_session.add(rev)
    db_session.commit()
    db_session.refresh(rev)

    from types import SimpleNamespace
    ctx = SimpleNamespace(page="/dashboard", project_id=project.id, revision_id=rev.id, selected_ids=[], dirty=False, request_id="test-req-univ-1")
    audit_out = site_tools.execute(
        "audit_reinforcement",
        {"project_id": project.id, "code_profile_id": "IN_IS456_2000_IS13920_2016", "seismic_zone": "IV"},
        db_session,
        user.id,
        ctx,
    )
    assert audit_out["projectId"] == project.id
    assert audit_out["revisionId"] == rev.id
    assert audit_out["releaseStatus"] == "BLOCKED"
    assert audit_out["blockingReasons"]
    assert audit_out["validationSummary"]["passed"] > 5
    bbs_summary = audit_out["barBendingSchedule"]
    assert bbs_summary["uniqueMarks"] >= 3
    assert bbs_summary["totalWeightKg"] > 500.0
    assert len(bbs_summary["bars"]) == min(30, bbs_summary["uniqueMarks"])

    insp = site_tools.execute(
        "inspect_3d_model",
        {"project_id": project.id},
        db_session,
        user.id,
        ctx,
    )
    assert insp["rebarClearanceAudit"]["release_status"] == "BLOCKED"
    assert any("Rebar Release Gate BLOCKED" in iss for iss in insp["issues"])


def test_varied_member_rebar_shapes_and_assistant_universal_library_tools(db_session) -> None:
    user = User(email="univ_lib_assistant@test.com", name="Structural Lead", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="Universal Library RC Tower", project_type="building")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        dimensions=SpecDimensions(width_m=12.0, depth_m=10.0, floors=2, floor_height_m=3.5, bay_spacing_m=6.0),
        layers=LayerFlags(include_rebar_detail=True),
    )
    compiled = compile_universal_design(spec)
    scen = DesignScenario(project_id=project.id, name="Varied Rebar Shapes", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)

    doc = geometry_spec_to_document(project, scen, compiled["geometry_spec"])
    comps = doc["components"]

    # 1. Generated 3D building automatically uses varied rebar/stirrup/mesh shapes (not one single cage pattern)
    beam_cages = [c for c in comps if c["name"].startswith("beam_x_rebar_")]
    assert beam_cages
    beam_rm = beam_cages[0]["metadata"]["reinforcement_model"]
    beam_roles = {b["bar_role"] for b in beam_rm["bars"]}
    assert "shear_bent_up" in beam_roles
    assert "crosstie" in beam_roles
    assert any(b["shape_code"] == "21" for b in beam_rm["bars"])
    assert "det.rebar.cranked_shear" in beam_cages[0]["metadata"]["universal_catalog_refs"]

    col_cages = [c for c in comps if c["name"].startswith("col_rebar_")]
    assert col_cages
    col_marks = {b["bar_mark"] for b in col_cages[0]["metadata"]["reinforcement_model"]["bars"]}
    assert {"S-01", "S-03", "CT-01"}.issubset(col_marks)

    slab_mats = [c for c in comps if c["name"].startswith("slab_rebar_")]
    assert slab_mats
    assert any(m["metadata"].get("u_hairpin_edge_closures", 0) >= 4 for m in slab_mats)
    assert any(m["metadata"].get("bar_chairs_included") is True for m in slab_mats)
    assert any(
        b["bar_role"] == "slab_edge_u" and b["shape_code"] == "21"
        for m in slab_mats
        for b in m["metadata"]["reinforcement_model"]["bars"]
    )

    rev = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc)
    db_session.add(rev)
    db_session.commit()
    db_session.refresh(rev)
    from types import SimpleNamespace
    ctx = SimpleNamespace(page="/dashboard", project_id=project.id, revision_id=rev.id, selected_ids=[], dirty=False, request_id="test-req-univ-1")

    # 2. Assistant read-only search_universal_library across detailing & hardware
    srch_rebar = site_tools.execute("search_universal_library", {"query": "cranked", "domain": "detailing"}, db_session, user.id, ctx)
    assert any(it["catalog_id"] == "det.rebar.cranked_shear" for it in srch_rebar["items"])
    srch_hw = site_tools.execute("search_universal_library", {"query": "ISO 4014", "domain": "hardware"}, db_session, user.id, ctx)
    assert any(it["catalog_id"] == "hw.bolt.hsfg_hex" for it in srch_hw["items"])

    # 3. Review gating + insertion of Universal Component array into ModelRevision
    prop = site_tools.dispatch_model_tool(
        "insert_universal_component",
        {
            "project_id": project.id,
            "catalog_id": "det.rebar.cranked_shear",
            "variant_id": "CR16-2400x350",
            "position_m": [1.0, 2.0, 3.0],
            "array_count": 3,
            "array_step_m": [0.0, 0.25, 0.0],
            "code_profile_id": "IN_IS456_2000_IS13920_2016",
        },
        db_session,
        user.id,
        ctx,
    )
    assert prop["kind"] == "review_proposal" and prop["requiresApproval"] is True

    ins_res = site_tools.execute(
        "insert_universal_component",
        prop["arguments"],
        db_session,
        user.id,
        ctx,
    )
    assert ins_res["kind"] == "model_updated"
    assert ins_res["addedCount"] == 3
    assert ins_res["revisionNumber"] == 2
    rev2 = db_session.get(ModelRevision, ins_res["revisionId"])
    added_cr = [c for c in rev2.document_json["components"] if c["id"] in ins_res["addedComponentIds"]]
    assert len(added_cr) == 3
    assert all(c["universal"]["geometry"]["profile"] == "cranked_bar" for c in added_cr)

    # 4. Explode batched beam cage (containing 45-deg cranked bar, U-hooks, crossties & 135-deg stirrups) & verify IFC4 export
    ctx2 = SimpleNamespace(page="/dashboard", project_id=project.id, revision_id=rev2.id, selected_ids=[], dirty=False, request_id="test-req-univ-2")
    exp_prop = site_tools.dispatch_model_tool(
        "explode_rebar_cage",
        {"project_id": project.id, "member_component_id": str(beam_cages[0]["id"])},
        db_session,
        user.id,
        ctx2,
    )
    assert exp_prop["kind"] == "review_proposal"
    exp_res = site_tools.execute("explode_rebar_cage", exp_prop["arguments"], db_session, user.id, ctx2)
    assert exp_res["kind"] == "model_updated"
    assert exp_res["addedCount"] >= 20
    rev3 = db_session.get(ModelRevision, exp_res["revisionId"])
    ifc_bytes = generate_ifc(rev3.document_json, project_name="Universal Rebar Tower")
    ifc_text = ifc_bytes.decode("utf-8", errors="replace")
    assert "Pset_StruvoCivil_UniversalComponent" in ifc_text
    assert "CodeProfileId" in ifc_text
    assert "ReinforcementCodeProfile" in ifc_text
