"""Universal Component Definition schema (Plan 01 §1.2).

Covers all 10 required domains on any StruvoCivil component:
Identity, Geometry, Material, Placement, Connections, Engineering,
Quantities, BIM, Visualization, and Construction.
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.engineering_constants import (
    ISO_METRIC_BOLTS,
    RAIL_60E1_SPEC,
    STEEL_DENSITY_KG_M3,
    iso_bolt_geometry,
)


DimensionSourceLiteral = Literal["standard_catalog", "manufacturer", "custom"]
FreeformOpLiteral = Literal[
    "freeform_loft",
    "freeform_revolve",
    "freeform_sweep",
    "freeform_shell",
    "freeform_boolean",
]


class FreeformBooleanShapeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kind: Literal["box", "cylinder", "twisted_tower", "mesh"]
    center_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    size_m: tuple[float, float, float] | None = None
    radius_m: float | None = Field(default=None, gt=0.0)
    height_m: float | None = Field(default=None, gt=0.0)
    width_m: float | None = Field(default=None, gt=0.0)
    depth_m: float | None = Field(default=None, gt=0.0)
    total_twist_deg: float | None = None
    taper_ratio: float | None = Field(default=None, gt=0.05, le=3.0)
    storeys: int | None = Field(default=None, ge=2, le=120)
    vertices_m: list[tuple[float, float, float]] | None = None
    faces: list[tuple[int, int, int]] | None = None


class FreeformRecipeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    operation: FreeformOpLiteral
    # Loft
    profiles_xy_or_xyz_m: list[list[list[float]]] | None = None
    heights_m: list[float] | None = None
    ruled: bool = True
    closed: bool = True
    # Revolve
    profile_rz_m: list[list[float]] | None = None
    angle_deg: float = Field(default=360.0, gt=0.0, le=360.0)
    axis: Literal["x", "y", "z"] = "z"
    segments: int = Field(default=32, ge=4, le=128)
    # Sweep
    section_xy_m: list[list[float]] | None = None
    spine_points_m: list[tuple[float, float, float]] | None = None
    twist_deg: float = 0.0
    # Shell
    shell_grid_m: list[list[tuple[float, float, float]]] | None = None
    shell_thickness_mm: float | None = Field(default=None, gt=1.0, le=2000.0)
    # Boolean
    boolean_op: Literal["union", "difference", "intersection"] | None = None
    shape_a: FreeformBooleanShapeSpec | None = None
    shape_b: FreeformBooleanShapeSpec | None = None


MaterialFamilyLiteral = Literal[
    "steel",
    "concrete",
    "timber",
    "polymer",
    "elastomer",
    "masonry",
    "composite",
    "rebar",
    "asphalt",
    "earthwork",
    "glazing",
    "envelope",
]


class SnapPointSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str
    label: str
    role: str = "attachment"
    local_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    normal_local: tuple[float, float, float] = (0.0, 0.0, 1.0)
    interface_type: str = "generic"


class ConnectionConstraintSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    constraint_type: Literal["mate_plane", "bolt_hole", "host_face", "array_member"] = "host_face"
    target_component_id: str
    target_snap_id: str | None = None
    local_snap_id: str | None = None
    offset_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


class UniversalIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    component_id: str
    catalog_id: str
    family: str
    variant: str
    revision: int = Field(default=1, ge=1)
    occurrence_id: str | None = None
    type_id: str | None = None
    zone_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _fill_identity_defaults(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        cid = out.get("component_id")
        cat = out.get("catalog_id")
        var = out.get("variant")
        if out.get("occurrence_id") is None and cid is not None:
            out["occurrence_id"] = str(cid)
        if out.get("type_id") is None and (cat is not None or var is not None):
            out["type_id"] = f"{cat or ''}:{var or ''}".strip(":") or "unknown"
        if out.get("zone_id") is None:
            out["zone_id"] = "default"
        return out


class UniversalGeometryMeta(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    profile: str
    diameter_mm: float | None = Field(default=None, gt=0)
    length_mm: float | None = Field(default=None, gt=0)
    thickness_mm: float | None = Field(default=None, gt=0)
    width_mm: float | None = Field(default=None, gt=0)
    height_mm: float | None = Field(default=None, gt=0)
    thread_pitch_mm: float | None = Field(default=None, gt=0)
    head_type: str | None = None
    drive_type: str | None = None
    head_width_mm: float | None = Field(default=None, gt=0)
    head_height_mm: float | None = Field(default=None, gt=0)
    outer_diameter_mm: float | None = Field(default=None, gt=0)
    inner_diameter_mm: float | None = Field(default=None, ge=0)
    nut_height_mm: float | None = Field(default=None, gt=0)
    hole_dia_mm: float | None = Field(default=None, gt=0)
    hole_rows: int | None = Field(default=None, ge=1)
    hole_cols: int | None = Field(default=None, ge=1)
    pitch_x_mm: float | None = Field(default=None, gt=0)
    pitch_y_mm: float | None = Field(default=None, gt=0)
    # Plan 02 — Reinforcement, Prestressing & Concrete Detailing fields
    centerline_m: list[tuple[float, float, float]] | None = None
    shape_code: str | None = None
    shape_standard: str | None = None
    schedule_dimensions_mm: dict[str, float] | None = None
    bend_events: list[dict[str, Any]] | None = None
    bar_mark: str | None = None
    cover_m: float | None = Field(default=None, ge=0)
    cover_by_face_mm: dict[str, float] | None = None
    cover_reference_surface: str | None = None
    bend_radius_mm: float | None = Field(default=None, gt=0)
    hook_angle_deg: float | None = Field(default=None, ge=0, le=180)
    hook_length_mm: float | None = Field(default=None, ge=0)
    spacing_mm: float | None = Field(default=None, gt=0)
    bundle_count: int | None = Field(default=None, ge=1, le=4)
    bundle_group_id: str | None = None
    zone_tag: str | None = None
    lap_length_mm: float | None = Field(default=None, ge=0)
    development_length_mm: float | None = Field(default=None, ge=0)
    splice_type: str | None = None
    coupler_class: str | None = None
    assembly_order: int | None = Field(default=None, ge=1)
    fabrication_tolerance_mm: float | None = Field(default=None, ge=0)
    placement_tolerance_mm: float | None = Field(default=None, ge=0)
    code_profile_id: str | None = None
    strand_count: int | None = Field(default=None, ge=1)
    duct_profile: str | None = None
    override_approved: bool = False
    # Plan 03 — Terrain, Geotechnical & Foundation fields
    crs: str | None = None
    vertical_datum: str | None = None
    elevation_grid: list[list[float]] | None = None
    grid_spacing_m: float | None = Field(default=None, gt=0)
    groundwater_elev_m: float | None = None
    stratum_soil_type: str | None = None
    embedment_m: float | None = Field(default=None, ge=0)
    cut_volume_m3: float | None = Field(default=None, ge=0)
    fill_volume_m3: float | None = Field(default=None, ge=0)
    top_width_mm: float | None = Field(default=None, gt=0)
    top_height_mm: float | None = Field(default=None, gt=0)
    stem_thickness_mm: float | None = Field(default=None, gt=0)
    terrain_anchored: bool = False
    # Plan 04 — Primary Structural Frame & Connections fields
    section_shape: str | None = None
    start_pt_m: tuple[float, float, float] | None = None
    end_pt_m: tuple[float, float, float] | None = None
    start_depth_mm: float | None = Field(default=None, gt=0)
    end_depth_mm: float | None = Field(default=None, gt=0)
    flange_width_mm: float | None = Field(default=None, gt=0)
    web_thickness_mm: float | None = Field(default=None, gt=0)
    flange_thickness_mm: float | None = Field(default=None, gt=0)
    leg_width_mm: float | None = Field(default=None, gt=0)
    lip_mm: float | None = Field(default=None, ge=0)
    wall_thickness_mm: float | None = Field(default=None, gt=0)
    bolt_count: int | None = Field(default=None, ge=0)
    weld_leg_mm: float | None = Field(default=None, ge=0)
    end_release_i: Literal["fixed", "pinned", "moment_released"] | None = None
    end_release_j: Literal["fixed", "pinned", "moment_released"] | None = None
    support_restraint: Literal["none", "fixed", "pinned", "roller"] | None = None
    analytical_node_i: int | None = None
    analytical_node_j: int | None = None
    load_udl_kn_m: float | None = None
    shell_grid: list[list[tuple[float, float, float]]] | None = None
    mesh_indices: list[tuple[int, int, int]] | None = None
    # Plan 05 — Architecture, Envelope & Building Systems fields
    wall_layers: list[dict[str, Any]] | None = None
    hosted_openings: list[dict[str, Any]] | None = None
    sill_height_m: float | None = Field(default=None, ge=0)
    opening_width_m: float | None = Field(default=None, gt=0)
    opening_height_m: float | None = Field(default=None, gt=0)
    wall_offset_m: float | None = Field(default=None, ge=0)
    net_area_m2: float | None = Field(default=None, ge=0)
    room_name: str | None = None
    room_zone: str | None = None
    floor_index: int | None = None
    mullion_spacing_m: float | None = Field(default=None, gt=0)
    transom_spacing_m: float | None = Field(default=None, gt=0)
    clearance_envelope_m: tuple[float, float, float] | None = None
    pit_depth_m: float | None = Field(default=None, ge=0)
    headroom_m: float | None = Field(default=None, ge=0)
    roof_pitch_deg: float | None = Field(default=None, ge=0)
    # Plan 06 — Complete MEPF & Smart Infrastructure fields
    system_id: str | None = None
    service_discipline: Literal["HVAC", "Electrical", "Plumbing", "Fire", "Smart"] | None = None
    ports: list[dict[str, Any]] | None = None
    route_slope_pct: float | None = None
    duct_width_mm: float | None = Field(default=None, gt=0)
    duct_height_mm: float | None = Field(default=None, gt=0)
    nominal_dia_mm: float | None = Field(default=None, gt=0)
    insulation_mm: float | None = Field(default=None, ge=0)
    flow_rate: float | None = Field(default=None, ge=0)
    flow_rate_unit: str | None = None
    velocity_ms: float | None = Field(default=None, ge=0)
    pressure_drop_pa_m: float | None = Field(default=None, ge=0)
    voltage_v: float | None = Field(default=None, ge=0)
    current_a: float | None = Field(default=None, ge=0)
    voltage_drop_pct: float | None = Field(default=None, ge=0)
    maintenance_clearance_m: tuple[float, float, float] | None = None
    # Plan 07 — Bridges, Roads, Railways, Tunnels & Aviation fields
    chainage_start_m: float | None = None
    chainage_end_m: float | None = None
    station_m: float | None = None
    superelevation_pct: float | None = None
    grade_pct: float | None = None
    curve_radius_m: float | None = None
    tunnel_outer_diameter_m: float | None = None
    lining_thickness_m: float | None = None
    track_gauge_m: float | None = None
    vertical_clearance_m: float | None = None
    layer_thicknesses_m: list[float] | None = None
    # Plan 08 — Hydraulic, Marine, Industrial & Energy fields
    crest_elevation_m: float | None = None
    water_level_m: float | None = None
    hydraulic_head_m: float | None = None
    discharge_m3_s: float | None = None
    crest_width_m: float | None = None
    upstream_slope_hv: float | None = None
    downstream_slope_hv: float | None = None
    armor_unit_type: str | None = None
    tank_diameter_m: float | None = None
    shell_thickness_m: float | None = None
    tower_height_m: float | None = None
    top_diameter_m: float | None = None
    base_diameter_m: float | None = None
    crane_capacity_kn: float | None = None
    rated_mw: float | None = None
    # High-Detail CAD & Closed-Form Engineering Precision fields
    root_radius_mm: float | None = Field(default=None, ge=0)
    toe_radius_mm: float | None = Field(default=None, ge=0)
    flange_taper_deg: float | None = Field(default=None, ge=0, le=30)
    filleted: bool | None = None
    vent_hole_dia_mm: float | None = Field(default=None, gt=0)
    snipe_mm: float | None = Field(default=None, ge=0)
    rbs_cut_depth_mm: float | None = Field(default=None, ge=0)
    thread_length_mm: float | None = Field(default=None, gt=0)
    mandrel_factor: float | None = Field(default=None, gt=0)
    stiffener_spacing_mm: float | None = Field(default=None, gt=0)
    opening_pitch_mm: float | None = Field(default=None, gt=0)
    web_hole_dia_mm: float | None = Field(default=None, gt=0)
    elbow_radius_mm: float | None = Field(default=None, gt=0)
    flange_count: int | None = Field(default=None, ge=0)
    freeform_recipe: FreeformRecipeSpec | None = None
    dimension_source: DimensionSourceLiteral = "standard_catalog"
    modified_from_variant: str | None = None
    custom_note: str | None = None


class UniversalMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    material_id: str = "steel-carbon-10.9"
    family: MaterialFamilyLiteral = "steel"
    grade: str = "Class 10.9"
    standard: str = "ISO 898-1"
    density_kg_m3: float = Field(default=STEEL_DENSITY_KG_M3, gt=0)
    finish: str = "Hot-dip galvanized"


class UniversalPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    local_axes: dict[str, tuple[float, float, float]] = Field(
        default_factory=lambda: {
            "x": (1.0, 0.0, 0.0),
            "y": (0.0, 1.0, 0.0),
            "z": (0.0, 0.0, 1.0),
        }
    )
    snap_points: list[SnapPointSpec] = Field(default_factory=list)


class UniversalConnections(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    attachment_points: list[str] = Field(default_factory=list)
    host_component_id: str | None = None
    compatible_interfaces: list[str] = Field(default_factory=list)
    constraints: list[ConnectionConstraintSpec] = Field(default_factory=list)


class UniversalEngineering(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    yield_strength_mpa: float | None = Field(default=None, ge=0)
    tensile_strength_mpa: float | None = Field(default=None, ge=0)
    proof_load_kn: float | None = Field(default=None, ge=0)
    shear_capacity_kn: float | None = Field(default=None, ge=0)
    standards: list[str] = Field(default_factory=list)
    source_type: DimensionSourceLiteral = "standard_catalog"
    evidence: str = "Standard fastener dimension & mechanical property table"
    engineering_status: str = "catalog_standard_unverified_project"
    override_approved: bool = False
    conflict_reason: str | None = None
    missing_evidence: list[str] = Field(default_factory=list)


class UniversalQuantities(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    count: int = Field(default=1, ge=1)
    length_m: float = Field(default=0.0, ge=0)
    area_m2: float = Field(default=0.0, ge=0)
    volume_m3: float = Field(default=0.0, ge=0)
    surface_area_m2: float | None = Field(default=None, ge=0)
    mass_kg: float = Field(default=0.0, ge=0)
    unit: str = "nos"
    included: bool = True


class UniversalBim(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ifc_entity: str = "IfcMechanicalFastener"
    ifc_predefined_type: str | None = "BOLT"
    properties: dict[str, Any] = Field(default_factory=dict)
    requested_lod: int = Field(default=400, ge=100, le=500)
    achieved_lod: int = Field(default=200, ge=100, le=500)
    uniformat_code: str | None = "B1010.10"
    uniclass_code: str | None = "Pr_20_29"
    # Plan 09 — BIMForum LOD 2025 & Reality Capture fields
    render_resolution: Literal["simplified", "standard", "detailed"] = "detailed"
    lod_tbd_requirement: str | None = None
    lod_tbd_source: str | None = None
    verified_accuracy_mm: float | None = Field(default=None, ge=0)
    measurement_source: str | None = None


class UniversalVisualization(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    appearance: dict[str, Any] = Field(
        default_factory=lambda: {
            "color": "#475569",
            "roughness": 0.30,
            "metalness": 0.85,
            "finish": "Metallic fastener",
        }
    )
    simplified_proxy: dict[str, Any] = Field(default_factory=dict)
    xray_layer: dict[str, str] = Field(
        default_factory=lambda: {
            "structural_tier": "internal_structural_detail",
            "layer_group": "Internal Structural Detail",
        }
    )
    detail_zoom_threshold_m: float = Field(default=20.0, gt=0)


class UniversalConstruction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    installation_stage: str = "erection_bolting"
    assembly_id: str | None = None
    assembly_role: str | None = None
    parent_id: str | None = None
    # Plan 09 — 4D Construction Sequencing fields
    is_temporary: bool = False
    install_day: int | None = Field(default=None, ge=0)
    duration_days: int | None = Field(default=None, ge=1)
    removal_day: int | None = Field(default=None, ge=0)
    predecessor_ids: list[str] = Field(default_factory=list)


class UniversalComponentProperties(BaseModel):
    """Canonical 10-aspect component specification embedded in EditableModelComponent.universal."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    identity: UniversalIdentity
    geometry: UniversalGeometryMeta
    material: UniversalMaterial = Field(default_factory=UniversalMaterial)
    placement: UniversalPlacement = Field(default_factory=UniversalPlacement)
    connections: UniversalConnections = Field(default_factory=UniversalConnections)
    engineering: UniversalEngineering = Field(default_factory=UniversalEngineering)
    quantities: UniversalQuantities = Field(default_factory=UniversalQuantities)
    cad: dict[str, Any] | None = None
    bim: UniversalBim = Field(default_factory=UniversalBim)
    visualization: UniversalVisualization = Field(default_factory=UniversalVisualization)
    construction: UniversalConstruction = Field(default_factory=UniversalConstruction)


