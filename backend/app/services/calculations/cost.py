"""Cost estimation from quantities x regional rates, with low/med/high range."""

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.db.models import RateItem

CONTINGENCY_PERCENT = 10.0
DESIGN_SURVEY_APPROVAL_PERCENT = 6.0  # placeholder for soft costs
RANGE_LOW_FACTOR = 0.85
RANGE_HIGH_FACTOR = 1.30

DEFAULT_FALLBACK_RATES: dict[str, float] = {
    "CONC-M10-PCC": 5200.0,
    "CONC-M25": 7500.0,
    "CONC-M35": 8500.0,
    "CONC-M40": 9500.0,
    "CONC-PILE": 9200.0,
    "STEEL-FE500": 75.0,
    "STEEL-STRUCT": 95.0,
    "PT-STRAND": 185.0,
    "CEMENT-BAG": 420.0,
    "EXC-SOIL": 250.0,
    "BACKFILL": 180.0,
    "FORMWORK": 650.0,
    "ASPHALT": 11000.0,
    "PIPE-RCC-600": 2200.0,
    "PIPE-HDPE-300": 1400.0,
    "BEDDING-SAND": 900.0,
    "ROAD-BASE": 1800.0,
    "BARRIER": 3500.0,
    "DRAIN-PVC": 850.0,
    "GLAZING-CW": 4200.0,
    "CLADDING-AL": 2800.0,
    "ROOF-SHEET": 1450.0,
    "LIGHT-POLE": 38000.0,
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


def build_line_items(quantities: list[dict], rates: dict[str, RateItem]) -> list[dict]:
    """Build each extension from the quantity and rate recorded on that row."""
    line_items = []
    for q in quantities:
        rate_item = rates.get(q["item_code"])
        fallback_rate = DEFAULT_FALLBACK_RATES.get(q["item_code"])
        rate = rate_item.rate if rate_item else fallback_rate or 0.0
        quantity = float(money(decimal_value(q["quantity"])))
        source = "rate_library" if rate_item else "planning_default" if fallback_rate else "unpriced"
        line_items.append(
            {
                **q,
                "quantity": quantity,
                "rate": rate,
                "rate_source": source,
                "currency": rate_item.currency if rate_item else "INR",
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
