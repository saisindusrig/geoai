"""Pure-Python IFC (ISO-10303-21 STEP) importer converting IFC geometry + metadata to GLB."""

from __future__ import annotations

import base64
import math
import re
from typing import Any

import numpy as np
import trimesh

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
}

SKIP_IFC_TYPES = {
    "IFCPROJECT",
    "IFCSITE",
    "IFCBUILDING",
    "IFCBUILDINGSTOREY",
    "IFCSPATIALZONE",
    "IFCRELAGGREGATES",
    "IFCRELCONTAINEDINSPATIALSTRUCTURE",
    "IFCRELREFERENCEDINSPATIALSTRUCTURE",
    "IFCRELDEFINESBYPROPERTIES",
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
        for srid in shape_reps:
            if srid in entities and entities[srid][0] == "IFCSHAPEREPRESENTATION":
                items = _ref_list(entities[srid][1][3]) if len(entities[srid][1]) > 3 else []
                for item_id in items:
                    m = _build_solid_mesh(entities, item_id)
                    if m is not None:
                        element_meshes.append(m)

        if not element_meshes:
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

    return {
        "filename": filename,
        "element_count": len(elements_meta),
        "elements": elements_meta,
        "glb_data_url": f"data:model/gltf-binary;base64,{glb_b64}",
    }
