"""Pure-Python IFC (ISO-10303-21 STEP) importer converting IFC geometry + metadata to GLB."""

from __future__ import annotations

import base64
import math
import re
from typing import Any

import numpy as np
import trimesh

from app.domain.universal_component import UniversalComponentProperties
from app.services.exports.ifc_semantics import MATERIAL_DENSITY_KG_M3, classify_tier

IFC_TYPE_COLORS: dict[str, tuple[int, int, int, int]] = {
    "IFCWALL": (214, 211, 209, 255),
    "IFCWALLSTANDARDCASE": (214, 211, 209, 255),
    "IFCCOLUMN": (148, 163, 184, 255),
    "IFCBEAM": (100, 116, 139, 255),
    "IFCSLAB": (203, 213, 225, 255),
    "IFCROOF": (180, 83, 9, 255),
    "IFCCURTAINWALL": (56, 189, 248, 190),
    "IFCWINDOW": (56, 189, 248, 180),
    "IFCDOOR": (146, 64, 14, 255),
    "IFCRAILING": (71, 85, 105, 255),
    "IFCPIPESEGMENT": (16, 185, 129, 255),
    "IFCDUCTSEGMENT": (245, 158, 11, 255),
    "IFCPILE": (120, 113, 108, 255),
    "IFCFOOTING": (168, 162, 158, 255),
    "IFCREINFORCINGBAR": (239, 68, 68, 255),
    "IFCTENDON": (234, 179, 8, 255),
    "IFCSTAIR": (148, 163, 184, 255),
    "IFCRAMP": (148, 163, 184, 255),
    "IFCCOVERING": (100, 116, 139, 255),
    "IFCMEMBER": (99, 102, 241, 255),
    "IFCPLATE": (71, 85, 105, 255),
    "IFCBEARING": (245, 158, 11, 255),
    "IFCMECHANICALFASTENER": (51, 65, 85, 255),
    "IFCRAIL": (90, 98, 110, 255),
    "IFCCOURSE": (60, 64, 72, 255),
    "IFCPAVEMENT": (60, 64, 72, 255),
    "IFCBOREHOLE": (161, 136, 127, 255),
    "IFCGEOTECHNICALSTRATUM": (141, 110, 99, 255),
    "IFCEARTHWORKSCUT": (146, 64, 14, 255),
    "IFCEARTHWORKSFILL": (180, 83, 9, 255),
}

SKIP_IFC_TYPES = {
    "IFCPROJECT",
    "IFCSITE",
    "IFCBUILDING",
    "IFCBUILDINGSTOREY",
    "IFCBRIDGE",
    "IFCBRIDGEPART",
    "IFCROAD",
    "IFCROADPART",
    "IFCRAILWAY",
    "IFCRAILWAYPART",
    "IFCMARINEFACILITY",
    "IFCMARINEPART",
    "IFCFACILITY",
    "IFCFACILITYPART",
    "IFCFACILITYPARTCOMMON",
    "IFCALIGNMENT",
    "IFCALIGNMENTHORIZONTAL",
    "IFCALIGNMENTVERTICAL",
    "IFCALIGNMENTSEGMENT",
    "IFCPROJECTEDCRS",
    "IFCMAPCONVERSION",
    "IFCELEMENTASSEMBLY",
    "IFCSPATIALZONE",
    "IFCRELAGGREGATES",
    "IFCRELNESTS",
    "IFCRELCONTAINEDINSPATIALSTRUCTURE",
    "IFCRELREFERENCEDINSPATIALSTRUCTURE",
    "IFCRELDEFINESBYPROPERTIES",
    "IFCRELASSOCIATESMATERIAL",
    "IFCMATERIAL",
    "IFCSTYLEDITEM",
    "IFCSURFACESTYLE",
    "IFCSURFACESTYLERENDERING",
    "IFCPRESENTATIONSTYLEASSIGNMENT",
    "IFCCOLOURRGB",
    "IFCANNOTATION",
    "IFCGRID",
    "IFCSPACE",
}

_TWO_D_REP_IDENTIFIERS = {"FootPrint", "Axis", "Annotation"}
_THREE_D_REP_IDENTIFIERS = {"Body", "Facetation", "MappedRepresentation"}


def _is_3d_shape_representation(s_args: list[str]) -> bool:
    rep_ident = _unquote(s_args[1]) if len(s_args) > 1 else ""
    rep_type = _unquote(s_args[2]) if len(s_args) > 2 else ""
    if rep_ident in _TWO_D_REP_IDENTIFIERS:
        return False
    return rep_ident in _THREE_D_REP_IDENTIFIERS or rep_type == "MappedRepresentation"


def _extract_2d_points_from_rep(
    entities: dict[int, tuple[str, list[str]]],
    item_id: int,
    placement_mat: np.ndarray,
) -> list[tuple[float, float]]:
    """Extract 2D XY polyline vertices from 2D IFC curve entities."""
    if item_id not in entities:
        return []
    itype, iargs = entities[item_id]
    pts: list[tuple[float, float]] = []
    if itype == "IFCPOLYLINE" and iargs:
        for pid in _ref_list(iargs[0]):
            if pid in entities and entities[pid][0] == "IFCCARTESIANPOINT":
                coords = _float_tuple(entities[pid][1][0])
                if len(coords) >= 2:
                    v = placement_mat @ np.array([coords[0], coords[1], 0.0, 1.0], dtype=np.float64)
                    pts.append((round(float(v[0]), 5), round(float(v[1]), 5)))
    elif itype == "IFCINDEXEDPOLYCURVE" and iargs:
        pt_list_id = _ref_id(iargs[0])
        if pt_list_id and pt_list_id in entities and entities[pt_list_id][0] in {"IFCCARTESIANPOINTLIST2D", "IFCCARTESIANPOINTLIST3D"}:
            raw = entities[pt_list_id][1][0] if entities[pt_list_id][1] else ""
            for m in re.finditer(r"\(([^()]+)\)", raw):
                coords = _float_tuple(f"({m.group(1)})")
                if len(coords) >= 2:
                    v = placement_mat @ np.array([coords[0], coords[1], 0.0, 1.0], dtype=np.float64)
                    pts.append((round(float(v[0]), 5), round(float(v[1]), 5)))
    elif itype == "IFCGEOMETRICCURVESET" and iargs:
        for sub_id in _ref_list(iargs[0]):
            pts.extend(_extract_2d_points_from_rep(entities, sub_id, placement_mat))
    return pts


