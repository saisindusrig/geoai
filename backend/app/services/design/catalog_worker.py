"""Fixed subprocess entry. Keep IfcOpenShell and OCP in separate processes."""

import json
import math
from pathlib import Path
import sys


def build(recipe):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from .native_catalog import CatalogSolid
    from .native_shapes import transform

    model = CatalogSolid(recipe)
    shape = model.build()
    scale = recipe["scale"]
    if any(s != 1 for s in scale):
        shape = transform(shape, scale=scale)
    if (
        shape.IsNull()
        or not TopExp_Explorer(shape, TopAbs_SOLID).More()
        or not BRepCheck_Analyzer(shape).IsValid()
    ):
        raise ValueError("Invalid CAD solid")
    return model, shape


def winding_mesh(model, detailed, scale):
    """Index the sweep by turn and flank. Uniform sampling avoids spline over-refinement."""
    import numpy as np
    from app.experimental.cad_geometry import mesh_faces
    from .native_shapes import transform

    radius, pitch, height, z0, crest, wire = model.winding
    segments = math.ceil(height / pitch * (64 if detailed else 24))
    theta = np.linspace(0, 2 * math.pi * height / pitch, segments + 1)[:, None]
    if wire:
        angles = np.linspace(0, 2 * math.pi, 48 if detailed else 16, endpoint=False)
        rise = math.atan2(pitch, 2 * math.pi * radius)
        r = radius + wire * np.cos(angles)
        tangent = -wire * np.sin(angles) * math.sin(rise)
        dz = wire * np.sin(angles) * math.cos(rise)
    else:
        r = np.array([radius, crest, crest, radius])
        tangent = 0
        dz = pitch * np.array([-0.4, -0.07, 0.07, 0.4])
    n = len(r)
    if (segments + 1) * n > 240000:
        raise ValueError("Winding mesh limit exceeded")
    pts = (
        np.stack(
            [
                r * np.cos(theta) - tangent * np.sin(theta),
                r * np.sin(theta) + tangent * np.cos(theta),
                z0 + theta * pitch / (2 * math.pi) + dz,
            ],
            axis=2,
        ).reshape(-1, 3)
        * np.asarray(scale)
        / 1000
    )
    i = np.arange(n * segments)
    j = i + 1 - (i % n == n - 1) * n
    faces = np.concatenate([np.column_stack([i, i + n, j]), np.column_stack([j, i + n, j + n])]).tolist()
    end = segments * n
    for k in range(1, n - 1):
        faces.extend([[0, k, k + 1], [end, end + k + 1, end + k]])
    if model.winding_axis:
        axial, start, sign = model.winding_axis
        pts /= np.array(scale)
        pts[:, 2] = start / 1000 + sign * pts[:, 2]
        if axial == 0:
            pts = pts[:, [2, 0, 1]]
        pts *= np.array(scale)
        if sign < 0:
            faces = [tri[::-1] for tri in faces]
    positions = pts.tolist()
    if model.base is not None:
        base = mesh_faces(transform(model.base, scale=scale), 0.01, 0.16, unit_scale=0.001)
        faces.extend((np.array(base["triangles"]) + len(positions)).tolist())
        positions.extend(base["positions"])
    return {"positions": positions, "triangles": faces, "units": "m"}


