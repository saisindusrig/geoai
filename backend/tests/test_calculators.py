"""Unit tests for deterministic calculators (no LLM)."""

from app.services.calculations.cost import build_line_items, cost_summary, line_amount
from app.services.calculations.timeline import estimate_months
from app.services.geospatial.crs import estimate_utm_epsg


def test_cost_summary_from_line_items():
    from types import SimpleNamespace

    rates = {
        "CONC": SimpleNamespace(rate=5000.0, currency="INR", unit="m³", region="test", updated_at=None),
    }
    items = build_line_items(
        [
            {"item_code": "CONC", "item_name": "Concrete", "category": "structure", "quantity": 100, "unit": "m3", "assumption": "test"},
        ],
        rates,
    )
    summary = cost_summary(items)
    assert summary["total_medium"] > 0
    assert summary["total_low"] < summary["total_medium"]
    assert summary["total_high"] > summary["total_medium"]


def test_boq_extensions_match_recorded_quantity_and_rounded_allowances():
    items = build_line_items([{"item_code": "CONC-M25", "quantity": 1.005, "unit": "m3"}], {})
    assert items[0]["quantity"] == 1.01
    assert items[0]["amount"] == 7575.0
    assert items[0]["rate_source"] == "planning_default"
    assert line_amount(1, 1.005) == 1.01

    wrong_unit = build_line_items([{"item_code": "CONC-M25", "quantity": 100, "unit": "sqm"}], {})
    assert (wrong_unit[0]["rate_source"], wrong_unit[0]["amount"]) == ("unit_mismatch", 0.0)

    summary = cost_summary([{"amount": 1.01, "currency": "INR"}])
    assert summary["contingency"] == 0.10
    assert summary["design_survey_approval"] == 0.06
    assert summary["total_medium"] == 1.17


def test_save_boq_reconciles_the_persisted_total_and_keeps_rate_provenance(db_session):
    from app.api.routes.estimates import get_estimate, update_line_items
    from app.db.models import DesignScenario, Project, QuantityEstimate, User
    from app.services.exports.csv_export import build_boq_csv

    user = User(name="Test estimator", email="estimate@example.invalid")
    db_session.add(user)
    db_session.flush()
    project = Project(name="BOQ rounding test", user_id=user.id)
    db_session.add(project)
    db_session.flush()
    scenario = DesignScenario(name="Test scenario", project_id=project.id)
    db_session.add(scenario)
    db_session.flush()
    row = {"item_code": "TEST", "unit": "m3", "quantity": 1, "rate": 1, "currency": "INR",
           "rate_source": "rate_library", "rate_region": "default", "amount": 1.0}
    estimate = QuantityEstimate(design_scenario_id=scenario.id, line_items_json=[row], total_cost_estimate=1.16)
    db_session.add(estimate)
    db_session.commit()

    update_line_items(project.id, estimate.id, {"line_items": [{**row, "rate": 1.005, "amount": 9}]}, db_session, user.id)
    saved = get_estimate(project.id, scenario.id, db_session, user.id)
    assert saved["line_items"][0]["amount"] == 1.01
    assert saved["line_items"][0]["rate_source"] == "manual_override"
    assert "rate_region" not in saved["line_items"][0]
    assert saved["total_cost_estimate"] == saved["cost_summary"]["total_medium"] == 1.17
    assert b"1.01" in build_boq_csv(saved["line_items"], "Test estimate")


def test_timeline_estimate_flyover():
    result = estimate_months("flyover", 500)
    assert result["estimated_months_medium"] > 0
    assert result["estimated_months_low"] < result["estimated_months_medium"]


def test_auto_utm_bengaluru():
    epsg = estimate_utm_epsg(77.5946, 12.9716)
    assert epsg in (32643, 32743)  # northern/southern hemisphere UTM zone 43
