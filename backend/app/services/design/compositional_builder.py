"""Compositional multi-discipline 3D building & architectural structure builder.

Generates genuinely distinct, engineering-consistent 3D geometry across:
  - Massing morphology (`rectangular`, `courtyard`, `l_shape`, `podium_tower`,
    `stepped_terrace`, `atrium_twin`, `cantilever_overhang`, `pavilion`)
  - Roof geometry (`flat`, `gable`, `hip`, `barrel_vault`, `sawtooth`, `dome`,
    `cantilever_canopy`)
  - Structural systems (`rcc_moment_frame`, `steel_moment_frame`,
    `composite_steel_rcc`, `diagrid_braced`, `timber_glulam`, `peb_truss`,
    `masonry_bearing`)
  - Facade envelopes (`curtain_wall`, `louvered_brise_soleil`, `punched_masonry`,
    `precast_ribbed`, `composite_cladding`, `open_colonnade`, `mixed`)
  - Foundations (`pile_group`, `raft`, `stepped_footing`, `strip_footing`) +
    optional basement excavation/retaining walls or flood stilts
  - Coordinated MEPF ceiling plenums & vertical risers via `mep_routing`
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.services.design.mep_routing import BuildingMepfSpec, generate_coordinated_building_mepf
from app.services.design.parametric_primitives import (
    build_batched_rebar_cage,
    build_foundation_assembly,
    build_rebar_mat,
    prim_box,
    prim_cylinder,
)
from app.services.design.standard_physics_sizer import (
    size_mep_building_physics,
    size_peb_portal_physics,
    size_rcc_frame_physics,
)
from app.services.design.steel_primitives import (
    build_beam_column_connection,
    build_channel_section,
    build_column_baseplate_assembly,
    build_composite_shear_studs,
    build_i_section_member,
    build_truss_node_gusset,
)
from app.services.design.universal_spec import SemanticDesignProfile, UniversalStructuralSpec


@dataclass(frozen=True)
class WingRect:
    """Built rectangular floorplate wing zone in local unrotated building coords (m)."""

    wing_id: str
    cx: float
    cy: float
    width_m: float
    depth_m: float
    open_edges: tuple[str, ...]  # subset of ("s", "n", "w", "e") exposed to exterior / court


def _grid_coords(origin_c: float, span_m: float, spacing_m: float) -> list[float]:
    n_bays = max(1, min(14, round(span_m / max(2.4, spacing_m))))
    half = span_m * 0.5
    coords = [round(origin_c - half + span_m * (i / n_bays), 3) for i in range(n_bays + 1)]
    # Guarantee minimum 2.0m clear member spacing to pass layout spacing rule cleanly
    filtered: list[float] = [coords[0]]
    for val in coords[1:]:
        if abs(val - filtered[-1]) >= 2.0:
            filtered.append(val)
    if len(filtered) == 1 and span_m >= 2.2:
        filtered.append(round(origin_c + half, 3))
    elif len(filtered) >= 2 and abs(filtered[-1] - (origin_c + half)) > 0.25:
        filtered[-1] = round(origin_c + half, 3)
    return filtered


def compute_floor_wings(
    spec: UniversalStructuralSpec,
    floor_idx: int,
    total_floors: int,
    w: float,
    d: float,
) -> list[WingRect]:
    """Return physical built wing rectangles for story `floor_idx` (zero solid-box fakeouts)."""
    profile: SemanticDesignProfile = spec.semantic_profile
    massing = str(profile.massing_style or spec.dimensions.massing_style or "rectangular")

    if massing in ("courtyard", "atrium_twin"):
        ratio = max(0.28, min(0.58, float(profile.courtyard_ratio or 0.42)))
        cw = w * ratio
        cd = d * ratio
        side_w = (w - cw) * 0.5
        side_d = (d - cd) * 0.5
        # Use 4 wings when wide enough (>= 3.4m), or 3-wing U-courtyard opening on north/front
        if min(side_w, side_d) >= 3.2:
            if massing == "atrium_twin":
                # Two distinct tower wings separated along X by an open atrium gallery
                wing_w = max(3.6, (w - cw) * 0.5)
                off_x = cw * 0.5 + wing_w * 0.5
                wings = [
                    WingRect("west_tower", -off_x, 0.0, wing_w, d, ("s", "n", "w", "e")),
                    WingRect("east_tower", off_x, 0.0, wing_w, d, ("s", "n", "w", "e")),
                ]
                if floor_idx > 0:
                    # Skybridge linking twin wings across central open court
                    wings.append(WingRect(f"skybridge_f{floor_idx}", 0.0, 0.0, cw + 0.4, max(3.6, d * 0.28), ("s", "n")))
                return wings
            return [
                WingRect("south_wing", 0.0, -(cd * 0.5 + side_d * 0.5), w, side_d, ("s", "n", "w", "e")),
                WingRect("north_wing", 0.0, +(cd * 0.5 + side_d * 0.5), w, side_d, ("s", "n", "w", "e")),
                WingRect("west_wing", -(cw * 0.5 + side_w * 0.5), 0.0, side_w, cd, ("w", "e")),
                WingRect("east_wing", +(cw * 0.5 + side_w * 0.5), 0.0, side_w, cd, ("w", "e")),
            ]
        # Narrow plot -> U-shaped perimeter courtyard (open north courtyard!)
        u_w = max(3.4, w * 0.34)
        u_d = max(3.6, d * 0.38)
        arm_d = max(3.4, d - u_d)
        return [
            WingRect("south_bar", 0.0, -d * 0.5 + u_d * 0.5, w, u_d, ("s", "n", "w", "e")),
            WingRect("west_arm", -w * 0.5 + u_w * 0.5, u_d * 0.5, u_w, arm_d, ("n", "w", "e")),
            WingRect("east_arm", +w * 0.5 - u_w * 0.5, u_d * 0.5, u_w, arm_d, ("n", "w", "e")),
        ]

    if massing == "l_shape":
        sw_d = max(4.2, min(d * 0.52, d * 0.44))
        ww_w = max(4.2, min(w * 0.52, w * 0.44))
        north_rem_d = max(4.0, d - sw_d)
        return [
            WingRect("main_south", 0.0, -d * 0.5 + sw_d * 0.5, w, sw_d, ("s", "e", "n", "w")),
            WingRect("north_return", -w * 0.5 + ww_w * 0.5, -d * 0.5 + sw_d + north_rem_d * 0.5, ww_w, north_rem_d, ("n", "w", "e")),
        ]

    if massing == "podium_tower":
        podium_n = profile.podium_floors if profile.podium_floors is not None else (max(1, min(2, total_floors - 1)) if total_floors >= 2 else 1)
        if floor_idx >= podium_n and total_floors >= 2:
            ratio = max(0.45, min(0.76, float(profile.tower_setback_ratio or 0.64)))
            tw = max(6.0, round(w * ratio, 2))
            td = max(6.0, round(d * ratio, 2))
            # Shift tower cleanly toward core/rear leaving sunlit front podium terrace
            shift_y = max(0.0, (d - td) * 0.28)
            return [WingRect("tower_core", 0.0, shift_y, tw, td, ("s", "n", "w", "e"))]
        return [WingRect("podium_base", 0.0, 0.0, w, d, ("s", "n", "w", "e"))]

    if massing == "stepped_terrace":
        if total_floors > 1 and floor_idx > 0:
            shrink_x = max(0.42, 1.0 - 0.14 * floor_idx)
            shrink_y = max(0.48, 1.0 - 0.10 * floor_idx)
            tw = max(6.0, round(w * shrink_x, 2))
            td = max(6.0, round(d * shrink_y, 2))
            shift_y = round((d - td) * 0.35, 3)
            return [WingRect(f"terrace_L{floor_idx}", 0.0, shift_y, tw, td, ("s", "n", "w", "e"))]
        return [WingRect("terrace_base", 0.0, 0.0, w, d, ("s", "n", "w", "e"))]

    if massing == "cantilever_overhang":
        if floor_idx == 0 and total_floors >= 2:
            return [WingRect("plinth_recessed", -w * 0.12, 0.0, max(6.0, w * 0.72), max(6.0, d * 0.82), ("s", "n", "w", "e"))]
        over = max(2.2, float(profile.overhang_m or 3.0))
        cw_tot = w + (over if floor_idx >= 1 else 0.0)
        return [WingRect(f"cantilever_L{floor_idx}", over * 0.45 if floor_idx >= 1 else 0.0, 0.0, cw_tot, d, ("s", "n", "w", "e"))]

    # rectangular or pavilion
    return [WingRect("main_block", 0.0, 0.0, w, d, ("s", "n", "w", "e"))]


def _emit_roof_system(
    objs: list[dict[str, Any]],
    spec: UniversalStructuralSpec,
    wings: list[WingRect],
    roof_z: float,
    full_w: float,
    full_d: float,
) -> None:
    profile = spec.semantic_profile
    roof_style = str(profile.roof_style or "flat")
    overhang = max(0.35, float(profile.overhang_m or 0.6))
    if profile.massing_style == "pavilion":
        overhang = max(overhang, 2.0)

    # Pitched / Shaped roofs applied per primary top wing
    for w_idx, wg in enumerate(wings):
        if wg.wing_id.startswith("skybridge"):
            continue
        rw = wg.width_m + overhang * 1.4
        rd = wg.depth_m + overhang * 1.4
        tag = f"roof_{wg.wing_id}_{w_idx}"

        if roof_style == "flat":
            # Main insulated roof slab already emitted as top floor deck; add coping parapets & mechanical penthouse
            par_h = 1.05
            par_t = 0.22
            if spec.layers.include_outer_finishes:
                for edge, pc, ps in (
                    ("s", (wg.cx, wg.cy - wg.depth_m * 0.5, roof_z + par_h * 0.5), (wg.width_m, par_t, par_h)),
                    ("n", (wg.cx, wg.cy + wg.depth_m * 0.5, roof_z + par_h * 0.5), (wg.width_m, par_t, par_h)),
                    ("w", (wg.cx - wg.width_m * 0.5, wg.cy, roof_z + par_h * 0.5), (par_t, wg.depth_m, par_h)),
                    ("e", (wg.cx + wg.width_m * 0.5, wg.cy, roof_z + par_h * 0.5), (par_t, wg.depth_m, par_h)),
                ):
                    if edge in wg.open_edges:
                        p_name = f"roof_parapet_{edge}" if w_idx == 0 else f"{tag}_parapet_{edge}"
                        objs.append(prim_box(p_name, "roofing", pc, ps))
                if w_idx == 0:
                    objs.append(
                        prim_box(
                            "roof_penthouse",
                            "roofing",
                            (wg.cx, wg.cy, roof_z + 1.40),
                            (min(wg.width_m * 0.32, 6.5), min(wg.depth_m * 0.32, 6.5), 2.8),
                        )
                    )
        elif roof_style in ("gable", "hip"):
            pitch_deg = 22.0 if wg.width_m > 16.0 else 26.0
            pitch_rad = math.radians(pitch_deg)
            span_axis = "Y" if wg.width_m >= wg.depth_m else "X"
            ridge_span = wg.depth_m if span_axis == "Y" else wg.width_m
            ridge_h = max(1.4, (ridge_span * 0.5) * math.tan(pitch_rad))
            if span_axis == "Y":
                slope_d = (rd * 0.5) / math.cos(pitch_rad)
                for s_tag, sign in (("s", -1.0), ("n", 1.0)):
                    rot_x = -sign * pitch_deg
                    objs.append(
                        prim_box(
                            f"{tag}_{roof_style}_{s_tag}",
                            "roofing",
                            (wg.cx, wg.cy + sign * rd * 0.25, roof_z + ridge_h * 0.5),
                            (rw, slope_d, 0.20),
                            rotation_deg=(rot_x, 0.0, 0.0),
                        )
                    )
                objs.append(prim_box(f"{tag}_ridge_beam", "beams", (wg.cx, wg.cy, roof_z + ridge_h - 0.12), (wg.width_m, 0.28, 0.38)))
                kp_xs = (-wg.width_m * 0.45, 0.0, wg.width_m * 0.45) if wg.width_m > 10.0 else (-wg.width_m * 0.44, wg.width_m * 0.44)
                for ki, kpx in enumerate(kp_xs):
                    objs.append(prim_box(f"{tag}_king_post_{ki}", "columns", (wg.cx + kpx, wg.cy, roof_z + ridge_h * 0.5), (0.24, 0.24, ridge_h)))
                if roof_style == "gable":
                    for end_tag, sx in (("w", -1.0), ("e", 1.0)):
                        objs.append(prim_box(f"{tag}_gable_{end_tag}", "cladding", (wg.cx + sx * wg.width_m * 0.49, wg.cy, roof_z + ridge_h * 0.42), (0.22, wg.depth_m * 0.84, ridge_h * 0.78)))
                else:
                    # Hip end slopes
                    hip_d = (rw * 0.26) / math.cos(pitch_rad)
                    for e_tag, sign in (("w", -1.0), ("e", 1.0)):
                        objs.append(prim_box(f"{tag}_hip_{e_tag}", "roofing", (wg.cx + sign * rw * 0.36, wg.cy, roof_z + ridge_h * 0.44), (hip_d, rd * 0.78, 0.18), rotation_deg=(0.0, sign * pitch_deg, 0.0)))
            else:
                slope_w = (rw * 0.5) / math.cos(pitch_rad)
                for s_tag, sign in (("w", -1.0), ("e", 1.0)):
                    objs.append(
                        prim_box(
                            f"{tag}_{roof_style}_{s_tag}",
                            "roofing",
                            (wg.cx + sign * rw * 0.25, wg.cy, roof_z + ridge_h * 0.5),
                            (slope_w, rd, 0.20),
                            rotation_deg=(0.0, sign * pitch_deg, 0.0),
                        )
                    )
                objs.append(prim_box(f"{tag}_ridge_beam", "beams", (wg.cx, wg.cy, roof_z + ridge_h - 0.12), (0.28, wg.depth_m, 0.38)))
                kp_ys = (-wg.depth_m * 0.45, 0.0, wg.depth_m * 0.45) if wg.depth_m > 10.0 else (-wg.depth_m * 0.44, wg.depth_m * 0.44)
                for ki, kpy in enumerate(kp_ys):
                    objs.append(prim_box(f"{tag}_king_post_{ki}", "columns", (wg.cx, wg.cy + kpy, roof_z + ridge_h * 0.5), (0.24, 0.24, ridge_h)))
        elif roof_style == "barrel_vault":
            # Curved vaulted roof formed from 9 chorded barrel ribs + shell bands
            span_y = wg.depth_m * 0.5 + overhang * 0.4
            rise = max(2.2, span_y * 0.34)
            n_seg = 9
            for si in range(n_seg):
                a0 = math.pi * (si / n_seg)
                a1 = math.pi * ((si + 1) / n_seg)
                am = (a0 + a1) * 0.5
                y0, z0 = -span_y * math.cos(a0), rise * math.sin(a0)
                y1, z1 = -span_y * math.cos(a1), rise * math.sin(a1)
                seg_len = math.hypot(y1 - y0, z1 - z0)
                tilt = math.degrees(math.atan2(z1 - z0, y1 - y0))
                objs.append(
                    prim_box(
                        f"{tag}_vault_panel_{si+1}",
                        "roofing",
                        (wg.cx, wg.cy + (y0 + y1) * 0.5, roof_z + (z0 + z1) * 0.5),
                        (rw, seg_len + 0.08, 0.18),
                        rotation_deg=(tilt, 0.0, 0.0),
                    )
                )
            # Exposed arch ribs at bays along wing
            n_ribs = max(3, min(7, int(round(wg.width_m / 6.0)) + 1))
            for ri in range(n_ribs):
                rx = wg.cx - wg.width_m * 0.48 + (ri / max(1, n_ribs - 1)) * (wg.width_m * 0.96)
                for si in range(n_seg):
                    a0 = math.pi * (si / n_seg)
                    a1 = math.pi * ((si + 1) / n_seg)
                    p0 = (rx, wg.cy - span_y * math.cos(a0), roof_z + rise * math.sin(a0))
                    p1 = (rx, wg.cy - span_y * math.cos(a1), roof_z + rise * math.sin(a1))
                    objs.append(prim_cylinder(f"{tag}_vault_rib_{ri}_{si}", "trusses", p0, p1, 0.14))
        elif roof_style == "sawtooth":
            n_bays = max(2, min(6, int(round(wg.width_m / 6.5))))
            bay_w = rw / n_bays
            saw_h = max(1.6, min(3.2, bay_w * 0.35))
            for bi in range(n_bays):
                bx = wg.cx - rw * 0.5 + (bi + 0.5) * bay_w
                # South sloped insulated metal roof
                s_len = math.hypot(bay_w * 0.78, saw_h)
                s_ang = math.degrees(math.atan2(saw_h, bay_w * 0.78))
                objs.append(prim_box(f"{tag}_saw_slope_{bi+1}", "roofing", (bx - bay_w * 0.11, wg.cy, roof_z + saw_h * 0.5), (s_len, rd, 0.16), rotation_deg=(0.0, -s_ang, 0.0)))
                # North glazed clerestory skylight band
                g_len = math.hypot(bay_w * 0.22, saw_h)
                g_ang = math.degrees(math.atan2(saw_h, max(0.4, bay_w * 0.22)))
                objs.append(prim_box(f"{tag}_saw_glass_{bi+1}", "glazing", (bx + bay_w * 0.38, wg.cy, roof_z + saw_h * 0.5), (g_len, rd * 0.96, 0.10), rotation_deg=(0.0, g_ang, 0.0)))
        elif roof_style == "dome":
            if w_idx == 0:
                r_dome = max(3.5, min(wg.width_m, wg.depth_m) * 0.42)
                dome_h = max(2.5, r_dome * 0.55)
                # Stepped hemispherical concentric ring tiers + crown skylight lantern
                tiers = 5
                for ti in range(tiers):
                    frac0 = ti / tiers
                    frac1 = (ti + 1) / tiers
                    rad_r = r_dome * math.cos(frac0 * math.pi * 0.46)
                    z_t = roof_z + dome_h * math.sin((frac0 + frac1) * 0.5 * math.pi * 0.48)
                    objs.append(
                        prim_cylinder(
                            f"{tag}_dome_tier_{ti+1}",
                            "roofing" if ti < tiers - 1 else "glazing",
                            (wg.cx, wg.cy, z_t - dome_h / (tiers * 2)),
                            (wg.cx, wg.cy, z_t + dome_h / (tiers * 2)),
                            max(0.8, rad_r),
                        )
                    )
                for ri in range(8):
                    ang = ri * math.pi / 4.0
                    p_eave = (wg.cx + r_dome * math.cos(ang), wg.cy + r_dome * math.sin(ang), roof_z)
                    p_apex = (wg.cx, wg.cy, roof_z + dome_h)
                    objs.append(prim_cylinder(f"{tag}_dome_rib_{ri+1}", "trusses", p_eave, p_apex, 0.13))
        elif roof_style == "cantilever_canopy":
            # Sculptural butterfly cantilevered wing canopy floating above roof deck
            can_z = roof_z + 1.35
            wing_w_c = rw + max(2.2, overhang)
            wing_d_c = rd + max(2.2, overhang)
            objs.append(prim_box(f"{tag}_canopy_w", "roofing", (wg.cx, wg.cy - wing_d_c * 0.24, can_z), (wing_w_c, wing_d_c * 0.54, 0.16), rotation_deg=(-7.0, 0.0, 0.0)))
            objs.append(prim_box(f"{tag}_canopy_e", "roofing", (wg.cx, wg.cy + wing_d_c * 0.24, can_z), (wing_w_c, wing_d_c * 0.54, 0.16), rotation_deg=(7.0, 0.0, 0.0)))
            for kx in (-0.38 * wg.width_m, 0.0, 0.38 * wg.width_m):
                for ky in (-0.42 * wg.depth_m, 0.42 * wg.depth_m):
                    objs.append(prim_cylinder(f"{tag}_canopy_strut_{round(kx,1)}_{round(ky,1)}", "bracing", (wg.cx + kx, wg.cy + ky, roof_z), (wg.cx + kx * 1.15, wg.cy + ky * 1.25, can_z + 0.15), 0.11))

    # Rooftop special program features (Solar PV / Helipad / Core Bulkhead)
    primary_wg = max(wings, key=lambda wg: wg.width_m * wg.depth_m)
    bulk_w = min(6.2, primary_wg.width_m * 0.28)
    bulk_d = min(4.8, primary_wg.depth_m * 0.28)
    roof_keepouts: list[tuple[float, float, float, float]] = []
    if roof_style == "flat" and spec.layers.include_outer_finishes and wings:
        w0 = wings[0]
        roof_keepouts.append(
            (
                w0.cx,
                w0.cy,
                min(w0.width_m * 0.32, 6.5) * 0.5 + 1.35,
                min(w0.depth_m * 0.32, 6.5) * 0.5 + 0.95,
            )
        )
    if roof_style == "flat":
        ph_cx = primary_wg.cx - primary_wg.width_m * 0.18
        ph_cy = primary_wg.cy + primary_wg.depth_m * 0.18
        objs.append(prim_box("roof_penthouse_core", "roofing", (ph_cx, ph_cy, roof_z + 1.4), (bulk_w, bulk_d, 2.8)))
        roof_keepouts.append((ph_cx, ph_cy, bulk_w * 0.5 + 1.35, bulk_d * 0.5 + 0.95))
    if profile.include_helipad:
        pad_r = max(4.2, min(8.5, min(primary_wg.width_m, primary_wg.depth_m) * 0.34))
        hz = roof_z + (2.0 if roof_style == "flat" else 0.4)
        hp_cx = primary_wg.cx + primary_wg.width_m * 0.12
        hp_cy = primary_wg.cy
        objs.append(prim_cylinder("rooftop_helipad_deck", "helipad", (hp_cx, hp_cy, roof_z + 0.25), (hp_cx, hp_cy, roof_z + 0.75), pad_r))
        objs.append(prim_box("rooftop_helipad_H_bar1", "markings", (hp_cx - 1.2, hp_cy, roof_z + 0.78), (0.45, 3.8, 0.05), quantity_included=False))
        objs.append(prim_box("rooftop_helipad_H_bar2", "markings", (hp_cx + 1.2, hp_cy, roof_z + 0.78), (0.45, 3.8, 0.05), quantity_included=False))
        objs.append(prim_box("rooftop_helipad_H_cross", "markings", (hp_cx, hp_cy, roof_z + 0.78), (2.4, 0.45, 0.05), quantity_included=False))
        roof_keepouts.append((hp_cx, hp_cy, pad_r + 1.35, pad_r + 0.95))
    if profile.include_solar_canopy or "solar_bess" in profile.mepf_subsystems:
        n_rows = max(2, min(5, int(primary_wg.depth_m // 4.5)))
        n_cols = max(2, min(6, int(primary_wg.width_m // 4.5)))
        sz_base = roof_z + (0.65 if roof_style == "flat" else 1.55)
        for ri in range(n_rows):
            py = primary_wg.cy - primary_wg.depth_m * 0.32 + ri * (primary_wg.depth_m * 0.64 / max(1, n_rows - 1))
            for ci in range(n_cols):
                px = primary_wg.cx - primary_wg.width_m * 0.34 + ci * (primary_wg.width_m * 0.68 / max(1, n_cols - 1))
                if any(abs(px - kx) < khx and abs(py - ky) < khy for kx, ky, khx, khy in roof_keepouts):
                    continue
                objs.append(prim_box(f"roof_solar_pv_{ri}_{ci}", "solar_panels", (px, py, sz_base), (2.2, 1.35, 0.06), rotation_deg=(-22.0, 0.0, 0.0), quantity_included=False))


def _emit_facade_edge(
    objs: list[dict[str, Any]],
    *,
    tag: str,
    edge: str,
    cx: float,
    cy: float,
    span_m: float,
    z0: float,
    floor_h: float,
    floor_idx: int,
    facade_style: str,
    shading_sides: set[str],
    overhang_m: float,
    include_balcony: bool,
) -> None:
    """Emit facade assembly along one horizontal edge of a built wing."""
    is_horiz = edge in ("s", "n")
    cardinal = {"s": "S", "n": "N", "w": "W", "e": "E"}[edge]
    normal_sign = -1.0 if edge in ("s", "w") else 1.0
    z_mid = z0 + floor_h * 0.5 + 0.05

    def _box_size(length_val: float, thick_val: float, height_val: float) -> tuple[float, float, float]:
        return (length_val, thick_val, height_val) if is_horiz else (thick_val, length_val, height_val)

    def _offset_pt(off: float) -> tuple[float, float]:
        return (cx, cy + normal_sign * off) if is_horiz else (cx + normal_sign * off, cy)

    def _step_pt(t_off: float, n_off: float) -> tuple[float, float]:
        return (cx + t_off, cy + normal_sign * n_off) if is_horiz else (cx + normal_sign * n_off, cy + t_off)

    if facade_style == "open_colonnade" and floor_idx == 0:
        # Open ground-floor colonnade (only perimeter guard curb)
        objs.append(prim_box(f"{tag}_colonnade_curb", "railings", (*_offset_pt(0.05), z0 + 0.55), _box_size(span_m * 0.94, 0.08, 0.9)))
        return

    if facade_style == "curtain_wall":
        objs.append(prim_box(f"{tag}_cw_glass", "glazing", (*_offset_pt(0.05), z_mid), _box_size(span_m * 0.96, 0.08, floor_h - 0.35)))
        n_mull = max(3, min(14, int(round(span_m / 2.2)) + 1))
        for mi in range(n_mull):
            t_pos = -span_m * 0.46 + (mi / max(1, n_mull - 1)) * (span_m * 0.92)
            objs.append(prim_box(f"{tag}_mull_{mi}", "cladding", (*_step_pt(t_pos, 0.09), z_mid), _box_size(0.08, 0.14, floor_h - 0.15)))
        objs.append(prim_box(f"{tag}_spandrel", "cladding", (*_offset_pt(0.11), z0 + 0.18), _box_size(span_m * 0.98, 0.12, 0.36)))
    elif facade_style == "louvered_brise_soleil":
        objs.append(prim_box(f"{tag}_glaz", "glazing", (*_offset_pt(0.02), z_mid), _box_size(span_m * 0.94, 0.08, floor_h - 0.35)))
        dense = cardinal in shading_sides or edge in ("s", "w", "e")
        pitch_louver = 0.85 if dense else 1.5
        n_fin = max(3, min(20, int(span_m / pitch_louver)))
        for fi in range(n_fin):
            t_pos = -span_m * 0.45 + (fi / max(1, n_fin - 1)) * (span_m * 0.90)
            objs.append(prim_box(f"{tag}_louver_{fi}", "solar_louvers", (*_step_pt(t_pos, 0.42), z_mid), _box_size(0.07, 0.44, floor_h - 0.25)))
        # Horizontal shading brow
        objs.append(prim_box(f"{tag}_eyebrow", "solar_louvers", (*_offset_pt(overhang_m * 0.45), z0 + floor_h - 0.18), _box_size(span_m * 0.98, max(0.55, overhang_m * 0.7), 0.12)))
    elif facade_style == "punched_masonry":
        # Masonry spandrel + masonry piers + punched recessed window glazing per bay
        objs.append(prim_box(f"{tag}_sill_wall", "masonry_walls", (*_offset_pt(0.04), z0 + 0.55), _box_size(span_m * 0.96, 0.24, 0.95)))
        objs.append(prim_box(f"{tag}_lintel_wall", "masonry_walls", (*_offset_pt(0.04), z0 + floor_h - 0.32), _box_size(span_m * 0.96, 0.24, 0.55)))
        n_bays = max(2, min(8, int(round(span_m / 3.2))))
        bay_l = (span_m * 0.94) / n_bays
        for bi in range(n_bays):
            bx = -span_m * 0.47 + (bi + 0.5) * bay_l
            objs.append(prim_box(f"{tag}_win_{bi}", "glazing", (*_step_pt(bx, 0.02), z0 + 1.0 + (floor_h - 1.5) * 0.5), _box_size(bay_l * 0.62, 0.08, max(0.8, floor_h - 1.55))))
            objs.append(prim_box(f"{tag}_pier_{bi}", "masonry_walls", (*_step_pt(bx - bay_l * 0.42, 0.22), z_mid), _box_size(max(0.32, bay_l * 0.22), 0.24, floor_h - 0.2)))
    elif facade_style == "precast_ribbed":
        objs.append(prim_box(f"{tag}_ribbon_glass", "glazing", (*_offset_pt(0.0), z_mid), _box_size(span_m * 0.94, 0.08, floor_h - 0.45)))
        n_rib = max(3, min(14, int(round(span_m / 1.8))))
        for ri in range(n_rib):
            t_pos = -span_m * 0.46 + (ri / max(1, n_rib - 1)) * (span_m * 0.92)
            objs.append(prim_box(f"{tag}_precast_fin_{ri}", "cladding", (*_step_pt(t_pos, 0.28), z_mid), _box_size(0.24, 0.52, floor_h - 0.1)))
    elif facade_style == "composite_cladding":
        objs.append(prim_box(f"{tag}_acp_lower", "cladding", (*_offset_pt(0.04), z0 + 0.65), _box_size(span_m * 0.96, 0.16, 1.1)))
        objs.append(prim_box(f"{tag}_ribbon_win", "glazing", (*_offset_pt(0.02), z0 + floor_h * 0.58), _box_size(span_m * 0.94, 0.08, max(0.8, floor_h * 0.36))))
        objs.append(prim_box(f"{tag}_acp_upper", "cladding", (*_offset_pt(0.04), z0 + floor_h - 0.28), _box_size(span_m * 0.96, 0.16, 0.52)))
    else:
        # mixed (office / hospital default: glazing + spandrel cladding)
        objs.append(prim_box(f"{tag}_glaz", "glazing", (*_offset_pt(0.02), z_mid), _box_size(span_m * 0.92, 0.08, floor_h - 0.32)))
        objs.append(prim_box(f"{tag}_spandrel", "cladding", (*_offset_pt(0.06), z0 + floor_h - 0.22), _box_size(span_m * 0.96, 0.18, 0.45)))

    if include_balcony and floor_idx > 0 and edge in ("s", "e", "w"):
        bal_d = 1.45
        bal_w = min(span_m * 0.62, max(3.6, span_m * 0.48))
        objs.append(prim_box(f"{tag}_balcony_slab", "balconies", (*_offset_pt(bal_d * 0.5), z0 + 0.06), _box_size(bal_w, bal_d, 0.18)))
        objs.append(prim_box(f"{tag}_balcony_rail", "railings", (*_offset_pt(bal_d - 0.06), z0 + 0.65), _box_size(bal_w, 0.06, 1.05)))
    if cardinal in shading_sides and facade_style != "louvered_brise_soleil":
        dir_word = {"s": "south", "n": "north", "w": "west", "e": "east"}[edge]
        hood_name = f"solar_hood_{dir_word}_f{floor_idx+1}" if tag.startswith("fac_main_") or tag.startswith("fac_podium_") or tag.startswith("fac_terrace_") or tag.startswith("fac_plinth_") or tag.startswith("fac_south_") else f"{tag}_solar_hood"
        hood_d = max(0.70, overhang_m * 0.55)
        objs.append(prim_box(hood_name, "solar_louvers", (*_offset_pt(0.28 + hood_d * 0.5), z0 + floor_h - 0.18), _box_size(span_m * 0.94, hood_d, 0.10)))


def _convert_mepf_to_objects(
    spec: UniversalStructuralSpec,
    primary_wing: WingRect,
    floors: int,
    floor_h: float,
    base_z: float,
    *,
    avoid_xy: list[tuple[float, float, float, float]] | None = None,
    beam_avoid_xy: list[tuple[float, float, float, float]] | None = None,
    beam_clear_z: float | None = None,
    wings_by_floor: list[list[WingRect]] | None = None,
    col_y_lines: list[float] | None = None,
    col_y_by_floor: list[list[float]] | None = None,
) -> list[dict[str, Any]]:
    """Generate coordinated MEPF networks scoped strictly inside the primary structural wing."""
    profile = spec.semantic_profile
    if not profile.include_mepf or primary_wing.width_m < 8.5 or primary_wing.depth_m < 8.2:
        return []

    ox = primary_wing.cx - primary_wing.width_m * 0.5 + 1.0
    oy = primary_wing.cy - primary_wing.depth_m * 0.5 + 1.0
    mep_w = max(7.0, min(48.0, primary_wing.width_m - 2.0))
    mep_d = max(7.0, min(38.0, primary_wing.depth_m - 2.0))
    mep_fl = max(1, min(10, floors))
    mep_fh = max(2.8, min(6.0, floor_h))
    allowed_subs = set(profile.mepf_subsystems or ["hvac", "electrical", "plumbing", "fire"])

    mep_res = generate_coordinated_building_mepf(
        BuildingMepfSpec(
            assembly_id=f"mep-{primary_wing.wing_id}",
            width_m=round(mep_w, 2),
            depth_m=round(mep_d, 2),
            floors=mep_fl,
            floor_height_m=round(mep_fh, 2),
            origin_m=(round(ox, 2), round(oy, 2), round(base_z, 2)),
            include_solar_bess=False,  # solar emitted explicitly at roof level to follow roof shape
            include_smart_shm="shm" in allowed_subs,
        )
    )

    out: list[dict[str, Any]] = []
    slab_thk_eff = 0.22
    plinth_top = base_z + max(slab_thk_eff, 0.42) + 0.06
    wing_half_w = max(2.5, primary_wing.width_m * 0.5 - 1.5)
    wing_half_d = max(2.5, primary_wing.depth_m * 0.5 - 1.5)

    floor_primary = [fw[0] for fw in (wings_by_floor or []) if fw] or [primary_wing]
    safe_x_lo = max(wg.cx - wg.width_m * 0.5 + 1.15 for wg in floor_primary)
    safe_x_hi = min(wg.cx + wg.width_m * 0.5 - 1.15 for wg in floor_primary)
    if safe_x_lo >= safe_x_hi - 1.5:
        safe_x_lo = primary_wing.cx - wing_half_w + 1.15
        safe_x_hi = primary_wing.cx + wing_half_w - 1.15
    safe_y_lo = max(wg.cy - wg.depth_m * 0.5 + 0.95 for wg in floor_primary)
    safe_y_hi = min(wg.cy + wg.depth_m * 0.5 - 0.95 for wg in floor_primary)
    if safe_y_lo >= safe_y_hi - 1.0:
        safe_y_lo = primary_wing.cy - wing_half_d + 0.95
        safe_y_hi = primary_wing.cy + wing_half_d - 0.95

    all_col_ys = sorted(
        {round(float(y), 3) for row in (col_y_by_floor or []) for y in row}
        | {round(float(y), 3) for y in (col_y_lines or [])}
    )
    blocked_y_zones = [
        (float(ey), float(ewy) * 0.5 + 0.55)
        for _ex, ey, ewx, ewy in (avoid_xy or [])
        if ewx > 1.0
    ]

    def _y_is_clear(yc: float, col_ys: list[float], pad_col: float = 0.65) -> bool:
        if any(abs(yc - cy_l) < pad_col for cy_l in col_ys):
            return False
        if any(abs(yc - by_c) < by_half for by_c, by_half in blocked_y_zones):
            return False
        return True

    target_corr_pref = 0.5 * (safe_y_lo + safe_y_hi) + 0.18 * max(1.0, safe_y_hi - safe_y_lo)
    cand_ys: list[float] = []
    if col_y_by_floor and col_y_by_floor[-1]:
        top_cys = sorted(float(v) for v in col_y_by_floor[-1])
        cand_ys.extend(
            0.5 * (top_cys[i] + top_cys[i + 1])
            for i in range(len(top_cys) - 1)
            if (top_cys[i + 1] - top_cys[i]) >= 1.8
        )
    cand_ys.extend(
        0.5 * (all_col_ys[i] + all_col_ys[i + 1])
        for i in range(len(all_col_ys) - 1)
        if (all_col_ys[i + 1] - all_col_ys[i]) >= 1.8
    )
    n_sweep = max(4, int(round((safe_y_hi - safe_y_lo) / 0.25)) + 1)
    for si in range(n_sweep):
        cand_ys.append(safe_y_lo + si * 0.25)
    cand_ys.append(safe_y_hi)

    valid_cands = [yc for yc in cand_ys if safe_y_lo - 1e-4 <= yc <= safe_y_hi + 1e-4 and _y_is_clear(yc, all_col_ys, pad_col=0.65)]
    if not valid_cands:
        valid_cands = [yc for yc in cand_ys if safe_y_lo - 1e-4 <= yc <= safe_y_hi + 1e-4 and _y_is_clear(yc, all_col_ys, pad_col=0.50)]
    if valid_cands:
        corr_y = round(min(valid_cands, key=lambda yc: abs(yc - target_corr_pref)), 3)
    else:
        raw_corr = primary_wing.cy + max(1.9, min(wing_half_d - 0.5, primary_wing.depth_m * 0.24))
        corr_y = round(max(safe_y_lo, min(safe_y_hi, raw_corr)), 3)

    riser_x = round(min(safe_x_lo, safe_x_hi - 0.80), 3)
    placed_equip_boxes: list[tuple[float, float, float, float]] = [
        *(avoid_xy or []),
        # Reserve both vertical MEPF riser shaft zones spaced along X on corr_y
        (riser_x, corr_y, 1.3, 1.4),
        (round(riser_x + 0.70, 3), corr_y, 1.3, 1.4),
    ]

    def _floor_run_bounds(fl_idx: int, layer_name: str = "") -> tuple[float, float, float, float, float]:
        fl_wg = (
            wings_by_floor[fl_idx][0]
            if (wings_by_floor and 0 <= fl_idx < len(wings_by_floor) and wings_by_floor[fl_idx])
            else primary_wing
        )
        fl_cols = (
            col_y_by_floor[fl_idx]
            if (col_y_by_floor and 0 <= fl_idx < len(col_y_by_floor))
            else all_col_ys
        )
        fx0 = round(max(fl_wg.cx - fl_wg.width_m * 0.5 + 1.05, riser_x + 1.15), 3)
        fx1 = round(fl_wg.cx + fl_wg.width_m * 0.5 - 1.05, 3)
        if fx1 - fx0 < 1.5:
            fx1 = round(fl_wg.cx + fl_wg.width_m * 0.5 - 0.85, 3)
        if fx1 - fx0 < 1.5:
            half_s = max(0.8, fl_wg.width_m * 0.5 - 0.85)
            fx0 = round(fl_wg.cx - half_s, 3)
            fx1 = round(fl_wg.cx + half_s, 3)

        fl_ylo = fl_wg.cy - fl_wg.depth_m * 0.5 + 0.95
        fl_yhi = fl_wg.cy + fl_wg.depth_m * 0.5 - 0.95
        if fl_ylo > fl_yhi:
            fl_ylo = fl_yhi = fl_wg.cy
        ty = round(max(fl_ylo, min(fl_yhi, corr_y)), 3)
        if fl_cols and not _y_is_clear(ty, fl_cols, pad_col=0.60):
            fl_cands: list[float] = []
            cur_y = fl_ylo
            while cur_y <= fl_yhi + 1e-4:
                if _y_is_clear(cur_y, fl_cols, pad_col=0.60):
                    fl_cands.append(cur_y)
                cur_y += 0.25
            if fl_cands:
                ty = round(min(fl_cands, key=lambda yc: abs(yc - corr_y)), 3)
        return fx0, fx1, round((fx0 + fx1) * 0.5, 3), round(max(1.5, fx1 - fx0), 3), ty

    for comp in mep_res.get("components") or []:
        cat = str(comp.get("category") or "").lower()
        name = str(comp.get("name") or comp.get("id") or "MEPF")
        low_nm = name.lower()
        sys_id = str(((comp.get("universal") or {}).get("mep_system_id")) or "").lower()
        if "hvac" in sys_id or "duct" in cat or "ahu" in low_nm:
            layer = "mep_hvac" if ("hvac" in allowed_subs or "mep" in allowed_subs) else ""
        elif "elec" in sys_id or "tray" in cat or "mdb" in low_nm or "switchgear" in cat:
            layer = "mep_electrical" if ("electrical" in allowed_subs or "mep" in allowed_subs) else ""
        elif "fire" in sys_id or "fps" in sys_id or "sprinkler" in low_nm:
            layer = "mep_fire" if ("fire" in allowed_subs or "mep" in allowed_subs) else ""
        elif "plumb" in cat or "cw" in sys_id or "pump" in low_nm or "sanitary" in low_nm:
            layer = "mep_plumbing" if ("plumbing" in allowed_subs or "mep" in allowed_subs) else ""
        else:
            layer = "mep_equipment"
        if not layer:
            continue

        geom = comp.get("geometry") or {}
        if geom.get("kind") == "cylinder" and isinstance(geom.get("start"), list) and isinstance(geom.get("end"), list):
            p0 = [float(v) for v in geom["start"]]
            p1 = [float(v) for v in geom["end"]]
            r_m = float(geom.get("radius_m") or 0.14)
            is_vert_riser = ("riser" in low_nm) or (
                abs(p1[2] - p0[2]) >= 0.8 and math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 0.25
            )
            is_hvac_riser = ("hvac" in low_nm) or (layer == "mep_hvac")
            if is_vert_riser:
                ry = corr_y
                rx = round(riser_x + (0.0 if is_hvac_riser else 0.70), 3)
                p0 = [rx, ry, round(plinth_top + 0.15, 3)]
                p1 = [rx, ry, round(base_z + floors * floor_h - 0.85, 3)]
            else:
                z_mid = (p0[2] + p1[2]) * 0.5
                fl = min(floors - 1, max(0, int(max(0.0, z_mid - base_z) // max(2.4, floor_h))))
                fl_ceil = base_z + (fl + 1) * floor_h
                fl_base = base_z + fl * floor_h
                beam_drop = max(0.58, round(base_z + floor_h - beam_clear_z, 4)) if beam_clear_z is not None else 0.58
                band_drop = (
                    beam_drop + r_m + 0.10
                    if layer == "mep_electrical"
                    else beam_drop + r_m + 0.30
                    if layer == "mep_fire"
                    else beam_drop + r_m + 0.58
                    if layer == "mep_hvac"
                    else beam_drop + r_m + 1.02
                )
                min_z = fl_base + (1.62 if layer == "mep_plumbing" else 1.90 if layer == "mep_hvac" else 2.08)
                target_z = round(max(min_z, fl_ceil - band_drop), 4)
                fl_x0, fl_x1, _fl_cx, _fl_len, fl_ty = _floor_run_bounds(fl, layer)
                p0 = [fl_x0, fl_ty, target_z]
                p1 = [fl_x1, fl_ty, target_z]
            out.append(
                prim_cylinder(
                    name,
                    layer,
                    tuple(p0),
                    tuple(p1),
                    r_m,
                    quantity_included=False,
                    meta={"mep_system_id": sys_id, "service_shaft_riser": bool(is_vert_riser)},
                )
            )
            continue

        sz = [float(v) for v in (geom.get("size") or [1.2, 1.0, 1.4])]
        raw_pos = [float(v) for v in ((comp.get("transform") or {}).get("position") or [ox + 2.0, oy + 2.0, plinth_top + sz[2] * 0.5])]
        is_vert_riser = ("riser" in low_nm) or (sz[2] > max(sz[0], sz[1]) * 2.0 and sz[2] > 2.0)
        is_linear_run = (not is_vert_riser) and (
            sz[0] > 3.0 or any(k in low_nm for k in ("trunk", "tray", "sprinkler", "drain", "pipe"))
        )

        if is_vert_riser:
            is_hvac_riser = ("hvac" in low_nm) or (layer == "mep_hvac")
            rx = round(riser_x + (0.0 if is_hvac_riser else 0.70), 3)
            ry = corr_y
            z_bot = plinth_top + 0.12
            z_top = max(z_bot + 1.2, base_z + floors * floor_h - 0.85)
            out.append(
                prim_box(
                    name,
                    layer,
                    (rx, ry, round((z_bot + z_top) * 0.5, 4)),
                    (sz[0], sz[1], round(z_top - z_bot, 4)),
                    quantity_included=False,
                    meta={"mep_system_id": sys_id, "service_shaft_riser": True},
                )
            )
        elif is_linear_run:
            fl = min(floors - 1, max(0, int(max(0.0, raw_pos[2] - base_z) // max(2.4, floor_h))))
            fl_ceil = base_z + (fl + 1) * floor_h
            fl_base = base_z + fl * floor_h
            beam_drop = max(0.58, round(base_z + floor_h - beam_clear_z, 4)) if beam_clear_z is not None else 0.58
            eff_sy = min(sz[1], 0.65) if "trunk" in low_nm else sz[1]
            half_h = sz[2] * 0.5
            band_drop = (
                beam_drop + half_h + 0.12
                if layer == "mep_electrical"
                else beam_drop + half_h + 0.34
                if layer == "mep_fire"
                else beam_drop + half_h + 0.62
                if layer == "mep_hvac"
                else beam_drop + half_h + 1.24
            )
            min_z = fl_base + (1.32 if layer == "mep_plumbing" else 1.90 if layer == "mep_hvac" else 2.08)
            target_z = round(max(min_z, fl_ceil - band_drop), 4)
            _fl_x0, _fl_x1, fl_cx, fl_len, target_y = _floor_run_bounds(fl, layer)
            out.append(
                prim_box(
                    name,
                    layer,
                    (fl_cx, target_y, target_z),
                    (fl_len, round(eff_sy, 4), round(sz[2], 4)),
                    quantity_included=False,
                    meta={"mep_system_id": sys_id},
                )
            )
        else:
            # Place equipment skids cleanly inside open bay zones away from columns, core, stairs & overhead beam soffits (when tall)
            skid_half_w = max(2.8, primary_wing.width_m * 0.5 - 0.55)
            skid_half_d = max(2.8, primary_wing.depth_m * 0.5 - 0.55)
            skid_top_z = max(plinth_top + 0.06 + sz[2], raw_pos[2] + sz[2] * 0.5)
            eff_clear_z = beam_clear_z if beam_clear_z is not None else (base_z + floor_h - 0.85)
            check_beams = skid_top_z >= (eff_clear_z - 0.05)
            blocked_boxes = placed_equip_boxes + (list(beam_avoid_xy or []) if check_beams else [])

            def _try_orient(sw: float, sd: float) -> tuple[float, float] | None:
                min_sx = primary_wing.cx - skid_half_w + sw * 0.5 + 0.15
                max_sx = primary_wing.cx + skid_half_w - sw * 0.5 - 0.15
                min_sy = primary_wing.cy - skid_half_d + sd * 0.5 + 0.15
                max_sy = primary_wing.cy + skid_half_d - sd * 0.5 - 0.15
                if min_sx > max_sx + 1e-3 or min_sy > max_sy + 1e-3:
                    return None
                corr_h = 0.60 + sd * 0.5

                def _ok(cx_t: float, cy_t: float) -> bool:
                    if abs(cy_t - corr_y) < corr_h:
                        return False
                    return not any(
                        abs(cx_t - ex) < (sw + ewx) * 0.5 + 0.12 and abs(cy_t - ey) < (sd + ewy) * 0.5 + 0.12
                        for ex, ey, ewx, ewy in blocked_boxes
                    )

                px0 = round(max(min_sx, min(max_sx, raw_pos[0])), 3)
                py0 = round(max(min_sy, min(max_sy, raw_pos[1])), 3)
                if _ok(px0, py0):
                    return px0, py0
                y_cur = min_sy
                while y_cur <= max_sy + 1e-3:
                    if abs(y_cur - corr_y) >= corr_h:
                        x_cur = min_sx
                        while x_cur <= max_sx + 1e-3:
                            if _ok(x_cur, y_cur):
                                return round(x_cur, 3), round(y_cur, 3)
                            x_cur += 0.35
                    y_cur += 0.35
                # Second pass ignoring non-intersecting ceiling corridor if compact floorplate leaves no other clear bay
                y_cur = min_sy
                while y_cur <= max_sy + 1e-3:
                    x_cur = min_sx
                    while x_cur <= max_sx + 1e-3:
                        if not any(
                            abs(x_cur - ex) < (sw + ewx) * 0.5 + 0.12 and abs(y_cur - ey) < (sd + ewy) * 0.5 + 0.12
                            for ex, ey, ewx, ewy in blocked_boxes
                        ):
                            return round(x_cur, 3), round(y_cur, 3)
                        x_cur += 0.35
                    y_cur += 0.35
                return None

            placed_xy = _try_orient(sz[0], sz[1])
            eff_sx, eff_sy = sz[0], sz[1]
            if placed_xy is None and abs(sz[0] - sz[1]) > 0.15:
                placed_xy = _try_orient(sz[1], sz[0])
                if placed_xy is not None:
                    eff_sx, eff_sy = sz[1], sz[0]
            if placed_xy is None:
                px = round(primary_wing.cx - skid_half_w + eff_sx * 0.5 + 0.15, 3)
                py = round(primary_wing.cy - skid_half_d + eff_sy * 0.5 + 0.15, 3)
            else:
                px, py = placed_xy
            placed_equip_boxes.append((px, py, eff_sx, eff_sy))
            pz = round(max(plinth_top + sz[2] * 0.5 + 0.06, raw_pos[2]), 4)
            out.append(
                prim_box(
                    name,
                    "mep_equipment",
                    (px, py, pz),
                    (eff_sx, eff_sy, sz[2]),
                    quantity_included=False,
                    meta={"mep_system_id": sys_id},
                )
            )
    return out


def compose_building_objects(
    spec: UniversalStructuralSpec,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Compile multi-discipline architectural + structural + foundation + MEPF building objects."""
    dims = spec.dimensions
    profile = spec.semantic_profile
    sc = spec.site_constraints
    objs: list[dict[str, Any]] = []

    w = dims.width_m or dims.length_m or 24.0
    d = dims.depth_m or 18.0
    floors = max(1, dims.floors)
    floor_h = dims.floor_height_m
    bx = dims.bay_spacing_x_m
    by = dims.bay_spacing_y_m
    fd_depth = dims.foundation_depth_m

    struct_sys = str(profile.structural_system or ("steel_moment_frame" if spec.archetype == "building_steel_frame" else "rcc_moment_frame"))
    is_steel = spec.archetype == "building_steel_frame" or struct_sys in ("steel_moment_frame", "composite_steel_rcc", "diagrid_braced")
    is_timber = struct_sys == "timber_glulam"
    col_layer = "timber" if is_timber else ("steel" if is_steel else "columns")
    beam_layer = "timber" if is_timber else ("steel" if is_steel else "beams")

    soil_kpa = float(spec.soil_bearing_kpa or 200.0)
    wind_ms = float(spec.wind_speed_ms or 44.0)
    seismic_zone = str(spec.seismic_zone or "III")
    live_kpa = float(spec.live_load_kpa or 3.0)
    bays_x = max(1, round(w / max(2.4, bx)))
    bays_y = max(1, round(d / max(2.4, by)))
    if struct_sys == "peb_truss":
        phys = size_peb_portal_physics(
            span_m=w,
            bays=bays_x,
            bay_spacing_m=bx,
            eave_height_m=max(5.5, floor_h),
            wind_speed_ms=wind_ms,
            soil_bearing_kpa=soil_kpa,
        )
        col_design_forces = None
        beam_design_forces = None
        fdn_design_forces = None
        raw_fdn_side = float((phys.get("footing_size_m") or (2.4, 2.4, 0.6))[0])
        fdn_thk = float((phys.get("footing_size_m") or (2.4, 2.4, 0.6))[2])
        col_size = max(0.35, float(phys.get("col_depth_m") or (0.50 if floors >= 5 else 0.42)))
        beam_b_m = max(0.28, float(phys.get("flange_w_m") or 0.34))
        beam_d_m = max(0.40, float(phys.get("rafter_depth_m") or 0.50))
        bp_cfg = {
            "n_bolts": phys.get("n_bolts", 6),
            "bolt_dia_mm": phys.get("bolt_dia_mm", 24),
            "plate_thk_mm": round(float(phys.get("baseplate_thk_m", 0.032)) * 1000.0, 1),
        }
    else:
        phys = size_rcc_frame_physics(
            width_m=w,
            depth_m=d,
            bays_x=bays_x,
            bays_y=bays_y,
            stories=floors,
            floor_height_m=floor_h,
            soil_bearing_kpa=soil_kpa,
            wind_speed_ms=wind_ms,
            seismic_zone=seismic_zone,
            live_load_kpa=live_kpa,
            concrete_grade=spec.materials.concrete_grade or "M30",
            rebar_grade=spec.materials.rebar_grade or "Fe500",
        )
        col_design_forces = (phys.get("design_forces") or {}).get("column")
        beam_design_forces = (phys.get("design_forces") or {}).get("beam")
        fdn_design_forces = (phys.get("design_forces") or {}).get("footing")
        raw_fdn_side = float((phys.get("footing_plan_m") or (2.4, 2.4))[0])
        fdn_thk = float(phys.get("footing_thickness_m") or 0.60)
        col_pair = phys.get("column_size_m") or (0.45, 0.45)
        beam_pair = phys.get("beam_size_m") or (0.34, 0.50)
        col_size = max(0.35, float(col_pair[0] if isinstance(col_pair, (tuple, list)) else col_pair))
        beam_b_m = max(0.28, float(beam_pair[0] if isinstance(beam_pair, (tuple, list)) else 0.34))
        beam_d_m = max(0.40, float(beam_pair[1] if isinstance(beam_pair, (tuple, list)) else 0.50))
        bp_cfg = {"n_bolts": 6, "bolt_dia_mm": 24, "plate_thk_mm": 32.0}
    mepf_phys = size_mep_building_physics(width_m=w, depth_m=d, floors=floors, floor_height_m=floor_h) if profile.include_mepf else None

    # Base ground elevation offsets if elevated on stilts
    super_base_z = 3.2 if profile.include_stilts else 0.0

    # 1. Basement Excavation + Diaphragm Retaining Wall + Basement Slab if requested
    if profile.include_basement:
        b_floors = max(1, int(profile.basement_floors or 1))
        b_depth = round(b_floors * 3.4, 2)
        objs.append(prim_box("basement_excavation_cut", "excavation", (0.0, 0.0, -b_depth * 0.5), (w + 2.4, d + 2.4, b_depth)))
        objs.append(prim_box("basement_mat_slab", "raft", (0.0, 0.0, -b_depth + 0.25), (w + 0.8, d + 0.8, 0.50)))
        for tag, rc, rs in (
            ("s", (0.0, -d * 0.5 - 0.3, -b_depth * 0.5), (w + 1.0, 0.45, b_depth)),
            ("n", (0.0, +d * 0.5 + 0.3, -b_depth * 0.5), (w + 1.0, 0.45, b_depth)),
            ("w", (-w * 0.5 - 0.3, 0.0, -b_depth * 0.5), (0.45, d + 0.2, b_depth)),
            ("e", (+w * 0.5 + 0.3, 0.0, -b_depth * 0.5), (0.45, d + 0.2, b_depth)),
        ):
            objs.append(prim_box(f"basement_retaining_wall_{tag}", "abutments", rc, rs))
        objs.append(prim_box("basement_access_ramp", "ramps", (w * 0.5 + 3.2, -d * 0.25, -b_depth * 0.5), (10.0, 4.2, 0.28), rotation_deg=(0.0, 16.0, 0.0)))

    # 2. Subsurface Foundation Grid matched to floor 0 wings
    ground_wings = compute_floor_wings(spec, 0, floors, w, d)
    ground_col_xy: list[tuple[float, float]] = []
    seen_fnd_xy: set[tuple[int, int]] = set()
    for wg in ground_wings:
        xs = _grid_coords(wg.cx, wg.width_m, bx)
        ys = _grid_coords(wg.cy, wg.depth_m, by)
        for x in xs:
            for y in ys:
                key_xy = (int(round(x * 2.0)), int(round(y * 2.0)))
                if any(math.hypot(x - gx, y - gy) < 1.35 for gx, gy in ground_col_xy):
                    continue
                if key_xy not in seen_fnd_xy:
                    seen_fnd_xy.add(key_xy)
                    ground_col_xy.append((x, y))

    fnd_z = -max(0.0, profile.basement_floors * 3.4) if profile.include_basement else 0.0
    if spec.foundation_type == "raft":
        # Generate raft slabs cleanly per wing footprint (courtyard wings keep center void!)
        for wi, wg in enumerate(ground_wings):
            objs.extend(
                build_foundation_assembly(
                    f"bldg_raft_{wg.wing_id}",
                    "raft",
                    (wg.cx, wg.cy),
                    fnd_z,
                    (wg.width_m + 1.2, wg.depth_m + 1.2),
                    max(2.2, fd_depth * 0.45),
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )
    else:
        raw_fdn_side = max(2.2, raw_fdn_side)
        if len(ground_col_xy) >= 2:
            min_sep = min(
                math.hypot(x1 - x2, y1 - y2)
                for idx1, (x1, y1) in enumerate(ground_col_xy)
                for x2, y2 in ground_col_xy[idx1 + 1 :]
            )
            fdn_side = round(min(raw_fdn_side, max(1.6, min_sep * 0.78)), 2)
        else:
            fdn_side = round(raw_fdn_side, 2)
        for idx_c, (x, y) in enumerate(ground_col_xy):
            objs.extend(
                build_foundation_assembly(
                    f"bldg_fd_{idx_c+1}",
                    spec.foundation_type,
                    (x, y),
                    fnd_z,
                    (fdn_side, fdn_side),
                    fd_depth,
                    footing_thickness_m=fdn_thk,
                    pile_diameter_m=dims.pile_diameter_m,
                    piles_per_cap=2 if floors <= 4 else 4,
                    include_rebar=spec.layers.include_rebar_detail,
                    design_forces=fdn_design_forces,
                )
            )

    # Raised stilt piers if flood stilts requested
    if profile.include_stilts:
        for idx_s, (x, y) in enumerate(ground_col_xy):
            objs.append(prim_cylinder(f"stilt_pier_{idx_s+1}", col_layer, (x, y, 0.0), (x, y, super_base_z), 0.30))

    # 3. Framing, Slabs, Core, Interior Partitions & Facades per Floor
    shading_sides = {str(s).upper() for s in (sc.solar_shading_sides or [])}
    steel_col_d = max(0.35, col_size)
    steel_col_bf = round(max(0.24, steel_col_d * 0.68), 3)
    steel_beam_d = max(0.40, beam_d_m)
    steel_beam_bf = round(max(0.20, beam_b_m * 0.65), 3)

    def _overlaps_collinear(
        coord: float,
        span_lo: float,
        span_hi: float,
        existing: list[tuple[float, float, float]],
        tol: float = 0.35,
    ) -> bool:
        for ec, elo, ehi in existing:
            if abs(coord - ec) < tol and (min(span_hi, ehi) - max(span_lo, elo)) > 0.20:
                return True
        return False

    last_wings = ground_wings
    wings_by_floor: list[list[WingRect]] = []
    col_y_by_floor: list[list[float]] = []
    for f in range(floors):
        z0 = super_base_z + f * floor_h
        z1 = z0 + floor_h
        wings = compute_floor_wings(spec, f, floors, w, d)
        last_wings = wings
        wings_by_floor.append(wings)
        placed_cols_floor: list[tuple[float, float]] = []
        placed_plinth_x: list[tuple[float, float, float]] = []
        placed_plinth_y: list[tuple[float, float, float]] = []
        placed_beam_x: list[tuple[float, float, float]] = []
        placed_beam_y: list[tuple[float, float, float]] = []

        for w_idx, wg in enumerate(wings):
            xs = _grid_coords(wg.cx, wg.width_m, bx)
            ys = _grid_coords(wg.cy, wg.depth_m, by)

            # Ground floor tie beams (deduplicated across multi-wing shared grid seams)
            if f == 0:
                y_lo, y_hi = wg.cy - wg.depth_m * 0.5, wg.cy + wg.depth_m * 0.5
                x_lo, x_hi = wg.cx - wg.width_m * 0.5, wg.cx + wg.width_m * 0.5
                for x in xs:
                    if _overlaps_collinear(x, y_lo, y_hi, placed_plinth_y):
                        continue
                    placed_plinth_y.append((x, y_lo, y_hi))
                    objs.append(prim_box(f"plinth_y_{wg.wing_id}_{round(x,1)}", "plinth_beams", (x, wg.cy, super_base_z + 0.15), (0.32, wg.depth_m, 0.45)))
                for y in ys:
                    if _overlaps_collinear(y, x_lo, x_hi, placed_plinth_x):
                        continue
                    placed_plinth_x.append((y, x_lo, x_hi))
                    objs.append(prim_box(f"plinth_x_{wg.wing_id}_{round(y,1)}", "plinth_beams", (wg.cx, y, super_base_z + 0.15), (wg.width_m, 0.32, 0.45)))

            slab_thk = 0.24 if is_timber else (0.18 if is_steel else 0.22)
            # Columns per wing grid (skip duplicate overlap with adjacent wings on same floor)
            for ci, x in enumerate(xs):
                for cj, y in enumerate(ys):
                    if any(math.hypot(x - px, y - py) < 1.35 for px, py in placed_cols_floor):
                        continue
                    placed_cols_floor.append((x, y))
                    if is_steel:
                        c_len = floor_h
                        c_cz = z0 + floor_h * 0.5
                        z_col_bot = z0
                        bp_prefix = f"col_bp_{ci}_{cj}" if w_idx == 0 else f"col_bp_{wg.wing_id}_{ci}_{cj}"
                        col_name = f"col_f{f+1}_{ci}_{cj}" if w_idx == 0 else f"col_f{f+1}_{wg.wing_id}_{ci}_{cj}"
                        if f == 0:
                            bp_objs, z_pt = build_column_baseplate_assembly(
                                bp_prefix,
                                (x, y),
                                super_base_z,
                                steel_col_d,
                                steel_col_bf,
                                n_bolts=int(bp_cfg.get("n_bolts", 6)),
                                bolt_dia_mm=int(bp_cfg.get("bolt_dia_mm", 24)),
                                plate_thk_m=float(bp_cfg.get("plate_thk_mm", 28.0)) / 1000.0,
                            )
                            objs.extend(bp_objs)
                            z_col_bot = z_pt
                            c_len = max(0.5, z1 - z_pt)
                            c_cz = z_pt + c_len * 0.5
                        objs.append(
                            build_i_section_member(
                                col_name,
                                col_layer,
                                (x, y, round(c_cz, 4)),
                                c_len,
                                steel_col_d,
                                steel_col_bf,
                                axis="Z",
                                section_label="ISHB 450" if floors >= 5 else "ISHB 400",
                                meta={"z_bottom": round(z_col_bot, 4), "z_top": round(z1, 4), "floor": f + 1},
                            )
                        )
                    elif struct_sys == "rcc_moment_frame" and profile.program_type in ("museum", "pavilion"):
                        objs.append(prim_cylinder(f"circ_col_f{f+1}_{wg.wing_id}_{ci}_{cj}", col_layer, (x, y, z0), (x, y, z1), col_size * 0.55))
                    else:
                        objs.append(prim_box(f"col_f{f+1}_{wg.wing_id}_{ci}_{cj}", col_layer, (x, y, z0 + floor_h * 0.5), (col_size, col_size, floor_h)))
                        if f > 0 and not is_timber:
                            objs.append(prim_box(f"drop_panel_f{f+1}_{wg.wing_id}_{ci}_{cj}", "slabs", (x, y, z1 - 0.22 - 0.14), (col_size * 2.4, col_size * 2.4, 0.18)))
                        if not is_timber and spec.layers.include_rebar_detail:
                            objs.append(
                                build_batched_rebar_cage(
                                    f"col_rebar_f{f+1}_{wg.wing_id}_{ci}_{cj}",
                                    (x, y, z0 + floor_h * 0.5),
                                    (col_size, col_size, floor_h),
                                    cover_m=0.04,
                                    bar_radius_m=0.016,
                                    include_l_hooks=(f == 0),
                                    bar_dia_mm=20,
                                    stirrup_dia_mm=10,
                                    design_forces=col_design_forces,
                                )
                            )

            # Primary & secondary beams at floor ceiling z1 (deduplicated across multi-wing shared seams)
            beam_top_z = z1 - slab_thk
            beam_z = round(beam_top_z - steel_beam_d * 0.5, 4) if is_steel else (z1 - 0.28)
            bx_lo, bx_hi = wg.cx - wg.width_m * 0.5, wg.cx + wg.width_m * 0.5
            by_lo, by_hi = wg.cy - wg.depth_m * 0.5, wg.cy + wg.depth_m * 0.5
            for j_idx, y in enumerate(ys):
                if _overlaps_collinear(y, bx_lo, bx_hi, placed_beam_x):
                    continue
                placed_beam_x.append((y, bx_lo, bx_hi))
                if is_steel:
                    bx_name = f"beam_x_f{f+1}_{j_idx}" if w_idx == 0 else f"beam_x_f{f+1}_{wg.wing_id}_{j_idx}"
                    objs.append(build_i_section_member(bx_name, beam_layer, (wg.cx, y, beam_z), wg.width_m, steel_beam_d, steel_beam_bf, axis="X", section_label="ISMB 450"))
                    if spec.layers.include_rebar_detail:
                        objs.append(
                            build_composite_shear_studs(
                                f"beam_x_studs_f{f+1}_{wg.wing_id}_{j_idx}",
                                (wg.cx - wg.width_m * 0.48, y, beam_top_z),
                                (wg.cx + wg.width_m * 0.48, y, beam_top_z),
                                spacing_m=0.90,
                                stud_height_m=0.13,
                            )
                        )
                else:
                    objs.append(prim_box(f"beam_x_f{f+1}_{wg.wing_id}_{round(y,1)}", beam_layer, (wg.cx, y, beam_z), (wg.width_m, beam_b_m, beam_d_m)))
                    if spec.layers.include_rebar_detail and beam_layer == "beams":
                        objs.append(build_batched_rebar_cage(f"beam_x_rebar_f{f+1}_{wg.wing_id}_{round(y,1)}", (wg.cx, y, beam_z), (wg.width_m, beam_b_m, beam_d_m), cover_m=0.035, bar_radius_m=0.015, design_forces=beam_design_forces))
            for i_idx, x in enumerate(xs):
                if _overlaps_collinear(x, by_lo, by_hi, placed_beam_y):
                    continue
                placed_beam_y.append((x, by_lo, by_hi))
                if is_steel:
                    by_name = f"beam_y_f{f+1}_{i_idx}" if w_idx == 0 else f"beam_y_f{f+1}_{wg.wing_id}_{i_idx}"
                    objs.append(build_i_section_member(by_name, beam_layer, (x, wg.cy, beam_z), wg.depth_m, steel_beam_d, steel_beam_bf, axis="Y", section_label="ISMB 450"))
                    if spec.layers.include_rebar_detail:
                        objs.append(
                            build_composite_shear_studs(
                                f"beam_y_studs_f{f+1}_{wg.wing_id}_{i_idx}",
                                (x, wg.cy - wg.depth_m * 0.48, beam_top_z),
                                (x, wg.cy + wg.depth_m * 0.48, beam_top_z),
                                spacing_m=0.90,
                                stud_height_m=0.13,
                            )
                        )
                else:
                    objs.append(prim_box(f"beam_y_f{f+1}_{wg.wing_id}_{round(x,1)}", beam_layer, (x, wg.cy, beam_z), (beam_b_m, wg.depth_m, beam_d_m)))
                    if spec.layers.include_rebar_detail and beam_layer == "beams":
                        objs.append(build_batched_rebar_cage(f"beam_y_rebar_f{f+1}_{wg.wing_id}_{round(x,1)}", (x, wg.cy, beam_z), (beam_b_m, wg.depth_m, beam_d_m), cover_m=0.035, bar_radius_m=0.015, design_forces=beam_design_forces))

            # True Wing Floor & Ceiling Slabs (never fills courtyards or L-voids!)
            slab_layer = "timber" if is_timber else "slabs"
            if f == 0:
                objs.append(prim_box(f"ground_slab_{wg.wing_id}", slab_layer, (wg.cx, wg.cy, super_base_z + slab_thk * 0.5), (wg.width_m, wg.depth_m, slab_thk)))
            objs.append(prim_box(f"floor_slab_f{f+1}_{wg.wing_id}", slab_layer, (wg.cx, wg.cy, z1 - slab_thk * 0.5), (wg.width_m, wg.depth_m, slab_thk)))
            if spec.layers.include_rebar_detail and not is_steel and not is_timber:
                objs.append(build_rebar_mat(f"slab_rebar_f{f+1}_{wg.wing_id}", (wg.cx, wg.cy, z1 - slab_thk * 0.5), (wg.width_m, wg.depth_m, slab_thk), cover_m=0.03, max_bars_per_dir=7))
            if profile.include_post_tensioned_slabs and (f == floors - 1 or f % 2 == 0):
                for ty_i in range(2):
                    ty = wg.cy + (-0.25 if ty_i == 0 else 0.25) * wg.depth_m
                    objs.append(prim_cylinder(f"pt_tendon_f{f+1}_{wg.wing_id}_{ty_i}", "pt_ducts", (wg.cx - wg.width_m * 0.46, ty, z1 - 0.10), (wg.cx + wg.width_m * 0.46, ty, z1 - 0.10), 0.055, quantity_included=False))

            # True Structural Exoskeleton Diagrid / Bracing / Connections
            if struct_sys == "diagrid_braced":
                for b_tag, by_v in (("s", ys[0]), ("n", ys[-1])):
                    for k in range(len(xs) - 1):
                        if (k + f) % 2 == 0:
                            objs.append(prim_cylinder(f"diagrid_{b_tag}_f{f+1}_{k}_a", "bracing", (xs[k], by_v, z0), (xs[k + 1], by_v, z1), 0.13))
                        else:
                            objs.append(prim_cylinder(f"diagrid_{b_tag}_f{f+1}_{k}_b", "bracing", (xs[k + 1], by_v, z0), (xs[k], by_v, z1), 0.13))
            elif is_steel and len(xs) >= 2 and w_idx == 0:
                if spec.layers.include_rebar_detail:
                    for bi_x, gx_j in enumerate((xs[0], xs[-1])):
                        dirs = ("e",) if bi_x == 0 else ("w",)
                        for d_tag, s_dir in (("e", 1.0) if "e" in dirs else ("w", -1.0),):
                            for gy_j in (ys[0], ys[-1]):
                                objs.extend(
                                    build_beam_column_connection(
                                        f"sconn_f{f+1}_{bi_x}_{round(gy_j,1)}_{d_tag}",
                                        (gx_j, gy_j, beam_z),
                                        "X",
                                        s_dir,
                                        steel_col_d * 0.5,
                                        steel_beam_d,
                                        steel_beam_bf,
                                        include_continuity_plates=(d_tag != "w" or len(dirs) == 1),
                                    )
                                )
                for b_tag, by_v in (("s", ys[0]), ("n", ys[-1])):
                    z_lo = z0 + (0.15 if f == 0 else 0.10)
                    z_hi = z1 - steel_beam_d * 0.5
                    objs.append(prim_cylinder(f"frame_xbrace_{b_tag}_f{f+1}_a", "bracing", (xs[0], by_v, z_lo), (xs[1], by_v, z_hi), 0.085))
                    objs.append(prim_cylinder(f"frame_xbrace_{b_tag}_f{f+1}_b", "bracing", (xs[1], by_v, z_lo), (xs[0], by_v, z_hi), 0.085))
                    if spec.layers.include_rebar_detail:
                        for g_tag, gx_g, gz_g in (
                            ("bl", xs[0] + 0.24, z_lo + 0.18),
                            ("br", xs[1] - 0.24, z_lo + 0.18),
                            ("tl", xs[0] + 0.24, z_hi - 0.18),
                            ("tr", xs[1] - 0.24, z_hi - 0.18),
                            ("mid", (xs[0] + xs[1]) * 0.5, (z_lo + z_hi) * 0.5),
                        ):
                            objs.append(
                                prim_box(
                                    f"frame_xbrace_gusset_{b_tag}_f{f+1}_{g_tag}",
                                    "gusset_plates",
                                    (gx_g, by_v, gz_g),
                                    (0.42, 0.022, 0.36),
                                    quantity_included=False,
                                    meta={"bracing_gusset": True, "steel_plate_kg": round(0.42 * 0.022 * 0.36 * STEEL_DENSITY_KG_M3, 1)},
                                )
                            )

            # Wing perimeter facades along exposed open_edges
            if spec.layers.include_outer_finishes and (spec.layers.include_glazing or shading_sides):
                for edge in wg.open_edges:
                    if edge in ("s", "n"):
                        ey = wg.cy + (-wg.depth_m * 0.5 if edge == "s" else wg.depth_m * 0.5)
                        ecx, span_e = wg.cx, wg.width_m
                    else:
                        ex = wg.cx + (-wg.width_m * 0.5 if edge == "w" else wg.width_m * 0.5)
                        ecx, ey, span_e = ex, wg.cy, wg.depth_m
                    _emit_facade_edge(
                        objs,
                        tag=f"fac_{wg.wing_id}_f{f+1}_{edge}",
                        edge=edge,
                        cx=ecx,
                        cy=ey,
                        span_m=span_e,
                        z0=z0,
                        floor_h=floor_h,
                        floor_idx=f,
                        facade_style=str(profile.facade_style or "mixed"),
                        shading_sides=shading_sides,
                        overhang_m=float(profile.overhang_m or 1.0),
                        include_balcony=profile.include_balconies,
                    )
                    if w_idx == 0 and edge in ("s", "n"):
                        sp_nm = f"spandrel_{'south' if edge == 's' else 'north'}_f{f+1}"
                        sp_y = ey + (-0.22 if edge == "s" else 0.22)
                        objs.append(prim_box(sp_nm, "cladding", (ecx, sp_y, z1 - 0.18), (span_e + 0.3, 0.18, 0.42)))

        # Cantilever raking struts under overhanging floors
        if profile.massing_style == "cantilever_overhang" and f == 0 and floors >= 2:
            over = max(2.2, float(profile.overhang_m or 3.0))
            for sy_v in (-d * 0.36, d * 0.36):
                objs.append(prim_cylinder(f"cantilever_raker_{round(sy_v,1)}", "bracing", (w * 0.24, sy_v, super_base_z + 0.2), (w * 0.5 + over * 0.72, sy_v, z1), 0.16))

        # Interior Acoustic Partitions & Room Corridors per Program (stopped below MEP ceiling plenum)
        if profile.include_interior_partitions and wings:
            beam_drop_est = max(0.58, (0.18 + steel_beam_d) if is_steel else (0.28 + beam_d_m * 0.5))
            part_h = round(min(floor_h - 0.26, max(1.50, floor_h - (beam_drop_est + 1.18))), 3)
            part_cz = round(z0 + part_h * 0.5, 4)
            for iw, mw in enumerate(wings[:2]):
                cor_off = min(mw.depth_m * 0.22, 2.2)
                if profile.program_type in ("hospital", "residential", "hotel", "school"):
                    for cside, cy_p in (("s", mw.cy - cor_off), ("n", mw.cy + cor_off)):
                        objs.append(prim_box(f"corridor_part_{iw}_{cside}_f{f+1}", "partitions", (mw.cx, cy_p, part_cz), (mw.width_m * 0.76, 0.14, part_h), quantity_included=False))
                    n_rooms = max(2, min(6, int(mw.width_m // 5.5)))
                    for ri in range(1, n_rooms):
                        rx = mw.cx - mw.width_m * 0.38 + (ri / n_rooms) * (mw.width_m * 0.76)
                        objs.append(prim_box(f"room_div_{iw}_s_f{f+1}_{ri}", "partitions", (rx, mw.cy - mw.depth_m * 0.39, part_cz), (0.14, max(1.2, mw.depth_m * 0.16), part_h), quantity_included=False))
                        objs.append(prim_box(f"room_div_{iw}_n_f{f+1}_{ri}", "partitions", (rx, mw.cy + mw.depth_m * 0.39, part_cz), (0.14, max(1.2, mw.depth_m * 0.16), part_h), quantity_included=False))
                elif iw == 0 and profile.program_type in ("office", "retail"):
                    objs.append(prim_box(f"office_spine_f{f+1}", "partitions", (mw.cx, mw.cy, part_cz), (mw.width_m * 0.52, 0.14, part_h), quantity_included=False))
        col_y_by_floor.append(sorted({round(py, 3) for _, py in placed_cols_floor}))

    # Podium terrace railings on step-back level
    if profile.massing_style == "podium_tower" and floors >= 2:
        podium_n = profile.podium_floors if profile.podium_floors is not None else max(1, min(2, floors - 1))
        if podium_n < floors:
            pz = super_base_z + podium_n * floor_h + 0.55
            for s_tag, pc, ps in (
                ("s", (0.0, -d * 0.5 + 0.15, pz), (w - 0.4, 0.08, 1.05)),
                ("w", (-w * 0.5 + 0.15, 0.0, pz), (0.08, d - 0.4, 1.05)),
                ("e", (w * 0.5 - 0.15, 0.0, pz), (0.08, d - 0.4, 1.05)),
            ):
                objs.append(prim_box(f"podium_terrace_rail_{s_tag}", "railings", pc, ps))

    # 4. Vertical Structural Shear Core, Elevator Core, Stairs & Site-Oriented Entry Canopy
    primary_w = last_wings[-1] if profile.massing_style == "podium_tower" else ground_wings[0]
    core_side = (sc.service_core_side or "").upper()
    core_dx = 0.0
    core_dy = 0.0
    if "W" in core_side:
        core_dx = -primary_w.width_m * 0.24
    elif "E" in core_side:
        core_dx = primary_w.width_m * 0.24
    if "S" in core_side:
        core_dy = -primary_w.depth_m * 0.22
    elif "N" in core_side:
        core_dy = primary_w.depth_m * 0.22
    core_cx = primary_w.cx + core_dx
    core_cy = primary_w.cy + core_dy
    total_sup_h = floors * floor_h

    if spec.layers.include_shear_core:
        core_w = min(4.2, max(2.4, primary_w.width_m * 0.18))
        core_d = min(4.2, max(2.4, primary_w.depth_m * 0.20))
        wall_t = 0.30
        core_cz = super_base_z + total_sup_h * 0.5
        objs.append(prim_box("shear_core_wall_n", "shear_core", (core_cx, core_cy + core_d * 0.5, core_cz), (core_w, wall_t, total_sup_h)))
        objs.append(prim_box("shear_core_wall_w", "shear_core", (core_cx - core_w * 0.5, core_cy, core_cz), (wall_t, core_d, total_sup_h)))
        objs.append(prim_box("shear_core_wall_e", "shear_core", (core_cx + core_w * 0.5, core_cy, core_cz), (wall_t, core_d, total_sup_h)))
        if spec.layers.include_rebar_detail and not is_steel and not is_timber:
            objs.append(build_rebar_mat("shear_core_rebar_n", (core_cx, core_cy + core_d * 0.5, core_cz), (core_w, wall_t, max(1.0, total_sup_h - 0.2)), cover_m=0.04, max_bars_per_dir=7))
            objs.append(build_rebar_mat("shear_core_rebar_w", (core_cx - core_w * 0.5, core_cy, core_cz), (wall_t, core_d, max(1.0, total_sup_h - 0.2)), cover_m=0.04, max_bars_per_dir=7))
            objs.append(build_rebar_mat("shear_core_rebar_e", (core_cx + core_w * 0.5, core_cy, core_cz), (wall_t, core_d, max(1.0, total_sup_h - 0.2)), cover_m=0.04, max_bars_per_dir=7))
    if spec.layers.include_stairs and floors >= 2:
        for f in range(floors):
            z0 = super_base_z + f * floor_h
            objs.append(prim_box(f"stair_flight_{f+1}", "stairs", (core_cx + min(3.0, primary_w.width_m * 0.18), core_cy, z0 + floor_h * 0.5), (3.8, 1.8, floor_h * 0.52), rotation_deg=(0.0, -28.0, 0.0)))

    # Site-Frontage Oriented Entry Canopy (always emitted on primaryFrontageSide)
    front_wing = ground_wings[0]
    front_side = (sc.primary_frontage_side or "S").upper()
    canopy_z = super_base_z + min(3.15, max(2.6, floor_h - 0.70))
    canopy_proj = 2.8
    canopy_off = 0.30 + canopy_proj * 0.5  # inner face 0.30 m outside perimeter column centerlines
    if front_side == "N":
        canopy_center = (front_wing.cx, d * 0.5 + canopy_off, canopy_z)
        canopy_size = (min(10.0, front_wing.width_m * 0.45), canopy_proj, 0.24)
    elif front_side == "E":
        canopy_center = (w * 0.5 + canopy_off, front_wing.cy, canopy_z)
        canopy_size = (canopy_proj, min(10.0, front_wing.depth_m * 0.45), 0.24)
    elif front_side == "W":
        canopy_center = (-w * 0.5 - canopy_off, front_wing.cy, canopy_z)
        canopy_size = (canopy_proj, min(10.0, front_wing.depth_m * 0.45), 0.24)
    else:
        canopy_center = (front_wing.cx, -d * 0.5 - canopy_off, canopy_z)
        canopy_size = (min(10.0, front_wing.width_m * 0.45), canopy_proj, 0.24)
    objs.append(prim_box("entry_canopy", "cantilevers", canopy_center, canopy_size))

    # 5. Architectural Roof Crown & Outer Site Plinth Protection / Drainage
    roof_z = super_base_z + total_sup_h
    _emit_roof_system(objs, spec, last_wings, roof_z, w, d)
    if spec.layers.include_outer_finishes:
        if not profile.include_stilts and not profile.include_basement:
            objs.append(prim_box("plinth_protection_apron", "blinding", (0.0, 0.0, 0.04), (w + 2.2, d + 2.2, 0.08), meta={"plinth_protection_apron": True}))
        fw0 = ground_wings[0]
        for c_tag, cx_s, cy_s in (("sw", -1.0, -1.0), ("se", 1.0, -1.0), ("nw", -1.0, 1.0), ("ne", 1.0, 1.0)):
            rx_p = fw0.cx + cx_s * (fw0.width_m * 0.5 + 0.18)
            ry_p = fw0.cy + cy_s * (fw0.depth_m * 0.5 + 0.18)
            objs.append(prim_cylinder(f"roof_downpipe_{c_tag}", "drainage", (rx_p, ry_p, super_base_z + 0.1), (rx_p, ry_p, roof_z + 0.22), 0.085, quantity_included=False, meta={"rainwater_downpipe": True}))

    # 6. Coordinated MEPF Networks inside ceiling plenums (strictly clear of columns, beam lines, core & stairs)
    mep_avoid_xy: list[tuple[float, float, float, float]] = [(gx, gy, 0.75, 0.75) for gx, gy in ground_col_xy]
    mep_beam_avoid_xy: list[tuple[float, float, float, float]] = []
    for xg in sorted({round(gx, 3) for gx, _ in ground_col_xy}):
        mep_beam_avoid_xy.append((xg, primary_w.cy, 0.36, primary_w.depth_m))
    for yg in sorted({round(gy, 3) for _, gy in ground_col_xy}):
        mep_beam_avoid_xy.append((primary_w.cx, yg, primary_w.width_m, 0.36))
    if spec.layers.include_shear_core:
        c_w_av = min(4.2, max(2.4, primary_w.width_m * 0.18))
        c_d_av = min(4.2, max(2.4, primary_w.depth_m * 0.20))
        mep_avoid_xy.append((core_cx, core_cy, c_w_av + 0.8, c_d_av + 0.8))
    if spec.layers.include_stairs and floors >= 2:
        mep_avoid_xy.append((core_cx + min(3.0, primary_w.width_m * 0.18), core_cy, 4.2, 2.2))
    for obj in objs:
        if obj.get("layer") == "partitions" and "center" in obj and "size" in obj:
            oc, osz = obj["center"], obj["size"]
            if oc[2] < super_base_z + floor_h:
                mep_avoid_xy.append((float(oc[0]), float(oc[1]), float(osz[0]) + 0.30, float(osz[1]) + 0.30))
    beam_clear_z = (
        super_base_z + floor_h - (0.18 + steel_beam_d)
        if is_steel
        else super_base_z + floor_h - (0.28 + beam_d_m * 0.5)
    )
    objs.extend(
        _convert_mepf_to_objects(
            spec,
            ground_wings[0],
            floors,
            floor_h,
            super_base_z,
            avoid_xy=mep_avoid_xy,
            beam_avoid_xy=mep_beam_avoid_xy,
            beam_clear_z=beam_clear_z,
            wings_by_floor=wings_by_floor,
            col_y_lines=sorted({round(gy, 3) for _, gy in ground_col_xy}),
            col_y_by_floor=col_y_by_floor,
        )
    )

    # 7. Apply parcel/solar site orientation rotation in local ENU XY
    rot_deg = float(dims.site_bearing_deg or 0.0)
    if abs(rot_deg) > 1e-3:
        rad = math.radians(rot_deg)
        c_ang, s_ang = math.cos(rad), math.sin(rad)

        def _rxy(px: float, py: float) -> tuple[float, float]:
            return (round(px * c_ang - py * s_ang, 4), round(px * s_ang + py * c_ang, 4))

        for obj in objs:
            if "center" in obj:
                nx, ny = _rxy(obj["center"][0], obj["center"][1])
                obj["center"][0] = nx
                obj["center"][1] = ny
                obj["rotation_z_deg"] = round(float(obj.get("rotation_z_deg") or 0.0) + rot_deg, 3)
                if "rotation_deg" in obj:
                    obj["rotation_deg"][2] = round(float(obj["rotation_deg"][2]) + rot_deg, 3)
            elif "start" in obj and "end" in obj:
                sx, sy = _rxy(obj["start"][0], obj["start"][1])
                ex, ey = _rxy(obj["end"][0], obj["end"][1])
                obj["start"][0], obj["start"][1] = sx, sy
                obj["end"][0], obj["end"][1] = ex, ey
            if isinstance((obj.get("metadata") or {}).get("batched_segments"), list):
                for seg in obj["metadata"]["batched_segments"]:
                    if "start" in seg and "end" in seg:
                        ssx, ssy, ssz = seg["start"]
                        eex, eey, eez = seg["end"]
                        seg["start"] = [*_rxy(ssx, ssy), ssz]
                        seg["end"] = [*_rxy(eex, eey), eez]

    return objs, {
        "floors": floors,
        "footprint_m": [w, d],
        "column_grid": [bx, by],
        "archetype": spec.archetype,
        "massing_style": str(profile.massing_style),
        "roof_style": str(profile.roof_style),
        "facade_style": str(profile.facade_style),
        "structural_system": struct_sys,
        "include_mepf": bool(profile.include_mepf),
        "wing_count": len(ground_wings),
        "site_bearing_deg": rot_deg,
        "solved_physics": phys,
        **({"mepf_physics": mepf_phys} if mepf_phys is not None else {}),
    }


def augment_industrial_shed(
    spec: UniversalStructuralSpec,
    objs: list[dict[str, Any]],
    derived: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Enrich PEB truss sheds / hangars with crane runway beams, solar PV, sawtooth skylights, or MEPF."""
    dims = spec.dimensions
    profile = spec.semantic_profile
    w = dims.width_m or dims.length_m or 36.0
    d = dims.depth_m or 22.0
    eave_h = dims.height_m or 8.5

    peb_phys = derived.get("solved_physics") or size_peb_portal_physics(
        span_m=max(w, d),
        bay_spacing_m=dims.bay_spacing_x_m or 6.0,
        eave_height_m=max(5.5, eave_h),
        wind_speed_ms=float(spec.wind_speed_ms or 44.0),
        soil_bearing_kpa=float(spec.soil_bearing_kpa or 200.0),
    )

    if profile.include_crane_runway:
        crane_z = round(eave_h * 0.74, 2)
        for s_tag, sy in (("s", -d * 0.44), ("n", +d * 0.44)):
            objs.append(prim_box(f"crane_runway_girder_{s_tag}", "girders", (0.0, sy, crane_z), (w * 0.96, 0.35, 0.55)))
            objs.append(prim_box(f"crane_rail_{s_tag}", "steel", (0.0, sy, crane_z + 0.32), (w * 0.96, 0.10, 0.10)))
        objs.append(prim_box("crane_bridge_trolley_girder", "girders", (w * 0.12, 0.0, crane_z + 0.72), (0.65, d * 0.88, 0.65)))
    if profile.roof_style == "sawtooth":
        _emit_roof_system(objs, spec, [WingRect("shed_main", 0.0, 0.0, w, d, ("s", "n", "w", "e"))], eave_h, w, d)
    elif profile.include_solar_canopy or "solar_bess" in profile.mepf_subsystems:
        for ri in range(3):
            py = -d * 0.25 + ri * (d * 0.25)
            for ci in range(4):
                px = -w * 0.32 + ci * (w * 0.21)
                objs.append(prim_box(f"shed_solar_pv_{ri}_{ci}", "solar_panels", (px, py, eave_h + 1.85), (2.4, 1.4, 0.06), rotation_deg=(-18.0, 0.0, 0.0), quantity_included=False))
    if profile.include_mepf:
        objs.extend(_convert_mepf_to_objects(spec, WingRect("shed_main", 0.0, 0.0, w, min(d, 20.0), ("s", "n", "w", "e")), 1, min(6.0, eave_h), 0.0))

    derived = {
        **derived,
        "roof_style": str(profile.roof_style),
        "facade_style": str(profile.facade_style),
        "include_crane_runway": bool(profile.include_crane_runway),
        "solved_physics": peb_phys,
    }
    return objs, derived