def evaluate(recipe, detail, *, built=None):
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepTools import BRepTools
    from OCP.BRepGProp import BRepGProp
    from OCP.Bnd import Bnd_Box
    from OCP.GProp import GProp_GProps
    from app.experimental.cad_geometry import mesh_faces
    from .catalog_cad import recipe_key
    import numpy as np

    model, shape = built if built is not None else build(recipe)
    body, surface = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, body, 1e-7)
    BRepGProp.SurfaceProperties_s(shape, surface, 1e-6)
    volume = body.Mass()
    scale = recipe["scale"]
    if volume <= 0 or not math.isfinite(volume):
        raise ValueError("Invalid solid volume")
    if model.analytic is not None and not math.isclose(
        model.analytic * math.prod(scale), volume, rel_tol=1e-5
    ):
        raise ValueError("Analytical and native volumes disagree")
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, bounds, False, False)

    def coordinates(point):
        return [v / 1000 for v in (point.X(), point.Y(), point.Z())]

    lo, hi = coordinates(bounds.CornerMin()), coordinates(bounds.CornerMax())
    size = [b - a for a, b in zip(lo, hi)]
    section = None
    if model.section:
        model.anchors.update(node_i=[0, 0, -model.section / 2000], node_j=[0, 0, model.section / 2000])
        # Subtract the longitudinal extrusion's parallel-axis term.
        inertia = body.MatrixOfInertia()
        length = model.section * scale[2]
        section = {
            "area_m2": volume / length * 1e-6,
            "iy_m4": (inertia.Value(1, 1) / length - volume * length / 12) * 1e-12,
            "iz_m4": (inertia.Value(2, 2) / length - volume * length / 12) * 1e-12,
            "iyz_m4": -inertia.Value(1, 2) / length * 1e-12,
        }
    length = model.length
    if model.section or recipe["profile"] in ("rcc_column", "pile", "hex_bolt", "threaded_rod"):
        length *= scale[2]
    elif len(set(scale)) == 1:
        length *= scale[0]
    elif scale != [1, 1, 1]:
        length = 0
    result = {
        "version": recipe["version"],
        "hash": recipe_key(recipe),
        "profile": recipe["profile"],
        "bounds_m": lo + hi,
        "centroid_m": coordinates(body.CentreOfMass()),
        "volume_m3": volume * 1e-9,
        "surface_area_m2": surface.Mass() * 1e-6,
        "length_m": length / 1000 if length else None,
        "section": section,
        "method": "closed form + solid integration" if model.analytic is not None else "solid integration",
        "source": recipe["dimensions"].get("dimension_source", "standard_catalog"),
        "assumptions": model.notes,
        "anchors": model.anchors,
        "geometry_backend": "ocp_worker",
        "diagnostics": {"worker_brep_valid": True},
    }
    if detail == "metrics":
        return result
    # A bounded angular deflection keeps even thin circular shells accurate.
    detailed = detail == "detailed"
    for angle in (0.21, 0.13, 0.085) if detailed else (0.48,):
        if model.winding:
            mesh = winding_mesh(model, detailed, scale)
        else:
            BRepTools.Clean_s(shape)
            mesh = mesh_faces(
                shape,
                max(0.003, min(size) * 2) * (angle / 0.21) ** 2,
                angle,
                unit_scale=0.001,
                max_vertices=250000,
            )
        pts = np.array(mesh["positions"])
        faces = np.array(mesh["triangles"])
        a, b, c = pts[faces].transpose(1, 0, 2)
        signed_volume = np.einsum("ij,ij->", a, np.cross(b, c)) / 6
        error = abs(signed_volume / result["volume_m3"] - 1)
        if not detailed or error <= 0.005:
            break
    if detailed and error > 0.005:
        raise ValueError(f"Mesh volume error {error:.2%} exceeds 0.5%")
    result.update(mesh=mesh, mesh_volume_error=error)
    return result


def write_step(items, path):
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString as Text
    from OCP.TDataStd import TDataStd_Name
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.Interface import Interface_Static
    from OCP.IFSelect import IFSelect_RetDone
    from .catalog_cad import recipe_key
    from .native_shapes import transform

    doc = TDocStd_Document(Text("BinXCAF"))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)
    assembly = tool.NewShape()
    TDataStd_Name.Set_s(assembly, Text("StruvoCivil"))
    labels = {}
    for item in items:
        try:
            key = recipe_key(item["recipe"])
            if key not in labels:
                _, shape = build(item["recipe"])
                label = tool.AddShape(shape, False)
                TDataStd_Name.Set_s(label, Text(item["name"] or item["id"], True))
                labels[key] = (label, shape)
            label, shape = labels[key]
            tf = item["transform"]
            location = transform(
                shape, [v * 1000 for v in tf.get("position", [0, 0, 0])], tf.get("rotation_deg", [0, 0, 0])
            ).Location()
            # The definition already includes any intrinsic local placement.
            loc = location.Multiplied(shape.Location().Inverted())
            instance = tool.AddComponent(assembly, label, loc)
            TDataStd_Name.Set_s(instance, Text(item["id"], True))
        except Exception as exc:
            raise ValueError(f"{item['id']}: {exc}") from exc
    tool.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    writer.SetNameMode(True)
    if not writer.Transfer(doc) or writer.Write(str(path)) != IFSelect_RetDone:
        raise ValueError("STEP transfer failed")


def main():
    operation, directory = sys.argv[-2:]
    root = Path(directory)
    try:
        request = json.load(sys.stdin.buffer)
        path = root / "result"
        if operation == "step":
            write_step(request["items"], path)
        elif operation == "ifc":
            from app.services.exports.native_ifc import write_ifc

            write_ifc(request, path)
        elif operation in ("inspect", "inspect_ifc"):
            if operation == "inspect":
                from .catalog_inspection import inspect_solids
                results = inspect_solids(request)
            else:
                from app.services.exports.native_ifc import inspect_ifc
                results = inspect_ifc(request["items"])
            path.write_text(json.dumps(results, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        elif operation == "mesh":
            results = []
            for item in request["items"]:
                try:
                    results.append(evaluate(item["recipe"], request["detail"]))
                except Exception as exc:
                    results.append({"error": str(exc) or "Geometry construction failed"})
            path.write_text(json.dumps(results, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        else:
            raise ValueError("Unknown CAD operation")
    except Exception as exc:
        (root / "error").write_text(str(exc) or "Geometry compilation failed", encoding="utf-8")
