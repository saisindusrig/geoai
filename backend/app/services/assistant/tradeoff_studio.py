"""Multi-Option Site Trade-Off Studio: compare 3 site-fitted civil designs by cost, BOQ, carbon & schedule."""

from __future__ import annotations

from typing import Any

from app.services.assistant.site_intelligence import synthesize_site_constraints
from app.services.design.engineering_brief import build_engineering_brief


# ICE v3.0 conceptual embodied carbon factors
_CONC_CO2_T_PER_M3 = 0.34
_STEEL_CO2_T_PER_T = 1.85


def _estimate_option_metrics(
    *,
    concrete_m3: float,
    steel_t: float,
    duration_months: float,
    complexity_mult: float = 1.0,
) -> dict[str, Any]:
    # Conceptual Indian EPC civil unit rates (INR): ~9,800/m3 RCC + ~92,000/t steel + 38% civils/MEP/earthworks/prelims
    direct_inr = (concrete_m3 * 9800.0 + steel_t * 92000.0) * 1.38 * complexity_mult
    cost_cr_inr = round(max(0.45, direct_inr / 1e7), 2)
    cost_musd = round(cost_cr_inr * 0.12, 2)
    carbon_tco2e = round(concrete_m3 * _CONC_CO2_T_PER_M3 + steel_t * _STEEL_CO2_T_PER_T, 1)
    return {
        "costCrInr": cost_cr_inr,
        "costMUsd": cost_musd,
        "concreteM3": round(concrete_m3, 1),
        "steelTonnes": round(steel_t, 1),
        "embodiedCarbonTco2e": carbon_tco2e,
        "durationMonths": round(duration_months, 1),
    }


def _bridge_options(
    project: Any,
    site_metrics: dict[str, Any],
    site_constraints: dict[str, Any],
    *,
    deck_width_m: float | None,
) -> list[dict[str, Any]]:
    length_m = float(site_metrics.get("alignmentLengthM") or 120.0)
    width_m = float(deck_width_m or 12.0)
    has_water = bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing"))
    clearance_m = 7.5 if has_water else 6.0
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
        ),
    ]

    options: list[dict[str, Any]] = []
    for opt_id, title, archetype, spans, cost_mult, sched_mult, tradeoff_note, fit_score in configs:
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
        )
        options.append({
            "id": opt_id,
            "title": title,
            "archetype": archetype,
            "foundationType": fd_type,
            "siteFitScore": fit_score,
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
            1.0,
            1.05,
            "Lowest upfront cost & local contractor familiarity; compact 6m column grid.",
            85,
        ),
        (
            "option_b",
            "Site-Responsive Podium-Tower RCC Core",
            "building_rcc_frame",
            "podium_tower",
            "raft",
            base_floors + 1,
            7.0,
            1.12,
            1.15,
            "Maximizes daylighting, setback compliance, and lateral seismic stiffness via central shear core.",
            93,
        ),
        (
            "option_c",
            "Fast-Track Structural Steel Composite Frame",
            "building_steel_frame",
            "courtyard",
            "raft",
            base_floors,
            8.5,
            1.24,
            0.78,
            "Fastest erection schedule (-25% time) and wide 8.5m column-free interior spans.",
            88,
        ),
    ]

    options: list[dict[str, Any]] = []
    for opt_id, title, archetype, massing, fd_type, flrs, bay_m, cost_mult, sched_mult, tradeoff_note, fit_score in configs:
        adj_fit = fit_score
        if slope_pct > 5.0 and fd_type == "stepped_footing" and massing == "rectangular":
            adj_fit = max(65, adj_fit - 7)
        gfa = w_m * d_m * flrs * (0.86 if massing == "podium_tower" else (0.82 if massing == "courtyard" else 1.0))
        conc_m3 = gfa * (0.16 if archetype == "building_steel_frame" else 0.29) + w_m * d_m * (0.65 if fd_type == "raft" else 0.35)
        steel_t = (conc_m3 * 135.0 + (gfa * 44.0 if archetype == "building_steel_frame" else 0.0)) / 1000.0
        duration_m = max(6.0, (flrs * 2.1 + 3.5) * sched_mult)
        metrics = _estimate_option_metrics(
            concrete_m3=conc_m3,
            steel_t=steel_t,
            duration_months=duration_m,
            complexity_mult=cost_mult,
        )
        options.append({
            "id": opt_id,
            "title": title,
            "archetype": archetype,
            "foundationType": fd_type,
            "siteFitScore": adj_fit,
            "keySpec": f"{flrs}F · {w_m:.0f}×{d_m:.0f}m ({round(gfa):,} m² GFA) · {bay_m:.1f}m bays · {massing.replace('_', ' ')}",
            "tradeoffNote": f"{tradeoff_note} Fitted to {entry_side} entry, {core_side} buffer core, solar bearing {opt_bearing:+.0f}°.",
            "recommended": False,
            **metrics,
            "generatePrompt": f"Generate Option ({title}): {archetype}, {flrs} floors, {w_m:.1f}m × {d_m:.1f}m footprint, {bay_m:.1f}m bay spacing, {massing} massing, {fd_type} foundation, site_bearing_deg={opt_bearing}, full 5-layer BIM with rebar.",
        })
    return options


