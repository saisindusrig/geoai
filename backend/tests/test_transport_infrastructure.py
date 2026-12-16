"""Tests for Plan 07 — Bridges, Roads, Railways, Tunnels & Aviation Infrastructure."""

from __future__ import annotations

import math

from fastapi.testclient import TestClient

from app.core.coverage_registry import load_coverage_registry
from app.main import app
from app.services.design.transport_alignment import (
    EarthworkRequest,
    EarthworkStationSample,
    HighwayGeometryRequest,
    ParametricAlignmentSpec,
    RailwayCantRequest,
    TunnelLiningRequest,
    calculate_earthwork_cut_fill,
    calculate_highway_geometry,
    calculate_railway_cant,
    calculate_tunnel_lining,
)
from app.services.design.transport_catalog import list_transport_catalog
from app.services.design.transport_generator import (
    AviationSpec,
    BridgeSpec,
    RailwayCorridorSpec,
    RoadCorridorSpec,
    TunnelSpec,
    generate_aviation_facility,
    generate_bridge_assembly,
    generate_railway_corridor,
    generate_road_corridor,
    generate_tunnel_assembly,
    update_transport_alignment,
)
from app.services.exports.ifc_export import generate_ifc


def test_transport_catalog_and_registry_promotion():
    cat = list_transport_catalog()
    assert len(cat["families"]) == 5
    assert cat["total_items"] >= 20
    family_ids = {f["id"] for f in cat["families"]}
    assert family_ids == {"bridges", "roads", "railways", "tunnels", "aviation"}

    reg = load_coverage_registry()
    by_id = {e["registry_id"]: e for e in reg["entries"]}
    for cid in ("COMP-C07-001", "COMP-C07-002", "COMP-C07-003", "COMP-C07-004", "COMP-C07-008"):
        assert by_id[cid]["implementation_status"] == "implemented_generator"
        assert by_id[cid]["target_plan"] == "PLAN_07"
    # Dams/marine are handled by Plan 08
    assert by_id["COMP-C07-005"]["target_plan"] == "PLAN_08"


def test_reference_projects_across_all_five_subsystems():
    # 7.1 Bridges: PSC I-girder + cable-stayed with fan stays + floating
    psc_bridge = generate_bridge_assembly(BridgeSpec(bridge_form="psc_i_girder"))
    stayed_bridge = generate_bridge_assembly(BridgeSpec(bridge_form="cable_stayed"))
    assert psc_bridge["alignment_summary"]["span_count"] >= 3
    assert any(c["category"] == "cables" for c in stayed_bridge["components"])

    # 7.2 Roads: flexible highway + roundabout + rigid PQC
    road = generate_road_corridor(RoadCorridorSpec(road_form="flexible_highway"))
    rdbt = generate_road_corridor(RoadCorridorSpec(road_form="roundabout"))
    assert any(c["id"] == "rd-gantry-1" for c in road["components"])
    assert any("roundabout" in c["id"] for c in rdbt["components"])
    assert road["calculations"]["highway_geometry"]["curve_stability_ok"] is True

    # 7.3 Railways & Transit: ballasted + elevated metro + cableway
    rail = generate_railway_corridor(RailwayCorridorSpec(rail_form="ballasted"))
    metro = generate_railway_corridor(RailwayCorridorSpec(rail_form="elevated_metro"))
    cableway = generate_railway_corridor(RailwayCorridorSpec(rail_form="cableway"))
    assert any(c["category"] == "ohe_catenary" for c in rail["components"])
    assert any("viaduct" in c["id"] for c in metro["components"])
    assert any("CABLEWAY-PYLON-22M" == c["metadata"]["variant_id"] for c in cableway["components"])

    # 7.4 Tunnels: TBM bored segmental rings + cut-and-cover + NATM
    tbm = generate_tunnel_assembly(TunnelSpec(tunnel_form="tbm_bored", ring_width_m=2.0))
    cnc = generate_tunnel_assembly(TunnelSpec(tunnel_form="cut_and_cover"))
    assert tbm["alignment_summary"]["ring_count"] >= 20
    assert any(c["id"] == "tun-vent-shaft" for c in tbm["components"])
    assert any("CNC" in c["metadata"]["variant_id"] for c in cnc["components"])
    assert tbm["calculations"]["tunnel_lining"]["lining_safe"] is True

    # 7.5 Aviation: Runway/PAPI + Apron/Aerobridge + ATC Radome + Helipad
    rwy = generate_aviation_facility(AviationSpec(facility_form="apron_terminal"))
    atc = generate_aviation_facility(AviationSpec(facility_form="hangar_atc"))
    heli = generate_aviation_facility(AviationSpec(facility_form="helipad"))
    assert any(c["id"] == "av-papi-1" for c in rwy["components"])
    assert any(c["id"] == "av-aerobridge-1" for c in rwy["components"])
    assert any(c["id"] == "av-radome-1" for c in atc["components"])
    assert any(c["id"] == "av-helipad-1" for c in heli["components"])


