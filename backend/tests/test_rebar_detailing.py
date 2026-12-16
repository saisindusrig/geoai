"""Tests for Plan 02 — Reinforcement, Prestressing, Concrete Interfaces, BBS Benchmarks & Host Sync."""

import math
from fastapi.testclient import TestClient

from app.domain.universal_component import UniversalGeometryMeta, compute_bar_cut_length_m
from app.main import app
from app.services.design.bbs_and_clash import (
    check_internal_rebar_clearances,
    generate_bar_bending_schedule,
    sync_reinforcement_to_host,
)
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    validate_document,
)
from app.services.design.rebar_catalog import build_detailing_component
from app.services.design.rebar_generator import (
    ConcreteJointInterfaceSpec,
    PrestressedGirderSpec,
    ReinforcedBeamSpec,
    ReinforcedColumnSpec,
    ReinforcedPileCapSpec,
    ReinforcedSlabSpec,
    generate_concrete_joint_interface,
    generate_prestressed_girder,
    generate_reinforced_beam,
    generate_reinforced_column,
    generate_reinforced_pile_cap,
    generate_reinforced_slab,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _wrap_doc(components):
    return {
        "schema_version": 1,
        "project_id": 201,
        "scenario_id": 301,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": components,
        "metadata": {"source": "manual_edit", "frame": "local_enu_meters"},
    }


def test_all_five_structural_elements_and_joint_interface_generate_cleanly():
    beam = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="bm-1"))
    col_rect = generate_reinforced_column(ReinforcedColumnSpec(assembly_id="col-r", shape="rectangular"))
    col_circ = generate_reinforced_column(ReinforcedColumnSpec(assembly_id="col-c", shape="circular"))
    slab = generate_reinforced_slab(ReinforcedSlabSpec(assembly_id="slb-1"))
    pcap = generate_reinforced_pile_cap(ReinforcedPileCapSpec(assembly_id="pcap-1"))
    girder = generate_prestressed_girder(PrestressedGirderSpec(assembly_id="pt-1", include_opening=True))
    joint = generate_concrete_joint_interface(ConcreteJointInterfaceSpec(assembly_id="jnt-1"))

    # Every element has individually inspectable children linked to host
    assert len(beam["components"]) > 20
    assert any(c["universal"]["geometry"]["profile"] == "stirrup" for c in beam["components"])
    assert any(c["universal"]["geometry"]["profile"] == "coupler" for c in col_rect["components"])
    assert any(c["universal"]["geometry"]["profile"] == "spiral" for c in col_circ["components"])
    assert any(c["universal"]["geometry"]["profile"] == "bar_chair" for c in slab["components"])
    assert any(c["universal"]["construction"]["assembly_role"] == "column_starter_dowel" for c in pcap["components"])
    assert any(c["universal"]["geometry"]["profile"] == "pt_tendon" for c in girder["components"])
    assert any(c["universal"]["geometry"]["profile"] == "pt_anchorage" for c in girder["components"])
    assert any(c["universal"]["construction"]["assembly_role"] == "opening_trimmer" for c in girder["components"])
    assert any(c["universal"]["geometry"]["profile"] == "waterstop" for c in joint["components"])
    assert any(c["universal"]["geometry"]["profile"] == "dowel" for c in joint["components"])

    for label, res in [("beam", beam), ("col_rect", col_rect), ("col_circ", col_circ), ("slab", slab), ("pcap", pcap), ("girder", girder)]:
        doc = _wrap_doc(res["components"])
        assert validate_document(doc, project_id=201, scenario_id=301, project_type="building") == [], f"{label} validation failed"
        clearance = check_internal_rebar_clearances(res["components"])
        assert clearance["passed"] is True, f"{label} clearance failed: {clearance}"


