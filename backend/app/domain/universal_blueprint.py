"""Domain schema for arbitrary, mathematically verified Universal Component structures.

Allows StruvoCivil Assistant (or any caller) to specify ANY 3D structural form —
biomimetic pavilions, twisted diagrid towers, folded-plate shells, cantilevered
villas, asymmetric arch footbridges, hybrid steel-RCC-timber systems — as a
connected 3D topological graph of nodes, straight/curved Universal Component
members, thickened shell/glazing/cladding surfaces, and engineering load/site
parameters.

Note: Disconnected subgraphs are intentionally accepted at schema parse time so
the topological reachability audit in `engineering_verification_loop.py` can
diagnose and report the exact floating node/member/surface IDs rather than
failing with an opaque validation error.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.universal_component import FreeformRecipeSpec

PRELIMINARY_ENGINEERING_DISCLAIMER = (
    "PRELIMINARY AUTOMATED STRUCTURAL ANALYSIS & DETAILING — "
    "All calculations, member sizing, foundation pressures, and bar bending schedules "
    "are preliminary automated outputs and require independent verification and stamping "
    "by a licensed structural engineer plus a site-specific geotechnical investigation "
    "prior to construction."
)


def _assert_finite_vec3(vec: tuple[float, float, float], label: str) -> tuple[float, float, float]:
    for idx, val in enumerate(vec):
        if not math.isfinite(float(val)):
            raise ValueError(f"{label}[{idx}] must be finite, got {val!r}")
    return (float(vec[0]), float(vec[1]), float(vec[2]))


class BlueprintNode(BaseModel):
    """3D structural joint in local ENU meters (X East, Y North, Z Up)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1, max_length=80)
    xyz_m: tuple[float, float, float]
    restraint: Literal["none", "fixed", "pinned", "roller_x", "roller_y", "roller_z"] = "none"
    point_load_kn: tuple[float, float, float] = (0.0, 0.0, 0.0)
    live_point_load_kn: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wind_point_load_kn: tuple[float, float, float] = (0.0, 0.0, 0.0)
    group: str = "primary"

    @model_validator(mode="after")
    def _validate_vectors(self) -> "BlueprintNode":
        self.xyz_m = _assert_finite_vec3(self.xyz_m, f"node '{self.id}'.xyz_m")
        self.point_load_kn = _assert_finite_vec3(self.point_load_kn, f"node '{self.id}'.point_load_kn")
        self.live_point_load_kn = _assert_finite_vec3(self.live_point_load_kn, f"node '{self.id}'.live_point_load_kn")
        self.wind_point_load_kn = _assert_finite_vec3(self.wind_point_load_kn, f"node '{self.id}'.wind_point_load_kn")
        return self


