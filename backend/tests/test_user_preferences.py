"""Tests for persisted engineering defaults, billing profile, contingency overrides, and consumers."""

import pytest
from pydantic import ValidationError

from app.api.routes.site_assistant import AssistantUserPreferences
from app.core.config import settings
from app.core.security import DEV_USER_ID
from app.db.models import DesignScenario, Project, QuantityEstimate, User
from app.services.calculations.cost import cost_summary


@pytest.fixture(autouse=True)
def _disable_jwt_in_prefs_tests(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", False)
    monkeypatch.setattr(settings, "FIREBASE_AUTH_ENABLED", False)


def _ensure_dev_user(db_session) -> User:
    user = db_session.get(User, DEV_USER_ID)
    if user is None:
        user = User(
            id=DEV_USER_ID,
            name="Test Engineer",
            email="test@struvocivil.local",
            role="admin",
            plan="admin",
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
    return user


def test_preferences_defaults_and_partial_persistence(client, db_session):
    _ensure_dev_user(db_session)

    res = client.get("/api/auth/preferences")
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "default"
    assert body["preferences"]["units"] == "metric"
    assert body["preferences"]["currency"] == "INR"
    assert body["preferences"]["contingencyPct"] == 10
    assert body["preferences"]["codeStandard"] == "IS_456"
    assert body["preferences"]["concreteGrade"] == "M25"
    assert body["preferences"]["steelGrade"] == "Fe500"
    assert body["preferences"]["language"] == "en"
    assert body["preferences"]["showDualUnits"] is True
    assert body["preferences"]["bilingualDrawingLabels"] is False

    put = client.put(
        "/api/auth/preferences",
        json={
            "preferences": {
                "units": "imperial",
                "currency": "USD",
                "contingencyPct": 15,
                "codeStandard": "ACI_318",
                "concreteGrade": "M30",
                "steelGrade": "Fe550",
                "showGridHelper": False,
                "assistantDetail": "detailed",
                "language": "te",
                "showDualUnits": False,
                "bilingualDrawingLabels": True,
            }
        },
    )
    assert put.status_code == 200
    updated = put.json()
    assert updated["source"] == "server"
    assert updated["preferences"]["units"] == "imperial"
    assert updated["preferences"]["currency"] == "USD"
    assert updated["preferences"]["contingencyPct"] == 15
    assert updated["preferences"]["codeStandard"] == "ACI_318"
    assert updated["preferences"]["concreteGrade"] == "M30"
    assert updated["preferences"]["steelGrade"] == "Fe550"
    assert updated["preferences"]["showGridHelper"] is False
    assert updated["preferences"]["assistantDetail"] == "detailed"
    assert updated["preferences"]["language"] == "te"
    assert updated["preferences"]["showDualUnits"] is False
    assert updated["preferences"]["bilingualDrawingLabels"] is True

    # Updating only billing_profile must preserve saved engineering preferences.
    put_profile = client.put(
        "/api/auth/preferences",
        json={
            "billing_profile": {
                "companyName": "  Apex Civil Consultants  ",
                "taxId": "29abcde1234f1z5",
            }
        },
    )
    assert put_profile.status_code == 200
    after = client.get("/api/auth/preferences").json()
    assert after["source"] == "server"
    assert after["preferences"]["units"] == "imperial"
    assert after["preferences"]["currency"] == "USD"
    assert after["billing_profile"]["companyName"] == "Apex Civil Consultants"
    assert after["billing_profile"]["taxId"] == "29ABCDE1234F1Z5"


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"preferences": {"units": "yards"}},
        {"preferences": {"currency": "JPY"}},
        {"preferences": {"contingencyPct": 22}},
        {"preferences": {"codeStandard": "BS_8110"}},
        {"preferences": {"concreteGrade": "M50"}},
        {"preferences": {"steelGrade": "Fe600"}},
        {"preferences": {"language": "fr"}},
        {"preferences": {"unexpectedField": True}},
        {"extraTopLevel": "nope"},
    ],
)
def test_preferences_reject_invalid_payloads(client, db_session, bad_payload):
    _ensure_dev_user(db_session)
    res = client.put("/api/auth/preferences", json=bad_payload)
    assert res.status_code == 422


