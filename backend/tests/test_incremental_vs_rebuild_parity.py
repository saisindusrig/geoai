"""Wave 5 Tests: Incremental DAG vs Clean Rebuild Parity & Multi-Zone Survey Replacement."""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any

import pytest

from app.core.config import settings
from app.db.models import GroundSample, ModelRevision, Project, ProjectHead, SurveyDataset, User
from app.services.assistant.draft_service import AssistantDraftService, capture_source_snapshot
from app.services.cad_kernel.models import CadDocumentV1, CadSheetSpec, Opening2D, Wall2D
from app.services.cad_kernel.transactions import CadCommandDispatcher
from app.services.governance.dependency_graph import (
    build_default_multidiscipline_handlers,
    propagate_draft_mutation,
    propagate_studio_mutation,
)


def _rel_diff(a: float, b: float) -> float:
    denom = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / denom


def _build_arch_doc(*, right_x: float = 6.0, door_offset: float = 2.0) -> CadDocumentV1:
    return CadDocumentV1(
        studio_id="architecture",
        sheets=[CadSheetSpec(sheet_id="sheet-plan-0", title="Plan")],
        active_sheet_id="sheet-plan-0",
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(right_x, 0.0), thickness_m=0.2, height_m=3.4),
            Wall2D(entity_id="w2", start=(right_x, 0.0), end=(right_x, 5.0), thickness_m=0.2, height_m=3.4),
            Wall2D(entity_id="w3", start=(right_x, 5.0), end=(0.0, 5.0), thickness_m=0.2, height_m=3.4),
            Wall2D(entity_id="w4", start=(0.0, 5.0), end=(0.0, 0.0), thickness_m=0.2, height_m=3.4),
        ],
        openings=[
            Opening2D(
                entity_id="door-1",
                host_wall_id="w1",
                opening_kind="door",
                offset_m=door_offset,
                offset_reference="start",
                width_m=1.0,
                height_m=2.1,
                is_exit=True,
            ),
            Opening2D(
                entity_id="win-1",
                host_wall_id="w3",
                opening_kind="window",
                offset_m=2.5,
                offset_reference="start",
                width_m=1.8,
                height_m=1.5,
            ),
        ],
    )


def test_case1_arch_wall_and_door_move_incremental_vs_clean_rebuild_parity():
    # Incremental: start at right_x=6.0, move w2 to x=8.0, stretch w1/w3 to x=8.0, shift door offset to 3.5
    base_doc = _build_arch_doc(right_x=6.0, door_offset=2.0)
    propagate_draft_mutation("d-inc", 1, {"cad_doc": base_doc}, trigger_node="arch_2d_walls_openings")

    moved_doc = CadCommandDispatcher().dispatch(
        base_doc,
        [
            {"op": "move_entities", "entity_ids": ["w2"], "dx": 2.0, "dy": 0.0},
            {"op": "stretch_entities", "entity_ids": ["w1"], "dx": 2.0, "dy": 0.0, "endpoint_mode": "end"},
            {"op": "stretch_entities", "entity_ids": ["w3"], "dx": 2.0, "dy": 0.0, "endpoint_mode": "start"},
        ],
        recompute_associativity=True,
        refresh_topology=True,
    ).document
    for op in moved_doc.openings:
        if op.entity_id == "door-1":
            op.offset_m = 3.5

    inc_state: dict[str, Any] = {"cad_doc": moved_doc}
    inc_res = propagate_draft_mutation("d-inc", 2, inc_state, trigger_node="arch_2d_walls_openings")

    # Clean rebuild from scratch with updated geometry
    clean_doc = _build_arch_doc(right_x=8.0, door_offset=3.5)
    clean_state: dict[str, Any] = {"cad_doc": clean_doc}
    clean_res = propagate_draft_mutation("d-clean", 1, clean_state, trigger_node="arch_2d_walls_openings")

    # 2D geometric parity <= 1e-6 m
    for wi, wc in zip(inc_state["cad_doc"].walls, clean_state["cad_doc"].walls):
        assert math.hypot(wi.start[0] - wc.start[0], wi.start[1] - wc.start[1]) <= 1e-6
        assert math.hypot(wi.end[0] - wc.end[0], wi.end[1] - wc.end[1]) <= 1e-6

    wm_i = inc_res["recalculation_summary"]["wall_metrics"]
    wm_c = clean_res["recalculation_summary"]["wall_metrics"]
    assert abs(wm_i["total_wall_length_m"] - wm_c["total_wall_length_m"]) <= 1e-6
    assert abs(wm_i["net_wall_area_m2"] - wm_c["net_wall_area_m2"]) <= 1e-6

    # Quantities & cost parity <= 0.1%
    q_i = {q["item_code"]: q["quantity"] for q in inc_res["recalculation_summary"]["boq_quantities"]}
    q_c = {q["item_code"]: q["quantity"] for q in clean_res["recalculation_summary"]["boq_quantities"]}
    assert set(q_i.keys()) == set(q_c.keys())
    for k in q_i:
        assert _rel_diff(q_i[k], q_c[k]) <= 0.001
    assert _rel_diff(
        inc_res["recalculation_summary"]["cost_summary"]["total_medium"],
        clean_res["recalculation_summary"]["cost_summary"]["total_medium"],
    ) <= 0.001


