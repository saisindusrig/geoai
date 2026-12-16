"""Comprehensive end-to-end regression suite for the 6-phase Universal Services Upgrade."""

from __future__ import annotations

import math

import pytest

from app.core.config import settings
from app.services import jobs
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
)
from app.services.design.deliverables_package import (
    build_synchronized_deliverables_package,
    compute_regional_boq,
)
from app.services.design.editable_model import (
    ModelDocumentError,
    apply_component_patch,
    build_ai_edit_preview,
    set_cde_state,
)
from app.services.design.engineering_platform import (
    ProjectEngineeringBrief,
    evaluate_project_engineering,
)
from app.services.design.lod_sequencing_reality import (
    RealityCaptureRequest,
    SurveyPointSample,
    _point_to_box_deviation_mm,
    analyze_reality_capture_deviation,
    build_4d_construction_schedule,
)
from app.services.design.rebar_generator import ReinforcedBeamSpec, generate_reinforced_beam
from app.services.design.structural_frames import RccFrameSpec, generate_rcc_building_frame
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)
from app.services.design.transport_calculations import (
    AviationPavementRequest,
    BridgeDeckScourRequest,
    calculate_aviation_pavement,
    calculate_bridge_deck_and_scour,
)
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_to_components


def _first_id_for_cat(cat_num: int) -> str:
    cat = build_master_structure_catalog()
    item = next(it for it in cat["items"] if it["category_number"] == cat_num)
    return item["registry_id"]


def test_phase1_all_categories_parameter_and_site_context_sensitivity():
    # Site elevation shifts generated components vertically across categories 5..15
    for cnum in (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
        rid = _first_id_for_cat(cnum)
        base = generate_master_structure(rid, {}, site_context={"ground_elevation_m": 0.0})
        length_override = 240.0 if cnum != 15 else 12.0
        elevated = generate_master_structure(rid, {"length_m": length_override}, site_context={"ground_elevation_m": 120.0})
        min_z_base = min(float((c.get("transform") or {}).get("position", [0, 0, 0])[2]) for c in base["components"])
        min_z_elev = min(float((c.get("transform") or {}).get("position", [0, 0, 0])[2]) for c in elevated["components"])
        assert min_z_elev > min_z_base + 50.0, f"Category {cnum} ({rid}) did not translate with site_context ground elevation"

    # Cable-stayed bridge exact stay pitch, A-frame pylon, bearings, bored piles, and rebar check
    bridge = generate_master_structure("STRUC-06-008", {"span_length_m": 40.0})
    comps = {c["id"]: c for c in bridge["components"]}
    pylons = [c for cid, c in comps.items() if cid.startswith("br-pylon-")]
    stays = [c for cid, c in comps.items() if cid.startswith("br-stay-")]
    piles = [c for c in comps.values() if "pile" in str(c.get("category") or "").lower() and "cap" not in str(c.get("category") or "").lower()]
    bearings = [c for c in comps.values() if "bearing" in str(c.get("category") or "").lower()]
    rebars = [c for c in comps.values() if "rebar" in str(c.get("category") or "").lower()]

    assert pylons and all((p.get("universal") or {}).get("identity", {}).get("variant") == "PYLON-AFRAME-45M" for p in pylons)
    assert stays and all(
        any(abs(float(a)) > 5.0 for a in (s.get("transform") or {}).get("rotation_deg", [0, 0, 0])[:2])
        and float(((s.get("universal") or {}).get("quantities") or {}).get("length_m") or 0.0) > 8.0
        for s in stays
    )
    assert any((p.get("universal") or {}).get("identity", {}).get("variant") == "BORED-D600-15M" for p in piles)
    assert len(bearings) >= 2
    assert len(rebars) >= 2


def test_phase2_coupled_patch_resyncs_quantities_sections_openings_and_rebar():
    # 1. Architectural wall thickness patch + AI diff preview
    res = generate_master_structure("STRUC-01-001", {"floors": 1})
    doc = {
        "schema_version": 1,
        "project_id": 1,
        "scenario_id": 1,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": res["components"],
    }
    wall = next(c for c in doc["components"] if c.get("category") == "wall" and not c.get("locked"))
    old_mass = float((wall.get("quantity") or {}).get("mass_kg") or 0.0)
    new_size = list(wall["geometry"]["size"])
    new_size[1] = round(new_size[1] * 2.0, 4)

    preview = build_ai_edit_preview(doc, f"increase {wall['name']} by 25%")
    assert isinstance(preview["diff_preview"], dict)

    patched_doc = apply_component_patch(doc, [{"component_id": wall["id"], "changes": {"geometry": {"kind": "box", "size": new_size}}}])
    patched_wall = next(c for c in patched_doc["components"] if c["id"] == wall["id"])
    assert float(patched_wall["quantity"]["mass_kg"]) > old_mass * 1.5
    assert int((patched_doc.get("metadata") or {}).get("dependency_sync", {}).get("updated_walls", 0)) >= 1

    # 2. Structural host concrete beam resize -> rebar cascade & manual override preservation
    rb = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="b-sync", span_m=5.0, width_m=0.30, depth_m=0.50))
    rb_doc = {
        "schema_version": 1,
        "project_id": 2,
        "scenario_id": 2,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": rb["components"],
    }
    host_b = next(c for c in rb_doc["components"] if c["id"] == "b-sync:host")
    synced = apply_component_patch(
        rb_doc,
        [{"component_id": host_b["id"], "changes": {"geometry": {"kind": "box", "size": [7.5, 0.45, 0.70]}}}],
    )
    assert synced["metadata"]["dependency_sync"]["rebar_synced"] >= 1
    longer_bars = [c for c in synced["components"] if c.get("id") != host_b["id"] and float((c.get("universal") or {}).get("quantities", {}).get("length_m") or 0.0) > 6.5]
    assert len(longer_bars) >= 1


