"""Pure-stdlib PDF vector underlay parser (zlib + CTM graphics state + path operators).

Zero external PDF dependencies (never imports pypdf, PyPDF2, fitz, or pymupdf).
Extracts normalized Line2D and Polyline2D vector paths and bounding boxes from
PDF content streams for CAD underlay calibration and tracing (F14).
"""

from __future__ import annotations

import math
import re
import zlib
from typing import Any

from app.services.cad_kernel.identity import make_stable_id
from app.services.cad_kernel.models import (
    LINEAR_TOL_M,
    Line2D,
    Point2D,
    PolyVertex2D,
    Polyline2D,
)

MAX_PDF_DECOMPRESSED_BYTES = 8 * 1024 * 1024
PDF_PT_TO_M = 0.0254 / 72.0
_MAX_CTM_STACK = 64

_PDF_STREAM_RE = re.compile(
    rb"(<<(?P<dict>.*?)>>\s*)?stream\r?\n(?P<body>.*?)\r?\n?endstream",
    re.DOTALL,
)
_PDF_IMAGE_SUBTYPE_RE = re.compile(rb"/Subtype\s*/Image\b")
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")
_PDF_MEDIABOX_RE = re.compile(
    rb"/MediaBox\s*\[\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\]"
)

CtmMatrix = tuple[float, float, float, float, float, float]
_IDENTITY_CTM: CtmMatrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul_ctm(m_local: CtmMatrix, m_cur: CtmMatrix) -> CtmMatrix:
    """Multiply local 2D affine matrix M_local by current CTM (PDF row-vector convention)."""
    a, b, c, d, e, f = m_local
    a0, b0, c0, d0, e0, f0 = m_cur
    return (
        a * a0 + b * c0,
        a * b0 + b * d0,
        c * a0 + d * c0,
        c * b0 + d * d0,
        e * a0 + f * c0 + e0,
        e * b0 + f * d0 + f0,
    )


def _apply_ctm(ctm: CtmMatrix, x: float, y: float, unit_scale_m: float) -> Point2D:
    a, b, c, d, e, f = ctm
    tx = (a * x + c * y + e) * unit_scale_m
    ty = (b * x + d * y + f) * unit_scale_m
    return (float(tx), float(ty))


def _sample_cubic_bezier(
    p0: Point2D,
    p1: Point2D,
    p2: Point2D,
    p3: Point2D,
    steps: int = 8,
) -> list[Point2D]:
    pts: list[Point2D] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        mt2 = mt * mt
        t2 = t * t
        x = (mt2 * mt) * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + (t2 * t) * p3[0]
        y = (mt2 * mt) * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + (t2 * t) * p3[1]
        pts.append((float(x), float(y)))
    return pts


def _decompress_stream(body: bytes, dict_bytes: bytes) -> str | None:
    if _PDF_IMAGE_SUBTYPE_RE.search(dict_bytes):
        return None
    candidate = body
    if b"/FlateDecode" in dict_bytes or b"/Fl" in dict_bytes:
        try:
            candidate = zlib.decompressobj().decompress(body, MAX_PDF_DECOMPRESSED_BYTES)
        except zlib.error:
            try:
                candidate = zlib.decompressobj(-zlib.MAX_WBITS).decompress(body, MAX_PDF_DECOMPRESSED_BYTES)
            except zlib.error:
                return None
    else:
        if b"\x00" in body[:512]:
            return None
        candidate = body[:MAX_PDF_DECOMPRESSED_BYTES]
    try:
        return candidate.decode("latin-1", errors="ignore")
    except Exception:
        return None


def _tokenize_pdf_stream(content: str) -> list[tuple[str, Any]]:
    """Tokenize a PDF content stream into ('num', float) and ('op', str) tokens."""
    tokens: list[tuple[str, Any]] = []
    n = len(content)
    i = 0
    while i < n:
        ch = content[i]
        if ch in " \t\r\n\f\x00":
            i += 1
            continue
        if ch == "%":
            nl = content.find("\n", i)
            cr = content.find("\r", i)
            ends = [idx for idx in (nl, cr) if idx != -1]
            i = (min(ends) + 1) if ends else n
            continue
        if ch == "(":
            depth = 1
            i += 1
            while i < n and depth > 0:
                c = content[i]
                if c == "\\":
                    i += 2
                    continue
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                i += 1
            tokens.append(("str", ""))
            continue
        if ch == "<":
            if i + 1 < n and content[i + 1] == "<":
                end_dict = content.find(">>", i + 2)
                i = (end_dict + 2) if end_dict != -1 else n
            else:
                end_hex = content.find(">", i + 1)
                i = (end_hex + 1) if end_hex != -1 else n
            tokens.append(("str", ""))
            continue
        if ch in "[]":
            tokens.append(("delim", ch))
            i += 1
            continue
        if ch == "/":
            j = i + 1
            while j < n and content[j] not in " \t\r\n\f\x00()<>[]{}/%":
                j += 1
            tokens.append(("name", content[i:j]))
            i = j
            continue

        # Number or operator
        j = i
        while j < n and content[j] not in " \t\r\n\f\x00()<>[]{}/%":
            j += 1
        word = content[i:j]
        i = j
        if word:
            try:
                val = float(word)
                if math.isfinite(val):
                    tokens.append(("num", val))
                    continue
            except ValueError:
                pass
            tokens.append(("op", word))
    return tokens