def test_closed_form_engineering_benchmarks():
    # Benchmark 1: IRC:73 / AASHTO curve superelevation + SSD
    # V=100 km/h, R=300 m => e+f = 100^2/(127*300) = 0.262467
    # e=0.07 => f_dev = 0.192467 (>0.15 so curve_stability_ok False)
    hw1 = calculate_highway_geometry(
        HighwayGeometryRequest(design_speed_kmh=100.0, curve_radius_m=300.0, provided_superelevation_pct=7.0, grade_pct=0.0)
    )
    assert math.isclose(hw1["required_e_plus_f"], 10000.0 / (127.0 * 300.0), abs_tol=1e-4)
    # SSD = 0.278*100*2.5 + 100^2/(254*0.35) = 69.5 + 112.486 = 181.986 m
    expected_ssd = 0.278 * 100.0 * 2.5 + 10000.0 / (254.0 * 0.35)
    assert math.isclose(hw1["ssd_m"], expected_ssd, abs_tol=0.05)

    # Benchmark 2: Railway Equilibrium Cant (IRS Broad Gauge 1676mm, V=110 km/h, R=600m)
    rc = calculate_railway_cant(
        RailwayCantRequest(track_gauge_mm=1676.0, design_speed_kmh=110.0, curve_radius_m=600.0, provided_cant_mm=120.0)
    )
    expected_ceq = 1676.0 * (110.0**2) / (127.0 * 600.0)
    assert math.isclose(rc["equilibrium_cant_mm"], expected_ceq, abs_tol=0.02)

    # Benchmark 3: Trapezoidal Prismoid Earthwork Cut/Fill
    # Width=10m, side slope=1.5:1; st 0..50m uniform fill height 2m -> A=(10+1.5*2)*2 = 26 m2 -> V=26*50 = 1300 m3
    ew = calculate_earthwork_cut_fill(
        EarthworkRequest(
            formation_width_m=10.0,
            side_slope_h_to_v=1.5,
            samples=[
                EarthworkStationSample(station_m=0.0, design_z_m=2.0, ground_z_m=0.0),
                EarthworkStationSample(station_m=50.0, design_z_m=2.0, ground_z_m=0.0),
            ],
        )
    )
    assert math.isclose(ew["fill_volume_m3"], 1300.0, abs_tol=1e-3)
    assert ew["cut_volume_m3"] == 0.0

    # Benchmark 4: Tunnel Hoop Stress & Grout Annulus
    tl = calculate_tunnel_lining(
        TunnelLiningRequest(outer_diameter_m=6.0, lining_thickness_m=0.3, overcut_radial_m=0.1, overburden_depth_m=20.0, soil_unit_weight_kn_m3=20.0, lateral_earth_coeff_k0=0.5, tunnel_length_m=100.0)
    )
    # p_vert=400 kPa, p_avg=300 kPa, R=3m => N=900 kN/m, sigma=900/0.3/1000=3.0 MPa
    assert math.isclose(tl["hoop_stress_mpa"], 3.0, abs_tol=1e-3)
    expected_grout = math.pi * (3.1**2 - 3.0**2) * 100.0
    assert math.isclose(tl["grout_annulus_volume_m3"], expected_grout, abs_tol=0.05)


def test_parametric_alignment_change_updates_components_profiles_and_quantities():
    road = generate_road_corridor(
        RoadCorridorSpec(
            alignment=ParametricAlignmentSpec(
                waypoints_xy=[(0.0, 0.0), (100.0, 0.0)],
                grade_pct=1.0,
                station_interval_m=25.0,
                start_elevation_m=0.5,
                ground_elevation_m=0.0,
            )
        )
    )
    # Mark one guardrail with approved manual override to test conflict preservation
    road["components"][1]["universal"]["engineering"]["override_approved"] = True

    updated = update_transport_alignment(
        road,
        {
            "waypoints_xy": [(0.0, 0.0), (150.0, 40.0), (220.0, 40.0)],
            "curve_radius_m": 120.0,
            "grade_pct": 3.0,
            "superelevation_pct": 6.5,
            "station_interval_m": 20.0,
        },
    )
    assert updated["alignment_summary"]["total_length_m"] > road["alignment_summary"]["total_length_m"] + 90.0
    assert updated["quantities_summary"]["total_volume_m3"] > road["quantities_summary"]["total_volume_m3"]
    assert updated["calculations"]["earthwork"]["fill_volume_m3"] > road["calculations"]["earthwork"]["fill_volume_m3"]

    # Check non-overridden component revision bumped to R2, and approved override flagged conflict
    assert updated["components"][0]["universal"]["identity"]["revision"] == 2
    assert updated["components"][1]["universal"]["engineering"]["conflict_reason"] is not None


def test_ifc4_export_and_catalog_transport_api():
    bridge = generate_bridge_assembly(BridgeSpec(bridge_form="box_girder"))
    ifc_bytes = generate_ifc(bridge, project_name="Plan 07 Box Girder")
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    assert "ISO-10303-21;" in ifc_text
    assert "IFCBRIDGEPART" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/transport", params={"family": "tunnels"})
    assert r_cat.status_code == 200
    assert r_cat.json()["total_items"] >= 3

    r_gen = client.post("/api/catalog/transport/generate", json={"system": "railway", "spec": {"rail_form": "elevated_metro"}})
    assert r_gen.status_code == 200
    doc = r_gen.json()
    assert doc["system"] == "railway"

    r_upd = client.post(
        "/api/catalog/transport/update-alignment",
        json={"document": doc, "alignment_patch": {"grade_pct": 2.5, "station_interval_m": 15.0}},
    )
    assert r_upd.status_code == 200
    assert len(r_upd.json()["components"]) > len(doc["components"])

    r_calc = client.post(
        "/api/catalog/transport/calculate",
        json={"calc_type": "railway_cant", "payload": {"track_gauge_mm": 1435.0, "design_speed_kmh": 120.0, "curve_radius_m": 700.0, "provided_cant_mm": 100.0}},
    )
    assert r_calc.status_code == 200
    assert r_calc.json()["equilibrium_cant_mm"] > 100.0
