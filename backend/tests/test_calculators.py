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
    assert (wrong_unit[0]["rate_source"], wrong_unit[0]["rate"], wrong_unit[0]["amount"], wrong_unit[0]["pricing_status"]) == (
        "unit_mismatch",
        None,
        None,
        "unknown",
    )

    summary = cost_summary([{"amount": 1.01, "currency": "INR"}])
    assert summary["contingency"] == 0.10
    assert summary["design_survey_approval"] == 0.06
    assert summary["total_medium"] == 1.17
    assert summary["total_status"] == "COMPLETE"
    assert summary["unpriced_item_count"] == 0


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


def test_null_safe_cost_hygiene_across_calculators_and_consumers(db_session):
    from app.api.routes.estimates import get_estimate, update_line_items
    from app.db.models import DesignScenario, ModelRevision, Project, QuantityEstimate, User
    from app.services.calculations.cost import (
        compute_components_boq_summary,
        resolve_universal_component_cost,
    )
    from app.services.design.geometry_simplify import approximate_boq_from_inputs
    from app.services.exports.pdf_report import build_pdf

    assert line_amount(10.0, None) is None

    # TIMBER-GLT fallback rate and unknown item code behavior
    items = build_line_items(
        [
            {"item_code": "TIMBER-GLT", "item_name": "Glulam", "category": "structure", "quantity": 2.0, "unit": "m3", "assumption": "test"},
            {"item_code": "MISSING-1", "item_name": "Mystery item", "category": "structure", "quantity": 5.0, "unit": "nos", "assumption": "test"},
        ],
        {},
    )
    assert items[0]["rate"] == 82000.0
    assert items[0]["amount"] == 164000.0
    assert items[0]["pricing_status"] == "priced"
    assert items[1]["rate"] is None
    assert items[1]["amount"] is None
    assert items[1]["rate_source"] == "unpriced"
    assert items[1]["pricing_status"] == "unknown"

    summary = cost_summary(items)
    assert summary["direct_cost"] == 164000.0
    assert summary["unpriced_item_count"] == 1
    assert summary["unpriced_item_codes"] == ["MISSING-1"]
    assert summary["total_status"] == "PARTIAL_EXCLUSIONS"

    # resolve_universal_component_cost and compute_components_boq_summary with unknown material family
    known_comp = {
        "id": "c1",
        "category": "columns",
        "universal": {"material": {"family": "concrete"}, "quantities": {"volume_m3": 10.0, "mass_kg": 24000.0, "count": 2}},
    }
    unknown_comp = {
        "id": "c2",
        "category": "cladding",
        "universal": {"material": {"family": "unobtainium_alloy"}, "quantities": {"volume_m3": 4.0, "mass_kg": 800.0, "count": 1}},
    }
    rc_unknown = resolve_universal_component_cost(unknown_comp, jurisdiction="IN")
    assert rc_unknown["rate_usd_m3"] is None
    assert rc_unknown["cost_usd"] is None
    assert rc_unknown["cost_local"] is None
    assert rc_unknown["pricing_status"] == "unknown"

    boq_summary = compute_components_boq_summary([known_comp, unknown_comp], jurisdiction="IN")
    assert boq_summary["unpriced_item_count"] == 1
    assert boq_summary["unpriced_item_codes"] == ["c2"]
    assert boq_summary["total_status"] == "PARTIAL_EXCLUSIONS"
    assert boq_summary["estimated_cost_usd"] > 0
    unknown_row = next(r for r in boq_summary["line_items"] if r["material_family"] == "unobtainium_alloy")
    assert unknown_row["cost_usd"] is None
    assert unknown_row["cost_local"] is None
    assert unknown_row["pricing_status"] == "unknown"

    # geometry_simplify preserves None rate and 0.0 rate without fabricating 1.0
    approx = approximate_boq_from_inputs(
        [
            {"item_code": "A", "item_name": "Missing rate", "quantity": 10, "rate": None},
            {"item_code": "B", "item_name": "Zero rate", "quantity": 10, "rate": 0.0},
            {"item_code": "C", "item_name": "Priced", "quantity": 2, "rate": 50.0},
        ]
    )
    assert approx["line_items"][0]["rate"] is None
    assert approx["line_items"][0]["amount"] is None
    assert approx["line_items"][0]["pricing_status"] == "unknown"
    assert approx["line_items"][1]["rate"] == 0.0
    assert approx["line_items"][1]["amount"] == 0.0
    assert approx["cost_summary"]["direct_cost"] == 100.0
    assert approx["cost_summary"]["unpriced_item_count"] == 1
    assert approx["cost_summary"]["total_status"] == "PARTIAL_EXCLUSIONS"

    # estimates.py accepts rate=None, filters by revision_id, and pdf_report handles null rows
    user = User(name="Null estimator", email="nullest@example.invalid")
    db_session.add(user)
    db_session.flush()
    project = Project(name="Null BOQ test", user_id=user.id)
    db_session.add(project)
    db_session.flush()
    scenario = DesignScenario(name="Null scenario", project_id=project.id)
    db_session.add(scenario)
    db_session.flush()
    rev = ModelRevision(
        project_id=project.id,
        design_scenario_id=scenario.id,
        revision_number=1,
        document_json={"schema_version": 1, "project_id": project.id, "scenario_id": scenario.id, "components": []},
        source="manual_edit",
    )
    db_session.add(rev)
    db_session.flush()
    est = QuantityEstimate(
        design_scenario_id=scenario.id,
        model_revision_id=rev.id,
        line_items_json=[
            {"item_code": "CONC", "item_name": "Concrete", "category": "structure", "quantity": 10, "unit": "m3", "rate": 500, "amount": 5000, "currency": "INR"},
            {"item_code": "MYST", "item_name": "Mystery", "category": "structure", "quantity": 2, "unit": "nos", "rate": None, "amount": None, "currency": "INR"},
        ],
        total_cost_estimate=5800.0,
    )
    db_session.add(est)
    db_session.commit()

    updated = update_line_items(
        project.id,
        est.id,
        {
            "line_items": [
                {"item_code": "CONC", "item_name": "Concrete", "category": "structure", "quantity": 10, "unit": "m3", "rate": 500, "currency": "INR"},
                {"item_code": "MYST", "item_name": "Mystery", "category": "structure", "quantity": 2, "unit": "nos", "rate": None, "currency": "INR"},
            ]
        },
        db_session,
        user.id,
    )
    assert updated["line_items"][1]["rate"] is None
    assert updated["line_items"][1]["amount"] is None
    assert updated["line_items"][1]["pricing_status"] == "unknown"
    assert updated["cost_summary"]["total_status"] == "PARTIAL_EXCLUSIONS"
    assert updated["cost_summary"]["unpriced_item_count"] == 1

    fetched_rev = get_estimate(project.id, scenario_id=scenario.id, revision_id=rev.id, db=db_session, user_id=user.id)
    assert fetched_rev is not None
    assert fetched_rev["id"] == est.id
    assert get_estimate(project.id, scenario_id=scenario.id, revision_id=rev.id + 999, db=db_session, user_id=user.id) is None

    pdf_bytes = build_pdf(project, None, scenario, est)
    assert pdf_bytes.startswith(b"%PDF")
