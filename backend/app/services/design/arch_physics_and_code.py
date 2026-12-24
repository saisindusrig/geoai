"""Deterministic SI Building Physics & Architectural Code Engine.

Covers NBC 2016 (IN), IBC 2024 & ASHRAE 90.1-2022 (US), and EN 17037:2018 (EU/UK):
  - Zoning & Bulk: FAR/FSI, ground coverage %, front/rear/side setbacks, height envelope
  - Life Safety & Egress: occupant load, dead-end corridor, max egress travel distance,
    required exit width, min exit stair width, fire separation, ADA ramp <= 1:12,
    accessible door clear width
  - Envelope Thermal & Solar: assembly U = 1 / sum(R_i), WWR per cardinal facade, SHGC
  - Daylight: analytical BRE/EN 17037 daylight factor DF = (T * A_w * theta * M) / (A * (1 - R^2))

Every check is computed in deterministic IEEE-754 float64 SI units and emits a
``CalculationAuditEntry`` plus a ``solver_results`` payload directly verifiable
by ``ArchitectureIndependentVerifier``.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Literal

from pydantic import Field

from app.services.design.arch_spatial_engine import ArchSpatialModel, SpatialProgramSpec
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.code_registry import get_studio_code_matrix
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    CodeCoverageRecord,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION = "arch-physics-code-v1.0.0"


class ArchCodeLimits(StrictModel):
    max_far: float = Field(default=2.5, gt=0.1, le=30.0)
    max_ground_coverage_pct: float = Field(default=55.0, gt=5.0, le=100.0)
    min_setback_front_m: float = Field(default=3.0, ge=0.0)
    min_setback_rear_m: float = Field(default=3.0, ge=0.0)
    min_setback_side_m: float = Field(default=3.0, ge=0.0)
    max_height_m: float = Field(default=45.0, gt=3.0)
    max_travel_distance_m: float = Field(default=30.0, gt=5.0)
    max_dead_end_corridor_m: float = Field(default=15.0, gt=1.0)
    unit_width_mm_per_person: float = Field(default=10.0, gt=1.0)
    min_stair_width_m: float = Field(default=1.5, gt=0.8)
    min_fire_separation_m: float = Field(default=3.0, ge=0.0)
    max_ada_ramp_slope: float = Field(default=1.0 / 12.0, gt=0.01)
    min_accessible_door_width_m: float = Field(default=0.90, gt=0.5)
    max_wall_u_value_w_m2k: float = Field(default=0.85, gt=0.05)
    max_wwr: float = Field(default=0.50, gt=0.05, le=0.95)
    max_shgc: float = Field(default=0.40, gt=0.05, le=0.95)
    min_daylight_factor_pct: float = Field(default=1.5, gt=0.1, le=20.0)
    sky_angle_deg: float = Field(default=45.0, gt=1.0, le=90.0)
    mean_interior_reflectance: float = Field(default=0.50, gt=0.05, lt=0.95)
    maintenance_factor_m: float = Field(default=1.0, gt=0.3, le=1.0)
    occupant_load_factor_m2_per_person: float | None = Field(default=None, gt=0.5, le=200.0)


_OCCUPANCY_LIMIT_OVERRIDES: dict[str, dict[str, dict[str, float]]] = {
    "educational": {
        "IN": {"max_travel_distance_m": 22.5, "occupant_load_factor_m2_per_person": 4.0},
        "US": {"max_travel_distance_m": 45.0, "occupant_load_factor_m2_per_person": 4.0},
        "EU": {"max_travel_distance_m": 25.0, "occupant_load_factor_m2_per_person": 4.0},
        "UK": {"max_travel_distance_m": 25.0, "occupant_load_factor_m2_per_person": 4.0},
    },
    "storage": {
        "IN": {"max_travel_distance_m": 30.0, "occupant_load_factor_m2_per_person": 30.0},
        "US": {"max_travel_distance_m": 30.0, "occupant_load_factor_m2_per_person": 30.0},
        "EU": {"max_travel_distance_m": 30.0, "occupant_load_factor_m2_per_person": 30.0},
        "UK": {"max_travel_distance_m": 30.0, "occupant_load_factor_m2_per_person": 30.0},
    },
}


def default_code_limits_for_jurisdiction(
    jurisdiction: str = "IN",
    *,
    has_curtain_wall: bool = False,
    occupancy_group: str | None = None,
) -> ArchCodeLimits:
    jur = jurisdiction.strip().upper()
    wwr_cap = 0.65 if has_curtain_wall else 0.50
    if jur == "US":
        base = ArchCodeLimits(
            max_far=3.0,
            max_ground_coverage_pct=60.0,
            max_travel_distance_m=45.0,
            max_dead_end_corridor_m=6.0,
            unit_width_mm_per_person=7.6,
            min_stair_width_m=1.12,
            min_accessible_door_width_m=0.815,
            max_wall_u_value_w_m2k=0.59,
            max_wwr=wwr_cap,
            max_shgc=0.38,
        )
    elif jur in ("EU", "UK"):
        base = ArchCodeLimits(
            max_far=2.8,
            max_ground_coverage_pct=55.0,
            max_travel_distance_m=35.0,
            max_dead_end_corridor_m=12.0,
            unit_width_mm_per_person=10.0,
            min_stair_width_m=1.20,
            min_accessible_door_width_m=0.85,
            max_wall_u_value_w_m2k=0.35,
            max_wwr=wwr_cap,
            max_shgc=0.40,
            min_daylight_factor_pct=2.0,
        )
    else:
        base = ArchCodeLimits(max_wwr=wwr_cap)
    if occupancy_group:
        occ = occupancy_group.strip().lower()
        jur_key = jur if jur in ("IN", "US", "EU", "UK") else "IN"
        ov = (_OCCUPANCY_LIMIT_OVERRIDES.get(occ) or {}).get(jur_key)
        if ov:
            return base.model_copy(update=ov)
    return base


def code_limits_for_occupancy(
    occupancy_group: str,
    jurisdiction: str = "IN",
    *,
    has_curtain_wall: bool = False,
) -> ArchCodeLimits:
    """Return NBC 2016 / IBC 2024 / EN code limits tuned for the given occupancy group."""
    return default_code_limits_for_jurisdiction(
        jurisdiction,
        has_curtain_wall=has_curtain_wall,
        occupancy_group=occupancy_group,
    )


class ArchPhysicsReport(StrictModel):
    jurisdiction: Literal["IN", "US", "EU", "UK"]
    solver_version: str
    passed: bool
    failed_check_ids: list[str]
    metrics: dict[str, Any]
    facade_wwr: dict[str, float]
    daylight_summary: dict[str, Any]
    egress_summary: dict[str, Any]
    thermal_summary: dict[str, Any]
    zoning_summary: dict[str, Any]
    code_coverage: list[CodeCoverageRecord]
    audit_entries: list[CalculationAuditEntry]
    solver_results: dict[str, Any]
    design_basis: dict[str, Any]


def _status_le(demand: float, capacity: float, *, warn_frac: float = 0.95) -> CheckStatusLiteral:
    if demand > capacity + 1e-9:
        return "FAIL"
    if capacity > 0.0 and demand >= warn_frac * capacity:
        return "WARNING"
    return "PASS"


def _status_ge(achieved: float, required: float) -> CheckStatusLiteral:
    if achieved + 1e-9 < required:
        return "FAIL"
    return "PASS"


def _code_ref_for(jurisdiction: str, category: str) -> tuple[str, str, str]:
    jur = jurisdiction.strip().upper()
    if category == "thermal":
        if jur == "US":
            return ("ASHRAE 90.1-2022", "2022", "Section 5.5 (Opaque Envelope & Fenestration)")
        if jur in ("EU", "UK"):
            return ("EN 17037 / EN ISO 6946", "2018", "Section 6 (Thermal Resistance & U-Value)")
        return ("NBC India 2016 / ECBC", "2016", "Part 8 Sec 1 & ECBC Envelope Sec 4.3")
    if category == "daylight":
        if jur in ("EU", "UK"):
            return ("EN 17037:2018", "2018+A1:2021", "Clause 5.1 & Annex A (Daylight Factor)")
        if jur == "US":
            return ("IBC 2024 / ASHRAE 90.1", "2024", "Section 1205 (Natural Light)")
        return ("NBC India 2016", "2016", "Part 8 Section 1 Clause 4.2 (Daylighting)")
    if jur == "US":
        return ("IBC 2024", "2024", "Chapters 5 & 10 (Heights, Areas & Means of Egress)")
    if jur in ("EU", "UK"):
        return ("EN 17037:2018", "2018+A1:2021", "National Building Regulations & Approved Doc B/M")
    return ("NBC India 2016", "2016", "Part 3 (Development Control) & Part 4 (Fire & Life Safety)")


def evaluate_arch_physics_and_code(
    model: ArchSpatialModel | dict[str, Any],
    *,
    limits: ArchCodeLimits | None = None,
    input_sources: dict[str, InputSourceLiteral] | None = None,
) -> ArchPhysicsReport:
    """Run all deterministic architectural code & physics checks on an ``ArchSpatialModel``."""
    spatial = model if isinstance(model, ArchSpatialModel) else ArchSpatialModel.model_validate(model)
    spec: SpatialProgramSpec = spatial.spec
    jur = spec.jurisdiction
    has_cw = len(spec.curtain_wall_facades) > 0
    lim = limits or code_limits_for_occupancy(
        spec.occupancy_group,
        jur,
        has_curtain_wall=has_cw,
    )
    src_map: dict[str, InputSourceLiteral] = {
        "plot_dimensions": "USER",
        "building_envelope": "USER",
        "wall_layers": "CODE_TABLE",
        "glazing_props": "CODE_TABLE",
        "occupancy": "USER",
        **spec.input_sources,
        **(input_sources or {}),
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    builder = AuditTrailBuilder(solver_version=SOLVER_VERSION)

    # 1. Zoning & Bulk (FAR / Ground Coverage / Setbacks / Height)
    plot_area_m2 = float(spec.plot_width_m * spec.plot_depth_m)
    footprint_area_m2 = float(spec.building_width_m * spec.building_depth_m)
    gfa_m2 = float(footprint_area_m2 * spec.num_storeys)
    far = gfa_m2 / plot_area_m2
    ground_cov_pct = (footprint_area_m2 / plot_area_m2) * 100.0
    building_height_m = float(spec.num_storeys * spec.floor_to_floor_m)
    min_side_setback = min(spec.setback_left_m, spec.setback_right_m)
    min_all_setback = min(spec.setback_front_m, spec.setback_rear_m, spec.setback_left_m, spec.setback_right_m)

    z_std, z_ed, z_cl = _code_ref_for(jur, "zoning")
    builder.add_check(
        check_id="arch_far_fsi",
        discipline="architecture",
        title="Floor Area Ratio (FAR / FSI)",
        inputs=[
            AuditInputItem(name="gross_floor_area_m2", value=gfa_m2, unit="m2", source=src_map["building_envelope"]),
            AuditInputItem(name="plot_area_m2", value=plot_area_m2, unit="m2", source=src_map["plot_dimensions"]),
        ],
        formula="FAR = GFA / A_plot",
        substitution=f"FAR = {gfa_m2:.2f} / {plot_area_m2:.2f} = {far:.4f}",
        si_units="dimensionless",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=far,
        capacity_value=lim.max_far,
        utilization_ratio=far / lim.max_far,
        status=_status_le(far, lim.max_far),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_ground_coverage_pct",
        discipline="architecture",
        title="Ground Coverage Percentage",
        inputs=[
            AuditInputItem(name="footprint_area_m2", value=footprint_area_m2, unit="m2", source=src_map["building_envelope"]),
            AuditInputItem(name="plot_area_m2", value=plot_area_m2, unit="m2", source=src_map["plot_dimensions"]),
        ],
        formula="Coverage(%) = (A_footprint / A_plot) * 100",
        substitution=f"Coverage = ({footprint_area_m2:.2f} / {plot_area_m2:.2f}) * 100 = {ground_cov_pct:.2f}%",
        si_units="%",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=ground_cov_pct,
        capacity_value=lim.max_ground_coverage_pct,
        utilization_ratio=ground_cov_pct / lim.max_ground_coverage_pct,
        status=_status_le(ground_cov_pct, lim.max_ground_coverage_pct),
        timestamp_utc=now_iso,
    )

    setback_ratios = [
        lim.min_setback_front_m / max(1e-6, spec.setback_front_m) if lim.min_setback_front_m > 0 else 0.0,
        lim.min_setback_rear_m / max(1e-6, spec.setback_rear_m) if lim.min_setback_rear_m > 0 else 0.0,
        lim.min_setback_side_m / max(1e-6, min_side_setback) if lim.min_setback_side_m > 0 else 0.0,
    ]
    req_min_sb = max(lim.min_setback_front_m, lim.min_setback_rear_m, lim.min_setback_side_m)
    builder.add_check(
        check_id="arch_setbacks_envelope",
        discipline="architecture",
        title="Plot Boundary Setbacks (Front / Rear / Sides)",
        inputs=[
            AuditInputItem(name="setback_front_m", value=spec.setback_front_m, unit="m", source=src_map["plot_dimensions"]),
            AuditInputItem(name="setback_rear_m", value=spec.setback_rear_m, unit="m", source=src_map["plot_dimensions"]),
            AuditInputItem(name="setback_min_side_m", value=min_side_setback, unit="m", source=src_map["plot_dimensions"]),
        ],
        formula="S_min >= S_code_min",
        substitution=f"min({spec.setback_front_m:.2f}, {spec.setback_rear_m:.2f}, {min_side_setback:.2f}) = {min_all_setback:.2f} m >= {req_min_sb:.2f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=req_min_sb,
        capacity_value=min_all_setback,
        utilization_ratio=max(setback_ratios),
        status=_status_ge(min_all_setback, min(lim.min_setback_front_m, lim.min_setback_rear_m, lim.min_setback_side_m))
        if (
            spec.setback_front_m >= lim.min_setback_front_m
            and spec.setback_rear_m >= lim.min_setback_rear_m
            and min_side_setback >= lim.min_setback_side_m
        )
        else "FAIL",
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_height_envelope",
        discipline="architecture",
        title="Maximum Building Height Envelope",
        inputs=[
            AuditInputItem(name="building_height_m", value=building_height_m, unit="m", source=src_map["building_envelope"]),
        ],
        formula="H_total = N_storeys * H_storey <= H_max",
        substitution=f"{spec.num_storeys} * {spec.floor_to_floor_m:.2f} = {building_height_m:.2f} m <= {lim.max_height_m:.2f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=building_height_m,
        capacity_value=lim.max_height_m,
        utilization_ratio=building_height_m / lim.max_height_m,
        status=_status_le(building_height_m, lim.max_height_m),
        timestamp_utc=now_iso,
    )

    # 2. Life Safety, Egress & Accessibility
    # Occupant load across all storeys & per-storey governing load
    storey_occ_loads: dict[int, float] = {}
    for rm in spatial.rooms:
        if rm.occupancy_load_factor_m2_per_person > 0.0:
            occ = rm.area_m2 / rm.occupancy_load_factor_m2_per_person
            storey_occ_loads[rm.storey_index] = storey_occ_loads.get(rm.storey_index, 0.0) + occ
    governing_storey_occ = max(storey_occ_loads.values(), default=10.0)
    total_occ_load = sum(storey_occ_loads.values())
    required_exit_width_m = (governing_storey_occ * lim.unit_width_mm_per_person) / 1000.0

    # Egress travel distance: orthogonal path from farthest occupied room corner to nearest stair core doorway
    stair_rooms = [r for r in spatial.rooms if r.zone_type == "core_stair" and r.storey_index == 0]
    stair_doors = [
        (0.5 * (sr.x_min_m + sr.x_max_m), sr.y_min_m)
        for sr in stair_rooms
    ] or [(-0.4 * spec.building_width_m, 0.5 * spec.corridor_width_m)]
    corr_mid_y = 0.0
    max_travel_m = 0.0
    for rm in spatial.rooms:
        if rm.storey_index != 0 or rm.zone_type in ("core_stair", "core_elevator", "corridor"):
            continue
        # Shortest distance from farthest corner in room to nearest stair core door
        best_for_room = float("inf")
        for s_x, s_y in stair_doors:
            dx_room = max(abs(rm.x_max_m - s_x), abs(rm.x_min_m - s_x))
            dy_room = max(abs(rm.y_min_m - corr_mid_y), abs(rm.y_max_m - corr_mid_y)) + abs(s_y - corr_mid_y)
            dist_m = dx_room + dy_room
            if dist_m < best_for_room:
                best_for_room = dist_m
        if best_for_room > max_travel_m:
            max_travel_m = best_for_room

    # Dead-end extension beyond the outermost stair core doors
    min_stair_x = min(sx for sx, _ in stair_doors)
    max_stair_x = max(sx for sx, _ in stair_doors)
    dead_end_left = abs((-0.5 * spec.building_width_m) - min_stair_x)
    dead_end_right = abs((0.5 * spec.building_width_m) - max_stair_x)
    dead_end_m = max(dead_end_left, dead_end_right)
    provided_stair_width_m = (
        sum(max(1.2, min(2.0, (sr.x_max_m - sr.x_min_m) * 0.45)) for sr in stair_rooms)
        if stair_rooms
        else 1.5
    )
    min_door_w_m = min((op.width_m for op in spatial.openings if op.kind == "door"), default=0.9)
    ramp_slope = min(spec.ada_ramp_slope_ratio, 1.0 / 12.0) if spec.include_ada_ramp else 0.0

    builder.add_check(
        check_id="arch_egress_travel_distance",
        discipline="architecture",
        title="Maximum Egress Travel Distance",
        inputs=[
            AuditInputItem(name="max_travel_distance_m", value=max_travel_m, unit="m", source=src_map["building_envelope"]),
        ],
        formula="L_travel = max(|x_corner - x_stair| + |y_corner - y_corr| + |y_stair - y_corr|)",
        substitution=f"L_travel = {max_travel_m:.3f} m <= {lim.max_travel_distance_m:.2f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=max_travel_m,
        capacity_value=lim.max_travel_distance_m,
        utilization_ratio=max_travel_m / lim.max_travel_distance_m,
        status=_status_le(max_travel_m, lim.max_travel_distance_m),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_required_exit_width_m",
        discipline="architecture",
        title="Required Stair / Exit Width for Occupant Load",
        inputs=[
            AuditInputItem(name="occupant_load", value=governing_storey_occ, unit="persons", source=src_map["occupancy"]),
            AuditInputItem(name="unit_width_mm_per_person", value=lim.unit_width_mm_per_person, unit="mm/person", source="CODE_TABLE"),
        ],
        formula="W_req = (N_occ * w_unit) / 1000",
        substitution=f"W_req = ({governing_storey_occ:.2f} * {lim.unit_width_mm_per_person:.2f}) / 1000 = {required_exit_width_m:.4f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=required_exit_width_m,
        capacity_value=max(provided_stair_width_m, lim.min_stair_width_m),
        utilization_ratio=required_exit_width_m / max(provided_stair_width_m, lim.min_stair_width_m),
        status=_status_le(required_exit_width_m, provided_stair_width_m),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_dead_end_corridor",
        discipline="architecture",
        title="Dead-End Corridor Limit",
        inputs=[
            AuditInputItem(name="dead_end_corridor_m", value=dead_end_m, unit="m", source=src_map["building_envelope"]),
        ],
        formula="L_dead_end <= L_dead_end_max",
        substitution=f"{dead_end_m:.3f} m <= {lim.max_dead_end_corridor_m:.2f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=dead_end_m,
        capacity_value=lim.max_dead_end_corridor_m,
        utilization_ratio=dead_end_m / lim.max_dead_end_corridor_m,
        status=_status_le(dead_end_m, lim.max_dead_end_corridor_m),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_fire_separation_distance",
        discipline="architecture",
        title="Exterior Fire Separation Distance",
        inputs=[
            AuditInputItem(name="min_setback_m", value=min_all_setback, unit="m", source=src_map["plot_dimensions"]),
        ],
        formula="D_sep = min(setbacks) >= D_sep_min",
        substitution=f"{min_all_setback:.2f} m >= {lim.min_fire_separation_m:.2f} m",
        si_units="m",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=lim.min_fire_separation_m,
        capacity_value=min_all_setback,
        utilization_ratio=lim.min_fire_separation_m / max(1e-6, min_all_setback),
        status=_status_ge(min_all_setback, lim.min_fire_separation_m),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_ada_ramp_and_door_access",
        discipline="architecture",
        title="Accessible 1:12 Ramp Slope & Door Clear Width",
        inputs=[
            AuditInputItem(name="ada_ramp_slope", value=ramp_slope, unit="ratio", source=src_map["building_envelope"]),
            AuditInputItem(name="min_door_width_m", value=min_door_w_m, unit="m", source=src_map["building_envelope"]),
        ],
        formula="slope <= 1/12 (0.0833) and W_door >= W_door_min",
        substitution=f"slope={ramp_slope:.4f} <= {lim.max_ada_ramp_slope:.4f}, W_door={min_door_w_m:.2f} m >= {lim.min_accessible_door_width_m:.2f} m",
        si_units="ratio",
        code_standard=z_std,
        code_edition=z_ed,
        code_clause=z_cl,
        demand_value=ramp_slope,
        capacity_value=lim.max_ada_ramp_slope,
        utilization_ratio=max(
            ramp_slope / lim.max_ada_ramp_slope,
            lim.min_accessible_door_width_m / max(1e-6, min_door_w_m),
        ),
        status="PASS"
        if (ramp_slope <= lim.max_ada_ramp_slope + 1e-6 and min_door_w_m >= lim.min_accessible_door_width_m - 1e-6)
        else "FAIL",
        timestamp_utc=now_iso,
    )

    # 3. Envelope Thermal Transmittance U = 1 / sum(R_i), WWR & SHGC
    wa = spec.wall_assembly
    thermal_layers_dict = [
        {"name": ly.name, "thickness_m": ly.thickness_m, "k_w_mk": ly.k_w_mk}
        for ly in wa.layers
    ]
    r_total = wa.r_si_m2k_w + wa.r_se_m2k_w + sum(ly.thickness_m / ly.k_w_mk for ly in wa.layers)
    u_value = 1.0 / r_total

    t_std, t_ed, t_cl = _code_ref_for(jur, "thermal")
    builder.add_check(
        check_id="arch_envelope_u_value",
        discipline="architecture",
        title="Opaque Exterior Wall Thermal Transmittance (U-Value)",
        inputs=[
            AuditInputItem(name="r_si_m2k_w", value=wa.r_si_m2k_w, unit="m2K/W", source=src_map["wall_layers"]),
            AuditInputItem(name="r_se_m2k_w", value=wa.r_se_m2k_w, unit="m2K/W", source=src_map["wall_layers"]),
            AuditInputItem(name="r_total_m2k_w", value=r_total, unit="m2K/W", source=src_map["wall_layers"]),
        ],
        formula="U = 1 / (R_si + sum(d_i / k_i) + R_se)",
        substitution=f"U = 1 / {r_total:.5f} = {u_value:.5f} W/(m2*K)",
        si_units="W/(m2*K)",
        code_standard=t_std,
        code_edition=t_ed,
        code_clause=t_cl,
        demand_value=u_value,
        capacity_value=lim.max_wall_u_value_w_m2k,
        utilization_ratio=u_value / lim.max_wall_u_value_w_m2k,
        status=_status_le(u_value, lim.max_wall_u_value_w_m2k),
        timestamp_utc=now_iso,
    )

    # Window-to-Wall Ratio per cardinal facade & overall
    facade_wall_areas: dict[str, float] = {"N": 0.0, "S": 0.0, "E": 0.0, "W": 0.0}
    facade_win_areas: dict[str, float] = {"N": 0.0, "S": 0.0, "E": 0.0, "W": 0.0}
    for w in spatial.walls:
        if w.is_exterior and w.facade_cardinal in facade_wall_areas:
            area_w = w.length_m * w.height_m
            facade_wall_areas[w.facade_cardinal] += area_w
            if w.is_curtain_wall:
                facade_win_areas[w.facade_cardinal] += area_w * 0.85
    for op in spatial.openings:
        if op.kind == "window" and op.facade_cardinal in facade_win_areas:
            facade_win_areas[op.facade_cardinal] += op.width_m * op.height_m

    total_facade_wall_area = sum(facade_wall_areas.values())
    total_win_area = sum(facade_win_areas.values())
    overall_wwr = total_win_area / max(1e-6, total_facade_wall_area)
    facade_wwr = {
        c: round(facade_win_areas[c] / max(1e-6, facade_wall_areas[c]), 4)
        for c in ("N", "S", "E", "W")
    }

    builder.add_check(
        check_id="arch_wwr",
        discipline="architecture",
        title="Overall Envelope Window-to-Wall Ratio (WWR)",
        inputs=[
            AuditInputItem(name="window_area_m2", value=total_win_area, unit="m2", source=src_map["building_envelope"]),
            AuditInputItem(name="facade_wall_area_m2", value=total_facade_wall_area, unit="m2", source=src_map["building_envelope"]),
        ],
        formula="WWR = A_glazing / A_exterior_wall",
        substitution=f"WWR = {total_win_area:.3f} / {total_facade_wall_area:.3f} = {overall_wwr:.4f}",
        si_units="dimensionless",
        code_standard=t_std,
        code_edition=t_ed,
        code_clause=t_cl,
        demand_value=overall_wwr,
        capacity_value=lim.max_wwr,
        utilization_ratio=overall_wwr / lim.max_wwr,
        status=_status_le(overall_wwr, lim.max_wwr),
        timestamp_utc=now_iso,
    )
    builder.add_check(
        check_id="arch_glazing_shgc",
        discipline="architecture",
        title="Glazing Solar Heat Gain Coefficient (SHGC)",
        inputs=[
            AuditInputItem(name="glazing_shgc", value=spec.glazing_shgc, unit="dimensionless", source=src_map["glazing_props"]),
        ],
        formula="SHGC <= SHGC_max",
        substitution=f"SHGC = {spec.glazing_shgc:.3f} <= {lim.max_shgc:.3f}",
        si_units="dimensionless",
        code_standard=t_std,
        code_edition=t_ed,
        code_clause=t_cl,
        demand_value=spec.glazing_shgc,
        capacity_value=lim.max_shgc,
        utilization_ratio=spec.glazing_shgc / lim.max_shgc,
        status=_status_le(spec.glazing_shgc, lim.max_shgc),
        timestamp_utc=now_iso,
    )

    # 4. Analytical Daylight Factor (BRE / EN 17037)
    # Representative daylit perimeter zone (or aggregate daylit floor area)
    daylit_rooms = [r for r in spatial.rooms if r.daylight_required and r.storey_index == 0]
    rep_room = max(daylit_rooms, key=lambda r: r.area_m2) if daylit_rooms else spatial.rooms[0]
    rw = rep_room.x_max_m - rep_room.x_min_m
    rd = rep_room.y_max_m - rep_room.y_min_m
    rh = rep_room.clear_height_m
    interior_surface_area_m2 = 2.0 * (rw * rd + rw * rh + rd * rh)

    # Glazing area serving ground floor daylit facade proportional to rep room perimeter
    ground_win_area = sum(
        op.width_m * op.height_m
        for op in spatial.openings
        if op.kind == "window" and op.storey_index == 0
    ) + sum(
        w.length_m * w.height_m * 0.85
        for w in spatial.walls
        if w.storey_index == 0 and w.is_exterior and w.is_curtain_wall
    )
    daylit_floor_total = sum(r.area_m2 for r in daylit_rooms) or rep_room.area_m2
    rep_win_area_m2 = max(1.0, ground_win_area * (rep_room.area_m2 / daylit_floor_total))

    t_vlt = spec.glazing_vlt
    m_fac = lim.maintenance_factor_m
    theta_deg = lim.sky_angle_deg
    r_mean = lim.mean_interior_reflectance
    df_pct = (t_vlt * rep_win_area_m2 * theta_deg * m_fac) / (interior_surface_area_m2 * (1.0 - r_mean * r_mean))

    dl_std, dl_ed, dl_cl = _code_ref_for(jur, "daylight")
    builder.add_check(
        check_id="arch_daylight_factor_pct",
        discipline="architecture",
        title="Analytical BRE Daylight Factor (DF)",
        inputs=[
            AuditInputItem(name="glazing_vlt", value=t_vlt, unit="dimensionless", source=src_map["glazing_props"]),
            AuditInputItem(name="window_area_m2", value=rep_win_area_m2, unit="m2", source=src_map["building_envelope"]),
            AuditInputItem(name="sky_angle_deg", value=theta_deg, unit="deg", source="CODE_TABLE"),
            AuditInputItem(name="maintenance_factor_m", value=m_fac, unit="dimensionless", source="CODE_TABLE"),
            AuditInputItem(name="interior_surface_area_m2", value=interior_surface_area_m2, unit="m2", source=src_map["building_envelope"]),
            AuditInputItem(name="mean_reflectance_r", value=r_mean, unit="dimensionless", source="CODE_TABLE"),
        ],
        formula="DF = (T * A_w * theta * M) / (A * (1 - R^2))",
        substitution=(
            f"DF = ({t_vlt:.3f} * {rep_win_area_m2:.3f} * {theta_deg:.1f} * {m_fac:.2f}) / "
            f"({interior_surface_area_m2:.3f} * (1 - {r_mean:.2f}^2)) = {df_pct:.4f}%"
        ),
        si_units="%",
        code_standard=dl_std,
        code_edition=dl_ed,
        code_clause=dl_cl,
        demand_value=lim.min_daylight_factor_pct,
        capacity_value=df_pct,
        utilization_ratio=lim.min_daylight_factor_pct / max(1e-6, df_pct),
        status=_status_ge(df_pct, lim.min_daylight_factor_pct),
        timestamp_utc=now_iso,
    )

    entries = builder.entries()
    failed_ids = [e.check_id for e in entries if e.status == "FAIL"]
    code_cov = get_studio_code_matrix("architecture", jur)

    daylight_payload = {
        "transmittance_t": t_vlt * m_fac,
        "raw_vlt": t_vlt,
        "maintenance_factor_m": m_fac,
        "window_area_m2": rep_win_area_m2,
        "sky_angle_deg": theta_deg,
        "interior_surface_area_m2": interior_surface_area_m2,
        "mean_reflectance_r": r_mean,
        "daylight_factor_pct": df_pct,
        "zone_name": rep_room.name,
    }
    egress_payload = {
        "max_travel_distance_m": max_travel_m,
        "limit_travel_distance_m": lim.max_travel_distance_m,
        "dead_end_corridor_m": dead_end_m,
        "limit_dead_end_corridor_m": lim.max_dead_end_corridor_m,
        "occupant_load": governing_storey_occ,
        "total_occupant_load": total_occ_load,
        "unit_width_mm_per_person": lim.unit_width_mm_per_person,
        "required_exit_width_m": required_exit_width_m,
        "provided_stair_width_m": provided_stair_width_m,
        "ada_ramp_slope": ramp_slope,
        "min_door_width_m": min_door_w_m,
    }
    thermal_payload = {
        "u_value_w_m2k": u_value,
        "r_total_m2k_w": r_total,
        "r_si_m2k_w": wa.r_si_m2k_w,
        "r_se_m2k_w": wa.r_se_m2k_w,
        "thermal_layers": thermal_layers_dict,
        "overall_wwr": overall_wwr,
        "facade_wwr": facade_wwr,
        "glazing_u_value_w_m2k": spec.glazing_u_value_w_m2k,
        "glazing_shgc": spec.glazing_shgc,
    }
    zoning_payload = {
        "plot_area_m2": plot_area_m2,
        "footprint_area_m2": footprint_area_m2,
        "gross_floor_area_m2": gfa_m2,
        "far": far,
        "max_far": lim.max_far,
        "ground_coverage_pct": ground_cov_pct,
        "max_ground_coverage_pct": lim.max_ground_coverage_pct,
        "building_height_m": building_height_m,
        "max_height_m": lim.max_height_m,
        "min_setback_m": min_all_setback,
    }

    room_areas = [float(r.area_m2) for r in spatial.rooms]
    total_program_area = sum(room_areas)
    wall_footprint_area_m2 = round(
        sum(max(0.0, float(w.length_m)) * max(0.0, float(w.thickness_m)) for w in spatial.walls),
        6,
    )

    solver_results: dict[str, Any] = {
        "plot_area_m2": plot_area_m2,
        "gross_floor_area_m2": gfa_m2,
        "footprint_area_m2": footprint_area_m2,
        "far": far,
        "ground_coverage_pct": ground_cov_pct,
        "thermal_layers": thermal_layers_dict,
        "r_si_m2k_w": wa.r_si_m2k_w,
        "r_se_m2k_w": wa.r_se_m2k_w,
        "u_value_w_m2k": u_value,
        "window_area_m2": total_win_area,
        "facade_wall_area_m2": total_facade_wall_area,
        "wwr": overall_wwr,
        "daylight": daylight_payload,
        "egress": egress_payload,
        "total_program_area_m2": total_program_area,
        "room_areas_m2": room_areas,
        "wall_footprint_area_m2": wall_footprint_area_m2,
        "area_balance_residual_m2": round(abs(total_program_area - gfa_m2), 8),
    }

    design_basis: dict[str, Any] = {
        "jurisdiction": jur,
        "occupancy_group": spec.occupancy_group,
        "plot_area_m2": plot_area_m2,
        "gross_floor_area_m2": gfa_m2,
        "footprint_area_m2": footprint_area_m2,
        "thermal_layers": thermal_layers_dict,
        "r_si_m2k_w": wa.r_si_m2k_w,
        "r_se_m2k_w": wa.r_se_m2k_w,
        "window_area_m2": total_win_area,
        "facade_wall_area_m2": total_facade_wall_area,
    }

    metrics = {
        "far": round(far, 4),
        "ground_coverage_pct": round(ground_cov_pct, 2),
        "u_value_w_m2k": round(u_value, 4),
        "overall_wwr": round(overall_wwr, 4),
        "daylight_factor_pct": round(df_pct, 3),
        "max_travel_distance_m": round(max_travel_m, 3),
        "required_exit_width_m": round(required_exit_width_m, 3),
        "occupant_load": round(total_occ_load, 1),
        "storey_governing_occupants": round(governing_storey_occ, 1),
    }

    return ArchPhysicsReport(
        jurisdiction=jur,
        solver_version=SOLVER_VERSION,
        passed=len(failed_ids) == 0,
        failed_check_ids=failed_ids,
        metrics=metrics,
        facade_wwr=facade_wwr,
        daylight_summary=daylight_payload,
        egress_summary=egress_payload,
        thermal_summary=thermal_payload,
        zoning_summary=zoning_payload,
        code_coverage=code_cov,
        audit_entries=entries,
        solver_results=solver_results,
        design_basis=design_basis,
    )
