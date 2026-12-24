"""Multi-Option Site Trade-Off Studio: compare site-fitted civil designs with real cost rates, constraint filtering & evidenced measures."""

from __future__ import annotations

import math
from copy import deepcopy
from types import SimpleNamespace
from typing import Any

from app.services.assistant.site_intelligence import synthesize_site_constraints
from app.services.calculations import cost as cost_service
from app.services.design.engineering_brief import build_engineering_brief
from app.services.governance.models import ImmutableUserConstraints


# ICE v3.0 conceptual embodied carbon factors
_CONC_CO2_T_PER_M3 = 0.34
_STEEL_CO2_T_PER_T = 1.85

_CORE_HEADINGS: tuple[tuple[str, str], ...] = (
    ("lowest_cost", "Lower Cost"),
    ("greater_capacity", "Greater Capacity"),
    ("easier_construction", "Easier Construction"),
)

_PRIORITY_ALIASES: dict[str, str] = {
    "lower_cost": "lowest_cost",
    "cost": "lowest_cost",
    "capacity": "greater_capacity",
    "construction": "easier_construction",
    "constructability": "easier_construction",
    "schedule": "fastest_schedule",
    "carbon": "lowest_carbon",
}


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _normalize_constraints(
    constraints: ImmutableUserConstraints | dict[str, Any] | None,
    *,
    min_aisle_width_m: float | None = None,
    site_metrics: dict[str, Any] | None = None,
    site_constraints: dict[str, Any] | None = None,
) -> tuple[ImmutableUserConstraints, dict[str, Any]]:
    raw_dict: dict[str, Any] = {}
    if isinstance(constraints, ImmutableUserConstraints):
        imm = constraints
        raw_dict = imm.model_dump()
    elif isinstance(constraints, dict):
        raw_dict = deepcopy(constraints)
        known_fields = set(ImmutableUserConstraints.model_fields.keys())
        imm_payload: dict[str, Any] = {}
        extra_locked: dict[str, Any] = dict(raw_dict.get("custom_locked_fields") or {})
        for k, v in raw_dict.items():
            if k in known_fields:
                imm_payload[k] = v
            elif v is not None:
                extra_locked[k] = v
        imm_payload["custom_locked_fields"] = extra_locked
        imm = ImmutableUserConstraints.model_validate(imm_payload)
    else:
        imm = ImmutableUserConstraints()

    locked = dict(imm.custom_locked_fields or {})
    resolved_aisle = (
        _safe_float(min_aisle_width_m)
        or _safe_float(locked.get("min_aisle_width_m"))
        or _safe_float(raw_dict.get("min_aisle_width_m"))
        or _safe_float((site_metrics or {}).get("minAisleWidthM"))
        or _safe_float((site_constraints or {}).get("minAisleWidthM"))
    )
    if resolved_aisle is not None:
        locked["min_aisle_width_m"] = resolved_aisle
    return imm, locked


def _infer_unit_for_code(code: str, quantities: list[dict[str, Any]] | None = None) -> str:
    if quantities:
        for q in quantities:
            if str(q.get("item_code")) == code and q.get("unit"):
                return cost_service.normalized_unit(str(q["unit"]))
    fb = cost_service.DEFAULT_FALLBACK_RATES.get(code)
    if fb:
        return cost_service.normalized_unit(str(fb[0]))
    if "STEEL" in code or "REBAR" in code or "PT-STRAND" in code:
        return "kg"
    return "m3"


def _resolve_effective_rates(
    *,
    db: Any = None,
    region: str = "default",
    user_id: int | None = None,
    jurisdiction: str = "IN",
    rate_overrides: dict[str, float | None] | None = None,
    sample_quantities: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], str, bool]:
    jur_profile = cost_service.JURISDICTION_CURRENCY_PROFILES.get(
        jurisdiction, cost_service.JURISDICTION_CURRENCY_PROFILES["IN"]
    )
    currency = str(jur_profile["currency"])

    base_rates: dict[str, Any] = {}
    uses_fallback_defaults = True
    if db is not None and hasattr(db, "query"):
        try:
            loaded = cost_service.get_rates(db, region=region, user_id=user_id)
            if loaded:
                base_rates = dict(loaded)
                uses_fallback_defaults = False
        except Exception:
            base_rates = {}

    if rate_overrides:
        expanded: dict[str, tuple[str | None, float | None]] = {}
        for raw_key, raw_val in rate_overrides.items():
            key = str(raw_key).strip()
            num_val = _safe_float(raw_val)
            if key == "concrete_m3":
                expanded["CONC-M35"] = ("m3", num_val)
            elif key in ("steel_kg", "rebar_kg"):
                expanded["STEEL-FE500"] = ("kg", num_val)
            elif key == "steel_t":
                expanded["STEEL-FE500"] = ("kg", (num_val / 1000.0) if num_val is not None else None)
            elif key == "structural_steel_kg":
                expanded["STEEL-STRUCT"] = ("kg", num_val)
            elif key == "structural_steel_t":
                expanded["STEEL-STRUCT"] = ("kg", (num_val / 1000.0) if num_val is not None else None)
            else:
                expanded[key] = (None, num_val)

        for code, (explicit_unit, num_val) in expanded.items():
            unit = explicit_unit or _infer_unit_for_code(code, sample_quantities)
            base_rates[code] = SimpleNamespace(
                item_code=code,
                unit=unit,
                rate=num_val,
                currency=currency,
                region="override",
                updated_at=None,
            )

    return base_rates, currency, uses_fallback_defaults