def test_bbs_against_independent_hand_calculated_reference_examples():
    """Verify IS 2502 / BS 8666 cut lengths and steel mass against independent hand calculations."""
    # Reference 1: 10 straight T20 bars x 6.000 m
    # Expected cut length = 6.000 m; total length = 60.0 m; unit wt = 20^2 / 162.2 = 2.46609 kg/m -> 147.97 kg
    straight_bar = build_detailing_component(
        "det.rebar.longitudinal",
        component_id="ref-straight-t20",
        variant_id="T20",
        centerline_m=[(0.0, 0.0, 0.0), (6.0, 0.0, 0.0)],
        bar_mark="REF-01",
        shape_code="00",
        count=10,
    )
    # Reference 2: 4 L-bars T16 (1.500 m + 0.500 m legs = 2.000 m outer polyline)
    # One 90-deg bend deduction = 1.0 * 16 mm = 0.016 m -> Cut length = 1.984 m
    # Weight = 4 * 1.984 * (16^2 / 162.2) = 12.525 kg
    l_bar = build_detailing_component(
        "det.rebar.bent_l_u",
        component_id="ref-lbar-t16",
        variant_id=None,
        custom_dimensions={"diameter_mm": 16.0},
        centerline_m=[(0.0, 0.0, 0.5), (0.0, 0.0, 0.0), (1.5, 0.0, 0.0)],
        bar_mark="REF-02",
        shape_code="11",
        count=4,
    )
    cut_l = compute_bar_cut_length_m(UniversalGeometryMeta.model_validate(l_bar["universal"]["geometry"]))
    assert math.isclose(cut_l, 1.984, abs_tol=0.002)

    bbs = generate_bar_bending_schedule([straight_bar, l_bar], steel_grade="Fe500D")
    ref_weight_straight = 60.0 * (400.0 / 162.2)
    ref_weight_lbar = 4.0 * 1.984 * (256.0 / 162.2)
    expected_total_kg = ref_weight_straight + ref_weight_lbar
    assert math.isclose(bbs["total_weight_kg"], expected_total_kg, rel_tol=0.003)

    # Check calculate_revision_impact credits modeled rebar cleanly instead of heuristic 110 kg/m3
    beam = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="bm-qty"))
    beam_bbs = generate_bar_bending_schedule(beam["components"])
    impact = calculate_revision_impact(_wrap_doc(beam["components"]))
    assert math.isclose(impact["quantities"]["rebar_kg"], beam_bbs["total_weight_kg"], rel_tol=0.01)


def test_clearance_violation_pt_clash_and_opening_clash_detection():
    # 1. Cover violation: bar placed only 10mm from beam surface (< 30mm code min)
    beam = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="bm-cov", cover_m=0.04))
    bad_bar = build_detailing_component(
        "det.rebar.longitudinal",
        component_id="bm-cov:bad-cover-bar",
        variant_id="T20",
        position_m=(0.0, 0.165, 1.5),  # beam width 0.35m -> hy=0.175m -> clear cover only ~0mm!
        centerline_m=[(-2.5, 0.0, 0.0), (2.5, 0.0, 0.0)],
        host_component_id="bm-cov:host",
        cover_m=0.01,
    )
    res_cov = check_internal_rebar_clearances(beam["components"] + [bad_bar])
    assert res_cov["passed"] is False
    assert len(res_cov["cover_violations"]) >= 1

    # 2. PT tendon vs rebar clash (< 15 mm clearance)
    pt_duct = build_detailing_component(
        "det.pt.duct",
        component_id="clash-duct",
        variant_id="RND-85",
        centerline_m=[(-5.0, 0.0, 0.0), (5.0, 0.0, 0.0)],
    )
    clashing_rebar = build_detailing_component(
        "det.rebar.longitudinal",
        component_id="clash-bar",
        variant_id="T20",
        centerline_m=[(0.0, -0.5, 0.0), (0.0, 0.5, 0.0)],
    )
    res_pt = check_internal_rebar_clearances([pt_duct, clashing_rebar])
    assert res_pt["passed"] is False
    assert res_pt["pt_rebar_clashes"] >= 1

    # 3. Non-trimmer bar passing straight through opening blockout
    sleeve = build_detailing_component(
        "det.opening.sleeve_blockout",
        component_id="op-1",
        variant_id="SLV-R250-400",
        centerline_m=[(0.0, -0.25, 0.0), (0.0, 0.25, 0.0)],
    )
    thru_bar = build_detailing_component(
        "det.rebar.longitudinal",
        component_id="thru-bar",
        variant_id="T16",
        centerline_m=[(0.0, 0.0, -0.5), (0.0, 0.0, 0.5)],
    )
    res_op = check_internal_rebar_clearances([sleeve, thru_bar])
    assert res_op["passed"] is False
    assert len(res_op["opening_clashes"]) >= 1


