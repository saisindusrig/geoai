"""Deterministic Parametric Architectural-Structural Blueprint Expander.

Expands high-level `ParametricAssemblySpec` items on a `UniversalStructureBlueprint`
into stitched analytical `BlueprintNode`, `BlueprintMember`, and `BlueprintSurface`
entries with 1 mm (`1e-3 m`) coincident-node deduplication so all assemblies form
a single connected 3D FEA stiffness matrix with valid load paths and architecturally
faithful curved ribs, glazing strips, skylights, cantilevers, piers, and decks.

All emitted `catalog_id` / `variant_id` pairs are strictly verified against the
registered entries in `structural_catalog.py`, `arch_catalog.py`, and
`geotech_catalog.py`.
"""

from __future__ import annotations

import math
from typing import Any

from app.domain.universal_blueprint import (
    BlueprintMember,
    BlueprintNode,
    BlueprintSurface,
    ParametricAssemblySpec,
    UniversalStructureBlueprint,
)

# Restraint precedence when two assemblies stitch onto the same 3D coordinate.
_RESTRAINT_RANK: dict[str, int] = {
    "none": 0,
    "roller_x": 1,
    "roller_y": 1,
    "roller_z": 1,
    "pinned": 2,
    "fixed": 3,
}


def _coord_key(xyz: tuple[float, float, float], tol_m: float = 1e-3) -> tuple[int, int, int]:
    return (
        int(round(float(xyz[0]) / tol_m)),
        int(round(float(xyz[1]) / tol_m)),
        int(round(float(xyz[2]) / tol_m)),
    )


class _BlueprintBuilder:
    """Mutable graph builder with 1 mm coincident-node stitching and duplicate-edge guard."""

    def __init__(self, blueprint: UniversalStructureBlueprint, *, stitch_tol_m: float = 1e-3) -> None:
        self.tol_m = stitch_tol_m
        self.nodes: list[BlueprintNode] = []
        self.node_by_id: dict[str, BlueprintNode] = {}
        self.key_to_id: dict[tuple[int, int, int], str] = {}
        self.members: list[BlueprintMember] = []
        self.member_ids: set[str] = set()
        self.edge_pairs: set[tuple[str, str]] = set()
        self.surfaces: list[BlueprintSurface] = []
        self.surface_ids: set[str] = set()
        self.preferred_foundation_system: str | None = None
        # Spatial registry of rib shells so dependent assemblies (ears, atrium, tail, piers)
        # can snap cleanly onto existing rib stations without introducing floating subgraphs.
        self.rib_grid_nodes: list[list[str]] = []
        self.rib_station_xs: list[float] = []
        self.rib_half_widths: list[float] = []
        self.rib_crown_zs: list[float] = []
        self.rib_springing_z: float = 0.0

        # Seed existing manually authored nodes, members, and surfaces
        for n in blueprint.nodes:
            self.nodes.append(n)
            self.node_by_id[n.id] = n
            self.key_to_id[_coord_key(n.xyz_m, self.tol_m)] = n.id
        for m in blueprint.members:
            self.members.append(m)
            self.member_ids.add(m.id)
            self.edge_pairs.add(tuple(sorted((m.node_i, m.node_j))))
        for s in blueprint.surfaces:
            self.surfaces.append(s)
            self.surface_ids.add(s.id)

    def add_node(
        self,
        preferred_id: str,
        xyz: tuple[float, float, float],
        *,
        restraint: str = "none",
        group: str = "primary",
        snap_radius_m: float = 0.0,
    ) -> str:
        rx, ry, rz = (round(float(xyz[0]), 4), round(float(xyz[1]), 4), round(float(xyz[2]), 4))
        key = _coord_key((rx, ry, rz), self.tol_m)
        existing_id = self.key_to_id.get(key)

        if existing_id is None and snap_radius_m > 0.0:
            best_d = snap_radius_m
            for cand in self.nodes:
                d = math.dist((rx, ry, rz), cand.xyz_m)
                if d <= best_d:
                    best_d = d
                    existing_id = cand.id

        if existing_id is not None:
            existing = self.node_by_id[existing_id]
            if _RESTRAINT_RANK.get(restraint, 0) > _RESTRAINT_RANK.get(existing.restraint, 0):
                updated = existing.model_copy(update={"restraint": restraint})
                self.node_by_id[existing_id] = updated
                idx = next(i for i, n in enumerate(self.nodes) if n.id == existing_id)
                self.nodes[idx] = updated
            return existing_id

        nid = preferred_id
        suffix = 1
        while nid in self.node_by_id:
            suffix += 1
            nid = f"{preferred_id}_{suffix}"
        node = BlueprintNode(id=nid, xyz_m=(rx, ry, rz), restraint=restraint, group=group)  # type: ignore[arg-type]
        self.nodes.append(node)
        self.node_by_id[nid] = node
        self.key_to_id[key] = nid
        return nid

    def nearest_node_id(
        self,
        xyz: tuple[float, float, float],
        *,
        max_dist_m: float = 1e6,
        min_z: float | None = None,
        max_z: float | None = None,
        min_y: float | None = None,
        max_y: float | None = None,
        exclude: set[str] | None = None,
    ) -> str | None:
        best_id: str | None = None
        best_d = max_dist_m
        for n in self.nodes:
            if exclude and n.id in exclude:
                continue
            if min_z is not None and n.xyz_m[2] < min_z:
                continue
            if max_z is not None and n.xyz_m[2] > max_z:
                continue
            if min_y is not None and n.xyz_m[1] < min_y:
                continue
            if max_y is not None and n.xyz_m[1] > max_y:
                continue
            d = math.dist(xyz, n.xyz_m)
            if d < best_d:
                best_d = d
                best_id = n.id
        return best_id

    def add_member(
        self,
        preferred_id: str,
        node_i: str,
        node_j: str,
        *,
        role: str,
        catalog_id: str,
        variant_id: str | None = None,
        name: str | None = None,
        end_release_i: str = "fixed",
        end_release_j: str = "fixed",
        group: str = "primary",
        dimension_overrides_mm: dict[str, float] | None = None,
    ) -> str | None:
        if node_i == node_j:
            return None
        p_i = self.node_by_id[node_i].xyz_m
        p_j = self.node_by_id[node_j].xyz_m
        if math.dist(p_i, p_j) < 0.05:
            return None
        pair = tuple(sorted((node_i, node_j)))
        if pair in self.edge_pairs:
            return None
        mid = preferred_id
        suffix = 1
        while mid in self.member_ids:
            suffix += 1
            mid = f"{preferred_id}_{suffix}"
        member = BlueprintMember(
            id=mid,
            name=name,
            role=role,  # type: ignore[arg-type]
            node_i=node_i,
            node_j=node_j,
            catalog_id=catalog_id,
            variant_id=variant_id,
            dimension_overrides_mm=dimension_overrides_mm,
            end_release_i=end_release_i,  # type: ignore[arg-type]
            end_release_j=end_release_j,  # type: ignore[arg-type]
            group=group,
        )
        self.members.append(member)
        self.member_ids.add(mid)
        self.edge_pairs.add(pair)
        return mid

    def add_surface(
        self,
        preferred_id: str,
        boundary_node_ids: list[str],
        *,
        kind: str,
        catalog_id: str,
        variant_id: str | None = None,
        name: str | None = None,
        thickness_mm: float = 90.0,
        curvature_rise_m: float = 0.0,
        mesh_subdivisions: int = 3,
        dead_load_kn_m2: float = 0.6,
        live_load_kn_m2: float = 1.5,
        wind_pressure_kn_m2: float = 0.8,
        group: str = "envelope",
        grid_xyz_m: list[list[tuple[float, float, float]]] | None = None,
        support_node_ids: list[str] | None = None,
    ) -> str | None:
        # Deduplicate consecutive identical boundary nodes
        clean_ids: list[str] = []
        for nid in boundary_node_ids:
            if not clean_ids or clean_ids[-1] != nid:
                clean_ids.append(nid)
        if len(clean_ids) >= 2 and clean_ids[0] == clean_ids[-1]:
            clean_ids.pop()
        if grid_xyz_m is None and len(set(clean_ids)) < 3:
            return None
        sid = preferred_id
        suffix = 1
        while sid in self.surface_ids:
            suffix += 1
            sid = f"{preferred_id}_{suffix}"
        surf = BlueprintSurface(
            id=sid,
            name=name,
            kind=kind,  # type: ignore[arg-type]
            catalog_id=catalog_id,
            variant_id=variant_id,
            boundary_node_ids=clean_ids,
            grid_xyz_m=grid_xyz_m,
            support_node_ids=list(dict.fromkeys(support_node_ids if support_node_ids is not None else clean_ids)),
            thickness_mm=thickness_mm,
            curvature_rise_m=curvature_rise_m,
            mesh_subdivisions=mesh_subdivisions,
            dead_load_kn_m2=dead_load_kn_m2,
            live_load_kn_m2=live_load_kn_m2,
            wind_pressure_kn_m2=wind_pressure_kn_m2,
            group=group,
        )
        self.surfaces.append(surf)
        self.surface_ids.add(sid)
        return sid


def _arch_z_factor(profile: str, s: float) -> float:
    """Normalized arch height factor in [0, 1] for s in [-1, 1] (0 at ends, 1 at crown)."""
    s_clamped = max(-1.0, min(1.0, float(s)))
    if profile == "circular":
        return math.sqrt(max(0.0, 1.0 - s_clamped * s_clamped))
    if profile == "catenary":
        a = 1.65
        return 1.0 - (math.cosh(a * s_clamped) - 1.0) / (math.cosh(a) - 1.0)
    # parabolic
    return 1.0 - s_clamped * s_clamped


