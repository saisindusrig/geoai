"""Unit tests for deterministic calculators (no LLM)."""

from app.services.calculations.cost import build_line_items, cost_summary, line_amount
from app.services.calculations.timeline import estimate_months
from app.services.geospatial.crs import estimate_utm_epsg


def test_cost_summary_from_line_items():
    from types import SimpleNamespace

    rates = {
        "CONC": SimpleNamespace(rate=5000.0, currency="INR"),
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
    items = build_line_items([{"item_code": "CONC-M25", "quantity": 1.005}], {})
    assert items[0]["quantity"] == 1.01
    assert items[0]["amount"] == 7575.0
    assert items[0]["rate_source"] == "planning_default"
    assert line_amount(1, 1.005) == 1.01

    summary = cost_summary([{"amount": 1.01, "currency": "INR"}])
    assert summary["contingency"] == 0.10
    assert summary["design_survey_approval"] == 0.06
    assert summary["total_medium"] == 1.17


def test_timeline_estimate_flyover():
    result = estimate_months("flyover", 500)
    assert result["estimated_months_medium"] > 0
    assert result["estimated_months_low"] < result["estimated_months_medium"]


def test_auto_utm_bengaluru():
    epsg = estimate_utm_epsg(77.5946, 12.9716)
    assert epsg in (32643, 32743)  # northern/southern hemisphere UTM zone 43
