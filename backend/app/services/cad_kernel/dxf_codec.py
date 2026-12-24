"""Lossless ezdxf AC1015 (R2000) / AC1032 (R2018) codec and DXF-to-kernel diff bridge."""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
import tempfile
from typing import Any, Literal

import ezdxf
from ezdxf import const as ezdxf_const
from pydantic import TypeAdapter

from app.domain.user_preferences import UserLanguage
from app.services.cad_kernel.associativity import compute_dimension_measurement, recompute_dependents
from app.services.exports.bilingual_formatter import (
    format_canonical_dimension_once,
    resolve_bilingual_label_boxes,
)
from app.services.cad_kernel.geometry import bulge_to_arc, tessellate_bulge_segment
from app.services.cad_kernel.identity import (
    XDATA_APPID,
    HandleAllocator,
    decode_struvo_xdata,
    encode_struvo_xdata,
    ensure_appid_registered,
    new_entity_id,
)
from app.services.cad_kernel.models import (
    AddArcOp,
    AddBSplineOp,
    AddBlockInsertOp,
    AddCircleOp,
    AddDetailCalloutOp,
    AddDimensionOp,
    AddEllipseOp,
    AddHatchOp,
    AddLeaderOp,
    AddLineOp,
    AddOpeningOp,
    AddPolylineOp,
    AddRevisionCloudOp,
    AddSectionCutMarkerOp,
    AddTextOp,
    AddWallOp,
    Arc2D,
    BSpline2D,
    BlockAttrDef,
    BlockDef,
    BlockInsert,
    CadCommandOp,
    CadConstraint,
    CadDocumentV1,
    CadEntity,
    CadSheetSpec,
    Circle2D,
    DeleteEntitiesOp,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    LayerDef,
    Leader2D,
    Line2D,
    MText2D,
    Opening2D,
    PolyVertex2D,
    Polyline2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    Text2D,
    Wall2D,
)
from app.services.cad_kernel.topology import _wall_point_and_tangent

_ENTITY_ADAPTER = TypeAdapter(CadEntity)

_INSUNITS_TO_M: dict[int, float] = {
    0: 1.0,       # Unitless -> treat as SI metres inside kernel
    1: 0.0254,    # Inches
    2: 0.3048,    # Feet
    3: 1609.344,  # Miles
    4: 0.001,     # Millimetres
    5: 0.01,      # Centimetres
    6: 1.0,       # Metres
    7: 1000.0,    # Kilometres
    8: 2.54e-8,
    9: 2.54e-5,
    10: 0.9144,   # Yards
}

_VERSION_MAP = {
    "AC1015": "R2000",
    "R2000": "R2000",
    "AC1032": "R2018",
    "R2018": "R2018",
}


def _dxf_layer_name(name: str) -> str:
    clean = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (name or "0"))
    return clean[:64] or "0"


def _attach_xdata(dxf_ent: Any, item: Any) -> None:
    payload = item.model_dump() if hasattr(item, "model_dump") else dict(item)
    tags = encode_struvo_xdata(payload)
    dxf_ent.set_xdata(XDATA_APPID, tags)


def _lineweight_to_dxf(lw_mm: float | None) -> int:
    if lw_mm is None:
        return -1  # BYLAYER
    return int(round(float(lw_mm) * 100.0))


def _ensure_layer(dxf_doc: Any, layer_name: str, layer_map: dict[str, LayerDef]) -> str:
    lname = _dxf_layer_name(layer_name)
    if lname not in dxf_doc.layers:
        ldef = layer_map.get(layer_name) or layer_map.get(lname)
        attribs: dict[str, Any] = {"color": ldef.aci_color if ldef else 7}
        if ldef is not None:
            attribs["lineweight"] = _lineweight_to_dxf(ldef.lineweight_mm)
            attribs["plot"] = bool(ldef.plottable)
        ly = dxf_doc.layers.add(lname, **attribs)
        if ldef and ldef.frozen:
            ly.freeze()
        if ldef and ldef.locked:
            ly.lock()
    return lname


