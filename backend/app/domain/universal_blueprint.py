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

from pydantic import BaseModel, Field, model_validator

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

    auto_foundations: bool = True
    foundation_system: Literal["auto", "pad", "pile_cap", "raft"] = "auto"
    uplift_mitigation: Literal["tension_piles", "counterweight_ballast"] = "tension_piles"
    auto_grade_tie_beams: bool = True
    auto_connections: bool = True
    auto_rebar_cages: bool = True
    rebar_code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    seismic_zone: str = "Zone III"
    exposure_class: str = "Moderate"


class UniversalStructureBlueprint(BaseModel):
    """Complete mathematical + physical blueprint for any arbitrary 3D civil/architectural structure."""

    title: str = Field(..., min_length=2, max_length=160)
    concept_summary: str = Field(..., min_length=4, max_length=1200)
    structural_system: str = Field(default="Hybrid 3D Space Frame & Shell", max_length=160)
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
    nodes: list[BlueprintNode] = Field(..., min_length=2)
    members: list[BlueprintMember] = Field(..., min_length=1)
    surfaces: list[BlueprintSurface] = Field(default_factory=list)
    subsystems: BlueprintSubsystems = Field(default_factory=BlueprintSubsystems)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    disclaimer: str = PRELIMINARY_ENGINEERING_DISCLAIMER
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_topology_ids(self) -> "UniversalStructureBlueprint":
        self.origin_m = _assert_finite_vec3(self.origin_m, "origin_m")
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
