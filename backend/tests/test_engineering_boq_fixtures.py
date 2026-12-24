"""Clean engineering and BOQ fixture tests for preliminary planning & estimation."""

import json
from pathlib import Path

from app.core.disclaimer import DISCLAIMER
from app.db.models import RateItem
from app.services.calculations import boq, concrete, cost, earthwork, steel, timeline

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "engineering_boq_fixtures.json"


def _load_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _seed_rates(db_session, region: str, rates: list[dict]) -> None:
    for item in rates:
        db_session.add(
            RateItem(
                region=region,
                item_code=item["item_code"],
                item_name=item["item_name"],
                unit=item["unit"],
                rate=item["rate"],
                currency=item["currency"],
            )
        )
    db_session.commit()


def test_building_engineering_and_boq_fixture(db_session):
    fixture = _load_fixture()
    assert fixture["certified"] is False
    assert "preliminary" in DISCLAIMER.lower()

    region = fixture["region"]
    _seed_rates(db_session, region, fixture["rates"])

    case = fixture["building_case"]
    conc = concrete.building_concrete(**case["inputs"])
    assert conc["total_m3"] > 0
    assert conc["slabs_m3"] == 192.0

    rebar_kg = steel.steel_kg(conc["total_m3"], case["project_type"])
    shuttering_sqm = concrete.formwork_sqm(conc["total_m3"])
    excav_m3 = earthwork.rectangular_excavation_m3(**case["excavation"])

    boq_inputs = [
        {
            "item_code": "CONC_M25",
            "item_name": "RCC M25 Concrete",
            "category": "concrete",
            "quantity": conc["total_m3"],
            "unit": "m3",
            "assumption": "Preliminary massing approximation",
        },
        {
            "item_code": "STEEL_FE500",
            "item_name": "Reinforcement Steel",
            "category": "steel",
            "quantity": rebar_kg,
            "unit": "kg",
            "assumption": "110 kg/m3 preliminary building ratio",
        },
        {
            "item_code": "FORMWORK_STD",
            "item_name": "Formwork",
            "category": "formwork",
            "quantity": shuttering_sqm,
            "unit": "sqm",
            "assumption": "4.0 sqm/m3 preliminary contact factor",
        },
        {
            "item_code": "EXCAV_SOIL",
            "item_name": "Earthwork Excavation",
            "category": "earthwork",
            "quantity": excav_m3,
            "unit": "m3",
            "assumption": "1.25 bulking factor",
        },
    ]

    result = boq.build_boq(db_session, boq_inputs, region=region)
    items = result["line_items"]
    summary = result["cost_summary"]

    assert len(items) == 4
    assert all(li["currency"] == "INR" and li["amount"] > 0 for li in items)
    expected_direct = round(sum(li["amount"] for li in items), 2)
    assert summary["direct_cost"] == expected_direct
    assert summary["contingency_percent"] == cost.CONTINGENCY_PERCENT
    assert summary["design_survey_approval_percent"] == cost.DESIGN_SURVEY_APPROVAL_PERCENT
    assert summary["total_low"] < summary["total_medium"] < summary["total_high"]
    assert summary["total_status"] == "COMPLETE"
    assert summary["unpriced_item_count"] == 0

    partial_result = boq.build_boq(
        db_session,
        [
            *boq_inputs,
            {
                "item_code": "UNPRICED_CUSTOM",
                "item_name": "Custom Item",
                "category": "finishing",
                "quantity": 3.0,
                "unit": "nos",
                "assumption": "Test missing rate",
            },
        ],
        region=region,
    )
    assert partial_result["line_items"][-1]["rate"] is None
    assert partial_result["line_items"][-1]["amount"] is None
    assert partial_result["line_items"][-1]["pricing_status"] == "unknown"
    assert partial_result["cost_summary"]["total_status"] == "PARTIAL_EXCLUSIONS"
    assert partial_result["cost_summary"]["unpriced_item_count"] == 1
    assert partial_result["cost_summary"]["direct_cost"] == expected_direct


def test_flyover_engineering_and_timeline_fixture():
    fixture = _load_fixture()
    case = fixture["flyover_case"]

    conc = concrete.flyover_concrete(**case["inputs"])
    assert conc["deck_m3"] == 1260.0
    assert conc["total_m3"] > conc["deck_m3"]

    bags = concrete.cement_bags(conc["total_m3"], case["concrete_grade"])
    rebar = steel.steel_kg(conc["total_m3"], case["project_type"])
    duration = timeline.estimate_months(case["project_type"], case["inputs"]["length_m"])

    assert bags > 0
    assert rebar == round(conc["total_m3"] * 160.0)
    assert duration["estimated_months_low"] < duration["estimated_months_medium"] < duration["estimated_months_high"]
    assert "Preliminary" in duration["note"]


def test_wave3_5node_dag_boq_and_partial_cost_exclusion_parity():
    from app.services.cad_kernel.models import CadDocumentV1, Opening2D, Wall2D
    from app.services.governance.dependency_graph import propagate_draft_mutation

    doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="w2", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="w3", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="w4", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.23, height_m=3.2),
        ],
        openings=[
            Opening2D(entity_id="win1", host_wall_id="w1", opening_kind="window", offset_m=2.0, width_m=1.5, height_m=1.4),
        ],
    )
    state = {"cad_doc": doc}
    res = propagate_draft_mutation("drft_boq", expected_draft_version=1, state=state)
    summary = res["recalculation_summary"]
    assert summary["topology_report"]["room_count"] == 1
    assert summary["cost_summary"]["direct_cost"] > 0
    assert summary["cost_summary"]["total_status"] == "COMPLETE"

    # When unknown quantity code is present, cost_estimate must preserve unpriced PARTIAL_EXCLUSIONS
    state_unknown = {
        "cad_doc": doc,
        "quantities": [
            {"item_code": "CONC-M25", "item_name": "Concrete", "unit": "m3", "quantity": 2.0},
            {"item_code": "BESPOKE-UNKNOWN", "item_name": "Custom Facade", "unit": "nos", "quantity": 1.0},
        ],
    }
    res_unknown = propagate_draft_mutation("drft_boq_2", expected_draft_version=1, state=state_unknown)
    assert res_unknown["recalculation_summary"]["cost_summary"]["total_status"] == "PARTIAL_EXCLUSIONS"
    assert res_unknown["recalculation_summary"]["cost_summary"]["unpriced_item_codes"] == ["BESPOKE-UNKNOWN"]
    cost_chk = next(c for c in res_unknown["check_records"] if c["check_id"] == "chk_cost_estimate")
    assert cost_chk["status"] == "PARTIAL"