def test_host_edit_sync_preserves_approved_override_and_flags_conflict():
    beam = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="bm-sync", span_m=6.0, width_m=0.35, depth_m=0.60))
    doc = _wrap_doc(beam["components"])

    # Engineer manually overrides bottom bar #1 to T25 and approves it
    for comp in doc["components"]:
        if comp["id"] == "bm-sync:bot-bar-1":
            comp["universal"]["geometry"]["diameter_mm"] = 25.0
            comp["universal"]["geometry"]["override_approved"] = True
            comp["universal"]["engineering"]["override_approved"] = True
            comp["metadata"]["override_approved"] = True
            break

    # Resize host beam modestly deeper & longer: non-overridden bars/stirrups adapt, override stays preserved cleanly
    host = doc["components"][0]
    host["geometry"]["size"] = [8.0, 0.40, 0.80]
    synced = sync_reinforcement_to_host(doc, host_component_id=host["id"])
    assert synced["synced_count"] > 10
    assert "bm-sync:bot-bar-1" in synced["preserved_overrides"]
    assert synced["override_conflicts"] == []

    doc2 = synced["document"]
    kept_bar = next(c for c in doc2["components"] if c["id"] == "bm-sync:bot-bar-1")
    top_bar = next(c for c in doc2["components"] if c["id"] == "bm-sync:top-bar-1")
    assert kept_bar["universal"]["geometry"]["diameter_mm"] == 25.0
    assert kept_bar["universal"]["engineering"]["engineering_status"] == "override_approved"
    # Non-overridden top bar stretched to new 8.0m span (~7.92m between covers)
    assert top_bar["universal"]["quantities"]["length_m"] > 7.5

    # Now shrink host beam shallowly (depth 0.80m -> 0.25m) so preserved bar #1 (still at old z) violates host envelope -> flags conflict
    doc2["components"][0]["geometry"]["size"] = [8.0, 0.40, 0.25]
    conflict_sync = sync_reinforcement_to_host(doc2, host_component_id=host["id"])
    assert len(conflict_sync["override_conflicts"]) == 1
    flagged_bar = next(c for c in conflict_sync["document"]["components"] if c["id"] == "bm-sync:bot-bar-1")
    assert flagged_bar["universal"]["engineering"]["engineering_status"] == "host_edit_conflict"
    assert flagged_bar["universal"]["engineering"]["conflict_reason"]


def test_detailing_glb_ifc_export_and_api_routes():
    girder = generate_prestressed_girder(PrestressedGirderSpec(assembly_id="pt-exp", span_m=16.0, include_opening=True))
    doc = _wrap_doc(girder["components"])

    glb = generate_glb(document_to_geometry_spec(doc), quality="final")
    assert glb[:4] == b"glTF"
    assert len(glb) > 4000

    ifc_text = generate_ifc(doc).decode("utf-8")
    assert "IFCREINFORCINGBAR" in ifc_text
    assert "IFCTENDON" in ifc_text
    assert "IFCTENDONANCHOR" in ifc_text
    assert "BarMark" in ifc_text
    assert "ShapeCode" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/detailing", params={"family": "prestressing"})
    assert r_cat.status_code == 200
    assert len(r_cat.json()["items"]) >= 3

    r_gen = client.post("/api/catalog/detailing/generate", json={"kind": "slab", "spec": {"assembly_id": "api-slab"}})
    assert r_gen.status_code == 200
    comps = r_gen.json()["components"]
    assert len(comps) > 20

    r_audit = client.post("/api/catalog/detailing/audit-bbs", json={"document": _wrap_doc(comps)})
    assert r_audit.status_code == 200
    assert r_audit.json()["bbs"]["total_weight_kg"] > 0
    assert r_audit.json()["clearance"]["passed"] is True