def resolve_effective_profile(
    raw_profile: str,
    catalog_id: str | None = None,
    variant_id: str | None = None,
) -> str:
    """Resolve exact canonical geometric profile across multi-variant catalog entries."""
    prof = (raw_profile or "").strip().lower()
    cid = (catalog_id or "").lower()
    vid = (variant_id or "").upper()

    if prof in (
        "freeform_loft",
        "freeform_revolve",
        "freeform_sweep",
        "freeform_shell",
        "freeform_boolean",
    ):
        return prof

    # Freeform variant-level profile overrides on registered existing catalog items
    if "FREEFORM-LOFT" in vid or vid.endswith("-LOFT"):
        return "freeform_loft"
    if "FREEFORM-REVOLVE" in vid or vid.endswith("-REVOLVE"):
        return "freeform_revolve"
    if "FREEFORM-SWEEP" in vid or vid.endswith("-SWEEP"):
        return "freeform_sweep"
    if "FREEFORM-SHELL" in vid:
        return "freeform_shell"
    if "FREEFORM-BOOLEAN" in vid or vid.endswith("-BOOLEAN"):
        return "freeform_boolean"

    # Variant-specific overrides when item shares a multi-variant base profile
    if cid == "str_steel_open_section":
        if vid.startswith("ISA"):
            return "l_angle"
        if vid.startswith("ISHT") or vid.startswith("WT"):
            return "t_section"
        if prof == "c_channel":
            return "c_channel"
    if cid == "str_steel_hollow_section":
        if vid.startswith("SHS"):
            return "shs_tube"
        if vid.startswith("CHS"):
            return "chs_tube"
        if vid.startswith("RHS"):
            return "rhs_tube"
    if cid == "str_steel_peb_tapered":
        if "PLATE-GIRDER" in vid:
            return "plate_girder"
        if "CELLULAR" in vid or "CASTELLATED" in vid:
            return "castellated_beam"
    if cid == "str_steel_purlin_spaceframe":
        if vid.startswith("Z-PURLIN"):
            return "z_purlin"
        if vid.startswith("MERO"):
            return "mero_node"
    if cid == "str_rcc_slab":
        if "WAFFLE" in vid:
            return "waffle_slab"
        if "PC-HC" in vid or "HOLLOW" in vid:
            return "hollow_core_slab"
    if cid == "str_longspan_dome_shell" and "DOME" in vid:
        return "dome_shell"
    if cid == "str_longspan_tensile_roof" and "CABLE" in vid:
        return "cable_stay"
    if cid == "geo.deep.pile" and "HELICAL" in vid:
        return "helical_pile"
    if cid == "det.cover.chair_spacer" and vid.startswith("BLOCK"):
        return "cover_block"
    if cid == "det.rebar.bent_l_u":
        if vid.startswith("U"):
            return "u_bar"
        if "CRANK" in vid or vid.startswith("CR"):
            return "cranked_bar"
    if cid in ("det.rebar.u_hairpin", "det.rebar.crosstie_seismic"):
        return "u_bar"
    if cid == "det.rebar.cranked_shear":
        return "cranked_bar"
    if cid == "det.rebar.double_stirrup":
        return "stirrup"
    if cid == "det.rebar.dowels_starter":
        return "l_bar"
    if cid == "tw.formwork.mivan_wall_panel":
        return "formwork_panel"
    if cid == "tw.scaffold.cuplock_bay":
        return "scaffolding_bay"
    if cid == "tw.plant.tower_crane_shoring":
        if "SHORE" in vid:
            return "trench_shoring"
        if "BATCH" in vid:
            return "batching_plant"
        return "tower_crane"
    if cid == "tr.bridge.cable_stay_pylon":
        if "PYLON" in vid:
            return "transport_cable_stay"
        return "cable_stay"
    if cid == "tr.bridge.expansion_barrier" and "EXP" in vid:
        return "expansion_joint"
    if cid == "tr.bridge.pier_hammerhead" and "POT-BRG" in vid:
        return "bridge_bearing"
    if cid == "tr.aviation.apron_helipad":
        return "aviation_apron_slab"
    if cid == "tr.rail.station_turnout" and vid == "PLAT-METRO-140M":
        return "rail_station_platform"
    if cid == "tr.tunnel.cut_and_cover_box":
        return "tunnel_cut_cover_box"
    if cid == "si.hyd.spillway_gate" and vid == "STILL-BASIN-III":
        return "hyd_stilling_basin"
    if cid == "emg.shelter.blast_wall":
        return "blast_shield_wall"
    return prof


