import math
from decimal import InvalidOperation
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.disclaimer import DISCLAIMER
from app.core.security import get_current_user_id
from app.db.models import DesignScenario, QuantityEstimate, User
from app.db.session import get_db
from app.domain.user_preferences import resolve_user_preferences
from app.services.calculations.cost import cost_summary, line_amount

router = APIRouter(prefix="/api/projects/{project_id}/estimates", tags=["estimates"])


def latest_estimate(
    db: Session,
    project_id: int,
    scenario_id: int | None = None,
    revision_id: int | None = None,
) -> QuantityEstimate | None:
    query = (
        db.query(QuantityEstimate)
        .join(DesignScenario, QuantityEstimate.design_scenario_id == DesignScenario.id)
        .filter(DesignScenario.project_id == project_id)
    )
    if scenario_id is not None:
        query = query.filter(DesignScenario.id == scenario_id)
    if revision_id is not None:
        query = query.filter(QuantityEstimate.model_revision_id == revision_id)
    return query.order_by(QuantityEstimate.created_at.desc(), QuantityEstimate.id.desc()).first()


def _user_contingency_pct(db: Session | None, user_id: int | None) -> float | None:
    if db is None or user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None or user.preferences_json is None:
        return None
    return float(resolve_user_preferences(user.preferences_json).contingencyPct)


def estimate_out(e: QuantityEstimate, *, contingency_percent: float | None = None) -> dict:
    rows = e.line_items_json or []
    currencies = {(row.get("currency") or "INR").upper() for row in rows}
    try:
        summary = cost_summary(rows, contingency_percent=contingency_percent) if rows and len(currencies) == 1 else None
    except (KeyError, TypeError, ValueError, InvalidOperation):
        summary = None
    return {
        "id": e.id,
        "design_scenario_id": e.design_scenario_id,
        "concrete_m3": e.concrete_m3,
        "cement_bags": e.cement_bags,
        "steel_kg": e.steel_kg,
        "rebar_kg": e.rebar_kg,
        "excavation_m3": e.excavation_m3,
        "backfill_m3": e.backfill_m3,
        "formwork_sqm": e.formwork_sqm,
        "asphalt_m3": e.asphalt_m3,
        "pipe_length_m": e.pipe_length_m,
        "pipe_diameter_mm": e.pipe_diameter_mm,
        "total_cost_estimate": e.total_cost_estimate,
        "line_items": rows,
        "cost_summary": summary,
        "created_at": e.created_at,
        "disclaimer": DISCLAIMER,
    }


@router.get("")
def get_estimate(
    project_id: int,
    scenario_id: int | None = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    revision_id: int | None = None,
):
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="viewer")
    estimate = latest_estimate(db, project_id, scenario_id=scenario_id, revision_id=revision_id)
    if estimate is None:
        return None
    return estimate_out(estimate, contingency_percent=_user_contingency_pct(db, user_id))


@router.put("/{estimate_id}/line-items")
def update_line_items(
    project_id: int,
    estimate_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Inline BOQ editing: replace line items and recompute amounts/total."""
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="editor")
    estimate = (db.query(QuantityEstimate)
        .join(DesignScenario, QuantityEstimate.design_scenario_id == DesignScenario.id)
        .filter(QuantityEstimate.id == estimate_id, DesignScenario.project_id == project_id)
        .first())
    if estimate is None:
        raise HTTPException(404, "Estimate not found")
    line_items = payload.get("line_items")
    if not isinstance(line_items, list) or len(line_items) > 10000:
        raise HTTPException(422, "Body must contain 'line_items' list")
    validated = []
    previous_rows = estimate.line_items_json or []
    for index, item in enumerate(line_items):
        if not isinstance(item, dict):
            raise HTTPException(422, "Each BOQ row must be an object")
        qty_val = item.get("quantity")
        try:
            qty_valid = not isinstance(qty_val, bool) and isinstance(qty_val, (int, float)) and math.isfinite(qty_val) and qty_val >= 0
        except OverflowError:
            qty_valid = False
        if not qty_valid:
            raise HTTPException(422, "BOQ quantity must be a finite, non-negative number")

        rate_val = item.get("rate")
        if rate_val is not None:
            try:
                rate_valid = not isinstance(rate_val, bool) and isinstance(rate_val, (int, float)) and math.isfinite(rate_val) and rate_val >= 0
            except OverflowError:
                rate_valid = False
            if not rate_valid:
                raise HTTPException(422, "BOQ rate must be null or a finite, non-negative number")

        try:
            amount = line_amount(qty_val, rate_val)
            if amount is not None and not math.isfinite(amount):
                raise InvalidOperation
        except (InvalidOperation, OverflowError):
            raise HTTPException(422, "BOQ amount is outside the supported numeric range") from None
        currency = item.get("currency")
        if currency is not None and not isinstance(currency, str):
            raise HTTPException(422, "BOQ currency must be text")
        pricing_status = "priced" if amount is not None else "unknown"
        row = {**item, "rate": rate_val, "amount": amount, "pricing_status": pricing_status}
        previous = previous_rows[index] if index < len(previous_rows) else None
        if previous and previous.get("item_code") == row.get("item_code") and previous.get("rate") != row["rate"]:
            if row["rate"] is None:
                if row.get("rate_source") != "unit_mismatch":
                    row["rate_source"] = "unpriced"
            else:
                row["rate_source"] = "manual_override"
            row.pop("rate_region", None)
            row.pop("rate_updated_at", None)
        validated.append(row)
    currencies = {(row.get("currency") or "INR").upper() for row in validated}
    if len(currencies) > 1:
        raise HTTPException(422, "BOQ rows must use the same currency")
    contingency_pct = _user_contingency_pct(db, user_id)
    try:
        summary = cost_summary(validated, contingency_percent=contingency_pct)
        if not math.isfinite(summary["total_medium"]):
            raise InvalidOperation
    except (InvalidOperation, OverflowError):
        raise HTTPException(422, "BOQ total is outside the supported numeric range") from None
    estimate.line_items_json = validated
    estimate.total_cost_estimate = summary["total_medium"]
    db.commit()
    return estimate_out(estimate, contingency_percent=contingency_pct)
