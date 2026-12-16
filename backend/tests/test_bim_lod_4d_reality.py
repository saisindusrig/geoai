"""Tests for Plan 09 — BIMForum LOD 2025, Extended Coordination, 4D Sequencing & Reality Capture."""

from __future__ import annotations

from copy import deepcopy

from fastapi.testclient import TestClient

from app.core.coverage_registry import load_coverage_registry
from app.main import app
from app.services.design.arch_generator import ResidentialBuildingSpec, generate_residential_building
from app.services.design.lod_sequencing_reality import (
    RealityCaptureRequest,
    SurveyPointSample,
    analyze_reality_capture_deviation,
    audit_extended_bim_coordination,
    build_4d_construction_schedule,
    evaluate_lod_status,
    record_lod_tbd,
    set_viewport_resolution,
)
from app.services.design.mep_routing import BuildingMepfSpec, generate_coordinated_building_mepf
from app.services.design.temp_works_catalog import build_temp_works_catalog, list_temp_works_catalog
from app.services.exports.ifc_export import generate_ifc


def test_collection_8_and_12_coverage_promotion_and_temp_works():
    cat = list_temp_works_catalog()
    assert cat["total_items"] == 4
    assert {f["id"] for f in cat["families"]} == {"temp_formwork", "temp_scaffolding", "temp_site_plant"}

    reg = load_coverage_registry()
    by_id = {e["registry_id"]: e for e in reg["entries"]}
    for cid in (
        "COMP-C08-001",
        "COMP-C08-002",
        "COMP-C08-003",
        "COMP-C08-004",
        "COMP-C08-005",
        "COMP-C08-006",
        "COMP-C12-001",
        "COMP-C12-002",
        "COMP-C12-003",
    ):
        assert by_id[cid]["implementation_status"] == "implemented_generator"
        assert by_id[cid]["target_plan"] == "PLAN_09"


def test_lod2025_tbd_and_viewport_resolution_invariance():
    bldg = generate_residential_building(ResidentialBuildingSpec(floors=2))
    comps = bldg["components"]
    assert len(comps) > 5

    # Set element 0 to LOD 200 (gap vs requested) and record a TBD requirement
    comps[0]["universal"]["bim"]["requested_lod"] = 350
    comps[0]["universal"]["bim"]["achieved_lod"] = 200
    comps = record_lod_tbd(comps, comps[1]["id"], "Embed cast-in acoustic isolator spec", "BIMForum 2025 B2010 TBD")

    before = evaluate_lod_status(comps)
    assert before["tbd_count"] == 1
    assert before["lod_gap_count"] >= 1

    # Switch viewport resolution across simplified -> standard -> detailed
    for res in ("simplified", "standard", "detailed"):
        switched = set_viewport_resolution(comps, res)  # type: ignore[arg-type]
        after = switched["lod_summary"]
        assert switched["render_resolution"] == res
        assert after["counts_by_achieved_lod"] == before["counts_by_achieved_lod"]
        assert after["engineering_totals"] == before["engineering_totals"]


def test_extended_bim_coordination_detects_duplicates_disconnected_and_clashes():
    # Combine structural frame component + conflicting wall + duplicate + disconnected orphan
    bldg = generate_residential_building(ResidentialBuildingSpec(floors=1))
    comps = list(bldg["components"][:6])

    dup = deepcopy(comps[0])
    dup["id"] = "dup-col-clone"
    comps.append(dup)

    orphan = deepcopy(comps[1])
    orphan["id"] = "orphan-door-missing-host"
    orphan["universal"]["connections"]["host_component_id"] = "non-existent-wall-99"
    orphan["transform"]["position"] = [95.0, 95.0, 0.0]
    comps.append(orphan)

    res = audit_extended_bim_coordination(comps)
    assert res["passed"] is False
    assert res["summary"]["duplicate_count"] >= 1
    assert res["summary"]["disconnected_count"] >= 1

    # Clean up duplicate & fix host reference -> passes duplicate & disconnected checks
    cleaned = [c for c in comps if c["id"] not in ("dup-col-clone", "orphan-door-missing-host")]
    res_clean = audit_extended_bim_coordination(cleaned)
    assert res_clean["summary"]["duplicate_count"] == 0
    assert res_clean["summary"]["disconnected_count"] == 0