ISO_COARSE_PITCH_MM: dict[float, float] = {
    4.0: 0.7,
    5.0: 0.8,
    6.0: 1.0,
    14.0: 2.0,
    18.0: 2.5,
    22.0: 2.5,
    **{spec.nominal_dia_mm: spec.pitch_mm for spec in ISO_METRIC_BOLTS.values()},
}


def resolve_thread_pitch_mm(diameter_mm: float, pitch_mm: float | None = None) -> float:
    """Resolve ISO 261 coarse thread pitch (mm) when not explicitly given."""
    if pitch_mm is not None and pitch_mm > 0:
        return float(pitch_mm)
    nearest_d = min(ISO_COARSE_PITCH_MM.keys(), key=lambda d: abs(d - diameter_mm))
    if abs(nearest_d - diameter_mm) <= 1.2:
        return ISO_COARSE_PITCH_MM[nearest_d]
    return max(0.5, round(0.125 * diameter_mm, 2))


def compute_fastener_stress_metrics(geom: UniversalGeometryMeta) -> dict[str, float]:
    """Compute ISO 898-1 tensile stress area As, core diameter d3, and under-head bearing area."""
    d_mm = float(geom.diameter_mm or 16.0)
    p_mm = resolve_thread_pitch_mm(d_mm, geom.thread_pitch_mm)
    iso = iso_bolt_geometry(d_mm, p_mm)
    d3_mm = max(1.0, iso["d3_mm"])
    as_mm2 = iso["tensile_stress_area_mm2"]
    s_mm = float(geom.head_width_mm or d_mm * 1.55)
    ab_mm2 = max(1.0, math.pi * 0.25 * (s_mm**2 - (d_mm * 1.08) ** 2))
    return {
        "pitch_mm": round(p_mm, 3),
        "core_diameter_d3_mm": round(d3_mm, 3),
        "tensile_stress_area_mm2": round(as_mm2, 3),
        "bearing_area_mm2": round(ab_mm2, 2),
    }


def _polyline_length_m(pts: list[tuple[float, float, float]] | None) -> float:
    if not pts or len(pts) < 2:
        return 0.0
    total = 0.0
    for i in range(len(pts) - 1):
        ax, ay, az = pts[i]
        bx, by, bz = pts[i + 1]
        total += math.sqrt((bx - ax) ** 2 + (by - ay) ** 2 + (bz - az) ** 2)
    return total


def _polyline_elbow_arc_length_m(pts: list[tuple[float, float, float]] | None, bend_radius_m: float) -> float:
    """Compute continuous centerline length replacing sharp miter corners with circular radius elbows."""
    if not pts or len(pts) < 2:
        return 0.0
    raw = _polyline_length_m(pts)
    if bend_radius_m <= 1e-4 or len(pts) < 3:
        return raw
    delta = 0.0
    for i in range(1, len(pts) - 1):
        v1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2])
        v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2])
        n1 = math.sqrt(sum(c * c for c in v1))
        n2 = math.sqrt(sum(c * c for c in v2))
        if n1 > 1e-6 and n2 > 1e-6:
            cos_t = max(-0.9999, min(0.9999, sum(a * b for a, b in zip(v1, v2)) / (n1 * n2)))
            theta = math.acos(cos_t)
            if theta > 0.02:
                r_eff = min(bend_radius_m, 0.45 * min(n1, n2) / max(1e-4, math.tan(theta * 0.5)))
                delta += r_eff * theta - 2.0 * r_eff * math.tan(theta * 0.5)
    return max(0.01, raw + delta)


def compute_bar_cut_length_m(geom: UniversalGeometryMeta) -> float:
    """Compute rebar cut length (m) using continuous tangent mandrel bends & selected standard rules."""
    d_m = (geom.diameter_mm or 16.0) / 1000.0
    pts = geom.centerline_m
    profile = (geom.profile or "").lower()
    if profile == "spiral" and (not pts or len(pts) < 2):
        dc_m = max(0.05, ((geom.outer_diameter_mm or geom.width_mm or 450.0) / 1000.0) - d_m)
        pitch_m = max(0.02, (geom.pitch_y_mm or geom.spacing_mm or 150.0) / 1000.0)
        h_m = max(0.1, (geom.length_mm or geom.height_mm or 3000.0) / 1000.0)
        n_turns = h_m / pitch_m
        return round(n_turns * math.sqrt((math.pi * dc_m) ** 2 + pitch_m**2) + 2.0 * math.pi * dc_m, 4)

    if not pts or len(pts) < 2:
        base_len = (geom.length_mm or 1000.0) / 1000.0
        hook_ext = (geom.hook_length_mm or 0.0) / 1000.0
        return max(0.05, round(base_len + hook_ext, 4))

    leg_sum = _polyline_length_m(pts)
    if profile == "spiral":
        return max(0.05, round(leg_sum, 4))

    if geom.code_profile_id and geom.mandrel_factor is None and geom.bend_radius_mm is None:
        from app.services.design.rebar_bend_geometry import analyze_bar_bends

        bend_res = analyze_bar_bends(
            pts,
            float(geom.diameter_mm or 16.0),
            code_profile_id=geom.code_profile_id,
            is_stirrup_or_tie=(profile == "stirrup"),
            shape_code=geom.shape_code or "00",
            hook_extension_extra_mm=float(geom.hook_length_mm or 0.0),
        )
        # Note: geometric centerline already includes full L-bar/stirrup tails unless hook_length_mm was extra
        return max(0.05, round(bend_res.standard_cut_length_mm / 1000.0, 4))

    if geom.mandrel_factor is not None or geom.bend_radius_mm is not None:
        r_mandrel = (
            float(geom.bend_radius_mm) / 1000.0 - 0.5 * d_m
            if geom.bend_radius_mm is not None
            else float(geom.mandrel_factor or 2.0) * d_m
        )
        adj_m = 0.0
        for i in range(1, len(pts) - 1):
            v1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2])
            v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2])
            n1 = math.sqrt(sum(c * c for c in v1))
            n2 = math.sqrt(sum(c * c for c in v2))
            if n1 > 1e-6 and n2 > 1e-6:
                cos_turn = max(-0.9999, min(0.9999, sum(a * b for a, b in zip(v1, v2)) / (n1 * n2)))
                theta = math.acos(cos_turn)
                if theta > 0.02:
                    rc = max(1.5 * d_m, r_mandrel + 0.5 * d_m)
                    adj_m += rc * theta - 2.0 * rc * math.tan(theta * 0.5)
        hook_add_m = (geom.hook_length_mm or 0.0) / 1000.0
        return max(0.05, round(leg_sum + adj_m + hook_add_m, 4))

    # Continuous IS 2502 / BS 8666 bend allowance calibrated cleanly to 1.0d@90deg, 0.5d@45deg, 2.0d@135deg
    deduction_m = 0.0
    for i in range(1, len(pts) - 1):
        v1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2])
        v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2])
        n1 = math.sqrt(sum(c * c for c in v1))
        n2 = math.sqrt(sum(c * c for c in v2))
        if n1 > 1e-6 and n2 > 1e-6:
            cos_turn = max(-1.0, min(1.0, sum(a * b for a, b in zip(v1, v2)) / (n1 * n2)))
            turn_deg = math.degrees(math.acos(cos_turn))
            if turn_deg >= 115.0:
                deduction_m += (turn_deg / 135.0) * 2.0 * d_m
            elif turn_deg >= 65.0:
                deduction_m += (turn_deg / 90.0) * 1.0 * d_m
            elif turn_deg >= 20.0:
                deduction_m += (turn_deg / 45.0) * 0.5 * d_m
    hook_add_m = (geom.hook_length_mm or 0.0) / 1000.0
    return max(0.05, round(leg_sum - deduction_m + hook_add_m, 4))


