"""Tests for per-user custom rate overrides and non-admin Rate Library access."""

import pytest

from app.core.security import get_current_user
from app.db.models import RateItem, User
from app.main import app
from app.services.calculations.cost import get_rates


def _make_user(db_session, *, email: str, role: str = "user") -> User:
    u = User(name=email.split("@")[0], email=email, role=role, plan="free")
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)
    return u


def _as_user(user: User):
    app.dependency_overrides[get_current_user] = lambda: user


def _seed_default_rate(db_session, code="CONC-M25", rate=7500.0) -> RateItem:
    item = RateItem(
        user_id=None,
        region="default",
        item_code=code,
        item_name="Concrete M25",
        unit="m3",
        rate=rate,
        currency="INR",
    )
    db_session.add(item)
    db_session.commit()
    db_session.refresh(item)
    return item


def test_regular_user_can_override_without_mutating_global_default(client, db_session):
    alice = _make_user(db_session, email="alice@example.test", role="user")
    bob = _make_user(db_session, email="bob@example.test", role="user")
    default_item = _seed_default_rate(db_session, "CONC-M25", 7500.0)

    try:
        _as_user(alice)
        listed = client.get("/api/admin/rates").json()
        assert len(listed) == 1
        assert listed[0]["rate"] == 7500.0
        assert listed[0]["is_custom"] is False
        assert listed[0]["scope"] == "default"

        # Editing default row forks a personal override for Alice only.
        override = client.put(
            f"/api/admin/rates/{default_item.id}",
            json={
                "region": "default",
                "item_code": "CONC-M25",
                "item_name": "Concrete M25 (Alice site)",
                "unit": "m3",
                "rate": 8200.0,
                "currency": "INR",
            },
        )
        assert override.status_code == 200
        body = override.json()
        assert body["is_custom"] is True
        assert body["scope"] == "custom"
        assert body["id"] != default_item.id
        override_id = body["id"]

        # Estimator lookup honors Alice's override, not Bob's.
        assert get_rates(db_session, "default", user_id=alice.id)["CONC-M25"].rate == 8200.0
        assert get_rates(db_session, "default", user_id=bob.id)["CONC-M25"].rate == 7500.0

        # Bob still sees global default and cannot modify or delete Alice's override.
        _as_user(bob)
        bob_list = client.get("/api/admin/rates").json()
        assert bob_list[0]["rate"] == 7500.0
        assert bob_list[0]["is_custom"] is False

        assert client.delete(f"/api/admin/rates/{default_item.id}").status_code == 403
        assert client.delete(f"/api/admin/rates/{override_id}").status_code == 403
        assert (
            client.put(
                f"/api/admin/rates/{override_id}",
                json={
                    "region": "default",
                    "item_code": "CONC-M25",
                    "item_name": "Hack",
                    "unit": "m3",
                    "rate": 1.0,
                    "currency": "INR",
                },
            ).status_code
            == 403
        )

        # Alice can create her own rate and reset her override back to global default.
        _as_user(alice)
        created = client.post(
            "/api/admin/rates",
            json={
                "region": "default",
                "item_code": "TIMBER-1",
                "item_name": "Shuttering Timber",
                "unit": "m3",
                "rate": 52000.0,
                "currency": "INR",
                "scope": "default",  # non-admin cannot publish global default
            },
        )
        assert created.status_code == 201
        assert created.json()["is_custom"] is True

        # Reset override restores default rate in Alice's merged view.
        assert client.delete(f"/api/admin/rates/{override_id}").status_code == 204
        after_reset = [r for r in client.get("/api/admin/rates").json() if r["item_code"] == "CONC-M25"][0]
        assert after_reset["rate"] == 7500.0
        assert after_reset["is_custom"] is False
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("bad_rate", [-1.0, float("nan"), float("inf")])
def test_rates_reject_invalid_numbers(client, db_session, bad_rate):
    import math
    if not math.isfinite(bad_rate):
        from pydantic import ValidationError
        from app.api.routes.rates import RateIn
        with pytest.raises(ValidationError):
            RateIn(item_code="X", item_name="X", unit="m3", rate=bad_rate)
        return
    user = _make_user(db_session, email="valid@example.test", role="user")
    try:
        _as_user(user)
        res = client.post(
            "/api/admin/rates",
            json={"item_code": "BAD", "item_name": "Bad", "unit": "m3", "rate": bad_rate},
        )
        assert res.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_user_rates_with_unpriced_rows_emit_null_amounts(db_session):
    from app.services.calculations.cost import build_line_items, cost_summary

    _seed_default_rate(db_session, "CONC-M25", 7500.0)
    rates = get_rates(db_session, "default")
    rows = build_line_items(
        [
            {"item_code": "CONC-M25", "quantity": 2.0, "unit": "m3"},
            {"item_code": "CUSTOM-UNKNOWN", "quantity": 4.0, "unit": "nos"},
        ],
        rates,
    )
    assert rows[0]["pricing_status"] == "priced"
    assert rows[0]["amount"] == 15000.0
    assert rows[1]["rate"] is None
    assert rows[1]["amount"] is None
    assert rows[1]["pricing_status"] == "unknown"
    summary = cost_summary(rows)
    assert summary["total_status"] == "PARTIAL_EXCLUSIONS"
    assert summary["unpriced_item_count"] == 1
    assert summary["unpriced_item_codes"] == ["CUSTOM-UNKNOWN"]


def test_wave3_5node_dag_uses_user_regional_rate_override(db_session):
    from app.services.cad_kernel.models import CadDocumentV1, Wall2D
    from app.services.governance.dependency_graph import propagate_draft_mutation

    user = _make_user(db_session, email="dag-rates@example.test")
    _seed_default_rate(db_session, "CONC-M25", 7500.0)
    db_session.add(
        RateItem(
            user_id=user.id,
            region="default",
            item_code="CONC-M25",
            item_name="Concrete M25 (Custom)",
            unit="m3",
            rate=9200.0,
            currency="INR",
        )
    )
    db_session.commit()

    doc = CadDocumentV1(
        walls=[Wall2D(entity_id="w1", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.2, height_m=3.0)]
    )
    res = propagate_draft_mutation(
        "drft_user_rate",
        expected_draft_version=1,
        state={
            "cad_doc": doc,
            "db": db_session,
            "user_id": user.id,
            "quantities": [
                {"item_code": "CONC-M25", "item_name": "Wall Masonry", "unit": "m3", "quantity": 3.0},
            ],
        },
    )
    assert res["recalculation_summary"]["cost_summary"]["direct_cost"] == 27600.0
