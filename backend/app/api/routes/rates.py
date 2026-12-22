import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.security import ROLE_ADMIN, get_current_user
from app.db.models import RateItem, User
from app.db.session import get_db
from app.services.audit import log_audit_event

router = APIRouter(prefix="/api/admin/rates", tags=["rates"])


class RateIn(BaseModel):
    region: str = Field(default="default", min_length=1, max_length=100)
    item_code: str = Field(min_length=1, max_length=50)
    item_name: str = Field(min_length=1, max_length=255)
    unit: str = Field(min_length=1, max_length=20)
    rate: float
    currency: str = Field(default="INR", min_length=1, max_length=10)
    scope: Literal["default", "custom"] | None = None

    @field_validator("rate")
    @classmethod
    def _valid_rate(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0:
            raise ValueError("Rate must be a finite, non-negative number")
        return value


def _is_admin(user: User) -> bool:
    return (user.role or "").lower() == ROLE_ADMIN


def _out(r: RateItem) -> dict:
    is_custom = r.user_id is not None
    return {
        "id": r.id,
        "region": r.region,
        "item_code": r.item_code,
        "item_name": r.item_name,
        "unit": r.unit,
        "rate": r.rate,
        "currency": r.currency,
        "updated_at": r.updated_at,
        "is_custom": is_custom,
        "scope": "custom" if is_custom else "default",
    }


def _merged_rates(db: Session, region: str, user_id: int) -> list[RateItem]:
    defaults = (
        db.query(RateItem)
        .filter(RateItem.region == region, RateItem.user_id.is_(None))
        .all()
    )
    merged: dict[str, RateItem] = {r.item_code: r for r in defaults}
    overrides = (
        db.query(RateItem)
        .filter(RateItem.region == region, RateItem.user_id == user_id)
        .all()
    )
    for r in overrides:
        merged[r.item_code] = r
    return sorted(merged.values(), key=lambda r: r.item_code.lower())


@router.get("")
def list_rates(
    region: str = "default",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return global default rates overlaid with the current user's personal custom rates."""
    return [_out(r) for r in _merged_rates(db, region, user.id)]


@router.post("", status_code=201)
def create_rate(
    payload: RateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a custom rate for the current user (admins may also publish global defaults)."""
    is_admin = _is_admin(user)
    target_scope = payload.scope if (is_admin and payload.scope is not None) else ("default" if is_admin else "custom")
    owner_id = None if target_scope == "default" else user.id
    item_code = payload.item_code.strip().upper()
    region = payload.region.strip() or "default"

    existing_query = db.query(RateItem).filter(
        RateItem.region == region,
        RateItem.item_code == item_code,
    )
    existing = (
        existing_query.filter(RateItem.user_id.is_(None)).first()
        if owner_id is None
        else existing_query.filter(RateItem.user_id == owner_id).first()
    )
    data = {
        "region": region,
        "item_code": item_code,
        "item_name": payload.item_name.strip(),
        "unit": payload.unit.strip(),
        "rate": payload.rate,
        "currency": payload.currency.strip().upper(),
    }
    if existing is not None:
        for key, value in data.items():
            setattr(existing, key, value)
        rate = existing
    else:
        rate = RateItem(user_id=owner_id, **data)
        db.add(rate)

    db.commit()
    db.refresh(rate)
    log_audit_event(
        db,
        user_id=user.id,
        action="rate.create",
        entity_type="rate",
        entity_id=rate.id,
        metadata={"item_code": rate.item_code, "region": rate.region, "rate": rate.rate, "scope": target_scope},
        request=request,
    )
    return _out(rate)


@router.put("/{rate_id}")
def update_rate(
    rate_id: int,
    payload: RateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update a rate: admins edit in place; non-admins edit their own overrides or fork a global default."""
    rate = db.get(RateItem, rate_id)
    if rate is None:
        raise HTTPException(404, "Rate not found")

    is_admin = _is_admin(user)
    if not is_admin and rate.user_id is not None and rate.user_id != user.id:
        raise HTTPException(403, "You cannot modify another user's custom rate")

    region = payload.region.strip() or "default"
    item_code = payload.item_code.strip().upper()
    data = {
        "region": region,
        "item_code": item_code,
        "item_name": payload.item_name.strip(),
        "unit": payload.unit.strip(),
        "rate": payload.rate,
        "currency": payload.currency.strip().upper(),
    }

    if not is_admin and rate.user_id is None:
        override = (
            db.query(RateItem)
            .filter(
                RateItem.user_id == user.id,
                RateItem.region == region,
                RateItem.item_code == item_code,
            )
            .first()
        )
        if override is None:
            override = RateItem(user_id=user.id, **data)
            db.add(override)
        else:
            for key, value in data.items():
                setattr(override, key, value)
        target = override
        action = "rate.override"
    else:
        for key, value in data.items():
            setattr(rate, key, value)
        target = rate
        action = "rate.update"

    db.commit()
    db.refresh(target)
    log_audit_event(
        db,
        user_id=user.id,
        action=action,
        entity_type="rate",
        entity_id=target.id,
        metadata={"item_code": target.item_code, "region": target.region, "rate": target.rate, "scope": "custom" if target.user_id is not None else "default"},
        request=request,
    )
    return _out(target)


@router.delete("/{rate_id}", status_code=204)
def delete_rate(
    rate_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Delete a rate: admins may delete any row; non-admins may only remove their own custom overrides."""
    rate = db.get(RateItem, rate_id)
    if rate is None:
        raise HTTPException(404, "Rate not found")

    if not _is_admin(user):
        if rate.user_id is None:
            raise HTTPException(403, "Standard default rates cannot be deleted by non-admin users; edit the rate to save a personal override instead.")
        if rate.user_id != user.id:
            raise HTTPException(403, "You cannot delete another user's custom rate")

    meta = {"item_code": rate.item_code, "region": rate.region, "scope": "custom" if rate.user_id is not None else "default"}
    db.delete(rate)
    db.commit()
    log_audit_event(
        db,
        user_id=user.id,
        action="rate.delete",
        entity_type="rate",
        entity_id=rate_id,
        metadata=meta,
        request=request,
    )