def compute_structural_section_properties(geom: UniversalGeometryMeta) -> dict[str, float]:
    """Compute cross-sectional (A_m2, Iy_m4, Iz_m4, J_m4, Zy_m3, Zz_m3) in SI (m)."""
    profile = (geom.profile or "").lower()
    shape = (geom.section_shape or profile).lower()

    if geom.start_depth_mm and geom.end_depth_mm:
        d_m = ((geom.start_depth_mm + geom.end_depth_mm) * 0.5) / 1000.0
    elif geom.height_mm:
        d_m = geom.height_mm / 1000.0
    elif geom.diameter_mm:
        d_m = geom.diameter_mm / 1000.0
    else:
        d_m = 0.4

    bf_m = (geom.flange_width_mm or geom.width_mm or 200.0) / 1000.0
    tw_m = (geom.web_thickness_mm or geom.wall_thickness_mm or geom.thickness_mm or max(6.0, d_m * 30.0)) / 1000.0
    tf_m = (geom.flange_thickness_mm or geom.thickness_mm or max(10.0, d_m * 45.0)) / 1000.0
    tw_m = min(tw_m, bf_m * 0.45)
    tf_m = min(tf_m, d_m * 0.40)

    extra: dict[str, float] = {}
    zpy_m3 = 0.0
    zpz_m3 = 0.0

    if any(k in shape for k in ("i_section", "h_section", "tapered_peb", "plate_girder", "castellated")):
        hw = max(0.02, d_m - 2.0 * tf_m)
        r1 = (geom.root_radius_mm / 1000.0) if geom.root_radius_mm is not None else 0.0
        a_fillet = 4.0 * (1.0 - math.pi * 0.25) * (r1**2) if r1 > 0 else 0.0
        # Each root is a square minus a quadrant. Include its own centroidal inertia.
        k = (5 / 6 - math.pi / 4) / (1 - math.pi / 4)
        i_roots = 4 * r1**4 * (1 - 5 * math.pi / 16 - (1 - math.pi / 4) * k**2)
        y_fillet = 0.5 * hw - k * r1
        x_fillet = 0.5 * tw_m + k * r1
        A = 2.0 * bf_m * tf_m + hw * tw_m + a_fillet
        Iy = max(1e-7, (bf_m * d_m**3 - (bf_m - tw_m) * hw**3) / 12.0 + i_roots + a_fillet * (y_fillet**2))
        Iz = max(1e-7, (2.0 * tf_m * bf_m**3 + hw * tw_m**3) / 12.0 + i_roots + a_fillet * (x_fillet**2))
        alpha_j = 1.0 + 0.3 * (r1 / max(0.005, tf_m)) if r1 > 0 else 1.0
        J = max(1e-8, ((2.0 * bf_m * tf_m**3 + hw * tw_m**3) / 3.0) * alpha_j)
        zpy_m3 = bf_m * tf_m * (d_m - tf_m) + 0.25 * tw_m * (hw**2)
        zpz_m3 = 0.5 * tf_m * (bf_m**2) + 0.25 * hw * (tw_m**2)
        if "castellated" in shape:
            hole_d = min(hw * 0.85, (geom.web_hole_dia_mm or d_m * 600.0) / 1000.0)
            extra["A_net_m2"] = round(max(1e-4, A - hole_d * tw_m), 7)
            extra["Iy_net_m4"] = round(max(1e-7, Iy - (tw_m * hole_d**3) / 12.0), 9)
    elif "z_purlin" in shape:
        t = tw_m
        lip = max(0.01, (geom.lip_mm or 20.0) / 1000.0)
        hw = max(0.02, d_m - 2.0 * t)
        fl = max(0.02, bf_m - t)
        A = (hw + 2.0 * fl + 2.0 * lip) * t
        Iy = max(1e-7, (t * hw**3) / 12.0 + 2.0 * fl * t * ((d_m - t) * 0.5) ** 2 + 2.0 * (t * lip**3 / 12.0 + lip * t * ((d_m - lip) * 0.5) ** 2))
        Iz = max(1e-8, 2.0 * ((t * fl**3) / 12.0 + fl * t * ((fl + t) * 0.5) ** 2) + 2.0 * lip * t * ((fl + t * 0.5) ** 2))
        Iyz = 2.0 * (fl * t * ((fl + t) * 0.5) * ((d_m - t) * 0.5) + lip * t * (fl + t * 0.5) * ((d_m - lip) * 0.5))
        J = max(1e-8, A * (t**2) / 3.0)
        alpha_rad = 0.5 * math.atan2(2.0 * Iyz, Iz - Iy)
        extra["Iyz_m4"] = round(Iyz, 9)
        extra["principal_angle_deg"] = round(math.degrees(alpha_rad), 3)
        zpy_m3 = A * d_m * 0.34
        zpz_m3 = A * bf_m * 0.25
    elif "c_channel" in shape or "purlin" in shape:
        t = tw_m
        r1 = (geom.root_radius_mm / 1000.0) if geom.root_radius_mm is not None else 0.0
        a_fillet = 2.0 * (1.0 - math.pi * 0.25) * (r1**2) if r1 > 0 else 0.0
        hw = max(0.02, d_m - 2.0 * t)
        A = 2.0 * bf_m * t + hw * t + a_fillet
        Iy = max(1e-7, (bf_m * d_m**3 - (bf_m - t) * hw**3) / 12.0)
        x_bar = ((hw * t * (t * 0.5)) + 2.0 * (bf_m * t * (bf_m * 0.5))) / max(1e-7, A)
        Iz = max(1e-8, 2.0 * ((t * bf_m**3) / 12.0 + bf_m * t * ((bf_m * 0.5 - x_bar) ** 2)) + ((hw * t**3) / 12.0 + hw * t * ((x_bar - t * 0.5) ** 2)))
        J = max(1e-8, (2.0 * bf_m + hw) * (t**3) / 3.0)
        zpy_m3 = bf_m * t * (d_m - t) + 0.25 * t * (hw**2)
        zpz_m3 = t * (bf_m**2) * 0.45
    elif "l_angle" in shape:
        leg_b = (geom.leg_width_mm or geom.width_mm or 100.0) / 1000.0
        leg_a = (geom.height_mm or geom.width_mm or 100.0) / 1000.0
        t = min(tw_m, leg_a * 0.45, leg_b * 0.45)
        r1 = (geom.root_radius_mm / 1000.0) if geom.root_radius_mm is not None else 0.0
        a_fillet = (1.0 - math.pi * 0.25) * (r1**2) if r1 > 0 else 0.0
        A = (leg_a + leg_b - t) * t + a_fillet
        y_c = ((t * leg_a * 0.5 * leg_a) + (leg_b - t) * t * (t * 0.5)) / max(1e-7, (leg_a + leg_b - t) * t)
        x_c = ((t * leg_a * (t * 0.5)) + (leg_b - t) * t * (t + 0.5 * (leg_b - t))) / max(1e-7, (leg_a + leg_b - t) * t)
        Iy = max(1e-8, (t * leg_a**3) / 12.0 + t * leg_a * (0.5 * leg_a - y_c) ** 2 + ((leg_b - t) * t**3) / 12.0 + (leg_b - t) * t * (y_c - 0.5 * t) ** 2)
        Iz = max(1e-8, (leg_a * t**3) / 12.0 + t * leg_a * (x_c - 0.5 * t) ** 2 + (t * (leg_b - t) ** 3) / 12.0 + (leg_b - t) * t * (t + 0.5 * (leg_b - t) - x_c) ** 2)
        Iyz = t * leg_a * (0.5 * t - x_c) * (0.5 * leg_a - y_c) + (leg_b - t) * t * (t + 0.5 * (leg_b - t) - x_c) * (0.5 * t - y_c)
        alpha_rad = 0.5 * math.atan2(-2.0 * Iyz, Iy - Iz)
        iu = 0.5 * (Iy + Iz) + math.sqrt(((Iy - Iz) * 0.5) ** 2 + Iyz**2)
        iv = max(1e-9, 0.5 * (Iy + Iz) - math.sqrt(((Iy - Iz) * 0.5) ** 2 + Iyz**2))
        J = max(1e-9, (leg_a + leg_b - t) * (t**3) / 3.0)
        zpy_m3 = Iy / max(0.01, max(y_c, leg_a - y_c)) * 1.15
        zpz_m3 = Iz / max(0.01, max(x_c, leg_b - x_c)) * 1.15
        extra["Iu_m4"] = round(iu, 9)
        extra["Iv_m4"] = round(iv, 9)
        extra["Iyz_m4"] = round(Iyz, 9)
        extra["principal_angle_deg"] = round(math.degrees(alpha_rad), 3)
    elif "t_section" in shape:
        hw = max(0.02, d_m - tf_m)
        a_f = bf_m * tf_m
        a_w = hw * tw_m
        A = a_f + a_w
        y_c = (a_f * (d_m - 0.5 * tf_m) + a_w * (0.5 * hw)) / max(1e-7, A)
        Iy = max(1e-7, (bf_m * tf_m**3) / 12.0 + a_f * (d_m - 0.5 * tf_m - y_c) ** 2 + (tw_m * hw**3) / 12.0 + a_w * (y_c - 0.5 * hw) ** 2)
        Iz = max(1e-7, (tf_m * bf_m**3 + hw * tw_m**3) / 12.0)
        J = max(1e-8, (bf_m * tf_m**3 + hw * tw_m**3) / 3.0)
        zpy_m3 = Iy / max(0.01, max(y_c, d_m - y_c)) * 1.18
        zpz_m3 = 0.25 * tf_m * (bf_m**2) + 0.25 * hw * (tw_m**2)
    elif "shs" in shape or "rhs" in shape:
        b = (geom.width_mm or 150.0) / 1000.0
        h = (geom.height_mm or geom.width_mm or 150.0) / 1000.0
        t = min((geom.wall_thickness_mm or geom.thickness_mm or 6.0) / 1000.0, b * 0.4, h * 0.4)
        # EN 10210 / EN 10219 outer corner radius ~ 2.0*t, inner = 1.0*t
        ro_c = geom.root_radius_mm / 1000 if geom.root_radius_mm is not None else min(2.0 * t, b * 0.25, h * 0.25)
        ri_c = max(0.0, ro_c - t)
        corner_ded = 4.0 * (1.0 - math.pi * 0.25) * (ro_c**2 - ri_c**2)
        bi = max(0.01, b - 2.0 * t)
        hi = max(0.01, h - 2.0 * t)
        A = max(1e-5, (b * h - bi * hi) - corner_ded)
        def corners(depth, r):
            # Integrate the four removed square-minus-quadrant corners about the section axis.
            return 4 * ((depth / 2)**2 * (1 - math.pi/4) * r**2
                        - depth * (5/6 - math.pi/4) * r**3 + (1 - 5*math.pi/16) * r**4)

        Iy = (b * h**3 - bi * hi**3) / 12 - corners(h, ro_c) + corners(hi, ri_c)
        Iz = (h * b**3 - hi * bi**3) / 12 - corners(b, ro_c) + corners(bi, ri_c)
        rc_m = 0.5 * (ro_c + ri_c)
        Am = (b - t) * (h - t) - (4.0 - math.pi) * (rc_m**2)
        pm = 2.0 * ((b - t) + (h - t)) - (8.0 - 2.0 * math.pi) * rc_m
        J = max(1e-7, (4.0 * Am**2 * t) / max(0.04, pm))
        zpy_m3 = 0.25 * (b * h**2 - bi * hi**2) * 0.96
        zpz_m3 = 0.25 * (h * b**2 - hi * bi**2) * 0.96
    elif "chs" in shape or "circular" in shape or "cable" in shape:
        od = (geom.outer_diameter_mm or geom.diameter_mm or 168.3) / 1000.0
        ro = od * 0.5
        if "chs" in shape:
            t = min((geom.wall_thickness_mm or geom.thickness_mm or 6.0) / 1000.0, ro * 0.8)
            ri = max(0.0, ro - t)
        else:
            ri = (geom.inner_diameter_mm / 1000.0 * 0.5) if geom.inner_diameter_mm else 0.0
        A = max(1e-5, math.pi * (ro**2 - ri**2))
        Iy = max(1e-8, 0.25 * math.pi * (ro**4 - ri**4))
        Iz = Iy
        J = 2.0 * Iy
        zpy_m3 = (4.0 / 3.0) * (ro**3 - ri**3)
        zpz_m3 = zpy_m3
    elif "transport_deck_span" in shape:
        # Hollow cellular / multi-girder bridge deck effective concrete section
        b = (geom.width_mm or 12000.0) / 1000.0
        h = (geom.height_mm or 1850.0) / 1000.0
        A = max(0.25, 0.42 * b * h)
        Iy = max(1e-4, 0.58 * (b * (h**3)) / 12.0)
        Iz = max(1e-3, 0.55 * (h * (b**3)) / 12.0)
        J = max(1e-4, 0.35 * b * (h**3))
        zpy_m3 = 0.62 * b * h * h * 0.25
        zpz_m3 = 0.55 * h * b * b * 0.25
    else:
        b = (geom.width_mm or 300.0) / 1000.0
        h = (geom.height_mm or geom.thickness_mm or 450.0) / 1000.0
        A = max(1e-4, b * h)
        Iy = max(1e-7, (b * h**3) / 12.0)
        Iz = max(1e-7, (h * b**3) / 12.0)
        a_l, b_s = max(b, h), min(b, h)
        J = max(1e-7, a_l * b_s**3 * (1.0 / 3.0 - 0.21 * (b_s / a_l) * (1.0 - (b_s / a_l) ** 4 / 12.0)))
        zpy_m3 = 0.25 * b * h * h
        zpz_m3 = 0.25 * h * b * b

    half_d = max(0.02, d_m * 0.5)
    half_b = max(0.02, bf_m * 0.5)
    ry_m = math.sqrt(max(1e-9, Iy / max(1e-7, A)))
    rz_m = math.sqrt(max(1e-9, Iz / max(1e-7, A)))
    return {
        "A_m2": round(A, 7),
        "Iy_m4": round(Iy, 9),
        "Iz_m4": round(Iz, 9),
        "J_m4": round(J, 9),
        "Zy_m3": round(Iy / half_d, 7),
        "Zz_m3": round(Iz / half_b, 7),
        "Zpy_m3": round(zpy_m3, 7),
        "Zpz_m3": round(zpz_m3, 7),
        "ry_m": round(ry_m, 5),
        "rz_m": round(rz_m, 5),
        **extra,
    }


