"""Local OCCT construction in millimetres. Imported only by the CAD child."""

from math import atan2, cos, dist, hypot, pi, sin, sqrt, tan

import numpy as np
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_Transform,
    BRepBuilderAPI_GTransform,
)
from OCP.BRepLib import BRepLib
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeCone,
)
from OCP.GC import GC_MakeArcOfCircle
from OCP.Geom import Geom_CylindricalSurface
from OCP.Geom2d import Geom2d_Line
from OCP.TopoDS import TopoDS_Compound
from OCP.gp import (
    gp_Pnt,
    gp_Ax1,
    gp_Ax2,
    gp_Ax3,
    gp_Dir,
    gp_Vec,
    gp_Trsf,
    gp_Circ,
    gp_GTrsf,
    gp_Pnt2d,
    gp_Dir2d,
)

Z = (0, 0, 1)
X = (1, 0, 0)
Y = (0, 1, 0)
ZERO = (0, 0, 0)


def compound(parts):
    if not parts:
        raise ValueError("Empty CAD assembly")
    builder = BRep_Builder()
    result = TopoDS_Compound()
    builder.MakeCompound(result)
    for part in parts:
        builder.Add(result, part)
    return result


def box(w, h, depth, center=ZERO):
    if min(w, h, depth) <= 0:
        raise ValueError("Non-positive box dimension")
    corner = gp_Pnt(*(v - s / 2 for v, s in zip(center, (w, h, depth))))
    return BRepPrimAPI_MakeBox(corner, w, h, depth).Shape()


def axis(center, direction, length):
    vector = gp_Dir(*direction)
    start = gp_Pnt(*center).Translated(gp_Vec(vector).Multiplied(-length / 2))
    return gp_Ax2(start, vector)


def cylinder(radius, length, center=ZERO, direction=Z):
    if radius <= 0 or length <= 0:
        raise ValueError("Non-positive cylinder dimension")
    return BRepPrimAPI_MakeCylinder(axis(center, direction, length), radius, length).Shape()


def cone(r1, r2, length, center=ZERO, direction=Z):
    if abs(r1 - r2) < 1e-7:
        return cylinder(r1, length, center, direction)
    return BRepPrimAPI_MakeCone(axis(center, direction, length), r1, r2, length).Shape()


def sphere(radius, center=ZERO):
    return BRepPrimAPI_MakeSphere(gp_Pnt(*center), radius).Shape()


def tube(radius, bore, length, center=ZERO, direction=Z):
    if bore <= 0 or radius <= bore:
        raise ValueError("Bore must fit within outer diameter")
    return cut(cylinder(radius, length, center, direction), cylinder(bore, length + 2, center, direction))


def rod(a, b, radius):
    return cylinder(radius, dist(a, b), np.mean([a, b], axis=0), np.subtract(b, a))


def cut(base, tool):
    op = BRepAlgoAPI_Cut(base, tool)
    if not op.IsDone():
        raise ValueError("Boolean cut failed")
    return op.Shape()


def fuse(base, other):
    op = BRepAlgoAPI_Fuse(base, other)
    if not op.IsDone():
        raise ValueError("Boolean union failed")
    return op.Shape()


def transform(shape, offset=ZERO, rotation=ZERO, scale=(1, 1, 1)):
    if any(s != 1 for s in scale):
        affine = gp_GTrsf()
        for i, s in enumerate(scale, 1):
            affine.SetValue(i, i, s)
        shape = BRepBuilderAPI_GTransform(shape, affine, True).Shape()
    placement = gp_Trsf()
    for direction, angle in zip((X, Y, Z), rotation):
        if angle:
            turn = gp_Trsf()
            turn.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(*direction)), angle * pi / 180)
            placement.PreMultiply(turn)
    placement.SetTranslationPart(gp_Vec(*offset))
    return BRepBuilderAPI_Transform(shape, placement, False).Shape()


def hyperboloid(rb, rt, height, wall):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.collections import Array1_gp_Pnt

    def meridian(offset):
        points = Array1_gp_Pnt(1, 33)
        for i in range(33):
            z = i / 32
            radius = sqrt(rt**2 + (rb**2 - rt**2) * ((z - 0.72) / 0.72) ** 2)
            points.SetValue(i + 1, gp_Pnt(radius - offset, 0, (z - 0.5) * height))
        curve = GeomAPI_PointsToBSpline(points).Curve()
        return BRepBuilderAPI_MakeEdge(curve).Edge(), points.Value(1), points.Value(33)

    outer, a, b = meridian(0)
    inner, c, d = meridian(wall)
    wire = BRepBuilderAPI_MakeWire()
    for edge in (outer, BRepBuilderAPI_MakeEdge(b, d).Edge(), inner, BRepBuilderAPI_MakeEdge(c, a).Edge()):
        wire.Add(edge)
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(), gp_Dir(*Z))).Shape()


def polygon(points):
    wire = BRepBuilderAPI_MakePolygon()
    for point in points:
        wire.Add(gp_Pnt(*point))
    wire.Close()
    return wire.Wire()


def prism(points, depth, center=0):
    wire = polygon([(x, y, center - depth / 2) for x, y in points])
    return extrude(wire, depth)


def extrude(wire, depth):
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, depth)).Shape()


def hexagon(across, height, center=0):
    radius = across / sqrt(3)
    return prism([(radius * cos(i * pi / 3), radius * sin(i * pi / 3)) for i in range(6)], height, center)


