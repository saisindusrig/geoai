"""Plan 06 Verification Tests: Complete MEPF, Connected Routing, Clash Coordination & Sizing Benchmarks."""

from __future__ import annotations

import math

from fastapi.testclient import TestClient

from app.core.coverage_registry import build_coverage_registry
from app.main import app
from app.services.design.editable_model import calculate_revision_impact, document_to_geometry_spec
from app.services.design.mep_calculations import (
    ElectricalFeederRequest,
    FireSprinklerRequest,
    HvacDuctSizingRequest,
    PlumbingSizingRequest,
    huebscher_equivalent_diameter_mm,
    size_electrical_feeder_voltage_drop,
    size_fire_sprinkler_nfpa13,
    size_hvac_duct_equal_friction,
    size_plumbing_hazen_williams_and_manning,
)
from app.services.design.mep_catalog import build_mep_component, list_mep_catalog
from app.services.design.mep_routing import (
    BuildingMepfSpec,
    audit_mepf_coordination,
    generate_coordinated_building_mepf,
    reroute_mep_segment,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _wrap_doc(components: list[dict]) -> dict:
    return {
        "schema_version": "1.0",
        "project_id": 6,
        "scenario_id": 6,
        "project_name": "Plan 06 MEPF Verification",
        "project_type": "building",
        "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 900.0, "heading_deg": 0.0},
        "components": [
            {
                "id": c["id"],
                "name": c["name"],
                "category": c["category"],
                "layer_group": c.get("layer") or c.get("layer_group") or c["category"],
                "material_family": c["universal"]["material"]["family"],
                "visible": True,
                "transform": c["transform"],
                "geometry": c.get("geometry") or {
                    "kind": "box",
                    "size": [
                        max(0.1, c["dimensions"]["width_m"]),
                        max(0.1, c["dimensions"]["height_m"]),
                        max(0.1, c["dimensions"]["length_m"]),
                    ],
                },
                "material": c["universal"]["visualization"]["appearance"],
                "quantity": {"unit": c["universal"]["quantities"]["unit"], "value": c["universal"]["quantities"]["length_m"], "included": True},
                "metadata": c.get("metadata") or {},
                "universal": c["universal"],
            }
            for c in components
        ],
    }


def test_mep_catalog_and_coverage_registry():
    cat = list_mep_catalog()
    assert len(cat["families"]) == 5
    assert cat["count"] == 15
    profiles = {it["profile"] for it in cat["items"]}
    assert {"mep_equipment", "mep_duct_rect", "mep_pipe", "mep_cable_tray", "mep_terminal"}.issubset(profiles)

    reg = build_coverage_registry()
    c06 = [e for e in reg["entries"] if e.get("collection_number") == 6]
    assert len(c06) == 18
    assert all(e["implementation_status"] == "implemented_generator" for e in c06)


def test_coordinated_mepf_generation_rerouting_and_clash_audit():
    res = generate_coordinated_building_mepf(BuildingMepfSpec(assembly_id="mep-1", floors=2, floor_height_m=3.6))
    audit = res["coordination_audit"]
    assert audit["passed"] is True
    assert audit["hard_clash_count"] == 0
    assert audit["clearance_breaches"] == []
    assert audit["connected_ports"] >= 8

    # Wrap & verify pipe_length_m impact calculation
    doc = _wrap_doc(res["components"])
    impact = calculate_revision_impact(doc)
    assert impact["quantities"]["pipe_length_m"] > 40.0

    # Manually reroute fire sprinkler main at L1 up/over to deliberately clash into HVAC supply trunk
    # Fire main is at corridor_y - 1.5 = 4.5, Z = 3.10; HVAC trunk is at corridor_y = 6.0, Z = 2.75
    fps_id = "mep-1-fps-L1"
    reroute_res = reroute_mep_segment(
        doc,
        component_id=fps_id,
        dy_offset_m=1.5,
        dz_offset_m=-0.35,
    )
    assert reroute_res["new_length_m"] > 5.0
    assert reroute_res["coordination_audit"]["hard_clash_count"] >= 1
    assert reroute_res["coordination_audit"]["passed"] is False

    # Check equipment maintenance clearance breach if an accessory sits right in front of MDB
    intruder = build_mep_component(
        catalog_id="mep_smart_bms_shm",
        component_id="intruder-panel",
        position_m=(1.8, 8.2, 1.1),
    )
    breach_audit = audit_mepf_coordination(res["components"] + [intruder])
    assert len(breach_audit["clearance_breaches"]) >= 1
    assert breach_audit["passed"] is False


def test_independent_mep_sizing_benchmarks():
    # 1. Hazen-Williams pressurized main benchmark:
    # Q=0.01 m3/s (10 L/s), C=130, D=0.1m, L=100m -> hf = 10.67 * 100 * 0.01^1.852 / (130^1.852 * 0.1^4.87)
    Q = 0.01
    expected_hf = (10.67 * 100.0 * (Q**1.852)) / ((130.0**1.852) * (0.1**4.87))
    hw = size_plumbing_hazen_williams_and_manning(
        PlumbingSizingRequest(mode="pressurized_hw", flow_l_s=10.0, diameter_mm=100.0, length_m=100.0, hazen_williams_c=130.0)
    )
    assert math.isclose(hw["head_loss_m"], expected_hf, rel_tol=0.002)

    # 2. Manning open-channel full drain benchmark: D=200mm, n=0.013, S=0.01 -> Q = (1/0.013)*pi*0.1^2*0.05^(2/3)*0.1 = 32.79 L/s
    man = size_plumbing_hazen_williams_and_manning(
        PlumbingSizingRequest(mode="gravity_manning", flow_l_s=15.0, diameter_mm=200.0, slope_pct=1.0, manning_n=0.013)
    )
    A = math.pi * (0.1**2)
    expected_q_ls = ((1.0 / 0.013) * A * (0.05 ** (2.0 / 3.0)) * 0.1) * 1000.0
    assert math.isclose(man["full_capacity_l_s"], expected_q_ls, rel_tol=0.002)
    assert man["self_cleansing_ok"] is True

    # 3. 3-Phase Electrical Voltage Drop benchmark: V=415, I=100A, L=80m, R=0.193, X=0.080, pf=0.85
    elec = size_electrical_feeder_voltage_drop(
        ElectricalFeederRequest(phases=3, voltage_v=415.0, current_a=100.0, length_m=80.0, resistance_ohm_per_km=0.193, reactance_ohm_per_km=0.080, power_factor=0.85)
    )
    sin_phi = math.sqrt(1.0 - 0.85**2)
    expected_dv = math.sqrt(3.0) * 100.0 * 0.08 * (0.193 * 0.85 + 0.08 * sin_phi)
    assert math.isclose(elec["voltage_drop_v"], expected_dv, rel_tol=0.002)
    assert elec["passed"] is True

    # 4. HVAC Equal Friction & Huebscher equivalent check
    assert math.isclose(huebscher_equivalent_diameter_mm(400.0, 250.0), 1.30 * ((100000.0) ** 0.625) / (650.0 ** 0.25), rel_tol=1e-4)
    hvac = size_hvac_duct_equal_friction(HvacDuctSizingRequest(airflow_l_s=1000.0, target_friction_pa_m=1.0))
    assert hvac["passed"] is True
    assert hvac["recommended_rect_width_mm"] >= hvac["recommended_rect_height_mm"]

    # 5. Fire Sprinkler NFPA 13 demand: Light Hazard 4.1 mm/min over 139 m2 -> 9.498 L/s
    fps = size_fire_sprinkler_nfpa13(FireSprinklerRequest(hazard_density_mm_min=4.1, design_area_m2=139.0))
    assert math.isclose(fps["demand_flow_l_s"], 4.1 * 139.0 / 60.0, rel_tol=0.002)
    assert fps["passed"] is True


def test_mep_glb_ifc_export_and_api_routes():
    res = generate_coordinated_building_mepf(BuildingMepfSpec(assembly_id="exp-mep", floors=2))
    doc = _wrap_doc(res["components"])

    glb = generate_glb(document_to_geometry_spec(doc), quality="final")
    assert glb[:4] == b"glTF"
    assert len(glb) > 4000

    ifc_text = generate_ifc(doc).decode("utf-8")
    assert "IFCFLOWSEGMENT" in ifc_text
    assert "IFCFLOWTERMINAL" in ifc_text
    assert "SystemId" in ifc_text
    assert "ServiceDiscipline" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/mep")
    assert r_cat.status_code == 200
    assert r_cat.json()["count"] == 15

    r_gen = client.post("/api/catalog/mep/generate", json={"spec": {"floors": 2}})
    assert r_gen.status_code == 200
    comps = r_gen.json()["components"]
    assert len(comps) >= 10

    r_size = client.post("/api/catalog/mep/size", json={"calc_type": "electrical", "payload": {"current_a": 100.0, "length_m": 80.0}})
    assert r_size.status_code == 200
    assert r_size.json()["passed"] is True

    r_audit = client.post("/api/catalog/mep/audit", json={"components": comps})
    assert r_audit.status_code == 200
    assert r_audit.json()["passed"] is True