def build_site_tradeoff_studio(
    project: Any,
    site_metrics: dict[str, Any],
    *,
    structure_focus: str | None = None,
    deck_width_m: float | None = None,
    floors: int | None = None,
    priority: str = "balanced",
) -> dict[str, Any]:
    """Generate 3 site-fitted civil options ranked by the user's priority (balanced/lowest_cost/lowest_carbon/fastest_schedule)."""
    site_constraints = synthesize_site_constraints(project)
    ptype = (structure_focus or project.project_type or "bridge").strip().lower()

    if ptype in ("building", "residential", "commercial", "industrial"):
        options = _building_options(project, site_metrics, site_constraints, floors=floors)
        domain = "building"
    elif ptype in ("road", "railway", "tunnel", "pipeline", "culvert", "interchange"):
        corridor_len = max(60.0, float(site_metrics.get("alignmentLengthM") or 180.0))
        cw = float(deck_width_m or (14.0 if ptype == "road" else 8.5))
        options = [
            {
                "optionKey": "standard_corridor",
                "title": f"Standard {ptype.replace('_', ' ').title()} Section",
                "archetype": "road_corridor" if ptype == "road" else ("pipeline_corridor" if ptype == "pipeline" else ptype),
                "foundationType": "strip",
                "designParams": {"structure_type": ptype, "deck_width_m": cw},
                "engineeringSummary": f"{corridor_len:.0f}m alignment-draped {ptype} corridor (W={cw:.1f}m) over site DEM.",
                "siteFitReason": "Conforms to existing alignment & ground profile.",
                **_estimate_option_metrics(concrete_m3=corridor_len * 2.2, steel_t=corridor_len * 0.14, duration_months=6.5),
            },
            {
                "optionKey": "upgraded_corridor",
                "title": f"Heavy-Duty Rigid / High-Capacity {ptype.replace('_', ' ').title()}",
                "archetype": ptype,
                "foundationType": "strip",
                "designParams": {"structure_type": ptype, "deck_width_m": round(cw + 2.5, 1)},
                "engineeringSummary": f"Widened {corridor_len:.0f}m corridor (W={cw + 2.5:.1f}m) with upgraded subbase & drainage.",
                "siteFitReason": "Supports heavy axle/surcharge loads and flood freeboard.",
                **_estimate_option_metrics(concrete_m3=corridor_len * 3.1, steel_t=corridor_len * 0.22, duration_months=8.0),
            },
        ]
        domain = ptype
    elif ptype in ("dam", "wastewater", "retaining_wall", "substation", "solar_farm"):
        area = float(site_metrics.get("boundaryAreaSqm") or 2000.0)
        scale = max(1.0, area / 2000.0)
        options = [
            {
                "optionKey": f"{ptype}_standard",
                "title": f"Standard Engineered {ptype.replace('_', ' ').title()}",
                "archetype": ptype,
                "foundationType": "raft" if ptype in ("dam", "wastewater") else "strip",
                "designParams": {"structure_type": ptype},
                "engineeringSummary": f"Baseline code-compliant {ptype.replace('_', ' ')} fitted to parcel centroid.",
                "siteFitReason": "Balances excavation, stability safety factor, and construction speed.",
                **_estimate_option_metrics(concrete_m3=950.0 * scale, steel_t=85.0 * scale, duration_months=10.0),
            },
            {
                "optionKey": f"{ptype}_enhanced",
                "title": f"High-Resilience {ptype.replace('_', ' ').title()}",
                "archetype": ptype,
                "foundationType": "pile_group",
                "designParams": {"structure_type": ptype},
                "engineeringSummary": f"Deep-founded {ptype.replace('_', ' ')} with seepage/seismic enhancements.",
                "siteFitReason": "Mitigates soft alluvial strata or flood uplift risks.",
                **_estimate_option_metrics(concrete_m3=1320.0 * scale, steel_t=130.0 * scale, duration_months=13.5),
            },
        ]
        domain = ptype
    else:
        options = _bridge_options(project, site_metrics, site_constraints, deck_width_m=deck_width_m)
        domain = "bridge"

    # Pick recommended option based on requested engineering priority
    if priority == "lowest_cost":
        best = min(options, key=lambda o: o["costCrInr"])
    elif priority == "lowest_carbon":
        best = min(options, key=lambda o: o["embodiedCarbonTco2e"])
    elif priority == "fastest_schedule":
        best = min(options, key=lambda o: o["durationMonths"])
    else:
        best = max(options, key=lambda o: o["siteFitScore"])

    best["recommended"] = True
    return {
        "kind": "tradeoff_studio",
        "projectId": project.id,
        "domain": domain,
        "priority": priority,
        "recommendedOptionId": best["id"],
        "recommendedTitle": best["title"],
        "siteSummary": {
            "alignmentLengthM": site_metrics.get("alignmentLengthM"),
            "boundaryAreaSqm": site_metrics.get("boundaryAreaSqm"),
            "hasWaterwayCrossing": bool(site_constraints.get("hasWaterwayCrossing") or site_constraints.get("has_waterway_crossing")),
            "location": project.location_name or "Selected site",
        },
        "options": options,
        "note": "Present the 3 site-fitted options in a concise comparison table (Cost, Concrete/Steel, Embodied Carbon, Timeline, and Site Fit), highlight the recommended option for the user's priority, and invite them to click 'Generate in 3D' on any option.",
    }