def export_to_dxf(
    doc: CadDocumentV1,
    version: Literal["AC1015", "AC1032"] = "AC1032",
    *,
    as_bytes: bool = False,
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> str | bytes:
    """Export a CadDocumentV1 to lossless AC1015 (R2000) or AC1032 (R2018) DXF with STRUVO_CAD2D XDATA."""
    ez_ver = _VERSION_MAP.get(version, "R2018")
    dxf_doc = ezdxf.new(ez_ver, setup=True)
    dxf_doc.header["$INSUNITS"] = 6  # Metres
    dxf_doc.header["$MEASUREMENT"] = 1  # Metric
    ensure_appid_registered(dxf_doc, XDATA_APPID)

    layer_map = {ly.id: ly for ly in doc.layers}
    for ly in doc.layers:
        _ensure_layer(dxf_doc, ly.id, layer_map)

    bilingual_active = bool(bilingual_drawing_labels and language != "en")
    placed_by_id: dict[str, Any] = {}
    room_overlay_labels: list[Any] = []
    if bilingual_active:
        label_inputs: list[dict[str, Any]] = []
        for ent in doc.entities:
            if isinstance(ent, (Text2D, MText2D)):
                label_inputs.append(
                    {
                        "label_id": f"anchor::{ent.entity_id}",
                        "text": ent.text,
                        "x": ent.position[0],
                        "y": ent.position[1],
                        "height": ent.height_m,
                        "anchor": ent.anchor,
                        "kind": "annotation",
                    }
                )
                label_inputs.append(
                    {
                        "label_id": f"overlay::{ent.entity_id}",
                        "text": ent.text,
                        "x": ent.position[0],
                        "y": ent.position[1] - max(0.35, ent.height_m * 1.6),
                        "height": ent.height_m,
                        "anchor": ent.anchor,
                        "kind": "annotation",
                    }
                )
        for rm in doc.rooms:
            if rm.polygon_xy:
                cx = sum(p[0] for p in rm.polygon_xy) / len(rm.polygon_xy)
                cy = sum(p[1] for p in rm.polygon_xy) / len(rm.polygon_xy)
                label_inputs.append(
                    {
                        "label_id": f"room::{rm.room_id}",
                        "text": rm.name,
                        "x": cx,
                        "y": cy,
                        "height": 0.28,
                        "anchor": "middle",
                        "kind": "room",
                    }
                )
        for s in doc.sheets[:1]:
            label_inputs.append(
                {
                    "label_id": f"sheet::{s.sheet_id}",
                    "text": s.title,
                    "x": 0.0,
                    "y": -1.5,
                    "height": 0.35,
                    "anchor": "start",
                    "kind": "title",
                }
            )
        plan = resolve_bilingual_label_boxes(
            label_inputs,
            language=language,
            bilingual_drawing_labels=True,
        )
        for item in plan.items:
            if item.label_id.startswith("anchor::"):
                continue
            room_overlay_labels.append(item)

    # Export BlockDefs with ATTDEFs
    for bdef in doc.blocks:
        if bdef.name not in dxf_doc.blocks:
            blk = dxf_doc.blocks.new(bdef.name, base_point=(bdef.base_point[0], bdef.base_point[1], 0.0))
            for att in bdef.attdefs:
                blk.add_attdef(
                    att.tag,
                    insert=(att.position[0], att.position[1]),
                    dxfattribs={"height": att.height_m, "prompt": att.prompt, "text": att.default},
                )

    msp = dxf_doc.modelspace()

    for ent in doc.entities:
        lname = _ensure_layer(dxf_doc, ent.layer, layer_map)
        base_attribs: dict[str, Any] = {"layer": lname}
        if ent.lineweight_mm is not None:
            base_attribs["lineweight"] = _lineweight_to_dxf(ent.lineweight_mm)

        dxf_ent: Any = None
        if isinstance(ent, Line2D):
            dxf_ent = msp.add_line(ent.start, ent.end, dxfattribs=base_attribs)
        elif isinstance(ent, Arc2D):
            dxf_ent = msp.add_arc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg, dxfattribs=base_attribs)
        elif isinstance(ent, Circle2D):
            dxf_ent = msp.add_circle(ent.center, ent.radius_m, dxfattribs=base_attribs)
        elif isinstance(ent, Ellipse2D):
            dxf_ent = msp.add_ellipse(
                ent.center,
                major_axis=(ent.major_axis[0], ent.major_axis[1], 0.0),
                ratio=ent.ratio,
                start_param=ent.start_param,
                end_param=ent.end_param,
                dxfattribs=base_attribs,
            )
        elif isinstance(ent, Polyline2D):
            pts = [(v.x, v.y, 0.0, 0.0, v.bulge) for v in ent.vertices]
            dxf_ent = msp.add_lwpolyline(pts, format="xyseb", close=ent.closed, dxfattribs=base_attribs)
        elif isinstance(ent, BSpline2D):
            deg = max(1, min(ent.degree, len(ent.control_points) - 1))
            if ent.closed and len(ent.control_points) >= 3:
                dxf_ent = msp.add_spline(dxfattribs=base_attribs)
                dxf_ent.set_closed(
                    [(float(p[0]), float(p[1]), 0.0) for p in ent.control_points],
                    degree=deg,
                )
            else:
                dxf_ent = msp.add_open_spline(ent.control_points, degree=deg, dxfattribs=base_attribs)
        elif isinstance(ent, Hatch2D):
            hatch = msp.add_hatch(dxfattribs=base_attribs)
            hatch.paths.add_polyline_path(
                ent.outer_loop,
                is_closed=True,
                flags=ezdxf_const.BOUNDARY_PATH_EXTERNAL,
            )
            for isl in ent.islands:
                hatch.paths.add_polyline_path(
                    isl,
                    is_closed=True,
                    flags=ezdxf_const.BOUNDARY_PATH_OUTERMOST,
                )
            hatch.set_pattern_fill(ent.pattern or "ANSI31", scale=ent.scale, angle=ent.angle_deg)
            dxf_ent = hatch
        elif isinstance(ent, Text2D):
            dxf_ent = msp.add_text(
                ent.text,
                height=ent.height_m,
                rotation=ent.rotation_deg,
                dxfattribs={**base_attribs, "insert": ent.position},
            )
        elif isinstance(ent, MText2D):
            dxf_ent = msp.add_mtext(
                ent.text,
                dxfattribs={
                    **base_attribs,
                    "insert": ent.position,
                    "char_height": ent.height_m,
                    "width": ent.width_m,
                    "rotation": ent.rotation_deg,
                },
            )
        elif isinstance(ent, BlockInsert):
            if ent.block_name not in dxf_doc.blocks:
                blk = dxf_doc.blocks.new(ent.block_name)
                for tag in ent.attributes.keys():
                    blk.add_attdef(tag, insert=(0.0, 0.0), dxfattribs={"height": 0.2})
            blk_ref = msp.add_blockref(
                ent.block_name,
                ent.insert,
                dxfattribs={
                    **base_attribs,
                    "xscale": ent.scale_x,
                    "yscale": ent.scale_y,
                    "rotation": ent.rotation_deg,
                },
            )
            if ent.attributes:
                blk_ref.add_auto_attribs(ent.attributes)
            dxf_ent = blk_ref
        elif isinstance(ent, Dimension2D):
            val_m, lbl_m = compute_dimension_measurement(ent)
            canonical_lbl = format_canonical_dimension_once(val_m, label_text=lbl_m, override_text=ent.override_text)
            ent = ent.model_copy(update={"measured_value": round(val_m, 6), "label_text": canonical_lbl})
            dim_text = format_canonical_dimension_once(val_m, label_text=lbl_m, override_text=ent.override_text) if ent.override_text is not None else "<>"
            if ent.dim_kind == "angular" and ent.p3 is not None:
                dim_ovr = msp.add_angular_dim_3p(
                    base=ent.p2,
                    p1=ent.p1,
                    p2=ent.p3,
                    text=dim_text,
                    dxfattribs=base_attribs,
                )
            elif ent.dim_kind == "linear":
                dx = abs(ent.p2[0] - ent.p1[0])
                dy = abs(ent.p2[1] - ent.p1[1])
                ang = 0.0 if dx >= dy else 90.0
                base_pt = (0.5 * (ent.p1[0] + ent.p2[0]), min(ent.p1[1], ent.p2[1]) - abs(ent.offset_m)) if ang == 0.0 else (max(ent.p1[0], ent.p2[0]) + abs(ent.offset_m), 0.5 * (ent.p1[1] + ent.p2[1]))
                dim_ovr = msp.add_linear_dim(
                    base=base_pt,
                    p1=ent.p1,
                    p2=ent.p2,
                    angle=ang,
                    text=dim_text,
                    dxfattribs=base_attribs,
                )
            elif ent.dim_kind in ("radial", "diameter"):
                rad = max(1e-3, math.hypot(ent.p2[0] - ent.p1[0], ent.p2[1] - ent.p1[1]))
                if ent.dim_kind == "radial":
                    dim_ovr = msp.add_radius_dim(center=ent.p1, radius=rad, angle=0.0, text=dim_text, dxfattribs=base_attribs)
                else:
                    dim_ovr = msp.add_diameter_dim(center=ent.p1, radius=rad, angle=0.0, text=dim_text, dxfattribs=base_attribs)
            else:
                dim_ovr = msp.add_aligned_dim(
                    p1=ent.p1,
                    p2=ent.p2,
                    distance=ent.offset_m,
                    text=dim_text,
                    dxfattribs=base_attribs,
                )
            dim_ovr.render()
            dxf_ent = dim_ovr.dimension
        elif isinstance(ent, Leader2D):
            dxf_ent = msp.add_leader(ent.points, dxfattribs=base_attribs)
        elif isinstance(ent, RevisionCloud2D):
            pts = [(p[0], p[1], 0.0, 0.0, 0.35) for p in ent.vertices]
            dxf_ent = msp.add_lwpolyline(pts, format="xyseb", close=True, dxfattribs=base_attribs)
        elif isinstance(ent, DetailCallout2D):
            dxf_ent = msp.add_circle(ent.center, ent.radius_m, dxfattribs=base_attribs)
        elif isinstance(ent, SectionCutMarker2D):
            if ent.is_curved and len(ent.path_points) >= 2:
                deg_s = max(1, min(3, len(ent.path_points) - 1))
                dxf_ent = msp.add_open_spline(ent.path_points, degree=deg_s, dxfattribs=base_attribs)
            elif len(ent.path_points) >= 3:
                dxf_ent = msp.add_lwpolyline(ent.path_points, close=False, dxfattribs=base_attribs)
            else:
                dxf_ent = msp.add_line(ent.start, ent.end, dxfattribs=base_attribs)

        if dxf_ent is not None:
            _attach_xdata(dxf_ent, ent)

    # Export semantic Wall2D, Opening2D, and RoomZone2D with STRUVO_CAD2D XDATA
    for w in doc.walls:
        lname = _ensure_layer(dxf_doc, w.layer, layer_map)
        pts = [(w.start[0], w.start[1], 0.0, 0.0, w.bulge), (w.end[0], w.end[1], 0.0, 0.0, 0.0)]
        pl = msp.add_lwpolyline(pts, format="xyseb", close=False, dxfattribs={"layer": lname})
        _attach_xdata(pl, w)

    wall_by_id = {w.entity_id: w for w in doc.walls}
    for op in doc.openings:
        lname = _ensure_layer(dxf_doc, op.layer, layer_map)
        host = wall_by_id.get(op.host_wall_id)
        if host is not None:
            pt, (ux, uy), _ = _wall_point_and_tangent(host, op.offset_m, op.offset_reference)
            hw = 0.5 * op.width_m
            p0 = (pt[0] - hw * ux, pt[1] - hw * uy)
            p1 = (pt[0] + hw * ux, pt[1] + hw * uy)
        else:
            p0, p1 = (0.0, 0.0), (op.width_m, 0.0)
        ln = msp.add_line(p0, p1, dxfattribs={"layer": lname})
        _attach_xdata(ln, op)

    for rm in doc.rooms:
        lname = _ensure_layer(dxf_doc, rm.layer, layer_map)
        pl = msp.add_lwpolyline(rm.polygon_xy, close=True, dxfattribs={"layer": lname})
        _attach_xdata(pl, rm)

    if bilingual_active and room_overlay_labels:
        anno_layer = _ensure_layer(dxf_doc, "A-ANNO-TEXT", layer_map)
        for ov in room_overlay_labels:
            if ov.label_id.startswith("overlay::"):
                out_txt = ov.translated_text or ov.combined_text
                h_txt = 0.25
            elif ov.kind == "room":
                out_txt = ov.combined_text
                h_txt = 0.28
            else:
                out_txt = ov.combined_text
                h_txt = 0.35
            ov_ent = msp.add_text(
                out_txt,
                height=h_txt,
                rotation=0.0,
                dxfattribs={"layer": anno_layer, "insert": (ov.x, ov.y)},
            )
            ov_ent.set_xdata(
                XDATA_APPID,
                encode_struvo_xdata({"bilingual_overlay": True, "label_id": ov.label_id}),
            )

    # Store document-level metadata (sheets, constraints, coord_system, plot_style_table)
    doc_meta = {
        "coord_system": doc.coord_system,
        "active_sheet_id": doc.active_sheet_id,
        "plot_style_table": doc.plot_style_table,
        "sheets": [s.model_dump() for s in doc.sheets],
        "constraints": [c.model_dump() for c in doc.constraints],
        "layers": [ly.model_dump() for ly in doc.layers],
        "blocks": [b.model_dump() for b in doc.blocks],
        "metadata": doc.metadata,
    }
    meta_json = json.dumps(doc_meta, separators=(",", ":"), ensure_ascii=True)
    meta_chunks = [meta_json[i : i + 200] for i in range(0, max(1, len(meta_json)), 200)]
    xrec = dxf_doc.rootdict.add_xrecord("STRUVO_CAD2D_DOC")
    xrec.reset([(1, chunk) for chunk in meta_chunks])

    buf = io.StringIO()
    dxf_doc.write(buf)
    text = buf.getvalue()
    return text.encode("utf-8") if as_bytes else text