def _dedup_points(pts: list[Point2D], closed: bool) -> list[Point2D]:
    if not pts:
        return []
    cleaned: list[Point2D] = [pts[0]]
    for pt in pts[1:]:
        if math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(pt)
    if closed and len(cleaned) >= 2:
        if math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-9:
            cleaned.pop()
    return cleaned


def _parse_stream_paths(
    content: str,
    *,
    unit_scale_m: float,
) -> tuple[list[tuple[list[Point2D], bool]], int]:
    tokens = _tokenize_pdf_stream(content)
    operands: list[Any] = []
    ctm: CtmMatrix = _IDENTITY_CTM
    ctm_stack: list[CtmMatrix] = []

    emitted: list[tuple[list[Point2D], bool]] = []
    subpaths: list[tuple[list[Point2D], bool]] = []
    cur_pts: list[Point2D] = []
    cur_closed = False
    cur_pt: Point2D | None = None
    start_pt: Point2D | None = None
    is_clip = False
    in_array = False
    vector_op_count = 0

    def _flush_cur() -> None:
        nonlocal cur_pts, cur_closed
        if len(cur_pts) >= 2:
            subpaths.append((cur_pts, cur_closed))
        cur_pts = []
        cur_closed = False

    def _emit_subpaths() -> None:
        nonlocal subpaths, is_clip
        _flush_cur()
        if not is_clip:
            emitted.extend(subpaths)
        subpaths = []
        is_clip = False

    def _pop_nums(count: int) -> list[float] | None:
        if len(operands) < count:
            operands.clear()
            return None
        slice_vals = operands[-count:]
        del operands[-count:]
        if not all(isinstance(v, (int, float)) for v in slice_vals):
            return None
        return [float(v) for v in slice_vals]

    for kind, val in tokens:
        if kind == "delim":
            if val == "[":
                in_array = True
            elif val == "]":
                in_array = False
                operands.append("[]")
            continue
        if in_array:
            continue
        if kind in ("num", "str", "name"):
            operands.append(val)
            continue

        op = str(val)
        if op == "q":
            if len(ctm_stack) < _MAX_CTM_STACK:
                ctm_stack.append(ctm)
            operands.clear()
        elif op == "Q":
            if ctm_stack:
                ctm = ctm_stack.pop()
            operands.clear()
        elif op == "cm":
            nums = _pop_nums(6)
            if nums is not None:
                m_local: CtmMatrix = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
                if all(math.isfinite(x) for x in m_local):
                    ctm = _mul_ctm(m_local, ctm)
            operands.clear()
        elif op == "m":
            nums = _pop_nums(2)
            if nums is not None:
                _flush_cur()
                pt = _apply_ctm(ctm, nums[0], nums[1], unit_scale_m)
                cur_pts = [pt]
                cur_closed = False
                cur_pt = pt
                start_pt = pt
                vector_op_count += 1
            operands.clear()
        elif op == "l":
            nums = _pop_nums(2)
            if nums is not None and cur_pt is not None:
                pt = _apply_ctm(ctm, nums[0], nums[1], unit_scale_m)
                cur_pts.append(pt)
                cur_pt = pt
                vector_op_count += 1
            operands.clear()
        elif op == "c":
            nums = _pop_nums(6)
            if nums is not None and cur_pt is not None:
                p1 = _apply_ctm(ctm, nums[0], nums[1], unit_scale_m)
                p2 = _apply_ctm(ctm, nums[2], nums[3], unit_scale_m)
                p3 = _apply_ctm(ctm, nums[4], nums[5], unit_scale_m)
                cur_pts.extend(_sample_cubic_bezier(cur_pt, p1, p2, p3))
                cur_pt = p3
                vector_op_count += 1
            operands.clear()
        elif op == "v":
            nums = _pop_nums(4)
            if nums is not None and cur_pt is not None:
                p2 = _apply_ctm(ctm, nums[0], nums[1], unit_scale_m)
                p3 = _apply_ctm(ctm, nums[2], nums[3], unit_scale_m)
                cur_pts.extend(_sample_cubic_bezier(cur_pt, cur_pt, p2, p3))
                cur_pt = p3
                vector_op_count += 1
            operands.clear()
        elif op == "y":
            nums = _pop_nums(4)
            if nums is not None and cur_pt is not None:
                p1 = _apply_ctm(ctm, nums[0], nums[1], unit_scale_m)
                p3 = _apply_ctm(ctm, nums[2], nums[3], unit_scale_m)
                cur_pts.extend(_sample_cubic_bezier(cur_pt, p1, p3, p3))
                cur_pt = p3
                vector_op_count += 1
            operands.clear()
        elif op == "h":
            cur_closed = True
            if start_pt is not None:
                cur_pt = start_pt
            vector_op_count += 1
            operands.clear()
        elif op == "re":
            nums = _pop_nums(4)
            if nums is not None:
                _flush_cur()
                x, y, w, h = nums
                p0 = _apply_ctm(ctm, x, y, unit_scale_m)
                p1 = _apply_ctm(ctm, x + w, y, unit_scale_m)
                p2 = _apply_ctm(ctm, x + w, y + h, unit_scale_m)
                p3 = _apply_ctm(ctm, x, y + h, unit_scale_m)
                subpaths.append(([p0, p1, p2, p3], True))
                cur_pt = p0
                start_pt = p0
                vector_op_count += 1
            operands.clear()
        elif op in ("W", "W*"):
            is_clip = True
            operands.clear()
        elif op in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*"):
            if op in ("s", "b", "b*") and cur_pts:
                cur_closed = True
            _emit_subpaths()
            vector_op_count += 1
            operands.clear()
        elif op == "n":
            subpaths = []
            cur_pts = []
            cur_closed = False
            is_clip = False
            operands.clear()
        else:
            operands.clear()

    # Flush trailing unpainted synthetic path if stream ended mid-path
    if cur_pts or subpaths:
        _emit_subpaths()

    return emitted, vector_op_count


