"""Typed Data Schema for Construction-Grade Reinforcement Cages & Validation (Handbook Appendix B).

Maintains strict separation between:
  - Approved design intent / code profile
  - Parametric member & bar centerline definitions (mm internally)
  - Discrete validation findings & release gate state
  - Nominal vs fabrication/placement tolerance envelopes vs as-built inspection records
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


BarRoleLiteral = Literal[
    "longitudinal_bottom",
    "longitudinal_top",
    "longitudinal_side_face",
    "longitudinal_column",
    "shear_stirrup",
    "column_tie",
    "crosstie",
    "joint_hoop",
    "spiral_hoop",
    "slab_bottom_x",
    "slab_bottom_y",
    "slab_top_x",
    "slab_top_y",
    "edge_hairpin",
    "punching_shear_link",
    "opening_trimmer",
    "starter_dowel",
    "lap_splice_bar",
    "boundary_vertical",
    "boundary_tie",
    "curtain_vertical",
    "curtain_horizontal",
    "pt_bursting_spiral",
    "dowel_bar",
    "wwf_mesh",
]

FindingStatusLiteral = Literal[
    "PASS",
    "FAIL",
    "NOT_CHECKED",
    "NOT_APPLICABLE",
    "REVIEW_REQUIRED",
    "WAIVED",
]

SeverityLiteral = Literal["BLOCKER", "CRITICAL", "MAJOR", "REVIEW", "INFO"]

ReleaseStatusLiteral = Literal[
    "BLOCKED",
    "REVIEW_HOLD",
    "READY_FOR_ISSUE",
    "ISSUED_FOR_CONSTRUCTION",
]

BbsIssueStatusLiteral = Literal[
    "DRAFT",
    "CHECKED",
    "APPROVED",
    "SUPERSEDED",
    "ISSUED",
]


class LocalCoordinateSystem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    longitudinal_axis: tuple[float, float, float] = (1.0, 0.0, 0.0)
    transverse_axis: tuple[float, float, float] = (0.0, 1.0, 0.0)
    vertical_axis: tuple[float, float, float] = (0.0, 0.0, 1.0)


class CoverByFaceSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    top_mm: float = Field(default=40.0, ge=0.0)
    bottom_mm: float = Field(default=40.0, ge=0.0)
    left_mm: float = Field(default=40.0, ge=0.0)
    right_mm: float = Field(default=40.0, ge=0.0)
    end_i_mm: float = Field(default=40.0, ge=0.0)
    end_j_mm: float = Field(default=40.0, ge=0.0)
    soil_mm: float | None = Field(default=None, ge=0.0)
    exposure_class: str = "moderate"
    casting_condition: Literal["formed", "against_blinding", "against_ground"] = "formed"
    fire_rating_min: int | None = None
    cover_reference_surface: Literal["outer_link_surface", "outer_bar_surface"] = "outer_link_surface"


class BendEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    bend_index: int = Field(ge=0)
    vertex_mm: tuple[float, float, float]
    angle_deg: float = Field(ge=0.0, le=180.0)
    mandrel_diameter_mm: float = Field(gt=0.0)
    inner_radius_mm: float = Field(gt=0.0)
    centerline_radius_mm: float = Field(gt=0.0)
    tangent_in_mm: float = Field(ge=0.0)
    tangent_out_mm: float = Field(ge=0.0)
    arc_length_mm: float = Field(ge=0.0)
    bend_direction: str = "in_plane"
    manufacturable: bool = True
    warnings: list[str] = Field(default_factory=list)


class ToleranceEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    standard_ref: str
    cut_length_tol_mm: float = 25.0
    bent_dim_tol_mm: float = 5.0
    overall_link_tol_mm: float = 5.0
    hook_extension_tol_mm: float = 10.0
    placement_cover_plus_mm: float = 10.0
    placement_cover_minus_mm: float = 0.0
    placement_bar_pos_mm: float = 10.0
    placement_lap_minus_mm: float = 20.0
    formwork_tol_mm: float = 5.0


class RebarInstance(BaseModel):
    model_config = ConfigDict(extra="ignore")

    bar_id: str
    member_id: str
    bar_mark: str
    bar_role: str
    zone_tag: str = "general"  # end_confinement_i | mid_span | end_confinement_j | joint_core | lap_zone
    layer_index: int = 1
    diameter_mm: float = Field(gt=0.0)
    steel_grade: str = "Fe500D"
    product_standard: str = "IS 1786:2008"
    centreline_segments_mm: list[tuple[float, float, float]] = Field(default_factory=list)
    bend_events: list[BendEvent] = Field(default_factory=list)
    shape_code: str = "00"
    shape_standard: str = "IS 2502 / BS 8666"
    schedule_dimensions_mm: dict[str, float] = Field(default_factory=dict)
    cutting_length_mm: float = Field(ge=0.0)
    nominal_mass_kg_per_m: float = Field(gt=0.0)
    weight_kg: float = Field(ge=0.0)
    count: int = Field(default=1, ge=1)
    quantity_group_id: str
    bundle_count: int = Field(default=1, ge=1, le=4)
    bundle_group_id: str | None = None
    splice_or_coupler_id: str | None = None
    lap_length_mm: float | None = None
    development_length_mm: float | None = None
    hook_angle_deg: float | None = None
    hook_extension_mm: float | None = None
    assembly_order: int = 1
    design_source_reference: str = "parametric_template_unverified"
    override_approved: bool = False
    tolerances: ToleranceEnvelope | None = None


class DesignIntentStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    has_structural_analysis_forces: bool = False
    required_ast_mm2: float | None = None
    provided_ast_mm2: float | None = None
    seismic_zone: str | None = None
    seismic_ductility_required: bool = False
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    max_aggregate_mm: float = 20.0
    max_aggregate_provenance: Literal["USER_SPECIFIED", "ASSUMED_MIX_DEFAULT"] = "ASSUMED_MIX_DEFAULT"
    vibrator_needle_mm: float = 50.0
    vibrator_provenance: Literal["USER_SPECIFIED", "ASSUMED_MIX_DEFAULT"] = "ASSUMED_MIX_DEFAULT"
    missing_design_inputs: list[str] = Field(default_factory=list)


class CodeOverrideRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rule_id: str
    reason: str
    author: str
    approver: str
    approved_at: str
    expiry_revision: int | None = None


class ReinforcementMember(BaseModel):
    model_config = ConfigDict(extra="ignore")

    member_id: str
    host_geometry_id: str
    member_type: str  # beam | column | slab | pile_cap | footing | shear_wall | pile | prestressed_girder
    local_coordinate_system: LocalCoordinateSystem = Field(default_factory=LocalCoordinateSystem)
    section_dims_mm: dict[str, float] = Field(default_factory=dict)
    concrete_material: str = "M35"
    cover_by_face: CoverByFaceSpec = Field(default_factory=CoverByFaceSpec)
    design_revision: int = 1
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    design_intent: DesignIntentStatus = Field(default_factory=DesignIntentStatus)
    bars: list[RebarInstance] = Field(default_factory=list)
    project_overrides: list[CodeOverrideRecord] = Field(default_factory=list)
    handling_weight_kg: float = 0.0
    max_bar_length_m: float = 0.0
    cage_segmentation_required: bool = False
    lifting_design_status: str = "NOT_SPECIFIED"


class ValidationFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    finding_id: str
    rule_id: str
    rule_group: str
    member_id: str
    affected_bar_ids: list[str] = Field(default_factory=list)
    status: FindingStatusLiteral
    severity: SeverityLiteral
    measured_value_mm: float | None = None
    required_value_mm: float | None = None
    units: str = "mm"
    measurement_definition: str = ""
    code_profile: str = ""
    source_clause: str = ""
    evidence_coords_m: list[tuple[float, float, float]] = Field(default_factory=list)
    evidence_summary: str = ""
    disposition: Literal["OPEN", "ACCEPTED", "REJECTED", "WAIVED_CONCESSION", "RESOLVED"] = "OPEN"
    approver: str | None = None
    override_reason: str | None = None
    revision_id: int | str = 1


class ValidationSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    passed: int = 0
    fail: int = 0
    not_checked: int = 0
    not_applicable: int = 0
    review_required: int = 0
    waived: int = 0
    blocker_or_critical_failures: int = 0


class ConstructabilitySummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    narrowest_clear_passage_mm: float | None = None
    narrowest_passage_location: str = ""
    max_aggregate_mm: float = 20.0
    vibrator_needle_mm: float = 50.0
    aggregate_passage_ok: bool = True
    vibrator_access_ok: bool = True
    blocked_vibrator_zones: list[str] = Field(default_factory=list)
    assembly_access_conflicts: list[str] = Field(default_factory=list)
    missing_or_unverified_supports: list[str] = Field(default_factory=list)
    cage_total_weight_kg: float = 0.0
    max_single_bar_length_m: float = 0.0
    handling_segmentation_warnings: list[str] = Field(default_factory=list)
    trade_coordination_clashes: list[str] = Field(default_factory=list)


class PrePourHoldPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hold_point_id: str
    stage: Literal[
        "before_closing_formwork",
        "at_congested_joints",
        "before_concrete_pour",
        "after_pour_records",
    ]
    member_id: str
    approved_revision_id: int | str = 1
    checklist: dict[str, bool] = Field(default_factory=dict)
    inspector: str | None = None
    signoff_at: str | None = None
    status: Literal["PENDING", "PASSED", "HOLD_DEFECT", "APPROVED_CONCESSION"] = "PENDING"
    notes: str = ""


class AsBuiltInspectionRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    record_id: str
    member_id: str
    bar_id: str | None = None
    approved_revision_id: int | str = 1
    measurement_type: Literal["cover_mm", "bar_position_mm", "clear_spacing_mm", "lap_length_mm", "hook_extension_mm"]
    nominal_value_mm: float
    measured_value_mm: float
    tolerance_plus_mm: float = 10.0
    tolerance_minus_mm: float = 0.0
    min_code_value_mm: float | None = None
    instrument: str = "Covermeter / Caliper"
    calibration_verified: bool = False
    inspector: str = ""
    measured_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    evidence_ref: str = ""
    is_camera_or_scan_estimate: bool = False
    classification: Literal["ACCEPTED", "REJECTED", "ACCEPTED_BY_APPROVED_CONCESSION", "PENDING_ENGINEER_REVIEW"] = "PENDING_ENGINEER_REVIEW"
    concession_approver: str | None = None
    concession_reason: str | None = None


class ReleaseGateReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    release_status: ReleaseStatusLiteral
    blocking_reasons: list[str] = Field(default_factory=list)
    validation_summary: ValidationSummary
    findings: list[ValidationFinding] = Field(default_factory=list)
    constructability: ConstructabilitySummary = Field(default_factory=ConstructabilitySummary)
    hold_points_ready: bool = False
    bbs_reconciled_to_model: bool = True
    disclaimer: str = (
        "Automated reinforcement detailing & validation report. Preliminary until approved design forces, "
        "code profile parameters, and Engineer of Record sign-off are completed."
    )