def parse_ifc_plan_to_cad2d(raw_bytes: bytes) -> dict[str, Any]:
    """Extract 2D Plan/Annotation/Grid/Space/FootPrint entities into a ``CadDocumentV1`` payload."""
    from app.services.cad_kernel.models import CadDocumentV1, Line2D, PolyVertex2D, Polyline2D

    text = raw_bytes.decode("utf-8", errors="replace")
    entities = _parse_step_entities(text)
    plan_records: list[dict[str, Any]] = []
    cad_entities: list[Any] = []
    layer_for_type = {
        "IFCANNOTATION": "A-ANNO-TEXT",
        "IFCGRID": "A-GRID",
        "IFCSPACE": "A-AREA-ROOM",
    }

    for eid, (etype, args) in entities.items():
        if not etype.startswith("IFC") or len(args) < 7:
            continue
        pl_id = _ref_id(args[5])
        rep_id = _ref_id(args[6])
        if rep_id is None or rep_id not in entities or entities[rep_id][0] != "IFCPRODUCTDEFINITIONSHAPE":
            continue
        placement_mat = _local_placement_matrix(entities, pl_id) if pl_id else np.eye(4, dtype=np.float64)
        shape_reps = _ref_list(entities[rep_id][1][2]) if len(entities[rep_id][1]) > 2 else []
        for srid in shape_reps:
            if srid not in entities or entities[srid][0] != "IFCSHAPEREPRESENTATION":
                continue
            s_args = entities[srid][1]
            rep_ident = _unquote(s_args[1]) if len(s_args) > 1 else ""
            if rep_ident not in _TWO_D_REP_IDENTIFIERS and etype not in layer_for_type:
                continue
            items = _ref_list(s_args[3]) if len(s_args) > 3 else []
            for item_id in items:
                pts = _extract_2d_points_from_rep(entities, item_id, placement_mat)
                if len(pts) < 2:
                    continue
                layer = layer_for_type.get(etype, "A-WALL-FULL" if rep_ident == "FootPrint" else "A-ANNO-TEXT")
                ent_id = f"ifc2d-{eid}-{srid}-{item_id}"
                plan_records.append(
                    {
                        "ifc_id": eid,
                        "ifc_type": etype,
                        "representation_identifier": rep_ident or "Plan",
                        "layer": layer,
                        "points": [list(p) for p in pts],
                    }
                )
                if len(pts) == 2:
                    cad_entities.append(Line2D(entity_id=ent_id, layer=layer, start=pts[0], end=pts[1]))
                else:
                    closed = pts[0] == pts[-1] and len(pts) >= 4
                    verts = [PolyVertex2D(x=p[0], y=p[1]) for p in (pts[:-1] if closed else pts)]
                    if len(verts) >= 2:
                        cad_entities.append(Polyline2D(entity_id=ent_id, layer=layer, vertices=verts, closed=closed))

    cad_doc = CadDocumentV1(entities=cad_entities)
    return {
        "plan_entity_count": len(plan_records),
        "plan_entities": plan_records,
        "cad_document_v1": cad_doc.model_dump(),
    }

ENTITY_RE = re.compile(r"#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;", re.DOTALL)


def _split_step_args(raw: str) -> list[str]:
    args: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "'":
            if in_str and i + 1 < len(raw) and raw[i + 1] == "'":
                cur.append("''")
                i += 2
                continue
            in_str = not in_str
            cur.append(ch)
        elif not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                args.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            cur.append(ch)
        else:
            cur.append(ch)
        i += 1
    if cur or args:
        args.append("".join(cur).strip())
    return args


def _unquote(val: str) -> str:
    val = val.strip()
    m = re.match(r"^IFC[A-Z0-9_]+\((.*)\)$", val, re.DOTALL)
    if m:
        val = m.group(1).strip()
    if len(val) >= 2 and val.startswith("'") and val.endswith("'"):
        return val[1:-1].replace("''", "'")
    return val


def _ref_id(val: str) -> int | None:
    val = val.strip()
    if val.startswith("#"):
        try:
            return int(val[1:])
        except ValueError:
            return None
    return None


def _ref_list(val: str) -> list[int]:
    val = val.strip()
    if val.startswith("(") and val.endswith(")"):
        val = val[1:-1]
    out: list[int] = []
    for item in _split_step_args(val):
        rid = _ref_id(item)
        if rid is not None:
            out.append(rid)
    return out


def _float_tuple(val: str) -> list[float]:
    val = val.strip()
    if val.startswith("(") and val.endswith(")"):
        val = val[1:-1]
    out: list[float] = []
    for item in _split_step_args(val):
        try:
            out.append(float(item))
        except ValueError:
            pass
    return out