def test_phase3_regional_boq_and_4d_cost_exact_identity():
    bldg = generate_master_structure("STRUC-01-001", {"floors": 2})
    comps = bldg["components"]
    for jur in ("IN", "US", "EU"):
        boq = compute_regional_boq(comps, jur)
        sched = build_4d_construction_schedule(comps, simulation_day=200, jurisdiction=jur)
        assert boq["estimated_cost_usd"] == pytest.approx(sched["time_linked_boq"]["planned_total_cost_usd"], abs=0.01)
        assert boq["estimated_cost_local"] == pytest.approx(sched["time_linked_boq"]["planned_total_cost_local"], abs=0.01)


def test_phase4_unified_engineering_and_civil_calculations():
    br_ok = calculate_bridge_deck_and_scour(BridgeDeckScourRequest(span_length_m=32.0, span_count=3, deck_depth_m=2.0, expansion_capacity_mm=160.0, pile_embedment_m=15.0))
    assert br_ok["bridge_ok"] is True
    br_bad = calculate_bridge_deck_and_scour(BridgeDeckScourRequest(span_length_m=45.0, span_count=8, deck_depth_m=1.1, expansion_capacity_mm=40.0, pile_embedment_m=4.0))
    assert br_bad["bridge_ok"] is False

    av_ok = calculate_aviation_pavement(AviationPavementRequest(slab_thickness_m=0.45))
    assert av_ok["pavement_ok"] is True

    # Frame analysis populates P-Delta & load combos and fails closed under weak SBC
    frame = generate_rcc_building_frame(RccFrameSpec(assembly_id="rcc-p4", bays_x=2, bays_y=2, stories=2))
    doc = {"system": "building", "components": frame["components"], "origin": {"crs": "EPSG:32643"}}
    eval_weak = evaluate_project_engineering(
        doc,
        ProjectEngineeringBrief(jurisdiction="IN", soil_bearing_kpa=30.0, wind_speed_ms=44.0, seismic_zone="Zone III"),
    )
    eval_ok = evaluate_project_engineering(
        doc,
        ProjectEngineeringBrief(jurisdiction="IN", soil_bearing_kpa=280.0, wind_speed_ms=44.0, seismic_zone="Zone III", engineer_name="Er. S. Rao", engineer_license="CE-901", signoff_requested=True),
    )
    str_calc = next(c for c in eval_ok["calculations"] if c["discipline"] == "Structural")
    assert str_calc["metrics"]["p_delta_stability_index"] is not None
    assert eval_weak["signoff_status"] == "PRELIMINARY_MISSING_INPUTS"
    assert eval_ok["signoff_status"] == "SIGNED_OFF"