def test_case2_structural_beam_deepening_mepf_and_footing_parity():
    base_state: dict[str, Any] = {
        "footprint_width_m": 24.0,
        "footprint_depth_m": 18.0,
        "num_storeys": 3,
        "floor_to_floor_m": 3.6,
        "dead_load_kpa": 5.0,
        "live_load_kpa": 3.0,
        "soil_sbc_kpa": 220.0,
        "mepf_plenum_height_m": 0.45,
        "enable_soil_coupling": True,
    }
    propagate_draft_mutation(
        "d-case2-inc", 1, base_state, trigger_node="frame_topology_and_2nd_order_analysis",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )

    # Incremental update after deepening plenum / increasing gravity load (with coupled soil-foundation loop)
    inc_state = deepcopy(base_state)
    inc_state["floor_to_floor_m"] = 3.5
    inc_state["dead_load_kpa"] = 6.5
    inc_state["live_load_kpa"] = 4.5
    inc_state["mepf_plenum_height_m"] = 0.65
    propagate_draft_mutation(
        "d-case2-inc", 2, inc_state, trigger_node="frame_topology_and_2nd_order_analysis",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )

    # Clean rebuild from updated inputs
    clean_state: dict[str, Any] = {
        "footprint_width_m": 24.0,
        "footprint_depth_m": 18.0,
        "num_storeys": 3,
        "floor_to_floor_m": 3.5,
        "dead_load_kpa": 6.5,
        "live_load_kpa": 4.5,
        "soil_sbc_kpa": 220.0,
        "mepf_plenum_height_m": 0.65,
        "enable_soil_coupling": True,
    }
    propagate_draft_mutation(
        "d-case2-clean", 1, clean_state, trigger_node="frame_topology_and_2nd_order_analysis",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )

    # 3D headroom / soffit <= 1e-3 m & footing reactions/sizes <= 1e-3 m / <= 0.1%
    assert abs(inc_state["mepf_plenum"]["clear_headroom_m"] - clean_state["mepf_plenum"]["clear_headroom_m"]) <= 1e-3
    assert abs(inc_state["mepf_plenum"]["beam_soffit_z"] - clean_state["mepf_plenum"]["beam_soffit_z"]) <= 1e-3
    assert abs(inc_state["footing_summary"]["footing_width_m"] - clean_state["footing_summary"]["footing_width_m"]) <= 1e-3
    assert _rel_diff(inc_state["footing_summary"]["q_act_kpa"], clean_state["footing_summary"]["q_act_kpa"]) <= 0.001
    assert _rel_diff(inc_state["frame_reactions"]["Pu_kn"], clean_state["frame_reactions"]["Pu_kn"]) <= 0.001
    assert _rel_diff(inc_state["foundation_rebar"]["rebar_kg"], clean_state["foundation_rebar"]["rebar_kg"]) <= 0.001


