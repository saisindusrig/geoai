"""Native solid inspection. Imported only by the isolated OpenCascade worker."""
from collections import Counter
from itertools import combinations
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID, TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from .catalog_worker import build, evaluate
from .native_shapes import transform


def topology(shape):
    solids = 0
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids += 1
        explorer.Next()
    curves = Counter()
    ids = set()
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    while explorer.More():
        edge = (getattr(TopoDS, 'Edge_s', None) or TopoDS.Edge)(explorer.Current())
        explorer.Next()
        # The same edge is traversed by both adjacent faces.
        if hash(edge) in ids:
            continue
        ids.add(hash(edge))
        curve = BRepAdaptor_Curve(edge)
        curves[curve.GetType().name.removeprefix("GeomAbs_")] += 1
    return {"solids":solids, "edges_by_curve":dict(curves)}


def inspect_solids(request):
    items, tolerance = request["items"], request["tolerance_mm"]
    if not 1 <= len(items) <= 16 or not 0 <= tolerance <= 10:
        raise ValueError("Invalid inspection bounds")
    metrics, shapes, contacts = {}, {}, []
    for item in items:
        cid, recipe, tf = item["id"], item["recipe"], item["transform"]
        try:
            built = build(recipe)
            result = evaluate(recipe, "metrics", built=built)
            shape = transform(built[1], [v*1000 for v in tf["position"]], tf["rotation_deg"])
            bounds = Bnd_Box()
            BRepBndLib.AddOptimal_s(shape, bounds, False, False)
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(shape, props, 1e-7)
            center = props.CentreOfMass()
            result.update(topology(shape), world_centroid_m=[v/1000 for v in center.Coord()],
                          world_bounds_m=[v/1000 for pt in (bounds.CornerMin(), bounds.CornerMax()) for v in pt.Coord()])
            metrics[cid] = result
            shapes[cid] = (shape, bounds)
        except Exception:
            metrics[cid] = {"error":"NATIVE_GEOMETRY_UNAVAILABLE"}
    for a,b in combinations(shapes, 2):
        first, box_a = shapes[a]
        second, box_b = shapes[b]
        if box_a.Distance(box_b) > tolerance:
            continue
        try:
            distance = BRepExtrema_DistShapeShape(first, second)
            if not distance.IsDone():
                raise ValueError("Unresolved distance")
            gap = distance.Value()
            if gap > tolerance:
                continue
            volume = 0.0
            if gap <= 1e-6:
                common = BRepAlgoAPI_Common(first, second)
                if not common.IsDone():
                    raise ValueError("Unresolved solid intersection")
                props = GProp_GProps()
                BRepGProp.VolumeProperties_s(common.Shape(), props, True)
                volume = abs(props.Mass()) * 1e-9
            contacts.append(dict(ids=[a,b], gap_mm=gap, overlap_m3=volume,
                                 kind="intersection" if volume > 1e-12 else "contact" if gap <= 1e-6 else "near"))
        except Exception:
            contacts.append(dict(ids=[a,b], kind="unresolved"))
    return dict(metrics=metrics, contacts=contacts)
