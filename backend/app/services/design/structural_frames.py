"""Parametric Primary Structural Frame & Connection Assembly Generators (Plan 04 §4.1-4.3).

Generates connected, editable 3D structural skeletons built from Plan 04 Universal Components:
  1. Multi-bay, multi-story RCC building frame (pedestals, rect/circular columns, primary/secondary beams,
     solid / flat drop-panel & capital / waffle slabs, shear core wall, dog-legged staircase).
  2. Steel Pre-Engineered Building (PEB) shed (tapered columns & rafters, bolted baseplates & moment
     end-plate haunches, Z/C purlins, CHS X-bracing, gusset plates, optional roof Warren truss).
  3. Timber & Long-Span Roofs (glulam parabolic arches + CLT deck panels, ribbed/MERO space-frame dome,
     or mast + stay-cable + anticlastic hypar/PTFE tensile membrane canopy).
  4. Physical connectivity & connection-seating audit (`audit_structural_connectivity`).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.design.hardware_catalog import build_hardware_component
from app.services.design.standard_physics_sizer import (
    size_longspan_physics,
    size_peb_portal_physics,
    size_rcc_frame_physics,
)
from app.services.design.structural_catalog import build_structural_component


class RccFrameSpec(BaseModel):
    assembly_id: str = "rcc-frame-1"
    bays_x: int = Field(default=2, ge=1, le=6)
    bays_y: int = Field(default=2, ge=1, le=6)
    bay_x_m: float = Field(default=6.0, gt=2.0, le=12.0)
    bay_y_m: float = Field(default=5.0, gt=2.0, le=12.0)
    stories: int = Field(default=2, ge=1, le=10)
    story_height_m: float = Field(default=3.6, gt=2.4, le=6.0)
    slab_system: Literal["two_way_solid", "flat_drop_panel", "waffle_ribbed"] = "two_way_solid"
    column_shape: Literal["rectangular", "circular"] = "rectangular"
    include_core_and_stair: bool = True
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    live_load_kn_m2: float = Field(default=4.0, ge=0.0, le=20.0)
    wind_speed_ms: float = Field(default=44.0, ge=15.0, le=85.0)
    seismic_zone: str = "III"
    soil_bearing_kpa: float = Field(default=220.0, ge=50.0, le=2000.0)


class PebShedSpec(BaseModel):
    assembly_id: str = "peb-shed-1"
    bays: int = Field(default=3, ge=1, le=10)
    span_m: float = Field(default=18.0, gt=6.0, le=45.0)
    bay_spacing_m: float = Field(default=6.0, gt=3.0, le=12.0)
    eave_height_m: float = Field(default=7.5, gt=3.5, le=18.0)
    ridge_height_m: float = Field(default=9.8, gt=4.0, le=24.0)
    support_type: Literal["pinned", "fixed"] = "pinned"
    include_connections: bool = True
    include_bracing_and_purlins: bool = True
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    roof_load_kn_m: float = Field(default=12.0, ge=0.0, le=80.0)
    wind_speed_ms: float = Field(default=44.0, ge=15.0, le=85.0)
    live_load_kn_m2: float = Field(default=0.75, ge=0.25, le=10.0)
    soil_bearing_kpa: float = Field(default=200.0, ge=50.0, le=2000.0)


class LongSpanSpec(BaseModel):
    assembly_id: str = "longspan-1"
    roof_type: Literal["glulam_clt_hall", "ribbed_space_dome", "hypar_tensile_canopy"] = "glulam_clt_hall"
    span_m: float = Field(default=18.0, gt=6.0, le=50.0)
    length_m: float = Field(default=24.0, gt=6.0, le=60.0)
    bays: int = Field(default=3, ge=2, le=8)
    rise_m: float = Field(default=4.5, gt=1.5, le=15.0)
    eave_height_m: float = Field(default=4.0, ge=0.0, le=14.0)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    roof_load_kn_m: float = Field(default=9.0, ge=0.0, le=60.0)
    wind_speed_ms: float = Field(default=42.0, ge=15.0, le=85.0)
    live_load_kn_m2: float = Field(default=1.5, ge=0.25, le=15.0)


def euler_zyx_from_basis(
    ex: tuple[float, float, float],
    ey: tuple[float, float, float],
    ez: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Return ZYX Euler angles (deg) for orthonormal basis columns [ex, ey, ez]."""
    r00, r10, r20 = ex[0], ex[1], ex[2]
    r01, r11, r21 = ey[0], ey[1], ey[2]
    r22 = ez[2]

    pitch = math.asin(max(-1.0, min(1.0, -r20)))
    if math.cos(pitch) > 1e-6:
        roll = math.atan2(r21, r22)
        yaw = math.atan2(r10, r00)
    else:
        roll = 0.0
        yaw = math.atan2(-r01, r11)
    return (round(math.degrees(roll), 2), round(math.degrees(pitch), 2), round(math.degrees(yaw), 2))


