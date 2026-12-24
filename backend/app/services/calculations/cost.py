"""Cost estimation from quantities x regional rates, with low/med/high range."""

import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import RateItem

CONTINGENCY_PERCENT = 10.0
DESIGN_SURVEY_APPROVAL_PERCENT = 6.0  # placeholder for soft costs
RANGE_LOW_FACTOR = 0.85
RANGE_HIGH_FACTOR = 1.30

JURISDICTION_CURRENCY_PROFILES: dict[str, dict[str, Any]] = {
    "IN": {"currency": "INR", "cost_multiplier_from_usd": 1.0, "fx_per_usd": 83.0},
    "US": {"currency": "USD", "cost_multiplier_from_usd": 1.35, "fx_per_usd": 1.0},
    "EU": {"currency": "EUR", "cost_multiplier_from_usd": 1.28, "fx_per_usd": 0.92},
    "UK": {"currency": "GBP", "cost_multiplier_from_usd": 1.32, "fx_per_usd": 0.79},
    "AE": {"currency": "AED", "cost_multiplier_from_usd": 1.18, "fx_per_usd": 3.67},
    "SG": {"currency": "SGD", "cost_multiplier_from_usd": 1.30, "fx_per_usd": 1.34},
    "AU": {"currency": "AUD", "cost_multiplier_from_usd": 1.34, "fx_per_usd": 1.52},
}

# Single source of truth for canonical volumetric USD material rates (aligned with 4D & BOQ engines)
CANONICAL_MATERIAL_USD_M3: dict[str, float] = {
    "concrete": 165.0,
    "steel": 1450.0,
    "rebar": 1950.0,
    "asphalt": 210.0,
    "earthwork": 24.0,
    "earth": 24.0,
    "masonry": 135.0,
    "timber": 680.0,
    "glazing": 890.0,
    "glass": 890.0,
    "polymer": 420.0,
    "composite": 1150.0,
    "elastomer": 950.0,
    "envelope": 540.0,
    "copper": 2200.0,
    "aluminium": 1650.0,
    "aluminum": 1650.0,
    "pipe": 480.0,
    "blinding": 95.0,
}

DEFAULT_FALLBACK_RATES: dict[str, tuple[str, float]] = {
    "CONC-M10-PCC": ("m3", 5200.0),
    "CONC-M25": ("m3", 7500.0),
    "CONC-M35": ("m3", 8500.0),
    "CONC-M40": ("m3", 9500.0),
    "CONC-PILE": ("m3", 9200.0),
    "STEEL-FE500": ("kg", 75.0),
    "STEEL-STRUCT": ("kg", 95.0),
    "PT-STRAND": ("kg", 185.0),
    "CEMENT-BAG": ("bag", 420.0),
    "EXC-SOIL": ("m3", 250.0),
    "BACKFILL": ("m3", 180.0),
    "FORMWORK": ("sqm", 650.0),
    "ASPHALT": ("m3", 11000.0),
    "PIPE-RCC-600": ("m", 2200.0),
    "PIPE-HDPE-300": ("m", 1400.0),
    "BEDDING-SAND": ("m3", 900.0),
    "ROAD-BASE": ("m3", 1800.0),
    "BARRIER": ("m", 3500.0),
    "DRAIN-PVC": ("m", 850.0),
    "GLAZING-CW": ("sqm", 4200.0),
    "CLADDING-AL": ("sqm", 2800.0),
    "ROOF-SHEET": ("sqm", 1450.0),
    "LIGHT-POLE": ("nos", 38000.0),
    "TIMBER-STRUCT": ("m3", 65000.0),
    "TIMBER-GLT": ("m3", 82000.0),
}