def _decode_dxf_bytes(raw_bytes: bytes) -> str:
    """Decode ASCII DXF bytes trying UTF-8 (with BOM) first, then cp1252, then latin-1."""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("latin-1", errors="replace")


def _normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_ezdxf_doc(dxf_data: str | bytes) -> Any:
    if isinstance(dxf_data, bytes):
        if dxf_data.startswith(b"AutoCAD Binary DXF"):
            with tempfile.TemporaryDirectory(prefix="struvo-dxf-") as tmpdir:
                tmp_path = Path(tmpdir) / "in.dxf"
                tmp_path.write_bytes(dxf_data)
                return ezdxf.readfile(str(tmp_path))
        text = _normalize_line_endings(_decode_dxf_bytes(dxf_data))
        return ezdxf.read(io.StringIO(text))
    return ezdxf.read(io.StringIO(_normalize_line_endings(dxf_data)))


def _reconcile_xdata_with_live_entity(
    xdata_payload: dict[str, Any],
    dxf_ent: Any,
    scale: float,
) -> tuple[dict[str, Any], tuple[tuple[float, float], tuple[float, float]] | None]:
    """Overlay live DXF geometry edits onto STRUVO_CAD2D XDATA metadata.

    Preserves semantic identity (entity_id, element_uid, dxf_handle, host_wall_id,
    wall_layers, associated_entity_ids, etc.) while honoring external CAD coordinate/text edits.
    """
    merged = dict(xdata_payload)
    kind = merged.get("kind")
    etype = dxf_ent.dxftype()
    opening_live_seg: tuple[tuple[float, float], tuple[float, float]] | None = None

    # Honor DXF layer change if layer attribute differs from sanitized original
    dxf_layer = str(getattr(dxf_ent.dxf, "layer", "") or "").strip()
    if dxf_layer and merged.get("layer") and _dxf_layer_name(str(merged["layer"])) != dxf_layer:
        merged["layer"] = dxf_layer

    if kind == "wall":
        if etype == "LWPOLYLINE":
            pts = list(dxf_ent.get_points("xyseb"))
            if len(pts) >= 2:
                merged["start"] = (float(pts[0][0]) * scale, float(pts[0][1]) * scale)
                merged["end"] = (float(pts[-1][0]) * scale, float(pts[-1][1]) * scale)
                merged["bulge"] = float(pts[0][4])
        elif etype == "LINE":
            s, e = dxf_ent.dxf.start, dxf_ent.dxf.end
            merged["start"] = (float(s.x) * scale, float(s.y) * scale)
            merged["end"] = (float(e.x) * scale, float(e.y) * scale)
    elif kind == "opening":
        if etype == "LINE":
            s, e = dxf_ent.dxf.start, dxf_ent.dxf.end
            p0 = (float(s.x) * scale, float(s.y) * scale)
            p1 = (float(e.x) * scale, float(e.y) * scale)
            opening_live_seg = (p0, p1)
            live_w = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if live_w > 0.05:
                merged["width_m"] = round(live_w, 6)
    elif kind == "room":
        if etype == "LWPOLYLINE":
            pts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.get_points("xyseb")]
            if len(pts) >= 3:
                old_poly = merged.get("polygon_xy") or []
                changed = len(pts) != len(old_poly) or any(
                    math.hypot(pts[i][0] - old_poly[i][0], pts[i][1] - old_poly[i][1]) > 1e-6
                    for i in range(len(pts))
                )
                if changed:
                    merged["polygon_xy"] = pts
                    area2 = sum(
                        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                        for i in range(len(pts))
                    )
                    perim = sum(
                        math.hypot(pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1])
                        for i in range(len(pts))
                    )
                    merged["area_m2"] = round(abs(area2) * 0.5, 6)
                    merged["perimeter_m"] = round(perim, 6)
    elif kind == "line" and etype == "LINE":
        s, e = dxf_ent.dxf.start, dxf_ent.dxf.end
        merged["start"] = (float(s.x) * scale, float(s.y) * scale)
        merged["end"] = (float(e.x) * scale, float(e.y) * scale)
    elif kind == "polyline":
        if etype == "LWPOLYLINE":
            raw_pts = list(dxf_ent.get_points("xyseb"))
            if len(raw_pts) >= 2:
                merged["vertices"] = [
                    {"x": float(p[0]) * scale, "y": float(p[1]) * scale, "bulge": float(p[4])}
                    for p in raw_pts
                ]
                merged["closed"] = bool(dxf_ent.closed)
        elif etype == "POLYLINE":
            verts = [
                {
                    "x": float(v.dxf.location.x) * scale,
                    "y": float(v.dxf.location.y) * scale,
                    "bulge": float(getattr(v.dxf, "bulge", 0.0)),
                }
                for v in dxf_ent.vertices
            ]
            if len(verts) >= 2:
                merged["vertices"] = verts
                merged["closed"] = bool(dxf_ent.is_closed)
    elif kind == "arc" and etype == "ARC":
        c = dxf_ent.dxf.center
        merged["center"] = (float(c.x) * scale, float(c.y) * scale)
        merged["radius_m"] = max(1e-5, float(dxf_ent.dxf.radius) * scale)
        merged["start_deg"] = float(dxf_ent.dxf.start_angle)
        merged["end_deg"] = float(dxf_ent.dxf.end_angle)
    elif kind == "circle" and etype == "CIRCLE":
        c = dxf_ent.dxf.center
        merged["center"] = (float(c.x) * scale, float(c.y) * scale)
        merged["radius_m"] = max(1e-5, float(dxf_ent.dxf.radius) * scale)
    elif kind == "ellipse" and etype == "ELLIPSE":
        c = dxf_ent.dxf.center
        ma = dxf_ent.dxf.major_axis
        merged["center"] = (float(c.x) * scale, float(c.y) * scale)
        merged["major_axis"] = (float(ma.x) * scale, float(ma.y) * scale)
        merged["ratio"] = max(1e-4, min(1.0, float(dxf_ent.dxf.ratio)))
        merged["start_param"] = float(dxf_ent.dxf.start_param)
        merged["end_param"] = float(dxf_ent.dxf.end_param)
    elif kind == "bspline" and etype == "SPLINE":
        cpts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.control_points]
        if len(cpts) >= 2:
            merged["control_points"] = cpts
            merged["degree"] = max(1, min(5, int(dxf_ent.dxf.degree)))
    elif kind == "hatch" and etype == "HATCH":
        loops: list[list[tuple[float, float]]] = []
        for p in dxf_ent.paths:
            if hasattr(p, "vertices"):
                pts = [(float(v[0]) * scale, float(v[1]) * scale) for v in p.vertices]
                if len(pts) >= 3:
                    loops.append(pts)
        if loops:
            merged["outer_loop"] = loops[0]
            merged["islands"] = loops[1:]
    elif kind == "text" and etype == "TEXT":
        ins = dxf_ent.dxf.insert
        merged["position"] = (float(ins.x) * scale, float(ins.y) * scale)
        merged["text"] = str(dxf_ent.dxf.text)
        merged["height_m"] = max(0.01, float(getattr(dxf_ent.dxf, "height", 0.25)) * scale)
        merged["rotation_deg"] = float(getattr(dxf_ent.dxf, "rotation", 0.0))
    elif kind == "mtext" and etype == "MTEXT":
        ins = dxf_ent.dxf.insert
        merged["position"] = (float(ins.x) * scale, float(ins.y) * scale)
        merged["text"] = str(dxf_ent.plain_text())
        merged["height_m"] = max(0.01, float(getattr(dxf_ent.dxf, "char_height", 0.25)) * scale)
        merged["width_m"] = max(0.1, float(getattr(dxf_ent.dxf, "width", 4.0) or 4.0) * scale)
        merged["rotation_deg"] = float(getattr(dxf_ent.dxf, "rotation", 0.0))
    elif kind == "block_insert" and etype == "INSERT":
        ins = dxf_ent.dxf.insert
        merged["insert"] = (float(ins.x) * scale, float(ins.y) * scale)
        merged["scale_x"] = float(getattr(dxf_ent.dxf, "xscale", 1.0) or 1.0)
        merged["scale_y"] = float(getattr(dxf_ent.dxf, "yscale", 1.0) or 1.0)
        merged["rotation_deg"] = float(getattr(dxf_ent.dxf, "rotation", 0.0) or 0.0)
        attrs = {str(a.dxf.tag): str(a.dxf.text) for a in dxf_ent.attribs}
        if attrs:
            merged["attributes"] = attrs
    elif kind == "dimension" and etype == "DIMENSION":
        dim_kind = merged.get("dim_kind", "aligned")
        if dim_kind in ("aligned", "linear"):
            dp2 = dxf_ent.dxf.get("defpoint2", None)
            dp3 = dxf_ent.dxf.get("defpoint3", None)
            if dp2 is not None and dp3 is not None:
                p1 = (float(dp2.x) * scale, float(dp2.y) * scale)
                p2 = (float(dp3.x) * scale, float(dp3.y) * scale)
                if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) > 1e-6:
                    merged["p1"] = p1
                    merged["p2"] = p2
        dim_obj = Dimension2D.model_validate(merged)
        val_m, lbl_m = compute_dimension_measurement(dim_obj)
        merged["measured_value"] = round(val_m, 6)
        merged["label_text"] = lbl_m
    elif kind == "leader" and etype == "LEADER":
        pts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.vertices]
        if len(pts) >= 2:
            merged["points"] = pts
    elif kind == "revision_cloud" and etype == "LWPOLYLINE":
        pts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.get_points("xyseb")]
        if len(pts) >= 3:
            merged["vertices"] = pts
    elif kind == "detail_callout" and etype == "CIRCLE":
        c = dxf_ent.dxf.center
        merged["center"] = (float(c.x) * scale, float(c.y) * scale)
        merged["radius_m"] = max(1e-5, float(dxf_ent.dxf.radius) * scale)
    elif kind == "section_cut_marker":
        if etype == "LINE":
            s, e = dxf_ent.dxf.start, dxf_ent.dxf.end
            merged["start"] = (float(s.x) * scale, float(s.y) * scale)
            merged["end"] = (float(e.x) * scale, float(e.y) * scale)
        elif etype == "LWPOLYLINE":
            pts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.get_points("xyseb")]
            if len(pts) >= 2:
                merged["path_points"] = pts
                merged["start"] = pts[0]
                merged["end"] = pts[-1]
        elif etype == "SPLINE":
            cpts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.control_points]
            if len(cpts) >= 2:
                merged["path_points"] = cpts
                merged["start"] = cpts[0]
                merged["end"] = cpts[-1]
                merged["is_curved"] = True

    return merged, opening_live_seg