def compute_hardware_volume_and_mass(
    geom: UniversalGeometryMeta,
    density_kg_m3: float,
    count: int = 1,
) -> tuple[float, float, float, float]:
    """Return (length_m, area_m2, volume_m3, mass_kg) from physical millimeter dimensions."""
    profile = (geom.profile or "").lower()
    d_m = (geom.diameter_mm or 16.0) / 1000.0
    l_m = (geom.length_mm or 50.0) / 1000.0
    t_m = (geom.thickness_mm or 10.0) / 1000.0
    w_m = (geom.width_mm or 100.0) / 1000.0
    h_m = (geom.height_mm or 100.0) / 1000.0

    vol = 0.0
    area = 0.0
    length = l_m

    if profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "shear_stud", "screw", "machine_screw", "socket_screw", "anchor", "nail", "rivet"):
        p_mm = resolve_thread_pitch_mm(geom.diameter_mm or 16.0, geom.thread_pitch_mm)
        d_root_m = max(0.001, (geom.diameter_mm or 16.0) - 0.9382 * p_mm) / 1000.0
        l_thread_m = min(l_m, (geom.thread_length_mm / 1000.0) if geom.thread_length_mm else l_m * 0.65)
        l_grip_m = max(0.0, l_m - l_thread_m)
        shank_vol = math.pi * ((d_m * 0.5) ** 2 * l_grip_m + (d_root_m * 0.5) ** 2 * l_thread_m)
        hw_m = (geom.head_width_mm or (geom.diameter_mm or 16.0) * 1.55) / 1000.0
        hh_m = (geom.head_height_mm or (geom.diameter_mm or 16.0) * 0.65) / 1000.0
        if profile in ("socket_screw", "shear_stud", "rivet"):
            head_vol = math.pi * (hw_m * 0.5) ** 2 * hh_m
            if profile == "socket_screw":
                # Deduct hexagonal socket bore (~50% of head width across flats, 55% depth)
                head_vol *= 0.86
        elif profile == "screw" and (geom.head_type or "").lower() in ("countersunk", "bugle"):
            # Countersunk frustum cone head
            r_top = hw_m * 0.5
            r_bot = d_m * 0.5
            head_vol = (math.pi * hh_m / 3.0) * (r_top**2 + r_top * r_bot + r_bot**2)
        else:
            # Regular hexagon prism minus ~4.5% 30-degree washer-face corner chamfer
            head_vol = (math.sqrt(3.0) / 2.0) * hw_m * hw_m * hh_m * 0.955
        vol = shank_vol + head_vol
        area = math.pi * d_m * l_m + 2.0 * (math.sqrt(3.0) / 2.0) * hw_m * hw_m
    elif profile in ("threaded_rod",):
        p_mm = resolve_thread_pitch_mm(geom.diameter_mm or 16.0, geom.thread_pitch_mm)
        d_eff_m = max(0.001, (geom.diameter_mm or 16.0) - 0.9382 * p_mm) / 1000.0
        vol = math.pi * (d_eff_m * 0.5) ** 2 * l_m
        area = math.pi * d_m * l_m
    elif profile in ("hex_nut", "lock_nut", "channel_nut", "nut"):
        hw_m = (geom.head_width_mm or (geom.diameter_mm or 16.0) * 1.55) / 1000.0
        mh_m = (geom.nut_height_mm or (geom.diameter_mm or 16.0) * 0.85) / 1000.0
        r_bore = d_m * 0.5
        hex_area = (math.sqrt(3.0) / 2.0) * hw_m * hw_m
        bore_area = math.pi * r_bore * r_bore
        vol = max(1e-8, (hex_area * 0.945 - bore_area) * mh_m)
        area = 2.0 * max(1e-6, hex_area - bore_area)
        length = mh_m
    elif profile in ("washer", "flat_washer", "lock_washer", "sealing_washer", "gasket", "seal"):
        od_m = (geom.outer_diameter_mm or (geom.diameter_mm or 16.0) * 1.95) / 1000.0
        id_m = (geom.inner_diameter_mm if geom.inner_diameter_mm is not None else (geom.diameter_mm or 16.0) * 1.05) / 1000.0
        thk_m = (geom.thickness_mm or 3.0) / 1000.0
        ring_area = max(1e-7, math.pi * ((od_m * 0.5) ** 2 - (id_m * 0.5) ** 2))
        if profile == "lock_washer":
            d_mean = 0.5 * (od_m + id_m)
            coil_fac = math.sqrt((math.pi * d_mean) ** 2 + thk_m**2) / max(1e-5, math.pi * d_mean)
            vol = ring_area * thk_m * 0.94 * coil_fac
        else:
            vol = ring_area * thk_m
        area = 2.0 * ring_area
        length = thk_m
    elif profile in ("steel_plate", "plate", "gusset_plate", "shim_pack"):
        plate_area = w_m * h_m
        hole_area = 0.0
        if geom.hole_dia_mm and geom.hole_rows and geom.hole_cols:
            hd_m = geom.hole_dia_mm / 1000.0
            hole_area = geom.hole_rows * geom.hole_cols * math.pi * (hd_m * 0.5) ** 2
        if geom.vent_hole_dia_mm:
            vd_m = geom.vent_hole_dia_mm / 1000.0
            hole_area += math.pi * (vd_m * 0.5) ** 2
        net_area = max(plate_area * 0.2, plate_area - hole_area)
        vol = net_area * t_m
        area = 2.0 * net_area
        length = max(w_m, h_m)
    elif profile in ("unistrut_channel", "channel", "clamp"):
        thk_m = (geom.thickness_mm or 2.5) / 1000.0
        lip_m = 0.008 if profile == "unistrut_channel" else 0.0
        perim = max(0.02, w_m + 2.0 * h_m + 2.0 * lip_m)
        slot_factor = 0.88 if profile == "unistrut_channel" else 1.0
        vol = perim * thk_m * l_m * slot_factor
        area = perim * l_m
        length = l_m
    elif profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel"):
        cut_len_m = compute_bar_cut_length_m(geom)
        r_bar = d_m * 0.5
        bar_area = math.pi * r_bar * r_bar
        vol = bar_area * cut_len_m
        area = math.pi * d_m * cut_len_m
        length = cut_len_m
    elif profile == "wwf_mesh":
        pitch_x = max(0.05, (geom.pitch_x_mm or geom.spacing_mm or 150.0) / 1000.0)
        pitch_y = max(0.05, (geom.pitch_y_mm or geom.spacing_mm or 150.0) / 1000.0)
        nx = max(2, int(round(w_m / pitch_x)) + 1)
        ny = max(2, int(round(h_m / pitch_y)) + 1)
        total_wire_len = nx * h_m + ny * w_m
        r_bar = d_m * 0.5
        vol = math.pi * r_bar * r_bar * total_wire_len
        area = w_m * h_m
        length = total_wire_len
    elif profile == "pt_tendon":
        tendon_len = _polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m
        n_strands = int(geom.strand_count or 12)
        # Standard 7-wire low-relaxation strand fill factor ~0.785 of nominal circle
        strand_area_m2 = 0.785 * math.pi * (d_m * 0.5) ** 2
        vol = strand_area_m2 * n_strands * tendon_len
        area = math.pi * d_m * tendon_len * n_strands
        length = tendon_len
    elif profile in ("pt_duct", "sleeve_blockout"):
        duct_len = _polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m
        wall_m = max(0.0015, (geom.thickness_mm or 2.0) / 1000.0)
        if geom.width_mm and geom.height_mm:
            perim = 2.0 * ((geom.width_mm / 1000.0) + (geom.height_mm / 1000.0))
        else:
            od_m = (geom.outer_diameter_mm or geom.diameter_mm or 75.0) / 1000.0
            perim = math.pi * od_m
        vol = perim * wall_m * duct_len
        area = perim * duct_len
        length = duct_len
    elif profile in ("coupler", "pt_anchorage", "waterstop", "joint_filler", "precast_embed", "bar_chair", "cover_block"):
        if profile == "coupler":
            od_m = (geom.outer_diameter_mm or (geom.diameter_mm or 20.0) * 1.45) / 1000.0
            vol = max(1e-7, math.pi * ((od_m * 0.5) ** 2 - (d_m * 0.5) ** 2) * l_m)
            area = math.pi * od_m * l_m
            length = l_m
        elif profile in ("waterstop", "joint_filler"):
            ext_len = _polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else max(w_m, l_m)
            vol = max(1e-6, w_m * t_m * ext_len)
            area = ext_len * w_m
            length = ext_len
        else:
            vol = max(1e-6, w_m * h_m * t_m)
            area = 2.0 * (w_m * h_m + w_m * t_m + h_m * t_m)
            length = max(w_m, h_m, l_m)
    elif profile == "sloped_footing":
        a1 = w_m * h_m
        tw_m = (geom.top_width_mm / 1000.0) if geom.top_width_mm else w_m * 0.45
        th_m = (geom.top_height_mm / 1000.0) if geom.top_height_mm else h_m * 0.45
        a2 = tw_m * th_m
        vol = max(1e-5, (t_m / 3.0) * (a1 + a2 + math.sqrt(a1 * a2)))
        area = a1
        length = max(w_m, h_m)
    elif profile == "ring_foundation":
        od_m = (geom.outer_diameter_mm or 6000.0) / 1000.0
        id_m = (geom.inner_diameter_mm or 3600.0) / 1000.0
        ring_a = max(0.05, math.pi * ((od_m * 0.5) ** 2 - (id_m * 0.5) ** 2))
        vol = ring_a * t_m
        area = ring_a
        length = od_m
    elif profile in ("pile", "helical_pile", "micropile", "caisson", "borehole"):
        shaft_vol = max(1e-4, math.pi * (d_m * 0.5) ** 2 * l_m)
        if profile == "helical_pile":
            blade_d = d_m * 2.4
            vol = shaft_vol + 2.0 * math.pi * ((blade_d * 0.5) ** 2 - (d_m * 0.5) ** 2) * 0.016
        elif profile == "caisson" and geom.inner_diameter_mm is not None and geom.outer_diameter_mm is not None:
            ro_c = geom.outer_diameter_mm / 2000.0
            ri_c = min(ro_c * 0.9, geom.inner_diameter_mm / 2000.0)
            vol = max(1e-4, math.pi * (ro_c**2 - ri_c**2) * l_m)
        else:
            vol = shaft_vol
        area = math.pi * d_m * l_m
        length = l_m
    elif profile == "sheet_pile_wall":
        # Corrugated Z/U sheet pile steel area (~1.35x flat run due to web incline)
        wall_t = (geom.wall_thickness_mm or 12.5) / 1000.0
        run_len = max(0.5, l_m)
        wall_h = max(0.5, h_m)
        vol = max(1e-4, 1.38 * wall_t * run_len * wall_h)
        area = 1.38 * run_len * wall_h
        length = run_len
    elif profile in ("terrain_surface", "soil_stratum", "excavation_cut", "water_table"):
        if geom.cut_volume_m3 is not None and geom.cut_volume_m3 > 0:
            vol = geom.cut_volume_m3
        elif geom.fill_volume_m3 is not None and geom.fill_volume_m3 > 0:
            vol = geom.fill_volume_m3
        else:
            vol = max(1e-4, w_m * h_m * t_m)
        area = max(0.01, w_m * h_m)
        length = max(w_m, h_m)
    elif profile in (
        "i_section",
        "h_section",
        "c_channel",
        "l_angle",
        "t_section",
        "z_purlin",
        "shs_tube",
        "rhs_tube",
        "chs_tube",
        "tapered_peb",
        "plate_girder",
        "castellated_beam",
        "rcc_column",
        "rcc_beam",
        "glulam_member",
        "cable_stay",
    ):
        mem_len = (
            math.sqrt(sum((b - a) ** 2 for a, b in zip(geom.start_pt_m, geom.end_pt_m)))
            if geom.start_pt_m and geom.end_pt_m
            else l_m
        )
        props = compute_structural_section_properties(geom)
        area_sec = props["A_m2"]
        if profile == "castellated_beam":
            # Exact web perforation removal (periodic circular/hexagonal cells along opening_pitch_mm)
            tw_m = (geom.web_thickness_mm or geom.thickness_mm or 8.0) / 1000.0
            hd_m = (geom.web_hole_dia_mm or (geom.height_mm or 400.0) * 0.58) / 1000.0
            pitch_m = max(hd_m * 1.25, (geom.opening_pitch_mm or hd_m * 1350.0) / 1000.0)
            n_holes = max(1, int(mem_len / pitch_m))
            hole_vol = n_holes * (math.sqrt(3.0) * 0.5 * (hd_m * 0.577) ** 2 * 3.0) * tw_m
            vol = max(1e-5, area_sec * mem_len - hole_vol)
        else:
            vol = max(1e-5, area_sec * mem_len)
        area = area_sec
        length = mem_len
    elif profile in ("rcc_slab", "waffle_slab", "hollow_core_slab", "clt_panel", "dome_shell", "hypar_shell", "tensile_membrane"):
        if geom.shell_grid and len(geom.shell_grid) >= 2 and len(geom.shell_grid[0]) >= 2:
            # Estimate shell surface area from curved grid patches
            surf_a = 0.0
            grid = geom.shell_grid
            for ri in range(len(grid) - 1):
                for ci in range(len(grid[ri]) - 1):
                    p00 = grid[ri][ci]
                    p10 = grid[ri + 1][ci]
                    p01 = grid[ri][ci + 1]
                    u = (p10[0] - p00[0], p10[1] - p00[1], p10[2] - p00[2])
                    v = (p01[0] - p00[0], p01[1] - p00[1], p01[2] - p00[2])
                    cx = u[1] * v[2] - u[2] * v[1]
                    cy = u[2] * v[0] - u[0] * v[2]
                    cz = u[0] * v[1] - u[1] * v[0]
                    surf_a += math.sqrt(cx * cx + cy * cy + cz * cz)
            area = max(0.1, surf_a)
        else:
            area = max(0.05, w_m * h_m)
        if profile == "hollow_core_slab":
            n_voids = max(2, int(w_m / max(0.18, t_m * 0.85)))
            void_d = min(t_m * 0.68, w_m / (n_voids * 1.4))
            void_vol = n_voids * math.pi * (void_d * 0.5) ** 2 * max(h_m, l_m)
            vol = max(1e-5, area * t_m - void_vol)
        elif profile == "waffle_slab":
            top_t = min(t_m * 0.45, 0.1)
            rib_h = max(0.05, t_m - top_t)
            pitch_w = max(0.4, (geom.pitch_x_mm or 900.0) / 1000.0)
            rib_w = min(pitch_w * 0.28, 0.15)
            coffer_area_frac = ((pitch_w - rib_w) / pitch_w) ** 2
            vol = max(1e-5, area * (top_t + rib_h * (1.0 - coffer_area_frac)))
        else:
            vol = max(1e-5, area * t_m)
        length = max(w_m, h_m)
    elif profile == "mero_node":
        r_m = (geom.outer_diameter_mm or geom.diameter_mm or 180.0) / 1000.0 * 0.5
        vol = max(1e-5, (4.0 / 3.0) * math.pi * (r_m**3))
        area = 4.0 * math.pi * (r_m**2)
        length = r_m * 2.0
    elif profile in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel", "louver_screen"):
        wall_len_m = l_m if geom.length_mm else w_m
        wall_h_m = h_m
        gross_a = max(0.05, wall_len_m * wall_h_m)
        deduct_a = sum(
            max(0.0, float(op.get("width_m") or 0.0) * float(op.get("height_m") or 0.0))
            for op in (geom.hosted_openings or [])
        )
        net_a = geom.net_area_m2 if geom.net_area_m2 is not None else max(0.05, gross_a - deduct_a)
        eff_thk = t_m
        if geom.wall_layers:
            layer_t = sum(float(ly.get("thickness_mm") or 0.0) for ly in geom.wall_layers) / 1000.0
            if layer_t > 0.005:
                eff_thk = layer_t
        glass_fill = 0.28 if profile == "curtain_wall" else (0.35 if profile == "louver_screen" else 1.0)
        vol = max(1e-4, net_a * eff_thk * glass_fill)
        area = net_a
        length = wall_len_m
    elif profile in ("door_assembly", "window_assembly"):
        op_w = geom.opening_width_m if geom.opening_width_m is not None else w_m
        op_h = geom.opening_height_m if geom.opening_height_m is not None else h_m
        area = max(0.05, op_w * op_h)
        # Frame + shutter/sash solid material fill (~35%)
        vol = max(1e-4, area * t_m * 0.35)
        length = op_w
    elif profile in ("roof_assembly", "floor_finish", "ceiling_grid", "ada_ramp"):
        pitch_rad = math.radians(geom.roof_pitch_deg or 0.0)
        slope_fac = 1.0 / max(0.5, math.cos(pitch_rad)) if pitch_rad > 0 else 1.0
        area = max(0.05, w_m * (l_m if geom.length_mm else h_m) * slope_fac)
        fill_fac = 0.25 if profile == "ceiling_grid" else 1.0
        vol = max(1e-4, area * t_m * fill_fac)
        length = max(w_m, l_m)
    elif profile in ("railing_guard", "elevator_system", "escalator_system", "fitout_module", "bmu_maintenance"):
        span_len = max(w_m, l_m)
        if profile == "railing_guard":
            area = span_len * h_m
            vol = max(1e-4, span_len * h_m * t_m * 0.22)
        else:
            area = max(0.1, w_m * (h_m if geom.height_mm else l_m))
            vol = max(1e-3, w_m * h_m * t_m * 0.45)
        length = span_len
    elif profile == "mep_duct_rect":
        dw_m = (geom.duct_width_mm or geom.width_mm or 500.0) / 1000.0
        dh_m = (geom.duct_height_mm or geom.height_mm or 300.0) / 1000.0
        bend_r = (geom.elbow_radius_mm / 1000.0) if geom.elbow_radius_mm else max(0.15, dw_m * 0.75)
        run_len = _polyline_elbow_arc_length_m(geom.centerline_m, bend_r) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m
        gauge_m = (geom.wall_thickness_mm or geom.thickness_mm or 1.0) / 1000.0
        perim = 2.0 * (dw_m + dh_m)
        area = perim * run_len
        vol = max(1e-5, perim * gauge_m * run_len)
        length = run_len
    elif profile in ("mep_duct_round", "mep_pipe"):
        od_m = (geom.nominal_dia_mm or geom.outer_diameter_mm or geom.diameter_mm or 100.0) / 1000.0
        bend_r = (geom.elbow_radius_mm / 1000.0) if geom.elbow_radius_mm else max(0.08, od_m * 1.5)
        run_len = _polyline_elbow_arc_length_m(geom.centerline_m, bend_r) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m
        wt_m = min(od_m * 0.4, (geom.wall_thickness_mm or geom.thickness_mm or 3.5) / 1000.0)
        ro = od_m * 0.5
        ri = max(0.0, ro - wt_m)
        n_flanges = int(geom.flange_count or 0)
        flange_vol = n_flanges * math.pi * ((ro * 1.65) ** 2 - ro**2) * max(0.014, wt_m * 3.0)
        vol = max(1e-5, math.pi * (ro**2 - ri**2) * run_len + flange_vol)
        area = math.pi * od_m * run_len
        length = run_len
    elif profile == "mep_cable_tray":
        run_len = _polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m
        tw_m = (geom.width_mm or 300.0) / 1000.0
        th_m = (geom.height_mm or 75.0) / 1000.0
        gt_m = (geom.wall_thickness_mm or geom.thickness_mm or 2.0) / 1000.0
        perim = tw_m + 2.0 * th_m
        area = tw_m * run_len
        vol = max(1e-5, perim * gt_m * run_len)
        length = run_len
    elif profile in ("mep_equipment", "mep_terminal"):
        fill_f = 0.45 if profile == "mep_equipment" else 0.35
        vol = max(1e-5, w_m * h_m * t_m * fill_f)
        area = 2.0 * (w_m * h_m + w_m * t_m + h_m * t_m)
        length = max(w_m, l_m)
    elif profile in ("transport_deck_span", "transport_pavement_segment"):
        span_len = (
            abs(float(geom.chainage_end_m) - float(geom.chainage_start_m))
            if geom.chainage_end_m is not None and geom.chainage_start_m is not None
            else (_polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else max(w_m, l_m))
        )
        deck_w = (geom.width_mm or 12000.0) / 1000.0
        if geom.layer_thicknesses_m:
            eff_d = sum(max(0.0, float(v)) for v in geom.layer_thicknesses_m)
        else:
            eff_d = (geom.height_mm or geom.thickness_mm or 350.0) / 1000.0
        fill_f = 0.48 if profile == "transport_deck_span" else 1.0
        area = max(0.1, deck_w * max(0.5, span_len))
        vol = max(1e-4, area * max(0.02, eff_d) * fill_f)
        length = span_len
    elif profile == "transport_tunnel_ring":
        od_m = geom.tunnel_outer_diameter_m or ((geom.outer_diameter_mm or 6400.0) / 1000.0)
        lt_m = geom.lining_thickness_m or ((geom.wall_thickness_mm or 350.0) / 1000.0)
        ring_len = (geom.length_mm or 1500.0) / 1000.0
        ro = od_m * 0.5
        ri = max(0.2, ro - lt_m)
        ring_a = max(0.05, math.pi * (ro**2 - ri**2))
        vol = max(1e-4, ring_a * ring_len)
        area = math.pi * od_m * ring_len
        length = ring_len
    elif profile in ("transport_rail_segment", "transport_barrier"):
        run_len = (
            abs(float(geom.chainage_end_m) - float(geom.chainage_start_m))
            if geom.chainage_end_m is not None and geom.chainage_start_m is not None
            else (_polyline_length_m(geom.centerline_m) if geom.centerline_m and len(geom.centerline_m) >= 2 else l_m)
        )
        sec_a = (
            (RAIL_60E1_SPEC["area_mm2"] * 1e-6) * 2.0  # twin 60E1 steel rails (7670 mm^2 each)
            if profile == "transport_rail_segment"
            else max(0.02, w_m * h_m * 0.68)
        )
        vol = max(1e-4, sec_a * max(0.5, run_len))
        area = max(0.05, w_m * max(0.5, run_len))
        length = run_len
    elif profile in ("expansion_joint", "bridge_bearing"):
        vol = max(1e-4, l_m * w_m * h_m * 0.74)
        area = max(0.05, l_m * w_m)
        length = max(l_m, w_m)
    elif profile in ("transport_mast", "transport_cable_stay"):
        mem_len = (
            math.sqrt(sum((b - a) ** 2 for a, b in zip(geom.start_pt_m, geom.end_pt_m)))
            if geom.start_pt_m and geom.end_pt_m
            else max(h_m, l_m)
        )
        if profile == "transport_cable_stay":
            if w_m > 1.0 or h_m > 2.5:
                # H-frame/A-frame twin pylon tower (two legs + cross beams)
                leg_depth = max(0.6, min(t_m, l_m))
                leg_w = max(0.45, w_m * 0.16)
                vol = max(0.1, (2.0 * leg_depth * leg_w + 0.12 * leg_depth * w_m) * h_m)
                area = max(0.2, 2.0 * leg_depth * leg_w * h_m)
                length = h_m
            else:
                rad = ((geom.diameter_mm or 120.0) / 1000.0) * 0.5
                sec_a = math.pi * rad**2 * 0.72
                vol = max(1e-4, sec_a * max(0.5, mem_len))
                area = max(0.05, mem_len * w_m)
                length = mem_len
        else:
            sec_a = max(0.004, w_m * t_m * 0.38)
            vol = max(1e-4, sec_a * max(0.5, mem_len))
            area = max(0.05, mem_len * w_m)
            length = mem_len
    elif profile == "hyd_dam_monolith":
        b_top = geom.crest_width_m or min(w_m, 4.0)
        b_bot = max(b_top, t_m, w_m)
        dam_h = max(1.0, h_m)
        dam_len = max(1.0, l_m)
        cross_a = 0.5 * (b_top + b_bot) * dam_h
        vol = max(1e-3, cross_a * dam_len)
        area = dam_len * b_bot
        length = dam_len
    elif profile in ("hyd_canal_lining", "mar_breakwater_armor"):
        b_avg = max(0.5, w_m)
        dam_h = max(0.3, h_m)
        run_len = max(0.5, l_m)
        fill_f = 0.62 if profile == "mar_breakwater_armor" else 1.0
        vol = max(1e-4, b_avg * dam_h * run_len * fill_f)
        area = b_avg * run_len
        length = run_len
    elif profile == "hyd_penstock":
        od_m = (geom.outer_diameter_mm or geom.diameter_mm or 2400.0) / 1000.0
        wt_m = geom.shell_thickness_m or ((geom.wall_thickness_mm or 24.0) / 1000.0)
        ro = od_m * 0.5
        ri = max(0.1, ro - wt_m)
        vol = max(1e-4, math.pi * (ro**2 - ri**2) * l_m)
        area = math.pi * od_m * l_m
        length = l_m
    elif profile in ("wat_tank_shell", "ind_silo_cooling_tower", "eng_wind_tower"):
        d_bot = geom.base_diameter_m or geom.tank_diameter_m or ((geom.outer_diameter_mm or 12000.0) / 1000.0)
        d_top = geom.top_diameter_m or d_bot
        st_m = geom.shell_thickness_m or ((geom.wall_thickness_mm or 250.0) / 1000.0)
        twr_h = geom.tower_height_m or h_m
        if profile == "ind_silo_cooling_tower" and d_bot > d_top * 1.15:
            # Numerical Gauss-Simpson shell volume of hyperbolic cooling tower r(z) = rt * sqrt(1 + ((z - zt)/b)^2)
            r_t = d_top * 0.5
            r_b = d_bot * 0.5
            z_t = twr_h * 0.72
            b_param = z_t / math.sqrt(max(0.08, (r_b / max(0.5, r_t)) ** 2 - 1.0))
            n_seg = 12
            dz = twr_h / n_seg
            vol = 0.0
            area = 0.0
            for si in range(n_seg):
                zm = (si + 0.5) * dz
                u = (zm - z_t) / max(0.1, b_param)
                rm = r_t * math.sqrt(1.0 + u * u)
                drdz = (r_t * u) / max(0.1, b_param * math.sqrt(1.0 + u * u))
                ds = math.sqrt(1.0 + drdz * drdz) * dz
                vol += math.pi * (max(0.05, 2.0 * rm * st_m - st_m**2)) * ds
                area += 2.0 * math.pi * rm * ds
        else:
            # Frustum shell integral: V = pi*H/3 * [ (Rb^2 + Rb*Rt + Rt^2) - ((Rb-t)^2 + ...) ]
            rb = d_bot * 0.5
            rt = d_top * 0.5
            ri_b = max(0.1, rb - st_m)
            ri_t = max(0.1, rt - st_m)
            vol = max(1e-3, (math.pi * twr_h / 3.0) * ((rb**2 + rb * rt + rt**2) - (ri_b**2 + ri_b * ri_t + ri_t**2)))
            slant = math.sqrt(twr_h**2 + (rb - rt) ** 2)
            area = math.pi * (rb + rt) * slant
        length = twr_h
    elif profile in ("eng_lattice_pylon", "eng_solar_array"):
        twr_h = geom.tower_height_m or h_m
        fill_f = 0.08 if profile == "eng_lattice_pylon" else 0.12
        vol = max(1e-4, w_m * t_m * max(twr_h, l_m) * fill_f)
        area = max(0.1, w_m * l_m)
        length = max(twr_h, l_m)
    else:
        vol = max(1e-7, w_m * h_m * t_m)
        area = 2.0 * (w_m * h_m + w_m * t_m + h_m * t_m)

    total_vol = round(vol * count, 8)
    total_mass = round(total_vol * density_kg_m3, 6)
    return round(length, 4), round(area * count, 6), total_vol, total_mass