def resolve_revision_impact_rates(jurisdiction: str = "IN") -> dict[str, float]:
    """Return canonical unit rates anchored to DEFAULT_FALLBACK_RATES and regional FX multipliers."""
    jur = JURISDICTION_CURRENCY_PROFILES.get(jurisdiction, JURISDICTION_CURRENCY_PROFILES["IN"])
    scale = float(jur["cost_multiplier_from_usd"]) * (float(jur["fx_per_usd"]) / 83.0)
    return {
        "concrete_m3": round(DEFAULT_FALLBACK_RATES["CONC-M35"][1] * scale, 2),
        "blinding_m3": round(DEFAULT_FALLBACK_RATES["CONC-M10-PCC"][1] * scale, 2),
        "asphalt_m3": round(DEFAULT_FALLBACK_RATES["ASPHALT"][1] * scale, 2),
        "excavation_m3": round(DEFAULT_FALLBACK_RATES["EXC-SOIL"][1] * scale, 2),
        "backfill_m3": round(DEFAULT_FALLBACK_RATES["BACKFILL"][1] * scale, 2),
        "steel_kg": round(DEFAULT_FALLBACK_RATES["STEEL-FE500"][1] * scale, 2),
        "rebar_kg": round(DEFAULT_FALLBACK_RATES["STEEL-FE500"][1] * scale, 2),
        "timber_m3": round(DEFAULT_FALLBACK_RATES["TIMBER-STRUCT"][1] * scale, 2),
        "pipe_m": round(DEFAULT_FALLBACK_RATES["PIPE-RCC-600"][1] * scale, 2),
        "drainage_m": round(DEFAULT_FALLBACK_RATES["DRAIN-PVC"][1] * scale, 2),
        "barrier_m": round(DEFAULT_FALLBACK_RATES["BARRIER"][1] * scale, 2),
        "glazing_sqm": round(DEFAULT_FALLBACK_RATES["GLAZING-CW"][1] * scale, 2),
        "cladding_sqm": round(DEFAULT_FALLBACK_RATES["CLADDING-AL"][1] * scale, 2),
        "roofing_sqm": round(DEFAULT_FALLBACK_RATES["ROOF-SHEET"][1] * scale, 2),
        "lighting_nos": round(DEFAULT_FALLBACK_RATES["LIGHT-POLE"][1] * scale, 2),
        "currency": str(jur["currency"]),
    }


def resolve_universal_component_cost(
    component: dict[str, Any],
    *,
    jurisdiction: str = "IN",
    apply_regional_multiplier: bool = True,
) -> dict[str, Any]:
    """Resolve authoritative USD & local cost for one UniversalComponent using CANONICAL_MATERIAL_USD_M3."""
    jur = JURISDICTION_CURRENCY_PROFILES.get(jurisdiction, JURISDICTION_CURRENCY_PROFILES["IN"])
    mult = float(jur["cost_multiplier_from_usd"]) if apply_regional_multiplier else 1.0
    fx = float(jur["fx_per_usd"])
    currency = str(jur["currency"])

    u = component.get("universal") if isinstance(component.get("universal"), dict) else {}
    q = u.get("quantities") if isinstance(u.get("quantities"), dict) else {}
    m = u.get("material") if isinstance(u.get("material"), dict) else {}
    raw_fam = m.get("family") or component.get("material_family")
    fam = str(raw_fam).strip().lower() if raw_fam is not None and str(raw_fam).strip() else "concrete"
    cat = str(component.get("category") or "general").lower()

    cq = component.get("quantity") if isinstance(component.get("quantity"), dict) else {}
    meta = component.get("metadata") if isinstance(component.get("metadata"), dict) else {}
    if (
        component.get("quantity_included") is False
        or cq.get("included") is False
        or q.get("included") is False
        or meta.get("quantity_included") is False
    ):
        return {
            "category": cat,
            "material_family": fam,
            "count": 0,
            "volume_m3": 0.0,
            "mass_kg": 0.0,
            "rate_usd_m3": 0.0,
            "cost_usd": 0.0,
            "cost_local": 0.0,
            "currency": currency,
            "pricing_status": "excluded",
        }

    vol = float(q.get("volume_m3") or 0.0)
    mass = float(q.get("mass_kg") or 0.0)
    if vol <= 0.0 and cq:
        vol = float(cq.get("volume_m3") or 0.0)
        mass = float(cq.get("mass_kg") or 0.0)

    override_rate_raw = (
        component.get("rate_usd_m3")
        if component.get("rate_usd_m3") is not None
        else q.get("rate_usd_m3")
    )
    base_usd_rate: float | None = None
    if (
        override_rate_raw is not None
        and not isinstance(override_rate_raw, bool)
        and isinstance(override_rate_raw, (int, float))
        and math.isfinite(float(override_rate_raw))
        and float(override_rate_raw) >= 0.0
    ):
        base_usd_rate = float(override_rate_raw)
    else:
        base_usd_rate = CANONICAL_MATERIAL_USD_M3.get(fam)

    if base_usd_rate is None:
        return {
            "category": str(component.get("category") or "general"),
            "material_family": fam,
            "count": int(q.get("count") or 1),
            "volume_m3": vol,
            "mass_kg": mass,
            "rate_usd_m3": None,
            "cost_usd": None,
            "cost_local": None,
            "currency": currency,
            "pricing_status": "unknown",
        }

    usd_rate = base_usd_rate * mult
    cost_usd = vol * usd_rate
    cost_local = cost_usd * fx
    return {
        "category": str(component.get("category") or "general"),
        "material_family": fam,
        "count": int(q.get("count") or 1),
        "volume_m3": vol,
        "mass_kg": mass,
        "rate_usd_m3": usd_rate,
        "cost_usd": cost_usd,
        "cost_local": cost_local,
        "currency": currency,
        "pricing_status": "priced",
    }