def import_from_dxf(
    dxf_data: str | bytes,
    base_doc: CadDocumentV1 | None = None,
) -> CadDocumentV1:
    """Import an ASCII/Binary DXF into CadDocumentV1, restoring STRUVO_CAD2D XDATA losslessly."""
    ez = _read_ezdxf_doc(dxf_data)
    insunits = int(ez.header.get("$INSUNITS", 6) or 6)
    scale = _INSUNITS_TO_M.get(insunits, 1.0)

    doc_meta: dict[str, Any] = {}
    if "STRUVO_CAD2D_DOC" in ez.rootdict:
        try:
            xrec = ez.rootdict["STRUVO_CAD2D_DOC"]
            raw_meta = "".join(str(t.value) for t in xrec.tags if t.code == 1)
            if raw_meta:
                doc_meta = json.loads(raw_meta)
        except Exception:
            doc_meta = {}

    layers: list[LayerDef] = []
    if isinstance(doc_meta.get("layers"), list):
        layers = [LayerDef.model_validate(ly) for ly in doc_meta["layers"]]
    else:
        for ly in ez.layers:
            lname = str(ly.dxf.name)
            if lname.upper() in ("DEFPOINTS",):
                continue
            aci = int(getattr(ly.dxf, "color", 7) or 7)
            aci = max(1, min(255, abs(aci) if aci != 0 else 7))
            layers.append(LayerDef(id=lname, name=lname, aci_color=aci))

    blocks: list[BlockDef] = []
    if isinstance(doc_meta.get("blocks"), list):
        blocks = [BlockDef.model_validate(b) for b in doc_meta["blocks"]]
    else:
        for blk in ez.blocks:
            bname = str(blk.name)
            if bname.startswith("*"):
                continue
            attdefs = [
                BlockAttrDef(
                    tag=str(e.dxf.tag),
                    prompt=str(getattr(e.dxf, "prompt", "")),
                    default=str(getattr(e.dxf, "text", "")),
                    position=(float(e.dxf.insert.x) * scale, float(e.dxf.insert.y) * scale),
                    height_m=max(0.01, float(getattr(e.dxf, "height", 0.2)) * scale),
                )
                for e in blk
                if e.dxftype() == "ATTDEF"
            ]
            blocks.append(BlockDef(name=bname, attdefs=attdefs))

    entities: list[CadEntity] = []
    walls: list[Wall2D] = []
    openings: list[Opening2D] = []
    opening_live_segs: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {}
    rooms: list[RoomZone2D] = []
    allocator = HandleAllocator.from_document(base_doc) if base_doc is not None else HandleAllocator()

    for dxf_ent in ez.modelspace():
        xdata_payload: dict[str, Any] = {}
        try:
            if dxf_ent.has_xdata(XDATA_APPID):
                xdata_payload = decode_struvo_xdata(list(dxf_ent.get_xdata(XDATA_APPID)))
        except Exception:
            xdata_payload = {}

        if xdata_payload.get("bilingual_overlay"):
            continue
        if xdata_payload and "kind" in xdata_payload:
            reconciled_payload, op_seg = _reconcile_xdata_with_live_entity(xdata_payload, dxf_ent, scale)
            kind = reconciled_payload["kind"]
            try:
                if kind == "wall":
                    walls.append(Wall2D.model_validate(reconciled_payload))
                    continue
                if kind == "opening":
                    op_obj = Opening2D.model_validate(reconciled_payload)
                    openings.append(op_obj)
                    if op_seg is not None:
                        opening_live_segs[op_obj.entity_id] = op_seg
                    continue
                if kind == "room":
                    rooms.append(RoomZone2D.model_validate(reconciled_payload))
                    continue
                entities.append(_ENTITY_ADAPTER.validate_python(reconciled_payload))
                continue
            except Exception:
                pass

        # Native/external DXF fallback mapping
        etype = dxf_ent.dxftype()
        layer = str(getattr(dxf_ent.dxf, "layer", "0") or "0")
        eid = str(xdata_payload.get("entity_id") or new_entity_id(etype.lower()))
        hdl = allocator.allocate(xdata_payload.get("dxf_handle"))

        if etype == "LINE":
            s, e = dxf_ent.dxf.start, dxf_ent.dxf.end
            entities.append(
                Line2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    start=(float(s.x) * scale, float(s.y) * scale),
                    end=(float(e.x) * scale, float(e.y) * scale),
                )
            )
        elif etype == "LWPOLYLINE":
            raw_pts = list(dxf_ent.get_points("xyseb"))
            if len(raw_pts) >= 2:
                verts = [
                    PolyVertex2D(x=float(p[0]) * scale, y=float(p[1]) * scale, bulge=float(p[4]))
                    for p in raw_pts
                ]
                entities.append(
                    Polyline2D(
                        entity_id=eid,
                        dxf_handle=hdl,
                        layer=layer,
                        vertices=verts,
                        closed=bool(dxf_ent.closed),
                    )
                )
        elif etype == "POLYLINE":
            verts = [
                PolyVertex2D(x=float(v.dxf.location.x) * scale, y=float(v.dxf.location.y) * scale, bulge=float(getattr(v.dxf, "bulge", 0.0)))
                for v in dxf_ent.vertices
            ]
            if len(verts) >= 2:
                entities.append(
                    Polyline2D(
                        entity_id=eid,
                        dxf_handle=hdl,
                        layer=layer,
                        vertices=verts,
                        closed=bool(dxf_ent.is_closed),
                    )
                )
        elif etype == "ARC":
            c = dxf_ent.dxf.center
            entities.append(
                Arc2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    center=(float(c.x) * scale, float(c.y) * scale),
                    radius_m=max(1e-5, float(dxf_ent.dxf.radius) * scale),
                    start_deg=float(dxf_ent.dxf.start_angle),
                    end_deg=float(dxf_ent.dxf.end_angle),
                )
            )
        elif etype == "CIRCLE":
            c = dxf_ent.dxf.center
            entities.append(
                Circle2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    center=(float(c.x) * scale, float(c.y) * scale),
                    radius_m=max(1e-5, float(dxf_ent.dxf.radius) * scale),
                )
            )
        elif etype == "ELLIPSE":
            c = dxf_ent.dxf.center
            ma = dxf_ent.dxf.major_axis
            entities.append(
                Ellipse2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    center=(float(c.x) * scale, float(c.y) * scale),
                    major_axis=(float(ma.x) * scale, float(ma.y) * scale),
                    ratio=max(1e-4, min(1.0, float(dxf_ent.dxf.ratio))),
                    start_param=float(dxf_ent.dxf.start_param),
                    end_param=float(dxf_ent.dxf.end_param),
                )
            )
        elif etype == "SPLINE":
            cpts = [(float(p[0]) * scale, float(p[1]) * scale) for p in dxf_ent.control_points]
            if len(cpts) >= 2:
                entities.append(
                    BSpline2D(
                        entity_id=eid,
                        dxf_handle=hdl,
                        layer=layer,
                        control_points=cpts,
                        degree=max(1, min(5, int(dxf_ent.dxf.degree))),
                    )
                )
        elif etype == "HATCH":
            loops: list[list[tuple[float, float]]] = []
            for p in dxf_ent.paths:
                if hasattr(p, "vertices"):
                    pts = [(float(v[0]) * scale, float(v[1]) * scale) for v in p.vertices]
                    if len(pts) >= 3:
                        loops.append(pts)
            if loops:
                entities.append(
                    Hatch2D(
                        entity_id=eid,
                        dxf_handle=hdl,
                        layer=layer,
                        pattern=str(getattr(dxf_ent.dxf, "pattern_name", "ANSI31") or "ANSI31"),
                        scale=max(1e-3, float(getattr(dxf_ent.dxf, "pattern_scale", 1.0) or 1.0)),
                        angle_deg=float(getattr(dxf_ent.dxf, "pattern_angle", 0.0) or 0.0),
                        outer_loop=loops[0],
                        islands=loops[1:],
                    )
                )
        elif etype == "TEXT":
            ins = dxf_ent.dxf.insert
            entities.append(
                Text2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    position=(float(ins.x) * scale, float(ins.y) * scale),
                    text=str(dxf_ent.dxf.text),
                    height_m=max(0.01, float(getattr(dxf_ent.dxf, "height", 0.25)) * scale),
                    rotation_deg=float(getattr(dxf_ent.dxf, "rotation", 0.0)),
                )
            )
        elif etype == "MTEXT":
            ins = dxf_ent.dxf.insert
            entities.append(
                MText2D(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    position=(float(ins.x) * scale, float(ins.y) * scale),
                    text=str(dxf_ent.plain_text()),
                    height_m=max(0.01, float(getattr(dxf_ent.dxf, "char_height", 0.25)) * scale),
                    width_m=max(0.1, float(getattr(dxf_ent.dxf, "width", 4.0) or 4.0) * scale),
                    rotation_deg=float(getattr(dxf_ent.dxf, "rotation", 0.0)),
                )
            )
        elif etype == "INSERT":
            ins = dxf_ent.dxf.insert
            attrs = {str(a.dxf.tag): str(a.dxf.text) for a in dxf_ent.attribs}
            entities.append(
                BlockInsert(
                    entity_id=eid,
                    dxf_handle=hdl,
                    layer=layer,
                    block_name=str(dxf_ent.dxf.name),
                    insert=(float(ins.x) * scale, float(ins.y) * scale),
                    scale_x=float(getattr(dxf_ent.dxf, "xscale", 1.0) or 1.0),
                    scale_y=float(getattr(dxf_ent.dxf, "yscale", 1.0) or 1.0),
                    rotation_deg=float(getattr(dxf_ent.dxf, "rotation", 0.0) or 0.0),
                    attributes=attrs,
                )
            )

    # Reconcile Opening2D offset_m against live host Wall2D geometry
    wall_by_id = {w.entity_id: w for w in walls}
    for op_item in openings:
        live_seg = opening_live_segs.get(op_item.entity_id)
        host = wall_by_id.get(op_item.host_wall_id)
        if live_seg is None or host is None:
            continue
        p0, p1 = live_seg
        mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
        wx, wy = host.end[0] - host.start[0], host.end[1] - host.start[1]
        wlen = math.hypot(wx, wy)
        if wlen > 1e-6:
            ux, uy = wx / wlen, wy / wlen
            proj = (mx - host.start[0]) * ux + (my - host.start[1]) * uy
            if op_item.offset_reference == "start":
                op_item.offset_m = round(proj, 6)
            else:
                op_item.offset_m = round(proj - 0.5 * wlen, 6)

    sheets = (
        [CadSheetSpec.model_validate(s) for s in doc_meta["sheets"]]
        if isinstance(doc_meta.get("sheets"), list) and doc_meta["sheets"]
        else (list(base_doc.sheets) if base_doc is not None else None)
    )
    constraints = (
        [CadConstraint.model_validate(c) for c in doc_meta["constraints"]]
        if isinstance(doc_meta.get("constraints"), list)
        else (list(base_doc.constraints) if base_doc is not None else [])
    )

    kwargs: dict[str, Any] = {
        "coord_system": doc_meta.get("coord_system", base_doc.coord_system if base_doc else "y_up"),
        "active_sheet_id": doc_meta.get("active_sheet_id", base_doc.active_sheet_id if base_doc else "sheet-plan-0"),
        "plot_style_table": doc_meta.get("plot_style_table", base_doc.plot_style_table if base_doc else "monochrome.ctb"),
        "layers": layers or (list(base_doc.layers) if base_doc else []),
        "blocks": blocks,
        "entities": entities,
        "walls": walls,
        "openings": openings,
        "rooms": rooms,
        "constraints": constraints,
        "metadata": doc_meta.get("metadata", dict(base_doc.metadata) if base_doc else {}),
    }
    if sheets is not None:
        kwargs["sheets"] = sheets
    doc_out = CadDocumentV1.model_validate(kwargs)
    # Refresh associative Dimension2D / Hatch2D / tags so live DXF host edits keep dimensions in parity
    assoc_dim_hosts: set[str] = set()
    for ent in doc_out.entities:
        if isinstance(ent, Dimension2D) and ent.associated_entity_ids:
            assoc_dim_hosts.update(ent.associated_entity_ids)
    if assoc_dim_hosts:
        recompute_dependents(doc_out, assoc_dim_hosts)
    return doc_out