def extract_pdf_vector_underlay(
    raw_bytes: bytes,
    *,
    layer: str = "A-XREF",
    sheet_id: str | None = None,
    unit_scale_m: float = PDF_PT_TO_M,
    source_tag: str = "pdf",
) -> dict[str, Any]:
    """Extract normalized Line2D / Polyline2D vector paths and bbox from a PDF using pure stdlib."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise ValueError("PDF payload must be bytes.")
    data = bytes(raw_bytes)
    head = data[:64].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not head.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF header: expected %PDF- signature.")

    media_box: tuple[float, float, float, float] | None = None
    mb_match = _PDF_MEDIABOX_RE.search(data)
    if mb_match:
        try:
            vals = tuple(float(mb_match.group(i)) * unit_scale_m for i in range(1, 5))
            if all(math.isfinite(v) for v in vals):
                media_box = (vals[0], vals[1], vals[2], vals[3])
        except Exception:
            media_box = None

    page_count = max(1, len(_PDF_PAGE_RE.findall(data)))
    all_raw_paths: list[tuple[list[Point2D], bool]] = []
    total_vector_ops = 0
    stream_count = 0

    for match in _PDF_STREAM_RE.finditer(data):
        stream_count += 1
        dict_bytes = match.group("dict") or b""
        body = match.group("body") or b""
        content = _decompress_stream(body, dict_bytes)
        if not content:
            continue
        paths, vec_ops = _parse_stream_paths(content, unit_scale_m=unit_scale_m)
        all_raw_paths.extend(paths)
        total_vector_ops += vec_ops

    entities: list[Line2D | Polyline2D] = []
    xs: list[float] = []
    ys: list[float] = []

    for idx, (raw_pts, closed) in enumerate(all_raw_paths):
        pts = _dedup_points(raw_pts, closed)
        if len(pts) < 2:
            continue
        if len(pts) == 2 and not closed:
            seg_len = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
            if seg_len <= LINEAR_TOL_M:
                continue
            eid = make_stable_id("pdf_ln", f"{source_tag}:{idx}:{pts[0]}:{pts[1]}")
            ent: Line2D | Polyline2D = Line2D(
                entity_id=eid,
                layer=layer,
                sheet_id=sheet_id,
                start=pts[0],
                end=pts[1],
            )
        else:
            total_len = sum(
                math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                for i in range(len(pts) - 1)
            )
            if total_len <= LINEAR_TOL_M:
                continue
            eid = make_stable_id("pdf_pl", f"{source_tag}:{idx}:{len(pts)}:{pts[0]}")
            ent = Polyline2D(
                entity_id=eid,
                layer=layer,
                sheet_id=sheet_id,
                vertices=[PolyVertex2D(x=p[0], y=p[1], bulge=0.0) for p in pts],
                closed=closed,
            )
        entities.append(ent)
        for p in pts:
            xs.append(p[0])
            ys.append(p[1])

    bbox = (min(xs), min(ys), max(xs), max(ys)) if xs and ys else (0.0, 0.0, 0.0, 0.0)
    return {
        "entities": entities,
        "bbox": bbox,
        "path_count": len(entities),
        "vector_op_count": total_vector_ops,
        "stream_count": stream_count,
        "page_count": page_count,
        "media_box": media_box,
        "unit_scale_m": unit_scale_m,
        "is_vector": bool(entities) or total_vector_ops >= 4,
    }