def compute_components_boq_summary(
    components: list[dict[str, Any]],
    jurisdiction: str = "IN",
) -> dict[str, Any]:
    """Single canonical BOQ aggregator backing both regional BOQ deliverables and 4D S-curves."""
    jur = JURISDICTION_CURRENCY_PROFILES.get(jurisdiction, JURISDICTION_CURRENCY_PROFILES["IN"])
    currency = str(jur["currency"])

    lines: dict[str, dict[str, Any]] = {}
    row_has_priced: set[str] = set()
    row_has_unpriced: set[str] = set()
    total_vol = 0.0
    total_mass = 0.0
    total_cost_usd = 0.0
    total_cost_local = 0.0
    unpriced_codes: list[str] = []
    unpriced_count = 0

    for idx, c in enumerate(components):
        rc = resolve_universal_component_cost(c, jurisdiction=jurisdiction, apply_regional_multiplier=True)
        cat = rc["category"]
        fam = rc["material_family"]
        key = f"{cat}::{fam}"
        row = lines.setdefault(
            key,
            {
                "category": cat,
                "material_family": fam,
                "count": 0,
                "volume_m3": 0.0,
                "mass_kg": 0.0,
                "cost_usd": None,
                "cost_local": None,
                "pricing_status": "unknown",
            },
        )
        row["count"] += rc["count"]
        row["volume_m3"] = round(row["volume_m3"] + rc["volume_m3"], 3)
        row["mass_kg"] = round(row["mass_kg"] + rc["mass_kg"], 2)
        total_vol += rc["volume_m3"]
        total_mass += rc["mass_kg"]

        rc_usd = rc.get("cost_usd")
        rc_local = rc.get("cost_local")
        if rc_usd is None or rc_local is None:
            unpriced_count += 1
            row_has_unpriced.add(key)
            code = str(c.get("id") or c.get("name") or key or f"component_{idx}")
            unpriced_codes.append(code)
        else:
            row_has_priced.add(key)
            row["cost_usd"] = round((row["cost_usd"] or 0.0) + float(rc_usd), 2)
            row["cost_local"] = round((row["cost_local"] or 0.0) + float(rc_local), 2)
            total_cost_usd += float(rc_usd)
            total_cost_local += float(rc_local)

    for key, row in lines.items():
        if key in row_has_priced and key in row_has_unpriced:
            row["pricing_status"] = "partial"
        elif key in row_has_priced:
            row["pricing_status"] = "priced"
        else:
            row["pricing_status"] = "unknown"

    return {
        "jurisdiction": jurisdiction,
        "currency": currency,
        "total_components": len(components),
        "total_volume_m3": round(total_vol, 3),
        "total_mass_tons": round(total_mass / 1000.0, 3),
        "estimated_cost_usd": round(total_cost_usd, 2),
        "estimated_cost_local": round(total_cost_local, 2),
        "unpriced_item_count": unpriced_count,
        "unpriced_item_codes": unpriced_codes,
        "total_status": "PARTIAL_EXCLUSIONS" if unpriced_count > 0 else "COMPLETE",
        "line_items": list(lines.values()),
    }


def get_rates(db: Session, region: str = "default", user_id: int | None = None) -> dict[str, RateItem]:
    defaults = (
        db.query(RateItem)
        .filter(RateItem.region == region, RateItem.user_id.is_(None))
        .all()
    )
    merged = {item.item_code: item for item in defaults}
    if user_id is not None:
        overrides = (
            db.query(RateItem)
            .filter(RateItem.region == region, RateItem.user_id == user_id)
            .all()
        )
        for item in overrides:
            merged[item.item_code] = item
    return merged