def _entity_to_add_op(ent: Any) -> CadCommandOp | None:
    if isinstance(ent, Line2D):
        return AddLineOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, start=ent.start, end=ent.end)
    if isinstance(ent, Polyline2D):
        return AddPolylineOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, vertices=ent.vertices, closed=ent.closed)
    if isinstance(ent, Arc2D):
        return AddArcOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, center=ent.center, radius_m=ent.radius_m, start_deg=ent.start_deg, end_deg=ent.end_deg)
    if isinstance(ent, Circle2D):
        return AddCircleOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, center=ent.center, radius_m=ent.radius_m)
    if isinstance(ent, Ellipse2D):
        return AddEllipseOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, center=ent.center, major_axis=ent.major_axis, ratio=ent.ratio, start_param=ent.start_param, end_param=ent.end_param)
    if isinstance(ent, BSpline2D):
        return AddBSplineOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, control_points=ent.control_points, degree=ent.degree)
    if isinstance(ent, Hatch2D):
        return AddHatchOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, pattern=ent.pattern, scale=ent.scale, angle_deg=ent.angle_deg, outer_loop=ent.outer_loop, islands=ent.islands)
    if isinstance(ent, (Text2D, MText2D)):
        return AddTextOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, position=ent.position, text=ent.text, height_m=ent.height_m, rotation_deg=ent.rotation_deg, multiline=isinstance(ent, MText2D), annotative_scales=ent.annotative_scales)
    if isinstance(ent, BlockInsert):
        return AddBlockInsertOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, block_name=ent.block_name, insert=ent.insert, scale_x=ent.scale_x, scale_y=ent.scale_y, rotation_deg=ent.rotation_deg, attributes=ent.attributes)
    if isinstance(ent, Dimension2D):
        return AddDimensionOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, dim_kind=ent.dim_kind, p1=ent.p1, p2=ent.p2, p3=ent.p3, offset_m=ent.offset_m, arrow_style=ent.arrow_style, override_text=ent.override_text, associated_entity_ids=ent.associated_entity_ids)
    if isinstance(ent, Leader2D):
        return AddLeaderOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, points=ent.points, text=ent.text)
    if isinstance(ent, RevisionCloud2D):
        return AddRevisionCloudOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, vertices=ent.vertices, arc_chord_m=ent.arc_chord_m, revision_tag=ent.revision_tag)
    if isinstance(ent, DetailCallout2D):
        return AddDetailCalloutOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, center=ent.center, radius_m=ent.radius_m, callout_id=ent.callout_id, target_sheet_id=ent.target_sheet_id, target_scale=ent.target_scale)
    if isinstance(ent, SectionCutMarker2D):
        return AddSectionCutMarkerOp(
            entity_id=ent.entity_id,
            layer=ent.layer,
            sheet_id=ent.sheet_id,
            start=ent.start,
            end=ent.end,
            section_label=ent.section_label,
            view_direction=ent.view_direction,
            path_points=list(ent.path_points),
            is_curved=ent.is_curved,
            pitch_deg=ent.pitch_deg,
            azimuth_deg=ent.azimuth_deg,
            flipped=ent.flipped,
            cut_depth_m=ent.cut_depth_m,
        )
    if isinstance(ent, Wall2D):
        return AddWallOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, storey_index=ent.storey_index, start=ent.start, end=ent.end, thickness_m=ent.thickness_m, height_m=ent.height_m, bulge=ent.bulge, is_exterior=ent.is_exterior, assembly_id=ent.assembly_id, wall_layers=ent.wall_layers)
    if isinstance(ent, Opening2D):
        return AddOpeningOp(entity_id=ent.entity_id, layer=ent.layer, sheet_id=ent.sheet_id, host_wall_id=ent.host_wall_id, opening_kind=ent.opening_kind, offset_m=ent.offset_m, width_m=ent.width_m, height_m=ent.height_m, sill_height_m=ent.sill_height_m, swing_side=ent.swing_side, swing_inward=ent.swing_inward, accessible=ent.accessible, is_exit=ent.is_exit, tag=ent.tag)
    return None