def _estimate_option_metrics(
    *,
    concrete_m3: float | None,
    steel_t: float | None,
    duration_months: float | None,
    complexity_mult: float = 1.0,
    structural_steel_t: float = 0.0,
    effective_rates: dict[str, Any] | None = None,
    jurisdiction: str = "IN",
    quantities_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    quantities: list[dict[str, Any]] = []
    if quantities_override is not None:
        quantities = [deepcopy(q) for q in quantities_override]
    else:
        if concrete_m3 is not None and concrete_m3 > 0:
            quantities.append({
                "item_code": "CONC-M35",
                "item_name": "Reinforced Concrete (M35)",
                "unit": "m3",
                "quantity": round(concrete_m3 * complexity_mult, 3),
            })
        total_steel_t = float(steel_t or 0.0)
        struct_t = max(0.0, min(total_steel_t, float(structural_steel_t or 0.0)))
        rebar_t = max(0.0, total_steel_t - struct_t)
        if rebar_t > 0:
            quantities.append({
                "item_code": "STEEL-FE500",
                "item_name": "Reinforcement Steel (Fe500)",
                "unit": "kg",
                "quantity": round(rebar_t * 1000.0 * complexity_mult, 2),
            })
        if struct_t > 0:
            quantities.append({
                "item_code": "STEEL-STRUCT",
                "item_name": "Structural Steelwork",
                "unit": "kg",
                "quantity": round(struct_t * 1000.0 * complexity_mult, 2),
            })

    rates = effective_rates if effective_rates is not None else {}
    line_items = cost_service.build_line_items(quantities, rates)
    summary = cost_service.cost_summary(line_items)

    unpriced_codes = list(summary.get("unpriced_item_codes") or [])
    unpriced_count = int(summary.get("unpriced_item_count") or 0)
    priced_count = sum(1 for li in line_items if li.get("pricing_status") == "priced")

    jur_profile = cost_service.JURISDICTION_CURRENCY_PROFILES.get(
        jurisdiction, cost_service.JURISDICTION_CURRENCY_PROFILES["IN"]
    )
    fx_per_usd = float(jur_profile["fx_per_usd"])
    total_currency = str(summary.get("currency") or jur_profile["currency"])

    if not line_items or priced_count == 0:
        cost_status = "UNKNOWN"
        cost_cr_inr: float | None = None
        cost_musd: float | None = None
        if not line_items and not unpriced_codes:
            unpriced_codes = ["NO_PRICED_QUANTITIES"]
    elif unpriced_count > 0:
        cost_status = "PARTIAL_EXCLUSIONS"
        cost_cr_inr = None
        cost_musd = None
    else:
        cost_status = "COMPLETE"
        total_amount = float(summary["total_medium"])
        if total_currency == "INR":
            total_inr = total_amount
        else:
            total_inr = (total_amount / max(1e-6, fx_per_usd)) * 83.0
        cost_cr_inr = round(total_inr / 1e7, 2)
        if total_inr > 0 and cost_cr_inr == 0.0:
            cost_cr_inr = 0.01
        cost_musd = round(cost_cr_inr * 0.12, 2)
        if total_inr > 0 and cost_musd == 0.0:
            cost_musd = 0.01

    carbon_tco2e: float | None = None
    if concrete_m3 is not None and steel_t is not None:
        carbon_tco2e = round(concrete_m3 * _CONC_CO2_T_PER_M3 + steel_t * _STEEL_CO2_T_PER_T, 1)

    return {
        "costCrInr": cost_cr_inr,
        "costMUsd": cost_musd,
        "costStatus": cost_status,
        "unpricedItemCodes": unpriced_codes,
        "lineItems": line_items,
        "concreteM3": round(concrete_m3, 1) if concrete_m3 is not None else None,
        "steelTonnes": round(steel_t, 1) if steel_t is not None else None,
        "embodiedCarbonTco2e": carbon_tco2e,
        "durationMonths": round(duration_months, 1) if duration_months is not None else None,
    }


def _build_evidenced_measures(
    option: dict[str, Any],
    *,
    has_space_evidence: bool,
    has_time_evidence: bool,
    has_env_evidence: bool,
    evidenced_axes_whitelist: set[str] | None,
    missing_axes_blacklist: set[str],
    space_label: str,
    space_value: float | None,
    space_unit: str,
    space_source: str,
) -> list[dict[str, Any]]:
    measures: list[dict[str, Any]] = []

    def _allowed(axis: str) -> bool:
        if axis in missing_axes_blacklist:
            return False
        if evidenced_axes_whitelist is not None and axis not in evidenced_axes_whitelist:
            return False
        return True

    if (
        has_space_evidence
        and option.get("spaceEvidenced", True) is not False
        and _allowed("space")
        and space_value is not None
        and math.isfinite(float(space_value))
    ):
        measures.append({
            "axis": "space",
            "label": space_label,
            "value": round(float(space_value), 2),
            "unit": space_unit,
            "status": "EVIDENCED",
            "evidence_source": space_source,
        })

    dur = _safe_float(option.get("durationMonths"))
    if (
        has_time_evidence
        and option.get("timeEvidenced", True) is not False
        and _allowed("time")
        and dur is not None
    ):
        measures.append({
            "axis": "time",
            "label": "Construction Duration",
            "value": round(dur, 1),
            "unit": "months",
            "status": "EVIDENCED",
            "evidence_source": str(option.get("timeEvidenceSource") or "deterministic_schedule_model"),
        })

    carb = _safe_float(option.get("embodiedCarbonTco2e"))
    if (
        has_env_evidence
        and option.get("environmentEvidenced", True) is not False
        and _allowed("environment")
        and carb is not None
        and carb > 0.0
    ):
        measures.append({
            "axis": "environment",
            "label": "Embodied Carbon (ICE v3.0)",
            "value": round(carb, 1),
            "unit": "tCO2e",
            "status": "EVIDENCED",
            "evidence_source": str(option.get("environmentEvidenceSource") or "ICE_v3.0_material_factors"),
        })

    return measures


def _bridge_options(
    project: Any,
    site_metrics: dict[str, Any],
    site_constraints: dict[str, Any],
    *,
    deck_width_m: float | None,
    effective_rates: dict[str, Any],
    jurisdiction: str,
) -> list[dict[str, Any]]:
    length_m = float(site_metrics.get("alignmentLengthM") or 120.0)
    width_m = float(deck_width_m or 12.0)
    has_water = bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing"))
    clearance_m = max(float(site_constraints.get("recommendedMinClearanceM") or 0.0), 7.5 if has_water else 6.0)
    fd_type = "pile_group" if has_water or length_m >= 90.0 else "stepped_footing"

    configs = [
        (
            "option_a",
            "Value-Engineered Composite I-Girder",
            "bridge_i_girder",
            max(2, round(length_m / 30.0)),
            1.0,
            1.0,
            "Lowest capital cost & standard precast girder erection; requires more intermediate piers.",
            84 if not has_water else 76,
            88.0,
            72.0,
            0.0,
        ),
        (
            "option_b",
            "Post-Tensioned Twin-Cell Box-Girder",
            "bridge_box_girder",
            max(2, round(length_m / 44.0)),
            1.14,
            1.15,
            "Optimal torsional stiffness, fewer piers in waterway/crossing zone, and clean 5-layer PT soffit.",
            92 if length_m <= 200.0 else 86,
            78.0,
            86.0,
            0.0,
        ),
        (
            "option_c",
            "Cable-Stayed Twin-Pylon Landmark",
            "bridge_cable_stayed",
            max(2, round(length_m / 70.0)),
            1.42,
            1.35,
            "Minimum substructure footprint across wide rivers/valleys with signature architectural skyline.",
            94 if length_m >= 160.0 or has_water else 82,
            58.0,
            95.0,
            length_m * width_m * 0.038,
        ),
    ]

    options: list[dict[str, Any]] = []
    for (
        opt_id,
        title,
        archetype,
        spans,
        cost_mult,
        sched_mult,
        tradeoff_note,
        fit_score,
        construct_score,
        cap_score,
        struct_steel_t,
    ) in configs:
        span_len = round(length_m / max(1, spans), 1)
        spec_brief = build_engineering_brief(
            project,
            site_constraints=site_constraints,
            overrides={
                "archetype": archetype,
                "foundation_type": fd_type,
                "deck_width_m": width_m,
                "clearance_m": clearance_m,
                "pier_spacing_m": span_len,
                "span_count": spans,
            },
            prompt_notes=title,
        )
        spec = spec_brief.design_spec
        girder_d = round(span_len / (42.0 if archetype == "bridge_cable_stayed" else (22.0 if archetype == "bridge_box_girder" else 19.0)), 2)
        girder_d = max(1.1, min(3.6, girder_d))
        conc_m3 = length_m * width_m * (0.38 if archetype == "bridge_cable_stayed" else 0.44) + length_m * girder_d * 0.85 + (spans + 1) * (clearance_m * 2.5 + 16.0)
        if archetype == "bridge_cable_stayed":
            conc_m3 += 2 * max(20.0, span_len * 0.25) * 7.5
        rebar_ratio = float(spec.materials.rebar_ratio_kg_per_m3 or 145.0)
        steel_t = (conc_m3 * rebar_ratio + (length_m * width_m * 38.0 if archetype == "bridge_cable_stayed" else 0.0)) / 1000.0
        duration_m = max(8.0, (length_m / 11.5) * sched_mult)
        metrics = _estimate_option_metrics(
            concrete_m3=conc_m3,
            steel_t=steel_t,
            duration_months=duration_m,
            complexity_mult=cost_mult,
            structural_steel_t=struct_steel_t,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        options.append({
            "id": opt_id,
            "optionKey": opt_id,
            "title": title,
            "archetype": archetype,
            "foundationType": fd_type,
            "siteFitScore": fit_score,
            "capacityScore": round(cap_score + span_len * 0.1 + width_m * 0.2, 2),
            "constructabilityScore": round(construct_score - (6.0 if fd_type == "pile_group" else 0.0), 2),
            "deckWidthM": round(width_m, 2),
            "aisleWidthM": round(width_m, 2),
            "clearHeightM": round(clearance_m, 2),
            "spanLengthM": span_len,
            "spanCount": spans,
            "footprintWidthM": round(width_m, 2),
            "footprintDepthM": round(length_m, 2),
            "deckAreaSqm": round(length_m * width_m, 1),
            "keySpec": f"{spans} spans × {span_len}m · {width_m:.1f}m wide · {clearance_m:.1f}m clearance",
            "tradeoffNote": tradeoff_note,
            "recommended": False,
            **metrics,
            "generatePrompt": f"Generate Option ({title}): {archetype}, {spans} spans at {span_len}m spacing, {width_m:.1f}m deck width, {clearance_m:.1f}m clearance, {fd_type} foundation, full 5-layer BIM with rebar and lighting.",
        })
    return options


def _building_options(
    project: Any,
    site_metrics: dict[str, Any],
    site_constraints: dict[str, Any],
    *,
    floors: int | None,
    effective_rates: dict[str, Any],
    jurisdiction: str,
) -> list[dict[str, Any]]:
    area_sqm = float(site_metrics.get("boundaryAreaSqm") or 650.0)
    net_buildable = float(site_constraints.get("netBuildableAreaSqm") or area_sqm * 0.48)
    arch_env = ((site_constraints.get("architecturalAnalysis") or {}).get("coreElements") or {}).get("buildableEnvelope") or {}
    if arch_env.get("inscribedMaxWidthM") and arch_env.get("inscribedMaxDepthM"):
        w_m = round(max(10.0, min(80.0, float(arch_env["inscribedMaxWidthM"]) * 0.90)), 1)
        d_m = round(max(10.0, min(80.0, float(arch_env["inscribedMaxDepthM"]) * 0.90)), 1)
    else:
        footprint_sqm = max(180.0, min(2800.0, net_buildable * 0.85))
        side = round(footprint_sqm ** 0.5, 1)
        w_m = round(side * 1.15, 1)
        d_m = round(max(12.0, footprint_sqm / max(12.0, w_m)), 1)
    base_floors = max(2, int(floors or 5))
    slope_pct = float(site_constraints.get("slopePct") or 0.0)
    opt_bearing = float(site_constraints.get("optimalSolarBearingDeg") or 0.0)
    entry_side = site_constraints.get("primaryFrontageSide") or "S"
    core_side = site_constraints.get("serviceCoreSide") or "W"

    configs = [
        (
            "option_a",
            "Value-Engineered RCC Moment Frame",
            "building_rcc_frame",
            "rectangular",
            "stepped_footing" if base_floors <= 4 else "raft",
            base_floors,
            6.0,
            3.6,
            1.0,
            1.05,
            "Lowest upfront cost & local contractor familiarity; compact 6m column grid.",
            85,
            82.0,
        ),
        (
            "option_b",
            "Site-Responsive Podium-Tower RCC Core",
            "building_rcc_frame",
            "podium_tower",
            "raft",
            base_floors + 1,
            7.0,
            3.8,
            1.12,
            1.15,
            "Maximizes daylighting, setback compliance, and lateral seismic stiffness via central shear core.",
            93,
            74.0,
        ),
        (
            "option_c",
            "Fast-Track Structural Steel Composite Frame",
            "building_steel_frame",
            "courtyard",
            "raft",
            base_floors,
            8.5,
            4.2,
            1.24,
            0.78,
            "Fastest erection schedule (-25% time) and wide 8.5m column-free interior spans.",
            88,
            92.0,
        ),
    ]

    options: list[dict[str, Any]] = []
    for opt_id, title, archetype, massing, fd_type, flrs, bay_m, clear_h_m, cost_mult, sched_mult, tradeoff_note, fit_score, construct_base in configs:
        adj_fit = fit_score
        if slope_pct > 5.0 and fd_type == "stepped_footing" and massing == "rectangular":
            adj_fit = max(65, adj_fit - 7)
        gfa = w_m * d_m * flrs * (0.86 if massing == "podium_tower" else (0.82 if massing == "courtyard" else 1.0))
        conc_m3 = gfa * (0.16 if archetype == "building_steel_frame" else 0.29) + w_m * d_m * (0.65 if fd_type == "raft" else 0.35)
        struct_steel_t = (gfa * 44.0 / 1000.0) if archetype == "building_steel_frame" else 0.0
        steel_t = (conc_m3 * 135.0) / 1000.0 + struct_steel_t
        duration_m = max(6.0, (flrs * 2.1 + 3.5) * sched_mult)
        aisle_w = round(max(3.5, bay_m - (0.5 if archetype == "building_steel_frame" else 0.6)), 2)
        metrics = _estimate_option_metrics(
            concrete_m3=conc_m3,
            steel_t=steel_t,
            duration_months=duration_m,
            complexity_mult=cost_mult,
            structural_steel_t=struct_steel_t,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        capacity_score = round((gfa / max(100.0, w_m * d_m)) * 12.0 + bay_m * 3.5 + flrs * 2.5, 2)
        options.append({
            "id": opt_id,
            "optionKey": opt_id,
            "title": title,
            "archetype": archetype,
            "foundationType": fd_type,
            "siteFitScore": adj_fit,
            "capacityScore": capacity_score,
            "constructabilityScore": round(construct_base - (4.0 if fd_type == "raft" else 0.0), 2),
            "floors": flrs,
            "baySpacingM": bay_m,
            "aisleWidthM": aisle_w,
            "clearHeightM": clear_h_m,
            "footprintWidthM": w_m,
            "footprintDepthM": d_m,
            "gfaSqm": round(gfa, 1),
            "enclosed": True,
            "keySpec": f"{flrs}F · {w_m:.0f}×{d_m:.0f}m ({round(gfa):,} m² GFA) · {bay_m:.1f}m bays · {massing.replace('_', ' ')}",
            "tradeoffNote": f"{tradeoff_note} Fitted to {entry_side} entry, {core_side} buffer core, solar bearing {opt_bearing:+.0f}°.",
            "recommended": False,
            **metrics,
            "generatePrompt": f"Generate Option ({title}): {archetype}, {flrs} floors, {w_m:.1f}m × {d_m:.1f}m footprint, {bay_m:.1f}m bay spacing, {massing} massing, {fd_type} foundation, site_bearing_deg={opt_bearing}, full 5-layer BIM with rebar.",
        })
    return options


def _corridor_options(
    ptype: str,
    site_metrics: dict[str, Any],
    site_constraints: dict[str, Any],
    *,
    deck_width_m: float | None,
    effective_rates: dict[str, Any],
    jurisdiction: str,
) -> list[dict[str, Any]]:
    corridor_len = max(60.0, float(site_metrics.get("alignmentLengthM") or 180.0))
    cw = float(deck_width_m or (14.0 if ptype == "road" else 8.5))
    has_water = bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing"))
    slope_pct = float(site_constraints.get("slopePct") or 0.0)
    base_arch = "road_corridor" if ptype == "road" else ("pipeline_corridor" if ptype == "pipeline" else ptype)
    label = ptype.replace("_", " ").title()

    specs = [
        (
            "standard_corridor",
            f"Standard {label} Section",
            base_arch,
            "strip",
            cw,
            corridor_len * 2.2,
            corridor_len * 0.14,
            6.5,
            86 if slope_pct <= 5.0 else 80,
            72.0,
            88.0,
            f"{corridor_len:.0f}m alignment-draped {ptype} corridor (W={cw:.1f}m) over site DEM.",
            "Conforms to existing alignment & ground profile with lowest upfront cost.",
        ),
        (
            "upgraded_corridor",
            f"Heavy-Duty Rigid / High-Capacity {label}",
            ptype,
            "strip" if not has_water else "pile_group",
            round(cw + 2.5, 1),
            corridor_len * 3.1,
            corridor_len * 0.22,
            8.0,
            91 if has_water or slope_pct > 5.0 else 88,
            94.0,
            76.0,
            f"Widened {corridor_len:.0f}m corridor (W={cw + 2.5:.1f}m) with upgraded subbase & drainage.",
            "Supports heavy axle/surcharge loads, wider lanes, and flood freeboard.",
        ),
        (
            "modular_corridor",
            f"Precast Modular Rapid {label}",
            base_arch,
            "stepped_footing",
            round(cw + 1.0, 1),
            corridor_len * 2.55,
            corridor_len * 0.17,
            5.2,
            87,
            82.0,
            95.0,
            f"Factory-precast {corridor_len:.0f}m modular {ptype} segments (W={cw + 1.0:.1f}m) for rapid placement.",
            "Maximizes construction speed and minimizes site traffic disruption.",
        ),
    ]

    options: list[dict[str, Any]] = []
    for opt_id, title, arch, fd_type, width_m, conc_m3, steel_t, dur_m, fit_score, cap_score, construct_score, eng_summary, fit_reason in specs:
        metrics = _estimate_option_metrics(
            concrete_m3=conc_m3,
            steel_t=steel_t,
            duration_months=dur_m,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        options.append({
            "id": opt_id,
            "optionKey": opt_id,
            "title": title,
            "archetype": arch,
            "foundationType": fd_type,
            "siteFitScore": fit_score,
            "capacityScore": cap_score,
            "constructabilityScore": construct_score,
            "deckWidthM": width_m,
            "aisleWidthM": width_m,
            "footprintWidthM": width_m,
            "footprintDepthM": corridor_len,
            "deckAreaSqm": round(corridor_len * width_m, 1),
            "designParams": {"structure_type": ptype, "deck_width_m": width_m},
            "engineeringSummary": eng_summary,
            "siteFitReason": fit_reason,
            "keySpec": f"{corridor_len:.0f}m corridor · {width_m:.1f}m width · {fd_type.replace('_', ' ')}",
            "tradeoffNote": fit_reason,
            "recommended": False,
            "generatePrompt": f"Generate Option ({title}): {arch}, {corridor_len:.0f}m length, {width_m:.1f}m width, {fd_type} foundation.",
            **metrics,
        })
    return options


def _facility_infra_options(
    ptype: str,
    site_metrics: dict[str, Any],
    site_constraints: dict[str, Any],
    *,
    effective_rates: dict[str, Any],
    jurisdiction: str,
) -> list[dict[str, Any]]:
    area = float(site_metrics.get("boundaryAreaSqm") or 2000.0)
    scale = max(1.0, area / 2000.0)
    side = round(math.sqrt(area), 1)
    has_water = bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing"))
    label = ptype.replace("_", " ").title()
    base_fd = "raft" if ptype in ("dam", "wastewater") else "strip"

    specs = [
        (
            f"{ptype}_standard",
            f"Standard Engineered {label}",
            ptype,
            base_fd,
            950.0 * scale,
            85.0 * scale,
            10.0,
            85,
            76.0,
            84.0,
            f"Baseline code-compliant {ptype.replace('_', ' ')} fitted to parcel centroid.",
            "Balances excavation, stability safety factor, and construction speed.",
        ),
        (
            f"{ptype}_enhanced",
            f"High-Resilience {label}",
            ptype,
            "pile_group",
            1320.0 * scale,
            130.0 * scale,
            13.5,
            92 if has_water else 89,
            95.0,
            70.0,
            f"Deep-founded {ptype.replace('_', ' ')} with seepage/seismic enhancements and expanded capacity.",
            "Mitigates soft alluvial strata or flood uplift risks with higher reserve capacity.",
        ),
        (
            f"{ptype}_modular",
            f"Modular Precast {label}",
            ptype,
            "stepped_footing" if ptype not in ("dam", "wastewater") else "raft",
            1040.0 * scale,
            98.0 * scale,
            7.8,
            87,
            83.0,
            93.0,
            f"Prefabricated modular {ptype.replace('_', ' ')} engineered for rapid site assembly.",
            "Reduces site formwork and accelerates commissioning timeline.",
        ),
    ]

    options: list[dict[str, Any]] = []
    for opt_id, title, arch, fd_type, conc_m3, steel_t, dur_m, fit_score, cap_score, construct_score, eng_summary, fit_reason in specs:
        metrics = _estimate_option_metrics(
            concrete_m3=conc_m3,
            steel_t=steel_t,
            duration_months=dur_m,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        options.append({
            "id": opt_id,
            "optionKey": opt_id,
            "title": title,
            "archetype": arch,
            "foundationType": fd_type,
            "siteFitScore": fit_score,
            "capacityScore": cap_score,
            "constructabilityScore": construct_score,
            "footprintWidthM": side,
            "footprintDepthM": side,
            "aisleWidthM": round(max(4.5, side * 0.2), 2),
            "gfaSqm": round(area, 1),
            "designParams": {"structure_type": ptype},
            "engineeringSummary": eng_summary,
            "siteFitReason": fit_reason,
            "keySpec": f"{round(area):,} m² parcel · {fd_type.replace('_', ' ')} · {dur_m:.1f} mo",
            "tradeoffNote": fit_reason,
            "recommended": False,
            "generatePrompt": f"Generate Option ({title}): {arch}, {fd_type} foundation, site-fitted to {round(area)} m² parcel.",
            **metrics,
        })
    return options


def _evaluate_option_constraints(
    option: dict[str, Any],
    imm: ImmutableUserConstraints,
    locked: dict[str, Any],
) -> list[tuple[str, str]]:
    """Return list of (constraint_name, plain_english_reason) violated by option."""
    violations: list[tuple[str, str]] = []
    tol = 1e-6

    min_aisle = _safe_float(locked.get("min_aisle_width_m"))
    if min_aisle is not None:
        aisle = _safe_float(option.get("aisleWidthM"))
        if aisle is None:
            aisle = _safe_float(option.get("loadingAisleWidthM")) or _safe_float(option.get("deckWidthM"))
        if aisle is None or aisle + tol < min_aisle:
            violations.append((
                "min_aisle_width_m",
                f"Clear loading/aisle width ({aisle} m) is narrower than required {min_aisle} m.",
            ))

    if imm.footprint_width_m is not None:
        w = _safe_float(option.get("footprintWidthM"))
        if w is None or w + tol < imm.footprint_width_m:
            violations.append((
                "footprint_width_m",
                f"Footprint width ({w} m) is below required {imm.footprint_width_m} m.",
            ))

    if imm.footprint_depth_m is not None:
        d = _safe_float(option.get("footprintDepthM"))
        if d is None or d + tol < imm.footprint_depth_m:
            violations.append((
                "footprint_depth_m",
                f"Footprint depth ({d} m) is below required {imm.footprint_depth_m} m.",
            ))

    max_env_w = _safe_float(locked.get("envelope_max_width_m")) or _safe_float(locked.get("max_envelope_width_m"))
    if max_env_w is not None:
        w = _safe_float(option.get("footprintWidthM"))
        if w is not None and w - tol > max_env_w:
            violations.append((
                "envelope_max_width_m",
                f"Footprint width ({w} m) exceeds site envelope limit {max_env_w} m.",
            ))

    max_env_d = _safe_float(locked.get("envelope_max_depth_m")) or _safe_float(locked.get("max_envelope_depth_m"))
    if max_env_d is not None:
        d = _safe_float(option.get("footprintDepthM"))
        if d is not None and d - tol > max_env_d:
            violations.append((
                "envelope_max_depth_m",
                f"Footprint depth ({d} m) exceeds site envelope limit {max_env_d} m.",
            ))

    req_clear_h = imm.clear_eave_height_m or _safe_float(locked.get("min_clearance_m")) or _safe_float(locked.get("clear_height_m"))
    if req_clear_h is not None:
        ch = _safe_float(option.get("clearHeightM"))
        if ch is None:
            ch = _safe_float(option.get("clearanceM"))
        if ch is None or ch + tol < req_clear_h:
            violations.append((
                "clear_eave_height_m" if imm.clear_eave_height_m is not None else "min_clearance_m",
                f"Clear height ({ch} m) is below required {req_clear_h} m.",
            ))

    if imm.crane_capacity_t is not None:
        crane = _safe_float(option.get("craneCapacityT"))
        if crane is None or crane + tol < imm.crane_capacity_t:
            violations.append((
                "crane_capacity_t",
                f"Crane capacity ({crane} t) is below required {imm.crane_capacity_t} t.",
            ))

    if imm.crane_hook_height_m is not None:
        hook_h = _safe_float(option.get("craneHookHeightM"))
        if hook_h is None or hook_h + tol < imm.crane_hook_height_m:
            violations.append((
                "crane_hook_height_m",
                f"Crane hook height ({hook_h} m) is below required {imm.crane_hook_height_m} m.",
            ))

    if imm.enclosed is not None and option.get("enclosed") is not None:
        if bool(option.get("enclosed")) is not imm.enclosed:
            violations.append((
                "enclosed",
                f"Enclosure ({option.get('enclosed')}) does not match required {imm.enclosed}.",
            ))

    if imm.bay_count is not None and option.get("bayCount") is not None:
        if int(option["bayCount"]) != imm.bay_count:
            violations.append((
                "bay_count",
                f"Bay count ({option['bayCount']}) does not match required {imm.bay_count}.",
            ))

    if imm.mezzanine_clear_height_m is not None:
        mh = _safe_float(option.get("mezzanineClearHeightM"))
        if mh is None or mh + tol < imm.mezzanine_clear_height_m:
            violations.append((
                "mezzanine_clear_height_m",
                f"Mezzanine clear height ({mh} m) is below required {imm.mezzanine_clear_height_m} m.",
            ))

    if locked.get("floors") is not None and option.get("floors") is not None:
        if int(option["floors"]) != int(locked["floors"]):
            violations.append((
                "floors",
                f"Floor count ({option['floors']}) does not match locked requirement ({locked['floors']}).",
            ))
    if locked.get("min_floors") is not None and option.get("floors") is not None:
        if int(option["floors"]) < int(locked["min_floors"]):
            violations.append((
                "min_floors",
                f"Floor count ({option['floors']}) is below minimum ({locked['min_floors']}).",
            ))
    if locked.get("max_floors") is not None and option.get("floors") is not None:
        if int(option["floors"]) > int(locked["max_floors"]):
            violations.append((
                "max_floors",
                f"Floor count ({option['floors']}) exceeds maximum ({locked['max_floors']}).",
            ))
    if locked.get("max_duration_months") is not None and option.get("durationMonths") is not None:
        max_dur = float(locked["max_duration_months"])
        if float(option["durationMonths"]) - tol > max_dur:
            violations.append((
                "max_duration_months",
                f"Duration ({option['durationMonths']} mo) exceeds limit {max_dur} mo.",
            ))
    if locked.get("max_cost_cr_inr") is not None and option.get("costCrInr") is not None:
        max_cost = float(locked["max_cost_cr_inr"])
        if float(option["costCrInr"]) - tol > max_cost:
            violations.append((
                "max_cost_cr_inr",
                f"Cost ({option['costCrInr']} Cr INR) exceeds cap {max_cost} Cr INR.",
            ))

    return violations


def _rank_key_for_priority(option: dict[str, Any], priority: str) -> tuple[Any, ...]:
    fit = -float(option.get("siteFitScore") or 0.0)
    cost_val = _safe_float(option.get("costCrInr"))
    cost_tuple = (0, cost_val) if cost_val is not None else (1, float("inf"))
    cap_val = -float(option.get("capacityScore") or 0.0)
    const_val = -float(option.get("constructabilityScore") or 0.0)
    dur_val = _safe_float(option.get("durationMonths"))
    dur_tuple = (0, dur_val) if dur_val is not None else (1, float("inf"))
    carb_val = _safe_float(option.get("embodiedCarbonTco2e"))
    carb_tuple = (0, carb_val) if carb_val is not None else (1, float("inf"))

    if priority == "lowest_cost":
        return (*cost_tuple, fit, dur_tuple[1])
    if priority == "greater_capacity":
        return (cap_val, fit, *cost_tuple)
    if priority == "easier_construction":
        return (const_val, *dur_tuple, fit)
    if priority == "lowest_carbon":
        return (*carb_tuple, fit, *cost_tuple)
    if priority == "fastest_schedule":
        return (*dur_tuple, const_val, fit)
    return (fit, *cost_tuple, const_val)


def _check_improves_on_baseline(
    valid_options: list[dict[str, Any]],
    baseline: dict[str, Any] | None,
    priority: str,
) -> bool:
    if not valid_options:
        return False
    if not baseline:
        return True

    tol = 1e-6
    b_cost = _safe_float(baseline.get("costCrInr"))
    b_dur = _safe_float(baseline.get("durationMonths"))
    b_carb = _safe_float(baseline.get("embodiedCarbonTco2e"))
    b_fit = _safe_float(baseline.get("siteFitScore"))
    b_cap = _safe_float(baseline.get("capacityScore"))
    b_const = _safe_float(baseline.get("constructabilityScore"))

    for opt in valid_options:
        o_cost = _safe_float(opt.get("costCrInr"))
        o_dur = _safe_float(opt.get("durationMonths"))
        o_carb = _safe_float(opt.get("embodiedCarbonTco2e"))
        o_fit = _safe_float(opt.get("siteFitScore"))
        o_cap = _safe_float(opt.get("capacityScore"))
        o_const = _safe_float(opt.get("constructabilityScore"))

        if priority == "lowest_cost" and b_cost is not None:
            if o_cost is not None and o_cost + tol < b_cost:
                return True
            continue
        if priority == "greater_capacity" and b_cap is not None:
            if o_cap is not None and o_cap - tol > b_cap:
                return True
            continue
        if priority == "easier_construction" and b_const is not None:
            if o_const is not None and o_const - tol > b_const:
                return True
            continue
        if priority == "fastest_schedule" and b_dur is not None:
            if o_dur is not None and o_dur + tol < b_dur:
                return True
            continue
        if priority == "lowest_carbon" and b_carb is not None:
            if o_carb is not None and o_carb + tol < b_carb:
                return True
            continue

        if b_cost is not None and o_cost is not None and o_cost + tol < b_cost:
            return True
        if b_dur is not None and o_dur is not None and o_dur + tol < b_dur:
            return True
        if b_carb is not None and o_carb is not None and o_carb + tol < b_carb:
            return True
        if b_fit is not None and o_fit is not None and o_fit - tol > b_fit:
            return True
        if b_cap is not None and o_cap is not None and o_cap - tol > b_cap:
            return True
        if b_const is not None and o_const is not None and o_const - tol > b_const:
            return True

    return False


def build_site_tradeoff_studio(
    project: Any,
    site_metrics: dict[str, Any],
    *,
    structure_focus: str | None = None,
    deck_width_m: float | None = None,
    floors: int | None = None,
    priority: str = "balanced",
    db: Any = None,
    user_id: int | None = None,
    region: str = "default",
    jurisdiction: str = "IN",
    rate_overrides: dict[str, float | None] | None = None,
    constraints: ImmutableUserConstraints | dict[str, Any] | None = None,
    min_aisle_width_m: float | None = None,
    shortlist_option_ids: list[str] | None = None,
    include_all_headings: bool = True,
    source_revision_id: int | None = None,
    baseline_metrics: dict[str, Any] | None = None,
    candidate_options: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate site-fitted civil options ranked by user priority after hard-constraint filtering."""
    metrics_in = deepcopy(site_metrics or {})
    site_constraints = synthesize_site_constraints(project)
    ptype = (structure_focus or getattr(project, "project_type", None) or "bridge").strip().lower()
    norm_priority = _PRIORITY_ALIASES.get(str(priority or "balanced").strip().lower(), str(priority or "balanced").strip().lower())

    sample_quantities: list[dict[str, Any]] = []
    if candidate_options:
        for co in candidate_options:
            if isinstance(co.get("quantities"), list):
                sample_quantities.extend(co["quantities"])

    effective_rates, currency, uses_fallback_defaults = _resolve_effective_rates(
        db=db,
        region=region,
        user_id=user_id,
        jurisdiction=jurisdiction,
        rate_overrides=rate_overrides,
        sample_quantities=sample_quantities,
    )

    if candidate_options is not None:
        raw_options: list[dict[str, Any]] = []
        for idx, raw_opt in enumerate(candidate_options):
            opt = deepcopy(raw_opt)
            opt_id = str(opt.get("id") or opt.get("optionKey") or f"option_{idx + 1}")
            opt["id"] = opt_id
            opt.setdefault("optionKey", opt_id)
            opt.setdefault("title", opt_id.replace("_", " ").title())
            opt.setdefault("archetype", ptype)
            opt.setdefault("foundationType", "raft")
            opt.setdefault("siteFitScore", 80)
            opt.setdefault("capacityScore", 80.0)
            opt.setdefault("constructabilityScore", 80.0)
            opt.setdefault("keySpec", opt.get("title", opt_id))
            opt.setdefault("tradeoffNote", "")
            opt["recommended"] = False
            opt.setdefault("generatePrompt", f"Generate Option ({opt['title']}): {opt['archetype']}.")

            if isinstance(opt.get("quantities"), list) or (
                opt.get("concreteM3") is not None or opt.get("steelTonnes") is not None
            ):
                calc = _estimate_option_metrics(
                    concrete_m3=_safe_float(opt.get("concreteM3")),
                    steel_t=_safe_float(opt.get("steelTonnes")),
                    duration_months=_safe_float(opt.get("durationMonths")),
                    complexity_mult=float(opt.get("complexityMult") or 1.0),
                    structural_steel_t=float(opt.get("structuralSteelTonnes") or 0.0),
                    effective_rates=effective_rates,
                    jurisdiction=jurisdiction,
                    quantities_override=opt.get("quantities"),
                )
                for k, v in calc.items():
                    if k not in opt or opt[k] is None or k in ("costCrInr", "costMUsd", "costStatus", "unpricedItemCodes", "lineItems"):
                        opt[k] = v
            else:
                opt.setdefault("costStatus", "COMPLETE" if opt.get("costCrInr") is not None else "UNKNOWN")
                opt.setdefault("unpricedItemCodes", [])
            raw_options.append(opt)
        domain = ptype
    elif ptype in ("building", "residential", "commercial", "industrial"):
        raw_options = _building_options(
            project,
            metrics_in,
            site_constraints,
            floors=floors,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        domain = "building"
    elif ptype in ("road", "railway", "tunnel", "pipeline", "culvert", "interchange"):
        raw_options = _corridor_options(
            ptype,
            metrics_in,
            site_constraints,
            deck_width_m=deck_width_m,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        domain = ptype
    elif ptype in ("dam", "wastewater", "retaining_wall", "substation", "solar_farm"):
        raw_options = _facility_infra_options(
            ptype,
            metrics_in,
            site_constraints,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        domain = ptype
    else:
        raw_options = _bridge_options(
            project,
            metrics_in,
            site_constraints,
            deck_width_m=deck_width_m,
            effective_rates=effective_rates,
            jurisdiction=jurisdiction,
        )
        domain = "bridge"

    # Normalize & compute evidencedMeasures ONLY where evidenced
    has_boundary = isinstance(getattr(project, "boundary_geojson", None), dict)
    has_alignment = isinstance(getattr(project, "alignment_geojson", None), dict)
    has_space_evidence = bool(
        has_boundary
        or has_alignment
        or _safe_float(metrics_in.get("boundaryAreaSqm")) is not None
        or _safe_float(metrics_in.get("alignmentLengthM")) is not None
        or _safe_float(site_constraints.get("netBuildableAreaSqm")) is not None
    )
    has_time_evidence = bool(
        has_space_evidence
        or floors is not None
        or deck_width_m is not None
        or bool(metrics_in.get("scheduleEvidenced"))
    )
    has_env_evidence = bool(metrics_in.get("environmentEvidenced", True))

    raw_wl = metrics_in.get("evidencedAxes")
    evidenced_whitelist = {str(x).lower() for x in raw_wl} if isinstance(raw_wl, (list, tuple, set)) else None
    missing_blacklist = {str(x).lower() for x in (metrics_in.get("missingEvidenceAxes") or [])}

    for opt in raw_options:
        opt["id"] = str(opt.get("id") or opt.get("optionKey"))
        opt.setdefault("optionKey", opt["id"])
        opt["siteFitScore"] = float(opt.get("siteFitScore") if opt.get("siteFitScore") is not None else 80.0)
        opt.setdefault("capacityScore", float(opt.get("capacityScore") or opt["siteFitScore"]))
        opt.setdefault("constructabilityScore", float(opt.get("constructabilityScore") or opt["siteFitScore"]))

        if domain == "building":
            sp_label = "Gross Floor Area"
            sp_val = _safe_float(opt.get("gfaSqm"))
            sp_unit = "sqm"
            sp_src = "parcel_buildable_envelope" if (has_boundary or metrics_in.get("boundaryAreaSqm")) else "building_footprint_geometry"
        elif domain in ("bridge", "road", "railway", "tunnel", "pipeline", "culvert", "interchange"):
            sp_label = "Deck / Corridor Footprint"
            sp_val = _safe_float(opt.get("deckAreaSqm"))
            sp_unit = "sqm"
            sp_src = "alignment_corridor_geometry"
        else:
            sp_label = "Site Footprint"
            sp_val = _safe_float(opt.get("gfaSqm")) or _safe_float(metrics_in.get("boundaryAreaSqm"))
            sp_unit = "sqm"
            sp_src = "parcel_boundary_geometry"

        opt_space_evidenced = has_space_evidence or (
            opt.get("spaceEvidenced") is True
            and (opt.get("gfaSqm") is not None or opt.get("deckAreaSqm") is not None or opt.get("aisleWidthM") is not None)
        )
        opt["evidencedMeasures"] = _build_evidenced_measures(
            opt,
            has_space_evidence=opt_space_evidenced,
            has_time_evidence=has_time_evidence or opt.get("timeEvidenced") is True,
            has_env_evidence=has_env_evidence,
            evidenced_axes_whitelist=evidenced_whitelist,
            missing_axes_blacklist=missing_blacklist,
            space_label=sp_label,
            space_value=sp_val,
            space_unit=sp_unit,
            space_source=sp_src,
        )

    # Apply shortlist filter if specified
    if shortlist_option_ids is not None:
        allowed_ids = {str(x) for x in shortlist_option_ids}
        raw_options = [o for o in raw_options if o["id"] in allowed_ids or str(o.get("optionKey")) in allowed_ids]

    # Hard-constraint rejection BEFORE ranking
    imm_constraints, locked_constraints = _normalize_constraints(
        constraints,
        min_aisle_width_m=min_aisle_width_m,
        site_metrics=metrics_in,
        site_constraints=site_constraints,
    )

    valid_options: list[dict[str, Any]] = []
    rejected_options: list[dict[str, Any]] = []
    for opt in raw_options:
        viols = _evaluate_option_constraints(opt, imm_constraints, locked_constraints)
        if viols:
            rej = deepcopy(opt)
            rej["recommended"] = False
            rej["violatedConstraints"] = [code for code, _ in viols]
            rej["rejectedReason"] = "; ".join(msg for _, msg in viols)
            rejected_options.append(rej)
        else:
            valid_options.append(opt)

    # Rank valid options only
    ranked_options = sorted(valid_options, key=lambda o: _rank_key_for_priority(o, norm_priority))

    # Multi-heading groups across valid options only
    multi_heading_groups: dict[str, dict[str, Any]] = {}
    if include_all_headings:
        for h_key, h_label in _CORE_HEADINGS:
            h_sorted = sorted(valid_options, key=lambda o: _rank_key_for_priority(o, h_key))
            multi_heading_groups[h_key] = {
                "key": h_key,
                "heading": h_label,
                "optionIds": [o["id"] for o in h_sorted],
                "options": h_sorted,
            }

    # Baseline improvement check
    resolved_baseline = baseline_metrics if baseline_metrics is not None else metrics_in.get("baseline")
    improves = _check_improves_on_baseline(ranked_options, resolved_baseline, norm_priority)
    no_option_improves_baseline = bool(resolved_baseline) and (not improves or not ranked_options)

    best: dict[str, Any] | None = None
    if ranked_options and not no_option_improves_baseline:
        best = ranked_options[0]
        best["recommended"] = True

    if no_option_improves_baseline:
        note = "No option improves on current baseline"
    elif not ranked_options:
        note = "All candidate options were rejected by immutable project constraints; relax non-locked assumptions or revise site parameters."
    else:
        note = "Present valid site-fitted options in a concise comparison table (Cost, Concrete/Steel, Evidenced Space/Time/Environment Measures, and Site Fit), keep rejected constraint-violating options separate, and highlight the recommended option."

    rev_id = source_revision_id if source_revision_id is not None else getattr(project, "active_revision_id", None)

    return {
        "kind": "tradeoff_studio",
        "projectId": getattr(project, "id", None),
        "sourceRevisionId": rev_id,
        "domain": domain,
        "priority": priority,
        "recommendedOptionId": best["id"] if best is not None else None,
        "recommendedTitle": best["title"] if best is not None else None,
        "noOptionImprovesBaseline": no_option_improves_baseline,
        "baselineComparisonMessage": "No option improves on current baseline" if no_option_improves_baseline else None,
        "rateBasis": {
            "region": region,
            "jurisdiction": jurisdiction,
            "currency": currency,
            "usesFallbackDefaults": uses_fallback_defaults,
            "rateOverridesApplied": sorted(str(k) for k in rate_overrides.keys()) if rate_overrides else [],
        },
        "siteSummary": {
            "alignmentLengthM": metrics_in.get("alignmentLengthM"),
            "boundaryAreaSqm": metrics_in.get("boundaryAreaSqm"),
            "hasWaterwayCrossing": bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing")),
            "location": getattr(project, "location_name", None) or "Selected site",
        },
        "options": ranked_options,
        "rejectedOptions": rejected_options,
        "multiHeadingGroups": multi_heading_groups,
        "note": note,
    }