def decimal_value(value: int | float | Decimal) -> Decimal:
    return Decimal(str(value))


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def line_amount(quantity: float, rate: float | None) -> float | None:
    if rate is None:
        return None
    return float(money(decimal_value(quantity) * decimal_value(rate)))


def normalized_unit(unit: str) -> str:
    unit = unit.strip().lower().replace("²", "2").replace("³", "3")
    return {
        "m2": "sqm", "sq m": "sqm", "m^2": "sqm",
        "cu m": "m3", "cum": "m3", "m^3": "m3",
        "no": "nos", "each": "nos", "ea": "nos", "bags": "bag",
    }.get(unit, unit)


def build_line_items(quantities: list[dict], rates: dict[str, RateItem]) -> list[dict]:
    """Build each extension from the quantity and rate recorded on that row."""
    line_items = []
    for q in quantities:
        rate_item = rates.get(q["item_code"])
        fallback_rate = DEFAULT_FALLBACK_RATES.get(q["item_code"])
        unit = normalized_unit(q["unit"])
        metadata = {}
        currency = rate_item.currency if rate_item else "INR"
        rate: float | None = None
        source = "unpriced"
        if rate_item:
            if normalized_unit(rate_item.unit) == unit:
                if rate_item.rate is not None and math.isfinite(float(rate_item.rate)):
                    rate = float(rate_item.rate)
                    source = "rate_library"
                    if rate_item.region:
                        metadata["rate_region"] = rate_item.region
                    if rate_item.updated_at:
                        metadata["rate_updated_at"] = rate_item.updated_at.isoformat()
            else:
                source = "unit_mismatch"
        elif fallback_rate:
            rate_unit, default_rate = fallback_rate
            if rate_unit == unit:
                rate = default_rate
                source = "planning_default"
            else:
                source = "unit_mismatch"
        quantity = float(money(decimal_value(q["quantity"])))
        amount = line_amount(quantity, rate)
        pricing_status = "priced" if amount is not None else "unknown"
        line_items.append(
            {
                **q,
                **metadata,
                "quantity": quantity,
                "rate": rate,
                "rate_source": source,
                "pricing_status": pricing_status,
                "currency": currency,
                "amount": amount,
            }
        )
    return line_items


def cost_summary(line_items: list[dict], *, contingency_percent: float | None = None) -> dict:
    pct = CONTINGENCY_PERCENT
    source = "DEFAULT"
    if contingency_percent is not None:
        try:
            candidate = float(contingency_percent)
            if math.isfinite(candidate):
                pct = max(0.0, min(35.0, candidate))
                source = "USER"
        except (TypeError, ValueError):
            pass

    direct = Decimal(0)
    unpriced_codes: list[str] = []
    for idx, li in enumerate(line_items):
        amt = li.get("amount")
        has_null_rate = "rate" in li and li["rate"] is None
        is_unknown = li.get("pricing_status") == "unknown" or amt is None or has_null_rate
        if is_unknown:
            unpriced_codes.append(str(li.get("item_code") or li.get("item_name") or f"item_{idx}"))
            continue
        direct += money(decimal_value(amt))

    contingency = money(direct * decimal_value(pct) / 100)
    soft_costs = money(direct * decimal_value(DESIGN_SURVEY_APPROVAL_PERCENT) / 100)
    total = direct + contingency + soft_costs
    unpriced_count = len(unpriced_codes)
    return {
        "direct_cost": float(direct),
        "contingency_percent": pct,
        "contingency_source": source,
        "contingency": float(contingency),
        "design_survey_approval_percent": DESIGN_SURVEY_APPROVAL_PERCENT,
        "design_survey_approval": float(soft_costs),
        "total_medium": float(total),
        "total_low": float(money(total * decimal_value(RANGE_LOW_FACTOR))),
        "total_high": float(money(total * decimal_value(RANGE_HIGH_FACTOR))),
        "currency": (line_items[0].get("currency") or "INR") if line_items else "INR",
        "unpriced_item_count": unpriced_count,
        "unpriced_item_codes": unpriced_codes,
        "total_status": "PARTIAL_EXCLUSIONS" if unpriced_count > 0 else "COMPLETE",
    }
