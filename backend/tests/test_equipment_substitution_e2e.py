"""W4-M4 E2E Tests: Equipment Datasheets (020), Substitution, 3D Port/OBB Checks & DAG Propagation."""

from __future__ import annotations

import pytest

from app.core.security import create_access_token
from app.db.models import DesignScenario, EquipmentDatasheetRecord, ModelRevision, Project, User
from app.services.design.mep_catalog import build_mep_component


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_mep_catalog_rejects_unknown_variant_id():
    with pytest.raises(ValueError, match="Unknown variant_id"):
        build_mep_component(
            catalog_id="mep_hvac_plant",
            component_id="ahu-bad",
            variant_id="NONEXISTENT-AHU-999",
        )


def test_equipment_substitution_e2e_4_steps(client, db_session):
    owner = User(id=701, name="MEP Owner", email="mep701@studio.test", role="admin", plan="admin")
    db_session.add(owner)
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="W4 Equipment Substitution Plant",
        project_type="building",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    scenario = DesignScenario(project_id=proj.id, name="Default")
    db_session.add(scenario)
    db_session.flush()

    # Initial 3D scene: AHU rotated 90 deg at (2.0, 3.0, 0.9), connected supply duct, plus a wall at x=5.0
    ahu_comp = build_mep_component(
        catalog_id="mep_hvac_plant",
        component_id="equip-ahu-01",
        variant_id="AHU-12000CFM",
        name="Plant AHU-01",
        position_m=(2.0, 3.0, 0.9),
        rotation_deg=(0.0, 0.0, 90.0),
        ports=[
            {
                "port_id": "sa_out",
                "system_id": "HVAC-SA",
                "local_offset_m": [1.2, 0.0, 0.2],
                "normal_local": [1.0, 0.0, 0.0],
                "diameter_mm": 500.0,
                "required_clearance_m": 0.5,
            }
        ],
    )
    ahu_comp.setdefault("metadata", {})["equipment_code"] = "AHU-01"

    # Duct connected to AHU-01's rotated port:
    # AHU at (2.0, 3.0, 0.9) rotated +90 deg around Z maps local (1.2, 0, 0.2) -> world (2.0, 4.2, 1.1)
    # and local normal (1, 0, 0) -> world (0, 1, 0)
    supply_duct = build_mep_component(
        catalog_id="mep_hvac_duct_rect",
        component_id="duct-sa-01",
        variant_id="DUCT-600X300",
        name="Supply Duct SA-01",
        centerline_m=[(2.0, 4.36, 1.1), (2.0, 8.0, 1.1)],
        system_id="HVAC-SA",
        ports=[
            {
                "port_id": "inlet",
                "system_id": "HVAC-SA",
                "pt_m": [2.0, 4.36, 1.1],
                "normal_local": [0.0, -1.0, 0.0],
                "diameter_mm": 500.0,
                "connected_to": "equip-ahu-01",
                "target_port_id": "sa_out",
            }
        ],
    )
    # Adjacent plant wall at y = -0.2 (clear of initial 2.4m AHU whose rotated half-extent+clearance=2.0m -> y=1.0,
    # but encroached by oversized 4.2m chiller whose rotated half-extent+clearance=3.6m -> y=-0.6)
    plant_wall = {
        "id": "plant-wall-south",
        "name": "South Plant Wall",
        "category": "wall",
        "layer": "wall",
        "visible": True,
        "geometry": {"kind": "box", "size": [6.0, 0.25, 3.5]},
        "transform": {"position": [2.0, -0.2, 1.75], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
    }
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scenario.id,
        revision_number=1,
        source="ai_generate",
        user_id=owner.id,
        document_json={
            "schema_version": 1,
            "project_id": proj.id,
            "project_type": "building",
            "units": "metric",
            "components": [ahu_comp, supply_duct, plant_wall],
        },
    )
    db_session.add(rev)
    db_session.commit()

    hdr = _auth(owner)

    # Step 1: Unknown catalog variant must fail closed (422)
    r_bad = client.post(
        f"/api/projects/{proj.id}/equipment-datasheets",
        headers=hdr,
        json={
            "equipment_code": "AHU-BAD",
            "title": "Bad Variant AHU",
            "discipline": "mepf",
            "catalog_id": "mep_hvac_plant",
            "variant_id": "DOES-NOT-EXIST",
            "dimensions_mm": {"width_mm": 2400, "depth_mm": 1800, "height_mm": 1600},
            "weight_kg": 950.0,
        },
    )
    assert r_bad.status_code == 422

    # Step 2: Create initial persisted equipment datasheet in equipment_datasheet_records (020)
    r_create = client.post(
        f"/api/projects/{proj.id}/equipment-datasheets",
        headers=hdr,
        json={
            "equipment_code": "AHU-01",
            "title": "Plant Room AHU-01",
            "discipline": "mepf",
            "catalog_id": "mep_hvac_plant",
            "variant_id": "AHU-12000CFM",
            "rated_capacity": {"airflow_ls": 5660.0, "power_kw": 24.0, "heat_rejection_kw": 12.0},
            "dimensions_mm": {"width_mm": 2400.0, "depth_mm": 1800.0, "height_mm": 1600.0},
            "weight_kg": 1100.0,
            "ports": [
                {
                    "port_id": "sa_out",
                    "system_id": "HVAC-SA",
                    "local_offset_m": [1.2, 0.0, 0.2],
                    "normal_local": [1.0, 0.0, 0.0],
                    "diameter_mm": 500.0,
                    "required_clearance_m": 0.5,
                }
            ],
            "maintenance_clearance": {"front_m": 0.8, "rear_m": 0.5, "left_m": 0.6, "right_m": 0.6, "top_m": 0.5},
        },
    )
    assert r_create.status_code == 200, r_create.text
    assert r_create.json()["equipment_code"] == "AHU-01"

    r_list = client.get(f"/api/projects/{proj.id}/equipment-datasheets", headers=hdr)
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 1
    assert db_session.query(EquipmentDatasheetRecord).filter_by(project_id=proj.id).count() == 1

    # Step 3: Substitute with oversized chiller that encroaches rotated OBB clearance against south wall
    # AND has a misaligned/incompatible 3D port (CHILLER-500TR, weight 4200 kg, power 280 kW)
    r_sub_fail = client.post(
        f"/api/projects/{proj.id}/equipment-datasheets/AHU-01/substitute",
        headers=hdr,
        json={
            "variant_id": "CHILLER-500TR",
            "title": "Substituted 500TR Chiller (Encroaching + Misaligned Port)",
            "rated_capacity": {"cooling_kw": 1758.0, "power_kw": 280.0, "heat_rejection_kw": 85.0},
            "dimensions_mm": {"width_mm": 4200.0, "depth_mm": 2200.0, "height_mm": 2400.0},
            "weight_kg": 4200.0,
            "ports": [
                {
                    "port_id": "sa_out",
                    "system_id": "HVAC-CHWS",
                    "local_offset_m": [2.1, 0.0, 0.4],
                    "normal_local": [0.0, 1.0, 0.0],
                    "diameter_mm": 200.0,
                    "required_clearance_m": 0.8,
                }
            ],
            "maintenance_clearance": {"front_m": 1.5, "rear_m": 1.5, "left_m": 1.2, "right_m": 1.2, "top_m": 1.0},
            "component_id": "equip-ahu-01",
            "rotation_deg": [0.0, 0.0, 90.0],
            "enforce_clearances": False,
        },
    )
    assert r_sub_fail.status_code == 200, r_sub_fail.text
    sub_fail_data = r_sub_fail.json()
    assert sub_fail_data["passed"] is False
    assert sub_fail_data["clearance_check"]["passed"] is False
    assert len(sub_fail_data["clearance_check"]["breaches"]) >= 1
    assert sub_fail_data["port_alignment_check"]["passed"] is False
    issue_codes = {i["code"] for i in sub_fail_data["port_alignment_check"]["issues"]}
    assert "PORT_SYSTEM_MISMATCH" in issue_codes
    assert "PORT_DIAMETER_MISMATCH" in issue_codes
    assert "PORT_3D_OFFSET_MISALIGNMENT" in issue_codes
    assert "PORT_NORMAL_MISALIGNMENT" in issue_codes
    # Verify DAG propagated structural weight & electrical power deltas
    assert sub_fail_data["structural_weight_delta_kg"] == pytest.approx(3100.0)
    assert sub_fail_data["electrical_power_delta_kw"] == pytest.approx(256.0)
    assert "mepf_electrical_sld_etap" in sub_fail_data["dag_propagation"]["recalculated_nodes"]
    assert "piece_mark_bom" in sub_fail_data["dag_propagation"]["recalculated_nodes"]
    assert sub_fail_data["dag_propagation"]["mepf_networks"]["equipment_weight_kg"] == pytest.approx(4200.0)

    # Also verify enforce_clearances=True blocks with 422
    r_sub_422 = client.post(
        f"/api/projects/{proj.id}/equipment-datasheets/AHU-01/substitute",
        headers=hdr,
        json={
            "variant_id": "CHILLER-500TR",
            "dimensions_mm": {"width_mm": 4200.0, "depth_mm": 2200.0, "height_mm": 2400.0},
            "weight_kg": 4200.0,
            "maintenance_clearance": {"front_m": 1.5, "rear_m": 1.5, "left_m": 1.2, "right_m": 1.2, "top_m": 1.0},
            "component_id": "equip-ahu-01",
            "rotation_deg": [0.0, 0.0, 90.0],
            "enforce_clearances": True,
        },
    )
    assert r_sub_422.status_code == 422

    # Step 4: Substitute with compliant VRF / AHU unit cleanly aligned to duct port & clear of wall
    r_sub_ok = client.post(
        f"/api/projects/{proj.id}/equipment-datasheets/AHU-01/substitute",
        headers=hdr,
        json={
            "variant_id": "AHU-12000CFM",
            "title": "High-Efficiency AHU-01B",
            "rated_capacity": {"airflow_ls": 6200.0, "power_kw": 28.0, "heat_rejection_kw": 14.0},
            "dimensions_mm": {"width_mm": 2400.0, "depth_mm": 1600.0, "height_mm": 1600.0},
            "weight_kg": 1250.0,
            "ports": [
                {
                    "port_id": "sa_out",
                    "system_id": "HVAC-SA",
                    "local_offset_m": [1.2, 0.0, 0.2],
                    "normal_local": [1.0, 0.0, 0.0],
                    "diameter_mm": 500.0,
                    "required_clearance_m": 0.5,
                }
            ],
            "maintenance_clearance": {"front_m": 0.8, "rear_m": 0.5, "left_m": 0.6, "right_m": 0.6, "top_m": 0.5},
            "component_id": "equip-ahu-01",
            "position_m": [2.0, 3.0, 0.9],
            "rotation_deg": [0.0, 0.0, 90.0],
            "enforce_clearances": True,
        },
    )
    assert r_sub_ok.status_code == 200, r_sub_ok.text
    ok_data = r_sub_ok.json()
    assert ok_data["passed"] is True
    assert ok_data["clearance_check"]["passed"] is True
    assert ok_data["port_alignment_check"]["passed"] is True
    assert ok_data["equipment"]["title"] == "High-Efficiency AHU-01B"
    assert ok_data["equipment"]["weight_kg"] == pytest.approx(1250.0)
