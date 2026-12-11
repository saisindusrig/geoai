"""5-tier IFC4 (ISO-10303-21 STEP) exporter for StruvoCivil editable models."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.disclaimer import DISCLAIMER
from app.services.design.layer_taxonomy import classify_layer
from app.services.design.parametric_primitives import polygon_area_xy

TIER_LABELS = {
    "subsurface_foundation": "Subsurface & Foundation",
    "primary_structural_core": "Primary Structural Core",
    "internal_structural_detail": "Internal Structural Detail",
    "decks_slabs": "Decks & Slabs",
    "outer_envelope_finishes": "Outer Envelope & Civil Finishes",
}

MATERIAL_DENSITY_KG_M3 = {
    "concrete": 2400.0,
    "steel": 7850.0,
    "rebar": 7850.0,
    "asphalt": 2300.0,
    "earth": 1800.0,
    "glass": 2500.0,
}

MATERIAL_DISPLAY_NAMES = {
    "concrete": "Structural Concrete (M35 / M40)",
    "steel": "Structural Steel (E350 / Fe 490)",
    "rebar": "Thermo-Mechanically Treated Rebar (Fe 500D)",
    "asphalt": "Bituminous Asphalt Wearing Course",
    "earth": "Engineered Subgrade / Backfill",
    "glass": "Tempered Architectural Glazing",
}


def _ifc_guid() -> str:
    """Return a 22-character IFC compressed GUID."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
    val = uuid.uuid4().int
    out = []
    for _ in range(22):
        out.append(chars[val % 64])
        val //= 64
    return "".join(reversed(out))


def _escape_step(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "''")


def _deg_to_ifc_dms(deg_val: float) -> str:
    sign = -1 if deg_val < 0 else 1
    abs_deg = abs(deg_val)
    d = int(math.floor(abs_deg))
    rem_min = (abs_deg - d) * 60.0
    m = int(math.floor(rem_min))
    rem_sec = (rem_min - m) * 60.0
    s = int(math.floor(rem_sec))
    millionths = int(round((rem_sec - s) * 1_000_000))
    if millionths >= 1_000_000:
        millionths -= 1_000_000
        s += 1
    return f"({sign * d},{sign * m},{sign * s},{sign * millionths})"


def _classify_tier(comp: dict[str, Any]) -> str:
    tier = comp.get("structural_tier")
    if tier in TIER_LABELS:
        return str(tier)
    cat = str(comp.get("category", "")).lower()
    if any(k in cat for k in ("rebar", "pt_duct", "gusset", "bolt", "fastener", "shear_stud", "stiffener", "base_plate", "grout")):
        return "internal_structural_detail"
    if any(k in cat for k in ("pile", "footing", "raft", "plinth", "abutment", "wingwall", "blinding", "excav", "found", "grading")):
        return "subsurface_foundation"
    if any(k in cat for k in ("deck", "slab", "stair", "ramp", "cantilever")):
        return "decks_slabs"
    if any(k in cat for k in ("railing", "barrier", "asphalt", "road", "cladding", "glazing", "facade", "roof", "marking", "lighting", "drain", "pipe", "wall")):
        return "outer_envelope_finishes"
    return "primary_structural_core"


def _ifc_entity_for_component(tier: str, category: str) -> str:
    cat = category.lower()
    if tier == "subsurface_foundation":
        if "pile_cap" in cat or "footing" in cat or "raft" in cat or "plinth" in cat or "blinding" in cat:
            return "IFCFOOTING"
        if "pile" in cat:
            return "IFCPILE"
        if "abutment" in cat or "wingwall" in cat:
            return "IFCWALL"
        return "IFCFOOTING"
    if tier == "primary_structural_core":
        if "column" in cat or ("pier" in cat and "pier_cap" not in cat):
            return "IFCCOLUMN"
        if "beam" in cat or "girder" in cat or "pier_cap" in cat:
            return "IFCBEAM"
        if "shear" in cat or "core" in cat:
            return "IFCWALL"
        if "bearing" in cat or "expansion_joint" in cat:
            return "IFCBEARING"
        return "IFCMEMBER"
    if tier == "internal_structural_detail":
        if "pt_duct" in cat or "tendon" in cat:
            return "IFCTENDON"
        if "plate" in cat or "gusset" in cat or "stiffener" in cat:
            return "IFCPLATE"
        if "bolt" in cat or "fastener" in cat or "shear_stud" in cat:
            return "IFCMECHANICALFASTENER"
        if "grout" in cat:
            return "IFCFOOTING"
        return "IFCREINFORCINGBAR"
    if tier == "decks_slabs":
        if "stair" in cat:
            return "IFCSTAIR"
        if "ramp" in cat:
            return "IFCRAMP"
        return "IFCSLAB"
    # outer_envelope_finishes
    if "railing" in cat or "barrier" in cat:
        return "IFCRAILING"
    if "curtain" in cat or "glaz" in cat or "cladding" in cat or "facade" in cat:
        return "IFCCURTAINWALL"
    if "roof" in cat:
        return "IFCROOF"
    return "IFCCOVERING"


