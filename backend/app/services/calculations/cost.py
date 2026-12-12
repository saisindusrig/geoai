"""Cost estimation from quantities x regional rates, with low/med/high range."""

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.db.models import RateItem

CONTINGENCY_PERCENT = 10.0
DESIGN_SURVEY_APPROVAL_PERCENT = 6.0  # placeholder for soft costs
RANGE_LOW_FACTOR = 0.85
RANGE_HIGH_FACTOR = 1.30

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
}


def get_rates(db: Session, region: str = "default") -> dict[str, RateItem]:
    items = db.query(RateItem).filter(RateItem.region == region).all()
    return {item.item_code: item for item in items}


def decimal_value(value: int | float | Decimal) -> Decimal:
    return Decimal(str(value))


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def line_amount(quantity: float, rate: float) -> float:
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
        rate = 0.0
        source = "unpriced"
        if rate_item:
            if normalized_unit(rate_item.unit) == unit:
                rate = rate_item.rate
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
        line_items.append(
            {
                **q,
                **metadata,
                "quantity": quantity,
                "rate": rate,
                "rate_source": source,
                "currency": currency,
                "amount": line_amount(quantity, rate),
            }
        )
    return line_items


def cost_summary(line_items: list[dict]) -> dict:
    direct = sum((money(decimal_value(li["amount"])) for li in line_items), Decimal(0))
    contingency = money(direct * decimal_value(CONTINGENCY_PERCENT) / 100)
    soft_costs = money(direct * decimal_value(DESIGN_SURVEY_APPROVAL_PERCENT) / 100)
    total = direct + contingency + soft_costs
    return {
        "direct_cost": float(direct),
        "contingency_percent": CONTINGENCY_PERCENT,
        "contingency": float(contingency),
        "design_survey_approval_percent": DESIGN_SURVEY_APPROVAL_PERCENT,
        "design_survey_approval": float(soft_costs),
        "total_medium": float(total),
        "total_low": float(money(total * decimal_value(RANGE_LOW_FACTOR))),
        "total_high": float(money(total * decimal_value(RANGE_HIGH_FACTOR))),
        "currency": (line_items[0].get("currency") or "INR") if line_items else "INR",
    }