def test_4d_construction_sequencing_temp_works_strike_and_time_linked_boq():
    bldg = generate_residential_building(ResidentialBuildingSpec(floors=2))
    mep = generate_coordinated_building_mepf(BuildingMepfSpec(floors=2))
    tw_cat = build_temp_works_catalog()
    formwork_tpl = tw_cat["items"][0]["variants"][0]
    tw_comp = {
        "id": "tw-formwork-bay-1",
        "name": "Mivan Formwork Bay",
        "category": "temporary_formwork",
        "material_family": "steel",
        "transform": {"position": [0.0, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "geometry": {"kind": "box", "size": [0.6, 0.6, 2.4]},
        "universal": formwork_tpl["universal_template"],
    }
    combined = [*bldg["components"], *mep["components"][:4], tw_comp]

    s_day20 = build_4d_construction_schedule(combined, simulation_day=20)
    s_day55 = build_4d_construction_schedule(combined, simulation_day=55)
    s_end = build_4d_construction_schedule(combined, simulation_day=90)

    # Formwork is active at Day 20 (install=12, removal=26) and stripped by Day 55!
    assert "tw-formwork-bay-1" in s_day20["visibility_at_day"]["active_component_ids"]
    assert "tw-formwork-bay-1" in s_day55["visibility_at_day"]["stripped_temporary_ids"]

    # Monotonic cumulative completed BOQ cost S-curve
    assert s_end["time_linked_boq"]["completed_cost_usd"] >= s_day55["time_linked_boq"]["completed_cost_usd"]
    assert s_day55["time_linked_boq"]["completed_cost_usd"] >= s_day20["time_linked_boq"]["completed_cost_usd"]
    assert len(s_end["critical_path_component_ids"]) >= 1


def test_reality_capture_deviation_lod500_promotion_ifc4_and_api_routes():
    bldg = generate_residential_building(ResidentialBuildingSpec(floors=1))
    comps = bldg["components"][:4]
    c0_pos = comps[0]["transform"]["position"]
    c1_pos = comps[1]["transform"]["position"]

    # Point 1 matches C0 face within tolerance (5mm), Point 2 is displaced by 120mm (out of 25mm tol)
    pts = [
        SurveyPointSample(point_id="LIDAR-01", component_id=comps[0]["id"], x_m=c0_pos[0], y_m=c0_pos[1], z_m=c0_pos[2]),
        SurveyPointSample(point_id="LIDAR-02", component_id=comps[1]["id"], x_m=c1_pos[0] + 15.0, y_m=c1_pos[1], z_m=c1_pos[2]),
    ]
    rc = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=comps, survey_points=pts, tolerance_mm=25.0, measurement_accuracy_mm=6.0)
    )
    assert comps[0]["id"] in rc["verified_lod500_component_ids"]
    assert comps[1]["id"] not in rc["verified_lod500_component_ids"]
    assert rc["out_of_tolerance_count"] == 1

    # Verify promoted LOD 500 + VerifiedAccuracyMm appear in exported IFC4
    doc = {**bldg, "components": rc["components"]}
    ifc_bytes = generate_ifc(doc, project_name="Plan 09 Coordinated IFC")
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    assert "ISO-10303-21;" in ifc_text
    assert "'AchievedLOD',$,IFCINTEGER(500)" in ifc_text
    assert "'VerifiedAccuracyMm'" in ifc_text

    client = TestClient(app)
    assert client.get("/api/catalog/temp-works").status_code == 200
    assert client.post("/api/catalog/bim/lod-audit", json={"components": rc["components"]}).status_code == 200
    assert client.post("/api/catalog/bim/set-resolution", json={"components": rc["components"], "resolution": "simplified"}).status_code == 200
    assert client.post("/api/catalog/bim/4d-schedule", json={"components": rc["components"], "simulation_day": 40}).status_code == 200
    assert client.post(
        "/api/catalog/bim/reality-capture",
        json={"components": comps, "survey_points": [p.model_dump() for p in pts], "tolerance_mm": 25.0},
    ).status_code == 200