def test_case3_soil_sbc_revision_footing_and_rebar_parity():
    handlers = build_default_multidiscipline_handlers()
    inc_state: dict[str, Any] = {
        "footprint_width_m": 20.0,
        "footprint_depth_m": 16.0,
        "num_storeys": 3,
        "floor_to_floor_m": 3.6,
        "soil_sbc_kpa": 240.0,
    }
    propagate_studio_mutation("geotech_stratigraphy_and_fem", inc_state, handlers=handlers)

    # Incremental soil SBC revision to soft soil (95 kPa)
    inc_state["soil_sbc_kpa"] = 95.0
    propagate_studio_mutation("geotech_stratigraphy_and_fem", inc_state, handlers=handlers)

    # Clean rebuild at soil_sbc_kpa=95
    clean_state: dict[str, Any] = {
        "footprint_width_m": 20.0,
        "footprint_depth_m": 16.0,
        "num_storeys": 3,
        "floor_to_floor_m": 3.6,
        "soil_sbc_kpa": 95.0,
    }
    propagate_studio_mutation("geotech_stratigraphy_and_fem", clean_state, handlers=handlers)

    assert abs(inc_state["footing_summary"]["footing_width_m"] - clean_state["footing_summary"]["footing_width_m"]) <= 1e-3
    assert _rel_diff(inc_state["footing_summary"]["q_act_kpa"], clean_state["footing_summary"]["q_act_kpa"]) <= 0.001
    assert _rel_diff(inc_state["footing_summary"]["bearing_ur"], clean_state["footing_summary"]["bearing_ur"]) <= 0.001
    assert _rel_diff(inc_state["foundation_rebar"]["rebar_kg"], clean_state["foundation_rebar"]["rebar_kg"]) <= 0.001


def test_case4_mepf_equipment_swap_thermal_electrical_pad_parity():
    equip_v1 = [{"tag": "CH-1", "rated_capacity": {"heat_rejection_kw": 80.0, "power_kw": 35.0}, "weight_kg": 4200.0}]
    equip_v2 = [{"tag": "CH-2", "rated_capacity": {"heat_rejection_kw": 160.0, "power_kw": 72.0}, "weight_kg": 8800.0}]

    inc_state: dict[str, Any] = {
        "footprint_width_m": 24.0,
        "footprint_depth_m": 18.0,
        "num_storeys": 2,
        "equipment_datasheets": equip_v1,
    }
    propagate_draft_mutation("d-mep-inc", 1, inc_state, trigger_node="mepf_thermal_loads_hap")

    inc_state["equipment_datasheets"] = equip_v2
    inc_res = propagate_draft_mutation("d-mep-inc", 2, inc_state, trigger_node="mepf_thermal_loads_hap")

    clean_state: dict[str, Any] = {
        "footprint_width_m": 24.0,
        "footprint_depth_m": 18.0,
        "num_storeys": 2,
        "equipment_datasheets": equip_v2,
    }
    clean_res = propagate_draft_mutation("d-mep-clean", 1, clean_state, trigger_node="mepf_thermal_loads_hap")

    assert _rel_diff(
        inc_res["recalculation_summary"]["mepf_thermal"]["cooling_load_kw"],
        clean_res["recalculation_summary"]["mepf_thermal"]["cooling_load_kw"],
    ) <= 0.001
    assert _rel_diff(
        inc_res["recalculation_summary"]["mepf_electrical"]["total_demand_kw"],
        clean_res["recalculation_summary"]["mepf_electrical"]["total_demand_kw"],
    ) <= 0.001
    assert _rel_diff(
        inc_res["recalculation_summary"]["mepf_networks"]["cooling_load_kw"],
        clean_res["recalculation_summary"]["mepf_networks"]["cooling_load_kw"],
    ) <= 0.001
    assert _rel_diff(
        inc_res["recalculation_summary"]["mepf_networks"]["equipment_weight_kg"],
        clean_res["recalculation_summary"]["mepf_networks"]["equipment_weight_kg"],
    ) <= 0.001


