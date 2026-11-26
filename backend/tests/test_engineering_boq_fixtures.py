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