def adapt_legacy_universal_component(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize historical UniversalComponent payloads at read boundaries without weakening strict writes."""
    if not isinstance(raw, dict):
        return raw
    out = deepcopy(raw)
    geom = out.get("geometry")
    bim = out.get("bim")
    placement = out.get("placement")
    conns = out.get("connections")
    eng = out.get("engineering")
    vis = out.get("visualization")
    constr = out.get("construction")

    def _bim_props() -> dict[str, Any]:
        nonlocal bim
        if not isinstance(bim, dict):
            bim = {}
            out["bim"] = bim
        props = bim.get("properties")
        if not isinstance(props, dict):
            props = {}
            bim["properties"] = props
        return props

    if isinstance(geom, dict):
        if "depth_mm" in geom:
            depth_val = geom.pop("depth_mm")
            if depth_val is not None:
                if "height_mm" not in geom:
                    geom["height_mm"] = depth_val
                elif "thickness_mm" not in geom:
                    geom["thickness_mm"] = depth_val
        if "dimensions_mm" in geom:
            dims_mm = geom.pop("dimensions_mm")
            if isinstance(dims_mm, dict):
                key_map = (
                    ("h", "height_mm"),
                    ("height_mm", "height_mm"),
                    ("depth_mm", "height_mm"),
                    ("b", "width_mm"),
                    ("w", "width_mm"),
                    ("width_mm", "width_mm"),
                    ("tw", "web_thickness_mm"),
                    ("web_thickness_mm", "web_thickness_mm"),
                    ("tf", "flange_thickness_mm"),
                    ("flange_thickness_mm", "flange_thickness_mm"),
                    ("length", "length_mm"),
                    ("length_mm", "length_mm"),
                    ("t", "thickness_mm"),
                    ("thickness_mm", "thickness_mm"),
                    ("d", "diameter_mm"),
                    ("diameter_mm", "diameter_mm"),
                )
                for src_k, dst_k in key_map:
                    if src_k in dims_mm and dims_mm[src_k] is not None:
                        geom.setdefault(dst_k, dims_mm[src_k])
                if "b" in dims_mm and dims_mm["b"] is not None and ("tw" in dims_mm or "tf" in dims_mm):
                    geom.setdefault("flange_width_mm", dims_mm["b"])
            elif isinstance(dims_mm, (list, tuple)) and len(dims_mm) == 3:
                w_val, d_val, h_val = dims_mm[0], dims_mm[1], dims_mm[2]
                if w_val is not None:
                    geom.setdefault("width_mm", w_val)
                if d_val is not None:
                    geom.setdefault("thickness_mm", d_val)
                if h_val is not None:
                    geom.setdefault("height_mm", h_val)
                vals = [float(v) for v in (w_val, d_val, h_val) if v is not None]
                if vals:
                    geom.setdefault("length_mm", max(vals))

    if isinstance(bim, dict):
        if "lod" in bim:
            lod_val = bim.pop("lod")
            if lod_val is not None:
                lod_int = max(100, min(500, int(lod_val)))
                bim.setdefault("requested_lod", lod_int)
                bim.setdefault("achieved_lod", lod_int)
        if "crs" in bim:
            crs_val = bim.pop("crs")
            if crs_val is not None:
                if isinstance(geom, dict):
                    geom.setdefault("crs", str(crs_val))
                _bim_props().setdefault("crs", str(crs_val))
        if "usibd_loa" in bim:
            loa_val = bim.pop("usibd_loa")
            if loa_val is not None:
                _bim_props().setdefault("usibd_loa", loa_val)
        if "gcp_rmse_m" in bim:
            rmse_val = bim.pop("gcp_rmse_m")
            if rmse_val is not None:
                _bim_props().setdefault("gcp_rmse_m", rmse_val)

    if isinstance(placement, dict):
        if "storey" in placement:
            storey_val = placement.pop("storey")
            if storey_val is not None:
                _bim_props().setdefault("storey", storey_val)
        if "parent_id" in placement:
            parent_val = placement.pop("parent_id")
            if parent_val is not None:
                if not isinstance(constr, dict):
                    constr = {}
                    out["construction"] = constr
                constr.setdefault("parent_id", str(parent_val))
                if not isinstance(conns, dict):
                    conns = {}
                    out["connections"] = conns
                conns.setdefault("host_component_id", str(parent_val))

    if isinstance(conns, dict) and "parent_id" in conns:
        c_parent = conns.pop("parent_id")
        if c_parent is not None:
            conns.setdefault("host_component_id", str(c_parent))

    if isinstance(eng, dict):
        if "design_code" in eng:
            dcode = eng.pop("design_code")
            if dcode is not None:
                stds = eng.get("standards")
                if not isinstance(stds, list):
                    stds = []
                    eng["standards"] = stds
                if str(dcode) not in stds:
                    stds.append(str(dcode))
                _bim_props().setdefault("design_code", str(dcode))
        if "utilization_ratio" in eng:
            ur_val = eng.pop("utilization_ratio")
            if ur_val is not None:
                _bim_props().setdefault("CodeUtilizationRatio", ur_val)
        for geo_flag in ("assumed_geotech_default", "ASSUMED_GEOTECH_DEFAULT"):
            if geo_flag in eng:
                flag_val = eng.pop(geo_flag)
                if flag_val:
                    missing = eng.get("missing_evidence")
                    if not isinstance(missing, list):
                        missing = []
                        eng["missing_evidence"] = missing
                    if "SOIL_BEARING_CAPACITY" not in missing:
                        missing.append("SOIL_BEARING_CAPACITY")

    if isinstance(vis, dict) and "color" in vis:
        col_val = vis.pop("color")
        if col_val is not None:
            app = vis.get("appearance")
            if not isinstance(app, dict):
                app = {}
                vis["appearance"] = app
            app.setdefault("color", col_val)

    if isinstance(constr, dict) and "phase" in constr:
        phase_val = constr.pop("phase")
        if phase_val is not None:
            constr.setdefault("installation_stage", str(phase_val))

    ifc_block = out.pop("ifc", None)
    if isinstance(ifc_block, dict):
        if not isinstance(bim, dict):
            bim = {}
            out["bim"] = bim
        entity = ifc_block.get("entity") or ifc_block.get("ifc_entity")
        predef = ifc_block.get("predefined_type") or ifc_block.get("ifc_predefined_type")
        if entity is not None:
            bim["ifc_entity"] = str(entity)
        if predef is not None:
            bim["ifc_predefined_type"] = str(predef)
        extra_ifc = {
            k: v
            for k, v in ifc_block.items()
            if k not in ("entity", "ifc_entity", "predefined_type", "ifc_predefined_type")
        }
        if extra_ifc:
            _bim_props().update(extra_ifc)

    return out


def validate_universal_block(raw: Any, label: str = "component", *, legacy_read: bool = False) -> list[str]:
    """Validate component['universal'] when present on an EditableModelComponent."""
    if raw is None:
        return []
    if not isinstance(raw, dict):
        return [f"{label}.universal must be an object"]
    try:
        payload = adapt_legacy_universal_component(raw) if legacy_read else raw
        UniversalComponentProperties.model_validate(payload)
        return []
    except Exception as exc:
        return [f"{label}.universal is invalid: {exc}"]