def _euler_xyz_axes(rot_deg: list[float] | tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return orthonormal (RefDirection u0, Axis u2) for R = Rz(rz) @ Ry(ry) @ Rx(rx)."""
    rx = math.radians(float(rot_deg[0]))
    ry = math.radians(float(rot_deg[1]))
    rz = math.radians(float(rot_deg[2]))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    u0 = (cz * cy, sz * cy, -sy)
    u2 = (cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx)
    return u0, u2


def _ortho_ref_dir(u2: tuple[float, float, float]) -> tuple[float, float, float]:
    """Choose a deterministic unit vector perpendicular to unit vector u2."""
    zx, zy, zz = u2
    if abs(zz) < 0.99:
        rx, ry, rz = -zy, zx, 0.0
    else:
        rx, ry, rz = 1.0, 0.0, -zx / (zz if abs(zz) > 1e-6 else 1.0)
    # Gram-Schmidt orthogonalization against u2
    dot = rx * zx + ry * zy + rz * zz
    rx -= dot * zx
    ry -= dot * zy
    rz -= dot * zz
    mag = math.sqrt(rx * rx + ry * ry + rz * rz)
    if mag < 1e-8:
        return (1.0, 0.0, 0.0)
    return (rx / mag, ry / mag, rz / mag)


def _transform_point(
    pt: list[float] | tuple[float, float, float],
    scale: list[float],
    rot_deg: list[float],
    pos: list[float],
) -> tuple[float, float, float]:
    """Match editable_model.py endpoint transform: scale -> Rx -> Ry -> Rz -> +pos."""
    x = float(pt[0]) * float(scale[0])
    y = float(pt[1]) * float(scale[1])
    z = float(pt[2]) * float(scale[2])
    rx = math.radians(float(rot_deg[0]))
    ry = math.radians(float(rot_deg[1]))
    rz = math.radians(float(rot_deg[2]))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    y1, z1 = y * cx - z * sx, y * sx + z * cx
    x2, z2 = x * cy + z1 * sy, -x * sy + z1 * cy
    x3, y3 = x2 * cz - y1 * sz, x2 * sz + y1 * cz
    return (float(pos[0]) + x3, float(pos[1]) + y3, float(pos[2]) + z2)


def _resolve_hex_and_alpha(comp: dict[str, Any], category: str) -> tuple[tuple[int, int, int], float]:
    spec = classify_layer(category)
    alpha = spec.rgba[3] / 255.0
    mat = comp.get("material")
    if isinstance(mat, dict):
        col = str(mat.get("color") or "").strip()
        if len(col) == 7 and col.startswith("#"):
            try:
                return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)), alpha
            except ValueError:
                pass
    return (spec.rgba[0], spec.rgba[1], spec.rgba[2]), alpha


def _component_world_z(comp: dict[str, Any]) -> float:
    geom = comp.get("geometry") or {}
    transform = comp.get("transform") or {}
    pos = transform.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
    if str(geom.get("kind", "box")) in ("cylinder", "sweep"):
        s = geom.get("start") or [0.0, 0.0, 0.0]
        e = geom.get("end") or [0.0, 0.0, 1.0]
        return float(pos[2]) + 0.5 * (float(s[2]) + float(e[2]))
    return float(pos[2])


def _plan_storeys(document: dict[str, Any], components: list[dict[str, Any]]) -> list[tuple[str, float]]:
    """Return ordered list of (storey_name, elevation_m) for IFCBUILDINGSTOREY spatial breakdown."""
    proj_type = str(document.get("project_type") or "").lower()
    gen_params = document.get("generator_parameters") or {}
    dims = gen_params.get("dimensions") if isinstance(gen_params.get("dimensions"), dict) else gen_params

    explicit_floors: set[int] = set()
    for c in components:
        m = c.get("metadata") or {}
        if isinstance(m.get("floor_index"), int):
            explicit_floors.add(int(m["floor_index"]))
        elif isinstance(m.get("floor"), int):
            explicit_floors.add(int(m["floor"]))

    floors_param = 0
    if isinstance(dims, dict):
        try:
            floors_param = int(dims.get("floors") or dims.get("num_floors") or 0)
        except (TypeError, ValueError):
            floors_param = 0

    if proj_type == "building" and (floors_param >= 2 or len(explicit_floors) >= 2):
        floor_h = 3.6
        if isinstance(dims, dict) and dims.get("floor_height_m"):
            try:
                floor_h = max(2.4, float(dims["floor_height_m"]))
            except (TypeError, ValueError):
                floor_h = 3.6
        n_floors = max(floors_param, (max(explicit_floors) + 1) if explicit_floors else 2)
        storeys: list[tuple[str, float]] = [("Foundation & Substructure", -1.5)]
        for fl in range(n_floors):
            label = "Level 0 (Ground Floor)" if fl == 0 else f"Level {fl}"
            storeys.append((label, round(fl * floor_h, 3)))
        storeys.append(("Roof & Parapet Level", round(n_floors * floor_h, 3)))
        return storeys

    return [("Datum Level 0", 0.0)]


def _assign_storey_index(comp: dict[str, Any], tier: str, storeys: list[tuple[str, float]]) -> int:
    if len(storeys) <= 1:
        return 0
    if tier == "subsurface_foundation":
        return 0
    meta = comp.get("metadata") or {}
    for key in ("floor_index", "floor"):
        if isinstance(meta.get(key), int):
            idx = 1 + int(meta[key])
            if 1 <= idx < len(storeys):
                return idx
    zc = _component_world_z(comp)
    if zc < -0.15:
        return 0
    best_idx = 1
    for idx in range(1, len(storeys)):
        if zc >= storeys[idx][1] - 0.35:
            best_idx = idx
    return best_idx


def generate_ifc(
    document: dict[str, Any],
    project_name: str = "StruvoCivil Project",
    revision_id: int | None = None,
    *,
    fallback_lat: float | None = None,
    fallback_lng: float | None = None,
    fallback_elev_m: float | None = None,
) -> bytes:
    """Export an editable-model document to valid IFC4 (ISO-10303-21 STEP) bytes."""
    origin = document.get("origin") or {}
    lat = float(origin.get("lat") or 0.0)
    lng = float(origin.get("lng") or 0.0)
    elev = float(origin.get("elevation_m") or 0.0)

    if abs(lat) < 1e-6 and abs(lng) < 1e-6:
        if fallback_lat is not None and fallback_lng is not None and (
            abs(float(fallback_lat)) > 1e-6 or abs(float(fallback_lng)) > 1e-6
        ):
            lat = float(fallback_lat)
            lng = float(fallback_lng)
        else:
            gp = document.get("generator_parameters") or {}
            if isinstance(gp, dict):
                glat = gp.get("lat") or gp.get("center_lat")
                glng = gp.get("lng") or gp.get("center_lng")
                if glat is not None and glng is not None:
                    try:
                        lat, lng = float(glat), float(glng)
                    except (TypeError, ValueError):
                        pass
    if abs(elev) < 1e-6 and fallback_elev_m is not None:
        elev = float(fallback_elev_m)

    components: list[dict[str, Any]] = [
        c for c in (document.get("components") or []) if c.get("visible", True)
    ]

    lines: list[str] = []
    next_id = 1

    def add(stmt: str) -> int:
        nonlocal next_id
        eid = next_id
        next_id += 1
        lines.append(f"#{eid}={stmt};")
        return eid

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    app_name = "StruvoCivil"
    desc = _escape_step(f"{DISCLAIMER} (Revision {revision_id or 'latest'})")

    # Core IFC4 owner / units / geometric context
    person = add("IFCPERSON($,$,'StruvoCivil Engineer',$,$,$,$,$)")
    org = add(f"IFCORGANIZATION($,'{app_name}',$,$,$)")
    p_and_o = add(f"IFCPERSONANDORGANIZATION(#{person},#{org},$)")
    app = add(f"IFCAPPLICATION(#{org},'4.0','{app_name}','StruvoCivil')")
    owner_hist = add(f"IFCOWNERHISTORY(#{p_and_o},#{app},$,.ADDED.,$,#{p_and_o},#{app},0)")

    origin_pt = add("IFCCARTESIANPOINT((0.,0.,0.))")
    dir_z = add("IFCDIRECTION((0.,0.,1.))")
    dir_x = add("IFCDIRECTION((1.,0.,0.))")
    world_axis = add(f"IFCAXIS2PLACEMENT3D(#{origin_pt},#{dir_z},#{dir_x})")
    context = add(
        f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{world_axis},$)"
    )
    sub_context = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,#{context},$,.MODEL_VIEW.,$)"
    )

    unit_len = add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
    unit_area = add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
    unit_vol = add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
    unit_mass = add("IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.)")
    units = add(f"IFCUNITASSIGNMENT((#{unit_len},#{unit_area},#{unit_vol},#{unit_mass}))")

    ifc_project = add(
        f"IFCPROJECT('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)}','{desc}',$,$,$,(#{context}),#{units})"
    )

    site_placement = add(f"IFCLOCALPLACEMENT($,#{world_axis})")
    ifc_site = add(
        f"IFCSITE('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Site',$,$,#{site_placement},$,$,.ELEMENT.,{_deg_to_ifc_dms(lat)},{_deg_to_ifc_dms(lng)},{elev:.3f},$,$)"
    )
    bldg_placement = add(f"IFCLOCALPLACEMENT(#{site_placement},#{world_axis})")
    ifc_building = add(
        f"IFCBUILDING('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Structure',$,$,#{bldg_placement},$,$,.ELEMENT.,$,$,$)"
    )

    storey_specs = _plan_storeys(document, components)
    storey_ids: list[int] = []
    storey_placements: list[int] = []
    storey_elements: list[list[int]] = []
    for st_name, st_elev in storey_specs:
        if abs(st_elev) < 1e-6:
            st_axis = world_axis
        else:
            st_pt = add(f"IFCCARTESIANPOINT((0.,0.,{st_elev:.4f}))")
            st_axis = add(f"IFCAXIS2PLACEMENT3D(#{st_pt},#{dir_z},#{dir_x})")
        st_pl = add(f"IFCLOCALPLACEMENT(#{bldg_placement},#{st_axis})")
        st_id = add(
            f"IFCBUILDINGSTOREY('{_ifc_guid()}',#{owner_hist},'{_escape_step(st_name)}',$,$,#{st_pl},$,$,.ELEMENT.,{st_elev:.3f})"
        )
        storey_ids.append(st_id)
        storey_placements.append(st_pl)
        storey_elements.append([])

    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_project},(#{ifc_site}))")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_site},(#{ifc_building}))")
    add(
        f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},({','.join(f'#{sid}' for sid in storey_ids)}))"
    )

    # Shared 2D profile origin + caches for compact STEP output
    prof_pt_2d = add("IFCCARTESIANPOINT((0.,0.))")
    prof_axis_2d = add(f"IFCAXIS2PLACEMENT2D(#{prof_pt_2d},$)")
    dir_cache: dict[tuple[float, float, float], int] = {
        (0.0, 0.0, 1.0): dir_z,
        (1.0, 0.0, 0.0): dir_x,
    }
    circle_prof_cache: dict[tuple[str, float], int] = {}
    rect_prof_cache: dict[tuple[str, float, float], int] = {}
    style_cache: dict[tuple[int, int, int, int], int] = {}
    material_elements: dict[str, list[int]] = {}

    def get_dir(vec: tuple[float, float, float]) -> int:
        key = (round(vec[0], 6), round(vec[1], 6), round(vec[2], 6))
        if key not in dir_cache:
            dir_cache[key] = add(f"IFCDIRECTION(({key[0]:.6f},{key[1]:.6f},{key[2]:.6f}))")
        return dir_cache[key]

    def get_circle_prof(label: str, radius: float) -> int:
        r_round = round(max(0.002, radius), 5)
        key = (label, r_round)
        if key not in circle_prof_cache:
            circle_prof_cache[key] = add(
                f"IFCCIRCLEPROFILEDEF(.AREA.,'{label}',#{prof_axis_2d},{r_round:.5f})"
            )
        return circle_prof_cache[key]

    def get_rect_prof(label: str, bx: float, by: float) -> int:
        rx_r = round(max(0.005, bx), 5)
        ry_r = round(max(0.005, by), 5)
        key = (label, rx_r, ry_r)
        if key not in rect_prof_cache:
            rect_prof_cache[key] = add(
                f"IFCRECTANGLEPROFILEDEF(.AREA.,'{label}',#{prof_axis_2d},{rx_r:.5f},{ry_r:.5f})"
            )
        return rect_prof_cache[key]

    def get_surface_style(rgb: tuple[int, int, int], alpha: float) -> int:
        a_byte = max(25, min(255, int(round(alpha * 255))))
        key = (rgb[0], rgb[1], rgb[2], a_byte)
        if key not in style_cache:
            col_id = add(
                f"IFCCOLOURRGB($,{rgb[0] / 255.0:.4f},{rgb[1] / 255.0:.4f},{rgb[2] / 255.0:.4f})"
            )
            transp = round(max(0.0, min(0.90, 1.0 - alpha)), 3)
            rend_id = add(
                f"IFCSURFACESTYLERENDERING(#{col_id},{transp:.3f},$,$,$,$,$,$,.NOTDEFINED.)"
            )
            hex_tag = f"Style_{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
            style_cache[key] = add(f"IFCSURFACESTYLE('{hex_tag}',.BOTH.,(#{rend_id}))")
        return style_cache[key]

    # 5 canonical tier spatial zones
    tier_elements: dict[str, list[int]] = {k: [] for k in TIER_LABELS}

    for comp in components:
        tier = _classify_tier(comp)
        category = str(comp.get("category", "structure"))
        name = _escape_step(str(comp.get("name") or comp.get("id") or category))
        mat_family = str(comp.get("material_family") or classify_layer(category).material_family or "concrete").lower()
        layer_group = str(comp.get("layer_group") or category)

        st_idx = _assign_storey_index(comp, tier, storey_specs)
        st_elev = storey_specs[st_idx][1]
        st_pl = storey_placements[st_idx]

        transform = comp.get("transform") or {}
        pos = transform.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        raw_rot = transform.get("rotation_deg") or comp.get("rotation_deg") or [
            0.0,
            0.0,
            float(comp.get("rotation_z_deg") or 0.0),
        ]
        rot_deg = [float(raw_rot[0]), float(raw_rot[1]), float(raw_rot[2])]
        raw_scale = transform.get("scale") or [1.0, 1.0, 1.0]
        scx, scy, scz = float(raw_scale[0]), float(raw_scale[1]), float(raw_scale[2])

        meta = comp.get("metadata") or {}
        geom_dict = comp.get("geometry") or {}
        params_dict = comp.get("parameters") or {}
        kind = str(geom_dict.get("kind") or comp.get("kind") or "box")
        section_label = _escape_step(str(meta.get("section_label") or category))

        batched_segments = meta.get("batched_segments") or comp.get("segments")
        solid_ids: list[int] = []
        vol_m3 = 0.0
        shape_kind = "rect"

        if isinstance(batched_segments, list) and len(batched_segments) > 0:
            # Multi-solid assembly (rebar cages with 135-deg hooks, M24 HSFG bolt clusters, headed Nelson shear studs)
            shape_kind = "batched_solids"
            pt = add(f"IFCCARTESIANPOINT(({px:.4f},{py:.4f},{pz - st_elev:.4f}))")
            axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{dir_z},#{dir_x})")
            local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

            for seg in batched_segments:
                if not isinstance(seg, dict):
                    continue
                if seg.get("kind") == "box":
                    sc = seg.get("center") or [px, py, pz]
                    ss = seg.get("size") or [0.04, 0.04, 0.04]
                    bx = max(0.005, float(ss[0]))
                    by = max(0.005, float(ss[1]))
                    bz = max(0.005, float(ss[2]))
                    srot = seg.get("rotation_deg") or [0.0, 0.0, float(seg.get("rotation_z_deg") or 0.0)]
                    su0, su2 = _euler_xyz_axes([float(srot[0]), float(srot[1]), float(srot[2])])
                    ox = (float(sc[0]) - px) - 0.5 * bz * su2[0]
                    oy = (float(sc[1]) - py) - 0.5 * bz * su2[1]
                    oz = (float(sc[2]) - pz) - 0.5 * bz * su2[2]
                    s_pt = add(f"IFCCARTESIANPOINT(({ox:.4f},{oy:.4f},{oz:.4f}))")
                    s_ax = add(f"IFCAXIS2PLACEMENT3D(#{s_pt},#{get_dir(su2)},#{get_dir(su0)})")
                    prof = get_rect_prof(section_label, bx, by)
                    solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{prof},#{s_ax},#{dir_z},{bz:.4f})"))
                    vol_m3 += bx * by * bz
                else:
                    s0 = seg.get("start") or [px, py, pz]
                    s1 = seg.get("end") or [px, py, pz + 0.04]
                    r = max(0.003, float(seg.get("radius_m") or 0.012))
                    dx = float(s1[0]) - float(s0[0])
                    dy = float(s1[1]) - float(s0[1])
                    dz = float(s1[2]) - float(s0[2])
                    seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                    if seg_len < 1e-4:
                        dx, dy, dz = 0.0, 0.0, 0.01
                        seg_len = 0.01
                    su2 = (dx / seg_len, dy / seg_len, dz / seg_len)
                    su0 = _ortho_ref_dir(su2)
                    ox = float(s0[0]) - px
                    oy = float(s0[1]) - py
                    oz = float(s0[2]) - pz
                    s_pt = add(f"IFCCARTESIANPOINT(({ox:.4f},{oy:.4f},{oz:.4f}))")
                    s_ax = add(f"IFCAXIS2PLACEMENT3D(#{s_pt},#{get_dir(su2)},#{get_dir(su0)})")
                    prof = get_circle_prof(section_label, r)
                    solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{prof},#{s_ax},#{dir_z},{seg_len:.4f})"))
                    vol_m3 += math.pi * r * r * seg_len

        if not solid_ids:
            if kind in ("cylinder", "sweep"):
                shape_kind = "circle"
                raw_s = geom_dict.get("start") or comp.get("start") or [0.0, 0.0, 0.0]
                raw_e = geom_dict.get("end") or comp.get("end") or [0.0, 0.0, 1.0]
                ws = _transform_point(raw_s, [scx, scy, scz], rot_deg, [px, py, pz])
                we = _transform_point(raw_e, [scx, scy, scz], rot_deg, [px, py, pz])
                dx, dy, dz = we[0] - ws[0], we[1] - ws[1], we[2] - ws[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz)
                if length < 1e-4:
                    dx, dy, dz = 0.0, 0.0, 0.05
                    length = 0.05
                u2 = (dx / length, dy / length, dz / length)
                u0 = _ortho_ref_dir(u2)
                mx = 0.5 * (ws[0] + we[0])
                my = 0.5 * (ws[1] + we[1])
                mz = 0.5 * (ws[2] + we[2])
                r = max(0.01, float(geom_dict.get("radius_m") or comp.get("radius_m") or 0.25) * max(scx, scy))

                pt = add(f"IFCCARTESIANPOINT(({mx:.4f},{my:.4f},{mz - st_elev:.4f}))")
                axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{get_dir(u2)},#{get_dir(u0)})")
                local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

                profile = get_circle_prof(section_label, r)
                solid_pt = add(f"IFCCARTESIANPOINT((0.,0.,{-length * 0.5:.4f}))")
                solid_axis = add(f"IFCAXIS2PLACEMENT3D(#{solid_pt},#{dir_z},#{dir_x})")
                solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{profile},#{solid_axis},#{dir_z},{length:.4f})"))
                vol_m3 = math.pi * r * r * length
            else:
                size = geom_dict.get("size") or comp.get("size") or [1.0, 1.0, 1.0]
                sx = max(0.02, float(size[0]) * scx)
                sy = max(0.02, float(size[1]) * scy)
                base_h = float(geom_dict.get("height_m") or comp.get("height_m") or size[2] or 1.0)
                sz = max(0.01, base_h * scz)

                u0, u2 = _euler_xyz_axes(rot_deg)
                pt = add(f"IFCCARTESIANPOINT(({px:.4f},{py:.4f},{pz - st_elev:.4f}))")
                axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{get_dir(u2)},#{get_dir(u0)})")
                local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

                footprint_xy = (
                    comp.get("footprint_xy")
                    or geom_dict.get("footprint_xy")
                    or params_dict.get("footprint_xy")
                )
                steel_profile = str(meta.get("steel_profile") or "").upper()

                if (
                    steel_profile == "I_SECTION"
                    and meta.get("depth_m") is not None
                    and meta.get("flange_w_m") is not None
                ):
                    shape_kind = "i_shape"
                    ow = max(0.04, float(meta["flange_w_m"]) * scx)
                    od = max(0.06, float(meta["depth_m"]) * scy)
                    tw = max(0.005, min(ow * 0.45, float(meta.get("web_thk_m") or (od * 0.045)) * scx))
                    tf = max(0.006, min(od * 0.40, float(meta.get("flange_thk_m") or (od * 0.075)) * scy))
                    fillet_r = round(min(tw, tf) * 0.5, 4)
                    profile = add(
                        f"IFCISHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{ow:.4f},{od:.4f},{tw:.4f},{tf:.4f},{fillet_r:.4f},$,$)"
                    )
                    area_m2 = (
                        float(meta["steel_area_m2"]) * scx * scy
                        if meta.get("steel_area_m2")
                        else (2.0 * ow * tf + max(0.005, od - 2.0 * tf) * tw)
                    )
                    vol_m3 = area_m2 * sz
                elif isinstance(footprint_xy, list) and len(footprint_xy) >= 3:
                    shape_kind = "polygon"
                    scaled_fp = [[float(pt_xy[0]) * scx, float(pt_xy[1]) * scy] for pt_xy in footprint_xy]
                    pt_ids = [
                        add(f"IFCCARTESIANPOINT(({p2[0]:.4f},{p2[1]:.4f}))")
                        for p2 in scaled_fp
                    ]
                    if (
                        abs(scaled_fp[0][0] - scaled_fp[-1][0]) > 1e-6
                        or abs(scaled_fp[0][1] - scaled_fp[-1][1]) > 1e-6
                    ):
                        pt_ids.append(pt_ids[0])
                    poly_id = add(f"IFCPOLYLINE(({','.join(f'#{pid}' for pid in pt_ids)}))")
                    profile = add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'{section_label}',#{poly_id})")
                    if meta.get("steel_area_m2"):
                        vol_m3 = float(meta["steel_area_m2"]) * scx * scy * sz
                    else:
                        poly_area = polygon_area_xy(scaled_fp)
                        vol_m3 = (poly_area if poly_area > 1e-6 else (sx * sy)) * sz
                else:
                    shape_kind = "rect"
                    profile = get_rect_prof(section_label, sx, sy)
                    vol_m3 = sx * sy * sz

                solid_pt = add(f"IFCCARTESIANPOINT((0.,0.,{-sz * 0.5:.4f}))")
                solid_axis = add(f"IFCAXIS2PLACEMENT3D(#{solid_pt},#{dir_z},#{dir_x})")
                solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{profile},#{solid_axis},#{dir_z},{sz:.4f})"))

        rgb, alpha = _resolve_hex_and_alpha(comp, category)
        style_id = get_surface_style(rgb, alpha)
        add(f"IFCSTYLEDITEM(#{solid_ids[0]},(#{style_id}),$)")

        density = MATERIAL_DENSITY_KG_M3.get(mat_family, 2400.0)
        weight_kg = vol_m3 * density

        solid_refs = ",".join(f"#{sid}" for sid in solid_ids)
        shape_rep = add(
            f"IFCSHAPEREPRESENTATION(#{sub_context},'Body','SweptSolid',({solid_refs}))"
        )
        prod_shape = add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{shape_rep}))")

        ifc_cls = _ifc_entity_for_component(tier, category)
        elem_id = add(
            f"{ifc_cls}('{_ifc_guid()}',#{owner_hist},'{name}','{_escape_step(category)}',$,#{local_pl},#{prod_shape},'{_escape_step(str(comp.get('id') or name))}')"
        )
        storey_elements[st_idx].append(elem_id)
        tier_elements[tier].append(elem_id)
        material_elements.setdefault(mat_family, []).append(elem_id)

        p_tier = add(f"IFCPROPERTYSINGLEVALUE('structural_tier',$,IFCTEXT('{_escape_step(tier)}'),$)")
        p_layer = add(f"IFCPROPERTYSINGLEVALUE('layer_group',$,IFCTEXT('{_escape_step(layer_group)}'),$)")
        p_mat = add(f"IFCPROPERTYSINGLEVALUE('material_family',$,IFCTEXT('{_escape_step(mat_family)}'),$)")
        p_vol = add(f"IFCPROPERTYSINGLEVALUE('volume_m3',$,IFCREAL({vol_m3:.4f}),$)")
        p_wt = add(f"IFCPROPERTYSINGLEVALUE('weight_kg',$,IFCREAL({weight_kg:.2f}),$)")
        pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'StruvoCivil_TierProperties',$,(#{p_tier},#{p_layer},#{p_mat},#{p_vol},#{p_wt}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{pset})")

        q_vol = add(f"IFCQUANTITYVOLUME('NetVolume',$,$,{vol_m3:.4f},$)")
        q_wt = add(f"IFCQUANTITYWEIGHT('GrossWeight',$,$,{weight_kg:.2f},$)")
        qset = add(
            f"IFCELEMENTQUANTITY('{_ifc_guid()}',#{owner_hist},'Pset_QuantityTakeOff',$,'StruvoCivil',(#{q_vol},#{q_wt}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{qset})")

        # Pset_StruvoCivil_Engineering: embeds section profile, steel area, governing code & utilization for Revit/Tekla/ETABS
        eng_props = [
            add(f"IFCPROPERTYSINGLEVALUE('SectionLabel',$,IFCTEXT('{section_label}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('SteelProfile',$,IFCTEXT('{_escape_step(str(meta.get('steel_profile') or shape_kind))}'),$)"),
        ]
        if meta.get("steel_area_m2") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('SteelAreaM2',$,IFCREAL({float(meta['steel_area_m2']):.5f}),$)"))
        if meta.get("bolt_count") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('BoltCount',$,IFCINTEGER({int(meta['bolt_count'])}),$)"))
        if meta.get("stud_count") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('ShearStudCount',$,IFCINTEGER({int(meta['stud_count'])}),$)"))
        if meta.get("utilization") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('UtilizationRatio',$,IFCREAL({float(meta['utilization']):.3f}),$)"))
        if meta.get("code_clause"):
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('GoverningCodeClause',$,IFCTEXT('{_escape_step(str(meta['code_clause']))}'),$)"))
        eng_pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'Pset_StruvoCivil_Engineering',$,({','.join(f'#{ep}' for ep in eng_props)}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{eng_pset})")

    for st_idx, elem_list in enumerate(storey_elements):
        if elem_list:
            refs = ",".join(f"#{eid}" for eid in elem_list)
            add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{storey_ids[st_idx]})")

    for mat_fam, elem_list in material_elements.items():
        if not elem_list:
            continue
        mat_label = _escape_step(MATERIAL_DISPLAY_NAMES.get(mat_fam, mat_fam.title()))
        mat_id = add(f"IFCMATERIAL('{mat_label}',$,'{_escape_step(mat_fam)}')")
        refs = ",".join(f"#{eid}" for eid in elem_list)
        add(f"IFCRELASSOCIATESMATERIAL('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{mat_id})")

    zone_ids: list[int] = []
    base_st_pl = storey_placements[0]
    for tier_key, tier_label in TIER_LABELS.items():
        zone_id = add(
            f"IFCSPATIALZONE('{_ifc_guid()}',#{owner_hist},'{_escape_step(tier_label)}','{_escape_step(tier_key)}',$,#{base_st_pl},$,$,.NOTDEFINED.)"
        )
        zone_ids.append(zone_id)
        if tier_elements[tier_key]:
            z_refs = ",".join(f"#{eid}" for eid in tier_elements[tier_key])
            add(f"IFCRELREFERENCEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({z_refs}),#{zone_id})")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},({','.join(f'#{z}' for z in zone_ids)}))")

    header = "\n".join([
        "ISO-10303-21;",
        "HEADER;",
        "FILE_DESCRIPTION(('ViewDefinition [CoordinationView_V2.0]'),'2;1');",
        f"FILE_NAME('{_escape_step(project_name)}.ifc','{now_iso}',('StruvoCivil'),('StruvoCivil'),'IFC4 Exporter','StruvoCivil','Preliminary');",
        "FILE_SCHEMA(('IFC4'));",
        "ENDSEC;",
        "DATA;",
    ])
    footer = "\nENDSEC;\nEND-ISO-10303-21;\n"
    return (header + "\n" + "\n".join(lines) + footer).encode("utf-8")
