"""ISO 5457 / 7200 / 19650 Architectural Sheet Publisher & Vector Plotter.

Supports:
- ISO 5457 borders (A0..A4) with 20 mm filing margin & zone centering ticks
- ISO 7200 title block (project_name, sheet_id, scale, date, revision, drawn_by)
- ISO 19650 CDE suitability codes (S0..S7) & readiness stamps
  (CONCEPTUAL / PRELIMINARY / DETAILED / COMPUTATIONALLY_VERIFIED; never PROFESSIONALLY_APPROVED)
- 1:20 detail callouts, Drawing Index, Revision Clouds, and screened XREFs
- Vector ReportLab PDF with CTB plot tables, ISO 128-20 lineweights, and
  Osifont.ttf / Base-14 Helvetica fallback
- Vector SVG and DXF exports + Batch Publish .zip with SHA-256 manifest.json
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import math
from typing import Any, Iterable
from xml.sax.saxutils import escape as xml_escape
import zipfile

from reportlab.lib.colors import Color
from reportlab.pdfgen import canvas as rl_canvas

from app.domain.user_preferences import UserLanguage
from app.services.cad_kernel.dxf_codec import export_to_dxf
from app.services.exports.bilingual_formatter import (
    format_bilingual_label,
    format_canonical_dimension_once,
    primary_reportlab_font_for_language,
    register_reportlab_bilingual_fonts,
    resolve_bilingual_label_boxes,
    translate_phrase,
)
from app.services.cad_kernel.geometry import evaluate_bspline, tessellate_bulge_segment
from app.services.cad_kernel.models import (
    Arc2D,
    BSpline2D,
    BlockInsert,
    CadDocumentV1,
    CadSheetSpec,
    Circle2D,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    Leader2D,
    Line2D,
    MText2D,
    Polyline2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    Text2D,
)
from app.services.cad_kernel.plot_styles import (
    register_reportlab_cad_font,
    resolve_plot_pen,
    snap_iso_lineweight_mm,
)
from app.services.design.arch_dxf_blocks import (
    door_swing_primitives,
    ensure_arch_dimstyle,
    ensure_iso_13567_layers,
    north_arrow_primitives,
)

MM_TO_PT = 72.0 / 25.4

ISO_5457_PAPER_MM: dict[str, tuple[float, float]] = {
    "A0": (841.0, 1189.0),
    "A1": (594.0, 841.0),
    "A2": (420.0, 594.0),
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
}

ISO_19650_SUITABILITY_DESCRIPTIONS: dict[str, str] = {
    "S0": "S0 - Work in Progress (Initial Status)",
    "S1": "S1 - Suitable for Coordination",
    "S2": "S2 - Suitable for Information",
    "S3": "S3 - Suitable for Review and Comment",
    "S4": "S4 - Suitable for Stage Approval",
    "S5": "S5 - Rejected / Withdrawn",
    "S6": "S6 - Suitable for PIM Authorization",
    "S7": "S7 - Suitable for AIM Authorization",
}

ALLOWED_PUBLISHER_READINESS_STATES: frozenset[str] = frozenset(
    {
        "CONCEPTUAL",
        "PRELIMINARY",
        "DETAILED",
        "COMPUTATIONALLY_VERIFIED",
    }
)


def assert_publishable_readiness(readiness_state: str) -> str:
    """Reject ``PROFESSIONALLY_APPROVED`` stamping in automated sheet publication."""
    norm = str(readiness_state or "PRELIMINARY").strip().upper()
    if norm == "PROFESSIONALLY_APPROVED":
        raise ValueError(
            "Software cannot auto-stamp readiness_state='PROFESSIONALLY_APPROVED'; "
            "requires explicit licensed PE/SE sign-off workflow."
        )
    if norm not in ALLOWED_PUBLISHER_READINESS_STATES:
        raise ValueError(f"Unsupported readiness_state {readiness_state!r} for sheet publication.")
    return norm


def _sheet_page_size_mm(sheet: CadSheetSpec) -> tuple[float, float]:
    short_mm, long_mm = ISO_5457_PAPER_MM.get(sheet.paper_size, ISO_5457_PAPER_MM["A3"])
    if sheet.orientation == "landscape":
        return (long_mm, short_mm)
    return (short_mm, long_mm)


def _iso_5457_margins_mm(sheet: CadSheetSpec) -> tuple[float, float, float, float]:
    """Return (left_mm, bottom_mm, right_mm, top_mm) per ISO 5457 filing rules."""
    # ISO 5457 specifies a 20 mm left filing margin and 10 mm outer margins (20 mm on A0/A1 optional)
    other = 20.0 if sheet.paper_size in ("A0", "A1") else 10.0
    return (20.0, other, other, other)


def _layer_style(doc: CadDocumentV1, layer_id: str) -> tuple[int, float]:
    for lyr in doc.layers:
        if lyr.id == layer_id:
            return int(lyr.aci_color), float(lyr.lineweight_mm)
    return 7, 0.25


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = str(hex_color or "#000000").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        return (0, 0, 0)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (0, 0, 0)


def _pen_for_entity(
    doc: CadDocumentV1,
    layer_id: str,
    entity_aci: int | None,
    entity_lw: float | None,
    ctb_name: str,
) -> tuple[tuple[int, int, int], float, int]:
    """Resolve (rgb, snapped_iso_lw_mm, screening_pct) for an entity or wall."""
    lyr_aci, lyr_lw = _layer_style(doc, layer_id)
    aci = entity_aci if (entity_aci is not None and entity_aci != 256) else lyr_aci
    lw = entity_lw if entity_lw is not None else lyr_lw
    pen = resolve_plot_pen(aci, lw, ctb_name, doc.plot_styles)
    rgb = _hex_to_rgb(pen.get("plot_color_hex", "#000000"))
    snapped_lw = snap_iso_lineweight_mm(float(pen["lineweight_mm"]))
    screening = int(pen.get("screening_pct", 100))
    if layer_id.upper() == "A-XREF" and screening == 100:
        screening = 50
        rgb = tuple(int(round(c + (255 - c) * 0.5)) for c in rgb)
    return (rgb[0], rgb[1], rgb[2]), snapped_lw, screening


def _document_bbox_for_sheet(doc: CadDocumentV1, sheet: CadSheetSpec) -> tuple[float, float, float, float]:
    if sheet.viewport_bounds is not None:
        return sheet.viewport_bounds
    xs: list[float] = []
    ys: list[float] = []
    for w in doc.walls:
        if abs(w.bulge) > 1e-12:
            for px, py in tessellate_bulge_segment(w.start, w.end, w.bulge, max_sagitta_m=0.02):
                xs.append(px)
                ys.append(py)
        else:
            xs.extend([w.start[0], w.end[0]])
            ys.extend([w.start[1], w.end[1]])
    for rm in doc.rooms:
        for px, py in rm.polygon_xy:
            xs.append(px)
            ys.append(py)
    for ent in doc.entities:
        if isinstance(ent, Line2D):
            xs.extend([ent.start[0], ent.end[0]])
            ys.extend([ent.start[1], ent.end[1]])
        elif isinstance(ent, Polyline2D):
            for v in ent.vertices:
                xs.append(v.x)
                ys.append(v.y)
        elif isinstance(ent, BSpline2D):
            for px, py in ent.control_points:
                xs.append(px)
                ys.append(py)
        elif isinstance(ent, Hatch2D):
            for px, py in ent.outer_loop:
                xs.append(px)
                ys.append(py)
        elif isinstance(ent, RevisionCloud2D):
            for px, py in ent.vertices:
                xs.append(px)
                ys.append(py)
        elif isinstance(ent, Leader2D):
            for px, py in ent.points:
                xs.append(px)
                ys.append(py)
        elif isinstance(ent, SectionCutMarker2D):
            xs.extend([ent.start[0], ent.end[0]])
            ys.extend([ent.start[1], ent.end[1]])
        elif isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
            xs.extend([ent.center[0] - ent.radius_m, ent.center[0] + ent.radius_m])
            ys.extend([ent.center[1] - ent.radius_m, ent.center[1] + ent.radius_m])
        elif isinstance(ent, Ellipse2D):
            r = math.hypot(ent.major_axis[0], ent.major_axis[1])
            xs.extend([ent.center[0] - r, ent.center[0] + r])
            ys.extend([ent.center[1] - r, ent.center[1] + r])
        elif isinstance(ent, (Text2D, MText2D)):
            xs.append(ent.position[0])
            ys.append(ent.position[1])
        elif isinstance(ent, BlockInsert):
            xs.append(ent.insert[0])
            ys.append(ent.insert[1])
        elif isinstance(ent, Dimension2D):
            xs.extend([ent.p1[0], ent.p2[0]])
            ys.extend([ent.p1[1], ent.p2[1]])

    if not xs or not ys:
        return (0.0, 0.0, 12.0, 8.0)
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    pad = max(1.0, 0.12 * max(max_x - min_x, max_y - min_y))
    return (min_x - pad, min_y - pad, max_x + pad, max_y + pad)


def _wall_by_id(doc: CadDocumentV1) -> dict[str, Any]:
    return {w.entity_id: w for w in doc.walls}


def _opening_world_pose(doc: CadDocumentV1, op: Any) -> tuple[tuple[float, float], float] | None:
    w = _wall_by_id(doc).get(op.host_wall_id)
    if w is None:
        return None
    dx = w.end[0] - w.start[0]
    dy = w.end[1] - w.start[1]
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return None
    ux, uy = dx / length, dy / length
    center_dist = length * 0.5 + op.offset_m if op.offset_reference == "midpoint" else op.offset_m
    hinge_dist = max(0.0, min(length - op.width_m, center_dist - op.width_m * 0.5))
    hx = w.start[0] + ux * hinge_dist
    hy = w.start[1] + uy * hinge_dist
    return (hx, hy), math.degrees(math.atan2(uy, ux))


def _iso_7200_fields(
    doc: CadDocumentV1,
    sheet: CadSheetSpec,
    *,
    project_name: str = "StruvoCivil BIM Project",
    ctb_name: str | None = None,
) -> dict[str, str]:
    tb = sheet.title_block or {}
    resolved_ctb = ctb_name or sheet.plot_style or doc.plot_style_table or "monochrome.ctb"
    suit_code = str(sheet.suitability_code or "S0").upper()
    readiness = assert_publishable_readiness(sheet.readiness_state)
    iso_date = str(tb.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    return {
        "project_name": str(tb.get("project_name") or project_name),
        "sheet_id": str(tb.get("sheet_id") or sheet.sheet_id),
        "sheet_title": str(tb.get("sheet_title") or sheet.title),
        "scale": str(tb.get("scale") or sheet.scale_label),
        "date": iso_date,
        "revision": str(tb.get("revision") or "P01"),
        "drawn_by": str(tb.get("drawn_by") or "StruvoCivil CAD Engine"),
        "checked_by": str(tb.get("checked_by") or "Pending PE/SE Review"),
        "suitability_code": suit_code,
        "suitability_desc": ISO_19650_SUITABILITY_DESCRIPTIONS.get(suit_code, suit_code),
        "cde_state": str(sheet.cde_state),
        "readiness_state": readiness,
        "paper_size": str(sheet.paper_size),
        "ctb": str(resolved_ctb),
    }


def deduplicate_rooms(rooms: Iterable[RoomZone2D]) -> list[RoomZone2D]:
    """Deduplicate identical/overlapping room polygons & keys (e.g. duplicate 6x4 = 24 m2 rooms)."""
    seen: set[tuple[Any, ...]] = set()
    deduped: list[RoomZone2D] = []
    for rm in rooms:
        if rm.polygon_xy:
            xs = [p[0] for p in rm.polygon_xy]
            ys = [p[1] for p in rm.polygon_xy]
            key: tuple[Any, ...] = (
                int(rm.storey_index),
                round(min(xs), 3),
                round(min(ys), 3),
                round(max(xs), 3),
                round(max(ys), 3),
                round(float(rm.area_m2), 3),
            )
        else:
            key = (int(rm.storey_index), rm.room_id, round(float(rm.area_m2), 3))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(rm)
    return deduped


def build_sheet_schedules(doc: CadDocumentV1) -> dict[str, Any]:
    """Build deduplicated room schedule & grouped opening mark schedules (e.g. D01x2, D02x1)."""
    deduped_rooms = deduplicate_rooms(doc.rooms)
    room_rows = [
        {
            "room_id": rm.room_id,
            "name": rm.name,
            "storey_index": int(rm.storey_index),
            "area_m2": round(float(rm.area_m2), 2),
            "perimeter_m": round(float(rm.perimeter_m), 2),
        }
        for rm in deduped_rooms
    ]

    door_groups: dict[tuple[str, float, float], dict[str, Any]] = {}
    window_groups: dict[tuple[str, float, float], dict[str, Any]] = {}
    for op in doc.openings:
        mark = str(op.tag or op.entity_id).strip() or op.entity_id
        w = round(float(op.width_m), 2)
        h = round(float(op.height_m), 2)
        bucket = door_groups if op.opening_kind == "door" else window_groups
        gkey = (mark, w, h)
        if gkey not in bucket:
            bucket[gkey] = {
                "mark": mark,
                "opening_kind": op.opening_kind,
                "width_m": w,
                "height_m": h,
                "count": 0,
                "entity_ids": [],
                "label": f"{mark}×0",
            }
        bucket[gkey]["count"] += 1
        bucket[gkey]["entity_ids"].append(op.entity_id)
        bucket[gkey]["label"] = f"{mark}×{bucket[gkey]['count']}"

    door_summary = sorted(door_groups.values(), key=lambda r: (r["mark"], r["width_m"], r["height_m"]))
    window_summary = sorted(window_groups.values(), key=lambda r: (r["mark"], r["width_m"], r["height_m"]))
    return {
        "arch_room_schedule": {
            "schedule_id": "arch_room_schedule",
            "title": "Room Schedule",
            "rows": room_rows,
        },
        "arch_door_summary_schedule": {
            "schedule_id": "arch_door_summary_schedule",
            "title": "Door Summary Schedule",
            "rows": door_summary,
        },
        "arch_window_summary_schedule": {
            "schedule_id": "arch_window_summary_schedule",
            "title": "Window Summary Schedule",
            "rows": window_summary,
        },
        "door_summary": door_summary,
        "window_summary": window_summary,
    }


def _collect_detail_callouts(doc: CadDocumentV1, sheet: CadSheetSpec) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for ent in doc.entities:
        if isinstance(ent, DetailCallout2D):
            items.append(
                {
                    "callout_id": ent.callout_id,
                    "scale": ent.target_scale or "1:20",
                    "target_sheet_id": ent.target_sheet_id or f"{sheet.sheet_id}-DTL",
                }
            )
    if not items:
        items.append(
            {
                "callout_id": "D1",
                "scale": "1:20",
                "target_sheet_id": "A-501",
            }
        )
    return items


# ---------------------------------------------------------------------------
# Vector ReportLab PDF Plotter
# ---------------------------------------------------------------------------


def _build_sheet_bilingual_plan(
    doc: CadDocumentV1,
    sheet: CadSheetSpec,
    *,
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> dict[str, Any]:
    """Compute collision-free dual-language room/title/annotation label placements."""
    if not (bilingual_drawing_labels and language != "en"):
        return {"active": False, "by_id": {}}
    inputs: list[dict[str, Any]] = []
    for rm in deduplicate_rooms(doc.rooms):
        if rm.polygon_xy:
            cx = sum(pt[0] for pt in rm.polygon_xy) / len(rm.polygon_xy)
            cy = sum(pt[1] for pt in rm.polygon_xy) / len(rm.polygon_xy)
            inputs.append(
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
    for ent in doc.entities:
        if isinstance(ent, (Text2D, MText2D)):
            inputs.append(
                {
                    "label_id": f"ent::{ent.entity_id}",
                    "text": ent.text.splitlines()[0] if ent.text else "",
                    "x": ent.position[0],
                    "y": ent.position[1],
                    "height": ent.height_m,
                    "anchor": ent.anchor,
                    "kind": "annotation",
                }
            )
    plan = resolve_bilingual_label_boxes(
        inputs,
        language=language,
        bilingual_drawing_labels=True,
    )
    return {
        "active": True,
        "by_id": {item.label_id: item for item in plan.items},
        "overlap_count": plan.overlap_count,
    }


def render_sheet_pdf_bytes(
    doc: CadDocumentV1,
    sheet: CadSheetSpec,
    ctb_name: str,
    *,
    project_name: str = "StruvoCivil BIM Project",
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> bytes:
    """Plot ``doc`` onto an ISO 5457 / 7200 / 19650 vector PDF page using ``ctb_name``."""
    meta = _iso_7200_fields(doc, sheet, project_name=project_name, ctb_name=ctb_name)
    bilingual_active = bool(bilingual_drawing_labels and language != "en")
    if language != "en":
        register_reportlab_bilingual_fonts()
        font_name = primary_reportlab_font_for_language(language, bold=False)
    else:
        font_info = register_reportlab_cad_font()  # Osifont or Base-14 Helvetica fallback
        font_name = font_info["font_name"] if isinstance(font_info, dict) else str(font_info)
    label_plan = _build_sheet_bilingual_plan(
        doc,
        sheet,
        language=language,
        bilingual_drawing_labels=bilingual_drawing_labels,
    )
    placed_map = label_plan["by_id"]

    page_w_mm, page_h_mm = _sheet_page_size_mm(sheet)
    left_mm, bottom_mm, right_mm, top_mm = _iso_5457_margins_mm(sheet)
    page_w = page_w_mm * MM_TO_PT
    page_h = page_h_mm * MM_TO_PT
    fx0 = left_mm * MM_TO_PT
    fy0 = bottom_mm * MM_TO_PT
    fx1 = (page_w_mm - right_mm) * MM_TO_PT
    fy1 = (page_h_mm - top_mm) * MM_TO_PT
    fw = fx1 - fx0
    fh = fy1 - fy0

    # Reserve title block & drawing index strip at bottom-right / right side inside frame
    tb_w = min(180.0 * MM_TO_PT, fw * 0.45)
    tb_h = min(46.0 * MM_TO_PT, fh * 0.22)
    vp_x0 = fx0 + 6.0 * MM_TO_PT
    vp_y0 = fy0 + tb_h + 6.0 * MM_TO_PT
    vp_w = max(40.0, fw - 12.0 * MM_TO_PT)
    vp_h = max(40.0, fh - tb_h - 16.0 * MM_TO_PT)

    min_x, min_y, max_x, max_y = _document_bbox_for_sheet(doc, sheet)
    span_x = max(1e-3, max_x - min_x)
    span_y = max(1e-3, max_y - min_y)
    scale_pt_per_m = min(vp_w / span_x, vp_h / span_y)
    draw_ox = vp_x0 + (vp_w - span_x * scale_pt_per_m) * 0.5
    draw_oy = vp_y0 + (vp_h - span_y * scale_pt_per_m) * 0.5

    def to_pt(x: float, y: float) -> tuple[float, float]:
        return (draw_ox + (x - min_x) * scale_pt_per_m, draw_oy + (y - min_y) * scale_pt_per_m)

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(page_w, page_h))
    c.setTitle(f"{meta['sheet_id']} - {meta['sheet_title']}")
    c.setAuthor(meta["drawn_by"])
    c.setSubject(f"ISO 19650 {meta['cde_state']} {meta['suitability_code']} | {meta['readiness_state']}")

    # 1. ISO 5457 Outer Sheet Trim Edge + Inner Border Frame + Grid Zone Ticks
    c.setStrokeColorRGB(0.08, 0.08, 0.08)
    c.setLineWidth(0.70 * MM_TO_PT)
    c.rect(fx0, fy0, fw, fh, stroke=1, fill=0)

    c.setLineWidth(0.25 * MM_TO_PT)
    # Centering marks per ISO 5457
    mid_x = (fx0 + fx1) * 0.5
    mid_y = (fy0 + fy1) * 0.5
    tick_len = 5.0 * MM_TO_PT
    c.line(mid_x, fy0 - tick_len * 0.4, mid_x, fy0 + tick_len)
    c.line(mid_x, fy1 + tick_len * 0.4, mid_x, fy1 - tick_len)
    c.line(fx0 - tick_len * 0.4, mid_y, fx0 + tick_len, mid_y)
    c.line(fx1 + tick_len * 0.4, mid_y, fx1 - tick_len, mid_y)

    # Coordinate reference grid ticks along outer margin
    c.setFont(font_name, 6.5)
    cols = 6
    rows = 4
    for i in range(1, cols):
        gx = fx0 + fw * (i / cols)
        c.line(gx, fy1, gx, fy1 + 3.5 * MM_TO_PT)
        c.line(gx, fy0, gx, fy0 - 3.5 * MM_TO_PT)
    for i in range(cols):
        c.drawCentredString(fx0 + fw * ((i + 0.5) / cols), fy1 + 1.5 * MM_TO_PT, str(i + 1))
    for j in range(1, rows):
        gy = fy0 + fh * (j / rows)
        c.line(fx0, gy, fx0 - 3.5 * MM_TO_PT, gy)
        c.line(fx1, gy, fx1 + 3.5 * MM_TO_PT, gy)
    for j in range(rows):
        c.drawString(fx0 - 5.0 * MM_TO_PT, fy0 + fh * ((j + 0.5) / rows), chr(ord("A") + (rows - 1 - j)))

    # 2. Vector Drawing Entities in Model Viewport
    c.saveState()
    clip_path = c.beginPath()
    clip_path.rect(fx0 + 1.5 * MM_TO_PT, fy0 + tb_h + 1.5 * MM_TO_PT, fw - 3.0 * MM_TO_PT, fh - tb_h - 3.0 * MM_TO_PT)
    c.clipPath(clip_path, stroke=0, fill=0)

    def apply_pen(layer_id: str, aci: int | None = None, lw_mm: float | None = None) -> tuple[int, int, int]:
        rgb, snapped_lw, screening = _pen_for_entity(doc, layer_id, aci, lw_mm, meta["ctb"])
        alpha = max(0.15, min(1.0, screening / 100.0))
        c.setStrokeColor(Color(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, alpha=alpha))
        c.setFillColor(Color(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, alpha=alpha))
        c.setLineWidth(max(0.25, snapped_lw * MM_TO_PT))
        return rgb

    # XREF subtle underlay indicator
    for xref in doc.xrefs:
        apply_pen("A-XREF", None, 0.13)
        c.setDash([3, 3], 0)
        ox, oy = to_pt(xref.offset_xy[0], xref.offset_xy[1])
        c.rect(ox, oy, 24.0, 16.0, stroke=1, fill=0)
        c.setDash([], 0)
        c.setFont(font_name, 6.0)
        c.drawString(ox + 2.0, oy + 4.0, f"XREF:{xref.xref_id} ({xref.mode})")

    # Rooms (deduplicated polygon outline + label + area m2)
    for rm in deduplicate_rooms(doc.rooms):
        if len(rm.polygon_xy) >= 3:
            apply_pen(rm.layer, getattr(rm, "aci_color", None), rm.lineweight_mm)
            c.setDash([4, 2], 0)
            p = c.beginPath()
            x0p, y0p = to_pt(*rm.polygon_xy[0])
            p.moveTo(x0p, y0p)
            for pt in rm.polygon_xy[1:]:
                p.lineTo(*to_pt(*pt))
            p.close()
            c.drawPath(p, stroke=1, fill=0)
            c.setDash([], 0)

            placed_rm = placed_map.get(f"room::{rm.room_id}")
            rx_m = placed_rm.x if placed_rm is not None else (sum(pt[0] for pt in rm.polygon_xy) / len(rm.polygon_xy))
            ry_m = placed_rm.y if placed_rm is not None else (sum(pt[1] for pt in rm.polygon_xy) / len(rm.polygon_xy))
            rm_label = placed_rm.combined_text if placed_rm is not None else f"{rm.name}"
            pcx, pcy = to_pt(rx_m, ry_m)
            apply_pen("A-ANNO-TEXT", None, 0.18)
            c.setFont(font_name, 7.5)
            c.drawCentredString(pcx, pcy + 3.0, rm_label)
            c.setFont(font_name, 6.5)
            c.drawCentredString(pcx, pcy - 6.0, f"{rm.area_m2:.2f} m2")

    # Walls (double-line wall thickness + bulge arc support)
    for w in doc.walls:
        layer_id = w.layer or ("A-WALL-FULL" if w.is_exterior else "A-WALL-INTR")
        apply_pen(layer_id, getattr(w, "aci_color", None), max(w.lineweight_mm or 0.35, 0.35 if w.is_exterior else 0.25))
        pts = (
            tessellate_bulge_segment(w.start, w.end, w.bulge, max_sagitta_m=0.005)
            if abs(w.bulge) > 1e-12
            else [w.start, w.end]
        )
        half_t = w.thickness_m * 0.5
        for idx in range(len(pts) - 1):
            a = pts[idx]
            b = pts[idx + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            seg_len = math.hypot(dx, dy)
            if seg_len <= 1e-9:
                continue
            nx, ny = (-dy / seg_len) * half_t, (dx / seg_len) * half_t
            p1a = to_pt(a[0] + nx, a[1] + ny)
            p2a = to_pt(b[0] + nx, b[1] + ny)
            p1b = to_pt(a[0] - nx, a[1] - ny)
            p2b = to_pt(b[0] - nx, b[1] - ny)
            c.line(p1a[0], p1a[1], p2a[0], p2a[1])
            c.line(p1b[0], p1b[1], p2b[0], p2b[1])
            if idx == 0:
                c.line(p1a[0], p1a[1], p1b[0], p1b[1])
            if idx == len(pts) - 2:
                c.line(p2a[0], p2a[1], p2b[0], p2b[1])

    # Openings (doors with swing arcs, windows with double glazing)
    for op in doc.openings:
        pose = _opening_world_pose(doc, op)
        if pose is None:
            continue
        hinge, rot_deg = pose
        if op.opening_kind == "door":
            apply_pen("A-DOOR", getattr(op, "aci_color", None), op.lineweight_mm or 0.18)
            prim = door_swing_primitives(
                hinge,
                op.width_m,
                rotation_deg=rot_deg,
                handedness=op.swing_side,
            )
            ph = to_pt(*prim["hinge"])
            pl = to_pt(*prim["leaf_tip"])
            c.line(ph[0], ph[1], pl[0], pl[1])
            r_pt = prim["radius_m"] * scale_pt_per_m
            c.setDash([2, 2], 0)
            c.arc(
                ph[0] - r_pt,
                ph[1] - r_pt,
                ph[0] + r_pt,
                ph[1] + r_pt,
                startAng=prim["start_deg"],
                extent=prim["end_deg"] - prim["start_deg"],
            )
            c.setDash([], 0)
            if op.tag:
                c.setFont(font_name, 6.0)
                c.drawString((ph[0] + pl[0]) * 0.5, (ph[1] + pl[1]) * 0.5, op.tag)
        else:
            apply_pen("A-WIND", getattr(op, "aci_color", None), op.lineweight_mm or 0.18)
            rad = math.radians(rot_deg)
            ux, uy = math.cos(rad), math.sin(rad)
            nx, ny = -uy * 0.04, ux * 0.04
            p0 = to_pt(hinge[0] + nx, hinge[1] + ny)
            p1 = to_pt(hinge[0] + ux * op.width_m + nx, hinge[1] + uy * op.width_m + ny)
            q0 = to_pt(hinge[0] - nx, hinge[1] - ny)
            q1 = to_pt(hinge[0] + ux * op.width_m - nx, hinge[1] + uy * op.width_m - ny)
            c.line(p0[0], p0[1], p1[0], p1[1])
            c.line(q0[0], q0[1], q1[0], q1[1])

    # General CAD Entities
    for ent in doc.entities:
        apply_pen(ent.layer, getattr(ent, "aci_color", None), ent.lineweight_mm)
        if isinstance(ent, Line2D):
            p1, p2 = to_pt(*ent.start), to_pt(*ent.end)
            c.line(p1[0], p1[1], p2[0], p2[1])
        elif isinstance(ent, Polyline2D):
            pts: list[tuple[float, float]] = []
            verts = ent.vertices
            for i in range(len(verts) - 1):
                v0, v1 = verts[i], verts[i + 1]
                if abs(v0.bulge) > 1e-12:
                    pts.extend(tessellate_bulge_segment((v0.x, v0.y), (v1.x, v1.y), v0.bulge, max_sagitta_m=0.01)[:-1])
                else:
                    pts.append((v0.x, v0.y))
            pts.append((verts[-1].x, verts[-1].y))
            if ent.closed and abs(verts[-1].bulge) > 1e-12:
                pts.extend(
                    tessellate_bulge_segment((verts[-1].x, verts[-1].y), (verts[0].x, verts[0].y), verts[-1].bulge, max_sagitta_m=0.01)[1:-1]
                )
            p = c.beginPath()
            p.moveTo(*to_pt(*pts[0]))
            for pt in pts[1:]:
                p.lineTo(*to_pt(*pt))
            if ent.closed:
                p.close()
            c.drawPath(p, stroke=1, fill=0)
        elif isinstance(ent, Circle2D):
            pc = to_pt(*ent.center)
            c.circle(pc[0], pc[1], ent.radius_m * scale_pt_per_m, stroke=1, fill=0)
        elif isinstance(ent, Arc2D):
            pc = to_pt(*ent.center)
            r = ent.radius_m * scale_pt_per_m
            ext = (ent.end_deg - ent.start_deg) % 360.0 or 360.0
            c.arc(pc[0] - r, pc[1] - r, pc[0] + r, pc[1] + r, startAng=ent.start_deg, extent=ext)
        elif isinstance(ent, Ellipse2D):
            pc = to_pt(*ent.center)
            rx = math.hypot(ent.major_axis[0], ent.major_axis[1]) * scale_pt_per_m
            ry = rx * ent.ratio
            ang = math.degrees(math.atan2(ent.major_axis[1], ent.major_axis[0]))
            c.saveState()
            c.translate(pc[0], pc[1])
            c.rotate(ang)
            c.ellipse(-rx, -ry, rx, ry, stroke=1, fill=0)
            c.restoreState()
        elif isinstance(ent, BSpline2D):
            pts = evaluate_bspline(ent.control_points, degree=ent.degree, knots=ent.knots, weights=ent.weights)
            if len(pts) >= 2:
                p = c.beginPath()
                p.moveTo(*to_pt(*pts[0]))
                for pt in pts[1:]:
                    p.lineTo(*to_pt(*pt))
                if ent.closed:
                    p.close()
                c.drawPath(p, stroke=1, fill=0)
        elif isinstance(ent, Hatch2D):
            # Render outer loop + island cutouts cleanly
            p = c.beginPath()
            p.moveTo(*to_pt(*ent.outer_loop[0]))
            for pt in ent.outer_loop[1:]:
                p.lineTo(*to_pt(*pt))
            p.close()
            for isl in ent.islands:
                if len(isl) >= 3:
                    p.moveTo(*to_pt(*isl[0]))
                    for pt in isl[1:]:
                        p.lineTo(*to_pt(*pt))
                    p.close()
            c.drawPath(p, stroke=1, fill=0)
        elif isinstance(ent, (Text2D, MText2D)):
            placed_ent = placed_map.get(f"ent::{ent.entity_id}")
            pt = to_pt(placed_ent.x, placed_ent.y) if placed_ent is not None else to_pt(*ent.position)
            fs = max(5.5, min(22.0, ent.height_m * scale_pt_per_m))
            c.setFont(font_name, fs)
            out_txt = placed_ent.combined_text if placed_ent is not None else (ent.text.splitlines()[0] if ent.text else "")
            c.drawString(pt[0], pt[1], out_txt)
        elif isinstance(ent, Dimension2D):
            p1, p2 = to_pt(*ent.p1), to_pt(*ent.p2)
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            dlen = math.hypot(dx, dy)
            if dlen > 1e-6:
                nx, ny = -dy / dlen, dx / dlen
                off = ent.offset_m * scale_pt_per_m
                q1 = (p1[0] + nx * off, p1[1] + ny * off)
                q2 = (p2[0] + nx * off, p2[1] + ny * off)
                c.line(p1[0], p1[1], q1[0], q1[1])
                c.line(p2[0], p2[1], q2[0], q2[1])
                c.line(q1[0], q1[1], q2[0], q2[1])
                # _ARCHTICK 45-deg slash markers
                t = 4.0
                c.line(q1[0] - t, q1[1] - t, q1[0] + t, q1[1] + t)
                c.line(q2[0] - t, q2[1] - t, q2[0] + t, q2[1] + t)
                dist_m = math.hypot(ent.p2[0] - ent.p1[0], ent.p2[1] - ent.p1[1])
                label = format_canonical_dimension_once(
                    dist_m,
                    label_text=ent.label_text or f"{int(round(dist_m * 1000))} mm",
                    override_text=ent.override_text,
                )
                c.setFont(font_name, 6.5)
                c.drawCentredString((q1[0] + q2[0]) * 0.5, (q1[1] + q2[1]) * 0.5 + 3.0, label)
        elif isinstance(ent, Leader2D):
            p = c.beginPath()
            p.moveTo(*to_pt(*ent.points[0]))
            for pt in ent.points[1:]:
                p.lineTo(*to_pt(*pt))
            c.drawPath(p, stroke=1, fill=0)
            last = to_pt(*ent.points[-1])
            c.setFont(font_name, 6.5)
            c.drawString(last[0] + 3.0, last[1], ent.text)
        elif isinstance(ent, RevisionCloud2D):
            c.setDash([3, 2], 0)
            verts = ent.vertices
            p = c.beginPath()
            p.moveTo(*to_pt(*verts[0]))
            for pt in verts[1:]:
                p.lineTo(*to_pt(*pt))
            p.close()
            c.drawPath(p, stroke=1, fill=0)
            c.setDash([], 0)
            tag_pt = to_pt(*verts[0])
            c.setFont(font_name, 6.0)
            c.drawString(tag_pt[0] + 3.0, tag_pt[1] + 3.0, f"[{ent.revision_tag}]")
        elif isinstance(ent, DetailCallout2D):
            pc = to_pt(*ent.center)
            r = ent.radius_m * scale_pt_per_m
            c.setDash([4, 2], 0)
            c.circle(pc[0], pc[1], r, stroke=1, fill=0)
            c.setDash([], 0)
            c.setFont(font_name, 6.5)
            c.drawString(pc[0] + r * 0.72, pc[1] + r * 0.72, f"{ent.callout_id} ({ent.target_scale})")
        elif isinstance(ent, SectionCutMarker2D):
            p1, p2 = to_pt(*ent.start), to_pt(*ent.end)
            c.setDash([8, 3, 2, 3], 0)
            c.line(p1[0], p1[1], p2[0], p2[1])
            c.setDash([], 0)
            c.circle(p1[0], p1[1], 7.0, stroke=1, fill=0)
            c.circle(p2[0], p2[1], 7.0, stroke=1, fill=0)
            c.setFont(font_name, 6.5)
            c.drawCentredString(p1[0], p1[1] - 2.0, ent.section_label)
            c.drawCentredString(p2[0], p2[1] - 2.0, ent.section_label)
        elif isinstance(ent, BlockInsert):
            pi = to_pt(*ent.insert)
            c.rect(pi[0] - 4.0, pi[1] - 4.0, 8.0, 8.0, stroke=1, fill=0)
            c.setFont(font_name, 5.5)
            c.drawString(pi[0] + 5.0, pi[1] - 2.0, ent.block_name)

    c.restoreState()

    # 3. North Arrow (top-right inside frame)
    na_x = fx1 - 14.0 * MM_TO_PT
    na_y = fy1 - 14.0 * MM_TO_PT
    c.setStrokeColorRGB(0.1, 0.1, 0.1)
    c.setFillColorRGB(0.1, 0.1, 0.1)
    c.setLineWidth(0.35 * MM_TO_PT)
    na_r = 6.0 * MM_TO_PT
    c.circle(na_x, na_y, na_r, stroke=1, fill=0)
    na_prim = north_arrow_primitives((na_x, na_y), radius_m=na_r)
    wedge = c.beginPath()
    wedge.moveTo(*na_prim["filled_wedge"][0])
    wedge.lineTo(*na_prim["filled_wedge"][1])
    wedge.lineTo(*na_prim["filled_wedge"][2])
    wedge.close()
    c.drawPath(wedge, stroke=1, fill=1)
    c.setFont(font_name, 7.0)
    c.drawCentredString(na_x, na_y + na_r + 3.0, translate_phrase("north", language) if bilingual_active else "N")

    # 4. Drawing Index & 1:20 Detail Callouts Strip (bottom-left inside frame)
    idx_w = max(60.0, fw - tb_w - 4.0 * MM_TO_PT)
    c.setStrokeColorRGB(0.15, 0.15, 0.15)
    c.setFillColorRGB(0.1, 0.1, 0.1)
    c.setLineWidth(0.35 * MM_TO_PT)
    c.rect(fx0, fy0, idx_w, tb_h, stroke=1, fill=0)
    c.line(fx0, fy0 + tb_h * 0.52, fx0 + idx_w, fy0 + tb_h * 0.52)

    c.setFont(font_name, 6.5)
    c.drawString(fx0 + 4.0, fy0 + tb_h - 9.0, "DRAWING INDEX (ISO 5457 / ISO 7200)")
    row_y = fy0 + tb_h - 18.0
    for s in doc.sheets[:4]:
        c.setFont(font_name, 5.8)
        c.drawString(fx0 + 4.0, row_y, f"{s.sheet_id} | {s.title} | {s.scale_label} | {s.cde_state} {s.suitability_code}")
        row_y -= 7.5

    callouts = _collect_detail_callouts(doc, sheet)
    scheds = build_sheet_schedules(doc)
    door_summary_lbl = ", ".join(r["label"] for r in scheds["door_summary"][:4]) or "None"
    room_summary_lbl = ", ".join(f"{r['name']} {r['area_m2']:.1f}m2" for r in scheds["arch_room_schedule"]["rows"][:3]) or "None"
    c.setFont(font_name, 6.5)
    c.drawString(fx0 + 4.0, fy0 + tb_h * 0.52 - 9.0, "DETAIL CALLOUTS, SCHEDULES & ISO 19650 STATUS")
    call_str = "; ".join(f"{it['callout_id']} ({it['scale']} -> {it['target_sheet_id']})" for it in callouts[:3])
    c.setFont(font_name, 5.8)
    c.drawString(fx0 + 4.0, fy0 + tb_h * 0.52 - 17.5, f"Details: {call_str} | Doors: {door_summary_lbl}")
    c.drawString(fx0 + 4.0, fy0 + tb_h * 0.52 - 25.0, f"Rooms: {room_summary_lbl}")
    c.drawString(
        fx0 + 4.0,
        fy0 + 5.0,
        f"ISO 19650 Suitability: {meta['suitability_desc']} | Readiness: {meta['readiness_state']}",
    )

    # 5. ISO 7200 Title Block (bottom-right inside frame)
    tb_x0 = fx1 - tb_w
    c.setStrokeColorRGB(0.08, 0.08, 0.08)
    c.setLineWidth(0.50 * MM_TO_PT)
    c.rect(tb_x0, fy0, tb_w, tb_h, stroke=1, fill=0)
    c.setLineWidth(0.25 * MM_TO_PT)
    c.line(tb_x0, fy0 + tb_h * 0.66, fx1, fy0 + tb_h * 0.66)
    c.line(tb_x0, fy0 + tb_h * 0.33, fx1, fy0 + tb_h * 0.33)
    c.line(tb_x0 + tb_w * 0.55, fy0, tb_x0 + tb_w * 0.55, fy0 + tb_h * 0.66)

    c.setFont(font_name, 8.5)
    c.drawString(tb_x0 + 6.0, fy0 + tb_h - 11.0, f"{meta['project_name']}")
    c.setFont(font_name, 7.0)
    sheet_title_out = format_bilingual_label(
        meta["sheet_title"],
        language,
        bilingual_drawing_labels=bilingual_active,
    )
    c.drawString(tb_x0 + 6.0, fy0 + tb_h - 20.0, sheet_title_out)

    c.setFont(font_name, 6.2)
    c.drawString(tb_x0 + 6.0, fy0 + tb_h * 0.66 - 9.0, f"Sheet: {meta['sheet_id']}   Scale: {meta['scale']}")
    c.drawString(tb_x0 + 6.0, fy0 + tb_h * 0.66 - 18.0, f"Drawn By: {meta['drawn_by']}")
    c.drawString(tb_x0 + tb_w * 0.55 + 6.0, fy0 + tb_h * 0.66 - 9.0, f"Date: {meta['date']}   Rev: {meta['revision']}")
    c.drawString(tb_x0 + tb_w * 0.55 + 6.0, fy0 + tb_h * 0.66 - 18.0, f"Paper: {meta['paper_size']}   CTB: {meta['ctb']}")

    c.drawString(tb_x0 + 6.0, fy0 + tb_h * 0.33 - 9.0, f"CDE: {meta['cde_state']} / {meta['suitability_code']}")
    c.drawString(tb_x0 + 6.0, fy0 + 5.0, f"Font: {font_name}")
    c.drawString(tb_x0 + tb_w * 0.55 + 6.0, fy0 + tb_h * 0.33 - 9.0, f"Readiness: {meta['readiness_state']}")
    c.drawString(tb_x0 + tb_w * 0.55 + 6.0, fy0 + 5.0, f"Chk: {meta['checked_by']}")

    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Vector SVG Sheet Plotter
# ---------------------------------------------------------------------------


def render_sheet_svg_bytes(
    doc: CadDocumentV1,
    sheet: CadSheetSpec,
    ctb_name: str,
    *,
    project_name: str = "StruvoCivil BIM Project",
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> bytes:
    """Plot ``doc`` onto an ISO 5457 / 7200 / 19650 vector SVG sheet."""
    meta = _iso_7200_fields(doc, sheet, project_name=project_name, ctb_name=ctb_name)
    bilingual_active = bool(bilingual_drawing_labels and language != "en")
    label_plan = _build_sheet_bilingual_plan(
        doc,
        sheet,
        language=language,
        bilingual_drawing_labels=bilingual_drawing_labels,
    )
    placed_map = label_plan["by_id"]
    w_mm, h_mm = _sheet_page_size_mm(sheet)
    # 3 px/mm high-res SVG canvas
    px_per_mm = 3.0
    width_px = w_mm * px_per_mm
    height_px = h_mm * px_per_mm
    l_mm, b_mm, r_mm, t_mm = _iso_5457_margins_mm(sheet)
    fx0 = l_mm * px_per_mm
    fy_top = t_mm * px_per_mm
    fw = (w_mm - l_mm - r_mm) * px_per_mm
    fh = (h_mm - t_mm - b_mm) * px_per_mm
    tb_h = min(44.0, (h_mm - t_mm - b_mm) * 0.22) * px_per_mm
    tb_w = min(170.0, (w_mm - l_mm - r_mm) * 0.45) * px_per_mm

    vp_x0 = fx0 + 6.0 * px_per_mm
    vp_y_top = fy_top + 6.0 * px_per_mm
    vp_w = max(60.0, fw - 12.0 * px_per_mm)
    vp_h = max(60.0, fh - tb_h - 14.0 * px_per_mm)

    min_x, min_y, max_x, max_y = _document_bbox_for_sheet(doc, sheet)
    span_x = max(1e-3, max_x - min_x)
    span_y = max(1e-3, max_y - min_y)
    scale = min(vp_w / span_x, vp_h / span_y)
    ox = vp_x0 + (vp_w - span_x * scale) * 0.5
    oy = vp_y_top + (vp_h - span_y * scale) * 0.5

    def tx(x: float) -> float:
        return ox + (x - min_x) * scale

    def ty(y: float) -> float:
        return oy + (max_y - y) * scale

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px:.1f}" height="{height_px:.1f}" viewBox="0 0 {width_px:.1f} {height_px:.1f}">',
        f'<rect x="0" y="0" width="{width_px:.1f}" height="{height_px:.1f}" fill="#ffffff"/>',
        f'<rect x="{fx0:.1f}" y="{fy_top:.1f}" width="{fw:.1f}" height="{fh:.1f}" fill="none" stroke="#111827" stroke-width="2.1"/>',
    ]

    for w in doc.walls:
        layer_id = w.layer or ("A-WALL-FULL" if w.is_exterior else "A-WALL-INTR")
        rgb, lw_mm, _ = _pen_for_entity(doc, layer_id, getattr(w, "aci_color", None), w.lineweight_mm, meta["ctb"])
        stroke = f"rgb({rgb[0]},{rgb[1]},{rgb[2]})"
        sw = max(0.75, lw_mm * px_per_mm)
        pts = (
            tessellate_bulge_segment(w.start, w.end, w.bulge, max_sagitta_m=0.005)
            if abs(w.bulge) > 1e-12
            else [w.start, w.end]
        )
        d = " ".join(
            f"{'M' if i == 0 else 'L'} {tx(p[0]):.2f} {ty(p[1]):.2f}" for i, p in enumerate(pts)
        )
        lines.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-linecap="round"/>')

    for op in doc.openings:
        pose = _opening_world_pose(doc, op)
        if pose is None:
            continue
        hinge, rot_deg = pose
        if op.opening_kind == "door":
            rgb, lw_mm, _ = _pen_for_entity(doc, "A-DOOR", getattr(op, "aci_color", None), op.lineweight_mm, meta["ctb"])
            stroke = f"rgb({rgb[0]},{rgb[1]},{rgb[2]})"
            prim = door_swing_primitives(hinge, op.width_m, rotation_deg=rot_deg, handedness=op.swing_side)
            lines.append(
                f'<line x1="{tx(prim["hinge"][0]):.2f}" y1="{ty(prim["hinge"][1]):.2f}" '
                f'x2="{tx(prim["leaf_tip"][0]):.2f}" y2="{ty(prim["leaf_tip"][1]):.2f}" '
                f'stroke="{stroke}" stroke-width="{max(0.6, lw_mm * px_per_mm):.2f}"/>'
            )

    for ent in doc.entities:
        rgb, lw_mm, screening = _pen_for_entity(doc, ent.layer, getattr(ent, "aci_color", None), ent.lineweight_mm, meta["ctb"])
        stroke = f"rgb({rgb[0]},{rgb[1]},{rgb[2]})"
        sw = max(0.5, lw_mm * px_per_mm)
        opacity = f"{max(0.15, min(1.0, screening / 100.0)):.2f}"
        if isinstance(ent, Line2D):
            lines.append(
                f'<line x1="{tx(ent.start[0]):.2f}" y1="{ty(ent.start[1]):.2f}" '
                f'x2="{tx(ent.end[0]):.2f}" y2="{ty(ent.end[1]):.2f}" '
                f'stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
        elif isinstance(ent, Circle2D):
            lines.append(
                f'<circle cx="{tx(ent.center[0]):.2f}" cy="{ty(ent.center[1]):.2f}" '
                f'r="{ent.radius_m * scale:.2f}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
        elif isinstance(ent, Arc2D):
            r = ent.radius_m * scale
            cx, cy = tx(ent.center[0]), ty(ent.center[1])
            s_rad = math.radians(ent.start_deg)
            e_rad = math.radians(ent.end_deg)
            sweep = (ent.end_deg - ent.start_deg) % 360.0 or 360.0
            if sweep >= 359.999:
                lines.append(
                    f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" '
                    f'fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
            else:
                x0 = tx(ent.center[0] + ent.radius_m * math.cos(s_rad))
                y0 = ty(ent.center[1] + ent.radius_m * math.sin(s_rad))
                x1 = tx(ent.center[0] + ent.radius_m * math.cos(e_rad))
                y1 = ty(ent.center[1] + ent.radius_m * math.sin(e_rad))
                large_arc = 1 if sweep > 180.0 else 0
                lines.append(
                    f'<path d="M {x0:.2f} {y0:.2f} A {r:.2f} {r:.2f} 0 {large_arc} 0 {x1:.2f} {y1:.2f}" '
                    f'fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
        elif isinstance(ent, Ellipse2D):
            cx, cy = tx(ent.center[0]), ty(ent.center[1])
            rx = math.hypot(ent.major_axis[0], ent.major_axis[1]) * scale
            ry = rx * ent.ratio
            ang = -math.degrees(math.atan2(ent.major_axis[1], ent.major_axis[0]))
            lines.append(
                f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" '
                f'transform="rotate({ang:.2f} {cx:.2f} {cy:.2f})" '
                f'fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
        elif isinstance(ent, Polyline2D):
            poly_pts: list[tuple[float, float]] = []
            verts = ent.vertices
            for i in range(len(verts) - 1):
                v0, v1 = verts[i], verts[i + 1]
                if abs(v0.bulge) > 1e-12:
                    poly_pts.extend(tessellate_bulge_segment((v0.x, v0.y), (v1.x, v1.y), v0.bulge, max_sagitta_m=0.01)[:-1])
                else:
                    poly_pts.append((v0.x, v0.y))
            poly_pts.append((verts[-1].x, verts[-1].y))
            if ent.closed and abs(verts[-1].bulge) > 1e-12:
                poly_pts.extend(
                    tessellate_bulge_segment((verts[-1].x, verts[-1].y), (verts[0].x, verts[0].y), verts[-1].bulge, max_sagitta_m=0.01)[1:-1]
                )
            pts = " ".join(f"{tx(px):.2f},{ty(py):.2f}" for px, py in poly_pts)
            tag = "polygon" if ent.closed else "polyline"
            lines.append(
                f'<{tag} points="{pts}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
        elif isinstance(ent, BSpline2D):
            bpts = evaluate_bspline(ent.control_points, degree=ent.degree, knots=ent.knots, weights=ent.weights)
            if len(bpts) >= 2:
                d = " ".join(f"{'M' if i == 0 else 'L'} {tx(p[0]):.2f} {ty(p[1]):.2f}" for i, p in enumerate(bpts))
                if ent.closed:
                    d += " Z"
                lines.append(
                    f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
        elif isinstance(ent, Hatch2D):
            d_parts = [
                " ".join(f"{'M' if i == 0 else 'L'} {tx(p[0]):.2f} {ty(p[1]):.2f}" for i, p in enumerate(ent.outer_loop)) + " Z"
            ]
            for isl in ent.islands:
                if len(isl) >= 3:
                    d_parts.append(
                        " ".join(f"{'M' if i == 0 else 'L'} {tx(p[0]):.2f} {ty(p[1]):.2f}" for i, p in enumerate(isl)) + " Z"
                    )
            lines.append(
                f'<path d="{" ".join(d_parts)}" fill="none" fill-rule="evenodd" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
        elif isinstance(ent, Dimension2D):
            p1 = (tx(ent.p1[0]), ty(ent.p1[1]))
            p2 = (tx(ent.p2[0]), ty(ent.p2[1]))
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            dlen = math.hypot(dx, dy)
            if dlen > 1e-6:
                # Y is inverted in SVG, so +offset_m along CAD left normal maps to (dy, -dx)/dlen
                nx, ny = dy / dlen, -dx / dlen
                off = ent.offset_m * scale
                q1 = (p1[0] + nx * off, p1[1] + ny * off)
                q2 = (p2[0] + nx * off, p2[1] + ny * off)
                lines.append(
                    f'<line x1="{p1[0]:.2f}" y1="{p1[1]:.2f}" x2="{q1[0]:.2f}" y2="{q1[1]:.2f}" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
                lines.append(
                    f'<line x1="{p2[0]:.2f}" y1="{p2[1]:.2f}" x2="{q2[0]:.2f}" y2="{q2[1]:.2f}" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
                lines.append(
                    f'<line x1="{q1[0]:.2f}" y1="{q1[1]:.2f}" x2="{q2[0]:.2f}" y2="{q2[1]:.2f}" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
                )
                t = 5.0
                lines.append(
                    f'<line x1="{q1[0] - t:.2f}" y1="{q1[1] + t:.2f}" x2="{q1[0] + t:.2f}" y2="{q1[1] - t:.2f}" stroke="{stroke}" stroke-width="{sw:.2f}"/>'
                )
                lines.append(
                    f'<line x1="{q2[0] - t:.2f}" y1="{q2[1] + t:.2f}" x2="{q2[0] + t:.2f}" y2="{q2[1] - t:.2f}" stroke="{stroke}" stroke-width="{sw:.2f}"/>'
                )
                dist_m = math.hypot(ent.p2[0] - ent.p1[0], ent.p2[1] - ent.p1[1])
                label = format_canonical_dimension_once(
                    dist_m,
                    label_text=ent.label_text or f"{int(round(dist_m * 1000))} mm",
                    override_text=ent.override_text,
                )
                lines.append(
                    f'<text x="{(q1[0] + q2[0]) * 0.5:.2f}" y="{(q1[1] + q2[1]) * 0.5 - 4.0:.2f}" '
                    f'text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="{stroke}">{xml_escape(label)}</text>'
                )
        elif isinstance(ent, Leader2D):
            pts = " ".join(f"{tx(p[0]):.2f},{ty(p[1]):.2f}" for p in ent.points)
            lines.append(
                f'<polyline points="{pts}" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
            lx, ly = tx(ent.points[-1][0]), ty(ent.points[-1][1])
            lines.append(
                f'<text x="{lx + 4.0:.2f}" y="{ly:.2f}" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="{stroke}">{xml_escape(ent.text)}</text>'
            )
        elif isinstance(ent, RevisionCloud2D):
            pts = " ".join(f"{tx(p[0]):.2f},{ty(p[1]):.2f}" for p in ent.vertices)
            lines.append(
                f'<polygon points="{pts}" fill="none" stroke="{stroke}" stroke-dasharray="6,3" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
            rx0, ry0 = tx(ent.vertices[0][0]), ty(ent.vertices[0][1])
            lines.append(
                f'<text x="{rx0 + 4.0:.2f}" y="{ry0 - 4.0:.2f}" font-family="Helvetica, Arial, sans-serif" font-size="9" fill="{stroke}">[{xml_escape(ent.revision_tag)}]</text>'
            )
        elif isinstance(ent, SectionCutMarker2D):
            x1, y1 = tx(ent.start[0]), ty(ent.start[1])
            x2, y2 = tx(ent.end[0]), ty(ent.end[1])
            lines.append(
                f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                f'stroke="{stroke}" stroke-dasharray="10,4,2,4" stroke-width="{sw:.2f}" stroke-opacity="{opacity}"/>'
            )
            for cx_s, cy_s in ((x1, y1), (x2, y2)):
                lines.append(f'<circle cx="{cx_s:.2f}" cy="{cy_s:.2f}" r="9.0" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}"/>')
                lines.append(
                    f'<text x="{cx_s:.2f}" y="{cy_s + 3.0:.2f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9" fill="{stroke}">{xml_escape(ent.section_label)}</text>'
                )
        elif isinstance(ent, DetailCallout2D):
            lines.append(
                f'<circle cx="{tx(ent.center[0]):.2f}" cy="{ty(ent.center[1]):.2f}" '
                f'r="{ent.radius_m * scale:.2f}" fill="none" stroke="{stroke}" stroke-dasharray="5,3" stroke-width="{sw:.2f}"/>'
            )
        elif isinstance(ent, BlockInsert):
            ix, iy = tx(ent.insert[0]), ty(ent.insert[1])
            lines.append(
                f'<rect x="{ix - 5.0:.2f}" y="{iy - 5.0:.2f}" width="10.0" height="10.0" fill="none" stroke="{stroke}" stroke-width="{sw:.2f}"/>'
            )
            lines.append(
                f'<text x="{ix + 7.0:.2f}" y="{iy + 3.0:.2f}" font-family="Helvetica, Arial, sans-serif" font-size="8.5" fill="{stroke}">{xml_escape(ent.block_name)}</text>'
            )
        elif isinstance(ent, (Text2D, MText2D)):
            placed_ent = placed_map.get(f"ent::{ent.entity_id}")
            lx = tx(placed_ent.x) if placed_ent is not None else tx(ent.position[0])
            ly = ty(placed_ent.y) if placed_ent is not None else ty(ent.position[1])
            out_txt = placed_ent.combined_text if placed_ent is not None else ent.text
            lines.append(
                f'<text x="{lx:.2f}" y="{ly:.2f}" '
                f'font-family="Helvetica, Arial, sans-serif" font-size="11" fill="{stroke}">{xml_escape(out_txt)}</text>'
            )

    for rm in deduplicate_rooms(doc.rooms):
        if rm.polygon_xy:
            placed_rm = placed_map.get(f"room::{rm.room_id}")
            if placed_rm is not None:
                rx_m, ry_m = placed_rm.x, placed_rm.y
                rm_txt = placed_rm.combined_text
            else:
                rx_m = sum(pt[0] for pt in rm.polygon_xy) / len(rm.polygon_xy)
                ry_m = sum(pt[1] for pt in rm.polygon_xy) / len(rm.polygon_xy)
                rm_txt = rm.name
            lines.append(
                f'<text x="{tx(rx_m):.2f}" y="{ty(ry_m):.2f}" text-anchor="middle" '
                f'font-family="Helvetica, Arial, sans-serif" font-size="10" fill="#1e293b">{xml_escape(rm_txt)}</text>'
            )

    # ISO 7200 Title block in SVG bottom-right
    tb_x = fx0 + fw - tb_w
    tb_y = fy_top + fh - tb_h
    lines.append(
        f'<rect x="{tb_x:.1f}" y="{tb_y:.1f}" width="{tb_w:.1f}" height="{tb_h:.1f}" '
        f'fill="#f8fafc" stroke="#111827" stroke-width="1.5"/>'
    )
    lines.append(
        f'<text x="{tb_x + 10:.1f}" y="{tb_y + 18:.1f}" font-family="Helvetica, Arial, sans-serif" font-size="11" font-weight="bold" fill="#0f172a">'
        f'{xml_escape(meta["project_name"])} | {xml_escape(meta["sheet_id"])} ({xml_escape(meta["scale"])})</text>'
    )
    sheet_title_svg = format_bilingual_label(
        meta["sheet_title"],
        language,
        bilingual_drawing_labels=bilingual_active,
    )
    lines.append(
        f'<text x="{tb_x + 10:.1f}" y="{tb_y + 36:.1f}" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="#334155">'
        f'{xml_escape(sheet_title_svg)} | Rev {xml_escape(meta["revision"])} | {xml_escape(meta["date"])} | {xml_escape(meta["drawn_by"])}</text>'
    )
    lines.append(
        f'<text x="{tb_x + 10:.1f}" y="{tb_y + 54:.1f}" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="#1e293b">'
        f'ISO 19650 {xml_escape(meta["cde_state"])} {xml_escape(meta["suitability_code"])} | {xml_escape(meta["readiness_state"])} | CTB: {xml_escape(meta["ctb"])}</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines).encode("utf-8")


# ---------------------------------------------------------------------------
# DXF Sheet Renderer & Batch Publish ZIP
# ---------------------------------------------------------------------------


def render_sheet_dxf_bytes(
    doc: CadDocumentV1,
    sheet: CadSheetSpec | None = None,
    ctb_name: str | None = None,
    *,
    project_name: str = "StruvoCivil BIM Project",
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> bytes:
    """Export ``doc`` to AC1015 DXF with ISO 13567 layers & parametric block helpers."""
    import ezdxf

    base_bytes = export_to_dxf(
        doc,
        as_bytes=True,
        language=language,
        bilingual_drawing_labels=bilingual_drawing_labels,
    )
    assert isinstance(base_bytes, bytes)
    dxf_doc = ezdxf.read(io.StringIO(base_bytes.decode("utf-8")))
    ensure_iso_13567_layers(dxf_doc)
    ensure_arch_dimstyle(dxf_doc)
    if sheet is not None:
        meta = _iso_7200_fields(doc, sheet, project_name=project_name, ctb_name=ctb_name)
        dxf_doc.header["$LASTSAVEDBY"] = meta["drawn_by"]
    out = io.StringIO()
    dxf_doc.write(out)
    return out.getvalue().encode("utf-8")


def publish_sheet_batch_zip(
    doc: CadDocumentV1,
    *,
    project_id: int,
    project_name: str = "StruvoCivil BIM Project",
    revision_id: int | None = None,
    journal_seq: int = 0,
    sheets: Iterable[CadSheetSpec] | None = None,
    ctb_name: str | None = None,
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    """Build a batch publish ``.zip`` containing PDF, DXF, SVG, and SHA-256 ``manifest.json``."""
    target_sheets = list(sheets) if sheets is not None else list(doc.sheets)
    if not target_sheets:
        raise ValueError("Cannot publish empty sheet list.")

    manifest_files: list[dict[str, Any]] = []
    sheet_records: list[dict[str, Any]] = []
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for sheet in target_sheets:
            resolved_ctb = ctb_name or sheet.plot_style or doc.plot_style_table or "monochrome.ctb"
            meta = _iso_7200_fields(doc, sheet, project_name=project_name, ctb_name=resolved_ctb)

            dxf_b = render_sheet_dxf_bytes(
                doc,
                sheet=sheet,
                ctb_name=resolved_ctb,
                project_name=project_name,
                language=language,
                bilingual_drawing_labels=bilingual_drawing_labels,
            )
            pdf_b = render_sheet_pdf_bytes(
                doc,
                sheet,
                resolved_ctb,
                project_name=project_name,
                language=language,
                bilingual_drawing_labels=bilingual_drawing_labels,
            )
            svg_b = render_sheet_svg_bytes(
                doc,
                sheet,
                resolved_ctb,
                project_name=project_name,
                language=language,
                bilingual_drawing_labels=bilingual_drawing_labels,
            )

            dxf_name = f"{sheet.sheet_id}.dxf"
            pdf_name = f"{sheet.sheet_id}.pdf"
            svg_name = f"{sheet.sheet_id}.svg"

            zf.writestr(dxf_name, dxf_b)
            zf.writestr(pdf_name, pdf_b)
            zf.writestr(svg_name, svg_b)

            dxf_sha = hashlib.sha256(dxf_b).hexdigest()
            pdf_sha = hashlib.sha256(pdf_b).hexdigest()
            svg_sha = hashlib.sha256(svg_b).hexdigest()

            manifest_files.extend(
                [
                    {"name": dxf_name, "format": "dxf", "sheet_id": sheet.sheet_id, "sha256": dxf_sha, "size_bytes": len(dxf_b)},
                    {"name": pdf_name, "format": "pdf", "sheet_id": sheet.sheet_id, "sha256": pdf_sha, "size_bytes": len(pdf_b)},
                    {"name": svg_name, "format": "svg", "sheet_id": sheet.sheet_id, "sha256": svg_sha, "size_bytes": len(svg_b)},
                ]
            )
            sheet_records.append(
                {
                    "sheet_id": sheet.sheet_id,
                    "container_id": f"STRUVO-{project_id}-{sheet.sheet_id}",
                    "iso_7200": {
                        "project_name": meta["project_name"],
                        "sheet_id": meta["sheet_id"],
                        "sheet_title": meta["sheet_title"],
                        "scale": meta["scale"],
                        "date": meta["date"],
                        "revision": meta["revision"],
                        "drawn_by": meta["drawn_by"],
                        "paper_size": meta["paper_size"],
                    },
                    "iso_19650": {
                        "cde_state": meta["cde_state"],
                        "suitability_code": meta["suitability_code"],
                        "suitability_desc": meta["suitability_desc"],
                        "readiness_state": meta["readiness_state"],
                    },
                    "ctb": resolved_ctb,
                    "detail_callouts": _collect_detail_callouts(doc, sheet),
                }
            )

        primary = target_sheets[0]
        manifest: dict[str, Any] = {
            "schema": "struvocivil.sheet-publication/1",
            "project_id": project_id,
            "project_name": project_name,
            "revision_id": revision_id,
            "journal_seq": journal_seq,
            "sheet_id": primary.sheet_id,
            "ctb": ctb_name or primary.plot_style or doc.plot_style_table or "monochrome.ctb",
            "sheets": sheet_records,
            "schedules": build_sheet_schedules(doc),
            "files": manifest_files,
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    zip_bytes = buf.getvalue()
    manifest["package_sha256"] = hashlib.sha256(zip_bytes).hexdigest()
    return zip_bytes, manifest