def _parse_step_entities(text: str) -> dict[int, tuple[str, list[str]]]:
    data_idx = text.find("DATA;")
    end_idx = text.find("ENDSEC;", data_idx if data_idx >= 0 else 0)
    body = text[data_idx + 5 : end_idx if end_idx >= 0 else len(text)] if data_idx >= 0 else text

    entities: dict[int, tuple[str, list[str]]] = {}
    for stmt in body.split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        m = ENTITY_RE.match(stmt + ";")
        if m:
            eid = int(m.group(1))
            etype = m.group(2).upper()
            args = _split_step_args(m.group(3))
            entities[eid] = (etype, args)
    return entities


def _axis2_matrix(entities: dict[int, tuple[str, list[str]]], axis_id: int | None) -> np.ndarray:
    mat = np.eye(4, dtype=np.float64)
    if axis_id is None or axis_id not in entities:
        return mat
    etype, args = entities[axis_id]
    if etype == "IFCAXIS2PLACEMENT3D":
        loc_id = _ref_id(args[0]) if len(args) > 0 else None
        z_id = _ref_id(args[1]) if len(args) > 1 else None
        x_id = _ref_id(args[2]) if len(args) > 2 else None
        if loc_id and loc_id in entities:
            coords = _float_tuple(entities[loc_id][1][0])
            if len(coords) >= 3:
                mat[:3, 3] = coords[:3]
        z_vec = np.array([0.0, 0.0, 1.0])
        x_vec = np.array([1.0, 0.0, 0.0])
        if z_id and z_id in entities:
            zv = _float_tuple(entities[z_id][1][0])
            if len(zv) >= 3 and np.linalg.norm(zv[:3]) > 1e-8:
                z_vec = np.array(zv[:3], dtype=np.float64)
                z_vec /= np.linalg.norm(z_vec)
        if x_id and x_id in entities:
            xv = _float_tuple(entities[x_id][1][0])
            if len(xv) >= 3 and np.linalg.norm(xv[:3]) > 1e-8:
                x_vec = np.array(xv[:3], dtype=np.float64)
                x_vec -= np.dot(x_vec, z_vec) * z_vec
                if np.linalg.norm(x_vec) > 1e-8:
                    x_vec /= np.linalg.norm(x_vec)
        y_vec = np.cross(z_vec, x_vec)
        mat[:3, 0] = x_vec
        mat[:3, 1] = y_vec
        mat[:3, 2] = z_vec
    return mat


def _local_placement_matrix(
    entities: dict[int, tuple[str, list[str]]],
    pl_id: int | None,
    depth: int = 0,
) -> np.ndarray:
    if pl_id is None or pl_id not in entities or depth > 16:
        return np.eye(4, dtype=np.float64)
    etype, args = entities[pl_id]
    if etype != "IFCLOCALPLACEMENT":
        return np.eye(4, dtype=np.float64)
    parent_id = _ref_id(args[0]) if len(args) > 0 else None
    rel_id = _ref_id(args[1]) if len(args) > 1 else None
    parent_mat = _local_placement_matrix(entities, parent_id, depth + 1)
    rel_mat = _axis2_matrix(entities, rel_id)
    return parent_mat @ rel_mat