class BlueprintMember(BaseModel):
    """Straight or curved 3D structural line member backed by a Universal Catalog ID."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1, max_length=80)
    name: str | None = None
    role: Literal[
        "column",
        "beam",
        "arch_rib",
        "brace",
        "chord",
        "diagrid",
        "cantilever",
        "cable",
        "tie_beam",
        "strut",
        "pile",
    ] = "beam"
    node_i: str = Field(..., min_length=1, max_length=80)
    node_j: str = Field(..., min_length=1, max_length=80)
    catalog_id: str = Field(..., min_length=1, max_length=120)
    variant_id: str | None = None
    dimension_overrides_mm: dict[str, float] | None = None
    curve_type: Literal["straight", "parabolic_arch", "catenary_arch", "cubic_bezier"] = "straight"
    curve_control_pts_m: list[tuple[float, float, float]] = Field(default_factory=list)
    curve_rise_m: float | None = None
    curve_segments: int = Field(default=6, ge=2, le=24)
    end_release_i: Literal["fixed", "pinned"] = "fixed"
    end_release_j: Literal["fixed", "pinned"] = "fixed"
    load_udl_kn_m: float = Field(default=0.0, ge=-500.0, le=500.0)
    live_udl_kn_m: float = Field(default=0.0, ge=0.0, le=500.0)
    group: str = "primary"

    @model_validator(mode="after")
    def _validate_member(self) -> "BlueprintMember":
        if self.node_i == self.node_j:
            raise ValueError(f"member '{self.id}' cannot connect node '{self.node_i}' to itself")
        self.curve_control_pts_m = [
            _assert_finite_vec3(pt, f"member '{self.id}'.curve_control_pts_m[{i}]")
            for i, pt in enumerate(self.curve_control_pts_m)
        ]
        if self.role == "cable":
            # Cables transmit axial tension only — end moments are released
            self.end_release_i = "pinned"
            self.end_release_j = "pinned"
        return self


class BlueprintSurface(BaseModel):
    """3D curved shell, folded plate, slab, glazing curtain, cladding, or tensile membrane."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1, max_length=80)
    name: str | None = None
    kind: Literal[
        "thin_shell",
        "folded_plate",
        "slab",
        "glazing_curtain",
        "cladding",
        "tensile_membrane",
        "clt_deck",
    ] = "thin_shell"
    catalog_id: str = "str_longspan_dome_shell"
    variant_id: str | None = None
    boundary_node_ids: list[str] = Field(default_factory=list)
    grid_xyz_m: list[list[tuple[float, float, float]]] | None = None
    support_node_ids: list[str] = Field(default_factory=list)
    thickness_mm: float = Field(default=120.0, gt=1.0, le=1200.0)
    curvature_rise_m: float = Field(default=0.0, ge=-25.0, le=25.0)
    mesh_subdivisions: int = Field(default=4, ge=1, le=16)
    dead_load_kn_m2: float = Field(default=0.0, ge=0.0, le=100.0)
    live_load_kn_m2: float = Field(default=1.5, ge=0.0, le=100.0)
    wind_pressure_kn_m2: float = Field(default=0.8, ge=0.0, le=25.0)
    include_self_weight: bool = True
    group: str = "envelope"

    @model_validator(mode="after")
    def _validate_surface(self) -> "BlueprintSurface":
        if not self.grid_xyz_m and len(self.boundary_node_ids) < 3:
            raise ValueError(
                f"surface '{self.id}' requires either grid_xyz_m (>=2x2) or at least 3 boundary_node_ids"
            )
        if self.grid_xyz_m is not None:
            if len(self.grid_xyz_m) < 2 or any(len(row) < 2 for row in self.grid_xyz_m):
                raise ValueError(f"surface '{self.id}'.grid_xyz_m must be at least 2x2")
            cols = len(self.grid_xyz_m[0])
            if any(len(row) != cols for row in self.grid_xyz_m):
                raise ValueError(f"surface '{self.id}'.grid_xyz_m must be rectangular")
            self.grid_xyz_m = [
                [_assert_finite_vec3(pt, f"surface '{self.id}'.grid_xyz_m[{r}][{c}]") for c, pt in enumerate(row)]
                for r, row in enumerate(self.grid_xyz_m)
            ]
        return self


class BlueprintSubsystems(BaseModel):
    """Automatic engineering subsystems synthesized around the primary 3D frame."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    auto_foundations: bool = True
    foundation_system: Literal["auto", "pad", "pile_cap", "raft"] = "auto"
    uplift_mitigation: Literal["tension_piles", "counterweight_ballast"] = "tension_piles"
    auto_grade_tie_beams: bool = True
    auto_connections: bool = True
    auto_rebar_cages: bool = True
    rebar_code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    seismic_zone: str = "Zone III"
    exposure_class: str = "Moderate"


class BlueprintDetailingSpec(BaseModel):
    """Post-FEA deterministic LOD 300-400 subsystem & architectural detailing controls."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    enabled: bool = True
    lod_level: Literal["LOD300", "LOD350", "LOD400"] = "LOD350"
    subsurface_detail: bool = True   # Tier 1: blinding, excavation/backfill, grout pads, catch basin/manhole
    connection_detail: bool = True   # Tier 2/3: cast-in anchor bolts, gusset/splice plates, HSFG bolts, Nelson studs
    interior_detail: bool = True     # Tier 4: RCC core/stair, railings/ADA ramp, floor/ceiling finishes
    envelope_detail: bool = True     # Tier 5 Arch/Site: curtain wall, doors, roofing, louvers/cladding, luminaire, bollard
    mepf_detail: bool = True         # Tier 5 MEPF: plumbing riser, cable tray, VAV diffusers, fire sprinklers
    include_site_furniture: bool = True
    max_detailing_components: int = Field(default=240, ge=20, le=600)