def _expand_ribbed_arch_shell(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    ox, oy, oz = spec.origin_m
    length_m = float(spec.length_m or 14.0)
    width_m = float(spec.width_m or 8.0)
    ridge_h = float(spec.height_m or 6.8)
    spring_z = oz + float(spec.springing_z_m or 0.0)
    n_ribs = max(2, int(spec.rib_count))
    n_seg = max(4, int(spec.arch_segments))
    rib_cid = spec.catalog_id or "str_steel_hollow_section"
    rib_vid = spec.variant_id or "CHS-168X6"
    purlin_cid = spec.secondary_catalog_id or "str_steel_purlin_spaceframe"
    purlin_vid = spec.secondary_variant_id or "Z-PURLIN-200X2.5"

    rib_nodes: list[list[str]] = []
    station_xs: list[float] = []
    half_widths: list[float] = []
    crown_zs: list[float] = []

    for r_i in range(n_ribs):
        u = r_i / (n_ribs - 1)  # 0 (front/west) -> 1 (rear/east)
        x = ox - 0.5 * length_m + u * length_m
        s_x = 2.0 * u - 1.0  # -1 -> +1
        if spec.plan_shape == "rectangular":
            w_scale = 1.0
        elif spec.plan_shape == "elliptical":
            w_scale = max(0.38, math.sqrt(max(0.0, 1.0 - (0.85 * s_x) ** 2)))
        else:
            # Biomimetic ovoid plan: gently rounded front, full belly, tapered rear
            oval = math.sqrt(max(0.08, 1.0 - (0.86 * s_x) ** 2))
            rear_taper = 1.0 - 0.14 * max(0.0, s_x)
            w_scale = max(1.0 - spec.ovoid_end_taper, oval * rear_taper)
        half_w = 0.5 * width_m * w_scale

        # Subtle arched cat-back spine hump along X
        h_scale = 1.0 - spec.crown_profile_taper * (s_x * s_x)
        crown_z = oz + max(spring_z - oz + 1.4, ridge_h * h_scale)

        station_xs.append(round(x, 4))
        half_widths.append(round(half_w, 4))
        crown_zs.append(round(crown_z, 4))

        ring_ids: list[str] = []
        for k in range(n_seg + 1):
            frac = k / n_seg  # 0 (-Y springing) -> 0.5 (crown) -> 1 (+Y springing)
            s_y = 2.0 * frac - 1.0
            if spec.arch_profile == "circular":
                ang = math.pi * (1.0 - frac)  # pi -> 0
                y = oy + half_w * math.cos(ang)
                z = spring_z + (crown_z - spring_z) * math.sin(ang)
            else:
                y = oy + half_w * s_y
                z = spring_z + (crown_z - spring_z) * _arch_z_factor(spec.arch_profile, s_y)
            is_base = (k == 0 or k == n_seg) and abs(spring_z - oz) < 0.05
            nid = b.add_node(
                f"{spec.id}_r{r_i}_s{k}",
                (x, y, z),
                restraint="fixed" if is_base else "none",
                group=spec.group,
            )
            ring_ids.append(nid)
        rib_nodes.append(ring_ids)

        # Arch rib chord segments
        for k in range(n_seg):
            b.add_member(
                f"{spec.id}_rib{r_i}_{k}",
                ring_ids[k],
                ring_ids[k + 1],
                role="arch_rib",
                catalog_id=rib_cid,
                variant_id=rib_vid,
                name=f"Arch Rib R{r_i + 1} Seg {k + 1}",
                group=spec.group,
            )

    # Save shell metadata for subsequent stitched assemblies
    b.rib_grid_nodes = rib_nodes
    b.rib_station_xs = station_xs
    b.rib_half_widths = half_widths
    b.rib_crown_zs = crown_zs
    b.rib_springing_z = spring_z

    # Longitudinal purlins, perimeter eaves, X-bracing, and alternating zinc / glazing roof strips
    for r_i in range(n_ribs - 1):
        row_a = rib_nodes[r_i]
        row_b = rib_nodes[r_i + 1]
        for k in range(n_seg + 1):
            is_edge = k == 0 or k == n_seg
            b.add_member(
                f"{spec.id}_purlin_{r_i}_{k}",
                row_a[k],
                row_b[k],
                role="beam" if is_edge else "chord",
                catalog_id=rib_cid if is_edge else purlin_cid,
                variant_id=rib_vid if is_edge else purlin_vid,
                name=f"Longitudinal {'Edge Beam' if is_edge else 'Purlin'} B{r_i + 1}-{k}",
                group=spec.group,
            )

        # Diagonal X-bracing in alternating longitudinal bays (or end bays) for lateral/torsional rigidity
        if spec.include_x_bracing and (r_i == 0 or r_i == n_ribs - 2 or r_i % 2 == 1):
            mid_k = n_seg // 2
            brace_ks = sorted({0, max(0, mid_k - 1), min(n_seg - 1, mid_k), n_seg - 1})
            for k in brace_ks:
                b.add_member(
                    f"{spec.id}_xbrA_{r_i}_{k}",
                    row_a[k],
                    row_b[k + 1],
                    role="brace",
                    catalog_id="str_steel_hollow_section",
                    variant_id="CHS-168X6",
                    name=f"Roof Diagonal Brace A B{r_i + 1}-{k}",
                    end_release_i="pinned",
                    end_release_j="pinned",
                    group=spec.group,
                )
                b.add_member(
                    f"{spec.id}_xbrB_{r_i}_{k}",
                    row_a[k + 1],
                    row_b[k],
                    role="brace",
                    catalog_id="str_steel_hollow_section",
                    variant_id="CHS-168X6",
                    name=f"Roof Diagonal Brace B B{r_i + 1}-{k}",
                    end_release_i="pinned",
                    end_release_j="pinned",
                    group=spec.group,
                )

        # Lofted roof cladding & architectural glazing strips between adjacent arch ribs
        for k in range(n_seg):
            is_lower_band = k == 0 or k == n_seg - 1
            is_glazing_strip = (
                (spec.include_lower_glazing and is_lower_band)
                or (spec.alternate_glazing_strips and (r_i % 2 == 1) and not is_lower_band)
            )
            if is_glazing_strip:
                surf_kind = "glazing_curtain"
                surf_cid = spec.glazing_catalog_id
                surf_vid = spec.glazing_variant_id
                surf_name = f"Architectural Glazing Strip B{r_i + 1}-{k + 1}"
                thk = 45.0
                dl = 0.45
            else:
                surf_kind = "cladding"
                surf_cid = spec.cladding_catalog_id
                surf_vid = spec.cladding_variant_id
                surf_name = f"Standing-Seam Zinc Panel B{r_i + 1}-{k + 1}"
                thk = 80.0
                dl = spec.dead_load_kn_m2
            b.add_surface(
                f"{spec.id}_panel_{r_i}_{k}",
                [row_a[k], row_a[k + 1], row_b[k + 1], row_b[k]],
                kind=surf_kind,
                catalog_id=surf_cid,
                variant_id=surf_vid,
                name=surf_name,
                thickness_mm=thk,
                curvature_rise_m=0.06,
                mesh_subdivisions=2,
                dead_load_kn_m2=dl,
                live_load_kn_m2=spec.live_load_kn_m2,
                wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
                group="envelope",
            )

    # Optional RCC ground floor slab on grade stitched across rib bases (when springing is near grade).
    # Elevate mid-surface by +thickness/2 so slab soffit sits flush on z = oz (top of footings, zero overlap)
    # and inset lateral edges clear of perimeter column baseplates (DET-02).
    if spec.include_floor_slab and abs(spring_z - oz) < 0.05:
        slab_thk_mm = 150.0
        slab_z_mid = round(oz + 0.5 * (slab_thk_mm / 1000.0), 4)
        for r_i in range(n_ribs - 1):
            p_a0 = b.node_by_id[rib_nodes[r_i][0]].xyz_m
            p_a1 = b.node_by_id[rib_nodes[r_i][-1]].xyz_m
            p_b0 = b.node_by_id[rib_nodes[r_i + 1][0]].xyz_m
            p_b1 = b.node_by_id[rib_nodes[r_i + 1][-1]].xyz_m
            inset_a = min(0.38, max(0.0, 0.14 * abs(p_a1[1] - p_a0[1]) * 0.5))
            inset_b = min(0.38, max(0.0, 0.14 * abs(p_b1[1] - p_b0[1]) * 0.5))
            ya_lo = p_a0[1] + inset_a if p_a1[1] > p_a0[1] else p_a0[1] - inset_a
            ya_hi = p_a1[1] - inset_a if p_a1[1] > p_a0[1] else p_a1[1] + inset_a
            yb_lo = p_b0[1] + inset_b if p_b1[1] > p_b0[1] else p_b0[1] - inset_b
            yb_hi = p_b1[1] - inset_b if p_b1[1] > p_b0[1] else p_b1[1] + inset_b
            # Smooth 3x3 bilinear ovoid slab bay
            slab_grid: list[list[tuple[float, float, float]]] = []
            for iu in range(3):
                tu = iu / 2.0
                sx_u = round(p_a0[0] + tu * (p_b0[0] - p_a0[0]), 4)
                y_lo_u = ya_lo + tu * (yb_lo - ya_lo)
                y_hi_u = ya_hi + tu * (yb_hi - ya_hi)
                row_pts: list[tuple[float, float, float]] = []
                for iv in range(3):
                    tv = iv / 2.0
                    row_pts.append((sx_u, round(y_lo_u + tv * (y_hi_u - y_lo_u), 4), slab_z_mid))
                slab_grid.append(row_pts)
            supp_nids = [rib_nodes[r_i][0], rib_nodes[r_i][-1], rib_nodes[r_i + 1][-1], rib_nodes[r_i + 1][0]]
            b.add_surface(
                f"{spec.id}_slab_{r_i}",
                supp_nids,
                kind="slab",
                catalog_id="str_rcc_slab",
                variant_id="RCC-SLAB-150",
                name=f"Ground Floor RCC Slab Bay {r_i + 1}",
                thickness_mm=slab_thk_mm,
                mesh_subdivisions=2,
                dead_load_kn_m2=1.0,
                live_load_kn_m2=2.5,
                wind_pressure_kn_m2=0.0,
                group="substructure",
                grid_xyz_m=slab_grid,
                support_node_ids=supp_nids,
            )


def _expand_battered_pier_foundation(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Inclined/battered RCC perimeter piers anchoring arch springing lines down to stepped pile caps."""
    ox, oy, oz = spec.origin_m
    if spec.foundation_kind in ("pile_cap", "pad"):
        b.preferred_foundation_system = spec.foundation_kind

    pier_cid = spec.catalog_id or "str_rcc_column"
    pier_vid = spec.variant_id or "RCC-COL-400X400"
    tie_cid = spec.secondary_catalog_id or "str_rcc_beam"
    tie_vid = spec.secondary_variant_id or "RCC-BM-230X400"

    # Resolve top springing targets: either explicit station_xs_m or stitched directly to rib shell eaves!
    stations: list[tuple[float, float, float]] = []
    if spec.station_xs_m:
        for idx, sx in enumerate(spec.station_xs_m):
            hw = (
                spec.half_widths_y_m[idx]
                if idx < len(spec.half_widths_y_m)
                else (float(spec.width_m or 8.0) * 0.5)
            )
            stations.append((float(sx), float(hw), oz + float(spec.top_z_m)))
    elif b.rib_grid_nodes:
        for r_i, ring in enumerate(b.rib_grid_nodes):
            # Attach battered perimeter piers to the elevated arch shoulder node (z > 0.8m)
            # when ribs spring from grade, matching true inclined exterior buttress piers.
            p_edge = b.node_by_id[ring[0]].xyz_m
            if p_edge[2] < oz + 0.8 and len(ring) >= 3:
                p_shoulder = b.node_by_id[ring[1]].xyz_m
                stations.append((p_shoulder[0], abs(p_shoulder[1] - oy), p_shoulder[2]))
            else:
                stations.append((p_edge[0], abs(p_edge[1] - oy), p_edge[2]))
    else:
        length_m = float(spec.length_m or 14.0)
        hw = float(spec.width_m or 8.0) * 0.5
        n_st = max(2, int(spec.rib_count))
        for i in range(n_st):
            sx = ox - 0.5 * length_m + (i / (n_st - 1)) * length_m
            stations.append((sx, hw, oz + float(spec.top_z_m)))

    left_bases: list[str] = []
    right_bases: list[str] = []
    for idx, (sx, hw, tz) in enumerate(stations):
        top_z = max(oz + 0.8, tz)
        for side_sign, side_tag, base_list in ((-1.0, "L", left_bases), (1.0, "R", right_bases)):
            top_pt = (sx, oy + side_sign * hw, top_z)
            # Snap to existing arch rib springing/lower node if within 1.2 m
            top_nid = b.add_node(
                f"{spec.id}_top_{side_tag}{idx}",
                top_pt,
                restraint="none",
                group=spec.group,
                snap_radius_m=0.85,
            )
            actual_top = b.node_by_id[top_nid].xyz_m
            edge_y = (
                abs(b.node_by_id[b.rib_grid_nodes[idx][0]].xyz_m[1] - oy)
                if b.rib_grid_nodes and idx < len(b.rib_grid_nodes)
                else abs(actual_top[1] - oy)
            )
            ring_grounded_at_grade = (
                bool(b.rib_grid_nodes)
                and idx < len(b.rib_grid_nodes)
                and b.node_by_id[b.rib_grid_nodes[idx][0]].restraint != "none"
                and abs(b.node_by_id[b.rib_grid_nodes[idx][0]].xyz_m[2] - oz) < 0.5
            )
            min_batter = 1.45 if ring_grounded_at_grade else 0.0
            base_out_y = max(abs(actual_top[1] - oy), edge_y) + max(float(spec.batter_out_m), min_batter)
            base_pt = (
                actual_top[0],
                oy + side_sign * base_out_y,
                oz,
            )
            base_nid = b.add_node(
                f"{spec.id}_base_{side_tag}{idx}",
                base_pt,
                restraint="fixed",
                group="substructure",
            )
            base_list.append(base_nid)
            b.add_member(
                f"{spec.id}_pier_{side_tag}{idx}",
                base_nid,
                top_nid,
                role="column",
                catalog_id=pier_cid,
                variant_id=pier_vid,
                name=f"Battered RCC Pier {side_tag}{idx + 1}",
                group=spec.group,
            )
            # Connect pier top up into the arch shoulder if a nearby higher rib node exists
            # without duplicating an already-present steel arch rib segment.
            if b.rib_grid_nodes and idx < len(b.rib_grid_nodes):
                ring = b.rib_grid_nodes[idx]
                target_ring_nid = ring[0] if side_sign < 0 else ring[-1]
                pair_arch = tuple(sorted((top_nid, target_ring_nid)))
                if target_ring_nid != top_nid and pair_arch not in b.edge_pairs and not ring_grounded_at_grade:
                    b.add_member(
                        f"{spec.id}_tie_arch_{side_tag}{idx}",
                        top_nid,
                        target_ring_nid,
                        role="strut",
                        catalog_id=pier_cid,
                        variant_id=pier_vid,
                        name=f"Pier Haunch Collar {side_tag}{idx + 1}",
                        group=spec.group,
                    )
                if len(ring) >= 3:
                    shoulder_nid = ring[1] if side_sign < 0 else ring[-2]
                    pair_sh = tuple(sorted((top_nid, shoulder_nid)))
                    if shoulder_nid != top_nid and pair_sh not in b.edge_pairs:
                        b.add_member(
                            f"{spec.id}_buttress_{side_tag}{idx}",
                            top_nid,
                            shoulder_nid,
                            role="strut",
                            catalog_id="str_steel_hollow_section",
                            variant_id="CHS-168X6",
                            name=f"Pier Buttress Strut {side_tag}{idx + 1}",
                            group=spec.group,
                        )

        # Transverse sub-grade tie beam across paired piers
        b.add_member(
            f"{spec.id}_trans_tie_{idx}",
            left_bases[-1],
            right_bases[-1],
            role="tie_beam",
            catalog_id=tie_cid,
            variant_id=tie_vid,
            name=f"Transverse Sub-Grade Tie Beam {idx + 1}",
            group="substructure",
        )

    # Longitudinal perimeter sub-grade tie beams
    for idx in range(len(left_bases) - 1):
        b.add_member(
            f"{spec.id}_long_tie_L{idx}",
            left_bases[idx],
            left_bases[idx + 1],
            role="tie_beam",
            catalog_id=tie_cid,
            variant_id=tie_vid,
            name=f"Longitudinal Tie Beam L{idx + 1}",
            group="substructure",
        )
        b.add_member(
            f"{spec.id}_long_tie_R{idx}",
            right_bases[idx],
            right_bases[idx + 1],
            role="tie_beam",
            catalog_id=tie_cid,
            variant_id=tie_vid,
            name=f"Longitudinal Tie Beam R{idx + 1}",
            group="substructure",
        )


def _expand_portal_atrium_ring(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Circular / arched front Eye Atrium ring frame with mullions, transom, and translucent glazing."""
    ox, oy, oz = spec.origin_m
    if spec.station_x_m is not None:
        sx = float(spec.station_x_m)
    elif b.rib_station_xs:
        sx = b.rib_station_xs[0] - 1.2
    else:
        sx = ox - 7.0

    if spec.radius_m:
        radius_m = float(spec.radius_m)
    elif spec.width_m:
        # An explicit atrium width governs the ring span (never the 2.8 m default).
        radius_m = 0.5 * float(spec.width_m)
    else:
        radius_m = float(b.rib_half_widths[0] if b.rib_half_widths else 2.8)
    ring_cid = spec.catalog_id or "str_steel_hollow_section"
    ring_vid = spec.variant_id or "CHS-168X6"
    n_arc = max(6, int(spec.arch_segments))

    # Build semicircular/arched atrium ring standing on grade at station X
    arc_nodes: list[str] = []
    for k in range(n_arc + 1):
        ang = math.pi * (1.0 - k / n_arc)  # pi (-Y) -> pi/2 (top) -> 0 (+Y)
        y = oy + radius_m * math.cos(ang)
        z = oz + radius_m * math.sin(ang)
        if k == 0 or k == n_arc:
            z = oz
        nid = b.add_node(
            f"{spec.id}_arc_{k}",
            (sx, y, z),
            restraint="fixed" if (k == 0 or k == n_arc) else "none",
            group=spec.group,
        )
        arc_nodes.append(nid)

    for k in range(n_arc):
        b.add_member(
            f"{spec.id}_ring_{k}",
            arc_nodes[k],
            arc_nodes[k + 1],
            role="arch_rib",
            catalog_id=ring_cid,
            variant_id=ring_vid,
            name=f"Atrium Ring Segment {k + 1}",
            group=spec.group,
        )

    # Interior vertical mullions + ground sill + horizontal transom + glazed portal panels
    mullion_fracs = [i / (spec.mullion_count + 1) for i in range(1, spec.mullion_count + 1)]
    base_nodes: list[str] = [arc_nodes[0]]
    top_mullion_nodes: list[str] = [arc_nodes[0]]
    transom_z = oz + float(spec.transom_z_m or min(2.4, radius_m * 0.62))
    transom_nodes: list[str] = []

    for m_i, frac in enumerate(mullion_fracs, start=1):
        y = oy + radius_m * (2.0 * frac - 1.0)
        z_top = oz + math.sqrt(max(0.16, radius_m * radius_m - (y - oy) ** 2))
        b_nid = b.add_node(f"{spec.id}_sill_{m_i}", (sx, y, oz), restraint="pinned", group=spec.group)
        # Snap top of mullion to closest arc node or create new node along ring
        t_nid = b.add_node(
            f"{spec.id}_mtop_{m_i}",
            (sx, y, z_top),
            restraint="none",
            group=spec.group,
            snap_radius_m=0.45,
        )
        base_nodes.append(b_nid)
        top_mullion_nodes.append(t_nid)
        if z_top > transom_z + 0.35:
            tr_nid = b.add_node(f"{spec.id}_trans_{m_i}", (sx, y, transom_z), restraint="none", group=spec.group)
            transom_nodes.append(tr_nid)
            b.add_member(
                f"{spec.id}_mull_lo_{m_i}",
                b_nid,
                tr_nid,
                role="column",
                catalog_id=ring_cid,
                variant_id=ring_vid,
                name=f"Atrium Mullion Lower {m_i}",
                group=spec.group,
            )
            b.add_member(
                f"{spec.id}_mull_hi_{m_i}",
                tr_nid,
                t_nid,
                role="column",
                catalog_id=ring_cid,
                variant_id=ring_vid,
                name=f"Atrium Mullion Upper {m_i}",
                group=spec.group,
            )
        else:
            b.add_member(
                f"{spec.id}_mull_{m_i}",
                b_nid,
                t_nid,
                role="column",
                catalog_id=ring_cid,
                variant_id=ring_vid,
                name=f"Atrium Mullion {m_i}",
                group=spec.group,
            )
        # Tie top mullion into nearest arc chord node if not already identical
        nearest_arc = min(arc_nodes, key=lambda aid: math.dist(b.node_by_id[aid].xyz_m, b.node_by_id[t_nid].xyz_m))
        if nearest_arc != t_nid:
            b.add_member(
                f"{spec.id}_ring_tie_{m_i}",
                t_nid,
                nearest_arc,
                role="chord",
                catalog_id=ring_cid,
                variant_id=ring_vid,
                name=f"Atrium Ring Mullion Tie {m_i}",
                group=spec.group,
            )

    base_nodes.append(arc_nodes[-1])
    top_mullion_nodes.append(arc_nodes[-1])

    for i in range(len(base_nodes) - 1):
        b.add_member(
            f"{spec.id}_sill_bm_{i}",
            base_nodes[i],
            base_nodes[i + 1],
            role="tie_beam",
            catalog_id="str_rcc_beam",
            variant_id="RCC-BM-230X400",
            name=f"Atrium Sill Beam {i + 1}",
            group="substructure",
        )
        # Translucent glazing curtain panel for each atrium bay
        b.add_surface(
            f"{spec.id}_glaze_{i}",
            [base_nodes[i], base_nodes[i + 1], top_mullion_nodes[i + 1], top_mullion_nodes[i]],
            kind="glazing_curtain",
            catalog_id=spec.glazing_catalog_id,
            variant_id=spec.glazing_variant_id,
            name=f"Eye Atrium Glazing Bay {i + 1}",
            thickness_mm=32.0,
            mesh_subdivisions=2,
            dead_load_kn_m2=0.4,
            live_load_kn_m2=0.0,
            wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
            group="envelope",
        )

    for i in range(len(transom_nodes) - 1):
        b.add_member(
            f"{spec.id}_trans_bm_{i}",
            transom_nodes[i],
            transom_nodes[i + 1],
            role="beam",
            catalog_id=ring_cid,
            variant_id=ring_vid,
            name=f"Atrium Transom Beam {i + 1}",
            group=spec.group,
        )

    # Stitch atrium ring cleanly back into the first arch rib (front collar envelope + struts)
    if b.rib_grid_nodes:
        first_rib = b.rib_grid_nodes[0]
        n_links = min(len(arc_nodes), len(first_rib))
        for k in range(n_links):
            idx_a = round(k * (len(arc_nodes) - 1) / max(1, n_links - 1))
            idx_r = round(k * (len(first_rib) - 1) / max(1, n_links - 1))
            a_nid = arc_nodes[idx_a]
            r_nid = first_rib[idx_r]
            b.add_member(
                f"{spec.id}_collar_{k}",
                a_nid,
                r_nid,
                role="chord",
                catalog_id=ring_cid,
                variant_id=ring_vid,
                name=f"Atrium Collar Strut {k + 1}",
                group=spec.group,
            )
            if k > 0:
                prev_a = arc_nodes[round((k - 1) * (len(arc_nodes) - 1) / max(1, n_links - 1))]
                prev_r = first_rib[round((k - 1) * (len(first_rib) - 1) / max(1, n_links - 1))]
                b.add_surface(
                    f"{spec.id}_hood_{k}",
                    [prev_a, a_nid, r_nid, prev_r],
                    kind="cladding",
                    catalog_id=spec.cladding_catalog_id,
                    variant_id=spec.cladding_variant_id,
                    name=f"Atrium Collar Shell {k}",
                    thickness_mm=70.0,
                    mesh_subdivisions=2,
                    dead_load_kn_m2=spec.dead_load_kn_m2,
                    live_load_kn_m2=spec.live_load_kn_m2,
                    wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
                    group="envelope",
                )


def _expand_space_frame_skylight(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Single or mirrored-pair triangulated 3D space-frame skylight / ear clerestory pyramids."""
    ox, oy, oz = spec.origin_m
    if spec.station_x_m is not None:
        cx = float(spec.station_x_m)
    elif len(b.rib_station_xs) >= 2:
        cx = 0.5 * (b.rib_station_xs[0] + b.rib_station_xs[1])
    else:
        cx = ox - 3.5

    default_base_z = (b.rib_crown_zs[0] - 0.6) if b.rib_crown_zs else (oz + 5.6)
    base_z = float(spec.base_z_m if spec.base_z_m is not None else default_base_z)
    apex_z = float(spec.apex_z_m if spec.apex_z_m is not None else (base_z + 2.8))
    strut_cid = spec.catalog_id or "str_steel_hollow_section"
    strut_vid = spec.variant_id or "CHS-168X6"

    sides = [(-1.0, "L"), (1.0, "R")] if spec.mirrored_pair else [(0.0, "C")]
    for sign, tag in sides:
        cy = oy + sign * float(spec.offset_y_m)
        hl = 0.5 * float(spec.base_length_m)
        hw = 0.5 * float(spec.base_width_m)

        # Snap base corners onto nearby roof rib nodes if close, otherwise connect via collar legs
        raw_corners = [
            (cx - hl, cy - hw, base_z),
            (cx + hl, cy - hw, base_z),
            (cx + hl, cy + hw, base_z),
            (cx - hl, cy + hw, base_z),
        ]
        corner_ids: list[str] = []
        for c_i, cpt in enumerate(raw_corners):
            cnid = b.add_node(
                f"{spec.id}_{tag}_b{c_i}",
                cpt,
                restraint="none",
                group=spec.group,
                snap_radius_m=0.75,
            )
            corner_ids.append(cnid)

        apex_pt = (
            cx + float(spec.apex_x_offset_m),
            cy + sign * float(spec.apex_y_offset_m),
            apex_z,
        )
        apex_id = b.add_node(f"{spec.id}_{tag}_apex", apex_pt, restraint="none", group=spec.group)

        # Connect collar corners down to distinct existing upper roof/arch nodes on the SAME side of oy
        # (never crossing centerline or stabbing down into interior mezzanine columns).
        used_hosts: set[str] = set()
        legs_by_host: dict[str, list[tuple[float, float, float]]] = {}
        grounded_corners = 0
        struct_nodes = {m.node_i for m in b.members} | {m.node_j for m in b.members}
        non_struct = {n.id for n in b.nodes if n.id not in struct_nodes} if struct_nodes else set()
        mezz_nodes = {
            n.id for n in b.nodes
            if "mezz" in n.id.lower() or "mezz" in (n.group or "").lower()
        }
        excluded_base = set(corner_ids) | {apex_id} | non_struct | mezz_nodes
        side_min_y = (oy - 0.15) if sign > 0 else None
        side_max_y = (oy + 0.15) if sign < 0 else None
        host_min_z = max(oz + 1.8, base_z - 3.2)

        def _vec_unit(a: tuple[float, float, float], bv: tuple[float, float, float]) -> tuple[float, float, float]:
            dx, dy, dz = bv[0] - a[0], bv[1] - a[1], bv[2] - a[2]
            ln = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
            return (dx / ln, dy / ln, dz / ln)

        # Collar base frame + 4 pyramidal space-frame struts to apex
        for c_i in range(4):
            nxt = (c_i + 1) % 4
            b.add_member(
                f"{spec.id}_{tag}_collar_{c_i}",
                corner_ids[c_i],
                corner_ids[nxt],
                role="beam",
                catalog_id=strut_cid,
                variant_id=strut_vid,
                name=f"Skylight Collar Beam {tag}{c_i + 1}",
                group=spec.group,
            )
            b.add_member(
                f"{spec.id}_{tag}_strut_{c_i}",
                corner_ids[c_i],
                apex_id,
                role="diagrid",
                catalog_id=strut_cid,
                variant_id=strut_vid,
                name=f"Skylight Space-Frame Strut {tag}{c_i + 1}",
                group=spec.group,
            )
            cpt_xyz = b.node_by_id[corner_ids[c_i]].xyz_m
            # 1) Prefer an unused same-side roof/arch node below/at the skylight collar
            host_nid = b.nearest_node_id(
                cpt_xyz,
                max_dist_m=4.2,
                min_z=host_min_z,
                max_z=base_z + 0.6,
                min_y=side_min_y,
                max_y=side_max_y,
                exclude=excluded_base | used_hosts,
            )
            # 2) Fallback: allow shared same-side host if non-collinear (cos <= 0.85) with existing legs at that host
            if host_nid is None:
                cand_nid = b.nearest_node_id(
                    cpt_xyz,
                    max_dist_m=4.8,
                    min_z=host_min_z,
                    max_z=base_z + 0.8,
                    min_y=side_min_y,
                    max_y=side_max_y,
                    exclude=excluded_base,
                )
                if cand_nid is not None and math.dist(cpt_xyz, b.node_by_id[cand_nid].xyz_m) > 0.05:
                    u_cand = _vec_unit(cpt_xyz, b.node_by_id[cand_nid].xyz_m)
                    prior_vecs = legs_by_host.get(cand_nid) or []
                    acutely_aligned = any(
                        abs(u_cand[0] * pv[0] + u_cand[1] * pv[1] + u_cand[2] * pv[2]) > 0.85
                        for pv in prior_vecs
                    )
                    if not acutely_aligned or grounded_corners < 2:
                        host_nid = cand_nid
            # 3) Last-resort same-side search (relaxing min_z slightly) so no collar ever floats disconnected
            if host_nid is None and grounded_corners < 2:
                host_nid = b.nearest_node_id(
                    cpt_xyz,
                    max_dist_m=7.5,
                    min_y=side_min_y,
                    max_y=side_max_y,
                    exclude=excluded_base | used_hosts,
                ) or b.nearest_node_id(
                    cpt_xyz,
                    max_dist_m=7.5,
                    min_y=side_min_y,
                    max_y=side_max_y,
                    exclude=excluded_base,
                )
            if host_nid is not None:
                used_hosts.add(host_nid)
                host_xyz = b.node_by_id[host_nid].xyz_m
                legs_by_host.setdefault(host_nid, []).append(_vec_unit(cpt_xyz, host_xyz))
                grounded_corners += 1
                b.add_member(
                    f"{spec.id}_{tag}_leg_{c_i}",
                    corner_ids[c_i],
                    host_nid,
                    role="strut",
                    catalog_id=strut_cid,
                    variant_id=strut_vid,
                    name=f"Skylight Transfer Post {tag}{c_i + 1}",
                    group=spec.group,
                )

        # Glazed front/outer faces + louver/cladding rear faces on the pyramid
        for c_i in range(4):
            nxt = (c_i + 1) % 4
            is_front_glaze = c_i in (0, 3)
            b.add_surface(
                f"{spec.id}_{tag}_face_{c_i}",
                [corner_ids[c_i], corner_ids[nxt], apex_id],
                kind="glazing_curtain" if is_front_glaze else "cladding",
                catalog_id=spec.glazing_catalog_id if is_front_glaze else "arch_cladding_louvers",
                variant_id=spec.glazing_variant_id if is_front_glaze else "LOUVER-BRISE-SOLEIL",
                name=f"Skylight {'Glazing' if is_front_glaze else 'Louver Cladding'} Face {tag}{c_i + 1}",
                thickness_mm=36.0 if is_front_glaze else 60.0,
                mesh_subdivisions=2,
                dead_load_kn_m2=0.45,
                live_load_kn_m2=0.75,
                wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
                group="envelope",
            )


def _expand_cantilever_tail_spine(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Tapered cantilevered steel box-girder / truss tail canopy with inclined tension tie-back."""
    ox, oy, oz = spec.origin_m
    direction = float(spec.direction_x)
    if spec.root_x_m is not None:
        root_x = float(spec.root_x_m)
    elif b.rib_station_xs:
        root_x = b.rib_station_xs[-1] if direction > 0 else b.rib_station_xs[0]
    else:
        root_x = ox + direction * 6.5

    cant_len = float(spec.cantilever_length_m)
    tip_x = root_x + direction * cant_len
    mid_x = root_x + direction * (0.5 * cant_len)
    root_z = oz + float(spec.root_z_m)
    tip_z = oz + float(spec.tip_z_m)
    mid_z = 0.5 * (root_z + tip_z) + 0.12
    rw = 0.5 * float(spec.root_width_m)
    mw = 0.5 * (float(spec.root_width_m) * 0.55 + float(spec.tip_width_m) * 0.45)
    tw = 0.5 * float(spec.tip_width_m)
    r_depth = float(spec.root_depth_m)

    spine_cid = spec.catalog_id or "str_steel_peb_tapered"
    spine_vid = spec.variant_id or "PEB-RAF-650-350"
    brace_cid = spec.secondary_catalog_id or "str_steel_hollow_section"
    brace_vid = spec.secondary_variant_id or "CHS-168X6"

    # Root top/bottom nodes + mid + tip nodes
    rt_l = b.add_node(f"{spec.id}_rt_l", (root_x, oy - rw, root_z), group=spec.group, snap_radius_m=0.8)
    rt_r = b.add_node(f"{spec.id}_rt_r", (root_x, oy + rw, root_z), group=spec.group, snap_radius_m=0.8)
    rb_c = b.add_node(
        f"{spec.id}_rb_c",
        (root_x, oy, max(oz + 0.4, root_z - r_depth)),
        group=spec.group,
        snap_radius_m=0.8,
    )
    mt_l = b.add_node(f"{spec.id}_mt_l", (mid_x, oy - mw, mid_z), group=spec.group)
    mt_r = b.add_node(f"{spec.id}_mt_r", (mid_x, oy + mw, mid_z), group=spec.group)
    mb_c = b.add_node(f"{spec.id}_mb_c", (mid_x, oy, mid_z - 0.55 * r_depth), group=spec.group)
    tt_l = b.add_node(f"{spec.id}_tt_l", (tip_x, oy - tw, tip_z), group=spec.group)
    tt_r = b.add_node(f"{spec.id}_tt_r", (tip_x, oy + tw, tip_z), group=spec.group)

    # Tapered box-girder / truss chords & web diagonals
    spine_edges = [
        ("chord_l1", rt_l, mt_l, "cantilever", spine_cid, spine_vid),
        ("chord_l2", mt_l, tt_l, "cantilever", spine_cid, spine_vid),
        ("chord_r1", rt_r, mt_r, "cantilever", spine_cid, spine_vid),
        ("chord_r2", mt_r, tt_r, "cantilever", spine_cid, spine_vid),
        ("bot_1", rb_c, mb_c, "chord", brace_cid, brace_vid),
        ("bot_2l", mb_c, tt_l, "chord", brace_cid, brace_vid),
        ("bot_2r", mb_c, tt_r, "chord", brace_cid, brace_vid),
        ("x_root", rt_l, rt_r, "beam", brace_cid, brace_vid),
        ("x_mid", mt_l, mt_r, "beam", brace_cid, brace_vid),
        ("x_tip", tt_l, tt_r, "beam", brace_cid, brace_vid),
        ("web_rl", rb_c, rt_l, "strut", brace_cid, brace_vid),
        ("web_rr", rb_c, rt_r, "strut", brace_cid, brace_vid),
        ("web_ml", mb_c, mt_l, "strut", brace_cid, brace_vid),
        ("web_mr", mb_c, mt_r, "strut", brace_cid, brace_vid),
        ("diag_l", rb_c, mt_l, "brace", brace_cid, brace_vid),
        ("diag_r", rb_c, mt_r, "brace", brace_cid, brace_vid),
    ]
    for tag, ni, nj, role, cid, vid in spine_edges:
        b.add_member(
            f"{spec.id}_{tag}",
            ni,
            nj,
            role=role,
            catalog_id=cid,
            variant_id=vid,
            name=f"Cantilever Tail {tag}",
            group=spec.group,
        )

    # Anchor root symmetrically into nearest existing rear rib/pier nodes for moment resistance
    excl = {rt_l, rt_r, rb_c, mt_l, mt_r, mb_c, tt_l, tt_r}
    for tag, rnid, min_y_f, max_y_f in (
        ("root_l", rt_l, None, oy + 0.15),
        ("root_r", rt_r, oy - 0.15, None),
    ):
        host = b.nearest_node_id(
            b.node_by_id[rnid].xyz_m,
            max_dist_m=4.5,
            min_y=min_y_f,
            max_y=max_y_f,
            exclude=excl,
        )
        if host is not None:
            b.add_member(
                f"{spec.id}_anchor_{tag}",
                rnid,
                host,
                role="strut",
                catalog_id=brace_cid,
                variant_id=brace_vid,
                name=f"Tail Root Moment Anchor {tag}",
                group=spec.group,
            )
    # Center bottom root node: anchor to a true centerline host if present, else symmetrically to BOTH ±Y rear rib nodes
    rb_xyz = b.node_by_id[rb_c].xyz_m
    center_host = b.nearest_node_id(
        rb_xyz,
        max_dist_m=4.5,
        min_y=oy - 0.2,
        max_y=oy + 0.2,
        exclude=excl,
    )
    if center_host is not None:
        b.add_member(
            f"{spec.id}_anchor_root_b",
            rb_c,
            center_host,
            role="strut",
            catalog_id=brace_cid,
            variant_id=brace_vid,
            name="Tail Root Moment Anchor root_b",
            group=spec.group,
        )
    else:
        for btag, min_y_f, max_y_f in (("root_bl", None, oy - 0.05), ("root_br", oy + 0.05, None)):
            shost = b.nearest_node_id(
                rb_xyz,
                max_dist_m=4.5,
                min_y=min_y_f,
                max_y=max_y_f,
                exclude=excl,
            )
            if shost is not None:
                b.add_member(
                    f"{spec.id}_anchor_{btag}",
                    rb_c,
                    shost,
                    role="strut",
                    catalog_id=brace_cid,
                    variant_id=brace_vid,
                    name=f"Tail Root Moment Anchor {btag}",
                    group=spec.group,
                )

    # Inclined back-span tension tie-back rod from mid/tip spine back to upper rear arch crown
    if spec.tieback_anchor_xyz_m is not None:
        nodes_before = len(b.nodes)
        tb_anchor = b.add_node(
            f"{spec.id}_tb_anc",
            spec.tieback_anchor_xyz_m,
            group=spec.group,
            snap_radius_m=1.2,
        )
        if len(b.nodes) > nodes_before:
            # The anchor did not snap onto existing structure: a free node held only by two pin-pin
            # tie-backs is a mechanism, so it must be an explicit (fixed) anchorage.
            tb_anchor = b.add_node(
                f"{spec.id}_tb_anc",
                spec.tieback_anchor_xyz_m,
                restraint="fixed",
                group=spec.group,
            )
    elif b.rib_grid_nodes:
        rear_ring = b.rib_grid_nodes[-1] if direction > 0 else b.rib_grid_nodes[0]
        tb_anchor = rear_ring[len(rear_ring) // 2]
    else:
        # Standalone anchorage: fixed (not pinned) so the rotational DOFs at this pure-pin joint
        # are determinate (a pinned anchor left a singular stiffness matrix).
        tb_anchor = b.add_node(
            f"{spec.id}_tb_anc",
            (root_x - direction * 1.5, oy, max(root_z + 2.4, tip_z + 1.5)),
            restraint="fixed",
            group=spec.group,
        )

    # Use a rigid tubular steel tie-back strut (CHS) so it carries both gravity tension
    # and wind-uplift compression without going slack under ULS4 wind reversal.
    b.add_member(
        f"{spec.id}_tieback_l",
        tb_anchor,
        mt_l,
        role="brace",
        catalog_id=brace_cid,
        variant_id=brace_vid,
        name="Tail Canopy Tie-Back Strut L",
        end_release_i="pinned",
        end_release_j="pinned",
        group=spec.group,
    )
    b.add_member(
        f"{spec.id}_tieback_r",
        tb_anchor,
        mt_r,
        role="brace",
        catalog_id=brace_cid,
        variant_id=brace_vid,
        name="Tail Canopy Tie-Back Strut R",
        end_release_i="pinned",
        end_release_j="pinned",
        group=spec.group,
    )

    # Lower diagonal compression strut(s) to rear pier/grade — symmetric V-pair when no centerline base exists
    if spec.lower_strut_anchor_xyz_m is not None:
        lo_anc = b.add_node(
            f"{spec.id}_lo_anc",
            spec.lower_strut_anchor_xyz_m,
            restraint="fixed",
            group="substructure",
            snap_radius_m=1.0,
        )
        b.add_member(
            f"{spec.id}_lo_strut",
            lo_anc,
            rb_c,
            role="strut",
            catalog_id=brace_cid,
            variant_id=brace_vid,
            name="Tail Root Lower Thrust Strut",
            group=spec.group,
        )
    else:
        lo_center = b.nearest_node_id(
            (root_x, oy, oz),
            max_dist_m=5.0,
            max_z=oz + 0.5,
            min_y=oy - 0.25,
            max_y=oy + 0.25,
            exclude=excl,
        )
        if lo_center is not None:
            b.add_member(
                f"{spec.id}_lo_strut",
                lo_center,
                rb_c,
                role="strut",
                catalog_id=brace_cid,
                variant_id=brace_vid,
                name="Tail Root Lower Thrust Strut",
                group=spec.group,
            )
        else:
            lo_l = b.nearest_node_id(
                (root_x, oy, oz),
                max_dist_m=5.5,
                max_z=oz + 0.5,
                max_y=oy - 0.05,
                exclude=excl,
            )
            lo_r = b.nearest_node_id(
                (root_x, oy, oz),
                max_dist_m=5.5,
                max_z=oz + 0.5,
                min_y=oy + 0.05,
                exclude=excl,
            )
            if lo_l is not None and lo_r is not None:
                b.add_member(
                    f"{spec.id}_lo_strut_l",
                    lo_l,
                    rb_c,
                    role="strut",
                    catalog_id=brace_cid,
                    variant_id=brace_vid,
                    name="Tail Root Lower Thrust Strut L",
                    group=spec.group,
                )
                b.add_member(
                    f"{spec.id}_lo_strut_r",
                    lo_r,
                    rb_c,
                    role="strut",
                    catalog_id=brace_cid,
                    variant_id=brace_vid,
                    name="Tail Root Lower Thrust Strut R",
                    group=spec.group,
                )
            else:
                lo_anc = b.add_node(f"{spec.id}_lo_anc", (root_x, oy, oz), restraint="fixed", group="substructure")
                b.add_member(
                    f"{spec.id}_lo_strut",
                    lo_anc,
                    rb_c,
                    role="strut",
                    catalog_id=brace_cid,
                    variant_id=brace_vid,
                    name="Tail Root Lower Thrust Strut",
                    group=spec.group,
                )

    # Cantilevered standing-seam canopy deck panels
    b.add_surface(
        f"{spec.id}_deck_1",
        [rt_l, rt_r, mt_r, mt_l],
        kind="cladding",
        catalog_id=spec.cladding_catalog_id,
        variant_id=spec.cladding_variant_id,
        name="Cantilever Tail Canopy Inner Deck",
        thickness_mm=75.0,
        mesh_subdivisions=2,
        dead_load_kn_m2=spec.dead_load_kn_m2,
        live_load_kn_m2=spec.live_load_kn_m2,
        wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
        group="envelope",
    )
    b.add_surface(
        f"{spec.id}_deck_2",
        [mt_l, mt_r, tt_r, tt_l],
        kind="cladding",
        catalog_id=spec.cladding_catalog_id,
        variant_id=spec.cladding_variant_id,
        name="Cantilever Tail Canopy Outer Deck",
        thickness_mm=65.0,
        mesh_subdivisions=2,
        dead_load_kn_m2=spec.dead_load_kn_m2,
        live_load_kn_m2=spec.live_load_kn_m2,
        wind_pressure_kn_m2=spec.wind_pressure_kn_m2,
        group="envelope",
    )


def _expand_mezzanine_deck(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Interior steel-framed mezzanine deck with grounded columns, primary/secondary beams, X-bracing, and RCC slab."""
    ox, oy, oz = spec.origin_m
    elev_z = oz + float(spec.elevation_z_m if spec.elevation_z_m is not None else 3.2)
    x_min = float(spec.x_min_m if spec.x_min_m is not None else (ox - 0.5 * float(spec.length_m or 6.5)))
    x_max = float(spec.x_max_m if spec.x_max_m is not None else (ox + 0.5 * float(spec.length_m or 6.5)))
    width_m = float(spec.width_m or 4.8)
    # Keep mezzanine columns clear of existing perimeter battered piers / arch ribs AND perimeter footings
    perim_ys = [
        abs(n.xyz_m[1] - oy)
        for n in b.nodes
        if (x_min - 1.5) <= n.xyz_m[0] <= (x_max + 1.5)
        and (oz + 0.1) <= n.xyz_m[2] <= (elev_z + 1.0)
        and abs(n.xyz_m[1] - oy) >= 1.4
    ]
    if perim_ys:
        max_clear_width = max(2.2, 2.0 * (min(perim_ys) - 0.65))
        if width_m > max_clear_width:
            width_m = max_clear_width
    grounded_perim_ys = [
        abs(n.xyz_m[1] - oy)
        for n in b.nodes
        if n.restraint != "none"
        and abs(n.xyz_m[2] - oz) <= 0.5
        and (x_min - 1.5) <= n.xyz_m[0] <= (x_max + 1.5)
        and abs(n.xyz_m[1] - oy) >= 2.2
    ]
    if grounded_perim_ys:
        max_footing_clear_width = max(2.2, 2.0 * (min(grounded_perim_ys) - 1.45))
        if width_m > max_footing_clear_width:
            width_m = max_footing_clear_width
    nx = max(1, min(int(spec.bays_x), max(1, int((x_max - x_min) / 2.0))))
    ny = max(1, min(int(spec.bays_y), max(1, int(width_m / 1.8))))

    col_cid = spec.catalog_id or "str_steel_i_section"
    col_vid = spec.variant_id or "ISHB-350"
    bm_cid = spec.secondary_catalog_id or "str_steel_i_section"
    bm_vid = spec.secondary_variant_id or "ISMB-300"

    base_grid: list[list[str]] = []
    top_grid: list[list[str]] = []
    for ix in range(nx + 1):
        x = x_min + (ix / nx) * (x_max - x_min)
        b_row: list[str] = []
        t_row: list[str] = []
        for iy in range(ny + 1):
            y = oy - 0.5 * width_m + (iy / ny) * width_m
            bn = b.add_node(f"{spec.id}_b_{ix}_{iy}", (x, y, oz), restraint="fixed", group="substructure")
            tn = b.add_node(f"{spec.id}_t_{ix}_{iy}", (x, y, elev_z), restraint="none", group=spec.group)
            b_row.append(bn)
            t_row.append(tn)
            b.add_member(
                f"{spec.id}_col_{ix}_{iy}",
                bn,
                tn,
                role="column",
                catalog_id=col_cid,
                variant_id=col_vid,
                name=f"Mezzanine Column C{ix + 1}-{iy + 1}",
                group=spec.group,
            )
        base_grid.append(b_row)
        top_grid.append(t_row)

    # Beams along X and Y + mezzanine RCC slab bays
    for ix in range(nx + 1):
        for iy in range(ny + 1):
            if ix < nx:
                b.add_member(
                    f"{spec.id}_bmx_{ix}_{iy}",
                    top_grid[ix][iy],
                    top_grid[ix + 1][iy],
                    role="beam",
                    catalog_id=bm_cid,
                    variant_id=bm_vid,
                    name=f"Mezzanine Main Beam X{ix + 1}-{iy + 1}",
                    group=spec.group,
                )
            if iy < ny:
                b.add_member(
                    f"{spec.id}_bmy_{ix}_{iy}",
                    top_grid[ix][iy],
                    top_grid[ix][iy + 1],
                    role="beam",
                    catalog_id=bm_cid,
                    variant_id=bm_vid,
                    name=f"Mezzanine Cross Beam Y{ix + 1}-{iy + 1}",
                    group=spec.group,
                )
            if ix < nx and iy < ny:
                b.add_surface(
                    f"{spec.id}_slab_{ix}_{iy}",
                    [top_grid[ix][iy], top_grid[ix + 1][iy], top_grid[ix + 1][iy + 1], top_grid[ix][iy + 1]],
                    kind="slab",
                    catalog_id="str_rcc_slab",
                    variant_id="RCC-SLAB-150",
                    name=f"Mezzanine Deck Slab {ix + 1}-{iy + 1}",
                    thickness_mm=150.0,
                    mesh_subdivisions=2,
                    dead_load_kn_m2=1.2,
                    live_load_kn_m2=max(2.5, spec.live_load_kn_m2),
                    wind_pressure_kn_m2=0.0,
                    group=spec.group,
                )

    # Vertical X-bracing in end bays for lateral stability
    if spec.include_x_bracing:
        for iy in (0, ny):
            b.add_member(
                f"{spec.id}_xbrA_x0_{iy}",
                base_grid[0][iy],
                top_grid[1][iy],
                role="brace",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
                name=f"Mezzanine Vertical X-Brace A {iy}",
                end_release_i="pinned",
                end_release_j="pinned",
                group=spec.group,
            )
            b.add_member(
                f"{spec.id}_xbrB_x0_{iy}",
                base_grid[1][iy],
                top_grid[0][iy],
                role="brace",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
                name=f"Mezzanine Vertical X-Brace B {iy}",
                end_release_i="pinned",
                end_release_j="pinned",
                group=spec.group,
            )


def _expand_custom_curved_member(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """General-purpose curved structural member sampled directly into stitched nodes and chord segments."""
    assert spec.start_xyz_m is not None and spec.end_xyz_m is not None
    p0 = spec.start_xyz_m
    p1 = spec.end_xyz_m
    n_seg = max(2, int(spec.segments))
    cid = spec.catalog_id or "str_steel_hollow_section"
    vid = spec.variant_id or "CHS-168X6"

    if spec.mid_xyz_m is not None:
        m = spec.mid_xyz_m
        ctrl = (
            2.0 * m[0] - 0.5 * (p0[0] + p1[0]),
            2.0 * m[1] - 0.5 * (p0[1] + p1[1]),
            2.0 * m[2] - 0.5 * (p0[2] + p1[2]),
        )
        pts = [
            (
                (1.0 - t) ** 2 * p0[0] + 2.0 * (1.0 - t) * t * ctrl[0] + t * t * p1[0],
                (1.0 - t) ** 2 * p0[1] + 2.0 * (1.0 - t) * t * ctrl[1] + t * t * p1[1],
                (1.0 - t) ** 2 * p0[2] + 2.0 * (1.0 - t) * t * ctrl[2] + t * t * p1[2],
            )
            for t in (k / n_seg for k in range(n_seg + 1))
        ]
    else:
        rise = float(spec.rise_m if spec.rise_m is not None else max(0.8, 0.22 * math.dist(p0, p1)))
        pts = []
        for k in range(n_seg + 1):
            t = k / n_seg
            s = 2.0 * t - 1.0
            factor = _arch_z_factor(
                "catenary" if spec.curve_type == "catenary_arch" else "parabolic",
                s,
            )
            pts.append(
                (
                    p0[0] + (p1[0] - p0[0]) * t,
                    p0[1] + (p1[1] - p0[1]) * t,
                    p0[2] + (p1[2] - p0[2]) * t + rise * factor,
                )
            )

    nids: list[str] = []
    for k, pt in enumerate(pts):
        restraint = spec.restraint_start if k == 0 else (spec.restraint_end if k == n_seg else "none")
        nids.append(b.add_node(f"{spec.id}_n{k}", pt, restraint=restraint, group=spec.group, snap_radius_m=0.05))
    for k in range(n_seg):
        b.add_member(
            f"{spec.id}_seg{k}",
            nids[k],
            nids[k + 1],
            role="arch_rib",
            catalog_id=cid,
            variant_id=vid,
            name=f"{spec.label or spec.id} Seg {k + 1}",
            group=spec.group,
        )


def _bay_positions(start: float, extent: float, spacing: float, *, max_bays: int) -> list[float]:
    n = max(1, min(max_bays, int(round(extent / max(1.5, spacing)))))
    return [start + extent * k / n for k in range(n + 1)]


def _expand_portal_frame_hall(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Steel portal-frame hall (theatre/auditorium shell, warehouse, sports hall, factory).

    Frames span Y at each X bay station: fixed-base columns, tapered PEB rafters to a ridge, eave and
    ridge longitudinal ties, end-bay wall/roof X-bracing and roof cladding panels.
    """
    ox, oy, oz = spec.origin_m
    length_m = float(spec.length_m or 30.0)
    span_m = float(spec.width_m or 18.0)
    eave_z = oz + float(spec.eave_height_m or spec.height_m or 8.0)
    ridge_z = eave_z + float(spec.ridge_rise_m if spec.ridge_rise_m is not None else max(0.6, 0.08 * span_m))
    xs = _bay_positions(ox - 0.5 * length_m, length_m, float(spec.bay_spacing_m or 6.0), max_bays=16)
    y_l, y_r = oy - 0.5 * span_m, oy + 0.5 * span_m

    col_cid = spec.catalog_id or "str_steel_i_section"
    col_vid = spec.variant_id or "ISHB-350"
    raf_cid = spec.secondary_catalog_id or "str_steel_peb_tapered"
    raf_vid = spec.secondary_variant_id or "PLATE-GIRDER-900"

    frames: list[tuple[str, str, str, str, str]] = []
    for k, x in enumerate(xs):
        bl = b.add_node(f"{spec.id}_bl_{k}", (x, y_l, oz), restraint="fixed", group="substructure")
        br = b.add_node(f"{spec.id}_br_{k}", (x, y_r, oz), restraint="fixed", group="substructure")
        el = b.add_node(f"{spec.id}_el_{k}", (x, y_l, eave_z), group=spec.group)
        er = b.add_node(f"{spec.id}_er_{k}", (x, y_r, eave_z), group=spec.group)
        rg = b.add_node(f"{spec.id}_rg_{k}", (x, oy, ridge_z), group=spec.group)
        frames.append((bl, br, el, er, rg))
        b.add_member(f"{spec.id}_col_l_{k}", bl, el, role="column", catalog_id=col_cid, variant_id=col_vid,
                     name=f"Portal Column L{k + 1}", group=spec.group)
        b.add_member(f"{spec.id}_col_r_{k}", br, er, role="column", catalog_id=col_cid, variant_id=col_vid,
                     name=f"Portal Column R{k + 1}", group=spec.group)
        b.add_member(f"{spec.id}_raf_l_{k}", el, rg, role="beam", catalog_id=raf_cid, variant_id=raf_vid,
                     name=f"Portal Rafter L{k + 1}", group=spec.group)
        b.add_member(f"{spec.id}_raf_r_{k}", er, rg, role="beam", catalog_id=raf_cid, variant_id=raf_vid,
                     name=f"Portal Rafter R{k + 1}", group=spec.group)

    for k in range(len(frames) - 1):
        a, c = frames[k], frames[k + 1]
        for tag, ia in (("eave_l", 2), ("eave_r", 3), ("ridge", 4)):
            b.add_member(f"{spec.id}_{tag}_{k}", a[ia], c[ia], role="beam", catalog_id="str_steel_i_section",
                         variant_id="ISMB-300", name=f"Hall {tag.replace('_', ' ').title()} Tie {k + 1}", group=spec.group)
        if spec.cladding_catalog_id:
            b.add_surface(f"{spec.id}_roof_l_{k}", [a[2], c[2], c[4], a[4]], kind="cladding",
                          catalog_id=spec.cladding_catalog_id, variant_id=spec.cladding_variant_id,
                          name=f"Hall Roof Panel L{k + 1}", thickness_mm=60.0, mesh_subdivisions=2,
                          dead_load_kn_m2=spec.dead_load_kn_m2, live_load_kn_m2=min(1.5, spec.live_load_kn_m2),
                          wind_pressure_kn_m2=spec.wind_pressure_kn_m2, group="envelope")
            b.add_surface(f"{spec.id}_roof_r_{k}", [a[3], c[3], c[4], a[4]], kind="cladding",
                          catalog_id=spec.cladding_catalog_id, variant_id=spec.cladding_variant_id,
                          name=f"Hall Roof Panel R{k + 1}", thickness_mm=60.0, mesh_subdivisions=2,
                          dead_load_kn_m2=spec.dead_load_kn_m2, live_load_kn_m2=min(1.5, spec.live_load_kn_m2),
                          wind_pressure_kn_m2=spec.wind_pressure_kn_m2, group="envelope")

    if spec.include_x_bracing and len(frames) >= 2:
        for k in sorted({0, len(frames) - 2}):
            a, c = frames[k], frames[k + 1]
            # Crossed wall bracing (both diagonals) on each long wall of the end bays
            for side, (base_i, eave_i) in (("l", (0, 2)), ("r", (1, 3))):
                b.add_member(f"{spec.id}_wbr_{side}_{k}", a[base_i], c[eave_i], role="brace",
                             catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6",
                             name=f"Hall Wall Brace {side.upper()}{k + 1}A", end_release_i="pinned",
                             end_release_j="pinned", group=spec.group)
                b.add_member(f"{spec.id}_wbx_{side}_{k}", c[base_i], a[eave_i], role="brace",
                             catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6",
                             name=f"Hall Wall Brace {side.upper()}{k + 1}B", end_release_i="pinned",
                             end_release_j="pinned", group=spec.group)
            # Roof-plane bracing so the ridge line is restrained longitudinally (wind girder)
            for side, eave_i in (("l", 2), ("r", 3)):
                b.add_member(f"{spec.id}_rbr_{side}_{k}", a[eave_i], c[4], role="brace",
                             catalog_id="str_steel_hollow_section", variant_id="CHS-168X6",
                             name=f"Hall Roof Brace {side.upper()}{k + 1}A", end_release_i="pinned",
                             end_release_j="pinned", group=spec.group)
                b.add_member(f"{spec.id}_rbx_{side}_{k}", c[eave_i], a[4], role="brace",
                             catalog_id="str_steel_hollow_section", variant_id="CHS-168X6",
                             name=f"Hall Roof Brace {side.upper()}{k + 1}B", end_release_i="pinned",
                             end_release_j="pinned", group=spec.group)


def _expand_moment_frame_grid(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Multi-storey RCC moment-frame grid (offices, schools, hospitals, housing) with floor slabs."""
    ox, oy, oz = spec.origin_m
    length_m = float(spec.length_m or 18.0)
    width_m = float(spec.width_m or 12.0)
    bay = float(spec.bay_spacing_m or 6.0)
    floors = max(1, int(spec.floors))
    h = float(spec.storey_height_m)
    xs = _bay_positions(ox - 0.5 * length_m, length_m, bay, max_bays=8)
    ys = _bay_positions(oy - 0.5 * width_m, width_m, bay, max_bays=6)
    # Keep the analytical model bounded (blueprint node cap 240).
    while len(xs) * len(ys) * (floors + 1) > 230 and floors > 1:
        floors -= 1

    col_cid = spec.catalog_id or "str_rcc_column"
    col_vid = spec.variant_id or "RCC-COL-400X400"
    bm_cid = spec.secondary_catalog_id or "str_rcc_beam"
    bm_vid = spec.secondary_variant_id or "RCC-BM-230X400"

    grid: list[list[list[str]]] = []
    for lv in range(floors + 1):
        z = oz + lv * h
        level: list[list[str]] = []
        for ix, x in enumerate(xs):
            row: list[str] = []
            for iy, y in enumerate(ys):
                row.append(b.add_node(f"{spec.id}_n{lv}_{ix}_{iy}", (x, y, z),
                                      restraint="fixed" if lv == 0 else "none",
                                      group="substructure" if lv == 0 else spec.group))
            level.append(row)
        grid.append(level)

    for lv in range(1, floors + 1):
        for ix in range(len(xs)):
            for iy in range(len(ys)):
                b.add_member(f"{spec.id}_c{lv}_{ix}_{iy}", grid[lv - 1][ix][iy], grid[lv][ix][iy], role="column",
                             catalog_id=col_cid, variant_id=col_vid, name=f"Column L{lv} {ix + 1}-{iy + 1}", group=spec.group)
                if ix + 1 < len(xs):
                    b.add_member(f"{spec.id}_bx{lv}_{ix}_{iy}", grid[lv][ix][iy], grid[lv][ix + 1][iy], role="beam",
                                 catalog_id=bm_cid, variant_id=bm_vid, name=f"Beam X L{lv} {ix + 1}-{iy + 1}", group=spec.group)
                if iy + 1 < len(ys):
                    b.add_member(f"{spec.id}_by{lv}_{ix}_{iy}", grid[lv][ix][iy], grid[lv][ix][iy + 1], role="beam",
                                 catalog_id=bm_cid, variant_id=bm_vid, name=f"Beam Y L{lv} {ix + 1}-{iy + 1}", group=spec.group)
                if spec.include_floor_slab and ix + 1 < len(xs) and iy + 1 < len(ys):
                    b.add_surface(f"{spec.id}_slab{lv}_{ix}_{iy}",
                                  [grid[lv][ix][iy], grid[lv][ix + 1][iy], grid[lv][ix + 1][iy + 1], grid[lv][ix][iy + 1]],
                                  kind="slab", catalog_id="str_rcc_slab", variant_id="RCC-SLAB-150",
                                  name=f"Floor Slab L{lv} {ix + 1}-{iy + 1}", thickness_mm=150.0, mesh_subdivisions=2,
                                  dead_load_kn_m2=1.5, live_load_kn_m2=max(2.5, spec.live_load_kn_m2),
                                  wind_pressure_kn_m2=0.0, group=spec.group)


def _expand_core_tower_box(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Braced steel core / tower box (lift or stair core, stage fly tower, lookout or water tower frame)."""
    ox, oy, oz = spec.origin_m
    wx = float(spec.length_m or 6.0)
    wy = float(spec.width_m or 6.0)
    height = float(spec.height_m or (spec.floors * spec.storey_height_m if spec.floors > 1 else 18.0))
    n_lv = max(1, min(12, int(round(height / max(2.5, spec.storey_height_m)))))
    corners = [(ox - 0.5 * wx, oy - 0.5 * wy), (ox + 0.5 * wx, oy - 0.5 * wy),
               (ox + 0.5 * wx, oy + 0.5 * wy), (ox - 0.5 * wx, oy + 0.5 * wy)]
    col_cid = spec.catalog_id or "str_steel_i_section"
    col_vid = spec.variant_id or "ISHB-350"

    levels: list[list[str]] = []
    for lv in range(n_lv + 1):
        z = oz + height * lv / n_lv
        levels.append([
            b.add_node(f"{spec.id}_n{lv}_{c}", (cx, cy, z), restraint="fixed" if lv == 0 else "none",
                       group="substructure" if lv == 0 else spec.group)
            for c, (cx, cy) in enumerate(corners)
        ])
    for lv in range(1, n_lv + 1):
        for c in range(4):
            nxt = (c + 1) % 4
            b.add_member(f"{spec.id}_col{lv}_{c}", levels[lv - 1][c], levels[lv][c], role="column",
                         catalog_id=col_cid, variant_id=col_vid, name=f"Core Column L{lv} C{c + 1}", group=spec.group)
            b.add_member(f"{spec.id}_ring{lv}_{c}", levels[lv][c], levels[lv][nxt], role="beam",
                         catalog_id="str_steel_i_section", variant_id="ISMB-300",
                         name=f"Core Ring Beam L{lv} F{c + 1}", group=spec.group)
            if spec.include_x_bracing:
                # One diagonal per face per storey, alternating direction (single-diagonal K-free bracing).
                a_n, b_n = (levels[lv - 1][c], levels[lv][nxt]) if lv % 2 else (levels[lv - 1][nxt], levels[lv][c])
                b.add_member(f"{spec.id}_br{lv}_{c}", a_n, b_n, role="brace", catalog_id="str_steel_hollow_section",
                             variant_id="CHS-168X6", name=f"Core Face Brace L{lv} F{c + 1}",
                             end_release_i="pinned", end_release_j="pinned", group=spec.group)


def _expand_raked_seating_tier(b: _BlueprintBuilder, spec: ParametricAssemblySpec) -> None:
    """Raked audience seating (theatre stalls, auditorium, grandstand) on steel rakers and columns.

    Tiers rise along +X (or -X with direction_x=-1) from the origin; rakers run at each Y bay line,
    supported by fixed-base columns every few tiers, with inclined precast seating plates between rakers.
    """
    ox, oy, oz = spec.origin_m
    direction = float(spec.direction_x)
    n = max(2, int(spec.tier_count))
    run = n * float(spec.tier_depth_m)
    rise = n * float(spec.tier_rise_m)
    width_m = float(spec.width_m or 12.0)
    ys = _bay_positions(oy - 0.5 * width_m, width_m, float(spec.bay_spacing_m or 6.0), max_bays=8)
    support_every = max(2, int(round(2.7 / float(spec.tier_depth_m))))
    stations = sorted(set(list(range(0, n + 1, support_every)) + [n]))
    rk_cid = spec.secondary_catalog_id or "str_steel_i_section"
    rk_vid = spec.secondary_variant_id or "ISMB-300"
    col_cid = spec.catalog_id or "str_steel_i_section"
    col_vid = spec.variant_id or "ISHB-350"

    raker_nodes: list[list[str]] = []
    for j, y in enumerate(ys):
        line: list[str] = []
        for s in stations:
            x = ox + direction * run * s / n
            z = oz + rise * s / n
            line.append(b.add_node(f"{spec.id}_rk{j}_{s}", (x, y, z), restraint="fixed" if s == 0 else "none",
                                   group="substructure" if s == 0 else spec.group))
        raker_nodes.append(line)
        for k in range(len(stations) - 1):
            b.add_member(f"{spec.id}_raker{j}_{k}", line[k], line[k + 1], role="beam", catalog_id=rk_cid,
                         variant_id=rk_vid, name=f"Seating Raker {j + 1}.{k + 1}", group=spec.group)
        for k, s in enumerate(stations):
            if s == 0:
                continue
            x = ox + direction * run * s / n
            base = b.add_node(f"{spec.id}_cb{j}_{s}", (x, y, oz), restraint="fixed", group="substructure")
            b.add_member(f"{spec.id}_rcol{j}_{s}", base, line[k], role="column", catalog_id=col_cid,
                         variant_id=col_vid, name=f"Raker Column {j + 1}.{k}", group=spec.group)
    for j in range(len(ys) - 1):
        for k in range(len(stations) - 1):
            a, c = raker_nodes[j], raker_nodes[j + 1]
            if k > 0:
                b.add_member(f"{spec.id}_tie{j}_{k}", a[k], c[k], role="beam", catalog_id="str_steel_i_section",
                             variant_id="ISMB-300", name=f"Seating Cross Tie {j + 1}.{k}", group=spec.group)
            b.add_surface(f"{spec.id}_seat{j}_{k}", [a[k], a[k + 1], c[k + 1], c[k]], kind="slab",
                          catalog_id="str_rcc_slab", variant_id="RCC-SLAB-150",
                          name=f"Precast Seating Units {j + 1}.{k + 1}", thickness_mm=150.0, mesh_subdivisions=2,
                          dead_load_kn_m2=1.2, live_load_kn_m2=max(4.0, spec.live_load_kn_m2),
                          wind_pressure_kn_m2=0.0, group=spec.group)
        top = len(stations) - 1
        b.add_member(f"{spec.id}_tie{j}_{top}", raker_nodes[j][top], raker_nodes[j + 1][top], role="beam",
                     catalog_id="str_steel_i_section", variant_id="ISMB-300",
                     name=f"Seating Top Tie {j + 1}", group=spec.group)


def expand_parametric_blueprint(
    blueprint: UniversalStructureBlueprint,
    *,
    stitch_tol_m: float = 1e-3,
) -> UniversalStructureBlueprint:
    """Expand any `parametric_assemblies` into a canonical stitched `UniversalStructureBlueprint`.

    Idempotent: if `parametric_assemblies` is empty, returns `blueprint` unchanged.
    """
    if not blueprint.parametric_assemblies:
        return blueprint

    builder = _BlueprintBuilder(blueprint, stitch_tol_m=stitch_tol_m)
    # Process primary shells first so dependent assemblies (piers, atrium, skylights, tail) can snap cleanly
    order_rank = {
        "portal_frame_hall": 0,
        "moment_frame_grid": 0,
        "core_tower_box": 1,
        "raked_seating_tier": 2,
        "ribbed_arch_shell": 0,
        "custom_curved_member": 1,
        "battered_pier_foundation": 2,
        "mezzanine_deck": 3,
        "portal_atrium_ring": 4,
        "space_frame_skylight": 5,
        "cantilever_tail_spine": 6,
    }
    ordered_specs = sorted(
        blueprint.parametric_assemblies,
        key=lambda sp: order_rank.get(sp.kind, 99),
    )

    handlers = {
        "ribbed_arch_shell": _expand_ribbed_arch_shell,
        "portal_atrium_ring": _expand_portal_atrium_ring,
        "space_frame_skylight": _expand_space_frame_skylight,
        "cantilever_tail_spine": _expand_cantilever_tail_spine,
        "battered_pier_foundation": _expand_battered_pier_foundation,
        "mezzanine_deck": _expand_mezzanine_deck,
        "custom_curved_member": _expand_custom_curved_member,
        "portal_frame_hall": _expand_portal_frame_hall,
        "moment_frame_grid": _expand_moment_frame_grid,
        "core_tower_box": _expand_core_tower_box,
        "raked_seating_tier": _expand_raked_seating_tier,
    }
    expanded_kinds: list[str] = []
    for sp in ordered_specs:
        handlers[sp.kind](builder, sp)
        expanded_kinds.append(sp.kind)

    subsystems = blueprint.subsystems
    if builder.preferred_foundation_system and subsystems.foundation_system == "auto":
        subsystems = subsystems.model_copy(
            update={"foundation_system": builder.preferred_foundation_system}
        )

    meta = dict(blueprint.metadata or {})
    meta["expanded_parametric_assemblies"] = expanded_kinds
    meta["parametric_assembly_count"] = len(ordered_specs)

    return blueprint.model_copy(
        update={
            "nodes": builder.nodes,
            "members": builder.members,
            "surfaces": builder.surfaces,
            "parametric_assemblies": [],
            "subsystems": subsystems,
            "metadata": meta,
        }
    )
