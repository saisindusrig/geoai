"""Tests for Plan 03 — Terrain, Soil Strata, Foundations, Cut/Fill Recalculation & Geotech Benchmarks."""

import math
from fastapi.testclient import TestClient

from app.main import app
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    validate_document,
)
from app.services.design.geotech_calculations import (
    GeotechProfileInput,
    PileCapacityRequest,
    RetainingStabilityRequest,
    ShallowBearingRequest,
    compute_pile_capacity,
    compute_retaining_stability,
    compute_shallow_bearing_settlement,
)
from app.services.design.geotech_catalog import GEOTECH_FAMILIES, build_geotech_catalog
from app.services.design.terrain_geotech import (
    BoreholeLog,
    DeepFoundationSpec,
    RetainingWallSpec,
    ShallowFoundationSpec,
    SoilStratum,
    TerrainSurfaceModel,
    compute_cut_and_fill,
    generate_deep_foundation_system,
    generate_retaining_system,
    generate_shallow_foundation_system,
    generate_terrain_and_strata_system,
    parse_survey_csv,
    recalculate_terrain_and_foundations,
    sample_terrain_elevation,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _wrap_doc(components):
    return {
        "schema_version": 1,
        "project_id": 301,
        "scenario_id": 401,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": components,
        "metadata": {"source": "manual_edit", "frame": "local_enu_meters"},
    }


def test_geotech_catalog_and_survey_terrain_cut_fill():
    catalog = build_geotech_catalog()
    assert len(GEOTECH_FAMILIES) == 4
    assert len(catalog) == 10

    # Parse 10m x 10m sloped terrain CSV and compare vs flat grade EL 98.0 m
    csv_existing = "x,y,z\n0,0,100.0\n10,0,100.0\n0,10,100.0\n10,10,100.0\n"
    existing = parse_survey_csv(csv_existing, crs="EPSG:32643", vertical_datum="MSL", grid_size=4)
    assert existing.crs == "EPSG:32643"
    assert existing.vertical_datum == "MSL"
    assert math.isclose(sample_terrain_elevation(existing, 5.0, 5.0), 100.0, abs_tol=1e-4)

    proposed = TerrainSurfaceModel(
        surface_id="proposed-grade",
        crs="EPSG:32643",
        vertical_datum="MSL",
        min_x_m=0.0,
        max_x_m=10.0,
        min_y_m=0.0,
        max_y_m=10.0,
        elevation_grid=[[98.0 for _ in range(4)] for _ in range(4)],
    )
    cf = compute_cut_and_fill(existing, proposed)
    # Exact prism volume = 10 * 10 * (100 - 98) = 200.0 m3
    assert math.isclose(cf["cut_volume_m3"], 200.0, rel_tol=0.005)
    assert cf["fill_volume_m3"] == 0.0


def test_terrain_connected_foundations_and_recalculate_after_terrain_change():
    existing = parse_survey_csv(
        "x,y,z\n-10,-10,10.0\n10,-10,10.0\n-10,10,10.0\n10,10,10.0\n",
        crs="EPSG:32643",
        vertical_datum="NAVD88",
        grid_size=4,
    )
    bh = BoreholeLog(
        borehole_id="BH-01",
        x_m=2.0,
        y_m=2.0,
        groundwater_depth_m=3.5,
        strata=[
            SoilStratum(name="Alluvial Clay", soil_type="CL", thickness_m=3.5, gamma_kn_m3=18.5, cohesion_kpa=35.0, phi_deg=18.0),
            SoilStratum(name="Dense Sand", soil_type="SP", thickness_m=6.0, gamma_kn_m3=20.0, cohesion_kpa=0.0, phi_deg=35.0),
        ],
    )
    terr_sys = generate_terrain_and_strata_system(existing, boreholes=[bh], groundwater_elev_m=6.5)

    shallow = generate_shallow_foundation_system(
        ShallowFoundationSpec(assembly_id="sf-1", footing_type="isolated_sloped", origin_xy_m=(0.0, 0.0), embedment_m=1.5),
        terrain=existing,
    )
    # Check trapezoidal frustum volume: h=0.6, A1=2.4*2.4=5.76, A2=1.008*1.008=1.016064
    footing_comp = next(c for c in shallow["components"] if c["id"] == "sf-1:footing")
    assert footing_comp["transform"]["position"][2] == 10.0 - 1.5 + 0.30

    deep = generate_deep_foundation_system(
        DeepFoundationSpec(assembly_id="df-1", system_type="pile_group_bored", origin_xy_m=(4.0, 0.0)),
        terrain=existing,
    )
    ret = generate_retaining_system(
        RetainingWallSpec(assembly_id="rw-1", wall_type="cantilever", origin_xy_m=(-5.0, 0.0)),
        terrain=existing,
    )
    all_comps = terr_sys["components"] + shallow["components"] + deep["components"] + ret["components"]
    doc = _wrap_doc(all_comps)
    assert validate_document(doc, project_id=301, scenario_id=401, project_type="building") == []

    # Verify excavation/backfill earthwork impact before terrain change
    impact_before = calculate_revision_impact(doc)
    assert impact_before["quantities"]["excavation_m3"] > 0
    assert impact_before["quantities"]["backfill_m3"] > 0

    # Raise terrain uniformly by +2.0 m and recalculate
    regen = recalculate_terrain_and_foundations(doc, ground_delta_m=2.0)
    assert regen["recalculated_assemblies"] == 3
    moved_footing = next(c for c in regen["document"]["components"] if c["id"] == "sf-1:footing")
    assert math.isclose(moved_footing["transform"]["position"][2], footing_comp["transform"]["position"][2] + 2.0, abs_tol=1e-4)


def test_independent_geotech_benchmarks_and_missing_evidence_flags():
    # 1. Benchmark Meyerhof shallow bearing + settlement + eccentric pressure
    verified_profile = GeotechProfileInput(
        strata=[
            SoilStratum(name="Firm Silty Sand", soil_type="SM", thickness_m=10.0, gamma_kn_m3=18.0, gamma_sat_kn_m3=20.0, cohesion_kpa=20.0, phi_deg=30.0, es_kpa=30000.0)
        ],
        groundwater_depth_m=20.0,
        borehole_verified=True,
        lab_strength_verified=True,
        groundwater_verified=True,
        crs="EPSG:32643",
        vertical_datum="MSL",
    )
    b_res = compute_shallow_bearing_settlement(
        ShallowBearingRequest(
            profile=verified_profile,
            width_m=2.0,
            length_m=2.0,
            embedment_m=1.5,
            vertical_load_kn=1200.0,
            moment_y_knm=100.0,
        )
    )
    assert b_res["preliminary_unvalidated"] is False
    assert b_res["missing_evidence"] == []
    # Hand Meyerhof phi=30: Nq = exp(pi*tan30)*tan^2(60) = 18.401, Nc = 30.140, Ngamma = (18.401-1)*tan(42) = 15.668
    assert math.isclose(b_res["factors"]["Nq"], 18.401, rel_tol=0.002)
    assert math.isclose(b_res["factors"]["Nc"], 30.140, rel_tol=0.002)
    assert math.isclose(b_res["factors"]["Ngamma"], 15.668, rel_tol=0.005)
    # Contact pressure hand: q_avg=1200/4=300 kPa; ex=100/1200=0.08333 -> 6*ex/B = 0.25 -> q_max=375, q_min=225 kPa
    assert math.isclose(b_res["contact_pressure_max_kpa"], 375.0, abs_tol=0.5)
    assert math.isclose(b_res["contact_pressure_min_kpa"], 225.0, abs_tol=0.5)
    assert b_res["bearing_passed"] is True

    # Confirm shallow water table reduces bearing capacity via Rw / Rw'
    wet_profile = verified_profile.model_copy(update={"groundwater_depth_m": 0.0})
    b_wet = compute_shallow_bearing_settlement(ShallowBearingRequest(profile=wet_profile, width_m=2.0, length_m=2.0, embedment_m=1.5, vertical_load_kn=1200.0))
    assert b_wet["factors"]["Rw"] == 0.5
    assert b_wet["ultimate_gross_kpa"] < b_res["ultimate_gross_kpa"]

    # Confirm unverified profile exposes missing_evidence clearly
    unverified_res = compute_shallow_bearing_settlement(ShallowBearingRequest())
    assert unverified_res["preliminary_unvalidated"] is True
    assert len(unverified_res["missing_evidence"]) >= 4

    # 2. Pile capacity hand check: phi=0, cu=50 kPa -> alpha=0.55, fs=27.5 kPa, qb=9*50=450 kPa
    # D=0.6m (P=1.88496m, A=0.28274m2), L=10m -> Q_shaft = 1.88496*10*27.5 = 518.36 kN; Q_tip = 0.28274*450 = 127.23 kN -> Q_ult = 645.6 kN
    clay_prof = GeotechProfileInput(
        strata=[SoilStratum(name="Uniform Clay", soil_type="CH", thickness_m=20.0, gamma_kn_m3=18.5, cohesion_kpa=50.0, phi_deg=0.0)],
        groundwater_depth_m=25.0,
        borehole_verified=True,
        lab_strength_verified=True,
        groundwater_verified=True,
        crs="EPSG:32643",
        vertical_datum="MSL",
    )
    p_res = compute_pile_capacity(PileCapacityRequest(profile=clay_prof, diameter_m=0.6, length_m=10.0, applied_load_kn=200.0))
    assert math.isclose(p_res["shaft_resistance_kn"], 518.36, rel_tol=0.01)
    assert math.isclose(p_res["tip_resistance_kn"], 127.23, rel_tol=0.01)
    assert p_res["passed"] is True

    # 3. Rankine cantilever retaining wall hand check (phi=30 -> Ka=1/3, gamma=19, H=4.5m, q=10 kPa)
    # P_soil = 0.5 * (1/3) * 19 * 4.5^2 = 64.125 kN/m; P_sur = (1/3)*10*4.5 = 15.0 kN/m -> Total = 79.125 kN/m
    ret_prof = GeotechProfileInput(
        strata=[SoilStratum(name="Granular", soil_type="SW", thickness_m=10.0, gamma_kn_m3=19.0, cohesion_kpa=0.0, phi_deg=30.0)],
        groundwater_depth_m=20.0,
        borehole_verified=True,
        lab_strength_verified=True,
        groundwater_verified=True,
        crs="EPSG:32643",
        vertical_datum="MSL",
    )
    r_res = compute_retaining_stability(RetainingStabilityRequest(profile=ret_prof, wall_height_m=4.5, base_width_m=2.8, surcharge_kpa=10.0))
    assert math.isclose(r_res["Ka"], 1.0 / 3.0, rel_tol=0.002)
    assert math.isclose(r_res["total_driving_thrust_kn_per_m"], 79.125, rel_tol=0.005)
    assert r_res["fos_sliding"] < 1.5
    assert r_res["passed"] is False

    r_wide = compute_retaining_stability(RetainingStabilityRequest(profile=ret_prof, wall_height_m=4.5, base_width_m=3.6, surcharge_kpa=10.0))
    assert r_wide["fos_sliding"] > 1.5
    assert r_wide["fos_overturning"] > 2.0


def test_geotech_glb_ifc_export_and_api_routes():
    shallow = generate_shallow_foundation_system(
        ShallowFoundationSpec(assembly_id="exp-fnd", footing_type="isolated_sloped", missing_evidence=["Lab shear test missing"])
    )
    deep = generate_deep_foundation_system(DeepFoundationSpec(assembly_id="exp-pile", system_type="pile_group_bored"))
    ret = generate_retaining_system(RetainingWallSpec(assembly_id="exp-ret", wall_type="cantilever"))
    doc = _wrap_doc(shallow["components"] + deep["components"] + ret["components"])

    glb = generate_glb(document_to_geometry_spec(doc), quality="final")
    assert glb[:4] == b"glTF"
    assert len(glb) > 3000

    ifc_text = generate_ifc(doc).decode("utf-8")
    assert "IFCFOOTING" in ifc_text
    assert "IFCPILE" in ifc_text
    assert "IFCWALL" in ifc_text
    assert "MissingEvidence" in ifc_text
    assert "EmbedmentM" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/geotech")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["items"]) == 10

    r_ter = client.post(
        "/api/catalog/geotech/terrain",
        json={"csv_text": "x,y,z\n0,0,5\n10,0,5\n0,10,5\n10,10,5\n", "crs": "EPSG:32643", "groundwater_elev_m": 2.0},
    )
    assert r_ter.status_code == 200
    assert r_ter.json()["existing_surface"]["crs"] == "EPSG:32643"

    r_calc = client.post(
        "/api/catalog/geotech/calculate",
        json={"calc_type": "shallow_bearing", "payload": {"width_m": 2.5, "length_m": 2.5, "vertical_load_kn": 900.0}},
    )
    assert r_calc.status_code == 200
    assert r_calc.json()["preliminary_unvalidated"] is True