def diff_dxf_against_kernel(
    dxf_text_or_bytes: str | bytes,
    current_doc: CadDocumentV1,
) -> list[CadCommandOp]:
    """Compute deterministic CadCommandOp patches reconciling incoming DXF against current_doc."""
    imported = import_from_dxf(dxf_text_or_bytes, base_doc=current_doc)

    def _signature(item: Any) -> dict[str, Any]:
        d = item.model_dump()
        d.pop("dxf_handle", None)
        if isinstance(item, Dimension2D) and item.override_text is None:
            val_m, lbl_m = compute_dimension_measurement(item)
            d["measured_value"] = round(val_m, 6)
            d["label_text"] = format_canonical_dimension_once(val_m, label_text=lbl_m)
        return d

    cur_entities = {e.entity_id: e for e in current_doc.entities}
    imp_entities = {e.entity_id: e for e in imported.entities}
    cur_walls = {w.entity_id: w for w in current_doc.walls}
    imp_walls = {w.entity_id: w for w in imported.walls}
    cur_openings = {o.entity_id: o for o in current_doc.openings}
    imp_openings = {o.entity_id: o for o in imported.openings}

    ops: list[CadCommandOp] = []
    to_delete: list[str] = []

    for oid in sorted(set(cur_openings) - set(imp_openings)):
        to_delete.append(oid)
    for eid in sorted(set(cur_entities) - set(imp_entities)):
        to_delete.append(eid)
    for wid in sorted(set(cur_walls) - set(imp_walls)):
        to_delete.append(wid)

    # Detect modified items (delete old + re-add new so edits apply deterministically)
    to_add: list[Any] = []
    for wid in sorted(imp_walls):
        w_imp = imp_walls[wid]
        if wid not in cur_walls:
            to_add.append(w_imp)
        elif _signature(w_imp) != _signature(cur_walls[wid]):
            to_delete.append(wid)
            to_add.append(w_imp)

    for oid in sorted(imp_openings):
        o_imp = imp_openings[oid]
        if oid not in cur_openings:
            to_add.append(o_imp)
        elif _signature(o_imp) != _signature(cur_openings[oid]):
            to_delete.append(oid)
            to_add.append(o_imp)

    for eid in sorted(imp_entities):
        e_imp = imp_entities[eid]
        if eid not in cur_entities:
            to_add.append(e_imp)
        elif _signature(e_imp) != _signature(cur_entities[eid]):
            to_delete.append(eid)
            to_add.append(e_imp)

    if to_delete:
        ops.append(DeleteEntitiesOp(entity_ids=sorted(set(to_delete))))
    for item in to_add:
        op = _entity_to_add_op(item)
        if op is not None:
            ops.append(op)
    return ops