def _rotation_deg_from_endpoints(
    start: tuple[float, float, float],
    end: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Return ZYX Euler angles (deg) mapping local +Z along (end - start) and local +Y in upward vertical plane."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dz = end[2] - start[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-6:
        return (0.0, 0.0, 0.0)
    ez = (dx / L, dy / L, dz / L)
    # Choose reference up to keep member strong-axis web depth vertical (+Z) when non-vertical
    if abs(ez[2]) > 0.99:
        ex = (1.0, 0.0, 0.0)
        ey = (
            ez[1] * ex[2] - ez[2] * ex[1],
            ez[2] * ex[0] - ez[0] * ex[2],
            ez[0] * ex[1] - ez[1] * ex[0],
        )
    else:
        # World up = (0, 0, 1); ex = up x ez
        ux, uy, uz = 0.0, 0.0, 1.0
        ex_raw = (uy * ez[2] - uz * ez[1], uz * ez[0] - ux * ez[2], ux * ez[1] - uy * ez[0])
        en = math.sqrt(sum(c * c for c in ex_raw))
        ex = (ex_raw[0] / en, ex_raw[1] / en, ex_raw[2] / en)
        ey = (
            ez[1] * ex[2] - ez[2] * ex[1],
            ez[2] * ex[0] - ez[0] * ex[2],
            ez[0] * ex[1] - ez[1] * ex[0],
        )

    return euler_zyx_from_basis(ex, ey, ez)


def _line_member(
    *,
    catalog_id: str,
    component_id: str,
    variant_id: str | None,
    name: str,
    start_pt_m: tuple[float, float, float],
    end_pt_m: tuple[float, float, float],
    node_i: int,
    node_j: int,
    assembly_id: str,
    assembly_role: str,
    layer: str | None = None,
    category: str | None = None,
    support_restraint: str | None = None,
    end_release_i: str = "fixed",
    end_release_j: str = "fixed",
    load_udl_kn_m: float = 0.0,
    host_component_id: str | None = None,
    dim_overrides: dict[str, float] | None = None,
    profile_override: str | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    mid = (
        round((start_pt_m[0] + end_pt_m[0]) * 0.5, 4),
        round((start_pt_m[1] + end_pt_m[1]) * 0.5, 4),
        round((start_pt_m[2] + end_pt_m[2]) * 0.5, 4),
    )
    rot = _rotation_deg_from_endpoints(start_pt_m, end_pt_m)
    L_mm = max(50.0, round(math.sqrt(sum((b - a) ** 2 for a, b in zip(start_pt_m, end_pt_m))) * 1000.0, 2))
    ov = {"length_mm": L_mm, **(dim_overrides or {})}
    return build_structural_component(
        catalog_id=catalog_id,
        component_id=component_id,
        variant_id=variant_id,
        name=name,
        layer=layer,
        category=category,
        position_m=mid,
        rotation_deg=rot,
        start_pt_m=(round(start_pt_m[0], 4), round(start_pt_m[1], 4), round(start_pt_m[2], 4)),
        end_pt_m=(round(end_pt_m[0], 4), round(end_pt_m[1], 4), round(end_pt_m[2], 4)),
        profile_override=profile_override,
        dimension_overrides_mm=ov,
        end_release_i=end_release_i,
        end_release_j=end_release_j,
        support_restraint=support_restraint,
        analytical_node_i=node_i,
        analytical_node_j=node_j,
        load_udl_kn_m=load_udl_kn_m,
        host_component_id=host_component_id,
        assembly_id=assembly_id,
        assembly_role=assembly_role,
        extras=extras,
    )


def generate_rcc_building_frame(spec: RccFrameSpec) -> dict[str, Any]:
    """Generate a connected multi-bay, multi-story RCC frame assembly (Plan 04 §4.1)."""
    phys = size_rcc_frame_physics(
        width_m=spec.bays_x * spec.bay_x_m,
        depth_m=spec.bays_y * spec.bay_y_m,
        bays_x=spec.bays_x,
        bays_y=spec.bays_y,
        stories=spec.stories,
        floor_height_m=spec.story_height_m,
        live_load_kpa=spec.live_load_kn_m2 if spec.live_load_kn_m2 > 0 else 4.0,
        wind_speed_ms=spec.wind_speed_ms,
        seismic_zone=spec.seismic_zone,
        soil_bearing_kpa=spec.soil_bearing_kpa,
        baseline_col_w_m=0.40,
        baseline_col_d_m=0.40,
        baseline_beam_w_m=0.30,
        baseline_beam_d_m=0.50,
    )
    col_w_m, col_d_m = phys["column_size_m"]
    beam_w_m, beam_d_m = phys["beam_size_m"]
    slab_thk_m = phys["slab_thickness_m"]
    ox, oy, oz = spec.origin_m
    xs = [ox + i * spec.bay_x_m for i in range(spec.bays_x + 1)]
    ys = [oy + j * spec.bay_y_m for j in range(spec.bays_y + 1)]
    zs = [oz + k * spec.story_height_m for k in range(spec.stories + 1)]

    node_id_map: dict[tuple[int, int, int], int] = {}
    nid = 1
    for k in range(spec.stories + 1):
        for j in range(spec.bays_y + 1):
            for i in range(spec.bays_x + 1):
                node_id_map[(i, j, k)] = nid
                nid += 1

    components: list[dict[str, Any]] = []
    col_var = "RCC-COL-CIR-600" if spec.column_shape == "circular" else "RCC-COL-400X400"
    col_prof = "chs_tube" if spec.column_shape == "circular" else "rcc_column"
    col_dim_ov = (
        {"diameter_mm": round(max(600.0, col_d_m * 1000.0), 1), "width_mm": round(max(600.0, col_w_m * 1000.0), 1), "height_mm": round(max(600.0, col_d_m * 1000.0), 1)}
        if spec.column_shape == "circular"
        else {"width_mm": round(col_w_m * 1000.0, 1), "height_mm": round(col_d_m * 1000.0, 1)}
    )
    beam_dim_ov = {"width_mm": round(beam_w_m * 1000.0, 1), "height_mm": round(beam_d_m * 1000.0, 1)}
    udl_x = round((spec.live_load_kn_m2 + 4.5) * spec.bay_y_m * 0.55, 2)
    udl_y = round((spec.live_load_kn_m2 + 4.5) * spec.bay_x_m * 0.45, 2)

    # Pedestals at base grid + columns per story
    col_id_grid: dict[tuple[int, int, int], str] = {}
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            ped_id = f"{spec.assembly_id}-ped-{i}-{j}"
            components.append(
                _line_member(
                    catalog_id="str_rcc_column",
                    component_id=ped_id,
                    variant_id="RCC-PED-700X700",
                    name=f"RCC Column Pedestal ({i+1},{j+1})",
                    start_pt_m=(x, y, oz - 0.6),
                    end_pt_m=(x, y, oz),
                    node_i=node_id_map[(i, j, 0)],
                    node_j=node_id_map[(i, j, 0)],
                    assembly_id=spec.assembly_id,
                    assembly_role="pedestal",
                    support_restraint="fixed",
                    extras={"skip_solver_line": True, "design_forces": phys["design_forces"]["column"]},
                )
            )
            for k in range(spec.stories):
                cid = f"{spec.assembly_id}-col-{i}-{j}-{k+1}"
                col_id_grid[(i, j, k)] = cid
                components.append(
                    _line_member(
                        catalog_id="str_rcc_column",
                        component_id=cid,
                        variant_id=col_var,
                        name=f"RCC Column L{k+1} ({i+1},{j+1})",
                        start_pt_m=(x, y, zs[k]),
                        end_pt_m=(x, y, zs[k + 1]),
                        node_i=node_id_map[(i, j, k)],
                        node_j=node_id_map[(i, j, k + 1)],
                        assembly_id=spec.assembly_id,
                        assembly_role="column",
                        support_restraint="fixed" if k == 0 else "none",
                        host_component_id=ped_id if k == 0 else col_id_grid[(i, j, k - 1)],
                        profile_override=col_prof,
                        dim_overrides=col_dim_ov,
                        extras={"design_forces": phys["design_forces"]["column"]},
                    )
                )

    # Primary X beams & Secondary Y beams + Slabs per elevated floor
    slab_var = {
        "two_way_solid": "RCC-SLAB-150",
        "flat_drop_panel": "RCC-SLAB-150",
        "waffle_ribbed": "RCC-WAFFLE-400",
    }[spec.slab_system]
    slab_prof = "waffle_slab" if spec.slab_system == "waffle_ribbed" else "rcc_slab"

    for k in range(1, spec.stories + 1):
        z = zs[k]
        # Primary beams along X
        for j, y in enumerate(ys):
            for i in range(spec.bays_x):
                bm_id = f"{spec.assembly_id}-bx-{i}-{j}-{k}"
                components.append(
                    _line_member(
                        catalog_id="str_rcc_beam",
                        component_id=bm_id,
                        variant_id="RCC-BM-300X500",
                        name=f"RCC Primary Beam X L{k} ({i+1},{j+1})",
                        start_pt_m=(xs[i], y, z),
                        end_pt_m=(xs[i + 1], y, z),
                        node_i=node_id_map[(i, j, k)],
                        node_j=node_id_map[(i + 1, j, k)],
                        assembly_id=spec.assembly_id,
                        assembly_role="primary_beam",
                        load_udl_kn_m=udl_x,
                        host_component_id=col_id_grid[(i, j, k - 1)],
                        dim_overrides=beam_dim_ov,
                        extras={"design_forces": phys["design_forces"]["beam"]},
                    )
                )
        # Secondary beams along Y
        for i, x in enumerate(xs):
            for j in range(spec.bays_y):
                bm_id = f"{spec.assembly_id}-by-{i}-{j}-{k}"
                components.append(
                    _line_member(
                        catalog_id="str_rcc_beam",
                        component_id=bm_id,
                        variant_id="RCC-BM-230X400",
                        name=f"RCC Secondary Beam Y L{k} ({i+1},{j+1})",
                        start_pt_m=(x, ys[j], z),
                        end_pt_m=(x, ys[j + 1], z),
                        node_i=node_id_map[(i, j, k)],
                        node_j=node_id_map[(i, j + 1, k)],
                        assembly_id=spec.assembly_id,
                        assembly_role="secondary_beam",
                        load_udl_kn_m=udl_y,
                        host_component_id=col_id_grid[(i, j, k - 1)],
                    )
                )
        # Slabs (and drop panels if flat_drop_panel)
        for i in range(spec.bays_x):
            for j in range(spec.bays_y):
                cx = (xs[i] + xs[i + 1]) * 0.5
                cy = (ys[j] + ys[j + 1]) * 0.5
                slab_id = f"{spec.assembly_id}-slab-{i}-{j}-{k}"
                slab_ov: dict[str, float] = {"width_mm": spec.bay_x_m * 1000.0, "height_mm": spec.bay_y_m * 1000.0}
                if spec.slab_system != "waffle_ribbed":
                    slab_ov["thickness_mm"] = round(slab_thk_m * 1000.0, 1)
                components.append(
                    build_structural_component(
                        catalog_id="str_rcc_slab",
                        component_id=slab_id,
                        variant_id=slab_var,
                        name=f"RCC Slab Panel L{k} ({i+1},{j+1})",
                        position_m=(cx, cy, z + 0.08),
                        dimension_overrides_mm=slab_ov,
                        profile_override=slab_prof,
                        host_component_id=col_id_grid[(i, j, k - 1)],
                        assembly_id=spec.assembly_id,
                        assembly_role="floor_slab",
                    )
                )
        if spec.slab_system == "flat_drop_panel":
            for j, y in enumerate(ys):
                for i, x in enumerate(xs):
                    components.append(
                        build_structural_component(
                            catalog_id="str_rcc_slab",
                            component_id=f"{spec.assembly_id}-drop-{i}-{j}-{k}",
                            variant_id="RCC-DROP-2400",
                            name=f"Flat Slab Drop Panel & Capital L{k} ({i+1},{j+1})",
                            position_m=(x, y, z - 0.10),
                            host_component_id=col_id_grid[(i, j, k - 1)],
                            assembly_id=spec.assembly_id,
                            assembly_role="drop_panel",
                        )
                    )

    if spec.include_core_and_stair:
        core_x = xs[0] + spec.bay_x_m * 0.5
        core_y = ys[0] + spec.bay_y_m * 0.5
        components.append(
            build_structural_component(
                catalog_id="str_rcc_core_stair",
                component_id=f"{spec.assembly_id}-core",
                variant_id="RCC-CORE-2400",
                name="RCC Lift / Shear Core Wall",
                position_m=(core_x, core_y, oz + spec.stories * spec.story_height_m * 0.5),
                dimension_overrides_mm={"height_mm": spec.stories * spec.story_height_m * 1000.0},
                host_component_id=col_id_grid[(0, 0, 0)],
                assembly_id=spec.assembly_id,
                assembly_role="shear_core",
            )
        )
        components.append(
            build_structural_component(
                catalog_id="str_rcc_core_stair",
                component_id=f"{spec.assembly_id}-stair",
                variant_id="RCC-STAIR-1200",
                name="RCC Dog-Legged Stair Flight",
                position_m=(core_x + 1.4, core_y, oz + spec.story_height_m * 0.5),
                rotation_deg=(28.0, 0.0, 0.0),
                host_component_id=f"{spec.assembly_id}-core",
                assembly_id=spec.assembly_id,
                assembly_role="staircase",
            )
        )

    seq_summary = _annotate_frame_erection_sequence(components, system="rcc_building_frame")
    return {
        "assembly_id": spec.assembly_id,
        "system": "rcc_building_frame",
        "node_count": len(node_id_map),
        "component_count": len(components),
        "components": components,
        "solved_physics": phys,
        "erection_sequence": seq_summary,
    }


def generate_steel_peb_shed(spec: PebShedSpec) -> dict[str, Any]:
    """Generate a tapered Steel PEB portal industrial shed w/ connections, bracing & purlins (Plan 04 §4.2)."""
    phys = size_peb_portal_physics(
        span_m=spec.span_m,
        bays=spec.bays,
        bay_spacing_m=spec.bay_spacing_m,
        eave_height_m=spec.eave_height_m,
        ridge_height_m=spec.ridge_height_m,
        wind_speed_ms=spec.wind_speed_ms,
        live_load_kpa=spec.live_load_kn_m2,
        soil_bearing_kpa=spec.soil_bearing_kpa,
    )
    peb_col_d_mm = round(phys["col_depth_m"] * 1000.0, 1)
    peb_raf_d_mm = round(phys["rafter_depth_m"] * 1000.0, 1)
    peb_fw_mm = round(phys["flange_w_m"] * 1000.0, 1)
    ox, oy, oz = spec.origin_m
    half_span = spec.span_m * 0.5
    ys = [oy + j * spec.bay_spacing_m for j in range(spec.bays + 1)]
    components: list[dict[str, Any]] = []
    nid = 1
    frame_nodes: list[dict[str, int]] = []

    for j, y in enumerate(ys):
        n_bl, n_el, n_rg, n_er, n_br = nid, nid + 1, nid + 2, nid + 3, nid + 4
        nid += 5
        frame_nodes.append({"bl": n_bl, "el": n_el, "rg": n_rg, "er": n_er, "br": n_br})

        p_bl = (ox, y, oz)
        p_el = (ox, y, oz + spec.eave_height_m)
        p_rg = (ox + half_span, y, oz + spec.ridge_height_m)
        p_er = (ox + spec.span_m, y, oz + spec.eave_height_m)
        p_br = (ox + spec.span_m, y, oz)

        cl_id = f"{spec.assembly_id}-colL-{j}"
        cr_id = f"{spec.assembly_id}-colR-{j}"
        rl_id = f"{spec.assembly_id}-rafL-{j}"
        rr_id = f"{spec.assembly_id}-rafR-{j}"

        # Tapered PEB Columns
        components.append(
            _line_member(
                catalog_id="str_steel_peb_tapered",
                component_id=cl_id,
                variant_id="PEB-COL-300-650",
                name=f"PEB Tapered Left Column Grid {j+1}",
                start_pt_m=p_bl,
                end_pt_m=p_el,
                node_i=n_bl,
                node_j=n_el,
                assembly_id=spec.assembly_id,
                assembly_role="peb_column",
                support_restraint=spec.support_type,
                dim_overrides={"start_depth_mm": round(peb_col_d_mm * 0.55, 1), "end_depth_mm": peb_col_d_mm, "flange_width_mm": peb_fw_mm},
            )
        )
        components.append(
            _line_member(
                catalog_id="str_steel_peb_tapered",
                component_id=cr_id,
                variant_id="PEB-COL-300-650",
                name=f"PEB Tapered Right Column Grid {j+1}",
                start_pt_m=p_br,
                end_pt_m=p_er,
                node_i=n_br,
                node_j=n_er,
                assembly_id=spec.assembly_id,
                assembly_role="peb_column",
                support_restraint=spec.support_type,
                dim_overrides={"start_depth_mm": round(peb_col_d_mm * 0.55, 1), "end_depth_mm": peb_col_d_mm, "flange_width_mm": peb_fw_mm},
            )
        )
        # Tapered PEB Rafters meeting at ridge
        components.append(
            _line_member(
                catalog_id="str_steel_peb_tapered",
                component_id=rl_id,
                variant_id="PEB-RAF-650-350",
                name=f"PEB Tapered Left Rafter Grid {j+1}",
                start_pt_m=p_el,
                end_pt_m=p_rg,
                node_i=n_el,
                node_j=n_rg,
                assembly_id=spec.assembly_id,
                assembly_role="peb_rafter",
                load_udl_kn_m=spec.roof_load_kn_m,
                host_component_id=cl_id,
                dim_overrides={"start_depth_mm": peb_raf_d_mm, "end_depth_mm": round(peb_raf_d_mm * 0.55, 1), "flange_width_mm": peb_fw_mm},
            )
        )
        components.append(
            _line_member(
                catalog_id="str_steel_peb_tapered",
                component_id=rr_id,
                variant_id="PEB-RAF-650-350",
                name=f"PEB Tapered Right Rafter Grid {j+1}",
                start_pt_m=p_er,
                end_pt_m=p_rg,
                node_i=n_er,
                node_j=n_rg,
                assembly_id=spec.assembly_id,
                assembly_role="peb_rafter",
                load_udl_kn_m=spec.roof_load_kn_m,
                host_component_id=cr_id,
                dim_overrides={"start_depth_mm": peb_raf_d_mm, "end_depth_mm": round(peb_raf_d_mm * 0.55, 1), "flange_width_mm": peb_fw_mm},
            )
        )

        if spec.include_connections:
            # Column Baseplates + Moment End Plates + Anchor Bolts (reusing Plan 01 hardware)
            for side, bp_pt, eave_pt, c_id in (("L", p_bl, p_el, cl_id), ("R", p_br, p_er, cr_id)):
                bp_id = f"{spec.assembly_id}-bp-{side}-{j}"
                components.append(
                    build_structural_component(
                        catalog_id="str_conn_baseplate",
                        component_id=bp_id,
                        variant_id="BP-450X450X25-4M24",
                        name=f"PEB Column Baseplate {side}{j+1}",
                        position_m=bp_pt,
                        dimension_overrides_mm={"thickness_mm": round(phys["baseplate_thk_m"] * 1000.0, 1)},
                        host_component_id=c_id,
                        assembly_id=spec.assembly_id,
                        assembly_role="baseplate",
                    )
                )
                # Anchor bolt representative at corner (reusing Plan 01 catalog)
                anch = build_hardware_component(
                    "hw.anchor.chemical_stud",
                    component_id=f"{bp_id}-anch",
                    variant_id="M24x300-CHEM",
                    position_m=(bp_pt[0] + 0.14, bp_pt[1] + 0.14, bp_pt[2] - 0.15),
                    host_component_id=bp_id,
                    assembly_id=spec.assembly_id,
                    assembly_role="anchor_bolt",
                    count=phys["n_bolts"],
                )
                anch.setdefault("metadata", {})["skip_connectivity_check"] = True
                anch["metadata"]["bolt_dia_mm"] = phys["bolt_dia_mm"]
                anch.setdefault("layer", anch.get("layer_group", "anchors"))
                components.append(anch)
                # Eave Haunch Moment Connection
                components.append(
                    build_structural_component(
                        catalog_id="str_conn_moment_endplate",
                        component_id=f"{spec.assembly_id}-haunch-{side}-{j}",
                        variant_id="MEP-240X520X22-8M20",
                        name=f"PEB Eave Bolted End Plate {side}{j+1}",
                        position_m=eave_pt,
                        host_component_id=c_id,
                        assembly_id=spec.assembly_id,
                        assembly_role="moment_connection",
                    )
                )
            # Ridge Apex Splice / End Plate
            components.append(
                build_structural_component(
                    catalog_id="str_conn_moment_endplate",
                    component_id=f"{spec.assembly_id}-ridge-splice-{j}",
                    variant_id="MEP-240X520X22-8M20",
                    name=f"PEB Ridge Apex End Plate {j+1}",
                    position_m=p_rg,
                    host_component_id=rl_id,
                    assembly_id=spec.assembly_id,
                    assembly_role="ridge_connection",
                )
            )

    if spec.include_bracing_and_purlins:
        for j in range(spec.bays):
            fn0, fn1 = frame_nodes[j], frame_nodes[j + 1]
            y0, y1 = ys[j], ys[j + 1]
            # Eave struts (L & R) and Ridge purlin (moment-released along Y)
            for tag, px, pz, n0, n1 in (
                ("eaveL", ox, oz + spec.eave_height_m, fn0["el"], fn1["el"]),
                ("eaveR", ox + spec.span_m, oz + spec.eave_height_m, fn0["er"], fn1["er"]),
                ("ridge", ox + half_span, oz + spec.ridge_height_m, fn0["rg"], fn1["rg"]),
            ):
                components.append(
                    _line_member(
                        catalog_id="str_steel_purlin_spaceframe",
                        component_id=f"{spec.assembly_id}-{tag}-{j}",
                        variant_id="Z-PURLIN-200X2.5" if tag == "ridge" else "C-GIRT-175X2.0",
                        name=f"PEB Longitudinal {tag} Bay {j+1}",
                        start_pt_m=(px, y0, pz),
                        end_pt_m=(px, y1, pz),
                        node_i=n0,
                        node_j=n1,
                        assembly_id=spec.assembly_id,
                        assembly_role="purlin",
                        end_release_i="moment_released",
                        end_release_j="moment_released",
                        host_component_id=f"{spec.assembly_id}-colL-{j}",
                    )
                )
            # Wall X-Bracing in first & last bays (CHS tension/compression diagonals, pinned ends)
            if j == 0 or j == spec.bays - 1:
                for side_tag, sx, nbl, nel, nbr_b, ner in (
                    ("L", ox, fn0["bl"], fn0["el"], fn1["bl"], fn1["el"]),
                    ("R", ox + spec.span_m, fn0["br"], fn0["er"], fn1["br"], fn1["er"]),
                ):
                    components.append(
                        _line_member(
                            catalog_id="str_steel_hollow_section",
                            component_id=f"{spec.assembly_id}-xbr1-{side_tag}-{j}",
                            variant_id="CHS-168X6",
                            name=f"PEB Side X-Brace A {side_tag}{j+1}",
                            start_pt_m=(sx, y0, oz),
                            end_pt_m=(sx, y1, oz + spec.eave_height_m),
                            node_i=nbl,
                            node_j=ner,
                            assembly_id=spec.assembly_id,
                            assembly_role="wind_brace",
                            end_release_i="moment_released",
                            end_release_j="moment_released",
                            layer="bracing",
                            host_component_id=f"{spec.assembly_id}-col{side_tag}-{j}",
                        )
                    )
                    components.append(
                        _line_member(
                            catalog_id="str_steel_hollow_section",
                            component_id=f"{spec.assembly_id}-xbr2-{side_tag}-{j}",
                            variant_id="CHS-168X6",
                            name=f"PEB Side X-Brace B {side_tag}{j+1}",
                            start_pt_m=(sx, y0, oz + spec.eave_height_m),
                            end_pt_m=(sx, y1, oz),
                            node_i=nel,
                            node_j=nbr_b,
                            assembly_id=spec.assembly_id,
                            assembly_role="wind_brace",
                            end_release_i="moment_released",
                            end_release_j="moment_released",
                            layer="bracing",
                            host_component_id=f"{spec.assembly_id}-col{side_tag}-{j}",
                        )
                    )
                    components.append(
                        build_structural_component(
                            catalog_id="str_conn_gusset_splice",
                            component_id=f"{spec.assembly_id}-gus-{side_tag}-{j}",
                            variant_id="GUSSET-380X320X12",
                            name=f"X-Brace Gusset Plate {side_tag}{j+1}",
                            position_m=(sx, y0, oz + spec.eave_height_m),
                            host_component_id=f"{spec.assembly_id}-col{side_tag}-{j}",
                            assembly_id=spec.assembly_id,
                            assembly_role="gusset_plate",
                        )
                    )

    seq_summary = _annotate_frame_erection_sequence(components, system="steel_peb_shed")
    return {
        "assembly_id": spec.assembly_id,
        "system": "steel_peb_shed",
        "node_count": nid - 1,
        "component_count": len(components),
        "components": components,
        "solved_physics": phys,
        "erection_sequence": seq_summary,
    }


def generate_timber_long_span_roof(spec: LongSpanSpec) -> dict[str, Any]:
    """Generate Glulam/CLT Hall, Ribbed Space-Frame Dome, or Hypar/Tensile Canopy (Plan 04 §4.3)."""
    phys = size_longspan_physics(
        roof_type=spec.roof_type,
        span_m=spec.span_m,
        rise_m=spec.rise_m,
        length_m=spec.length_m,
        live_load_kpa=spec.live_load_kn_m2,
        wind_speed_ms=spec.wind_speed_ms,
    )
    arch_ov = {
        "width_mm": round(phys["arch_width_m"] * 1000.0, 1),
        "height_mm": round(phys["arch_depth_m"] * 1000.0, 1),
    }
    ox, oy, oz = spec.origin_m
    components: list[dict[str, Any]] = []
    nid = 1

    if spec.roof_type == "glulam_clt_hall":
        half_w = spec.span_m * 0.5
        segs = 6
        bay_y = spec.length_m / spec.bays
        arch_nodes: list[list[int]] = []
        for j in range(spec.bays + 1):
            y = oy + j * bay_y
            row_n: list[int] = []
            pts: list[tuple[float, float, float]] = []
            for s in range(segs + 1):
                u = s / segs
                x = ox + u * spec.span_m
                # Parabolic arch rise: z = eave + 4*rise*u*(1-u)
                z = oz + spec.eave_height_m + 4.0 * spec.rise_m * u * (1.0 - u)
                pts.append((x, y, z))
                row_n.append(nid)
                nid += 1
            arch_nodes.append(row_n)

            for s in range(segs):
                seg_id = f"{spec.assembly_id}-arch-{j}-{s}"
                is_left_base = s == 0
                is_right_base = s == segs - 1
                components.append(
                    _line_member(
                        catalog_id="str_timber_glulam",
                        component_id=seg_id,
                        variant_id="GL32H-240X900-ARCH",
                        name=f"Glulam Arch Rib B{j+1}-S{s+1}",
                        start_pt_m=pts[s],
                        end_pt_m=pts[s + 1],
                        node_i=row_n[s],
                        node_j=row_n[s + 1],
                        assembly_id=spec.assembly_id,
                        assembly_role="glulam_arch",
                        support_restraint="pinned" if (is_left_base or is_right_base) else "none",
                        load_udl_kn_m=spec.roof_load_kn_m,
                        dim_overrides=arch_ov,
                    )
                )
            # Base post shoes at springing points
            components.append(
                build_structural_component(
                    catalog_id="str_conn_baseplate",
                    component_id=f"{spec.assembly_id}-shoeL-{j}",
                    variant_id="BP-450X450X25-4M24",
                    name=f"Glulam Arch Post Shoe L{j+1}",
                    position_m=pts[0],
                    host_component_id=f"{spec.assembly_id}-arch-{j}-0",
                    assembly_id=spec.assembly_id,
                    assembly_role="post_shoe",
                )
            )
            components.append(
                build_structural_component(
                    catalog_id="str_conn_baseplate",
                    component_id=f"{spec.assembly_id}-shoeR-{j}",
                    variant_id="BP-450X450X25-4M24",
                    name=f"Glulam Arch Post Shoe R{j+1}",
                    position_m=pts[-1],
                    host_component_id=f"{spec.assembly_id}-arch-{j}-{segs-1}",
                    assembly_id=spec.assembly_id,
                    assembly_role="post_shoe",
                )
            )

        # Longitudinal Glulam Purlin Beams + CLT Roof Deck Panels
        for j in range(spec.bays):
            y0, y1 = oy + j * bay_y, oy + (j + 1) * bay_y
            # Ridge beam connecting arch crowns
            mid_s = segs // 2
            ridge_id = f"{spec.assembly_id}-ridge-{j}"
            components.append(
                _line_member(
                    catalog_id="str_timber_glulam",
                    component_id=ridge_id,
                    variant_id="GL28H-200X640",
                    name=f"Glulam Ridge Purlin Bay {j+1}",
                    start_pt_m=(ox + half_w, y0, oz + spec.eave_height_m + spec.rise_m),
                    end_pt_m=(ox + half_w, y1, oz + spec.eave_height_m + spec.rise_m),
                    node_i=arch_nodes[j][mid_s],
                    node_j=arch_nodes[j + 1][mid_s],
                    assembly_id=spec.assembly_id,
                    assembly_role="ridge_purlin",
                    end_release_i="moment_released",
                    end_release_j="moment_released",
                    host_component_id=f"{spec.assembly_id}-arch-{j}-{mid_s}",
                )
            )
            # CLT Roof Panel resting cleanly atop arch extrados / ridge purlin (0 clash with ribs)
            clt_off = round(max(0.56, phys["arch_depth_m"] * 0.5 + 0.22), 3)
            clt_grid: list[list[tuple[float, float, float]]] = []
            for gy_u in (0.04, 0.5, 0.96):
                gy = y0 + gy_u * bay_y
                row_g: list[tuple[float, float, float]] = []
                for gs in range(segs + 1):
                    gu = gs / segs
                    gx = ox + gu * spec.span_m
                    gz = oz + spec.eave_height_m + 4.0 * spec.rise_m * gu * (1.0 - gu) + clt_off
                    row_g.append((round(gx, 4), round(gy, 4), round(gz, 4)))
                clt_grid.append(row_g)
            components.append(
                build_structural_component(
                    catalog_id="str_timber_clt_panel",
                    component_id=f"{spec.assembly_id}-clt-{j}",
                    variant_id="CLT-5PLY-175",
                    name=f"CLT Roof Deck Panel Bay {j+1}",
                    position_m=(ox + half_w, (y0 + y1) * 0.5, oz + spec.eave_height_m + spec.rise_m * 0.5 + clt_off),
                    dimension_overrides_mm={"width_mm": spec.span_m * 0.96 * 1000.0, "height_mm": bay_y * 0.92 * 1000.0},
                    shell_grid=clt_grid,
                    host_component_id=ridge_id,
                    assembly_id=spec.assembly_id,
                    assembly_role="clt_deck",
                )
            )
    elif spec.roof_type == "ribbed_space_dome":
        r = spec.span_m * 0.5
        cx, cy = ox + r, oy + spec.length_m * 0.5
        meridians = max(8, spec.bays * 3)
        rings = 3
        crown_id = nid
        nid += 1
        crown_pt = (cx, cy, oz + spec.eave_height_m + spec.rise_m)

        # MERO ball node at crown
        components.append(
            build_structural_component(
                catalog_id="str_steel_purlin_spaceframe",
                component_id=f"{spec.assembly_id}-mero-crown",
                variant_id="MERO-BALL-180",
                name="Crown MERO Space-Frame Ball Node",
                position_m=crown_pt,
                profile_override="mero_node",
                assembly_id=spec.assembly_id,
                assembly_role="mero_node",
            )
        )

        ring_pts: list[list[tuple[float, float, float]]] = []
        ring_nids: list[list[int]] = []
        for rk in range(1, rings + 1):
            frac = rk / rings
            rad_k = r * frac
            z_k = oz + spec.eave_height_m + spec.rise_m * (1.0 - frac * frac)
            pts_k, nids_k = [], []
            for m in range(meridians):
                ang = (2.0 * math.pi * m) / meridians
                pts_k.append((cx + rad_k * math.cos(ang), cy + rad_k * math.sin(ang), z_k))
                nids_k.append(nid)
                nid += 1
            ring_pts.append(pts_k)
            ring_nids.append(nids_k)

        dome_od_mm = max(168.3, round(spec.span_m * 8.5, 1))
        dome_wall_mm = max(6.3, round(dome_od_mm * 0.04, 1))
        dome_dim_ov = {
            "outer_diameter_mm": dome_od_mm,
            "width_mm": dome_od_mm,
            "height_mm": dome_od_mm,
            "wall_thickness_mm": dome_wall_mm,
        }
        for rk in range(rings):
            for m in range(meridians):
                m_next = (m + 1) % meridians
                p_cur = ring_pts[rk][m]
                p_nxt = ring_pts[rk][m_next]
                n_cur = ring_nids[rk][m]
                n_nxt = ring_nids[rk][m_next]
                is_base = rk == rings - 1

                # Hoop ring beam
                has_perim_cols = is_base and spec.eave_height_m > 0.35
                components.append(
                    _line_member(
                        catalog_id="str_steel_hollow_section",
                        component_id=f"{spec.assembly_id}-hoop-{rk}-{m}",
                        variant_id="CHS-168X6",
                        name=f"Dome Hoop Ring R{rk+1}-M{m+1}",
                        start_pt_m=p_cur,
                        end_pt_m=p_nxt,
                        node_i=n_cur,
                        node_j=n_nxt,
                        assembly_id=spec.assembly_id,
                        assembly_role="dome_hoop",
                        support_restraint="pinned" if (is_base and not has_perim_cols) else "none",
                        end_release_i="moment_released",
                        end_release_j="moment_released",
                        dim_overrides=dome_dim_ov,
                    )
                )
                # Radial meridian rib toward inner ring or crown
                p_in = crown_pt if rk == 0 else ring_pts[rk - 1][m]
                n_in = crown_id if rk == 0 else ring_nids[rk - 1][m]
                components.append(
                    _line_member(
                        catalog_id="str_steel_hollow_section",
                        component_id=f"{spec.assembly_id}-rib-{rk}-{m}",
                        variant_id="CHS-168X6",
                        name=f"Dome Meridian Rib R{rk+1}-M{m+1}",
                        start_pt_m=p_cur,
                        end_pt_m=p_in,
                        node_i=n_cur,
                        node_j=n_in,
                        assembly_id=spec.assembly_id,
                        assembly_role="dome_rib",
                        support_restraint="pinned" if (is_base and not has_perim_cols) else "none",
                        load_udl_kn_m=spec.roof_load_kn_m * 0.5,
                        dim_overrides=dome_dim_ov,
                    )
                )
                if has_perim_cols:
                    col_base_pt = (p_cur[0], p_cur[1], oz)
                    col_base_id = nid
                    nid += 1
                    col_cid = f"{spec.assembly_id}-col-{m}"
                    components.append(
                        _line_member(
                            catalog_id="str_steel_hollow_section",
                            component_id=col_cid,
                            variant_id="CHS-168X6",
                            name=f"Dome Perimeter Column M{m+1}",
                            start_pt_m=col_base_pt,
                            end_pt_m=p_cur,
                            node_i=col_base_id,
                            node_j=n_cur,
                            assembly_id=spec.assembly_id,
                            assembly_role="perimeter_column",
                            support_restraint="fixed",
                            dim_overrides=dome_dim_ov,
                        )
                    )
                    components.append(
                        build_structural_component(
                            catalog_id="str_conn_baseplate",
                            component_id=f"{spec.assembly_id}-bp-{m}",
                            variant_id="BP-450X450X25-4M24",
                            name=f"Dome Column Baseplate M{m+1}",
                            position_m=(p_cur[0], p_cur[1], oz + 0.015),
                            host_component_id=col_cid,
                            assembly_id=spec.assembly_id,
                            assembly_role="baseplate",
                        )
                    )
    else:
        # Hypar & PTFE Cable-Supported Tensile Canopy
        w_m, l_m = spec.span_m, spec.length_m
        cx, cy = ox + w_m * 0.5, oy + l_m * 0.5
        nx, ny = 8, 8
        grid: list[list[tuple[float, float, float]]] = []
        a = w_m * 0.5
        b = l_m * 0.5
        # Ruled saddle hyperbolic paraboloid z = z_mid + 0.5*rise * (x/a)*(y/b)
        # Straight boundary lines align strictly parallel under perimeter stay cables
        z_mid = oz + spec.eave_height_m + spec.rise_m * 0.5
        for j in range(ny + 1):
            row: list[tuple[float, float, float]] = []
            yv = -b + (2.0 * b * j) / ny
            for i in range(nx + 1):
                xv = -a + (2.0 * a * i) / nx
                zv = z_mid + (spec.rise_m * 0.5) * (xv / a) * (yv / b)
                row.append((round(cx + xv, 4), round(cy + yv, 4), round(zv, 4)))
            grid.append(row)

        mast_ids: list[str] = []
        corners = [
            (grid[0][0], True),
            (grid[0][-1], True),
            (grid[-1][0], True),
            (grid[-1][-1], True),
        ]
        # 4 corner steel masts / compression struts supporting canopy corners + center node
        corner_nids = [1, 2, 3, 4]
        base_nids = [5, 6, 7, 8]
        for idx, (pt, _) in enumerate(corners):
            m_id = f"{spec.assembly_id}-mast-{idx+1}"
            mast_ids.append(m_id)
            components.append(
                _line_member(
                    catalog_id="str_steel_hollow_section",
                    component_id=m_id,
                    variant_id="CHS-168X6",
                    name=f"Canopy Steel Mast {idx+1}",
                    start_pt_m=(pt[0], pt[1], oz),
                    end_pt_m=(pt[0], pt[1], pt[2] + 0.22),
                    node_i=base_nids[idx],
                    node_j=corner_nids[idx],
                    assembly_id=spec.assembly_id,
                    assembly_role="tensile_mast",
                    support_restraint="fixed",
                )
            )
        # Perimeter + Diagonal Ridge Stay Cables offset outside 120mm membrane clamps
        cable_pairs = [(0, 1, 0.16), (1, 3, 0.16), (3, 2, 0.16), (2, 0, 0.16), (0, 3, 0.18), (1, 2, -0.18)]
        for c_idx, (i0, i1, z_clamp) in enumerate(cable_pairs):
            p0 = corners[i0][0]
            p1 = corners[i1][0]
            components.append(
                _line_member(
                    catalog_id="str_longspan_tensile_roof",
                    component_id=f"{spec.assembly_id}-cable-{c_idx+1}",
                    variant_id="STAY-CABLE-36MM",
                    name=f"High-Tensile Ridge / Edge Stay Cable {c_idx+1}",
                    start_pt_m=(p0[0], p0[1], p0[2] + z_clamp),
                    end_pt_m=(p1[0], p1[1], p1[2] + z_clamp),
                    node_i=corner_nids[i0],
                    node_j=corner_nids[i1],
                    assembly_id=spec.assembly_id,
                    assembly_role="stay_cable",
                    profile_override="cable_stay",
                    end_release_i="moment_released",
                    end_release_j="moment_released",
                    load_udl_kn_m=spec.roof_load_kn_m * 0.25,
                    host_component_id=mast_ids[i0],
                )
            )
        # Thin Hypar Shell / Tensile PTFE Membrane Mesh
        components.append(
            build_structural_component(
                catalog_id="str_longspan_dome_shell",
                component_id=f"{spec.assembly_id}-hypar-shell",
                variant_id="HYPAR-16X16X120",
                name="Anticlastic Hypar Shell / Tensile Roof Membrane",
                position_m=(cx, cy, z_mid),
                dimension_overrides_mm={"width_mm": w_m * 1000.0, "height_mm": l_m * 1000.0},
                shell_grid=grid,
                host_component_id=mast_ids[0],
                assembly_id=spec.assembly_id,
                assembly_role="tensile_shell",
            )
        )
        nid = 9

    seq_summary = _annotate_frame_erection_sequence(components, system=f"long_span_{spec.roof_type}")
    return {
        "assembly_id": spec.assembly_id,
        "system": f"long_span_{spec.roof_type}",
        "node_count": nid - 1,
        "component_count": len(components),
        "components": components,
        "solved_physics": phys,
        "erection_sequence": seq_summary,
    }


def _annotate_frame_erection_sequence(
    components: list[dict[str, Any]],
    *,
    system: str,
) -> dict[str, Any]:
    """Attach deterministic per-stage erection sequence, temporary bracing & crane access clearances."""
    comp_ids = {str(c.get("id")) for c in components if isinstance(c, dict) and c.get("id")}
    ped_or_bp_ids = [
        str(c.get("id"))
        for c in components
        if str(((c.get("universal") or {}).get("construction") or {}).get("assembly_role") or "")
        in ("pedestal", "baseplate", "post_shoe")
    ]
    col_ids = [
        str(c.get("id"))
        for c in components
        if str(((c.get("universal") or {}).get("construction") or {}).get("assembly_role") or "")
        in ("column", "peb_column", "perimeter_column", "tensile_mast")
    ]
    brace_ids = [
        str(c.get("id"))
        for c in components
        if str(((c.get("universal") or {}).get("construction") or {}).get("assembly_role") or "")
        in ("wind_brace", "dome_hoop", "stay_cable")
    ]

    stage_counts: dict[str, int] = {}
    for comp in components:
        u = comp.setdefault("universal", {})
        con = u.setdefault("construction", {})
        role = str(con.get("assembly_role") or "").lower()
        host_id = str((u.get("connections") or {}).get("host_component_id") or "")

        if role in ("pedestal", "baseplate", "post_shoe", "anchor_bolt"):
            stage, install_day, dur, crane_req = "stage_1_substructure_and_baseplates", 1.0, 4.0, False
            preds = []
        elif role in ("column", "peb_column", "perimeter_column", "tensile_mast"):
            stage, install_day, dur, crane_req = "stage_2_vertical_columns_and_bracing", 6.0, 5.0, True
            preds = [host_id] if (host_id and host_id in comp_ids) else ped_or_bp_ids[:1]
        elif role in ("wind_brace", "gusset_plate", "moment_connection"):
            stage, install_day, dur, crane_req = "stage_2_vertical_columns_and_bracing", 8.0, 3.0, False
            preds = [host_id] if (host_id and host_id in comp_ids) else col_ids[:1]
        elif role in ("primary_beam", "secondary_beam", "peb_rafter", "glulam_arch", "dome_rib", "dome_hoop", "mero_node", "ridge_connection", "ridge_purlin", "stay_cable"):
            stage, install_day, dur, crane_req = "stage_3_primary_roof_and_beams", 12.0, 6.0, True
            preds = [host_id] if (host_id and host_id in comp_ids) else (brace_ids[:1] or col_ids[:1])
        elif role in ("floor_slab", "drop_panel", "clt_deck", "tensile_shell", "purlin", "shear_core", "staircase"):
            stage, install_day, dur, crane_req = "stage_4_decks_slabs_and_envelope", 19.0, 7.0, False
            preds = [host_id] if (host_id and host_id in comp_ids) else col_ids[:1]
        else:
            stage, install_day, dur, crane_req = "stage_4_decks_slabs_and_envelope", 20.0, 4.0, False
            preds = [host_id] if (host_id and host_id in comp_ids) else []

        con["installation_stage"] = stage
        con["install_day"] = install_day
        con["duration_days"] = dur
        con["predecessor_ids"] = [p for p in preds if p and p != comp.get("id") and p in comp_ids]
        meta = comp.setdefault("metadata", {})
        meta["erection_stage"] = stage
        meta["install_day"] = install_day
        meta["duration_days"] = dur
        meta["predecessor_ids"] = list(con["predecessor_ids"])
        meta["requires_crane_access"] = crane_req
        meta["crane_access_clear_m"] = 6.0 if crane_req else 2.0
        meta["temporary_bracing_required"] = role in ("peb_column", "peb_rafter", "glulam_arch", "column")
        if role in ("floor_slab", "drop_panel"):
            meta["cure_days"] = 14.0
        stage_counts[stage] = stage_counts.get(stage, 0) + 1

    return {
        "system": system,
        "stages": [
            {"stage_id": "stage_1_substructure_and_baseplates", "day_range": [1.0, 5.0], "temporary_bracing": False},
            {"stage_id": "stage_2_vertical_columns_and_bracing", "day_range": [6.0, 11.0], "temporary_bracing": True, "crane_corridor_m": 6.0},
            {"stage_id": "stage_3_primary_roof_and_beams", "day_range": [12.0, 18.0], "temporary_bracing": True, "crane_corridor_m": 6.0},
            {"stage_id": "stage_4_decks_slabs_and_envelope", "day_range": [19.0, 26.0], "temporary_bracing": False, "slab_cure_days": 14.0},
        ],
        "stage_component_counts": stage_counts,
    }


def audit_structural_connectivity(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify node-to-member graph connectivity, support presence, and connection seating."""
    members = []
    connections = []
    by_id: dict[str, dict[str, Any]] = {}
    for comp in components:
        cid = str(comp.get("id") or "")
        by_id[cid] = comp
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        meta = comp.get("metadata") or {}
        if meta.get("skip_solver_line") or meta.get("skip_connectivity_check"):
            continue
        fam = str((u.get("identity") or {}).get("family") or "")
        if fam == "steel_connections":
            connections.append(comp)
        elif geom.get("start_pt_m") and geom.get("end_pt_m"):
            members.append(comp)

    if not members:
        return {
            "passed": False,
            "connected_components": 0,
            "member_count": 0,
            "floating_member_ids": [],
            "unseated_connection_ids": [],
            "has_support_restraint": False,
            "warnings": ["No structural line members found in document."],
        }

    # Build graph using analytical_node_i/j (or quantized coordinates to 20mm)
    adj: dict[str, set[str]] = {}
    node_pts: dict[str, tuple[float, float, float]] = {}
    has_support = False

    def _node_key(pt: Any, explicit_nid: Any) -> str:
        if explicit_nid is not None:
            return f"N{explicit_nid}"
        x, y, z = float(pt[0]), float(pt[1]), float(pt[2])
        return f"P({round(x * 50)},{round(y * 50)},{round(z * 50)})"

    for comp in members:
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        ki = _node_key(geom["start_pt_m"], geom.get("analytical_node_i"))
        kj = _node_key(geom["end_pt_m"], geom.get("analytical_node_j"))
        node_pts[ki] = tuple(float(v) for v in geom["start_pt_m"])
        node_pts[kj] = tuple(float(v) for v in geom["end_pt_m"])
        adj.setdefault(ki, set()).add(kj)
        adj.setdefault(kj, set()).add(ki)
        if (geom.get("support_restraint") or "none") in ("fixed", "pinned", "roller"):
            has_support = True

    visited: set[str] = set()
    islands = 0
    component_nodes: list[set[str]] = []
    for k in adj:
        if k in visited:
            continue
        islands += 1
        stack = [k]
        cluster: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            cluster.add(cur)
            stack.extend(adj[cur] - visited)
        component_nodes.append(cluster)

    largest_cluster = max(component_nodes, key=len) if component_nodes else set()
    floating_ids = []
    for comp in members:
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        ki = _node_key(geom["start_pt_m"], geom.get("analytical_node_i"))
        if ki not in largest_cluster:
            floating_ids.append(str(comp.get("id")))

    # Verify connections seat cleanly near a structural node/host
    unseated_conn: list[str] = []
    all_pts = list(node_pts.values())
    for conn in connections:
        u = conn.get("universal") or {}
        pos = ((u.get("placement") or {}).get("position_m")) or (conn.get("transform") or {}).get("position") or [0, 0, 0]
        cx, cy, cz = float(pos[0]), float(pos[1]), float(pos[2])
        min_d = min(
            (math.sqrt((cx - px) ** 2 + (cy - py) ** 2 + (cz - pz) ** 2) for px, py, pz in all_pts),
            default=99.0,
        )
        host_id = (u.get("connections") or {}).get("host_component_id")
        if min_d > 0.25 or (host_id and host_id not in by_id):
            unseated_conn.append(str(conn.get("id")))

    warnings = []
    if islands > 1:
        warnings.append(f"Structural graph has {islands} disconnected islands ({len(floating_ids)} floating members).")
    if not has_support:
        warnings.append("No fixed/pinned support restraints defined.")
    if unseated_conn:
        warnings.append(f"{len(unseated_conn)} steel connection plate(s) not seated on structural nodes.")

    return {
        "passed": islands == 1 and has_support and len(unseated_conn) == 0,
        "connected_islands": islands,
        "node_count": len(adj),
        "member_count": len(members),
        "connection_count": len(connections),
        "floating_member_ids": floating_ids,
        "unseated_connection_ids": unseated_conn,
        "has_support_restraint": has_support,
        "warnings": warnings,
    }