def test_create_project_inherits_user_unit_preference(client, db_session):
    _ensure_dev_user(db_session)
    client.put("/api/auth/preferences", json={"preferences": {"units": "imperial"}})

    inherited = client.post("/api/projects", json={"name": "Imperial Bridge"})
    assert inherited.status_code in (200, 201)
    assert inherited.json()["units"] == "imperial"

    explicit = client.post("/api/projects", json={"name": "Metric Tower", "units": "metric"})
    assert explicit.status_code in (200, 201)
    assert explicit.json()["units"] == "metric"


def test_cost_summary_contingency_override_and_clamping():
    items = [
        {"item_code": "C1", "item_name": "Concrete", "category": "Structure", "quantity": 10, "unit": "m3", "rate": 1000, "amount": 10000, "currency": "INR"}
    ]
    default_sum = cost_summary(items)
    assert default_sum["contingency_percent"] == 10.0
    assert default_sum["contingency_source"] == "DEFAULT"
    assert default_sum["contingency"] == 1000.0

    user_5 = cost_summary(items, contingency_percent=5)
    assert user_5["contingency_percent"] == 5.0
    assert user_5["contingency_source"] == "USER"
    assert user_5["contingency"] == 500.0

    clamped_low = cost_summary(items, contingency_percent=-10)
    assert clamped_low["contingency_percent"] == 0.0
    assert clamped_low["contingency_source"] == "USER"

    clamped_high = cost_summary(items, contingency_percent=99)
    assert clamped_high["contingency_percent"] == 35.0
    assert clamped_high["contingency_source"] == "USER"


def test_get_estimate_applies_saved_user_contingency(client, db_session):
    user = _ensure_dev_user(db_session)
    client.put("/api/auth/preferences", json={"preferences": {"contingencyPct": 15}})

    proj = Project(name="Est Proj", user_id=user.id, project_type="building", center_lng=77.0, center_lat=12.0)
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="Base", input_parameters_json={}, design_output_json={})
    db_session.add(scen)
    db_session.flush()
    est = QuantityEstimate(
        design_scenario_id=scen.id,
        concrete_m3=10,
        cement_bags=80,
        steel_kg=500,
        rebar_kg=500,
        excavation_m3=20,
        backfill_m3=10,
        formwork_sqm=40,
        asphalt_m3=0,
        pipe_length_m=0,
        pipe_diameter_mm=0,
        total_cost_estimate=12100,
        line_items_json=[
            {"item_code": "C1", "item_name": "RCC", "category": "Structure", "quantity": 10, "unit": "m3", "rate": 1000, "amount": 10000, "currency": "INR"}
        ],
    )
    db_session.add(est)
    db_session.commit()

    res = client.get(f"/api/projects/{proj.id}/estimates?scenario_id={scen.id}")
    assert res.status_code == 200
    summary = res.json()["cost_summary"]
    assert summary["contingency_percent"] == 15.0
    assert summary["contingency_source"] == "USER"
    assert summary["contingency"] == 1500.0


def test_assistant_user_preferences_strict_validation():
    valid = AssistantUserPreferences(
        units="imperial",
        currency="USD",
        code_standard="ACI_318",
        contingency_pct=15,
        concrete_grade="M30",
        steel_grade="Fe550",
        assistant_detail="detailed",
        language="hi",
        show_dual_units=False,
        bilingual_drawing_labels=True,
    )
    assert valid.units == "imperial"
    assert valid.language == "hi"
    assert valid.show_dual_units is False
    assert valid.bilingual_drawing_labels is True
    with pytest.raises(ValidationError):
        AssistantUserPreferences(units="metric", extra_bad="x")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        AssistantUserPreferences(contingency_pct=12)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        AssistantUserPreferences(language="es")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        AssistantUserPreferences(show_dual_units="yes")  # type: ignore[arg-type]