def _build_solid_mesh(
    entities: dict[int, tuple[str, list[str]]],
    solid_id: int,
) -> trimesh.Trimesh | None:
    if solid_id not in entities:
        return None
    etype, args = entities[solid_id]
    if etype == "IFCTRIANGULATEDFACESET" and len(args)>=4:
        point_list = entities.get(_ref_id(args[0]))
        if not point_list or point_list[0] != "IFCCARTESIANPOINTLIST3D":
            return None
        def triples(raw, cast):
            return [[cast(x) for x in row.split(",")] for row in re.findall(r"\(([^()]+)\)",raw)]
        points = np.asarray(triples(point_list[1][0],float))
        faces = np.asarray(triples(args[3],int))-1
        if not len(faces) or np.min(faces)<0 or np.max(faces)>=len(points):
            raise ValueError("Invalid IFC triangle reference")
        return trimesh.Trimesh(vertices=points,faces=faces,process=False)
    if etype != "IFCEXTRUDEDAREASOLID":
        return None
    prof_id = _ref_id(args[0]) if len(args) > 0 else None
    pos_id = _ref_id(args[1]) if len(args) > 1 else None
    depth = float(args[3]) if len(args) > 3 and args[3] != "$" else 1.0
    depth = max(0.05, depth)

    mesh: trimesh.Trimesh | None = None
    if prof_id and prof_id in entities:
        ptype, pargs = entities[prof_id]
        if ptype == "IFCRECTANGLEPROFILEDEF" and len(pargs) >= 5:
            sx = max(0.05, float(pargs[3]))
            sy = max(0.05, float(pargs[4]))
            mesh = trimesh.creation.box(extents=[sx, sy, depth])
            mesh.apply_translation([0.0, 0.0, depth * 0.5])
        elif ptype == "IFCCIRCLEPROFILEDEF" and len(pargs) >= 4:
            r = max(0.02, float(pargs[3]))
            mesh = trimesh.creation.cylinder(radius=r, height=depth, sections=16)
            mesh.apply_translation([0.0, 0.0, depth * 0.5])
        elif ptype == "IFCISHAPEPROFILEDEF" and len(pargs) >= 7:
            from app.services.exports.gltf_export import _extrude_polygon_mesh

            ow = max(0.04, float(pargs[3]))
            od = max(0.06, float(pargs[4]))
            tw = max(0.005, float(pargs[5]))
            tf = max(0.006, float(pargs[6]))
            hd = max(0.06, od * 0.5)
            hf = max(0.04, ow * 0.5)
            hw = max(0.008, min(hf * 0.45, tw * 0.5))
            tf_c = max(0.010, min(hd * 0.40, tf))
            poly_2d = [
                (-hf, -hd),
                (hf, -hd),
                (hf, -hd + tf_c),
                (hw, -hd + tf_c),
                (hw, hd - tf_c),
                (hf, hd - tf_c),
                (hf, hd),
                (-hf, hd),
                (-hf, hd - tf_c),
                (-hw, hd - tf_c),
                (-hw, -hd + tf_c),
                (-hf, -hd + tf_c),
            ]
            mesh = _extrude_polygon_mesh(poly_2d, depth)
            if mesh is not None:
                mesh.apply_translation([0.0, 0.0, depth * 0.5])
            else:
                mesh = trimesh.creation.box(extents=[ow, od, depth])
                mesh.apply_translation([0.0, 0.0, depth * 0.5])
        elif ptype == "IFCARBITRARYCLOSEDPROFILEDEF" and len(pargs) >= 3:
            from app.services.exports.gltf_export import _extrude_polygon_mesh

            curve_id = _ref_id(pargs[2])
            if curve_id and curve_id in entities and entities[curve_id][0] == "IFCPOLYLINE":
                pt_ids = _ref_list(entities[curve_id][1][0]) if entities[curve_id][1] else []
                pts_2d: list[list[float]] = []
                for pid in pt_ids:
                    if pid in entities and entities[pid][0] == "IFCCARTESIANPOINT":
                        coords = _float_tuple(entities[pid][1][0])
                        if len(coords) >= 2:
                            pts_2d.append([coords[0], coords[1]])
                if len(pts_2d) >= 3:
                    mesh = _extrude_polygon_mesh(pts_2d, depth)
                    if mesh is not None:
                        mesh.apply_translation([0.0, 0.0, depth * 0.5])
                    else:
                        arr = np.array(pts_2d, dtype=np.float64)
                        min_xy = arr.min(axis=0)
                        max_xy = arr.max(axis=0)
                        sx = max(0.02, float(max_xy[0] - min_xy[0]))
                        sy = max(0.02, float(max_xy[1] - min_xy[1]))
                        cx = float(0.5 * (min_xy[0] + max_xy[0]))
                        cy = float(0.5 * (min_xy[1] + max_xy[1]))
                        mesh = trimesh.creation.box(extents=[sx, sy, depth])
                        mesh.apply_translation([cx, cy, depth * 0.5])

    if mesh is None:
        mesh = trimesh.creation.box(extents=[1.0, 1.0, depth])
        mesh.apply_translation([0.0, 0.0, depth * 0.5])

    solid_mat = _axis2_matrix(entities, pos_id)
    mesh.apply_transform(solid_mat)
    return mesh


def parse_ifc_to_glb(raw_bytes: bytes, filename: str = "reference.ifc") -> dict[str, Any]:
    """Parse an IFC STEP file into a georeferenceable GLB data URI + element properties."""
    text = raw_bytes.decode("utf-8", errors="replace")
    if "ISO-10303-21" not in text and "IFC" not in text.upper():
        raise ValueError("File does not appear to be a valid ISO-10303-21 IFC STEP file")

    entities = _parse_step_entities(text)
    if not entities:
        raise ValueError("No IFC entities found in STEP file")

    # Collect property sets per element
    element_props: dict[int, dict[str, Any]] = {}
    for _, (etype, args) in entities.items():
        if etype == "IFCRELDEFINESBYPROPERTIES" and len(args) >= 6:
            targets = _ref_list(args[4])
            pset_id = _ref_id(args[5])
            if pset_id and pset_id in entities:
                pset_type, pset_args = entities[pset_id]
                props_dict: dict[str, Any] = {}
                if pset_type == "IFCPROPERTYSET" and len(pset_args) >= 5:
                    for pid in _ref_list(pset_args[4]):
                        if pid in entities and entities[pid][0] == "IFCPROPERTYSINGLEVALUE":
                            p_args = entities[pid][1]
                            pname = _unquote(p_args[0])
                            pval = p_args[2] if len(p_args) > 2 else ""
                            props_dict[pname] = _unquote(pval)
                for tid in targets:
                    element_props.setdefault(tid, {}).update(props_dict)

    scene = trimesh.Scene()
    elements_meta: list[dict[str, Any]] = []

    for eid, (etype, args) in entities.items():
        if not etype.startswith("IFC") or etype in SKIP_IFC_TYPES:
            continue
        # Check for product signature: (GlobalId, OwnerHistory, Name, ..., ObjectPlacement, Representation)
        if len(args) < 7:
            continue
        pl_id = _ref_id(args[5])
        rep_id = _ref_id(args[6])
        if pl_id is None or rep_id is None:
            continue
        if rep_id not in entities or entities[rep_id][0] != "IFCPRODUCTDEFINITIONSHAPE":
            continue

        global_id = _unquote(args[0])
        name = _unquote(args[2]) if args[2] != "$" else etype
        placement_mat = _local_placement_matrix(entities, pl_id)

        shape_reps = _ref_list(entities[rep_id][1][2]) if len(entities[rep_id][1]) > 2 else []
        element_meshes: list[trimesh.Trimesh] = []
        had_3d_rep = False
        had_2d_rep = False
        for srid in shape_reps:
            if srid in entities and entities[srid][0] == "IFCSHAPEREPRESENTATION":
                s_args = entities[srid][1]
                if not _is_3d_shape_representation(s_args):
                    had_2d_rep = True
                    continue
                had_3d_rep = True
                items = _ref_list(s_args[3]) if len(s_args) > 3 else []
                for item_id in items:
                    m = _build_solid_mesh(entities, item_id)
                    if m is not None:
                        element_meshes.append(m)

        if not element_meshes:
            # Never synthesize a 1m x 1m x 1m fallback box for 2D/skipped representations
            if had_2d_rep or not had_3d_rep:
                continue
            fallback = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
            element_meshes.append(fallback)

        combined = trimesh.util.concatenate(element_meshes) if len(element_meshes) > 1 else element_meshes[0]
        combined.apply_transform(placement_mat)
        rgba = IFC_TYPE_COLORS.get(etype, (148, 163, 184, 255))
        combined.visual = trimesh.visual.ColorVisuals(
            mesh=combined,
            face_colors=np.tile(np.array(rgba, dtype=np.uint8), (len(combined.faces), 1)),
        )

        node_name = f"ifc_{eid}_{etype}"
        combined.metadata = {
            "ifcId": eid,
            "ifcType": etype,
            "ifcName": name,
            "ifcGlobalId": global_id,
            "properties": element_props.get(eid, {}),
        }
        scene.add_geometry(combined, node_name=node_name, geom_name=node_name)
        elements_meta.append({
            "id": eid,
            "nodeName": node_name,
            "ifcType": etype,
            "name": name,
            "globalId": global_id,
            "properties": element_props.get(eid, {}),
        })

    if not elements_meta:
        raise ValueError("No 3D IFC product geometry found in STEP file")

    glb_bytes = scene.export(file_type="glb")
    glb_b64 = base64.b64encode(glb_bytes).decode("ascii")
    plan_2d = parse_ifc_plan_to_cad2d(raw_bytes)

    return {
        "filename": filename,
        "element_count": len(elements_meta),
        "elements": elements_meta,
        "glb_data_url": f"data:model/gltf-binary;base64,{glb_b64}",
        "plan_2d": {
            "entity_count": plan_2d["plan_entity_count"],
            "entities": plan_2d["plan_entities"],
        },
    }


