"""Parametric Reinforcement, Prestressing & Concrete Interface Generators (Handbook-Aligned).

Generates individually inspectable, host-linked EditableModelComponent assemblies
for beams, columns (tied/crosstie or spiral), two-way slabs, pile caps, isolated footings,
shear walls w/ boundary elements, bored piles, prestressed girders, and concrete joint interfaces.

Geometric & Code-Profile Guarantees:
  - Concrete cover measured strictly to OUTERMOST steel surface (tie CL = cover + tie_dia/2,
    main bar CL = cover + tie_dia + main_dia/2 per Handbook Appendix A)
  - Multi-code rule packs (IS 456/13920/2502, ACI 318-25/CRSI, BS EN 1992/BS 8666, EN 1992/ISO 3766)
  - Confinement zones (lo / 2d), dual 135-deg seismic hooks at alternating corners, crossties,
    staggered splices outside plastic hinge zones, Ld end anchorage hooks, and joint hoops
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.rebar_detailing_schema import (
    CoverByFaceSpec,
    DesignIntentStatus,
    LocalCoordinateSystem,
    ReinforcementMember,
)
from app.domain.rebar_standards import CodeProfile, resolve_code_profile, resolve_required_cover_mm
from app.domain.universal_component import UniversalComponentProperties
from app.services.design.hardware_assemblies import _translate_local
from app.services.design.rebar_anchorage_seismic import (
    compute_development_and_lap,
    compute_seismic_confinement_spec,
)
from app.services.design.rebar_catalog import build_detailing_component


class ReinforcedBeamSpec(BaseModel):
    assembly_id: str = "rc-beam-01"
    name: str = "RC Rectangular Beam"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 1.5)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    span_m: float = Field(default=6.0, gt=0.4, le=40.0)
    width_m: float = Field(default=0.35, gt=0.12, le=3.0)
    depth_m: float = Field(default=0.60, gt=0.15, le=4.0)
    cover_m: float = Field(default=0.04, ge=0.015, le=0.15)
    bottom_bar_count: int = Field(default=4, ge=2, le=16)
    bottom_bar_layers: int = Field(default=1, ge=1, le=2)
    bottom_bar_variant: str = "T20"
    top_bar_count: int = Field(default=2, ge=2, le=12)
    top_bar_variant: str = "T16"
    stirrup_variant: str = "T10-280x500"
    stirrup_end_spacing_m: float = Field(default=0.10, gt=0.04, le=0.5)
    stirrup_mid_spacing_m: float = Field(default=0.20, gt=0.05, le=0.6)
    splice_mode: Literal["continuous", "lap", "coupler"] = "continuous"
    include_cover_blocks: bool = True
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "moderate"
    seismic_zone: str = "III"
    max_aggregate_mm: float = Field(default=20.0, gt=5.0, le=50.0)
    vibrator_needle_mm: float = Field(default=50.0, gt=20.0, le=100.0)
    required_ast_mm2: float | None = None
    has_structural_analysis_forces: bool = False


class ReinforcedColumnSpec(BaseModel):
    assembly_id: str = "rc-col-01"
    name: str = "RC Structural Column"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 2.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    shape: Literal["rectangular", "circular"] = "rectangular"
    height_m: float = Field(default=4.0, gt=0.5, le=30.0)
    width_m: float = Field(default=0.45, gt=0.2, le=3.0)
    depth_m: float = Field(default=0.45, gt=0.2, le=3.0)
    diameter_m: float = Field(default=0.55, gt=0.25, le=3.0)
    cover_m: float = Field(default=0.04, ge=0.02, le=0.15)
    longitudinal_bar_count: int = Field(default=8, ge=4, le=32)
    longitudinal_variant: str = "T20"
    tie_dia_mm: float = Field(default=10.0, ge=6.0, le=16.0)
    tie_spacing_m: float = Field(default=0.15, gt=0.05, le=0.5)
    confinement_spacing_m: float = Field(default=0.10, gt=0.04, le=0.3)
    spiral_pitch_m: float = Field(default=0.075, gt=0.04, le=0.3)
    splice_mode: Literal["coupler", "lap", "continuous"] = "coupler"
    include_couplers: bool = True
    include_crossties: bool = True
    include_joint_hoops: bool = False
    include_spacers: bool = True
    concrete_grade: str = "M40"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "moderate"
    seismic_zone: str = "III"
    max_aggregate_mm: float = Field(default=20.0, gt=5.0, le=50.0)
    vibrator_needle_mm: float = Field(default=50.0, gt=20.0, le=100.0)
    required_ast_mm2: float | None = None
    has_structural_analysis_forces: bool = False


class ReinforcedSlabSpec(BaseModel):
    assembly_id: str = "rc-slab-01"
    name: str = "RC Two-Way Slab"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 3.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_x_m: float = Field(default=5.0, gt=0.5, le=40.0)
    width_y_m: float = Field(default=4.0, gt=0.5, le=40.0)
    thickness_m: float = Field(default=0.22, gt=0.1, le=2.0)
    cover_m: float = Field(default=0.025, ge=0.015, le=0.1)
    bar_variant: str = "T12"
    spacing_x_m: float = Field(default=0.18, gt=0.08, le=0.5)
    spacing_y_m: float = Field(default=0.18, gt=0.08, le=0.5)
    include_top_mat: bool = True
    include_edge_u_bars: bool = True
    include_bar_chairs: bool = True
    concrete_grade: str = "M30"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "mild"
    seismic_zone: str = "III"
    max_aggregate_mm: float = Field(default=20.0, gt=5.0, le=50.0)
    required_ast_mm2: float | None = None
    has_structural_analysis_forces: bool = False


class ReinforcedPileCapSpec(BaseModel):
    assembly_id: str = "rc-pcap-01"
    name: str = "RC Pile Cap"
    origin_m: tuple[float, float, float] = (0.0, 0.0, -0.6)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_x_m: float = Field(default=2.6, gt=0.6, le=20.0)
    width_y_m: float = Field(default=2.6, gt=0.6, le=20.0)
    depth_m: float = Field(default=1.0, gt=0.3, le=5.0)
    bottom_cover_m: float = Field(default=0.075, ge=0.04, le=0.15)
    side_cover_m: float = Field(default=0.05, ge=0.03, le=0.15)
    main_bar_variant: str = "T20"
    spacing_m: float = Field(default=0.18, gt=0.08, le=0.45)
    include_starter_dowels: bool = True
    starter_dowel_count: int = Field(default=4, ge=4, le=16)
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "severe"
    seismic_zone: str = "III"
    max_aggregate_mm: float = Field(default=20.0, gt=5.0, le=50.0)
    required_ast_mm2: float | None = None
    has_structural_analysis_forces: bool = False


class PrestressedGirderSpec(BaseModel):
    assembly_id: str = "pt-girder-01"
    name: str = "Prestressed Concrete Girder"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 4.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    span_m: float = Field(default=20.0, gt=2.0, le=60.0)
    width_m: float = Field(default=0.55, gt=0.2, le=3.0)
    depth_m: float = Field(default=1.40, gt=0.4, le=4.5)
    cover_m: float = Field(default=0.045, ge=0.025, le=0.15)
    tendon_count: int = Field(default=2, ge=1, le=6)
    tendon_variant: str = "12S15.7"
    duct_variant: str = "RND-85"
    drape_profile: Literal["parabolic", "harped", "straight"] = "parabolic"
    stirrup_spacing_m: float = Field(default=0.25, gt=0.08, le=0.6)
    stirrup_variant: str = "T12-380x680"
    include_opening: bool = False
    opening_offset_x_m: float = 0.0
    opening_dia_m: float = Field(default=0.25, gt=0.05, le=0.8)
    concrete_grade: str = "M50"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "severe"
    seismic_zone: str = "III"


class ConcreteJointInterfaceSpec(BaseModel):
    assembly_id: str = "joint-if-01"
    name: str = "Concrete Joint, Waterstop & Embed Interface"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    joint_length_m: float = Field(default=4.0, gt=0.4, le=40.0)
    slab_thickness_m: float = Field(default=0.25, gt=0.1, le=2.0)
    joint_type: Literal["expansion", "construction"] = "expansion"
    waterstop_variant: str = "PVC-CB-250"
    dowel_variant: str = "DWL-32x500"
    dowel_spacing_m: float = Field(default=0.30, gt=0.1, le=1.0)
    include_precast_embeds: bool = True
    host_component_id: str | None = None
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"


class ReinforcedShearWallSpec(BaseModel):
    assembly_id: str = "rc-swall-01"
    name: str = "RC Shear Wall w/ Boundary Elements"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 1.8)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_m: float = Field(default=3.6, gt=0.8, le=20.0)
    thickness_m: float = Field(default=0.30, gt=0.15, le=1.5)
    height_m: float = Field(default=3.6, gt=1.0, le=30.0)
    cover_m: float = Field(default=0.04, ge=0.025, le=0.12)
    curtain_bar_variant: str = "T12"
    curtain_spacing_m: float = Field(default=0.20, gt=0.08, le=0.45)
    boundary_bar_variant: str = "T20"
    boundary_tie_spacing_m: float = Field(default=0.10, gt=0.05, le=0.30)
    concrete_grade: str = "M40"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "moderate"
    seismic_zone: str = "III"
    has_structural_analysis_forces: bool = False


class ReinforcedPileSpec(BaseModel):
    assembly_id: str = "rc-pile-01"
    name: str = "RC Bored Pile / Drilled Shaft"
    origin_m: tuple[float, float, float] = (0.0, 0.0, -4.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    diameter_m: float = Field(default=0.80, gt=0.3, le=3.0)
    length_m: float = Field(default=8.0, gt=1.5, le=50.0)
    cover_m: float = Field(default=0.075, ge=0.05, le=0.15)
    longitudinal_bar_count: int = Field(default=10, ge=6, le=28)
    longitudinal_variant: str = "T25"
    head_spiral_pitch_m: float = Field(default=0.10, gt=0.05, le=0.25)
    main_spiral_pitch_m: float = Field(default=0.18, gt=0.08, le=0.35)
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "against_earth"
    seismic_zone: str = "III"
    has_structural_analysis_forces: bool = False


class ReinforcedFootingSpec(BaseModel):
    assembly_id: str = "rc-ftg-01"
    name: str = "RC Isolated Pad Footing"
    origin_m: tuple[float, float, float] = (0.0, 0.0, -0.4)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_x_m: float = Field(default=2.4, gt=0.6, le=12.0)
    width_y_m: float = Field(default=2.0, gt=0.6, le=12.0)
    depth_m: float = Field(default=0.55, gt=0.25, le=3.0)
    bottom_cover_m: float = Field(default=0.075, ge=0.05, le=0.15)
    side_cover_m: float = Field(default=0.05, ge=0.04, le=0.15)
    main_bar_variant: str = "T16"
    spacing_m: float = Field(default=0.15, gt=0.08, le=0.35)
    include_starter_dowels: bool = True
    starter_dowel_count: int = Field(default=8, ge=4, le=16)
    concrete_grade: str = "M30"
    rebar_grade: str = "Fe500D"
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    exposure_class: str = "against_earth"
    seismic_zone: str = "III"
    has_structural_analysis_forces: bool = False


def _member_model_payload(
    *,
    member_id: str,
    host_id: str,
    member_type: str,
    origin_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float],
    dims_mm: dict[str, float],
    concrete_grade: str,
    rebar_grade: str,
    code_profile: CodeProfile,
    cover_m: float,
    bottom_cover_m: float | None = None,
    exposure_class: str = "moderate",
    seismic_zone: str = "III",
    max_aggregate_mm: float = 20.0,
    vibrator_needle_mm: float = 50.0,
    required_ast_mm2: float | None = None,
    has_forces: bool = False,
) -> dict[str, Any]:
    cov_mm = round(cover_m * 1000.0, 1)
    bot_mm = round((bottom_cover_m if bottom_cover_m is not None else cover_m) * 1000.0, 1)
    model = ReinforcementMember(
        member_id=member_id,
        host_geometry_id=host_id,
        member_type=member_type,
        local_coordinate_system=LocalCoordinateSystem(origin_m=origin_m, rotation_deg=rotation_deg),
        section_dims_mm=dims_mm,
        concrete_material=concrete_grade,
        cover_by_face=CoverByFaceSpec(
            top_mm=cov_mm,
            bottom_mm=bot_mm,
            left_mm=cov_mm,
            right_mm=cov_mm,
            end_i_mm=cov_mm,
            end_j_mm=cov_mm,
            soil_mm=bot_mm if exposure_class == "against_earth" else None,
            exposure_class=exposure_class,
            casting_condition="against_ground" if exposure_class == "against_earth" else "formed",
            cover_reference_surface=code_profile.cover_reference_surface,
        ),
        code_profile_id=code_profile.profile_id,
        design_intent=DesignIntentStatus(
            has_structural_analysis_forces=bool(has_forces),
            required_ast_mm2=required_ast_mm2,
            seismic_zone=seismic_zone,
            seismic_ductility_required=str(seismic_zone).upper() not in ("NONE", "N/A", "0", "I"),
            concrete_grade=concrete_grade,
            rebar_grade=rebar_grade,
            max_aggregate_mm=max_aggregate_mm,
            vibrator_needle_mm=vibrator_needle_mm,
        ),
    )
    return model.model_dump(mode="json")


def _build_concrete_host(
    *,
    component_id: str,
    name: str,
    category: str,
    size_m: tuple[float, float, float],
    position_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float],
    grade: str,
    assembly_id: str,
    detailing_spec: dict[str, Any],
    reinforcement_model: dict[str, Any] | None = None,
    shape: Literal["box", "cylinder"] = "box",
) -> dict[str, Any]:
    sx, sy, sz = (round(float(v), 4) for v in size_m)
    vol = round(math.pi * (sx * 0.5) ** 2 * sz if shape == "cylinder" else sx * sy * sz, 5)
    mass = round(vol * 2450.0, 2)
    geom_meta: dict[str, Any] = {
        "profile": "concrete_member",
        "width_mm": round(sx * 1000.0, 1),
        "height_mm": round(sy * 1000.0, 1),
        "thickness_mm": round(sz * 1000.0, 1),
        "dimension_source": "standard_catalog",
    }
    if shape == "cylinder":
        geom_meta["diameter_mm"] = round(sx * 1000.0, 1)
        geom_meta["length_mm"] = round(sz * 1000.0, 1)
    univ = UniversalComponentProperties.model_validate(
        {
            "identity": {
                "component_id": component_id,
                "catalog_id": f"host.concrete.{category}",
                "family": "concrete_host",
                "variant": f"{grade}-{int(sx * 1000)}x{int(sy * 1000)}x{int(sz * 1000)}",
                "revision": 1,
            },
            "geometry": geom_meta,
            "material": {
                "material_id": f"concrete-{grade.lower()}",
                "family": "concrete",
                "grade": grade,
                "standard": "IS 456 / ACI 318",
                "density_kg_m3": 2450.0,
                "finish": f"Cast-in-place {grade} Concrete",
            },
            "placement": {
                "position_m": [round(float(v), 5) for v in position_m],
                "rotation_deg": [round(float(v), 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
                "snap_points": [
                    {"id": "host-center", "label": "Host Center", "role": "host_face", "local_m": [0.0, 0.0, 0.0], "normal_local": [0.0, 0.0, 1.0], "interface_type": "concrete_host"}
                ],
            },
            "connections": {
                "attachment_points": ["host-center"],
                "host_component_id": None,
                "compatible_interfaces": ["rebar_bar", "stirrup", "pt_duct", "precast_embed"],
                "constraints": [],
            },
            "engineering": {
                "standards": ["IS 456", "IS 13920", "ACI 318"],
                "source_type": "standard_catalog",
                "evidence": f"Parametric concrete host envelope ({grade})",
                "engineering_status": "catalog_standard_unverified_project",
            },
            "quantities": {
                "count": 1,
                "length_m": round(max(sx, sy, sz), 4),
                "area_m2": round(2.0 * (sx * sy + sy * sz + sx * sz), 4),
                "volume_m3": vol,
                "mass_kg": mass,
                "unit": "m3",
                "included": True,
            },
            "bim": {
                "ifc_entity": (
                    "IfcColumn" if "col" in category
                    else ("IfcSlab" if "slab" in category
                          else ("IfcWall" if "wall" in category
                                else ("IfcPile" if category == "piles"
                                      else ("IfcFooting" if "cap" in category or "foot" in category else "IfcBeam"))))
                ),
                "ifc_predefined_type": category.upper(),
                "properties": {"Grade": grade},
                "requested_lod": 350,
                "achieved_lod": 350,
                "uniformat_code": "B1010",
                "uniclass_code": "Ss_20_10",
            },
            "visualization": {
                "appearance": {"color": "#9BB3CC", "roughness": 0.74, "metalness": 0.0},
                "simplified_proxy": {"kind": "box", "size_m": [sx, sy, sz]},
                "xray_layer": {"structural_tier": "primary_structural_core", "layer_group": "Primary Structural Core"},
            },
            "construction": {
                "installation_stage": "concrete_casting",
                "assembly_id": assembly_id,
                "assembly_role": "host_concrete",
            },
        }
    )

    if shape == "cylinder":
        geometry = {
            "kind": "cylinder",
            "start": [0.0, 0.0, round(-sz * 0.5, 4)],
            "end": [0.0, 0.0, round(sz * 0.5, 4)],
            "radius_m": round(sx * 0.5, 4),
        }
    else:
        geometry = {"kind": "box", "size": [sx, sy, sz]}

    tier = "subsurface_foundation" if any(k in category for k in ("cap", "foot", "pile")) else ("decks_slabs" if "slab" in category else "primary_structural_core")
    layer_group = "Subsurface & Foundation" if tier == "subsurface_foundation" else ("Decks & Slabs" if tier == "decks_slabs" else "Primary Structural Core")
    meta: dict[str, Any] = {
        "source": "universal_detailing_catalog",
        "assembly_id": assembly_id,
        "assembly_role": "host_concrete",
        "detailing_spec": detailing_spec,
    }
    if reinforcement_model is not None:
        meta["reinforcement_model"] = reinforcement_model
    return {
        "id": f"{assembly_id}:host",
        "parent_id": None,
        "name": name,
        "category": category,
        "structural_tier": tier,
        "layer_group": layer_group,
        "material_family": "concrete",
        "visible": True,
        "locked": False,
        "geometry": geometry,
        "transform": {
            "position": [round(float(v), 5) for v in position_m],
            "rotation_deg": [round(float(v), 3) for v in rotation_deg],
            "scale": [1.0, 1.0, 1.0],
        },
        "material": {"name": f"{grade} Concrete", "color": "#9BB3CC", "roughness": 0.74, "metalness": 0.0},
        "quantity": {"included": True},
        "metadata": meta,
        "universal": univ.model_dump(mode="json"),
    }


def _bar_dia_from_variant(variant_id: str, fallback: float = 16.0) -> float:
    digits = ""
    for ch in variant_id.lstrip("TLRUC"):
        if ch.isdigit() or ch == ".":
            digits += ch
        elif digits:
            break
    try:
        return float(digits) if digits else fallback
    except ValueError:
        return fallback


def _symmetric_zone_stations(span_m: float, first_off: float, lo_m: float, so_m: float, mid_m: float) -> list[float]:
    """Build strictly symmetric confinement-zone stations at both ends plus mid-zone spacing."""
    half = span_m * 0.5
    s0 = -half + first_off
    s1 = half - first_off
    if s1 <= s0:
        return [0.0]
    lo_eff = min(lo_m, span_m * 0.38)
    z_i_end = min(0.0, -half + lo_eff)
    z_j_start = max(0.0, half - lo_eff)

    left_pts: list[float] = []
    cur = s0
    while cur <= z_i_end + 1e-4:
        left_pts.append(round(cur, 4))
        cur += so_m

    right_pts: list[float] = []
    cur_r = s1
    while cur_r >= z_j_start - 1e-4:
        right_pts.append(round(cur_r, 4))
        cur_r -= so_m
    right_pts.reverse()

    start_mid = (left_pts[-1] if left_pts else s0) + mid_m
    end_mid = (right_pts[0] if right_pts else s1) - 0.03
    mid_pts: list[float] = []
    cur_m = start_mid
    while cur_m <= end_mid:
        mid_pts.append(round(cur_m, 4))
        cur_m += mid_m

    merged: list[float] = []
    for p in left_pts + mid_pts + right_pts:
        if not merged or p - merged[-1] >= 0.03:
            merged.append(p)
    return merged


def _closed_rect_stirrup_with_135_hooks(
    half_y: float,
    half_z: float,
    hook_len_m: float,
    hook_corner_idx: int = 0,
    *,
    axis: Literal["X", "Z"] = "X",
) -> list[tuple[float, float, float]]:
    """Build closed stirrup/tie centerline with BOTH 135-deg seismic hook extensions at corner."""
    if axis == "X":
        corners = [(0.0, half_y, half_z), (0.0, -half_y, half_z), (0.0, -half_y, -half_z), (0.0, half_y, -half_z)]
    else:
        corners = [(half_y, half_z, 0.0), (-half_y, half_z, 0.0), (-half_y, -half_z, 0.0), (half_y, -half_z, 0.0)]
    c = corners[hook_corner_idx % 4]
    if axis == "X":
        sx = -1.0 if c[1] > 0 else 1.0
        sz = -1.0 if c[2] > 0 else 1.0
        inward_vec = (-0.006, sx * hook_len_m * 0.707, sz * hook_len_m * 0.707)
        end_vec = (0.006, sx * hook_len_m * 0.707, sz * hook_len_m * 0.707)
    else:
        sx = -1.0 if c[0] > 0 else 1.0
        sy = -1.0 if c[1] > 0 else 1.0
        inward_vec = (sx * hook_len_m * 0.707, sy * hook_len_m * 0.707, -0.006)
        end_vec = (sx * hook_len_m * 0.707, sy * hook_len_m * 0.707, 0.006)

    p_hook_start = (round(c[0] + inward_vec[0], 4), round(c[1] + inward_vec[1], 4), round(c[2] + inward_vec[2], 4))
    p_hook_end = (round(c[0] + end_vec[0], 4), round(c[1] + end_vec[1], 4), round(c[2] + end_vec[2], 4))
    ordered = [corners[(hook_corner_idx + k) % 4] for k in range(5)]
    return [p_hook_start, *ordered, p_hook_end]


def generate_reinforced_beam(spec: ReinforcedBeamSpec) -> dict[str, Any]:
    """Generate a reinforced beam with exact Appendix A cover, Ld hooks, dense 2d seismic stirrups & cover blocks."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="beam",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"length_mm": spec.span_m * 1000.0, "width_mm": spec.width_m * 1000.0, "depth_mm": spec.depth_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        max_aggregate_mm=spec.max_aggregate_mm,
        vibrator_needle_mm=spec.vibrator_needle_mm,
        required_ast_mm2=spec.required_ast_mm2,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.concrete_grade})",
        category="beams",
        size_m=(spec.span_m, spec.width_m, spec.depth_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "beam", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
    )
    components: list[dict[str, Any]] = [host]

    bot_dia = _bar_dia_from_variant(spec.bottom_bar_variant, 20.0)
    top_dia = _bar_dia_from_variant(spec.top_bar_variant, 16.0)
    stir_dia = _bar_dia_from_variant(spec.stirrup_variant, 10.0)
    stir_r_m = stir_dia / 2000.0
    bot_r_m = bot_dia / 2000.0
    top_r_m = top_dia / 2000.0

    # Appendix A surface-based cover: outer stirrup face at cover_m -> stirrup CL at cover_m + stir_dia/2
    cov = spec.cover_m
    half_x = max(0.1, spec.span_m * 0.5 - cov - bot_r_m)
    sy_stirrup = max(0.05, spec.width_m * 0.5 - cov - stir_r_m)
    sz_stirrup = max(0.06, spec.depth_m * 0.5 - cov - stir_r_m)
    half_y = max(0.035, spec.width_m * 0.5 - cov - stir_dia / 1000.0 - bot_r_m)
    z_bot_layer1 = -spec.depth_m * 0.5 + cov + stir_dia / 1000.0 + bot_r_m
    z_top = spec.depth_m * 0.5 - cov - stir_dia / 1000.0 - top_r_m
    vert_layer_step = (bot_dia / 1000.0) + max(0.015, bot_dia / 1000.0, (spec.max_aggregate_mm * 2.0 / 3.0) / 1000.0)

    ld_bot = compute_development_and_lap(
        profile=cp,
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        bar_dia_mm=bot_dia,
        stress_state="tension",
    )
    hook_leg_z = min(max(0.18, 10.0 * (bot_dia / 1000.0)), max(0.14, spec.depth_m - 2.0 * cov - 2.0 * stir_dia / 1000.0 - 0.04))

    per_layer = max(1, math.ceil(spec.bottom_bar_count / max(1, spec.bottom_bar_layers)))
    for i in range(spec.bottom_bar_count):
        layer_idx = i // per_layer
        pos_in_layer = i % per_layer
        row_cnt = min(per_layer, spec.bottom_bar_count - layer_idx * per_layer)
        ly = 0.0 if row_cnt == 1 else -half_y + (2.0 * half_y) * (pos_in_layer / (row_cnt - 1))
        lz = z_bot_layer1 + layer_idx * vert_layer_step
        pts = [
            (-half_x, 0.0, hook_leg_z),
            (-half_x, 0.0, 0.0),
            (half_x, 0.0, 0.0),
            (half_x, 0.0, hook_leg_z),
        ]
        components.append(
            build_detailing_component(
                "det.rebar.bent_l_u",
                component_id=f"{asm_id}:bot-bar-{i + 1}",
                variant_id=None,
                position_m=_translate_local(spec.origin_m, (0.0, ly, lz), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=pts,
                custom_dimensions={"diameter_mm": bot_dia, "shape_code": "21", "cover_m": cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="bottom_longitudinal_bar",
                parent_id=host_id,
                bar_mark="B-BM-01",
                shape_code="21",
                cover_m=cov,
                code_profile_id=cp.profile_id,
                zone_tag=f"layer_{layer_idx + 1}",
                development_length_mm=ld_bot["development_length_ld_mm"],
                assembly_order=1,
                name_override=f"Beam Bottom Bar {i + 1} L{layer_idx + 1} ({spec.bottom_bar_variant})",
            )
        )

    # Top hanger / flexural bars
    half_y_top = max(0.035, spec.width_m * 0.5 - cov - stir_dia / 1000.0 - top_r_m)
    for i in range(spec.top_bar_count):
        ly = 0.0 if spec.top_bar_count == 1 else -half_y_top + (2.0 * half_y_top) * (i / (spec.top_bar_count - 1))
        pts = [(-half_x, 0.0, 0.0), (half_x, 0.0, 0.0)]
        components.append(
            build_detailing_component(
                "det.rebar.longitudinal",
                component_id=f"{asm_id}:top-bar-{i + 1}",
                variant_id=spec.top_bar_variant,
                position_m=_translate_local(spec.origin_m, (0.0, ly, z_top), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=pts,
                custom_dimensions={"diameter_mm": top_dia, "shape_code": "00", "cover_m": cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="top_longitudinal_bar",
                parent_id=host_id,
                bar_mark="B-BM-02",
                shape_code="00",
                cover_m=cov,
                code_profile_id=cp.profile_id,
                assembly_order=3,
                name_override=f"Beam Top Bar {i + 1} ({spec.top_bar_variant})",
            )
        )

    # Side-face web steel when beam depth > code threshold (IS 456 750mm)
    if spec.depth_m * 1000.0 > cp.beam_side_face_web_depth_mm:
        for side_tag, sy_side in (("left", -half_y), ("right", half_y)):
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:side-web-{side_tag}",
                    variant_id="T12",
                    position_m=_translate_local(spec.origin_m, (0.0, sy_side, 0.0), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(-half_x, 0.0, 0.0), (half_x, 0.0, 0.0)],
                    custom_dimensions={"diameter_mm": 12.0, "shape_code": "00", "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="longitudinal_side_face",
                    parent_id=host_id,
                    bar_mark="B-BM-04",
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    assembly_order=2,
                    name_override=f"Beam Side-Face Web Bar ({side_tag})",
                )
            )

    # Stirrups: first stirrup <= 50mm from face, 2d plastic hinge end zones, dual 135-deg alternating hooks
    seis = compute_seismic_confinement_spec(
        profile=cp,
        member_type="beam",
        width_mm=spec.width_m * 1000.0,
        depth_mm=spec.depth_m * 1000.0,
        clear_span_or_height_mm=spec.span_m * 1000.0,
        cover_mm=cov * 1000.0,
        main_bar_dia_mm=bot_dia,
        tie_dia_mm=stir_dia,
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        seismic_zone=spec.seismic_zone,
    )
    confinement_len = min(spec.span_m * 0.35, float(seis["confinement_zone_length_mm"]) / 1000.0)
    first_off = max(0.045, min(0.05, cov + stir_r_m + 0.002))
    so_beam = min(spec.stirrup_end_spacing_m, float(seis["confinement_spacing_max_mm"]) / 1000.0)
    mid_beam = min(spec.stirrup_mid_spacing_m, float(seis["mid_zone_spacing_max_mm"]) / 1000.0)
    x_positions = _symmetric_zone_stations(spec.span_m, first_off, confinement_len, so_beam, mid_beam)

    hook_135 = max(0.075, float(seis["hook_tail_min_mm"]) / 1000.0)
    for idx, sx in enumerate(x_positions, start=1):
        dist_end = min(abs(sx + spec.span_m * 0.5), abs(spec.span_m * 0.5 - sx))
        z_tag = "end_confinement" if dist_end < confinement_len else "mid_span"
        stirrup_loop = _closed_rect_stirrup_with_135_hooks(sy_stirrup, sz_stirrup, hook_135, hook_corner_idx=(idx - 1) % 4, axis="X")
        components.append(
            build_detailing_component(
                "det.rebar.stirrup_closed",
                component_id=f"{asm_id}:stirrup-{idx}",
                variant_id=spec.stirrup_variant,
                position_m=_translate_local(spec.origin_m, (sx, 0.0, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=stirrup_loop,
                custom_dimensions={
                    "diameter_mm": stir_dia,
                    "width_mm": round(sy_stirrup * 2000.0, 1),
                    "height_mm": round(sz_stirrup * 2000.0, 1),
                    "cover_m": cov,
                    "hook_angle_deg": float(seis["hook_angle_deg"]),
                    "hook_length_mm": round(hook_135 * 1000.0, 1),
                },
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="shear_stirrup",
                parent_id=host_id,
                bar_mark="B-BM-03",
                shape_code="51",
                cover_m=cov,
                hook_angle_deg=float(seis["hook_angle_deg"]),
                hook_length_mm=round(hook_135 * 1000.0, 1),
                code_profile_id=cp.profile_id,
                zone_tag=z_tag,
                assembly_order=2,
                name_override=f"Beam Stirrup {idx} ({spec.stirrup_variant} · {z_tag})",
            )
        )

    if spec.include_cover_blocks:
        cb_z = -spec.depth_m * 0.5 + cov * 0.5
        for c_idx, bx in enumerate((-spec.span_m * 0.35, 0.0, spec.span_m * 0.35), start=1):
            components.append(
                build_detailing_component(
                    "det.cover.chair_spacer",
                    component_id=f"{asm_id}:cover-block-{c_idx}",
                    variant_id="BLOCK-50",
                    position_m=_translate_local(spec.origin_m, (bx, 0.0, cb_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    custom_dimensions={"thickness_mm": round(cov * 1000.0, 1)},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="cover_block",
                    parent_id=host_id,
                    name_override=f"Beam Cover Block {c_idx} ({int(cov * 1000)} mm)",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_column(spec: ReinforcedColumnSpec) -> dict[str, Any]:
    """Generate rectangular (135-deg ties + crossties + lo zones) or circular (helical spiral) RC column."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    host_size = (
        (spec.diameter_m, spec.diameter_m, spec.height_m)
        if spec.shape == "circular"
        else (spec.width_m, spec.depth_m, spec.height_m)
    )
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="column",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={
            "width_mm": (spec.diameter_m if spec.shape == "circular" else spec.width_m) * 1000.0,
            "depth_mm": (spec.diameter_m if spec.shape == "circular" else spec.depth_m) * 1000.0,
            "height_mm": spec.height_m * 1000.0,
        },
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        max_aggregate_mm=spec.max_aggregate_mm,
        vibrator_needle_mm=spec.vibrator_needle_mm,
        required_ast_mm2=spec.required_ast_mm2,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.shape}, {spec.concrete_grade})",
        category="columns",
        size_m=host_size,
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "column", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
        shape="cylinder" if spec.shape == "circular" else "box",
    )
    components: list[dict[str, Any]] = [host]

    bar_dia = _bar_dia_from_variant(spec.longitudinal_variant, 20.0)
    tie_dia = float(spec.tie_dia_mm)
    cov = spec.cover_m
    tie_r_m = tie_dia / 2000.0
    bar_r_m = bar_dia / 2000.0
    z_bot = -spec.height_m * 0.5 + cov + bar_r_m
    z_top = spec.height_m * 0.5 - cov - bar_r_m

    # Appendix A surface-based cover offsets
    bar_coords: list[tuple[float, float]] = []
    if spec.shape == "circular":
        r_cage = max(0.06, spec.diameter_m * 0.5 - cov - tie_dia / 1000.0 - bar_r_m)
        for i in range(spec.longitudinal_bar_count):
            ang = 2.0 * math.pi * i / spec.longitudinal_bar_count
            bar_coords.append((round(r_cage * math.cos(ang), 4), round(r_cage * math.sin(ang), 4)))
    else:
        hx = max(0.06, spec.width_m * 0.5 - cov - tie_dia / 1000.0 - bar_r_m)
        hy = max(0.06, spec.depth_m * 0.5 - cov - tie_dia / 1000.0 - bar_r_m)
        bar_coords.extend([(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)])
        extra = spec.longitudinal_bar_count - 4
        if extra >= 2:
            bar_coords.extend([(0.0, -hy), (0.0, hy)])
        if extra >= 4:
            bar_coords.extend([(-hx, 0.0), (hx, 0.0)])
        rem = spec.longitudinal_bar_count - len(bar_coords)
        if rem > 0:
            # Distribute additional perimeter bars cleanly along X & Y faces
            per_pair = max(1, rem // 4)
            for k in range(1, per_pair + 1):
                if len(bar_coords) >= spec.longitudinal_bar_count:
                    break
                frac = k / (per_pair + 1)
                for candidate in ((-hx + frac * hx, -hy), (hx - frac * hx, hy)):
                    if len(bar_coords) < spec.longitudinal_bar_count:
                        bar_coords.append((round(candidate[0], 4), round(candidate[1], 4)))

    ld_col = compute_development_and_lap(
        profile=cp,
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        bar_dia_mm=bar_dia,
        stress_state="compression",
    )

    min_dm_mm = cp.mandrel.inner_mandrel_diameter_mm(bar_dia, is_stirrup_or_tie=False)
    min_hook_mm = (0.5 * min_dm_mm + 0.5 * bar_dia) * 1.05 + cp.mandrel.min_straight_before_bend_d * bar_dia + 20.0
    min_hook_m = min_hook_mm / 1000.0
    for idx, (lx, ly) in enumerate(bar_coords, start=1):
        out_r = math.hypot(lx, ly) or 1.0
        ux, uy = lx / out_r, ly / out_r
        hook_len = min(0.24, max(min_hook_m, out_r * 0.72))
        z_bot_bar = z_bot + ((idx % 2) * bar_r_m * 2.2 if abs(lx) < 1e-3 or abs(ly) < 1e-3 else 0.0)
        pts = [(-ux * hook_len, -uy * hook_len, z_bot_bar), (0.0, 0.0, z_bot_bar), (0.0, 0.0, z_top)]
        components.append(
            build_detailing_component(
                "det.rebar.bent_l_u",
                component_id=f"{asm_id}:col-bar-{idx}",
                variant_id=None,
                position_m=_translate_local(spec.origin_m, (lx, ly, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=pts,
                custom_dimensions={"diameter_mm": bar_dia, "shape_code": "11", "cover_m": cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="column_longitudinal_bar",
                parent_id=host_id,
                bar_mark="B-COL-01",
                shape_code="11",
                cover_m=cov,
                code_profile_id=cp.profile_id,
                development_length_mm=ld_col["development_length_ld_mm"],
                assembly_order=1,
                name_override=f"Column Main Bar {idx} ({spec.longitudinal_variant})",
            )
        )
        # Stagger splices across two elevations in mid-half height (never all in one section / never inside lo!)
        if spec.include_couplers:
            stagger_z = -0.32 if (idx % 2 == 1) else 0.32
            if spec.height_m < 1.6:
                stagger_z = 0.0
            components.append(
                build_detailing_component(
                    "det.splice.mechanical_coupler",
                    component_id=f"{asm_id}:coupler-{idx}",
                    variant_id=f"CPL-{spec.longitudinal_variant}" if spec.longitudinal_variant in ("T16", "T20", "T25", "T32") else "CPL-T20",
                    position_m=_translate_local(spec.origin_m, (lx, ly, stagger_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    custom_dimensions={"diameter_mm": bar_dia},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="rebar_coupler",
                    parent_id=host_id,
                    coupler_class="Type 2 Seismic",
                    code_profile_id=cp.profile_id,
                    zone_tag="mid_height_stagger",
                    name_override=f"Column Coupler {idx} (Stagger z={stagger_z:+.2f}m)",
                )
            )

    seis = compute_seismic_confinement_spec(
        profile=cp,
        member_type="column",
        width_mm=(spec.diameter_m if spec.shape == "circular" else spec.width_m) * 1000.0,
        depth_mm=(spec.diameter_m if spec.shape == "circular" else spec.depth_m) * 1000.0,
        clear_span_or_height_mm=spec.height_m * 1000.0,
        cover_mm=cov * 1000.0,
        main_bar_dia_mm=bar_dia,
        tie_dia_mm=tie_dia,
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        seismic_zone=spec.seismic_zone,
        longitudinal_bar_coords_mm=[(x * 1000.0, y * 1000.0) for x, y in bar_coords],
    )

    if spec.shape == "circular":
        # Centerline of spiral sits at cover + tie_dia/2 from outer concrete radius (Appendix A)
        r_sp = max(0.07, spec.diameter_m * 0.5 - cov - tie_r_m)
        spiral_len = max(0.3, z_top - z_bot)
        eff_pitch = min(spec.spiral_pitch_m, float(seis["confinement_spacing_max_mm"]) / 1000.0)
        turns = max(2.0, spiral_len / eff_pitch)
        steps = int(round(turns * 12))
        spiral_pts = []
        for s_i in range(steps + 1):
            t = s_i / steps
            ang = t * turns * 2.0 * math.pi
            spiral_pts.append((round(r_sp * math.cos(ang), 4), round(r_sp * math.sin(ang), 4), round(z_bot + t * spiral_len, 4)))
        components.append(
            build_detailing_component(
                "det.rebar.spiral_helical",
                component_id=f"{asm_id}:spiral-cage",
                variant_id="T10-D500-P100",
                position_m=spec.origin_m,
                rotation_deg=spec.rotation_deg,
                centerline_m=spiral_pts,
                custom_dimensions={"diameter_mm": tie_dia, "outer_diameter_mm": round(r_sp * 2000.0, 1), "pitch_x_mm": round(eff_pitch * 1000.0, 1), "cover_m": cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="helical_spiral",
                parent_id=host_id,
                bar_mark="B-COL-02",
                shape_code="77",
                cover_m=cov,
                code_profile_id=cp.profile_id,
                name_override="Column Helical Spiral (Shape 77)",
            )
        )
    else:
        # Appendix A exact tie CL offset = width/2 - cover - tie_dia/2
        tx_tie = max(0.07, spec.width_m * 0.5 - cov - tie_r_m)
        ty_tie = max(0.07, spec.depth_m * 0.5 - cov - tie_r_m)
        hook_135 = max(0.075, float(seis["hook_tail_min_mm"]) / 1000.0)
        lo_m = min(spec.height_m * 0.35, float(seis["confinement_zone_length_mm"]) / 1000.0)
        so_m = min(spec.confinement_spacing_m, float(seis["confinement_spacing_max_mm"]) / 1000.0)
        mid_m = min(spec.tie_spacing_m, float(seis["mid_zone_spacing_max_mm"]) / 1000.0)
        first_off = max(0.045, min(0.05, cov + tie_r_m + 0.002))

        z_levels = _symmetric_zone_stations(spec.height_m, first_off, lo_m, so_m, mid_m)

        # Identify mid-face bar crossties if >= 8 bars or required by code
        hx = max(0.06, spec.width_m * 0.5 - cov - tie_dia / 1000.0 - bar_r_m)
        hy = max(0.06, spec.depth_m * 0.5 - cov - tie_dia / 1000.0 - bar_r_m)
        needs_ct = bool(spec.include_crossties and (seis.get("crossties_required") or len(bar_coords) >= 8))

        for t_idx, zc in enumerate(z_levels, start=1):
            dist_end = min(abs(zc + spec.height_m * 0.5), abs(spec.height_m * 0.5 - zc))
            z_tag = "end_confinement" if dist_end <= lo_m else "mid_height"
            tie_loop = _closed_rect_stirrup_with_135_hooks(tx_tie, ty_tie, hook_135, hook_corner_idx=(t_idx - 1) % 4, axis="Z")
            components.append(
                build_detailing_component(
                    "det.rebar.stirrup_closed",
                    component_id=f"{asm_id}:tie-{t_idx}",
                    variant_id="T10-280x500",
                    position_m=_translate_local(spec.origin_m, (0.0, 0.0, zc), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=tie_loop,
                    custom_dimensions={"diameter_mm": tie_dia, "width_mm": round(tx_tie * 2000.0, 1), "height_mm": round(ty_tie * 2000.0, 1), "cover_m": cov, "hook_angle_deg": float(seis["hook_angle_deg"]), "hook_length_mm": round(hook_135 * 1000.0, 1)},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="column_tie",
                    parent_id=host_id,
                    bar_mark="B-COL-02",
                    shape_code="51",
                    cover_m=cov,
                    hook_angle_deg=float(seis["hook_angle_deg"]),
                    hook_length_mm=round(hook_135 * 1000.0, 1),
                    code_profile_id=cp.profile_id,
                    zone_tag=z_tag,
                    assembly_order=2,
                    name_override=f"Column Tie {t_idx} (T{int(tie_dia)} · 135° · {z_tag})",
                )
            )
            if needs_ct and t_idx % 2 == 1:
                hk = hook_135 * 0.707
                # Step crosstie toward member interior by 12 mm so it never encroaches into end concrete cover
                ct_z_off = -0.012 if zc > 0 else 0.012
                ct_pts_x = [(-tx_tie + hk, -hk, 0.0), (-tx_tie, 0.0, 0.0), (tx_tie, 0.0, 0.0), (tx_tie - hk, hk, 0.0)]
                components.append(
                    build_detailing_component(
                        "det.rebar.bent_l_u",
                        component_id=f"{asm_id}:crosstie-x-{t_idx}",
                        variant_id=None,
                        position_m=_translate_local(spec.origin_m, (0.0, 0.0, zc + ct_z_off), spec.rotation_deg),
                        rotation_deg=spec.rotation_deg,
                        centerline_m=ct_pts_x,
                        custom_dimensions={"diameter_mm": tie_dia, "shape_code": "12", "cover_m": cov, "hook_angle_deg": 135.0, "hook_length_mm": round(hook_135 * 1000.0, 1)},
                        host_component_id=host_id,
                        assembly_id=asm_id,
                        assembly_role="crosstie",
                        parent_id=host_id,
                        bar_mark="B-COL-03",
                        shape_code="12",
                        cover_m=cov,
                        hook_angle_deg=135.0,
                        hook_length_mm=round(hook_135 * 1000.0, 1),
                        code_profile_id=cp.profile_id,
                        zone_tag=z_tag,
                        assembly_order=2,
                        name_override=f"Column Crosstie X-{t_idx}",
                    )
                )

    if spec.include_spacers:
        sp_x = (spec.diameter_m * 0.5 - cov * 0.5) if spec.shape == "circular" else (spec.width_m * 0.5 - cov * 0.5)
        for s_idx, sz in enumerate((-spec.height_m * 0.25, spec.height_m * 0.25), start=1):
            components.append(
                build_detailing_component(
                    "det.cover.chair_spacer",
                    component_id=f"{asm_id}:spacer-{s_idx}",
                    variant_id="WHEEL-40",
                    position_m=_translate_local(spec.origin_m, (sp_x, 0.0, sz), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="wheel_spacer",
                    parent_id=host_id,
                    name_override=f"Column Wheel Spacer {s_idx}",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_slab(spec: ReinforcedSlabSpec) -> dict[str, Any]:
    """Generate a two-way RC slab with bottom & top mats, edge U-hairpins, and top-mesh bar chairs."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="slab",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"length_mm": spec.length_x_m * 1000.0, "width_mm": spec.width_y_m * 1000.0, "depth_mm": spec.thickness_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        max_aggregate_mm=spec.max_aggregate_mm,
        required_ast_mm2=spec.required_ast_mm2,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.concrete_grade})",
        category="slabs",
        size_m=(spec.length_x_m, spec.width_y_m, spec.thickness_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "slab", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
    )
    components: list[dict[str, Any]] = [host]
    dia = _bar_dia_from_variant(spec.bar_variant, 12.0)
    d_m = dia / 1000.0
    cov = spec.cover_m
    hx = max(0.1, spec.length_x_m * 0.5 - cov - d_m * 0.5)
    hy = max(0.1, spec.width_y_m * 0.5 - cov - d_m * 0.5)
    z_bot_x = -spec.thickness_m * 0.5 + cov + d_m * 0.5
    z_bot_y = z_bot_x + d_m
    z_top_x = spec.thickness_m * 0.5 - cov - d_m * 0.5
    z_top_y = z_top_x - d_m

    def add_mat(prefix: str, z_x: float, z_y: float, mark_x: str, mark_y: str) -> None:
        ny = max(2, int(round((2.0 * hy) / spec.spacing_y_m)) + 1)
        for i in range(ny):
            ly = -hy + (2.0 * hy) * (i / (ny - 1))
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:{prefix}-x-{i + 1}",
                    variant_id=spec.bar_variant,
                    position_m=_translate_local(spec.origin_m, (0.0, ly, z_x), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(-hx, 0.0, 0.0), (hx, 0.0, 0.0)],
                    custom_dimensions={"diameter_mm": dia, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role=f"slab_{prefix}_x",
                    parent_id=host_id,
                    bar_mark=mark_x,
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"Slab {prefix.title()} X-Bar {i + 1}",
                )
            )
        nx = max(2, int(round((2.0 * hx) / spec.spacing_x_m)) + 1)
        for j in range(nx):
            lx = -hx + (2.0 * hx) * (j / (nx - 1))
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:{prefix}-y-{j + 1}",
                    variant_id=spec.bar_variant,
                    position_m=_translate_local(spec.origin_m, (lx, 0.0, z_y), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(0.0, -hy, 0.0), (0.0, hy, 0.0)],
                    custom_dimensions={"diameter_mm": dia, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role=f"slab_{prefix}_y",
                    parent_id=host_id,
                    bar_mark=mark_y,
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"Slab {prefix.title()} Y-Bar {j + 1}",
                )
            )

    add_mat("bot", z_bot_x, z_bot_y, "B-SLB-01", "B-SLB-02")
    if spec.include_top_mat:
        add_mat("top", z_top_x, z_top_y, "B-SLB-03", "B-SLB-04")
        if spec.include_edge_u_bars:
            u_leg = min(0.6, spec.length_x_m * 0.25)
            for idx, side_x in enumerate((-hx, hx), start=1):
                s = 1.0 if side_x < 0 else -1.0
                components.append(
                    build_detailing_component(
                        "det.rebar.bent_l_u",
                        component_id=f"{asm_id}:edge-u-{idx}",
                        variant_id="U12-300x600",
                        position_m=_translate_local(spec.origin_m, (side_x, 0.0, 0.0), spec.rotation_deg),
                        rotation_deg=spec.rotation_deg,
                        centerline_m=[(s * u_leg, 0.0, z_bot_x), (0.0, 0.0, z_bot_x), (0.0, 0.0, z_top_x), (s * u_leg, 0.0, z_top_x)],
                        custom_dimensions={"diameter_mm": dia, "shape_code": "21", "cover_m": cov},
                        host_component_id=host_id,
                        assembly_id=asm_id,
                        assembly_role="edge_u_hairpin",
                        parent_id=host_id,
                        bar_mark="B-SLB-05",
                        shape_code="21",
                        cover_m=cov,
                        code_profile_id=cp.profile_id,
                        name_override=f"Slab Edge U-Hairpin {idx}",
                    )
                )
        if spec.include_bar_chairs:
            chair_h_mm = max(50.0, round((z_top_y - z_bot_x) * 1000.0, 1))
            for cx_idx, cx in enumerate((-hx * 0.5, hx * 0.5), start=1):
                for cy_idx, cy in enumerate((-hy * 0.5, hy * 0.5), start=1):
                    components.append(
                        build_detailing_component(
                            "det.cover.chair_spacer",
                            component_id=f"{asm_id}:chair-{cx_idx}x{cy_idx}",
                            variant_id="CHAIR-H125",
                            position_m=_translate_local(spec.origin_m, (cx, cy, 0.0), spec.rotation_deg),
                            rotation_deg=spec.rotation_deg,
                            custom_dimensions={"height_mm": chair_h_mm},
                            host_component_id=host_id,
                            assembly_id=asm_id,
                            assembly_role="top_mat_chair",
                            parent_id=host_id,
                            name_override=f"Top-Mesh Bar Chair {cx_idx}×{cy_idx}",
                        )
                    )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_pile_cap(spec: ReinforcedPileCapSpec) -> dict[str, Any]:
    """Generate a deep-cover RC pile cap with 90-deg hooked bottom/top mats & column starter dowels."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="pile_cap",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"length_mm": spec.length_x_m * 1000.0, "width_mm": spec.width_y_m * 1000.0, "depth_mm": spec.depth_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.side_cover_m,
        bottom_cover_m=spec.bottom_cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        max_aggregate_mm=spec.max_aggregate_mm,
        required_ast_mm2=spec.required_ast_mm2,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.concrete_grade})",
        category="pile_caps",
        size_m=(spec.length_x_m, spec.width_y_m, spec.depth_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "pile_cap", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
    )
    components: list[dict[str, Any]] = [host]
    dia = _bar_dia_from_variant(spec.main_bar_variant, 20.0)
    d_m = dia / 1000.0
    b_cov = spec.bottom_cover_m
    s_cov = spec.side_cover_m
    hx = max(0.15, spec.length_x_m * 0.5 - s_cov - d_m * 0.5)
    hy = max(0.15, spec.width_y_m * 0.5 - s_cov - d_m * 0.5)
    z_bot = -spec.depth_m * 0.5 + b_cov + d_m * 0.5
    z_top = spec.depth_m * 0.5 - s_cov - 0.008
    bob_up = max(0.2, min(spec.depth_m - b_cov - s_cov - d_m, 16.0 * d_m))

    ny = max(2, int(round((2.0 * hy) / spec.spacing_m)) + 1)
    for i in range(ny):
        ly = -hy + (2.0 * hy) * (i / (ny - 1))
        components.append(
            build_detailing_component(
                "det.rebar.bent_l_u",
                component_id=f"{asm_id}:bot-x-{i + 1}",
                variant_id=None,
                position_m=_translate_local(spec.origin_m, (0.0, ly, z_bot), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(-hx, 0.0, bob_up), (-hx, 0.0, 0.0), (hx, 0.0, 0.0), (hx, 0.0, bob_up)],
                custom_dimensions={"diameter_mm": dia, "shape_code": "21", "cover_m": b_cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="pile_cap_bottom_x",
                parent_id=host_id,
                bar_mark="B-FND-01",
                shape_code="21",
                cover_m=b_cov,
                code_profile_id=cp.profile_id,
                name_override=f"Pile Cap Bottom U-Bar X{i + 1}",
            )
        )
    nx = max(2, int(round((2.0 * hx) / spec.spacing_m)) + 1)
    for j in range(nx):
        lx = -hx + (2.0 * hx) * (j / (nx - 1))
        components.append(
            build_detailing_component(
                "det.rebar.bent_l_u",
                component_id=f"{asm_id}:bot-y-{j + 1}",
                variant_id=None,
                position_m=_translate_local(spec.origin_m, (lx, 0.0, z_bot + d_m), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(0.0, -hy, bob_up), (0.0, -hy, 0.0), (0.0, hy, 0.0), (0.0, hy, bob_up)],
                custom_dimensions={"diameter_mm": dia, "shape_code": "21", "cover_m": b_cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="pile_cap_bottom_y",
                parent_id=host_id,
                bar_mark="B-FND-02",
                shape_code="21",
                cover_m=b_cov,
                code_profile_id=cp.profile_id,
                name_override=f"Pile Cap Bottom U-Bar Y{j + 1}",
            )
        )

    for i in range(max(2, ny // 2)):
        ly = -hy + (2.0 * hy) * (i / max(1, (ny // 2) - 1))
        components.append(
            build_detailing_component(
                "det.rebar.longitudinal",
                component_id=f"{asm_id}:top-x-{i + 1}",
                variant_id="T16",
                position_m=_translate_local(spec.origin_m, (0.0, ly, z_top), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(-hx, 0.0, 0.0), (hx, 0.0, 0.0)],
                custom_dimensions={"diameter_mm": 16.0, "cover_m": s_cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="pile_cap_top_x",
                parent_id=host_id,
                bar_mark="B-FND-03",
                shape_code="00",
                cover_m=s_cov,
                code_profile_id=cp.profile_id,
                name_override=f"Pile Cap Top Bar X{i + 1}",
            )
        )

    if spec.include_starter_dowels:
        ld_starter = compute_development_and_lap(
            profile=cp,
            concrete_grade=spec.concrete_grade,
            rebar_grade=spec.rebar_grade,
            bar_dia_mm=20.0,
            stress_state="compression",
        )
        protrude_m = max(0.75, float(ld_starter["lap_length_mm"]) / 1000.0)
        r_dowel = min(0.22, min(hx, hy) * 0.45)
        for s_idx in range(spec.starter_dowel_count):
            ang = 2.0 * math.pi * s_idx / spec.starter_dowel_count + math.pi / 4.0
            sx, sy = r_dowel * math.cos(ang), r_dowel * math.sin(ang)
            components.append(
                build_detailing_component(
                    "det.rebar.bent_l_u",
                    component_id=f"{asm_id}:starter-{s_idx + 1}",
                    variant_id="L20-1500x500",
                    position_m=_translate_local(spec.origin_m, (sx, sy, 0.0), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(0.30 * math.cos(ang), 0.30 * math.sin(ang), z_bot + 0.045), (0.0, 0.0, z_bot + 0.045), (0.0, 0.0, spec.depth_m * 0.5 + protrude_m)],
                    custom_dimensions={"diameter_mm": 20.0, "shape_code": "11", "cover_m": b_cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="column_starter_dowel",
                    parent_id=host_id,
                    bar_mark="B-FND-04",
                    shape_code="11",
                    cover_m=b_cov,
                    code_profile_id=cp.profile_id,
                    lap_length_mm=ld_starter["lap_length_mm"],
                    development_length_mm=ld_starter["development_length_ld_mm"],
                    name_override=f"Column Starter L-Dowel {s_idx + 1}",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_prestressed_girder(spec: PrestressedGirderSpec) -> dict[str, Any]:
    """Generate a post-tensioned girder with curved PT ducts & tendons, anchorages, bursting spirals & shear stirrups."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="prestressed_girder",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"length_mm": spec.span_m * 1000.0, "width_mm": spec.width_m * 1000.0, "depth_mm": spec.depth_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.concrete_grade})",
        category="girders",
        size_m=(spec.span_m, spec.width_m, spec.depth_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "prestressed_girder", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
    )
    components: list[dict[str, Any]] = [host]
    cov = spec.cover_m
    half_x = spec.span_m * 0.5
    stir_dia = 12.0
    stir_r_m = stir_dia / 2000.0
    sz = max(0.15, spec.depth_m * 0.5 - cov - stir_r_m)
    sy = max(0.08, spec.width_m * 0.5 - cov - stir_r_m)

    for t_idx in range(spec.tendon_count):
        ly = 0.0 if spec.tendon_count == 1 else -sy * 0.42 + (0.84 * sy) * (t_idx / (spec.tendon_count - 1))
        z_anchor = -0.06 + 0.16 * (t_idx / max(1, spec.tendon_count - 1))
        # Ensure parabolic PT drape nadir clears bottom stirrup & corner hooks by >= 120 mm center-to-center
        max_ecc = max(0.08, min(spec.depth_m * 0.32, z_anchor - (-sz + 0.12)))
        steps = 16
        pts: list[tuple[float, float, float]] = []
        for s_i in range(steps + 1):
            u = s_i / steps
            lx = -half_x + u * spec.span_m
            if spec.drape_profile == "parabolic":
                lz = z_anchor - max_ecc * 4.0 * u * (1.0 - u)
            elif spec.drape_profile == "harped":
                k = min(1.0, abs(u - 0.5) / 0.25)
                lz = z_anchor - max_ecc * (1.0 - k) if abs(u - 0.5) <= 0.25 else z_anchor - max_ecc * (1.0 - (abs(u - 0.5) - 0.25) / 0.25)
            else:
                lz = z_anchor - max_ecc * 0.5
            pts.append((round(lx, 4), 0.0, round(lz, 4)))

        components.append(
            build_detailing_component(
                "det.pt.duct",
                component_id=f"{asm_id}:pt-duct-{t_idx + 1}",
                variant_id=spec.duct_variant,
                position_m=_translate_local(spec.origin_m, (0.0, ly, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=pts,
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="pt_duct",
                parent_id=host_id,
                name_override=f"PT Corrugated Duct {t_idx + 1} ({spec.duct_variant})",
            )
        )
        components.append(
            build_detailing_component(
                "det.pt.strand_tendon",
                component_id=f"{asm_id}:pt-tendon-{t_idx + 1}",
                variant_id=spec.tendon_variant,
                position_m=_translate_local(spec.origin_m, (0.0, ly, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=pts,
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="pt_tendon",
                parent_id=host_id,
                bar_mark="B-PT-TND",
                shape_code="98",
                name_override=f"PT Strand Bundle {t_idx + 1} ({spec.tendon_variant})",
            )
        )
        for side_tag, ex in (("left", -half_x), ("right", half_x)):
            s_dir = 1.0 if ex < 0 else -1.0
            components.append(
                build_detailing_component(
                    "det.pt.anchorage",
                    component_id=f"{asm_id}:anchor-{side_tag}-{t_idx + 1}",
                    variant_id="ANC-12S15",
                    position_m=_translate_local(spec.origin_m, (ex, ly, z_anchor), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role=f"pt_anchorage_{side_tag}",
                    parent_id=host_id,
                    name_override=f"PT Anchorage {side_tag.title()} #{t_idx + 1}",
                )
            )
            components.append(
                build_detailing_component(
                    "det.pt.anchorage",
                    component_id=f"{asm_id}:vent-{side_tag}-{t_idx + 1}",
                    variant_id="GROUT-VENT-25",
                    position_m=_translate_local(spec.origin_m, (ex + s_dir * 0.45, ly, z_anchor + 0.18), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(0.0, 0.0, 0.0), (0.0, 0.0, spec.depth_m * 0.5 - z_anchor)],
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="grout_vent",
                    parent_id=host_id,
                    name_override=f"PT Grout Vent {side_tag.title()} #{t_idx + 1}",
                )
            )
            turns = 4
            sp_steps = turns * 10
            sp_pts = []
            for k in range(sp_steps + 1):
                u = k / sp_steps
                ang = u * turns * 2.0 * math.pi
                sp_pts.append((round(s_dir * (0.12 + u * 0.55), 4), round(0.14 * math.cos(ang), 4), round(0.14 * math.sin(ang), 4)))
            components.append(
                build_detailing_component(
                    "det.rebar.spiral_helical",
                    component_id=f"{asm_id}:bursting-{side_tag}-{t_idx + 1}",
                    variant_id="T10-D500-P100",
                    position_m=_translate_local(spec.origin_m, (ex, ly, z_anchor), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=sp_pts,
                    custom_dimensions={"diameter_mm": 12.0, "outer_diameter_mm": 280.0, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="pt_bursting_spiral",
                    parent_id=host_id,
                    bar_mark="B-PT-SP",
                    shape_code="77",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"PT Bursting Spiral {side_tag.title()} #{t_idx + 1}",
                )
            )

    seis_g = compute_seismic_confinement_spec(
        profile=cp,
        member_type="prestressed_girder",
        width_mm=spec.width_m * 1000.0,
        depth_mm=spec.depth_m * 1000.0,
        clear_span_or_height_mm=spec.span_m * 1000.0,
        cover_mm=cov * 1000.0,
        main_bar_dia_mm=20.0,
        tie_dia_mm=stir_dia,
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        seismic_zone=spec.seismic_zone,
    )
    lo_g = min(spec.span_m * 0.35, float(seis_g.get("confinement_zone_length_mm") or 1800.0) / 1000.0)
    so_g = min(spec.stirrup_spacing_m, float(seis_g.get("confinement_spacing_max_mm") or 100.0) / 1000.0)
    first_off_g = max(0.045, min(0.05, cov + stir_r_m + 0.002))
    hook_135 = max(0.12, float(seis_g.get("hook_tail_min_mm") or 120.0) / 1000.0)
    x_stations = _symmetric_zone_stations(spec.span_m, first_off_g, lo_g, so_g, spec.stirrup_spacing_m)
    st_idx = 0
    for x_cur in x_stations:
        if spec.include_opening and abs(x_cur - spec.opening_offset_x_m) < (spec.opening_dia_m * 0.5 + 0.08):
            continue
        st_idx += 1
        # Close 135-deg stirrup hooks in top compression flange corners (2, 3) clear of bottom PT tendon drapes
        stirrup_loop = _closed_rect_stirrup_with_135_hooks(sy, sz, hook_135, hook_corner_idx=2 + (st_idx % 2), axis="X")
        components.append(
            build_detailing_component(
                "det.rebar.stirrup_closed",
                component_id=f"{asm_id}:stirrup-{st_idx}",
                variant_id=spec.stirrup_variant,
                position_m=_translate_local(spec.origin_m, (round(x_cur, 4), 0.0, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=stirrup_loop,
                custom_dimensions={"diameter_mm": stir_dia, "width_mm": round(sy * 2000.0, 1), "height_mm": round(sz * 2000.0, 1), "cover_m": cov, "hook_angle_deg": 135.0, "hook_length_mm": round(hook_135 * 1000.0, 1)},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="girder_stirrup",
                parent_id=host_id,
                bar_mark="B-WEB-01",
                shape_code="51",
                cover_m=cov,
                hook_angle_deg=135.0,
                hook_length_mm=round(hook_135 * 1000.0, 1),
                code_profile_id=cp.profile_id,
                name_override=f"Girder Shear Stirrup {st_idx}",
            )
        )

    if spec.include_opening:
        op_x = spec.opening_offset_x_m
        op_z = 0.14
        r_op = spec.opening_dia_m * 0.5
        components.append(
            build_detailing_component(
                "det.opening.sleeve_blockout",
                component_id=f"{asm_id}:web-opening",
                variant_id="SLV-R250-400",
                position_m=_translate_local(spec.origin_m, (op_x, 0.0, op_z), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(0.0, -spec.width_m * 0.5, 0.0), (0.0, spec.width_m * 0.5, 0.0)],
                custom_dimensions={"diameter_mm": round(spec.opening_dia_m * 1000.0, 1), "length_mm": round(spec.width_m * 1000.0, 1)},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="opening_sleeve",
                parent_id=host_id,
                name_override=f"Web Opening Sleeve Ø{int(spec.opening_dia_m * 1000)} mm",
            )
        )
        trim_span = min(r_op + 0.30, max(0.20, sz - abs(op_z) - 0.02))
        for side_idx, (dz, tag, y_shift) in enumerate(((1.0, "diag-a", sy * 0.85), (-1.0, "diag-b", -sy * 0.85)), start=1):
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:trimmer-{tag}",
                    variant_id="T16",
                    position_m=_translate_local(spec.origin_m, (op_x, round(y_shift, 4), op_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(-trim_span, 0.0, -dz * trim_span), (trim_span, 0.0, dz * trim_span)],
                    custom_dimensions={"diameter_mm": 16.0, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="opening_trimmer",
                    parent_id=host_id,
                    bar_mark="B-DIA-01",
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"Opening Trimmer Bar {side_idx}",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_shear_wall(spec: ReinforcedShearWallSpec) -> dict[str, Any]:
    """Generate a ductile RC shear wall with double-curtain web reinforcement & confined end boundary elements."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="shear_wall",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"length_mm": spec.length_m * 1000.0, "width_mm": spec.thickness_m * 1000.0, "depth_mm": spec.height_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} ({spec.concrete_grade})",
        category="walls",
        size_m=(spec.length_m, spec.thickness_m, spec.height_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "shear_wall", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
    )
    components: list[dict[str, Any]] = [host]
    cov = spec.cover_m
    curt_d = _bar_dia_from_variant(spec.curtain_bar_variant, 12.0)
    be_d = _bar_dia_from_variant(spec.boundary_bar_variant, 20.0)
    tie_d = 10.0
    hy_curt = max(0.03, spec.thickness_m * 0.5 - cov - tie_d / 1000.0 - curt_d / 2000.0)
    hx = max(0.15, spec.length_m * 0.5 - cov - tie_d / 1000.0 - be_d / 2000.0)
    hz = max(0.2, spec.height_m * 0.5 - cov - be_d / 2000.0)
    be_len = max(0.45, min(spec.length_m * 0.25, 0.2 * spec.length_m))

    # End boundary elements (confined hoops + vertical bars)
    for end_tag, sign in (("left", -1.0), ("right", 1.0)):
        cx_be = sign * (spec.length_m * 0.5 - be_len * 0.5)
        bx_half = max(0.08, be_len * 0.5 - cov - tie_d / 1000.0 - be_d / 2000.0)
        by_half = max(0.04, spec.thickness_m * 0.5 - cov - tie_d / 1000.0 - be_d / 2000.0)
        for bi, (bx, by) in enumerate(((-bx_half, -by_half), (bx_half, -by_half), (bx_half, by_half), (-bx_half, by_half)), start=1):
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:be-{end_tag}-v{bi}",
                    variant_id=spec.boundary_bar_variant,
                    position_m=_translate_local(spec.origin_m, (cx_be + bx, by, 0.0), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(0.0, 0.0, -hz), (0.0, 0.0, hz)],
                    custom_dimensions={"diameter_mm": be_d, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="boundary_vertical",
                    parent_id=host_id,
                    bar_mark="B-SHR-01",
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    zone_tag="boundary_element",
                    name_override=f"Wall Boundary Vertical {end_tag.title()} #{bi}",
                )
            )
        tx_b = max(0.08, be_len * 0.5 - cov - tie_d / 2000.0)
        ty_b = max(0.04, spec.thickness_m * 0.5 - cov - tie_d / 2000.0)
        n_ties = max(4, int(round((2.0 * hz) / spec.boundary_tie_spacing_m)) + 1)
        for ti in range(n_ties):
            zc = -hz + 0.05 + max(0.1, 2.0 * hz - 0.1) * (ti / max(1, n_ties - 1))
            tie_loop = _closed_rect_stirrup_with_135_hooks(tx_b, ty_b, max(0.10, 10.0 * tie_d / 1000.0), hook_corner_idx=ti % 4, axis="Z")
            components.append(
                build_detailing_component(
                    "det.rebar.stirrup_closed",
                    component_id=f"{asm_id}:be-{end_tag}-tie{ti + 1}",
                    variant_id="T10-280x500",
                    position_m=_translate_local(spec.origin_m, (cx_be, 0.0, zc), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=tie_loop,
                    custom_dimensions={"diameter_mm": tie_d, "width_mm": round(tx_b * 2000.0, 1), "height_mm": round(ty_b * 2000.0, 1), "cover_m": cov, "hook_angle_deg": 135.0, "hook_length_mm": 100.0},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="boundary_tie",
                    parent_id=host_id,
                    bar_mark="B-SHR-02",
                    shape_code="51",
                    cover_m=cov,
                    hook_angle_deg=135.0,
                    hook_length_mm=100.0,
                    code_profile_id=cp.profile_id,
                    zone_tag="boundary_element",
                    name_override=f"Wall Boundary Hoop {end_tag.title()} #{ti + 1}",
                )
            )

    # Double web curtain vertical & horizontal bars
    web_span = max(0.3, (spec.length_m - 2.0 * be_len))
    n_web_v = max(2, int(round(web_span / spec.curtain_spacing_m)) + 1)
    n_web_h = max(3, int(round((2.0 * hz) / spec.curtain_spacing_m)) + 1)
    for face_tag, fy_off in (("front", -hy_curt), ("back", hy_curt)):
        for vi in range(n_web_v):
            vx = -web_span * 0.5 + web_span * (vi / max(1, n_web_v - 1))
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:curt-{face_tag}-v{vi + 1}",
                    variant_id=spec.curtain_bar_variant,
                    position_m=_translate_local(spec.origin_m, (vx, fy_off, 0.0), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(0.0, 0.0, -hz), (0.0, 0.0, hz)],
                    custom_dimensions={"diameter_mm": curt_d, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="curtain_vertical",
                    parent_id=host_id,
                    bar_mark="B-SHR-03",
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"Wall Web Curtain Vertical {face_tag} #{vi + 1}",
                )
            )
        for hi in range(n_web_h):
            hz_cur = -hz + 0.05 + max(0.1, 2.0 * hz - 0.1) * (hi / max(1, n_web_h - 1))
            components.append(
                build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{asm_id}:curt-{face_tag}-h{hi + 1}",
                    variant_id=spec.curtain_bar_variant,
                    position_m=_translate_local(spec.origin_m, (0.0, fy_off, hz_cur), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    centerline_m=[(-hx, 0.0, 0.0), (hx, 0.0, 0.0)],
                    custom_dimensions={"diameter_mm": curt_d, "cover_m": cov},
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="curtain_horizontal",
                    parent_id=host_id,
                    bar_mark="B-SHR-04",
                    shape_code="00",
                    cover_m=cov,
                    code_profile_id=cp.profile_id,
                    name_override=f"Wall Web Curtain Horizontal {face_tag} #{hi + 1}",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_pile(spec: ReinforcedPileSpec) -> dict[str, Any]:
    """Generate a bored cast-in-situ concrete pile cage with head confinement spiral, main spiral & centralizers."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = f"{asm_id}:host"
    rmodel = _member_model_payload(
        member_id=asm_id,
        host_id=host_id,
        member_type="pile",
        origin_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        dims_mm={"width_mm": spec.diameter_m * 1000.0, "depth_mm": spec.diameter_m * 1000.0, "height_mm": spec.length_m * 1000.0},
        concrete_grade=spec.concrete_grade,
        rebar_grade=spec.rebar_grade,
        code_profile=cp,
        cover_m=spec.cover_m,
        exposure_class=spec.exposure_class,
        seismic_zone=spec.seismic_zone,
        has_forces=spec.has_structural_analysis_forces,
    )
    host = _build_concrete_host(
        component_id=host_id,
        name=f"{spec.name} (Ø{int(spec.diameter_m * 1000)} mm · {spec.concrete_grade})",
        category="piles",
        size_m=(spec.diameter_m, spec.diameter_m, spec.length_m),
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        grade=spec.concrete_grade,
        assembly_id=asm_id,
        detailing_spec={"kind": "pile", **spec.model_dump(mode="json")},
        reinforcement_model=rmodel,
        shape="cylinder",
    )
    components: list[dict[str, Any]] = [host]
    cov = spec.cover_m
    bar_d = _bar_dia_from_variant(spec.longitudinal_variant, 25.0)
    sp_d = 10.0
    r_main = max(0.08, spec.diameter_m * 0.5 - cov - sp_d / 1000.0 - bar_d / 2000.0)
    z_bot = -spec.length_m * 0.5 + cov + 0.05
    z_top = spec.length_m * 0.5 + 0.60  # starter embedment protruding into pile cap
    for bi in range(spec.longitudinal_bar_count):
        ang = 2.0 * math.pi * bi / spec.longitudinal_bar_count
        lx, ly = r_main * math.cos(ang), r_main * math.sin(ang)
        components.append(
            build_detailing_component(
                "det.rebar.longitudinal",
                component_id=f"{asm_id}:pile-bar-{bi + 1}",
                variant_id=spec.longitudinal_variant,
                position_m=_translate_local(spec.origin_m, (lx, ly, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(0.0, 0.0, z_bot), (0.0, 0.0, z_top)],
                custom_dimensions={"diameter_mm": bar_d, "cover_m": cov},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="starter_dowel",
                parent_id=host_id,
                bar_mark="B-PIL-01",
                shape_code="00",
                cover_m=cov,
                code_profile_id=cp.profile_id,
                name_override=f"Pile Main Bar {bi + 1} ({spec.longitudinal_variant})",
            )
        )
    r_sp = max(0.09, spec.diameter_m * 0.5 - cov - sp_d / 2000.0)
    sp_len = spec.length_m - 2.0 * cov
    turns = max(3.0, sp_len / spec.main_spiral_pitch_m)
    steps = min(140, int(round(turns * 10)))
    spiral_pts = []
    for s_i in range(steps + 1):
        u = s_i / steps
        ang = u * turns * 2.0 * math.pi
        spiral_pts.append((round(r_sp * math.cos(ang), 4), round(r_sp * math.sin(ang), 4), round(-spec.length_m * 0.5 + cov + u * sp_len, 4)))
    components.append(
        build_detailing_component(
            "det.rebar.spiral_helical",
            component_id=f"{asm_id}:pile-spiral",
            variant_id="T10-D500-P100",
            position_m=spec.origin_m,
            rotation_deg=spec.rotation_deg,
            centerline_m=spiral_pts,
            custom_dimensions={"diameter_mm": sp_d, "outer_diameter_mm": round(r_sp * 2000.0, 1), "pitch_x_mm": round(spec.main_spiral_pitch_m * 1000.0, 1), "cover_m": cov},
            host_component_id=host_id,
            assembly_id=asm_id,
            assembly_role="helical_spiral",
            parent_id=host_id,
            bar_mark="B-PIL-02",
            shape_code="77",
            cover_m=cov,
            code_profile_id=cp.profile_id,
            name_override="Pile Confinement Helical Spiral",
        )
    )
    return {"assembly_id": asm_id, "host_id": host_id, "components": components, "reinforcement_model": rmodel}


def generate_reinforced_footing(spec: ReinforcedFootingSpec) -> dict[str, Any]:
    """Generate an isolated pad footing with 75mm earth-cast cover, L-hooked mats & column starters."""
    pcap_res = generate_reinforced_pile_cap(
        ReinforcedPileCapSpec(
            assembly_id=spec.assembly_id,
            name=spec.name,
            origin_m=spec.origin_m,
            rotation_deg=spec.rotation_deg,
            length_x_m=spec.length_x_m,
            width_y_m=spec.width_y_m,
            depth_m=spec.depth_m,
            bottom_cover_m=spec.bottom_cover_m,
            side_cover_m=spec.side_cover_m,
            main_bar_variant=spec.main_bar_variant,
            spacing_m=spec.spacing_m,
            include_starter_dowels=spec.include_starter_dowels,
            starter_dowel_count=spec.starter_dowel_count,
            concrete_grade=spec.concrete_grade,
            rebar_grade=spec.rebar_grade,
            code_profile_id=spec.code_profile_id,
            exposure_class=spec.exposure_class,
            seismic_zone=spec.seismic_zone,
            has_structural_analysis_forces=spec.has_structural_analysis_forces,
        )
    )
    host = pcap_res["components"][0]
    host["category"] = "footings"
    host["metadata"]["detailing_spec"]["kind"] = "footing"
    host["metadata"]["reinforcement_model"]["member_type"] = "footing"
    return pcap_res


def generate_concrete_joint_interface(spec: ConcreteJointInterfaceSpec) -> dict[str, Any]:
    """Generate an expansion/construction concrete joint interface with waterstop, movement dowels & precast embeds."""
    cp = resolve_code_profile(spec.code_profile_id)
    asm_id = spec.assembly_id
    host_id = spec.host_component_id or f"{asm_id}:interface"
    components: list[dict[str, Any]] = []

    waterstop_variant = spec.waterstop_variant or ("PVC-CB-250" if spec.joint_type == "expansion" else "PVC-DB-200")
    components.append(
        build_detailing_component(
            "det.joint.waterstop",
            component_id=f"{asm_id}:waterstop",
            variant_id=waterstop_variant,
            position_m=spec.origin_m,
            rotation_deg=spec.rotation_deg,
            custom_dimensions={"length_mm": round(spec.joint_length_m * 1000.0, 1)},
            host_component_id=host_id,
            assembly_id=asm_id,
            assembly_role="joint_waterstop",
            code_profile_id=cp.profile_id,
            name_override=f"{spec.joint_type.title()} Joint Waterstop ({spec.joint_length_m:.1f} m)",
        )
    )

    n_dowels = max(2, int(round((spec.joint_length_m - 0.30) / max(0.10, spec.dowel_spacing_m))) + 1)
    y_start = -(spec.joint_length_m * 0.5 - 0.15)
    y_end = spec.joint_length_m * 0.5 - 0.15
    dowel_dia = _bar_dia_from_variant(spec.dowel_variant, 32.0)
    for di in range(n_dowels):
        yv = y_start + (y_end - y_start) * (di / max(1, n_dowels - 1))
        components.append(
            build_detailing_component(
                "det.joint.dowel_sleeve",
                component_id=f"{asm_id}:dowel-{di + 1}",
                variant_id=spec.dowel_variant,
                position_m=_translate_local(spec.origin_m, (0.0, round(yv, 4), 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                centerline_m=[(-0.25, 0.0, 0.0), (0.25, 0.0, 0.0)],
                custom_dimensions={"diameter_mm": dowel_dia, "length_mm": 500.0},
                host_component_id=host_id,
                assembly_id=asm_id,
                assembly_role="joint_dowel",
                bar_mark=f"J-DWL-{int(dowel_dia)}",
                shape_code="00",
                code_profile_id=cp.profile_id,
                name_override=f"Joint Movement Dowel {di + 1}",
            )
        )

    if spec.include_precast_embeds:
        for ei, ey in enumerate((-spec.joint_length_m * 0.25, spec.joint_length_m * 0.25), start=1):
            components.append(
                build_detailing_component(
                    "det.embed.precast_lifting",
                    component_id=f"{asm_id}:embed-{ei}",
                    variant_id="EMBED-PL-200",
                    position_m=_translate_local(spec.origin_m, (-0.18, round(ey, 4), spec.slab_thickness_m * 0.35), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    host_component_id=host_id,
                    assembly_id=asm_id,
                    assembly_role="precast_embed",
                    code_profile_id=cp.profile_id,
                    name_override=f"Precast Connection Embed Plate {ei}",
                )
            )

    return {"assembly_id": asm_id, "host_id": host_id, "components": components}