class ParametricAssemblySpec(BaseModel):
    """High-level parametric architectural/structural assembly expanded deterministically into stitched 3D nodes, members & surfaces."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1, max_length=64)
    kind: Literal[
        "ribbed_arch_shell",
        "portal_atrium_ring",
        "space_frame_skylight",
        "cantilever_tail_spine",
        "battered_pier_foundation",
        "mezzanine_deck",
        "custom_curved_member",
        "portal_frame_hall",
        "moment_frame_grid",
        "core_tower_box",
        "raked_seating_tier",
    ]
    label: str | None = Field(default=None, max_length=120)
    group: str = Field(default="primary", max_length=64)

    # Spatial framing & overall dimensions
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_m: float | None = Field(default=None, gt=0.5, le=200.0)
    width_m: float | None = Field(default=None, gt=0.5, le=120.0)
    height_m: float | None = Field(default=None, gt=0.3, le=120.0)
    springing_z_m: float = Field(default=0.0, ge=0.0, le=50.0)
    elevation_z_m: float | None = Field(default=None, ge=-20.0, le=80.0)

    # Ribbed arch shell & ovoid/vault options
    plan_shape: Literal["ovoid", "elliptical", "rectangular"] = "ovoid"
    arch_profile: Literal["parabolic", "catenary", "circular"] = "parabolic"
    rib_count: int = Field(default=5, ge=2, le=20)
    arch_segments: int = Field(default=8, ge=4, le=24)
    crown_profile_taper: float = Field(default=0.18, ge=0.0, le=0.85)
    ovoid_end_taper: float = Field(default=0.42, ge=0.0, le=0.90)
    alternate_glazing_strips: bool = True
    include_lower_glazing: bool = True
    include_x_bracing: bool = True
    include_floor_slab: bool = True

    # Portal atrium ring / entrance
    station_x_m: float | None = Field(default=None, ge=-120.0, le=120.0)
    radius_m: float | None = Field(default=None, gt=0.4, le=40.0)
    mullion_count: int = Field(default=4, ge=2, le=24)
    transom_z_m: float | None = Field(default=None, ge=0.5, le=25.0)
    connect_to_x_m: float | None = Field(default=None, ge=-120.0, le=120.0)

    # Space-frame skylight / dormer / ear pyramids
    mirrored_pair: bool = True
    offset_y_m: float = Field(default=1.45, ge=0.0, le=40.0)
    base_length_m: float = Field(default=2.2, gt=0.4, le=20.0)
    base_width_m: float = Field(default=1.5, gt=0.4, le=20.0)
    base_z_m: float | None = Field(default=None, ge=-20.0, le=80.0)
    apex_z_m: float | None = Field(default=None, gt=0.5, le=100.0)
    apex_x_offset_m: float = Field(default=-0.25, ge=-10.0, le=10.0)
    apex_y_offset_m: float = Field(default=0.15, ge=-10.0, le=10.0)

    # Cantilever tail spine
    root_x_m: float | None = Field(default=None, ge=-120.0, le=120.0)
    cantilever_length_m: float = Field(default=4.5, gt=0.5, le=30.0)
    direction_x: Literal[-1, 1] = 1
    root_z_m: float = Field(default=3.0, ge=0.5, le=60.0)
    tip_z_m: float = Field(default=3.9, ge=0.5, le=70.0)
    root_width_m: float = Field(default=2.2, gt=0.3, le=15.0)
    tip_width_m: float = Field(default=0.55, gt=0.15, le=10.0)
    root_depth_m: float = Field(default=0.75, gt=0.15, le=6.0)
    tieback_anchor_xyz_m: tuple[float, float, float] | None = None
    lower_strut_anchor_xyz_m: tuple[float, float, float] | None = None

    # Battered perimeter piers
    station_xs_m: list[float] = Field(default_factory=list, max_length=16)
    half_widths_y_m: list[float] = Field(default_factory=list, max_length=16)
    top_z_m: float = Field(default=2.6, gt=0.3, le=40.0)
    batter_out_m: float = Field(default=0.65, ge=0.0, le=5.0)
    foundation_kind: Literal["auto", "pad", "pile_cap"] = "pile_cap"

    # Mezzanine deck
    x_min_m: float | None = Field(default=None, ge=-120.0, le=120.0)
    x_max_m: float | None = Field(default=None, ge=-120.0, le=120.0)
    bays_x: int = Field(default=2, ge=1, le=8)
    bays_y: int = Field(default=2, ge=1, le=6)

    # Custom curved member
    start_xyz_m: tuple[float, float, float] | None = None
    end_xyz_m: tuple[float, float, float] | None = None
    mid_xyz_m: tuple[float, float, float] | None = None
    rise_m: float | None = Field(default=None, ge=-25.0, le=25.0)
    curve_type: Literal["parabolic_arch", "catenary_arch", "cubic_bezier"] = "parabolic_arch"
    segments: int = Field(default=6, ge=2, le=24)
    restraint_start: Literal["none", "fixed", "pinned"] = "none"
    restraint_end: Literal["none", "fixed", "pinned"] = "none"

    # General-purpose building frames (portal_frame_hall, moment_frame_grid, core_tower_box)
    bay_spacing_m: float | None = Field(default=None, gt=1.5, le=30.0)
    floors: int = Field(default=1, ge=1, le=40)
    storey_height_m: float = Field(default=3.6, gt=2.0, le=12.0)
    eave_height_m: float | None = Field(default=None, gt=2.0, le=40.0)
    ridge_rise_m: float | None = Field(default=None, ge=0.0, le=15.0)

    # Raked seating tier (auditorium / stadium / theatre stalls)
    tier_count: int = Field(default=8, ge=2, le=40)
    tier_rise_m: float = Field(default=0.45, gt=0.1, le=1.5)
    tier_depth_m: float = Field(default=0.9, gt=0.4, le=3.0)

    # Catalog & loading overrides (must use verified registered catalog IDs)
    catalog_id: str | None = Field(default=None, max_length=120)
    variant_id: str | None = Field(default=None, max_length=80)
    secondary_catalog_id: str | None = Field(default=None, max_length=120)
    secondary_variant_id: str | None = Field(default=None, max_length=80)
    cladding_catalog_id: str = Field(default="arch_roofing_waterproof", max_length=120)
    cladding_variant_id: str = Field(default="ROOF-SEAM-PPGL", max_length=80)
    glazing_catalog_id: str = Field(default="arch_curtain_wall", max_length=120)
    glazing_variant_id: str = Field(default="CW-SPIDER-POINT", max_length=80)
    dead_load_kn_m2: float = Field(default=0.8, ge=0.0, le=40.0)
    live_load_kn_m2: float = Field(default=1.5, ge=0.0, le=50.0)
    wind_pressure_kn_m2: float = Field(default=0.9, ge=0.0, le=20.0)

    @model_validator(mode="after")
    def _validate_parametric_vectors(self) -> "ParametricAssemblySpec":
        self.origin_m = _assert_finite_vec3(self.origin_m, f"assembly '{self.id}'.origin_m")
        if self.tieback_anchor_xyz_m is not None:
            self.tieback_anchor_xyz_m = _assert_finite_vec3(
                self.tieback_anchor_xyz_m, f"assembly '{self.id}'.tieback_anchor_xyz_m"
            )
        if self.lower_strut_anchor_xyz_m is not None:
            self.lower_strut_anchor_xyz_m = _assert_finite_vec3(
                self.lower_strut_anchor_xyz_m, f"assembly '{self.id}'.lower_strut_anchor_xyz_m"
            )
        if self.start_xyz_m is not None:
            self.start_xyz_m = _assert_finite_vec3(self.start_xyz_m, f"assembly '{self.id}'.start_xyz_m")
        if self.end_xyz_m is not None:
            self.end_xyz_m = _assert_finite_vec3(self.end_xyz_m, f"assembly '{self.id}'.end_xyz_m")
        if self.mid_xyz_m is not None:
            self.mid_xyz_m = _assert_finite_vec3(self.mid_xyz_m, f"assembly '{self.id}'.mid_xyz_m")
        if self.kind == "custom_curved_member" and (self.start_xyz_m is None or self.end_xyz_m is None):
            raise ValueError(f"assembly '{self.id}' (custom_curved_member) requires start_xyz_m and end_xyz_m")
        return self


class UniversalStructureBlueprint(BaseModel):
    """Complete mathematical + physical blueprint for any arbitrary 3D civil/architectural structure."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    title: str = Field(..., min_length=2, max_length=160)
    concept_summary: str = Field(..., min_length=4, max_length=1200)
    structural_system: str = Field(default="Hybrid 3D Space Frame & Shell", max_length=1000)
    design_code: Literal[
        "IS 456 / IS 800",
        "ACI 318 / AISC 360",
        "Eurocode 2 / Eurocode 3",
        "Eurocode 5",
    ] = "IS 456 / IS 800"
    soil_bearing_kpa: float = Field(default=200.0, gt=20.0, le=2000.0)
    soil_bearing_source: Literal["ASSUMED_GEOTECH_DEFAULT", "USER_GEOTECH_REPORT"] = "ASSUMED_GEOTECH_DEFAULT"
    wind_speed_m_s: float = Field(default=39.0, ge=10.0, le=85.0)
    seismic_zone_factor: float = Field(default=0.16, ge=0.0, le=0.50)
    importance_factor: float = Field(default=1.2, ge=0.8, le=2.0)
    response_reduction_factor: float = Field(default=4.0, ge=1.5, le=8.0)
    nodes: list[BlueprintNode] = Field(default_factory=list, max_length=600)
    members: list[BlueprintMember] = Field(default_factory=list, max_length=1200)
    surfaces: list[BlueprintSurface] = Field(default_factory=list, max_length=320)
    parametric_assemblies: list[ParametricAssemblySpec] = Field(default_factory=list, max_length=40)
    subsystems: BlueprintSubsystems = Field(default_factory=BlueprintSubsystems)
    detailing: BlueprintDetailingSpec = Field(default_factory=BlueprintDetailingSpec)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    disclaimer: str = PRELIMINARY_ENGINEERING_DISCLAIMER
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_topology_ids(self) -> "UniversalStructureBlueprint":
        self.origin_m = _assert_finite_vec3(self.origin_m, "origin_m")
        if not self.parametric_assemblies and (len(self.nodes) < 2 or len(self.members) < 1):
            raise ValueError(
                "UniversalStructureBlueprint requires either parametric_assemblies (>=1) or nodes (>=2) and members (>=1)"
            )
        node_ids: set[str] = set()
        for n in self.nodes:
            if n.id in node_ids:
                raise ValueError(f"Duplicate node id '{n.id}'")
            node_ids.add(n.id)
        member_ids: set[str] = set()
        for m in self.members:
            if m.id in member_ids:
                raise ValueError(f"Duplicate member id '{m.id}'")
            member_ids.add(m.id)
            if m.node_i not in node_ids:
                raise ValueError(f"Member '{m.id}' references unknown node_i '{m.node_i}'")
            if m.node_j not in node_ids:
                raise ValueError(f"Member '{m.id}' references unknown node_j '{m.node_j}'")
        surface_ids: set[str] = set()
        for s in self.surfaces:
            if s.id in surface_ids:
                raise ValueError(f"Duplicate surface id '{s.id}'")
            surface_ids.add(s.id)
            for nid in s.boundary_node_ids:
                if nid not in node_ids:
                    raise ValueError(f"Surface '{s.id}' references unknown boundary node '{nid}'")
            for nid in s.support_node_ids:
                if nid not in node_ids:
                    raise ValueError(f"Surface '{s.id}' references unknown support node '{nid}'")
        return self

    def node_map(self) -> dict[str, BlueprintNode]:
        return {n.id: n for n in self.nodes}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BespokeSpecialistBadge(_StrictModel):
    """Plain-English + discipline specialist review flag for exotic bespoke checks."""

    code: str = Field(min_length=1, max_length=64)
    label: str = Field(default="Needs Specialist Review", min_length=1, max_length=80)
    discipline: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=400)
    check_ids: list[str] = Field(default_factory=list)