def _rotation_matrix_to_euler_xyz_deg(rot: np.ndarray) -> list[float]:
    """Decompose orthonormal 3x3 matrix R = Rz(rz) @ Ry(ry) @ Rx(rx) into [rx, ry, rz] degrees."""
    r20 = max(-1.0, min(1.0, float(rot[2, 0])))
    ry = math.asin(-r20)
    if abs(r20) < 0.999999:
        rx = math.atan2(float(rot[2, 1]), float(rot[2, 2]))
        rz = math.atan2(float(rot[1, 0]), float(rot[0, 0]))
    else:
        rx = 0.0
        rz = math.atan2(-float(rot[0, 1]), float(rot[1, 1]))
    return [
        round(math.degrees(rx), 4),
        round(math.degrees(ry), 4),
        round(math.degrees(rz), 4),
    ]


_IFC_TYPE_TO_CATEGORY: dict[str, str] = {
    "IFCPIPESEGMENT": "pipes",
    "IFCDUCTSEGMENT": "ducts",
    "IFCFLOWSEGMENT": "pipes",
    "IFCFLOWFITTING": "pipes",
    "IFCFLOWTERMINAL": "utilities",
    "IFCCABLECARRIERSEGMENT": "utilities",
    "IFCCABLESEGMENT": "utilities",
    "IFCWALL": "wall",
    "IFCWALLSTANDARDCASE": "wall",
    "IFCCURTAINWALL": "cladding",
    "IFCWINDOW": "window",
    "IFCDOOR": "door",
    "IFCROOF": "roofing",
    "IFCRAILING": "railings",
    "IFCSTAIR": "stairs",
    "IFCRAMP": "stairs",
    "IFCCOVERING": "cladding",
    "IFCCOLUMN": "columns",
    "IFCBEAM": "beams",
    "IFCSLAB": "slabs",
    "IFCMEMBER": "bracing",
    "IFCPLATE": "gusset_plates",
    "IFCBEARING": "bearings",
    "IFCFOOTING": "footings",
    "IFCPILE": "piles",
    "IFCREINFORCINGBAR": "rebar_cages",
    "IFCTENDON": "pt_ducts",
    "IFCFASTENER": "bolts_fasteners",
    "IFCMECHANICALFASTENER": "bolts_fasteners",
    "IFCRAIL": "rail_tracks",
    "IFCCOURSE": "road_pavements",
    "IFCPAVEMENT": "road_pavements",
    "IFCBOREHOLE": "geotech_borehole",
    "IFCGEOTECHNICALSTRATUM": "soil_strata",
    "IFCEARTHWORKSCUT": "excavation",
    "IFCEARTHWORKSFILL": "backfill",
}


def _parse_scalar_ifc_val(raw: str) -> Any:
    txt = _unquote(raw)
    if raw.strip().startswith("IFCBOOLEAN("):
        return txt.upper() in (".T.", "TRUE", "1")
    if txt in (".T.", "TRUE"):
        return True
    if txt in (".F.", "FALSE"):
        return False
    if raw.strip().startswith("IFCINTEGER("):
        try:
            return int(float(txt))
        except ValueError:
            return txt
    if raw.strip().startswith("IFCREAL("):
        try:
            return float(txt)
        except ValueError:
            return txt
    return txt


def _infer_material_family(mat_name: str, category: str) -> str:
    txt = f"{mat_name} {category}".lower()
    if any(k in txt for k in ("steel", "yst", "e250", "e350", "a992", "plate", "fastener", "bolt", "rail", "bearing")):
        return "steel"
    if "rebar" in txt or "fe500" in txt or "tendon" in txt:
        return "rebar"
    if "asphalt" in txt or "bitumen" in txt or "pavement" in txt:
        return "asphalt"
    if "timber" in txt or "glulam" in txt or "clt" in txt:
        return "timber"
    if "earth" in txt or "soil" in txt or "stratum" in txt or "excav" in txt:
        return "earth"
    return "concrete"