def test_phase5_ifc4x3_bcf_and_editable_roundtrip():
    br = generate_master_structure("STRUC-06-008", {"span_length_m": 32.0}, site_context={"ground_elevation_m": 42.0})
    doc = {
        "schema_version": 1,
        "project_id": 77,
        "scenario_id": 88,
        "project_type": "bridge",
        "system": "bridge",
        "units": "metric",
        "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 42.0, "heading_deg": 15.0, "crs": "EPSG:32643"},
        "spec": br.get("spec") or {},
        "alignment_summary": br.get("alignment_summary") or {},
        "components": br["components"][:12],
    }

    ifc4x3 = generate_ifc(doc, project_name="Cable Bridge 4X3", schema="IFC4X3")
    text4x3 = ifc4x3.decode("utf-8", errors="replace")
    assert "IFC4X3_ADD2" in text4x3[:1024]
    assert "IFCPROJECTEDCRS" in text4x3
    assert "IFCMAPCONVERSION" in text4x3
    assert "IFCBRIDGE" in text4x3
    assert "IFCALIGNMENT" in text4x3

    pkg = build_synchronized_deliverables_package(
        doc,
        ProjectEngineeringBrief(project_name="Cable Bridge 4X3", jurisdiction="IN", soil_bearing_kpa=240.0, wind_speed_ms=42.0, seismic_zone="Zone III"),
        include_binary_exports=True,
    )
    assert pkg["exports_summary"]["ifc4x3_valid"] is True
    assert pkg["exports_summary"]["bcf_valid"] is True

    imported = parse_ifc_to_components(ifc4x3, discipline="STR", model_prefix="rt4x3", editable=True)
    assert len(imported) >= 8
    assert all(not c["locked"] and isinstance(c.get("universal"), dict) for c in imported)

    target = next(c for c in imported if isinstance((c.get("geometry") or {}).get("size"), list))
    imp_doc = {**doc, "components": imported}
    patched = apply_component_patch(imp_doc, [{"component_id": target["id"], "changes": {"transform": {**target["transform"], "scale": [1.2, 1.0, 1.0]}}}])
    assert patched["components"] is not None


def test_phase6_iso19650_cde_lock_rotated_cylindrical_deviation_and_storage(monkeypatch):
    # 1. ISO 19650 CDE Published container lock
    bldg = generate_master_structure("STRUC-01-001", {"floors": 1})
    doc = {
        "schema_version": 1,
        "project_id": 9,
        "scenario_id": 9,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.5, "lat": 12.9, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": bldg["components"],
        "metadata": {"cde_state": "WIP"},
    }
    pub = set_cde_state(doc, "Published", reviewer="CE-4402")
    assert pub["metadata"]["cde_suitability"] == "A1"
    with pytest.raises(ModelDocumentError, match="frozen"):
        apply_component_patch(pub, [{"component_id": pub["components"][0]["id"], "changes": {"visible": False}}])

    # 2. Rotated box + cylinder deviation math
    rot_box = {
        "id": "rot-col",
        "geometry": {"kind": "box", "size": [4.0, 0.4, 1.0]},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 45.0]},
    }
    s2 = math.sqrt(2.0) * 0.5
    # Point at local (1.8, 0.15, 0.0) inside rotated 4.0 x 0.4 box must have ~0 mm deviation
    _, _, _, d_in = _point_to_box_deviation_mm((1.8 * s2 - 0.15 * s2, 1.8 * s2 + 0.15 * s2, 0.0), rot_box)
    assert d_in < 1.0

    cyl_pier = {
        "id": "cyl-pier",
        "geometry": {"kind": "cylinder", "start": [0.0, 0.0, 0.0], "end": [0.0, 0.0, 5.0], "radius_m": 0.5},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0]},
    }
    _, _, _, d_cyl = _point_to_box_deviation_mm((0.55, 0.0, 2.5), cyl_pier)
    assert d_cyl == pytest.approx(50.0, abs=1.0)

    # 3. Deviation -> Engineering Re-check & LOD 500 RFI gating
    frame = generate_rcc_building_frame(RccFrameSpec(assembly_id="rc-dev", bays_x=2, bays_y=2, stories=1))
    fcomps = frame["components"]
    cols = [c for c in fcomps if "col" in str(c.get("id") or "").lower()]
    c0_p = cols[0]["transform"]["position"]
    c1_p = cols[1]["transform"]["position"]
    rc = analyze_reality_capture_deviation(
        RealityCaptureRequest(
            components=fcomps,
            survey_points=[
                SurveyPointSample(point_id="PT-1", component_id=cols[0]["id"], x_m=c0_p[0], y_m=c0_p[1], z_m=c0_p[2]),
                SurveyPointSample(point_id="PT-2", component_id=cols[1]["id"], x_m=c1_p[0] + 0.85, y_m=c1_p[1], z_m=c1_p[2]),
            ],
            tolerance_mm=25.0,
            soil_bearing_kpa=250.0,
            wind_speed_ms=40.0,
            seismic_zone="Zone III",
        )
    )
    assert rc["out_of_tolerance_count"] == 1
    assert len(rc["rfi_issues"]) >= 1
    assert rc["engineering_recheck"]["performed"] is True
    assert cols[1]["id"] not in rc["verified_lod500_component_ids"]

    # 4. Strict Redis fail-closed check
    monkeypatch.setenv("STRICT_REDIS", "1")
    monkeypatch.setenv("ALLOW_MEMORY_JOBS", "0")
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:63999/0")
    jobs._redis = None
    jobs._redis_checked = False
    try:
        with pytest.raises(RuntimeError, match="Redis job store"):
            jobs._get_redis()
    finally:
        jobs._redis = None
        jobs._redis_checked = False