def test_case5_multizone_warehouse_survey_replacement_invalidates_branch_and_matches_rebuild(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    owner = User(id=501, name="Warehouse Owner", email="w5-wh@studio.test", role="admin", plan="admin")
    db_session.add(owner)
    db_session.flush()
    proj = Project(
        user_id=owner.id,
        name="Multi-Zone Warehouse",
        project_type="building",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    survey_v1 = SurveyDataset(
        project_id=proj.id,
        kind="geotech",
        name="bh_survey_v1.csv",
        storage_key="surveys/bh_survey_v1.csv",
        source="geotech_lab_v1",
        accuracy_tier="survey_grade",
        metadata_json={"soil_sbc_kpa": 210.0, "zones": ["zone_a_storage", "zone_b_loading"], "sha256": "1" * 64},
    )
    db_session.add(survey_v1)
    db_session.flush()
    gs_v1 = GroundSample(
        project_id=proj.id,
        longitude=77.5946,
        latitude=12.9716,
        elevation=920.0,
        status="SAMPLED",
        source="GEOTECH",
        vertical_reference_json={"soil_sbc_kpa": 210.0},
    )
    db_session.add(gs_v1)
    db_session.commit()

    svc = AssistantDraftService()
    staged_branch = svc.stage_tool_draft(
        db_session,
        user_id=owner.id,
        project_id=proj.id,
        tool_name="edit_3d_model",
        arguments={"target": "working_branch"},
        target_scope="working_branch",
        studio_id="civil",
        owner_summary="Preliminary warehouse foundation branch (SBC 210 kPa)",
        staged_payload_extra={"candidate_doc": {"components": []}},
    )
    fp_v1 = staged_branch["draft"]["sourceSnapshot"]["inputFingerprint"]
    assert fp_v1

    # Replace survey dataset with soft-clay geotechnical report (SBC 85 kPa)
    survey_v1.metadata_json = {**(survey_v1.metadata_json or {}), "status": "superseded"}
    survey_v2 = SurveyDataset(
        project_id=proj.id,
        kind="geotech",
        name="bh_survey_v2.csv",
        storage_key="surveys/bh_survey_v2.csv",
        source="geotech_lab_v2",
        accuracy_tier="survey_grade",
        metadata_json={"soil_sbc_kpa": 85.0, "zones": ["zone_a_storage", "zone_b_loading"], "sha256": "2" * 64},
    )
    db_session.add(survey_v2)
    db_session.flush()
    gs_v1.elevation = 919.2
    gs_v1.vertical_reference_json = {"soil_sbc_kpa": 85.0}
    db_session.commit()

    fp_v2 = capture_source_snapshot(db_session, proj.id).input_fingerprint
    assert fp_v2 != fp_v1

    # Prior preliminary acceptance/branch pinned to survey_v1 MUST be invalidated (409 DRAFT_STALE)
    with pytest.raises(Exception) as exc_info:
        svc.accept_draft(
            db_session,
            owner.id,
            staged_branch["draftId"],
            client_request_id="stale-survey-accept",
            target="working_branch",
            expected_package_hash=staged_branch["packageHash"],
        )
    assert getattr(exc_info.value, "status_code", None) == 409
    assert exc_info.value.detail["code"] == "DRAFT_STALE"

    # Refresh triggers fresh review & incremental DAG parity matches clean rebuild at SBC 85 kPa
    refreshed = svc.refresh_stale_draft(db_session, owner.id, staged_branch["draftId"])
    assert refreshed["draft"]["sourceSnapshot"]["inputFingerprint"] == fp_v2

    inc_wh: dict[str, Any] = {
        "footprint_width_m": 40.0,
        "footprint_depth_m": 60.0,
        "num_storeys": 1,
        "soil_sbc_kpa": 210.0,
        "enable_soil_coupling": True,
    }
    propagate_draft_mutation(
        "d-wh-inc", 1, inc_wh, trigger_node="site_survey_and_terrain",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )
    inc_wh["soil_sbc_kpa"] = 85.0
    propagate_draft_mutation(
        "d-wh-inc", 2, inc_wh, trigger_node="site_survey_and_terrain",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )

    clean_wh: dict[str, Any] = {
        "footprint_width_m": 40.0,
        "footprint_depth_m": 60.0,
        "num_storeys": 1,
        "soil_sbc_kpa": 85.0,
        "enable_soil_coupling": True,
    }
    propagate_draft_mutation(
        "d-wh-clean", 1, clean_wh, trigger_node="site_survey_and_terrain",
        use_multidiscipline_dag=True, enable_soil_coupling=True,
    )

    assert abs(inc_wh["footing_summary"]["footing_width_m"] - clean_wh["footing_summary"]["footing_width_m"]) <= 1e-3
    assert _rel_diff(inc_wh["footing_summary"]["q_act_kpa"], clean_wh["footing_summary"]["q_act_kpa"]) <= 0.001
    assert _rel_diff(inc_wh["foundation_rebar"]["rebar_kg"], clean_wh["foundation_rebar"]["rebar_kg"]) <= 0.001