def parse_ifc_to_components(
    raw_bytes: bytes,
    *,
    discipline: str = "MEP",
    model_prefix: str = "fed",
    offset_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_z_deg: float = 0.0,
    editable: bool = False,
) -> list[dict[str, Any]]:
    """Parse an external IFC4 / IFC4X3 STEP file into StruvoCivil 3D component dicts."""
    text = raw_bytes.decode("utf-8", errors="replace")
    if "ISO-10303-21" not in text and "IFC" not in text.upper():
        raise ValueError("File does not appear to be a valid ISO-10303-21 IFC STEP file")

    entities = _parse_step_entities(text)
    if not entities:
        raise ValueError("No IFC entities found in STEP file")

    element_props: dict[int, dict[str, Any]] = {}
    element_qto: dict[int, dict[str, float]] = {}
    element_materials: dict[int, str] = {}
    for _, (etype, args) in entities.items():
        if etype == "IFCRELDEFINESBYPROPERTIES" and len(args) >= 6:
            targets = _ref_list(args[4])
            pset_id = _ref_id(args[5])
            if pset_id and pset_id in entities:
                pset_type, pset_args = entities[pset_id]
                props_dict: dict[str, Any] = {}
                qto_dict: dict[str, float] = {}
                if pset_type == "IFCPROPERTYSET" and len(pset_args) >= 5:
                    for pid in _ref_list(pset_args[4]):
                        if pid in entities and entities[pid][0] == "IFCPROPERTYSINGLEVALUE":
                            p_args = entities[pid][1]
                            pname = _unquote(p_args[0])
                            pval = p_args[2] if len(p_args) > 2 else ""
                            props_dict[pname] = _parse_scalar_ifc_val(pval) if editable else _unquote(pval)
                elif pset_type == "IFCELEMENTQUANTITY" and len(pset_args) >= 6:
                    for qid in _ref_list(pset_args[5]):
                        if qid in entities:
                            qt, qargs = entities[qid]
                            qname = _unquote(qargs[0]) if qargs else qt
                            if len(qargs) >= 4:
                                try:
                                    qto_dict[qname] = float(qargs[3])
                                except (TypeError, ValueError):
                                    pass
                for tid in targets:
                    if props_dict:
                        element_props.setdefault(tid, {}).update(props_dict)
                    if qto_dict:
                        element_qto.setdefault(tid, {}).update(qto_dict)
        elif etype == "IFCRELASSOCIATESMATERIAL" and len(args) >= 6:
            targets = _ref_list(args[4])
            mat_id = _ref_id(args[5])
            if mat_id and mat_id in entities and entities[mat_id][0] == "IFCMATERIAL":
                m_args = entities[mat_id][1]
                mat_name = _unquote(m_args[0]) if m_args else ""
                for tid in targets:
                    element_materials[tid] = mat_name

    fed_mat = np.eye(4, dtype=np.float64)
    if abs(rotation_z_deg) > 1e-8:
        rad = math.radians(rotation_z_deg)
        c, s = math.cos(rad), math.sin(rad)
        fed_mat[0, 0], fed_mat[0, 1] = c, -s
        fed_mat[1, 0], fed_mat[1, 1] = s, c
    fed_mat[:3, 3] = [float(offset_xyz[0]), float(offset_xyz[1]), float(offset_xyz[2])]

    norm_disc = str(discipline or "MEP").strip().upper()
    components: list[dict[str, Any]] = []

    for eid, (etype, args) in entities.items():
        if not etype.startswith("IFC") or etype in SKIP_IFC_TYPES:
            continue
        if len(args) < 7:
            continue
        pl_id = _ref_id(args[5])
        rep_id = _ref_id(args[6])
        if pl_id is None or rep_id is None:
            continue
        if rep_id not in entities or entities[rep_id][0] != "IFCPRODUCTDEFINITIONSHAPE":
            continue

        global_id = _unquote(args[0])
        name = _unquote(args[2]) if args[2] != "$" else f"{etype}_{eid}"
        placement_mat = fed_mat @ _local_placement_matrix(entities, pl_id)

        shape_reps = _ref_list(entities[rep_id][1][2]) if len(entities[rep_id][1]) > 2 else []
        solid_ids: list[int] = []
        element_meshes: list[trimesh.Trimesh] = []
        for srid in shape_reps:
            if srid in entities and entities[srid][0] == "IFCSHAPEREPRESENTATION":
                s_args = entities[srid][1]
                if not _is_3d_shape_representation(s_args):
                    continue
                items = _ref_list(s_args[3]) if len(s_args) > 3 else []
                for item_id in items:
                    m = _build_solid_mesh(entities, item_id)
                    if m is not None:
                        solid_ids.append(item_id)
                        element_meshes.append(m)

        if not element_meshes:
            continue

        comp_id = f"{model_prefix}-{eid}-{re.sub(r'[^a-z0-9]+', '-', global_id.lower()).strip('-') or etype.lower()}"
        category = _IFC_TYPE_TO_CATEGORY.get(etype, norm_disc.lower())
        rgba = IFC_TYPE_COLORS.get(etype, (16, 185, 129, 255))
        hex_color = f"#{rgba[0]:02X}{rgba[1]:02X}{rgba[2]:02X}"

        geometry: dict[str, Any] | None = None
        position = [0.0, 0.0, 0.0]
        rotation_deg = [0.0, 0.0, 0.0]

        # Exact single-solid representation when possible (cylinder or oriented box)
        if len(solid_ids) == 1:
            sid = solid_ids[0]
            s_etype, s_args = entities[sid]
            if s_etype == "IFCEXTRUDEDAREASOLID":
                prof_id = _ref_id(s_args[0]) if len(s_args) > 0 else None
                pos_id = _ref_id(s_args[1]) if len(s_args) > 1 else None
                depth = max(0.05, float(s_args[3]) if len(s_args) > 3 and s_args[3] != "$" else 1.0)
                total_mat = placement_mat @ _axis2_matrix(entities, pos_id)
                if prof_id and prof_id in entities:
                    ptype, pargs = entities[prof_id]
                    if ptype == "IFCCIRCLEPROFILEDEF" and len(pargs) >= 4:
                        r = max(0.01, float(pargs[3]))
                        p_start = (total_mat @ np.array([0.0, 0.0, 0.0, 1.0]))[:3]
                        p_end = (total_mat @ np.array([0.0, 0.0, depth, 1.0]))[:3]
                        geometry = {
                            "kind": "cylinder",
                            "start": [round(float(v), 5) for v in p_start],
                            "end": [round(float(v), 5) for v in p_end],
                            "radius_m": round(r, 5),
                        }
                    elif ptype == "IFCRECTANGLEPROFILEDEF" and len(pargs) >= 5:
                        sx = max(0.02, float(pargs[3]))
                        sy = max(0.02, float(pargs[4]))
                        center_pt = (total_mat @ np.array([0.0, 0.0, depth * 0.5, 1.0]))[:3]
                        geometry = {
                            "kind": "box",
                            "size": [round(sx, 5), round(sy, 5), round(depth, 5)],
                        }
                        position = [round(float(v), 5) for v in center_pt]
                        rotation_deg = _rotation_matrix_to_euler_xyz_deg(total_mat[:3, :3])
                    elif ptype == "IFCISHAPEPROFILEDEF" and len(pargs) >= 7:
                        ow = max(0.04, float(pargs[3]))
                        od = max(0.06, float(pargs[4]))
                        tw = max(0.005, float(pargs[5]))
                        tf = max(0.006, float(pargs[6]))
                        hd = max(0.06, od * 0.5)
                        hf = max(0.04, ow * 0.5)
                        hw = max(0.008, min(hf * 0.45, tw * 0.5))
                        tf_c = max(0.010, min(hd * 0.40, tf))
                        poly_raw = [
                            (-hf, -hd),
                            (hf, -hd),
                            (hf, -hd + tf_c),
                            (hw, -hd + tf_c),
                            (hw, hd - tf_c),
                            (hf, hd - tf_c),
                            (hf, hd),
                            (-hf, hd),
                            (-hf, hd - tf_c),
                            (-hw, hd - tf_c),
                            (-hw, -hd + tf_c),
                            (-hf, -hd + tf_c),
                        ]
                        poly_2d = [[round(x, 4), round(y, 4)] for x, y in poly_raw]
                        center_pt = (total_mat @ np.array([0.0, 0.0, depth * 0.5, 1.0]))[:3]
                        geometry = {
                            "kind": "extrusion",
                            "size": [round(ow, 5), round(od, 5), round(depth, 5)],
                            "height_m": round(depth, 5),
                            "footprint_xy": poly_2d,
                        }
                        position = [round(float(v), 5) for v in center_pt]
                        rotation_deg = _rotation_matrix_to_euler_xyz_deg(total_mat[:3, :3])
                    elif ptype == "IFCARBITRARYCLOSEDPROFILEDEF" and len(pargs) >= 3:
                        curve_id = _ref_id(pargs[2])
                        if curve_id and curve_id in entities and entities[curve_id][0] == "IFCPOLYLINE":
                            pt_ids = _ref_list(entities[curve_id][1][0]) if entities[curve_id][1] else []
                            pts_2d = []
                            for pid in pt_ids:
                                if pid in entities and entities[pid][0] == "IFCCARTESIANPOINT":
                                    coords = _float_tuple(entities[pid][1][0])
                                    if len(coords) >= 2:
                                        pts_2d.append([round(coords[0], 4), round(coords[1], 4)])
                            if len(pts_2d) >= 2 and pts_2d[0] == pts_2d[-1]:
                                pts_2d.pop()
                            if len(pts_2d) >= 3:
                                xs = [p[0] for p in pts_2d]
                                ys = [p[1] for p in pts_2d]
                                sx = max(0.02, max(xs) - min(xs))
                                sy = max(0.02, max(ys) - min(ys))
                                center_pt = (total_mat @ np.array([0.0, 0.0, depth * 0.5, 1.0]))[:3]
                                geometry = {
                                    "kind": "extrusion",
                                    "size": [round(sx, 5), round(sy, 5), round(depth, 5)],
                                    "height_m": round(depth, 5),
                                    "footprint_xy": pts_2d,
                                }
                                position = [round(float(v), 5) for v in center_pt]
                                rotation_deg = _rotation_matrix_to_euler_xyz_deg(total_mat[:3, :3])

        if geometry is None:
            combined = trimesh.util.concatenate(element_meshes) if len(element_meshes) > 1 else element_meshes[0].copy()
            combined.apply_transform(placement_mat)
            bmin, bmax = combined.bounds[0], combined.bounds[1]
            extents = np.maximum(bmax - bmin, 0.02)
            center_pt = 0.5 * (bmin + bmax)
            geometry = {
                "kind": "box",
                "size": [round(float(extents[0]), 5), round(float(extents[1]), 5), round(float(extents[2]), 5)],
            }
            position = [round(float(center_pt[0]), 5), round(float(center_pt[1]), 5), round(float(center_pt[2]), 5)]

        props_e = element_props.get(eid, {})
        qto_e = element_qto.get(eid, {})
        mat_label = element_materials.get(eid, "")
        mat_family = str(props_e.get("material_family") or _infer_material_family(mat_label, category))
        tier = str(props_e.get("structural_tier") or classify_tier({"category": category}))
        layer_grp = str(props_e.get("layer_group") or category)
        size_xyz = geometry.get("size") or (
            [round(float(geometry["radius_m"]) * 2.0, 5), round(float(geometry["radius_m"]) * 2.0, 5), 1.0]
            if geometry.get("kind") == "cylinder"
            else [1.0, 1.0, 1.0]
        )
        vol_est = float(
            qto_e.get("NetVolume")
            or props_e.get("AnalyticalVolumeM3")
            or props_e.get("VolumeM3")
            or (size_xyz[0] * size_xyz[1] * size_xyz[2])
        )
        mass_est = float(
            qto_e.get("NetWeight")
            or props_e.get("AnalyticalMassKg")
            or (vol_est * MATERIAL_DENSITY_KG_M3.get(mat_family, 2400.0))
        )
        len_est = float(qto_e.get("Length") or props_e.get("LengthM") or max(size_xyz))

        comp_dict: dict[str, Any] = {
            "id": str(props_e.get("ComponentId") or comp_id) if editable and props_e.get("ComponentId") else comp_id,
            "name": name,
            "category": category,
            "discipline": norm_disc,
            "structural_tier": tier,
            "layer_group": layer_grp,
            "material_family": mat_family,
            "ifcType": etype,
            "visible": True,
            "locked": not editable,
            "geometry": geometry if not (editable and "size" not in geometry) else {**geometry, "size": size_xyz},
            "transform": {
                "position": position,
                "rotation_deg": rotation_deg,
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {
                "name": mat_label or f"Federated {norm_disc} ({etype})",
                "color": hex_color,
                "roughness": 0.45,
                "metalness": 0.25,
            },
            "quantity": {
                "volume_m3": round(vol_est, 5),
                "mass_kg": round(mass_est, 3),
                "length_m": round(len_est, 4),
                "count": int(float(qto_e.get("Count") or 1)),
            },
            "metadata": {
                "federated": not editable,
                "ifc_imported": True,
                "discipline": norm_disc,
                "ifcId": eid,
                "ifcType": etype,
                "ifcGlobalId": global_id,
                "properties": props_e,
            },
        }
        if editable or props_e.get("ComponentId") or props_e.get("EffectiveProfile"):
            eff_profile = str(
                props_e.get("EffectiveProfile")
                or props_e.get("Profile")
                or ("cylinder" if geometry.get("kind") == "cylinder" else "box")
            )
            try:
                univ_obj = UniversalComponentProperties.model_validate(
                    {
                        "identity": {
                            "component_id": comp_dict["id"],
                            "catalog_id": str(props_e.get("CatalogId") or f"ifc.{category}"),
                            "family": str(props_e.get("Family") or norm_disc.lower()),
                            "variant": str(props_e.get("Variant") or etype),
                            "revision": int(float(props_e.get("Revision") or 1)),
                        },
                        "geometry": {
                            "profile": eff_profile,
                            "width_mm": float(props_e.get("WidthMm") or size_xyz[0] * 1000.0),
                            "height_mm": float(props_e.get("HeightMm") or size_xyz[1] * 1000.0),
                            "length_mm": float(props_e["LengthMm"]) if props_e.get("LengthMm") is not None else (
                                float(props_e["CutLengthM"]) * 1000.0 if props_e.get("CutLengthM") is not None else len_est * 1000.0
                            ),
                            "thickness_mm": float(props_e.get("ThicknessMm")) if props_e.get("ThicknessMm") is not None else None,
                            "diameter_mm": float(props_e.get("DiameterMm")) if props_e.get("DiameterMm") is not None else None,
                            "dimension_source": str(props_e.get("DimensionSource") or "ifc_import"),
                        },
                        "material": {
                            "material_id": f"{mat_family}-ifc",
                            "family": mat_family,
                            "grade": str(props_e.get("MaterialGrade") or mat_label or mat_family.upper()),
                            "density_kg_m3": MATERIAL_DENSITY_KG_M3.get(mat_family, 2400.0),
                        },
                        "placement": {
                            "position_m": list(position),
                            "rotation_deg": list(rotation_deg),
                            "scale": [1.0, 1.0, 1.0],
                        },
                        "quantities": {
                            "count": int(float(qto_e.get("Count") or 1)),
                            "length_m": round(len_est, 4),
                            "volume_m3": round(vol_est, 5),
                            "mass_kg": round(mass_est, 3),
                        },
                        "bim": {
                            "ifc_entity": etype,
                            "requested_lod": int(float(props_e.get("RequestedLOD") or 300)),
                            "achieved_lod": int(float(props_e.get("AchievedLOD") or 300)),
                            "properties": dict(props_e),
                        },
                        "construction": {
                            "assembly_id": str(props_e.get("AssemblyId")) if props_e.get("AssemblyId") else None,
                            "assembly_role": str(props_e.get("AssemblyRole")) if props_e.get("AssemblyRole") else None,
                        },
                    }
                )
                comp_dict["universal"] = univ_obj.model_dump()
            except Exception:
                pass
        components.append(comp_dict)

    if not components:
        raise ValueError("No 3D IFC product geometry found in STEP file")

    return components