def loft(sections, ruled=True):
    builder = BRepOffsetAPI_ThruSections(True, ruled, 1e-6)
    for section in sections:
        builder.AddWire(polygon(section))
    builder.Build()
    return builder.Shape()


def rounded_path(points, radius, closed=False, corners=None):
    """Replace polyline corners with exact tangent arcs and measure the neutral axis."""
    pts = np.asarray(points, dtype=float)
    if len(pts) < 2 or len(pts) > 2048:
        raise ValueError("Invalid path point count")
    entries, exits, arcs = pts.copy(), pts.copy(), {}
    length = 0.0
    for i in range(0 if closed else 1, len(pts) if closed else len(pts) - 1):
        if corners is not None and i not in corners:
            continue
        r_i = float(radius.get(i, 0.0)) if isinstance(radius, dict) else float(radius)
        u, v = pts[i - 1] - pts[i], pts[(i + 1) % len(pts)] - pts[i]
        if min(np.linalg.norm(u), np.linalg.norm(v)) < 1e-6:
            raise ValueError("Repeated path point")
        u, v = u / np.linalg.norm(u), v / np.linalg.norm(v)
        angle = atan2(np.linalg.norm(np.cross(u, v)), -np.dot(u, v))
        if angle < 1e-7 or r_i == 0:
            continue
        tangent = r_i * tan(angle / 2)
        bisector = (u + v) / np.linalg.norm(u + v)
        entries[i], exits[i] = pts[i] + tangent * u, pts[i] + tangent * v
        middle = pts[i] + bisector * (r_i / cos(angle / 2) - r_i)
        arcs[i] = GC_MakeArcOfCircle(gp_Pnt(*entries[i]), gp_Pnt(*middle), gp_Pnt(*exits[i])).Value()
        length += angle * r_i
    wire = BRepBuilderAPI_MakeWire()
    for i in range(len(pts) if closed else len(pts) - 1):
        j = (i + 1) % len(pts)
        delta = entries[j] - exits[i]
        if np.dot(delta, pts[j] - pts[i]) < -1e-6:
            raise ValueError("Bend radius exceeds available tangent length")
        if np.linalg.norm(delta) > 1e-6:
            wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*exits[i]), gp_Pnt(*entries[j])).Edge())
            length += np.linalg.norm(delta)
        if j in arcs:
            wire.Add(BRepBuilderAPI_MakeEdge(arcs[j]).Edge())
    return wire.Wire(), float(length), exits[0]


def sweep(path, section, frenet=False):
    builder = BRepOffsetAPI_MakePipeShell(path)
    builder.SetMode(frenet)
    builder.Add(section)
    builder.Build()
    if not builder.IsDone() or not builder.MakeSolid():
        raise ValueError("Invalid sweep")
    return builder.Shape()


def circle(point, normal, radius):
    curve = gp_Circ(gp_Ax2(gp_Pnt(*point), gp_Dir(*normal)), radius)
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curve).Edge()).Wire()


def swept_run(points, bend, outer, inner=0, closed=False, rectangular=None):
    path, length, start = rounded_path(points, bend, closed)
    tangent = np.subtract(points[1], points[0], dtype=float)
    tangent /= np.linalg.norm(tangent)

    def section(radius):
        if rectangular is None:
            return circle(start, tangent, radius)
        width, height = rectangular
        u = np.cross(Z if abs(tangent[2]) < 0.99 else X, tangent)
        u /= np.linalg.norm(u)
        v = np.cross(tangent, u)
        return polygon(
            [
                start + a * u * (width / 2 - radius) + b * v * (height / 2 - radius)
                for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
        )

    shape = sweep(path, section(outer))
    if inner:
        shape = cut(shape, sweep(path, section(inner)))
    return shape, length


def helix(radius, pitch, height, z, *, wire_radius=None, crest=None):
    """Sweep a circular wire or trapezoidal flank along a cylindrical p-curve."""
    if min(radius, pitch, height) <= 0 or height / pitch > 1100:
        raise ValueError("Invalid winding dimensions")
    # Reuse whole-turn sections. A single high-degree spline loses accuracy
    # on long threaded rods and reinforcement cages.
    span = 8 * pitch
    if height > span + 1e-6:
        repeat = int(height // span)
        segment = helix(radius, pitch, span, z, wire_radius=wire_radius, crest=crest)
        parts = [transform(segment, (0, 0, k * span)) for k in range(repeat)]
        if height - repeat * span > 1e-6:
            parts.append(
                helix(
                    radius,
                    pitch,
                    height - repeat * span,
                    z + repeat * span,
                    wire_radius=wire_radius,
                    crest=crest,
                )
            )
        return compound(parts)
    surface = Geom_CylindricalSurface(gp_Ax3(), radius)
    line = Geom2d_Line(gp_Pnt2d(0, z), gp_Dir2d(2 * pi, pitch))
    edge = BRepBuilderAPI_MakeEdge(line, surface, 0.0, hypot(2 * pi, pitch) * height / pitch).Edge()
    BRepLib.BuildCurves3d_s(edge)
    path = BRepBuilderAPI_MakeWire(edge).Wire()
    if wire_radius:
        section = circle((radius, 0, z), (0, 2 * pi * radius, pitch), wire_radius)
    else:
        section = polygon(
            [
                (radius, 0, z - 0.4 * pitch),
                (crest, 0, z - 0.07 * pitch),
                (crest, 0, z + 0.07 * pitch),
                (radius, 0, z + 0.4 * pitch),
            ]
        )
    return sweep(path, section, True)
