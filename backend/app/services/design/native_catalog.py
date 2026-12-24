"""Native definitions shared by catalog previews, generated assemblies and exchanges."""

import math
import re

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_MakeVertex,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Sewing,
)
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol, BRepPrimAPI_MakeTorus
from OCP.GeomAPI import GeomAPI_PointsToBSpline
from OCP.collections import Array1_gp_Pnt
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Vec
from OCP.ShapeFix import ShapeFix_Solid
from OCP.TopAbs import TopAbs_SHELL
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from app.domain.universal_component import resolve_thread_pitch_mm
from app.domain.catalog_geometry import catalog_box_parts, wind_blade_sections
from .native_shapes import (
    X,
    Y,
    Z,
    ZERO,
    box,
    compound,
    cone,
    cut,
    cylinder,
    extrude,
    fuse,
    helix,
    hexagon,
    loft,
    prism,
    rod,
    rounded_path,
    sphere,
    swept_run,
    transform,
    tube,
)


def pattern(n, pitch):
    if not 1 <= n <= 512:
        raise ValueError("Pattern count outside 1–512")
    return [(i - (n - 1) / 2) * pitch for i in range(n)]


def rectangle(w, h, z):
    return [(a * w / 2, b * h / 2, z) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def along_x(shape, offset=ZERO):
    return transform(shape, offset, (90, 0, 90))


def hollow_box(w, h, length, wall):
    return cut(box(w, h, length), box(w - 2 * wall, h - 2 * wall, length + 2))


def i_outline(w, h, web, flange, z):
    if web >= w or flange * 2 >= h:
        raise ValueError("Web and flanges must fit the section")
    a, b, c, e = w / 2, h / 2, web / 2, h / 2 - flange
    return [
        (x, y, z)
        for x, y in [
            (-a, -b),
            (a, -b),
            (a, -e),
            (c, -e),
            (c, e),
            (a, e),
            (a, b),
            (-a, b),
            (-a, e),
            (-c, e),
            (-c, -e),
            (-a, -e),
        ]
    ]


def _grid_vertex_normals(pts: np.ndarray) -> np.ndarray:
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    normals = np.zeros((rows, cols, 3), dtype=float)
    fallback_n = np.array([0.0, 0.0, 1.0], dtype=float)
    for r in range(rows - 1):
        for c in range(cols - 1):
            p00, p01, p10, p11 = pts[r, c], pts[r, c + 1], pts[r + 1, c], pts[r + 1, c + 1]
            n1 = np.cross(p01 - p00, p11 - p00)
            n2 = np.cross(p11 - p00, p10 - p00)
            if float(np.linalg.norm(n1)) > 1e-6:
                normals[r, c] += n1
                normals[r, c + 1] += n1
                normals[r + 1, c + 1] += n1
            if float(np.linalg.norm(n2)) > 1e-6:
                normals[r, c] += n2
                normals[r + 1, c + 1] += n2
                normals[r + 1, c] += n2
    n_sum = normals.reshape(-1, 3).sum(axis=0)
    if float(np.linalg.norm(n_sum)) > 1e-6:
        fallback_n = n_sum / float(np.linalg.norm(n_sum))
        if fallback_n[2] < -0.15:
            normals = -normals
            fallback_n = -fallback_n
    for r in range(rows):
        for c in range(cols):
            mag = float(np.linalg.norm(normals[r, c]))
            normals[r, c] = (normals[r, c] / mag) if mag > 1e-6 else fallback_n
    return normals


def _shell_grid_with_detail(grid, thickness_mm, profile: str, cid: str, variant: str, g: dict):
    """Build watertight curved shell solid plus surface-conforming mullions, standing-seam ribs, or louver blades."""
    pts = np.asarray(grid, dtype=float)
    thk = max(20.0, float(thickness_mm))
    base_shell = grid_solid(pts, thk)
    if pts.ndim != 3 or pts.shape[0] < 2 or pts.shape[1] < 2:
        return base_shell

    normals = _grid_vertex_normals(pts)
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    bars = [base_shell]

    def _add_bar(pa: np.ndarray, pb: np.ndarray, na: np.ndarray, nb: np.ndarray, radius_mm: float, offset_mm: float) -> None:
        qa = pa + na * offset_mm
        qb = pb + nb * offset_mm
        seg = qb - qa
        seg_len = float(np.linalg.norm(seg))
        # Trim 0.8 mm at each end so adjacent battens do not weld into degree-4 non-manifold rings in GLB.
        eff_len = seg_len - 1.6
        if eff_len < 32.0 or radius_mm <= 1.0:
            return
        u_dir = seg / seg_len
        n_avg = na + nb
        n_norm = float(np.linalg.norm(n_avg))
        n_ref = (n_avg / n_norm) if n_norm > 1e-6 else np.array([0.0, 0.0, 1.0])
        side = np.cross(u_dir, n_ref)
        s_norm = float(np.linalg.norm(side))
        if s_norm < 1e-6:
            fallback = np.array([1.0, 0.0, 0.0]) if abs(u_dir[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            side = np.cross(u_dir, fallback)
            s_norm = float(np.linalg.norm(side))
        side /= s_norm
        up = np.cross(side, u_dir)
        up /= float(np.linalg.norm(up))
        hw = radius_mm
        hh = radius_mm * 0.85
        start = qa + u_dir * 0.8
        poly = BRepBuilderAPI_MakePolygon()
        for sx, sy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
            pt = start + side * sx + up * sy
            poly.Add(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        ext = u_dir * eff_len
        bars.append(BRepPrimAPI_MakePrism(face, gp_Vec(float(ext[0]), float(ext[1]), float(ext[2]))).Shape())

    is_louver = profile == "louver_screen" or cid == "arch_cladding_louvers" or "LOUVER" in (variant or "").upper()
    is_seam_roof = (
        profile == "roof_assembly"
        or cid == "arch_roofing_waterproof"
        or "SEAM" in (variant or "").upper()
    )

    if profile == "curtain_wall" or cid == "arch_curtain_wall":
        # Curved aluminum mullions along grid columns & transoms along grid rows (both outer & inner proud of glass)
        m_rad = 32.0
        t_rad = 26.0
        off = 0.5 * thk + m_rad * 0.55
        for c in range(cols):
            for r in range(rows - 1):
                _add_bar(pts[r, c], pts[r + 1, c], normals[r, c], normals[r + 1, c], m_rad, off)
        for r in range(rows):
            for c in range(cols - 1):
                _add_bar(pts[r, c], pts[r, c + 1], normals[r, c], normals[r, c + 1], t_rad, off * 0.85)
    elif is_louver:
        # Interpolated horizontal/sloped louver blades across the skylight/clerestory face
        n_blades = 4
        blade_r = 28.0
        off = 0.5 * thk + 26.0
        for b_i in range(1, n_blades + 1):
            frac = b_i / (n_blades + 1)
            r_pos = frac * (rows - 1)
            r0 = min(rows - 2, int(r_pos))
            alpha = r_pos - r0
            for c in range(cols - 1):
                pa = (1.0 - alpha) * pts[r0, c] + alpha * pts[r0 + 1, c]
                pb = (1.0 - alpha) * pts[r0, c + 1] + alpha * pts[r0 + 1, c + 1]
                na = (1.0 - alpha) * normals[r0, c] + alpha * normals[r0 + 1, c]
                nb = (1.0 - alpha) * normals[r0, c + 1] + alpha * normals[r0 + 1, c + 1]
                _add_bar(pa, pb, na, nb, blade_r, off)
    elif is_seam_roof:
        # Raised standing-seam zinc battens following arch curvature + intermediate seam subdivisions
        rib_r = 24.0
        off = 0.5 * thk + 22.0
        n_seams = max(cols, min(7, cols * 2 - 1))
        for s_i in range(n_seams):
            c_pos = (s_i / max(1, n_seams - 1)) * (cols - 1)
            c0 = min(cols - 2, int(c_pos))
            beta = c_pos - c0
            for r in range(rows - 1):
                pa = (1.0 - beta) * pts[r, c0] + beta * pts[r, c0 + 1]
                pb = (1.0 - beta) * pts[r + 1, c0] + beta * pts[r + 1, c0 + 1]
                na = (1.0 - beta) * normals[r, c0] + beta * normals[r + 1, c0]
                nb = (1.0 - beta) * normals[r, c0 + 1] + beta * normals[r + 1, c0 + 1]
                _add_bar(pa, pb, na, nb, rib_r, off)

    return compound(bars) if len(bars) > 1 else base_shell


def grid_solid(grid, thickness):
    """Ruled loft between equal-length, closed cross sections of a 3D shell/terrain grid.

    Offsets symmetrically along each grid vertex's smooth surface normal (falling back
    to +Z when degenerate) so both horizontal shells and steeply sloped/vertical folded
    plates or curtain walls produce valid closed solids.
    """
    pts = np.asarray(grid, dtype=float)
    if pts.ndim != 3 or pts.shape[0] < 2 or pts.shape[1] < 2:
        return box(1000.0, 1000.0, max(20.0, float(thickness)))
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    normals = np.zeros((rows, cols, 3), dtype=float)
    fallback_n = np.array([0.0, 0.0, 1.0], dtype=float)
    for r in range(rows - 1):
        for c in range(cols - 1):
            p00, p01, p10, p11 = pts[r, c], pts[r, c + 1], pts[r + 1, c], pts[r + 1, c + 1]
            n1 = np.cross(p01 - p00, p11 - p00)
            n2 = np.cross(p11 - p00, p10 - p00)
            if float(np.linalg.norm(n1)) > 1e-6:
                normals[r, c] += n1
                normals[r, c + 1] += n1
                normals[r + 1, c + 1] += n1
            if float(np.linalg.norm(n2)) > 1e-6:
                normals[r, c] += n2
                normals[r + 1, c + 1] += n2
                normals[r + 1, c] += n2
    n_sum = normals.reshape(-1, 3).sum(axis=0)
    if float(np.linalg.norm(n_sum)) > 1e-6:
        fallback_n = n_sum / float(np.linalg.norm(n_sum))
    for r in range(rows):
        for c in range(cols):
            mag = float(np.linalg.norm(normals[r, c]))
            normals[r, c] = (normals[r, c] / mag) if mag > 1e-6 else fallback_n

    half_t = 0.5 * max(10.0, float(thickness))
    top = pts + half_t * normals
    bot = pts - half_t * normals

    # Build a guaranteed watertight, BRepCheck-valid closed solid from sewn planar triangles
    # (top skin + reversed bottom skin + 4-sided closed perimeter rim — exact parity with GLB/Three.js).
    sew = BRepBuilderAPI_Sewing(1e-2)

    def _add_tri(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> None:
        if float(np.linalg.norm(np.cross(b - a, c - a))) <= 1e-3:
            return
        poly = BRepBuilderAPI_MakePolygon(
            gp_Pnt(float(a[0]), float(a[1]), float(a[2])),
            gp_Pnt(float(b[0]), float(b[1]), float(b[2])),
            gp_Pnt(float(c[0]), float(c[1]), float(c[2])),
            True,
        )
        if not poly.IsDone():
            return
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if face.IsDone():
            sew.Add(face.Face())

    # Top and bottom skins
    for r in range(rows - 1):
        for c in range(cols - 1):
            _add_tri(top[r, c], top[r, c + 1], top[r + 1, c + 1])
            _add_tri(top[r, c], top[r + 1, c + 1], top[r + 1, c])
            _add_tri(bot[r, c], bot[r + 1, c + 1], bot[r, c + 1])
            _add_tri(bot[r, c], bot[r + 1, c], bot[r + 1, c + 1])

    # 4 perimeter rim strips closing top to bottom
    for c in range(cols - 1):
        _add_tri(top[0, c], bot[0, c], bot[0, c + 1])
        _add_tri(top[0, c], bot[0, c + 1], top[0, c + 1])
        _add_tri(top[rows - 1, c], top[rows - 1, c + 1], bot[rows - 1, c + 1])
        _add_tri(top[rows - 1, c], bot[rows - 1, c + 1], bot[rows - 1, c])
    for r in range(rows - 1):
        _add_tri(top[r, 0], top[r + 1, 0], bot[r + 1, 0])
        _add_tri(top[r, 0], bot[r + 1, 0], bot[r, 0])
        _add_tri(top[r, cols - 1], bot[r, cols - 1], bot[r + 1, cols - 1])
        _add_tri(top[r, cols - 1], bot[r + 1, cols - 1], top[r + 1, cols - 1])

    sew.Perform()
    sewed = sew.SewedShape()
    exp = TopExp_Explorer(sewed, TopAbs_SHELL)
    if exp.More():
        shell = TopoDS.Shell(exp.Current())
        ms = BRepBuilderAPI_MakeSolid(shell)
        if ms.IsDone():
            fixer = ShapeFix_Solid(ms.Solid())
            fixer.Perform()
            return fixer.Solid()
    # Fallback to uniform-normal ruled loft if sewing did not produce a single shell
    sections = []
    for r in range(rows):
        upper = [tuple(float(v) for v in (pts[r, c] + half_t * fallback_n)) for c in range(cols)]
        lower = [tuple(float(v) for v in (pts[r, c] - half_t * fallback_n)) for c in range(cols - 1, -1, -1)]
        sections.append(upper + lower)
    return loft(sections)


class CatalogSolid:
    def __init__(self, recipe):
        self.recipe = recipe
        self.profile = recipe["profile"]
        self.g = recipe["dimensions"]
        self.variant = recipe["variant"].upper()
        self.cid = recipe["catalog"]
        self.notes = []
        self.length = self.g.get("length_mm", 0)
        self.section = None
        self.anchors = {}
        self.analytic = None
        self.winding = None
        self.winding_axis = None
        self.base = None

    def default(self, key, value):
        if key in self.g:
            return self.g[key]
        self.notes.append(f"Generic {key} = {value:g}")
        return value

    def fastener(self, d, length):
        g, p, v = self.g, self.profile, self.variant
        pitch = resolve_thread_pitch_mm(d, g.get("thread_pitch_mm"))
        if p not in ("shear_stud", "rivet", "nail") and not g.get("thread_pitch_mm"):
            self.notes.append(f"Generic coarse pitch {pitch:g} mm")
        if p in ("hex_nut", "lock_nut", "channel_nut"):
            self.notes.append("Generic chamfered tap bore, internal thread represented at minor diameter")
        head = g.get("head_width_mm", 1.55 * d)
        hh = g.get("head_height_mm", 0.65 * d)
        if p in ("hex_nut", "lock_nut", "channel_nut"):
            h = g["nut_height_mm"]
            base = box(head, head * 0.78, h) if "STRUT" in v else hexagon(head, h)
            bore = self.default("inner_diameter_mm", d - 1.08 * pitch) / 2
            if not 0 < bore < head / 2:
                raise ValueError("Nut bore is outside the head")
            base = cut(base, cylinder(bore, h + 2))
            for side in (-1, 1):
                bevel = cone(
                    bore,
                    bore + pitch * 0.45,
                    pitch * 0.55,
                    (0, 0, side * (h / 2 - pitch * 0.25)),
                    (0, 0, side),
                )
                base = cut(base, bevel)
            return base
        parts = []
        if p in ("shear_stud", "rivet", "nail"):
            tip = 1.6 * d if "NAIL" in v else 0
            parts.append(cylinder(d / 2, length - tip, (0, 0, tip / 2)))
            if tip:
                parts.append(cone(0, d / 2, tip, (0, 0, (tip - length) / 2)))
        else:
            thread = self.default(
                "thread_length_mm",
                length if p in ("screw", "threaded_rod", "socket_screw") else min(length, 2 * d + 6),
            )
            if not pitch < thread <= length:
                raise ValueError("Thread length must fit the shaft and exceed one pitch")
            root = max(0.28 * d, d / 2 - 0.613435 * pitch)
            self.notes.append("Generic trapezoidal thread flanks with 14% pitch crest")
            parts.append(cylinder(root, thread, (0, 0, (thread - length) / 2)))
            self.winding = (root, pitch, thread - 0.8 * pitch, -length / 2 + 0.4 * pitch, d / 2, None)
            if p != "threaded_rod":
                parts.append(helix(root, pitch, thread - 0.8 * pitch, -length / 2 + 0.4 * pitch, crest=d / 2))
            if length > thread:
                parts.append(cylinder(d / 2, length - thread, (0, 0, thread / 2)))
        if p == "threaded_rod":
            self.base = compound(parts)
            return compound(
                [self.base, helix(root, pitch, thread - 0.8 * pitch, -length / 2 + 0.4 * pitch, crest=d / 2)]
            )
        self.winding = None
        if p == "anchor_bolt" and v.endswith(("-J", "-L")):
            bend = self.default("bend_radius_mm", 2.5 * d)
            points = [(0, 0, length / 2), (0, 0, length / 2 + bend), (5 * d, 0, length / 2 + bend)]
            if v.endswith("-J"):
                points.append((5 * d, 0, length / 2 - bend))
            hook, extra = swept_run(points, bend, d / 2)
            self.length += extra
            if length > thread:
                # Fuse shank and hook so the coplanar cap ring at z = +length/2 does not create degree-4 GLB edges.
                shank_hook = fuse(parts.pop(), hook)
                return compound([*parts, shank_hook])
            return compound([*parts, hook])
        center = (0, 0, (length + hh) / 2)
        if p == "socket_screw":
            cap = cut(cylinder(head / 2, hh, center), hexagon(0.8 * d, 0.65 * hh, length / 2 + 0.8 * hh))
            self.notes.append("Generic socket across flats 0.8d")
        elif p == "screw" and not any(s in self.cid for s in ("coach", "roofing", "tapcon")):
            cap = cone(d / 2, head / 2, hh, center)
            for rotation in (0, 90):
                cap = cut(
                    cap,
                    transform(
                        box(0.58 * head, 0.115 * head, 0.6 * hh),
                        (0, 0, length / 2 + 0.8 * hh),
                        (0, 0, rotation),
                    ),
                )
            self.notes.append("Generic cruciform recess")
        elif p in ("shear_stud", "rivet", "nail", "tc_bolt") or "CARRIAGE" in v:
            cap = cylinder(head / 2, hh, center)
        else:
            bevel = min(hh * 0.18, head * 0.09)
            cap = BRepAlgoAPI_Common(
                hexagon(head, hh, center[2]), cone(head * 0.49 + hh, head * 0.49, hh, center)
            ).Shape()
            if "FLANGE" in v or "roofing" in self.cid:
                cap = fuse(
                    cap,
                    cylinder(
                        g.get("outer_diameter_mm", head * 1.35) / 2, bevel, (0, 0, length / 2 + bevel / 2)
                    ),
                )
        return compound([*parts, cap])

    def plate(self, w, h, t):
        g = self.g
        count = g.get("bolt_count", 0)
        rows = g.get("hole_rows", math.ceil(count / 2))
        cols = g.get("hole_cols", 2)
        vent_dia = float(g.get("vent_hole_dia_mm") or 0.0)
        has_vent = 0.0 < vent_dia < min(w, h) * 0.5
        if not rows:
            if has_vent:
                self.analytic = (w * h - math.pi * (vent_dia / 2) ** 2) * t
                return cut(box(w, h, t), cylinder(vent_dia / 2, t + 2, (0, 0, 0)))
            return box(w, h, t)
        bolt = re.search(r"M(\d+)$", self.variant)
        diameter = self.default("hole_dia_mm", float(bolt[1]) + 2 if bolt else min(22, w * 0.18))
        px = self.default("pitch_x_mm", 0.6 * w / max(1, cols - 1))
        py = self.default("pitch_y_mm", 0.68 * h / max(1, rows - 1))
        if (
            self.variant == "400X400X20-3X2"
            and (px, py) == (120, 240)
            and g.get("dimension_source") != "custom"
        ):
            px, py = py, px
            self.notes.append("Legacy plate catalog correction: X pitch 240 mm, Y pitch 120 mm")
        if (
            rows * cols > 256
            or (cols - 1) * px + diameter >= w
            or (rows - 1) * py + diameter >= h
            or (rows > 1 and py <= diameter)
            or (cols > 1 and px <= diameter)
        ):
            raise ValueError("Holes overlap or break the plate edge")
        tools = []
        min_center_dist = float("inf")
        for i, y in enumerate(pattern(rows, py), 1):
            for j, x in enumerate(pattern(cols, px), 1):
                if count and len(tools) >= count and "hole_rows" not in g:
                    break
                min_center_dist = min(min_center_dist, math.hypot(x, y))
                tools.append(cylinder(diameter / 2, t + 2, (x, y, 0)))
                for side, z in (("top", t / 2), ("bot", -t / 2)):
                    self.anchors[f"hole-r{i}c{j}-{side}"] = [x / 1000, y / 1000, z / 1000]
        hole_area = len(tools) * math.pi * (diameter / 2) ** 2
        if has_vent and min_center_dist > (vent_dia + diameter) * 0.5 + 1.0:
            tools.append(cylinder(vent_dia / 2, t + 2, (0, 0, 0)))
            hole_area += math.pi * (vent_dia / 2) ** 2
        self.analytic = (w * h - hole_area) * t
        return cut(box(w, h, t), compound(tools))

    def section_member(self, w, h, length, t):
        g, p = self.g, self.profile
        w = g.get("flange_width_mm", w)
        web = self.default("web_thickness_mm", t if "thickness_mm" in g else 0.06 * w)
        flange = g.get("flange_thickness_mm", web)
        radius = float(g.get("root_radius_mm", 0) or 0)
        r2_raw = max(0.0, float(g.get("toe_radius_mm") or 0.0))
        taper_deg = max(0.0, min(15.0, float(g.get("flange_taper_deg") or 0.0)))
        z = -length / 2
        if p == "tapered_peb":
            return loft(
                [
                    i_outline(w, g["start_depth_mm"], web, flange, z),
                    i_outline(w, g["end_depth_mm"], web, flange, -z),
                ]
            )
        corner_radii = radius
        if p in ("i_section", "h_section", "castellated_beam", "plate_girder"):
            if taper_deg <= 1e-5 and r2_raw <= 1e-3:
                outline = i_outline(w, h, web, flange, z)
                corners = {3, 4, 9, 10}
            else:
                a, b, c = w / 2, h / 2, web / 2
                tan_t = math.tan(math.radians(taper_deg))
                x_mid = 0.5 * (a + c)
                tf_tip = max(2.0, flange - (a - x_mid) * tan_t)
                tf_root = min(b * 0.9, flange - (c - x_mid) * tan_t)
                r2 = min(r2_raw, tf_tip * 0.45, (a - c) * 0.4)
                r1 = min(radius, (b - tf_root) * 0.45, (a - c) * 0.45)
                outline = [
                    (x, y, z)
                    for x, y in [
                        (-a, -b), (a, -b), (a, -b + tf_tip), (c, -b + tf_root),
                        (c, b - tf_root), (a, b - tf_tip), (a, b), (-a, b),
                        (-a, b - tf_tip), (-c, b - tf_root), (-c, -b + tf_root), (-a, -b + tf_tip),
                    ]
                ]
                corner_radii = {3: r1, 4: r1, 9: r1, 10: r1, 2: r2, 5: r2, 8: r2, 11: r2}
                corners = set(corner_radii.keys())
        else:
            a, b = w / 2, h / 2
            if p == "l_angle":
                points = [(-a, -b), (a, -b), (a, -b + web), (-a + web, -b + web), (-a + web, b), (-a, b)]
                corners = {3}
            elif p == "t_section":
                points = [
                    (-a, b),
                    (a, b),
                    (a, b - flange),
                    (web / 2, b - flange),
                    (web / 2, -b),
                    (-web / 2, -b),
                    (-web / 2, b - flange),
                    (-a, b - flange),
                ]
                corners = {3, 6}
            elif p == "z_purlin":
                lip = min(h * 0.4, max(2 * web, self.default("lip_mm", 20)))
                points = [
                    (-w, -b + lip),
                    (-w, -b),
                    (web / 2, -b),
                    (web / 2, b - web),
                    (w - web, b - web),
                    (w - web, b - lip),
                    (w, b - lip),
                    (w, b),
                    (-web / 2, b),
                    (-web / 2, -b + web),
                    (-w + web, -b + web),
                    (-w + web, -b + lip),
                ]
                corners = {2, 8}
            else:
                if taper_deg <= 1e-5 and r2_raw <= 1e-3:
                    points = [
                        (-a, -b),
                        (a, -b),
                        (a, -b + flange),
                        (-a + web, -b + flange),
                        (-a + web, b - flange),
                        (a, b - flange),
                        (a, b),
                        (-a, b),
                    ]
                    corners = {3, 4}
                else:
                    tan_t = math.tan(math.radians(taper_deg))
                    tf_tip = max(2.0, flange - a * tan_t)
                    tf_root = min(b * 0.9, flange - (-a + web) * tan_t)
                    r2 = min(r2_raw, tf_tip * 0.45, (w - web) * 0.4)
                    r1 = min(radius, (b - tf_root) * 0.45, (w - web) * 0.45)
                    points = [
                        (-a, -b), (a, -b), (a, -b + tf_tip), (-a + web, -b + tf_root),
                        (-a + web, b - tf_root), (a, b - tf_tip), (a, b), (-a, b),
                    ]
                    corner_radii = {3: r1, 4: r1, 2: r2, 5: r2}
                    corners = set(corner_radii.keys())
            outline = [(x, y, z) for x, y in points]
        wire, _, _ = rounded_path(outline, corner_radii, True, corners)
        shape = extrude(wire, length)
        if p == "castellated_beam":
            pitch = self.default("opening_pitch_mm", h)
            diameter = self.default("web_hole_dia_mm", 0.6 * h)
            if diameter >= min(pitch, h - 2 * flange) or length < diameter:
                raise ValueError("Web opening exceeds clear depth or pitch")
            holes = [
                cylinder(diameter / 2, web + 2, (0, 0, k), X)
                for k in pattern(max(1, int(length / pitch)), pitch)
            ]
            return cut(shape, compound(holes))
        if p == "plate_girder":
            pitch = self.default("stiffener_spacing_mm", 1.5 * h)
            stiffeners = [
                box((w - web) / 2, h - 2 * flange, web, (sign * (w + web) / 4, 0, k))
                for k in pattern(max(1, int(length / pitch)), pitch)
                for sign in (-1, 1)
            ]
            return compound([shape, *stiffeners])
        self.section = length
        return shape

    def bar(self, d, w, h, length):
        g, p, v = self.g, self.profile, self.variant
        pts = g.get("centerline_m")
        closed = False
        if pts:
            pts = np.array(pts) * 1000
            if len(pts) > 3 and np.allclose(pts[0], pts[-1]):
                closed = True
                pts = pts[:-1]
        elif p == "stirrup":
            if "DIA" in v.upper():
                rh = max(0.12 * w, (min(w, h) - d) * 0.5)
                pts = [(0.0, -rh, 0.0), (rh, 0.0, 0.0), (0.0, rh, 0.0), (-rh, 0.0, 0.0)]
            else:
                pts = rectangle(w - d, h - d, 0)
            closed = True
        elif p in ("l_bar", "u_bar", "cranked_bar"):
            dims = re.search(r"-(\d+)[xX](\d+)", v)
            a, b = (float(dims[1]), float(dims[2])) if dims else (max(600.0, 0.6 * length), max(250.0, 0.25 * length))
            if v.upper().startswith("U") or p == "u_bar":
                pts = [(-a / 2, b / 2, 0), (-a / 2, -b / 2, 0), (a / 2, -b / 2, 0), (a / 2, b / 2, 0)]
            elif "CRANK" in v.upper() or p == "cranked_bar":
                span_c = a if dims else max(1800.0, length)
                rise_c = min(b, span_c * 0.35)
                pts = [
                    (-span_c * 0.5, 0, -rise_c * 0.5),
                    (-rise_c * 0.5, 0, -rise_c * 0.5),
                    (rise_c * 0.5, 0, rise_c * 0.5),
                    (span_c * 0.5, 0, rise_c * 0.5),
                ]
            else:
                pts = [(-a / 2, 0, -b * 0.4), (a / 2, 0, -b * 0.4), (a / 2, 0, b * 0.6)]
        elif p == "bar_chair":
            pts = [
                (-w / 2, 0, -h / 2),
                (-w / 4, 0, -h / 2),
                (-w / 4, 0, h / 2),
                (w / 4, 0, h / 2),
                (w / 4, 0, -h / 2),
                (w / 2, 0, -h / 2),
            ]
        else:
            pts = [(-length / 2, 0, 0), (length / 2, 0, 0)]
        bend = self.default("bend_radius_mm", g.get("mandrel_factor", 2.5) * d) if len(pts) > 2 else 0
        if p == "pt_tendon":
            normal = np.subtract(pts[1], pts[0], dtype=float)
            normal /= np.linalg.norm(normal)
            u = np.cross(Z if abs(normal[2]) < 0.99 else X, normal)
            u /= np.linalg.norm(u)
            parts = []
            n = g.get("strand_count", 1)
            if n > 128:
                raise ValueError("Too many strands")
            strand, self.length = swept_run(pts, bend, d / 2)
            self.analytic = n * math.pi * (d / 2) ** 2 * self.length
            self.notes.append(
                "Generic square strand bundle, parallel paths translated from the tendon centreline"
            )
            columns = math.ceil(math.sqrt(n))
            coords = np.array([(i % columns, i // columns) for i in range(n)], dtype=float)
            coords -= coords.mean(axis=0)
            for a, b in coords:
                offset = a * d * u + b * d * np.cross(normal, u)
                parts.append(transform(strand, offset))
            return compound(parts)
        shape, self.length = swept_run(pts, bend, d / 2, closed=closed)
        self.analytic = math.pi * (d / 2) ** 2 * self.length
        if not closed:
            self.anchors.update(
                {"bar-start": list(np.array(pts[0]) / 1000), "bar-end": list(np.array(pts[-1]) / 1000)}
            )
        return shape

    def route(self, w, h, length, d):
        g, p = self.g, self.profile
        points = np.array(g.get("centerline_m", [(-length / 2000, 0, 0), (length / 2000, 0, 0)])) * 1000
        wall = self.default("wall_thickness_mm", 0.05 * d)
        rectangular = p in ("mep_duct_rect", "mep_cable_tray")
        w, h = g.get("duct_width_mm", w), g.get("duct_height_mm", h)
        if 2 * wall >= (min(w, h) if rectangular else d):
            raise ValueError("Wall thickness closes the passage")
        bend = (
            self.default("elbow_radius_mm", 1.5 * (max(w, h) if rectangular else d)) if len(points) > 2 else 0
        )
        if p == "mep_cable_tray" and len(points) == 2:
            run = cut(
                box(w, h, math.dist(*points)), box(w - 2 * wall, h, math.dist(*points) + 2, (0, wall, 0))
            )
            direction = points[1] - points[0]
            yaw = math.degrees(math.atan2(direction[1], direction[0]))
            tilt = math.degrees(math.atan2(direction[2], math.hypot(*direction[:2])))
            self.length = math.dist(*points)
            return transform(along_x(run), np.mean(points, axis=0), (0, -tilt, yaw))
        if rectangular:
            shape, self.length = swept_run(points, bend, 0, wall, rectangular=(w, h))
            self.analytic = (w * h - (w - 2 * wall) * (h - 2 * wall)) * self.length
            return shape
        shape, self.length = swept_run(points, bend, d / 2, d / 2 - wall)
        self.analytic = math.pi * (d - wall) * wall * self.length
        count = g.get("flange_count", 0)
        if count:
            if count > 2:
                raise ValueError("Only end flanges are supported on a single run")
            self.analytic = None
            parts = [shape]
            for i, j in [(0, 1), (-1, -2)][:count]:
                v = points[j] - points[i]
                v /= np.linalg.norm(v)
                parts.append(tube(0.78 * d, 0.5 * d, 0.1 * d, points[i] + v * 0.05 * d, v))
            self.notes.append("Generic flange OD 1.56d, thickness 0.1d")
            return compound(parts)
        return shape

    def architecture(self, w, h, t, length):
        g, p, v = self.g, self.profile, self.variant
        if p in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel", "roof_assembly", "louver_screen"):
            if p in ("curtain_wall", "cladding_panel", "roof_assembly", "louver_screen") and g.get("shell_grid"):
                return _shell_grid_with_detail(np.array(g["shell_grid"]) * 1000, max(20.0, t), p, self.cid, v, g)
            if p == "roof_assembly":
                if "GUTTER" in v:
                    wall = max(2.0, min(10.0, min(w, t) * 0.04))
                    gutter = cut(
                        box(w, h, t),
                        box(max(10.0, w - 2 * wall), h + 2.0, max(10.0, t - wall + 2.0), (0, 0, wall * 0.5 + 1.0)),
                    )
                    return transform(gutter, rotation=(0, g.get("roof_pitch_deg", 0), 0))
                if "SEAM" in v:
                    n_ribs = max(3, min(10, int((w / 1000.0) / 0.25)))
                    rib_h = t * 0.45
                    ribs = [
                        box(25.0, h, rib_h, (-0.45 * w + (ri / max(1, n_ribs - 1)) * (0.9 * w), 0.0, 0.5 * t + 0.5 * rib_h))
                        for ri in range(n_ribs)
                    ]
                    return transform(compound([box(w, h, t), *ribs]), rotation=(0, g.get("roof_pitch_deg", 0), 0))
                return transform(box(w, h, t), rotation=(0, g.get("roof_pitch_deg", 0), 0))
            w = length
            layers = g.get("wall_layers") or [{"thickness_mm": t}]
            total = sum(layer["thickness_mm"] for layer in layers)
            cursor = -t / 2
            pieces = []
            if p == "curtain_wall":
                nx = max(1, round(w / (1000 * g.get("mullion_spacing_m", 1.5))))
                nz = max(1, round(h / (1000 * g.get("transom_spacing_m", 1.2))))
                if nx * nz > 256:
                    raise ValueError("Curtain grid exceeds limit")
                for x in pattern(nx, w / nx):
                    for z in pattern(nz, h / nz):
                        frame = cut(box(w / nx, t, h / nz), box(w / nx - 50, t + 2, h / nz - 50))
                        glass = box(w / nx - 50, min(24, t), h / nz - 50)
                        pieces.extend(transform(part, (x, 0, z)) for part in (frame, glass))
                self.notes.append("Generic 50 mm mullions and 24 mm glazing")
            else:
                for layer in layers:
                    width = t * layer["thickness_mm"] / total
                    if "air" not in layer.get("material", "").lower():
                        pieces.append(box(w, width, h, (0, cursor + width / 2, 0)))
                    cursor += width
            for opening in g.get("hosted_openings", []):
                a, b = opening["width_m"] * 1000, opening["height_m"] * 1000
                x = 1000 * opening.get("offset_m", 0)
                z = 1000 * opening.get("sill_height_m", 0) + (b - h) / 2
                cutter = box(a, t + 2, b, (x, 0, z))
                pieces = [cut(part, cutter) for part in pieces]
            return compound(pieces)
        if p in ("window_assembly", "door_assembly"):
            frame = self.default("frame_width_mm", min(55, 0.09 * min(w, h)))
            door = p == "door_assembly"
            opening_h = h - frame if door else h - 2 * frame
            center = (0, 0, -frame / 2 if door else 0)
            jamb = cut(box(w, t, h), box(w - 2 * frame, t + 2, opening_h, center))
            panel = box(w - 2 * frame, t * (0.36 if door else 0.17), opening_h, center)
            self.notes.append(
                "Generic panel depth 36% of jamb and 44 mm knob"
                if door
                else "Generic central mullion and glazing depth 17% of jamb"
            )
            if door:
                return compound([jamb, panel, cylinder(22, t * 0.22, (w * 0.32, t * 0.29, 0), Y)])
            return compound([jamb, cut(panel, box(frame, t * 2, h)), box(frame, t * 0.65, opening_h)])
        if p == "railing_guard":
            if "RAMP" in v:
                return transform(box(length, w, t), rotation=(0, -g.get("roof_pitch_deg", 4.76), 0))
            return compound([box(w, t, t, (0, 0, (h - t) / 2)), box(w, 0.24 * t, h - t, (0, 0, -t / 2))])
        if p in ("elevator_system", "fitout_module"):
            wall = min(w, t, h) * 0.045
            return cut(box(w, t, h), box(w - 2 * wall, t - wall, h - 2 * wall, (0, -wall / 2, 0)))
        if p == "roof_assembly":
            return transform(box(w, h, t), rotation=(0, g.get("roof_pitch_deg", 0), 0))
        return box(w, h, t)

    def infrastructure(self, w, h, t, length, d):
        explicit = catalog_box_parts(self.profile, self.variant, length, w, h,
                                     self.g.get("lining_thickness_m", t / 1000) * 1000)
        if explicit:
            return compound([box(*size, center) for size, center in explicit])
        g, p, v = self.g, self.profile, self.variant
        if p == "transport_tunnel_ring":
            radius = g.get("tunnel_outer_diameter_m", w / 1000) * 500
            return tube(
                radius,
                radius - 1000 * g.get("lining_thickness_m", t / 1000),
                length,
                direction=Z if "SHAFT" in v else X,
            )
        if p == "transport_rail_segment":
            gauge = g.get("track_gauge_m", 1.435) * 1000
            sleeper = min(180, h * 0.26)
            depth = min(172, h * 0.32)
            base = h - sleeper - depth
            parts = [box(length, w, base, (0, 0, (base - h) / 2))]
            n = max(1, round(length / 600))
            parts.extend(
                box(min(0.45 * length / n, 245), w * 0.85, sleeper, (x, 0, base + (sleeper - h) / 2))
                for x in pattern(n, length / n)
            )
            for side in (-1, 1):
                section = loft(
                    [i_outline(140, depth, 16, depth * 0.18, z) for z in (-length / 2, length / 2)]
                )
                parts.append(along_x(section, (0, side * (gauge + 140) / 2, (h - depth) / 2)))
            self.notes.append("Generic 140 mm rail foot and nominal 600 mm sleeper spacing")
            return compound(parts)
        if p == "transport_pavement_segment":
            layers = g.get("layer_thicknesses_m") or [h / 1000]
            z = -sum(layers) * 500
            parts = []
            for depth in layers:
                parts.append(box(length, w, depth * 1000, (0, 0, z + depth * 500)))
                z += depth * 1000
            return compound(parts)
        if p == "transport_deck_span":
            if v.startswith(("BOX", "CNC")):
                section = hollow_box(w, h, length, t)
                if "TWIN" in v:
                    section = compound([section, box(t, h - 2 * t, length)])
                return along_x(section)
            if v.startswith("PSC"):
                self.notes.append("Generic four-girder layout, flange width 11% and web 2.2% of deck width")
                girder = loft(
                    [
                        i_outline(w * 0.11, h - t, w * 0.022, (h - t) * 0.15, z)
                        for z in (-length / 2, length / 2)
                    ]
                )
                return compound(
                    [
                        box(length, w, t, (0, 0, (h - t) / 2)),
                        *[along_x(girder, (0, y, -t / 2)) for y in pattern(4, w / 4)],
                    ]
                )
            return box(length, w, h)
        if p == "expansion_joint":
            return compound([
                box(max(40, length * 0.34), w, h, (-0.32 * length, 0, 0)),
                box(max(40, length * 0.34), w, h, (0.32 * length, 0, 0)),
                box(max(30, length * 0.34), w, h * 0.62, (0, 0, 0)),
            ])
        if p == "bridge_bearing":
            rad_b = max(40, min(length, w) * 0.42)
            return compound([
                box(length, w, max(15, h * 0.24), (0, 0, 0.38 * h)),
                cylinder(rad_b, max(20, h * 0.52)),
                box(length, w, max(15, h * 0.24), (0, 0, -0.38 * h)),
            ])
        if p == "transport_barrier":
            self.notes.append("Generic symmetric barrier with top width 34% of base")
            return along_x(
                prism(
                    [
                        (-w / 2, -h / 2),
                        (w / 2, -h / 2),
                        (0.47 * w, -0.27 * h),
                        (0.21 * w, 0.1 * h),
                        (0.17 * w, h / 2),
                        (-0.17 * w, h / 2),
                        (-0.21 * w, 0.1 * h),
                        (-0.47 * w, -0.27 * h),
                    ],
                    length,
                )
            )
        if p == "transport_mast":
            self.notes.append("Generic taper to 70% of base diameter")
            return cone(w / 2, w * 0.35, h)
        if p == "hyd_dam_monolith":
            crest = g.get("crest_width_m", w * 0.00025) * 1000
            return along_x(
                prism([(-w / 2, -h / 2), (w / 2, -h / 2), (-w / 2 + crest, h / 2), (-w / 2, h / 2)], length)
            )
        if p == "hyd_canal_lining":
            if t >= h:
                return box(length, w, h)
            return cut(box(length, w, h), box(length + 2, w - 2 * t, h, (0, 0, t)))
        if p == "mar_breakwater_armor":
            self.notes.append("Generic tetrahedral unit with four tapered arms of half the nominal width")
            rays = [(1, 1, 1), (-1, -1, 1), (1, -1, -1), (-1, 1, -1)]
            body = sphere(w * 0.21)
            for direction in rays:
                body = fuse(
                    body,
                    cone(
                        w * 0.19,
                        w * 0.12,
                        w * 0.5,
                        np.multiply(direction, w * 0.25 / math.sqrt(3)),
                        direction,
                    ),
                )
            return body
        if p == "eng_solar_array":
            self.notes.append("Generic panel on four posts with diameter equal to panel depth")
            return compound(
                [
                    box(length, w, t, (0, 0, (h - t) / 2)),
                    *[cylinder(t * 0.5, h - t, (x, 0, -t / 2)) for x in pattern(4, length / 4)],
                ]
            )
        if p in ("eng_lattice_pylon", "tower_crane", "scaffolding_bay") or "JACKET" in v:
            depth = length if p == "scaffolding_bay" else w
            top = g.get("top_diameter_m", w / 1000) * 1000
            r = min(w, depth) * (0.014 if p == "scaffolding_bay" else 0.024)
            parts = []
            steps = max(2, min(16, math.ceil(h / 2800)))
            levels = [
                rectangle(w + (top - w) * i / steps, depth + (top - w) * i / steps, (i / steps - 0.5) * h)
                for i in range(steps + 1)
            ]
            for i in range(4):
                parts.append(rod(levels[0][i], levels[-1][i], r))
                for k in range(steps):
                    parts.append(rod(levels[k][i], levels[k + 1][i - 1], r * 0.55))
                    parts.append(rod(levels[k + 1][i], levels[k + 1][i - 1], r * 0.64))
            if p == "tower_crane":
                parts.append(box(length, w * 0.6, w * 0.45, (0.3 * length, 0, h / 2 + w * 0.225)))
            self.notes.append("Generic lattice joints and bracing, member quantities include end overlaps")
            return compound(parts)
        if p in ("wat_tank_shell", "ind_silo_cooling_tower", "eng_wind_tower"):
            rb = g.get("base_diameter_m", g.get("tank_diameter_m", w / 1000)) * 500
            rt = g.get("top_diameter_m", rb / 500) * 500
            wall = g.get("shell_thickness_m", t / 1000) * 1000
            if "FOUND-OCT" in v:
                return loft(
                    [
                        [(r * math.cos(i * math.pi / 4), r * math.sin(i * math.pi / 4), z) for i in range(8)]
                        for r, z in ((rb, -h / 2), (rt, h / 2))
                    ]
                )
            if p == "eng_wind_tower":
                height = g.get("tower_height_m", h / 1000) * 1000
                hub_z = height / 2 + rt * 0.65
                blade = loft(wind_blade_sections(max(10000, height * 0.42), rt * 0.9, rt * 0.25))
                return compound([
                    cone(rb, rt, height), box(rt * 3.1, rt * 1.3, rt * 1.3, (0, 0, hub_z)),
                    cone(rt * 0.65, 0, rt * 1.25, (rt * 1.9, 0, hub_z), X),
                    *[transform(blade, (rt * 1.65, 0, hub_z), (angle, 0, 0)) for angle in (0, 120, 240)],
                ])
            if "NDCT" in v:
                # Revolve a sampled hyperbolic meridian with explicit inner wall.
                from .native_shapes import hyperboloid

                return hyperboloid(rb, rt, h, wall)
            if min(rb, rt) <= wall:
                raise ValueError("Shell thickness exceeds radius")
            return cut(cone(rb, rt, h), cone(rb - wall, rt - wall, h))
        if p in ("formwork_panel", "trench_shoring"):
            if p == "formwork_panel" and "CHAMFER" in v:
                return prism([(-w / 2, -t / 2), (w / 2, -t / 2), (-w / 2, t / 2)], h)
            if p == "formwork_panel" and "DRIP" in v:
                return prism([(-w / 2, -t / 2), (w / 2, -t / 2), (0.32 * w, t / 2), (-0.32 * w, t / 2)], h)
            if p == "formwork_panel" and "LINER" in v:
                return compound(
                    [
                        box(w, 0.45 * t, h, (0, -0.275 * t, 0)),
                        *[box(w / 18, 0.55 * t, h, (x, 0.225 * t, 0)) for x in pattern(8, w / 9)],
                    ]
                )
            self.notes.append("Generic four-rib backing with skin limited to 12 mm or 12% of depth")
            skin = min(t * 0.12, 12)
            return compound(
                [
                    box(w, skin, h, (0, (skin - t) / 2, 0)),
                    *[box(skin, t - skin, h, (x, skin / 2, 0)) for x in pattern(4, (w - skin) / 3)],
                ]
            )
        if p == "batching_plant":
            self.notes.append("Generic twin silos and loading base, process machinery excluded")
            return compound(
                [cylinder(w * 0.18, h, (x, 0, 0)) for x in (-w / 4, w / 4)]
                + [box(w, length / 3, 0.32 * h, (0, -length / 3, -0.34 * h))]
            )
        if p == "bridge_pot_bearing":
            rad_p = max(35.0, min(length, w) * 0.40)
            parts = [
                box(length, w, max(12.0, h * 0.22), (0, 0, -0.39 * h)),
                cylinder(rad_p, max(16.0, h * 0.44), (0, 0, 0)),
                box(length, w, max(12.0, h * 0.22), (0, 0, 0.39 * h)),
            ]
            stud_r = max(6.0, min(length, w) * 0.038)
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    parts.append(cylinder(stud_r, max(10.0, h * 0.14), (sx * 0.36 * length, sy * 0.36 * w, -0.57 * h)))
            return compound(parts)
        if p == "bridge_finger_joint":
            parts = [
                box(max(30.0, length * 0.26), w, h, (-0.37 * length, 0, 0)),
                box(max(30.0, length * 0.26), w, h, (0.37 * length, 0, 0)),
            ]
            n_f = 8
            pitch_y = w / (n_f + 1)
            for fi in range(n_f):
                fy = -0.5 * w + (fi + 1) * pitch_y
                side = -1.0 if fi % 2 == 0 else 1.0
                parts.append(box(max(24.0, length * 0.34), max(16.0, pitch_y * 0.44), max(12.0, h * 0.32), (side * 0.06 * length, fy, 0.32 * h)))
            return compound(parts)
        if p == "bridge_light_mast":
            pole_d = max(90.0, min(t, 420.0))
            flange_w = max(280.0, min(650.0, pole_d * 1.8))
            parts = [
                cone(pole_d * 0.5, pole_d * 0.28, max(200.0, h - 40.0), (0, 0, 20.0)),
                box(flange_w, flange_w, 40.0, (0, 0, -0.5 * h + 20.0)),
            ]
            arms = (-1.0, 1.0) if "TWIN" in v else (1.0,)
            arm_len = max(600.0, w * 0.45)
            for sgn in arms:
                parts.append(box(arm_len, max(50.0, pole_d * 0.24), max(60.0, pole_d * 0.26), (sgn * arm_len * 0.52, 0, 0.44 * h)))
                parts.append(box(max(260.0, arm_len * 0.28), max(140.0, pole_d * 0.55), max(70.0, pole_d * 0.24), (sgn * (arm_len * 0.96), 0, 0.42 * h)))
            return compound(parts)
        if p == "rail_turnout_frog":
            slp_t = max(40.0, h * 0.36)
            rail_h = max(40.0, h * 0.48)
            parts = []
            n_s = max(6, min(14, int(length / 800.0)))
            for si in range(n_s):
                sx = -0.45 * length + (si / max(1, n_s - 1)) * 0.90 * length
                parts.append(box(max(120.0, length / (n_s * 2.5)), w * 0.92, slp_t, (sx, 0, -0.5 * h + slp_t * 0.5)))
            for sy in (-0.28 * w, 0.28 * w):
                parts.append(box(length, max(65.0, w * 0.045), rail_h, (0, sy, 0.5 * h - rail_h * 0.5)))
            parts.append(rod((-0.38 * length, -0.26 * w, 0.5 * h - rail_h * 0.5), (0.42 * length, 0.28 * w, 0.5 * h - rail_h * 0.5), max(35.0, w * 0.025)))
            parts.append(box(max(220.0, length * 0.16), max(180.0, w * 0.10), rail_h * 0.85, (0.04 * length, 0.0, 0.5 * h - rail_h * 0.45)))
            return compound(parts)
        if p == "tunnel_jet_fan":
            r_o = max(120.0, d * 0.5)
            wt = max(16.0, r_o * 0.08)
            r_i = max(60.0, r_o - wt)
            shroud = along_x(cut(cylinder(r_o, length * 0.92), cylinder(r_i, length * 0.92 + 4.0)))
            hub = along_x(cylinder(max(35.0, r_i * 0.34), length * 0.36))
            yoke_top = box(length * 0.26, r_o * 1.1, max(35.0, h * 0.12), (0, 0, r_o + max(20.0, h * 0.07)))
            return compound([shroud, hub, yoke_top])
        if p == "aviation_aerobridge":
            if "PAPI" in v:
                return compound([box(max(300.0, length / 6.0), max(250.0, t), max(200.0, h * 0.75), (x, 0, 0)) for x in pattern(4, length * 0.24)])
            if "ILS" in v:
                return compound([
                    cylinder(max(60.0, t * 0.18), h, (0, 0, 0)),
                    box(w, max(80.0, t * 0.22), max(120.0, h * 0.04), (0, 0, 0.40 * h)),
                    box(w * 0.75, max(80.0, t * 0.20), max(120.0, h * 0.04), (0, 0, 0.10 * h)),
                ])
            return compound([
                cylinder(max(350.0, w * 0.28), h * 0.92, (-0.42 * length, 0, -0.04 * h)),
                box(length * 0.86, w, max(600.0, h * 0.44), (0.04 * length, 0, 0.20 * h)),
                cylinder(max(180.0, w * 0.12), h * 0.58, (0.34 * length, 0, -0.20 * h)),
                box(max(500.0, w * 0.45), w * 0.88, max(220.0, h * 0.10), (0.34 * length, 0, -0.45 * h)),
            ])
        if p == "escalator_truss":
            parts = [
                box(length * 0.18, w, max(160.0, h * 0.14), (-0.41 * length, 0, -0.42 * h)),
                box(length * 0.18, w, max(160.0, h * 0.14), (0.41 * length, 0, 0.42 * h)),
            ]
            for sy in (-0.46 * w, 0.46 * w):
                parts.append(rod((-0.44 * length, sy, -0.40 * h), (0.44 * length, sy, 0.40 * h), max(35.0, w * 0.035)))
                parts.append(rod((-0.44 * length, sy, -0.40 * h + 0.22 * h), (0.44 * length, sy, 0.40 * h + 0.22 * h), max(25.0, w * 0.024)))
            n_st = 7
            for si in range(n_st):
                fx = (si + 0.5) / n_st - 0.5
                parts.append(box(length * 0.09, w * 0.72, max(60.0, h * 0.04), (fx * 0.72 * length, 0, fx * 0.72 * h)))
            return compound(parts)
        if p == "eot_bridge_crane":
            parts = [
                box(w, max(180.0, t * 0.20), max(280.0, h * 0.54), (0, -0.28 * t, 0.08 * h)),
                box(w, max(180.0, t * 0.20), max(280.0, h * 0.54), (0, 0.28 * t, 0.08 * h)),
                box(max(260.0, w * 0.06), t, max(220.0, h * 0.44), (-0.47 * w, 0, 0.04 * h)),
                box(max(260.0, w * 0.06), t, max(220.0, h * 0.44), (0.47 * w, 0, 0.04 * h)),
                box(max(450.0, w * 0.12), t * 0.46, max(220.0, h * 0.28), (0, 0, 0.38 * h)),
                box(max(220.0, w * 0.05), max(160.0, t * 0.14), max(180.0, h * 0.22), (0, 0, -0.32 * h)),
            ]
            return compound(parts)
        if p == "hyd_radial_gate":
            if "SLUICE" in v:
                return compound([
                    box(w * 0.88, max(80.0, t * 0.48), h * 0.78, (0, 0, -0.08 * h)),
                    box(max(120.0, w * 0.06), t, h, (-0.47 * w, 0, 0)),
                    box(max(120.0, w * 0.06), t, h, (0.47 * w, 0, 0)),
                    box(w, t, max(160.0, h * 0.08), (0, 0, 0.46 * h)),
                ])
            parts = []
            for k in range(4):
                theta = (-1.5 + k) * 0.28
                parts.append(box(w * 0.24, max(80.0, t * 0.08), h * 0.88, ((-1.5 + k) * w * 0.24, 0.38 * t - 0.16 * t * abs(theta), 0.04 * h)))
            for sgn in (-1.0, 1.0):
                parts.append(rod((sgn * 0.36 * w, 0.28 * t, 0.25 * h), (sgn * 0.44 * w, -0.44 * t, -0.10 * h), max(60.0, w * 0.025)))
                parts.append(rod((sgn * 0.36 * w, 0.28 * t, -0.25 * h), (sgn * 0.44 * w, -0.44 * t, -0.10 * h), max(60.0, w * 0.025)))
            return compound(parts)
        if p == "mar_fender_bollard":
            if "BOLLARD" in v:
                base_h = max(30.0, h * 0.14)
                return compound([
                    box(w, t, base_h, (0, 0, -0.5 * h + base_h * 0.5)),
                    cylinder(max(45.0, min(w, t) * 0.22), max(80.0, h * 0.62), (0, 0, -0.06 * h)),
                    along_x(cylinder(max(40.0, min(w, t) * 0.18), max(120.0, w * 0.88), (0, 0, 0.34 * h))),
                ])
            return compound([
                cone(max(60.0, min(w, h) * 0.34), max(40.0, min(w, h) * 0.20), max(80.0, t * 0.72), (0, -0.14 * t, 0), Y),
                box(w, max(40.0, t * 0.22), h, (0, 0.39 * t, 0)),
            ])
        if p == "site_security_fixture":
            if "BOLLARD" in v:
                base_t = max(24.0, h * 0.04)
                return compound([
                    box(max(120.0, w * 1.15), max(120.0, t * 1.15), base_t, (0, 0, -0.5 * h + base_t * 0.5)),
                    cylinder(max(40.0, min(w, t) * 0.42), max(100.0, h - base_t), (0, 0, base_t * 0.5)),
                ])
            if "BARRIER" in v:
                cab_w = max(240.0, min(480.0, length * 0.10))
                arm_l = max(400.0, length - cab_w * 1.2)
                return compound([
                    box(cab_w, t, h, (-0.5 * length + cab_w * 0.5, 0, 0)),
                    box(arm_l, max(40.0, t * 0.22), max(45.0, h * 0.09), (0.06 * length, 0, 0.34 * h)),
                ])
            if "MANHOLE" in v or "CATCH" in v:
                r_o = max(120.0, min(w, t) * 0.48)
                wt = max(45.0, r_o * 0.16)
                ch = cut(cylinder(r_o, h * 0.90, (0, 0, -0.05 * h)), cylinder(r_o - wt, h * 0.90 - wt, (0, 0, -0.05 * h + wt * 0.5)))
                lid = cylinder(r_o * 0.88, max(25.0, h * 0.08), (0, 0, 0.46 * h))
                return compound([ch, lid])
            return compound([
                box(length * 0.85, max(20.0, t * 0.72), max(24.0, h * 0.75), (0, 0, 0)),
                box(max(30.0, length * 0.18), max(16.0, t * 0.45), max(20.0, h * 0.35), (0.36 * length, 0.35 * t, 0.32 * h)),
            ])
        if p == "mep_inline_valve":
            if "VALVE" in v:
                body_r = max(35.0, min(w, h) * 0.30)
                fl_r = body_r * 1.45
                fl_t = max(18.0, length * 0.08)
                wheel_r = max(60.0, w * 0.42)
                return compound([
                    along_x(cylinder(body_r, length * 0.84)),
                    along_x(cylinder(fl_r, fl_t), (-0.5 * length + fl_t * 0.5, 0, 0)),
                    along_x(cylinder(fl_r, fl_t), (0.5 * length - fl_t * 0.5, 0, 0)),
                    cylinder(max(12.0, body_r * 0.24), max(40.0, h * 0.45), (0, 0, 0.22 * h)),
                    cylinder(wheel_r, max(16.0, h * 0.06), (0, 0, 0.45 * h)),
                ])
            if "DIFFUSER" in v:
                return compound([
                    box(w, t, max(25.0, h * 0.25), (0, 0, -0.35 * h)),
                    box(w * 0.62, t * 0.62, max(40.0, h * 0.68), (0, 0, 0.14 * h)),
                ])
            if "SPRINKLER" in v or "HYDRANT" in v:
                r_b = max(14.0, min(w, t) * 0.34)
                return compound([
                    cylinder(r_b * 1.35, max(12.0, h * 0.10), (0, 0, -0.45 * h)),
                    cylinder(r_b * 0.72, max(25.0, h * 0.78), (0, 0, -0.02 * h)),
                    box(w * 0.92, max(16.0, t * 0.38), max(16.0, h * 0.16), (0, 0, 0.25 * h)),
                ])
            if "BUSBAR" in v:
                return compound([
                    box(w, t, h, (0, 0, 0)),
                    box(max(45.0, w * 0.45), max(45.0, t * 0.85), max(80.0, h * 0.16), (0.65 * w, 0, 0.18 * h)),
                ])
            return compound([
                box(max(60.0, w * 0.55), max(50.0, t * 0.55), max(60.0, h * 0.45), (0, 0, -0.15 * h)),
                cylinder(max(12.0, min(w, t) * 0.12), max(50.0, h * 0.55), (0, 0, 0.20 * h)),
            ])
        raise ValueError(f"Unsupported native profile {p}")

    def build(self):
        g, p, v = self.g, self.profile, self.variant
        size = [s * 1000 for s in self.recipe["size"]]
        w, h, t = (g.get(k, s) for k, s in zip(("width_mm", "height_mm", "thickness_mm"), size))
        length = g.get("length_mm", size[2])
        d = g.get("nominal_dia_mm", g.get("diameter_mm", g.get("outer_diameter_mm", w)))
        od = g.get("outer_diameter_mm", d)
        bore = g.get("inner_diameter_mm", d)
        wall = g.get("wall_thickness_mm", t)
        if p == "anchor_cage":
            a, b, c = size
            r = min(a, b, c) * 0.04
            self.notes.append(
                "Generic 4 x 4 anchors, diameter 8% of minimum extent, plate thickness 10% of depth"
            )
            centers = [(x, y) for x in pattern(4, 0.26 * a) for y in pattern(4, 0.26 * b)]
            plate = cut(
                box(a, b, c * 0.1, (0, 0, c * 0.3)),
                compound([cylinder(1.1 * r, c, (x, y, 0)) for x, y in centers]),
            )
            nut = cut(hexagon(3 * r, 0.1 * c), cylinder(r, c))
            parts = [plate]
            for x, y in centers:
                parts.append(cylinder(r, c, (x, y, 0)))
                parts.append(transform(nut, (x, y, 0.4 * c)))
            return compound(parts)
        if p == "gate":
            a, b, c = size
            self.notes.append("Generic 75 mm gate rails and 30 mm vertical slats at nominal 150 mm centres")
            frame = cut(box(a, b, c), box(a - 150, b + 2, c - 150))
            count = max(1, int((a - 150) / 150))
            return compound(
                [frame, *[box(30, b / 3, c - 150, (x, 0, 0)) for x in pattern(count, (a - 150) / count)]]
            )
        if p == "gate_wall":
            a, b, c = size
            self.notes.append("Master site entrance clear width 5.5 m, full height")
            return cut(box(a, b, c), box(5500, b + 2, c + 2))
        if p == "canopy":
            a, b, c = size
            self.notes.append(
                "Generic 120 mm perimeter, 80 mm ribs and 24 mm infill. Bulk catalog density applied throughout"
            )
            frame = cut(box(a, b, c), box(a - 240, b - 240, c + 2))
            parts = [frame]
            span = (a - 240) / 10
            for x in pattern(10, span):
                parts.append(box(span, b - 240, 24, (x, 0, c / 2 - 12)))
            parts.extend(box(80, b - 240, c - 24, (x, 0, -12)) for x in pattern(9, span))
            return compound(parts)
        if p in ("box", "generic_box"):
            return box(*size)
        if p == "extrusion":
            return prism([(x * 1000, y * 1000) for x, y in g["footprint_xy"]], size[2])
        if p in ("cylinder", "sweep"):
            return rod(np.multiply(g["start"], 1000), np.multiply(g["end"], 1000), g["radius_m"] * 1000)
        if p in (
            "hex_bolt",
            "tc_bolt",
            "anchor_bolt",
            "screw",
            "socket_screw",
            "threaded_rod",
            "anchor",
            "shear_stud",
            "rivet",
            "nail",
            "hex_nut",
            "lock_nut",
            "channel_nut",
        ):
            return self.fastener(d, length)
        if p in ("steel_plate", "gusset_plate", "shim_pack"):
            return self.plate(w, h, t)
        if p in ("flat_washer", "lock_washer", "sealing_washer", "gasket"):
            if "PAD-" in v:
                return box(w, h, t)
            if "PLATE-SQ" in v:
                return cut(box(od, od, t), cylinder(bore / 2, t + 2))
            shape = tube(od / 2, bore / 2, t)
            if "SPRING" in v:
                return cut(shape, box(od * 0.6, 0.14 * t, t + 1, (od * 0.25, 0, 0)))
            self.analytic = math.pi * (od**2 - bore**2) * t / 4
            return shape
        if p == "clamp":
            return compound(
                [
                    tube(d / 2 + t, d / 2, length),
                    *[box((w - d) / 2 - t, t, length, (x, 0, 0)) for x in pattern(2, (w + d) / 2 + t)],
                ]
            )
        if p == "unistrut_channel":
            if "SHACKLE" in v:
                a, b = (w - d) / 2, (h - d) / 2
                return swept_run([(-a, -b, 0), (-a, b, 0), (a, b, 0), (a, -b, 0)], a, d / 2)[0]
            return along_x(cut(hollow_box(w, h, length, t), box(w * 0.55, 3 * t, length + 2, (0, h / 2, 0))))
        if p == "bar_chair" and "WHEEL" in v:
            return tube(od / 2, d / 2, t)
        if p in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "bar_chair", "dowel", "pt_tendon"):
            return self.bar(d, w, h, length)
        if p == "spiral":
            pitch = g.get("spacing_mm", g.get("pitch_x_mm", 100))
            if g.get("centerline_m"):
                path = np.array(g["centerline_m"]) * 1000
                # Column cages wind about Z, anchorage spirals about local X.
                horizontal = abs(path[-1, 0] - path[0, 0]) > abs(path[-1, 2] - path[0, 2])
                axial = 0 if horizontal else 2
                y, z = (1, 2) if horizontal else (0, 1)
                angles = np.unwrap(np.arctan2(path[:, z], path[:, y]))
                turns = abs(angles[-1] - angles[0]) / (2 * math.pi)
                start = path[0, axial]
                span = path[-1, axial] - start
                pitch = abs(span) / turns
                radius = math.hypot(path[0, y], path[0, z])
                self.length = math.hypot(span, 2 * math.pi * radius * turns)
                self.winding = (radius, pitch, abs(span), 0, None, d / 2)
                winding = helix(radius, pitch, abs(span), 0, wire_radius=d / 2)
                sign = math.copysign(1.0, span)
                self.winding_axis = (axial, start, sign)
                if sign < 0:
                    winding = transform(winding, scale=(1, 1, -1))
                if horizontal:
                    return along_x(winding, (start, 0, 0))
                return transform(winding, (0, 0, start))
            self.length = math.hypot(length, math.pi * (od - d) * length / pitch)
            self.winding = ((od - d) / 2, pitch, length, -length / 2, None, d / 2)
            return helix((od - d) / 2, pitch, length, -length / 2, wire_radius=d / 2)
        if p == "wwf_mesh":
            px, py = g["pitch_x_mm"], g["pitch_y_mm"]
            return compound(
                [cylinder(d / 2, h, (x, 0, -d / 2), Y) for x in pattern(1 + int(w / px), px)]
                + [cylinder(d / 2, w, (0, y, d / 2), X) for y in pattern(1 + int(h / py), py)]
            )
        if p == "pt_duct" and g.get("centerline_m"):
            points = np.array(g["centerline_m"]) * 1000
            shape, self.length = swept_run(points, 2 * od, od / 2, bore / 2)
            return shape
        if p in ("pt_duct", "sleeve_blockout", "coupler"):
            if "outer_diameter_mm" in g:
                return tube(od / 2, bore / 2, length, direction=X if p == "pt_duct" else Z)
            return hollow_box(w, h, length, t)
        if p == "pt_anchorage":
            self.notes.append("Generic anchor plate with central bore 46% of width")
            return cut(box(w, h, t), cylinder(w * 0.23, t + 2))
        if p == "precast_embed":
            if "diameter_mm" in g:
                return compound(
                    [box(w, h, t * 0.18, (0, 0, t * 0.41)), cylinder(d / 2, t * 0.82, (0, 0, -t * 0.09))]
                )
            return box(w, h, t)
        if p == "waterstop":
            if "PVC" in v:
                return fuse(box(length, w, t), cylinder(1.6 * t, length, direction=X))
            return box(length, w, t)
        if p in ("ring_foundation", "caisson") and g.get("inner_diameter_mm"):
            return tube(od / 2, bore / 2, t)
        if p in ("pile", "micropile", "helical_pile"):
            if "SQ" in v:
                return box(w, h, length)
            shaft = cylinder(d / 2, length)
            if p == "helical_pile":
                return compound([shaft, helix(d / 2, d, 2 * d, -length / 2 + d, crest=d)])
            return shaft
        if p == "sloped_footing":
            a, b = g.get("top_width_mm", w), g.get("top_height_mm", h)
            if "STEP" in v:
                return compound(
                    [box(w, h, 0.55 * t, (0, 0, -0.225 * t)), box(a, b, 0.45 * t, (0, 0, 0.275 * t))]
                )
            return loft([rectangle(w, h, -t / 2), rectangle(a, b, t / 2)])
        if p == "retaining_wall" and v.startswith("GABION"):
            return box(w, h, t)
        if p == "retaining_wall":
            wall = self.default("stem_thickness_mm", 0.15 * h)
            return compound(
                [box(w, h, wall, (0, 0, (wall - t) / 2)), box(w, wall, t - wall, (0, -h * 0.2, wall / 2))]
            )
        if p == "sheet_pile_wall":
            if v.startswith("AZ"):
                wave = [(x, (-1) ** (i // 2) * 0.45 * h) for i, x in enumerate(pattern(20, w / 19))]
                return prism(wave + [(x, y - 12) for x, y in reversed(wave)], t)
            return cylinder(d / 2, length)
        if p == "terrain_surface" and g.get("elevation_grid"):
            values = np.array(g["elevation_grid"])
            ny, nx = values.shape
            step = g.get("grid_spacing_m", w / 1000 / (nx - 1)) * 1000
            return grid_solid(
                [
                    [
                        (x, y, 1000 * (values[j, i] - self.recipe["datum"]))
                        for i, x in enumerate(pattern(nx, step))
                    ]
                    for j, y in enumerate(pattern(ny, step))
                ],
                t,
            )
        if p in (
            "terrain_surface",
            "soil_stratum",
            "excavation_cut",
            "concrete_member",
            "structural_footing",
            "ring_foundation",
            "caisson",
            "cover_block",
            "clt_panel",
            "rcc_slab",
        ):
            if p in ("clt_panel", "rcc_slab") and g.get("shell_grid"):
                return grid_solid(np.array(g["shell_grid"]) * 1000, max(20.0, t))
            if p == "structural_footing" and self.cid.startswith(("si.", "tr.")):
                return box(length, w, h)
            if v.startswith("RCC-SW"):
                return box(w, t, h)
            return box(w, h, t)
        if p in ("rcc_column", "rcc_beam", "glulam_member"):
            if "diameter_mm" in g:
                return cylinder(d / 2, length)
            self.section = length
            return box(w, h, length)
        if p in (
            "i_section",
            "h_section",
            "castellated_beam",
            "plate_girder",
            "tapered_peb",
            "z_purlin",
            "l_angle",
            "t_section",
            "c_channel",
        ):
            member = self.section_member(w, h, length, t)
            if self.cid.startswith("si."):
                self.section = None
                self.notes.append("Generic welded section with flange and web set to catalog plate thickness")
                return along_x(member)
            return member
        if p in ("shs_tube", "rhs_tube", "chs_tube"):
            self.section = length
            if p == "chs_tube":
                self.analytic = math.pi * (od - wall) * wall * length
                return tube(od / 2, od / 2 - wall, length)
            if min(w, h) <= 2 * wall:
                raise ValueError("Tube wall closes the bore")
            ro = self.default("root_radius_mm", min(2 * wall, w / 4, h / 4))
            ri = max(0, ro - wall)
            self.analytic = length * (
                w * h - (w - 2 * wall) * (h - 2 * wall) - (4 - math.pi) * (ro**2 - ri**2)
            )
            outer = rounded_path(rectangle(w, h, -length / 2), ro, True)[0]
            inner = rounded_path(rectangle(w - 2 * wall, h - 2 * wall, -length / 2 - 1), ri, True)[0]
            return cut(extrude(outer, length), extrude(inner, length + 2))
        if p == "mero_node":
            shape = sphere(d / 2)
            for axis in (X, Y, Z):
                shape = cut(shape, cylinder(0.09 * d, d + 2, direction=axis))
            return shape
        if p == "hollow_core_slab":
            self.notes.append("Generic circular cores, diameter 66% of slab depth")
            count = max(1, round(w / t))
            return cut(
                box(w, h, t),
                compound([cylinder(0.33 * t, h + 2, (x, 0, 0), Y) for x in pattern(count, w / count)]),
            )
        if p == "waffle_slab":
            self.notes.append("Generic 6 x 6 grid with quarter-depth ribs")
            tools = [
                box(w / 6 - 0.25 * t, h / 6 - 0.25 * t, t, (x, y, -0.25 * t))
                for x in pattern(6, w / 6)
                for y in pattern(6, h / 6)
            ]
            return cut(box(w, h, t), compound(tools))
        if p in ("dome_shell", "hypar_shell", "tensile_membrane"):
            if g.get("shell_grid"):
                return grid_solid(np.array(g["shell_grid"]) * 1000, t)
            if p == "dome_shell":
                shell = cut(sphere(w / 2), sphere(w / 2 - t))
                return BRepAlgoAPI_Common(shell, box(w + 2, w + 2, w / 2 + 1, (0, 0, w / 4 + 0.5))).Shape()
            self.notes.append("Generic saddle rise 10% of span")
            return grid_solid(
                [
                    [(x, y, 0.4 * x * y / w) for x in np.linspace(-w / 2, w / 2, 13)]
                    for y in np.linspace(-h / 2, h / 2, 13)
                ],
                t,
            )
        if p == "cable_stay":
            return cylinder(d / 2, length, direction=Z)
        if p == "transport_cable_stay":
            if "PYLON" in v or w > 1000:
                leg_x = max(400.0, min(t, length))
                leg_y = max(400.0, w * 0.18)
                return compound([
                    box(leg_x, leg_y, h, (0, -0.36 * w, 0)),
                    box(leg_x, leg_y, h, (0, 0.36 * w, 0)),
                    box(leg_x * 0.88, w * 0.78, max(500.0, h * 0.07), (0, 0, 0.36 * h)),
                    box(leg_x * 0.85, w * 0.76, max(450.0, h * 0.06), (0, 0, -0.08 * h)),
                ])
            return cylinder(d / 2, length, direction=Z)
        if p in ("mep_pipe", "mep_duct_round", "mep_duct_rect", "mep_cable_tray", "hyd_penstock"):
            return self.route(w, h, length, od if p == "hyd_penstock" else d)
        if p in ("mep_equipment", "mep_terminal"):
            skin = self.default("wall_thickness_mm", min(w, t, h) * 0.016)
            self.notes.append("Generic six-slot enclosure, internal plant equipment excluded")
            shell = cut(box(w, t, h), box(w - 2 * skin, t - 2 * skin, h - 2 * skin))
            vents = [box(w * 0.54, 3 * skin, 0.025 * h, (0, -t / 2, z)) for z in pattern(6, 0.08 * h)]
            return cut(shell, compound(vents))
        if p == "louver_screen" and self.g.get("shell_grid"):
            return self.architecture(w, h, t, length)
        if p in (
            "masonry_wall",
            "drywall_partition",
            "curtain_wall",
            "cladding_panel",
            "window_assembly",
            "door_assembly",
            "railing_guard",
            "roof_assembly",
            "floor_finish",
            "fitout_module",
            "elevator_system",
        ):
            return self.architecture(w, h, t, length)
        if p in (
            "freeform_loft",
            "freeform_revolve",
            "freeform_sweep",
            "freeform_shell",
            "freeform_boolean",
        ):
            return self.freeform(w, h, t, length)
        return self.infrastructure(w, h, t, length, d)

    def freeform(self, w, h, t, length):
        g, p = self.g, self.profile
        fr = g.get("freeform_recipe") or {}

        def _dedupe_2d(pts: np.ndarray) -> np.ndarray:
            if len(pts) >= 2 and float(np.linalg.norm(pts[0] - pts[-1])) < 1e-8:
                pts = pts[:-1]
            if len(pts) < 3:
                raise ValueError("Freeform closed profile requires at least 3 distinct vertices.")
            return pts

        def _signed_area_xy(pts: np.ndarray) -> float:
            x, y = pts[:, 0], pts[:, 1]
            return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

        def _resample_loop(pts: np.ndarray, n_out: int) -> np.ndarray:
            pts = _dedupe_2d(pts)
            if len(pts) == n_out:
                return pts
            closed = np.vstack([pts, pts[0]])
            seg_lens = np.linalg.norm(np.diff(closed, axis=0), axis=1)
            cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
            total = float(cum[-1])
            if total <= 1e-9:
                raise ValueError("Degenerate zero-perimeter freeform profile.")
            targets = np.linspace(0.0, total, n_out, endpoint=False)
            out = np.empty((n_out, pts.shape[1]), dtype=float)
            for d_idx in range(pts.shape[1]):
                out[:, d_idx] = np.interp(targets, cum, closed[:, d_idx])
            return out

        if p == "freeform_loft":
            profiles = fr.get("profiles_xy_or_xyz_m")
            heights_m = fr.get("heights_m")
            ruled = bool(fr.get("ruled", True))
            if not profiles or len(profiles) < 2:
                return loft([rectangle(w, h, -t / 2), rectangle(w, h, t / 2)], ruled=ruled)
            has_z = len(profiles[0][0]) >= 3
            if not has_z:
                if heights_m is None:
                    heights_m = [float(i) * 3.5 for i in range(len(profiles))]
                if len(heights_m) != len(profiles):
                    raise ValueError("heights_m length must match profiles length.")
            raw_loops = [_dedupe_2d(np.asarray(pr, dtype=float)) for pr in profiles]
            n_target = max(len(pr) for pr in raw_loops)
            same_count = len({len(pr) for pr in raw_loops}) == 1
            builder = BRepOffsetAPI_ThruSections(True, ruled, 1e-4)
            for idx, loop in enumerate(raw_loops):
                loop_n = loop if same_count else _resample_loop(loop, n_target)
                if _signed_area_xy(loop_n[:, :2]) < 0.0:
                    loop_n = loop_n[::-1].copy()
                z_mm = 0.0 if has_z else float(heights_m[idx]) * 1000.0
                poly = BRepBuilderAPI_MakePolygon()
                for pt in loop_n:
                    poly.Add(
                        gp_Pnt(
                            float(pt[0]) * 1000.0,
                            float(pt[1]) * 1000.0,
                            float(pt[2]) * 1000.0 if has_z else z_mm,
                        )
                    )
                poly.Close()
                builder.AddWire(poly.Wire())
            builder.Build()
            if not builder.IsDone():
                raise ValueError("OCP ThruSections loft failed.")
            return builder.Shape()

        if p == "freeform_revolve":
            prof_rz = fr.get("profile_rz_m")
            if not prof_rz or len(prof_rz) < 3:
                prof_rz = [[max(0.5, w * 0.00025), -h * 0.0005], [max(0.8, w * 0.0005), -h * 0.0005], [max(0.8, w * 0.0005), h * 0.0005], [max(0.5, w * 0.00025), h * 0.0005]]
            pts_rz = _dedupe_2d(np.asarray(prof_rz, dtype=float))
            if np.any(pts_rz[:, 0] < -1e-9):
                raise ValueError("profile_rz_m radial coordinates must be >= 0.")
            pts_rz = np.column_stack([np.maximum(0.0, pts_rz[:, 0]), pts_rz[:, 1]])
            if _signed_area_xy(pts_rz) < 0.0:
                pts_rz = pts_rz[::-1].copy()
            angle_deg = float(fr.get("angle_deg", 360.0))
            axis_name = str(fr.get("axis", "z")).lower()
            poly = BRepBuilderAPI_MakePolygon()
            for r_m, z_m in pts_rz:
                r_mm, z_mm = float(r_m) * 1000.0, float(z_m) * 1000.0
                if axis_name == "z":
                    poly.Add(gp_Pnt(r_mm, 0.0, z_mm))
                elif axis_name == "y":
                    poly.Add(gp_Pnt(r_mm, z_mm, 0.0))
                else:
                    poly.Add(gp_Pnt(z_mm, r_mm, 0.0))
            poly.Close()
            face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
            dir_map = {"x": gp_Dir(1, 0, 0), "y": gp_Dir(0, 1, 0), "z": gp_Dir(0, 0, 1)}
            ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), dir_map.get(axis_name, gp_Dir(0, 0, 1)))
            return BRepPrimAPI_MakeRevol(face, ax, math.radians(angle_deg), True).Shape()

        if p == "freeform_sweep":
            sec_raw = fr.get("section_xy_m") or [[-w / 2000.0, -h / 2000.0], [w / 2000.0, -h / 2000.0], [w / 2000.0, h / 2000.0], [-w / 2000.0, h / 2000.0]]
            spine_raw = fr.get("spine_points_m") or [[-max(1.0, length / 2000.0), 0.0, 0.0], [max(1.0, length / 2000.0), 0.0, 0.0]]
            twist_deg = float(fr.get("twist_deg") or 0.0)
            sec = _dedupe_2d(np.asarray(sec_raw, dtype=float))[:, :2] * 1000.0
            if _signed_area_xy(sec) < 0.0:
                sec = sec[::-1].copy()
            pts_spine = np.asarray(spine_raw, dtype=float) * 1000.0
            if len(pts_spine) < 2:
                raise ValueError("freeform_sweep requires at least 2 spine points.")
            clean_spine = [pts_spine[0]]
            for pt in pts_spine[1:]:
                if float(np.linalg.norm(pt - clean_spine[-1])) > 1e-4:
                    clean_spine.append(pt)
            if len(clean_spine) < 2:
                raise ValueError("freeform_sweep spine_points has zero length.")

            if len(clean_spine) == 2:
                edge = BRepBuilderAPI_MakeEdge(
                    gp_Pnt(float(clean_spine[0][0]), float(clean_spine[0][1]), float(clean_spine[0][2])),
                    gp_Pnt(float(clean_spine[1][0]), float(clean_spine[1][1]), float(clean_spine[1][2])),
                ).Edge()
                curve, u_min, u_max = BRep_Tool.Curve_s(edge)
            else:
                spine_arr = np.asarray(clean_spine, dtype=float)
                if len(spine_arr) >= 4:
                    from scipy.interpolate import CubicSpline

                    seg_d = np.linalg.norm(np.diff(spine_arr, axis=0), axis=1)
                    s_raw = np.concatenate([[0.0], np.cumsum(seg_d)])
                    u_raw = s_raw / max(1e-6, float(s_raw[-1]))
                    cs = CubicSpline(u_raw, spine_arr, axis=0, bc_type="natural")
                    sampled = cs(np.linspace(0.0, 1.0, 33))
                else:
                    sampled = spine_arr
                arr = Array1_gp_Pnt(1, len(sampled))
                for i, pt in enumerate(sampled, 1):
                    arr.SetValue(i, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))
                curve = GeomAPI_PointsToBSpline(arr).Curve()
                edge = BRepBuilderAPI_MakeEdge(curve).Edge()
                u_min, u_max = curve.FirstParameter(), curve.LastParameter()

            path = BRepBuilderAPI_MakeWire(edge).Wire()
            builder = BRepOffsetAPI_MakePipeShell(path)
            builder.SetMode(False)
            n_sec = 1 if (len(clean_spine) == 2 and abs(twist_deg) <= 1e-6) else max(9, min(25, len(clean_spine) * 4))
            n_cur = b_cur = t_cur = None
            for k in range(n_sec):
                frac = k / max(1, n_sec - 1) if n_sec > 1 else 0.0
                u = u_min + (u_max - u_min) * frac
                pt_c = gp_Pnt()
                vec_t = gp_Vec()
                curve.D1(u, pt_c, vec_t)
                if vec_t.Magnitude() <= 1e-9:
                    raise ValueError("Degenerate sweep spine tangent.")
                vec_t.Normalize()
                t_next = np.array([vec_t.X(), vec_t.Y(), vec_t.Z()], dtype=float)
                if k == 0 or n_cur is None or t_cur is None:
                    ref = np.array([1.0, 0.0, 0.0]) if abs(t_next[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                    n_cur = np.cross(t_next, ref)
                    n_cur /= np.linalg.norm(n_cur)
                    b_cur = np.cross(t_next, n_cur)
                else:
                    cr = np.cross(t_cur, t_next)
                    s_v = float(np.linalg.norm(cr))
                    c_v = float(np.dot(t_cur, t_next))
                    if s_v > 1e-9:
                        k_mat = np.array(
                            [
                                [0.0, -cr[2], cr[1]],
                                [cr[2], 0.0, -cr[0]],
                                [-cr[1], cr[0], 0.0],
                            ],
                            dtype=float,
                        )
                        rot = np.eye(3) + k_mat + (k_mat @ k_mat) * ((1.0 - c_v) / (s_v * s_v))
                        n_cur = rot @ n_cur
                        n_cur -= np.dot(n_cur, t_next) * t_next
                        n_cur /= np.linalg.norm(n_cur)
                        b_cur = np.cross(t_next, n_cur)
                t_cur = t_next
                tw = math.radians(twist_deg * frac)
                n_rot = math.cos(tw) * n_cur + math.sin(tw) * b_cur
                b_rot = -math.sin(tw) * n_cur + math.cos(tw) * b_cur
                c_arr = np.array([pt_c.X(), pt_c.Y(), pt_c.Z()], dtype=float)
                poly = BRepBuilderAPI_MakePolygon()
                for sx_mm, sy_mm in sec:
                    p3 = c_arr + float(sx_mm) * n_rot + float(sy_mm) * b_rot
                    poly.Add(gp_Pnt(float(p3[0]), float(p3[1]), float(p3[2])))
                poly.Close()
                if n_sec == 1:
                    builder.Add(poly.Wire())
                else:
                    builder.Add(poly.Wire(), BRepBuilderAPI_MakeVertex(pt_c).Vertex(), False, False)
            builder.Build()
            if not builder.IsDone() or not builder.MakeSolid():
                raise ValueError("OCP MakePipeShell sweep failed.")
            return builder.Shape()

        if p == "freeform_shell":
            grid_m = fr.get("shell_grid_m") or g.get("shell_grid")
            thk_mm = max(20.0, float(fr.get("shell_thickness_mm") or t or 120.0))
            if grid_m and len(grid_m) >= 2:
                return grid_solid(np.asarray(grid_m, dtype=float) * 1000.0, thk_mm)
            return grid_solid(
                [
                    [(x, y, 0.4 * x * y / max(1.0, w)) for x in np.linspace(-w / 2, w / 2, 7)]
                    for y in np.linspace(-h / 2, h / 2, 7)
                ],
                thk_mm,
            )

        if p == "freeform_boolean":
            bop = str(fr.get("boolean_op") or "difference").lower()
            spec_a = fr.get("shape_a") or {"kind": "box", "size_m": [w / 1000.0, h / 1000.0, t / 1000.0]}
            spec_b = fr.get("shape_b") or {"kind": "box", "size_m": [w / 2000.0, h / 2000.0, (t + 100.0) / 1000.0]}

            def _build_bool_part(spec: dict):
                kind = str(spec.get("kind") or "box").lower()
                c = [float(v) * 1000.0 for v in (spec.get("center_m") or spec.get("center") or (0.0, 0.0, 0.0))]
                if kind == "box":
                    sz = [float(v) * 1000.0 for v in (spec.get("size_m") or spec.get("size") or (1.0, 1.0, 1.0))]
                    return box(sz[0], sz[1], sz[2], tuple(c))
                if kind == "cylinder":
                    rad_mm = float(spec.get("radius_m") or 1.0) * 1000.0
                    h_mm = float(spec.get("height_m") or 1.0) * 1000.0
                    return cylinder(rad_mm, h_mm, tuple(c), Z)
                if kind == "twisted_tower":
                    tw_w = float(spec.get("width_m") or 12.0) * 1000.0
                    tw_d = float(spec.get("depth_m") or 12.0) * 1000.0
                    tw_h = float(spec.get("height_m") or 30.0) * 1000.0
                    twist_d = float(spec.get("total_twist_deg") or 60.0)
                    taper_r = float(spec.get("taper_ratio") or 1.0)
                    n_rings = max(2, int(spec.get("storeys") or 10))
                    hw, hd = 0.5 * tw_w, 0.5 * tw_d
                    rect = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
                    secs = []
                    for k in range(n_rings + 1):
                        frac = k / n_rings
                        ang = math.radians(twist_d * frac)
                        sc = 1.0 + (taper_r - 1.0) * frac
                        ca, sa = math.cos(ang), math.sin(ang)
                        secs.append([
                            (c[0] + (rx * sc) * ca - (ry * sc) * sa, c[1] + (rx * sc) * sa + (ry * sc) * ca, c[2] - 0.5 * tw_h + tw_h * frac)
                            for rx, ry in rect
                        ])
                    return loft(secs, ruled=True)
                verts_raw = spec.get("vertices_m") or spec.get("vertices")
                if kind == "mesh" and verts_raw is not None and spec.get("faces"):
                    verts_mm = np.asarray(verts_raw, dtype=float) * 1000.0 + np.asarray(c, dtype=float)
                    sew = BRepBuilderAPI_Sewing(1e-2)
                    for tri in spec["faces"]:
                        a_p, b_p, c_p = verts_mm[int(tri[0])], verts_mm[int(tri[1])], verts_mm[int(tri[2])]
                        if float(np.linalg.norm(np.cross(b_p - a_p, c_p - a_p))) <= 1e-3:
                            continue
                        poly = BRepBuilderAPI_MakePolygon(
                            gp_Pnt(float(a_p[0]), float(a_p[1]), float(a_p[2])),
                            gp_Pnt(float(b_p[0]), float(b_p[1]), float(b_p[2])),
                            gp_Pnt(float(c_p[0]), float(c_p[1]), float(c_p[2])),
                            True,
                        )
                        if poly.IsDone():
                            fc = BRepBuilderAPI_MakeFace(poly.Wire(), True)
                            if fc.IsDone():
                                sew.Add(fc.Face())
                    sew.Perform()
                    exp = TopExp_Explorer(sew.SewedShape(), TopAbs_SHELL)
                    if exp.More():
                        ms = BRepBuilderAPI_MakeSolid(TopoDS.Shell(exp.Current()))
                        if ms.IsDone():
                            fixer = ShapeFix_Solid(ms.Solid())
                            fixer.Perform()
                            return fixer.Solid()
                raise ValueError(f"Unsupported freeform_boolean primitive kind '{kind}'")

            sa = _build_bool_part(spec_a)
            sb = _build_bool_part(spec_b)
            if bop == "union":
                algo = BRepAlgoAPI_Fuse(sa, sb)
            elif bop == "intersection":
                algo = BRepAlgoAPI_Common(sa, sb)
            else:
                algo = BRepAlgoAPI_Cut(sa, sb)
            algo.SetRunParallel(False)
            algo.Build()
            if not algo.IsDone():
                raise ValueError(f"OCP freeform_boolean '{bop}' failed.")
            return algo.Shape()

        raise ValueError(f"Unsupported freeform profile {p}")