class BespokeZoneDecomposition(_StrictModel):
    """Coordinated spatial/structural/MEPF zone inside a first-principles bespoke plan."""

    zone_id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=2, max_length=160)
    occupancy_domain: str = Field(min_length=2, max_length=80)
    structural_system: str = Field(min_length=2, max_length=160)
    morphology: Literal[
        "curved_shell",
        "helical_ramp",
        "twisted_diagrid",
        "cantilever_canopy",
        "cable_stayed_canopy",
        "asymmetrical_grid",
        "freeform_boolean",
        "hybrid_bespoke",
    ]
    catalog_id: str = Field(min_length=1, max_length=120)
    variant_id: str = Field(min_length=1, max_length=80)
    profile: str = Field(min_length=1, max_length=64)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw_deg: float = 0.0
    load_path_summary: str = Field(min_length=4, max_length=400)

    @model_validator(mode="after")
    def _validate_zone_pose(self) -> "BespokeZoneDecomposition":
        self.origin_m = _assert_finite_vec3(self.origin_m, f"zone '{self.zone_id}'.origin_m")
        if not math.isfinite(float(self.yaw_deg)):
            raise ValueError(f"zone '{self.zone_id}'.yaw_deg must be finite, got {self.yaw_deg!r}")
        self.yaw_deg = float(self.yaw_deg)
        return self


class BespokeAssemblyPlan(_StrictModel):
    """Complete first-principles bespoke structural/spatial assembly plan."""

    plan_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=2, max_length=200)
    occupancy_domain: str = Field(min_length=2, max_length=80)
    admission_mode: Literal["bespoke_first_principles"] = "bespoke_first_principles"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    design_code: Literal[
        "IS 456 / IS 800",
        "ACI 318 / AISC 360",
        "Eurocode 2 / Eurocode 3",
        "Eurocode 5",
    ] = "IS 456 / IS 800"
    zones: list[BespokeZoneDecomposition] = Field(min_length=1, max_length=12)
    blueprint: UniversalStructureBlueprint
    freeform_recipes: dict[str, FreeformRecipeSpec] = Field(default_factory=dict)
    specialist_review_badges: list[BespokeSpecialistBadge] = Field(default_factory=list)
    assumed_inputs: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
