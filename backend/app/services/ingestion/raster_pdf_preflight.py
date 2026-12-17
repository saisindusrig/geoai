"""Raster image & pure-Python/zlib PDF preflight analyzer.

Performs EXIF orientation normalization, Laplacian blur detection, dynamic-range
contrast check + CLAHE-style stretch, projection-profile deskew estimation, and
dependency-free PDF vector-vs-scanned stream classification.
"""

from __future__ import annotations

import io
import math
import re
import zlib
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from scipy import ndimage

from .store import ConfidenceLevelLiteral, IngestedAttachmentSummary

BLUR_VARIANCE_THRESHOLD = 60.0
LOW_CONTRAST_RANGE_THRESHOLD = 40.0
LOW_CONTRAST_STD_THRESHOLD = 16.0
MAX_PDF_DECOMPRESSED_BYTES = 8 * 1024 * 1024

_PDF_STREAM_RE = re.compile(
    rb"(<<(?P<dict>.*?)>>\s*)?stream\r?\n(?P<body>.*?)\r?\n?endstream",
    re.DOTALL,
)
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")
_PDF_PAGES_COUNT_RE = re.compile(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)")
_PDF_IMAGE_SUBTYPE_RE = re.compile(rb"/Subtype\s*/Image\b")
_PDF_VECTOR_OP_RE = re.compile(r"(?:^|[\s\[\]])(-?\d+(?:\.\d+)?\s+){1,6}(m|l|c|v|y|re)\b|(?:^|\s)(S|s|f|F|B|b)(?:\s|$)")
_PDF_TEXT_OP_RE = re.compile(r"(?:^|\s)(BT|ET|Tj|TJ|Tf|Td|TD|Tm)(?:\s|$)")
_PDF_PAREN_STR_RE = re.compile(r"\(([^()\\]{2,160}(?:\\.[^()\\]*)*)\)\s*Tj")
_PDF_TJ_ARRAY_RE = re.compile(r"\[(.*?)\]\s*TJ", re.DOTALL)
_PDF_ARRAY_STR_RE = re.compile(r"\(([^()\\]{1,120}(?:\\.[^()\\]*)*)\)")


def _estimate_deskew_deg(gray: np.ndarray) -> float:
    """Estimate document skew in [-15, +15] degrees using projection-profile variance."""
    h, w = gray.shape
    if h < 16 or w < 16:
        return 0.0
    max_dim = max(h, w)
    if max_dim > 256:
        scale = 256.0 / float(max_dim)
        nh = max(16, int(round(h * scale)))
        nw = max(16, int(round(w * scale)))
        small = np.array(
            Image.fromarray(np.clip(gray, 0, 255).astype(np.uint8)).resize((nw, nh), Image.Resampling.BILINEAR),
            dtype=np.float64,
        )
    else:
        small = gray

    gx = ndimage.sobel(small, axis=1, mode="nearest")
    gy = ndimage.sobel(small, axis=0, mode="nearest")
    edges = np.hypot(gx, gy)
    if float(np.max(edges)) <= 1e-3:
        return 0.0
    thresh = float(np.percentile(edges, 85))
    mask = np.where(edges > max(thresh, 1.0), edges, 0.0)
    if float(np.sum(mask)) <= 1e-3:
        return 0.0

    best_angle = 0.0
    best_score = -1.0
    for angle in np.arange(-15.0, 15.5, 1.0):
        rot = ndimage.rotate(mask, float(angle), reshape=False, order=1, mode="constant", cval=0.0)
        score = float(np.var(rot.sum(axis=1)) + np.var(rot.sum(axis=0)))
        if score > best_score:
            best_score = score
            best_angle = float(angle)

    for angle in np.arange(best_angle - 1.0, best_angle + 1.05, 0.25):
        if angle < -15.0 or angle > 15.0:
            continue
        rot = ndimage.rotate(mask, float(angle), reshape=False, order=1, mode="constant", cval=0.0)
        score = float(np.var(rot.sum(axis=1)) + np.var(rot.sum(axis=0)))
        if score > best_score:
            best_score = score
            best_angle = float(angle)

    return round(float(best_angle), 2)


def _clahe_contrast_stretch(gray: np.ndarray, grid_size: int = 4) -> tuple[np.ndarray, float]:
    """Apply bounded CLAHE-style tile histogram stretch + global p2..p98 normalization."""
    p2, p98 = np.percentile(gray, [2, 98])
    if p98 - p2 < 1e-3:
        return gray.copy(), 0.0

    h, w = gray.shape
    stretched = np.clip((gray - p2) * (255.0 / (p98 - p2)), 0.0, 255.0)
    if h >= 32 and w >= 32:
        tile_h = max(8, h // grid_size)
        tile_w = max(8, w // grid_size)
        out = stretched.copy()
        for r0 in range(0, h, tile_h):
            for c0 in range(0, w, tile_w):
                r1 = min(h, r0 + tile_h)
                c1 = min(w, c0 + tile_w)
                tile = stretched[r0:r1, c0:c1]
                lo, hi = np.percentile(tile, [2, 98])
                if hi - lo >= 24.0:
                    local = np.clip((tile - lo) * (255.0 / (hi - lo)), 0.0, 255.0)
                    out[r0:r1, c0:c1] = 0.65 * stretched[r0:r1, c0:c1] + 0.35 * local
        stretched = out

    p5_after, p95_after = np.percentile(stretched, [5, 95])
    return stretched, round(float(p95_after - p5_after), 2)


def analyze_raster_quality(img: Image.Image) -> dict[str, Any]:
    """Run EXIF transpose, Laplacian blur variance, contrast stretch, and deskew analysis."""
    exif = img.getexif()
    raw_orientation = int(exif.get(274, 1)) if exif else 1
    transposed = ImageOps.exif_transpose(img)
    orientation_applied = raw_orientation != 1

    dpi_raw = transposed.info.get("dpi")
    dpi_xy: list[float] | None = None
    if isinstance(dpi_raw, (tuple, list)) and len(dpi_raw) >= 2:
        try:
            dx, dy = float(dpi_raw[0]), float(dpi_raw[1])
            if math.isfinite(dx) and math.isfinite(dy) and dx > 0 and dy > 0:
                dpi_xy = [round(dx, 2), round(dy, 2)]
        except (TypeError, ValueError):
            dpi_xy = None

    width, height = transposed.size
    gray = np.asarray(transposed.convert("L"), dtype=np.float64)

    lap = ndimage.laplace(gray)
    blur_variance = float(np.var(lap))
    if not math.isfinite(blur_variance):
        blur_variance = 0.0

    p5, p95 = np.percentile(gray, [5, 95])
    dynamic_range = float(p95 - p5)
    contrast_std = float(np.std(gray))
    low_contrast = bool(dynamic_range < LOW_CONTRAST_RANGE_THRESHOLD or contrast_std < LOW_CONTRAST_STD_THRESHOLD)
    is_blurry = bool(blur_variance < BLUR_VARIANCE_THRESHOLD)

    deskew_deg = _estimate_deskew_deg(gray)
    _, dynamic_range_after = _clahe_contrast_stretch(gray)

    return {
        "width_px": int(width),
        "height_px": int(height),
        "exif_orientation": raw_orientation,
        "orientation_applied": orientation_applied,
        "dpi": dpi_xy,
        "blur_variance": round(blur_variance, 2),
        "blur_threshold": BLUR_VARIANCE_THRESHOLD,
        "is_blurry": is_blurry,
        "dynamic_range": round(dynamic_range, 2),
        "dynamic_range_after_stretch": dynamic_range_after,
        "contrast_std": round(contrast_std, 2),
        "low_contrast": low_contrast,
        "contrast_stretched": True,
        "deskew_deg": deskew_deg,
        "deskew_recommended": abs(deskew_deg) >= 0.75,
    }


def ingest_raster(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
    detected_format: str,
) -> IngestedAttachmentSummary:
    """Preflight a PNG/JPEG/WEBP drawing or photograph."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            quality = analyze_raster_quality(img)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=detected_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason=f"Image could not be decoded safely: {str(exc)[:180]}",
            preflight_quality={},
            extracted_facts={},
            confidence_summary={
                "image_clarity": "MISSING_ASSUMED",
                "dimensions": "MISSING_ASSUMED",
            },
            provenance_tag="IMAGE_ESTIMATED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["Uploaded image file is corrupt or unreadable; please upload a clean PNG, JPEG, or WEBP."],
        )

    clarification_reasons: list[str] = []
    if quality["is_blurry"]:
        clarification_reasons.append(
            f"Image sharpness is low (Laplacian blur variance {quality['blur_variance']} < {BLUR_VARIANCE_THRESHOLD}); "
            "confirm key spans/heights or upload a sharper image."
        )
    if quality["low_contrast"]:
        clarification_reasons.append(
            f"Image contrast is low (dynamic range {quality['dynamic_range']}); dimension callouts may be faint or unreadable."
        )
    if min(quality["width_px"], quality["height_px"]) < 64:
        clarification_reasons.append(
            f"Image resolution ({quality['width_px']}x{quality['height_px']} px) is too small to read structural details."
        )

    confidence_summary: dict[str, ConfidenceLevelLiteral] = {
        "image_clarity": "ESTIMATED_LOW_CONF" if (quality["is_blurry"] or quality["low_contrast"]) else "MEASURED_HIGH_CONF",
        "dimensions": "MISSING_ASSUMED" if quality["is_blurry"] else "ESTIMATED_LOW_CONF",
        "scale_calibration": "MISSING_ASSUMED",
    }

    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format=detected_format,  # type: ignore[arg-type]
        quarantined=False,
        quarantine_reason=None,
        preflight_quality=quality,
        extracted_facts={
            "width_px": quality["width_px"],
            "height_px": quality["height_px"],
            "dpi": quality["dpi"],
            "aspect_ratio": round(quality["width_px"] / max(1, quality["height_px"]), 4),
            "deskew_deg": quality["deskew_deg"],
            "note": "Raster image geometry and dimensions require visual/user confirmation before structural verification.",
        },
        confidence_summary=confidence_summary,
        provenance_tag="IMAGE_ESTIMATED",
        readiness_cap="PRELIMINARY",
        requires_clarification=bool(clarification_reasons),
        clarification_reasons=clarification_reasons,
    )


def _decompress_pdf_stream(body: bytes, dict_bytes: bytes) -> str | None:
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
        # Uncompressed stream: skip obvious binary streams
        if b"\x00" in body[:512]:
            return None
        candidate = body[:MAX_PDF_DECOMPRESSED_BYTES]
    try:
        return candidate.decode("latin-1", errors="ignore")
    except Exception:
        return None


def _extract_pdf_text_snippets(content: str, limit: int = 30) -> list[str]:
    snippets: list[str] = []
    for match in _PDF_PAREN_STR_RE.finditer(content):
        txt = re.sub(r"\\([()\\])", r"\1", match.group(1)).strip()
        if txt and any(ch.isalnum() for ch in txt):
            snippets.append(txt[:160])
            if len(snippets) >= limit:
                return snippets
    for arr_match in _PDF_TJ_ARRAY_RE.finditer(content):
        parts = [
            re.sub(r"\\([()\\])", r"\1", m.group(1))
            for m in _PDF_ARRAY_STR_RE.finditer(arr_match.group(1))
        ]
        joined = "".join(parts).strip()
        if joined and any(ch.isalnum() for ch in joined):
            snippets.append(joined[:160])
            if len(snippets) >= limit:
                return snippets
    return snippets


def ingest_pdf(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
) -> IngestedAttachmentSummary:
    """Classify a PDF as `pdf_vector` or `pdf_scanned` using pure Python + zlib."""
    page_hits = len(_PDF_PAGE_RE.findall(raw_bytes))
    if page_hits == 0:
        count_match = _PDF_PAGES_COUNT_RE.search(raw_bytes)
        if count_match:
            page_hits = int(count_match.group(1))

    image_count = len(_PDF_IMAGE_SUBTYPE_RE.findall(raw_bytes))
    vector_op_count = 0
    text_op_count = 0
    text_snippets: list[str] = []
    stream_count = 0
    embedded_raster_quality: dict[str, Any] | None = None

    for match in _PDF_STREAM_RE.finditer(raw_bytes):
        stream_count += 1
        dict_bytes = match.group("dict") or b""
        body = match.group("body") or b""
        if _PDF_IMAGE_SUBTYPE_RE.search(dict_bytes):
            if embedded_raster_quality is None and body.lstrip().startswith(b"\xff\xd8\xff"):
                try:
                    with Image.open(io.BytesIO(body.lstrip())) as img:
                        img.load()
                        embedded_raster_quality = analyze_raster_quality(img)
                except Exception:
                    embedded_raster_quality = None
            continue
        decoded = _decompress_pdf_stream(body, dict_bytes)
        if not decoded:
            continue
        vector_op_count += len(_PDF_VECTOR_OP_RE.findall(decoded))
        text_op_count += len(_PDF_TEXT_OP_RE.findall(decoded))
        if len(text_snippets) < 30:
            text_snippets.extend(_extract_pdf_text_snippets(decoded, limit=30 - len(text_snippets)))

    if page_hits == 0 and stream_count == 0 and image_count == 0:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="pdf_scanned",
            quarantined=True,
            quarantine_reason="PDF contains no readable page objects, vector streams, or raster images.",
            preflight_quality={"page_count": 0, "stream_count": 0},
            extracted_facts={},
            confidence_summary={"pdf_structure": "MISSING_ASSUMED"},
            provenance_tag="IMAGE_ESTIMATED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["Uploaded PDF appears empty or corrupt; please export a fresh vector PDF or DXF."],
        )

    page_count = max(1, page_hits) if (stream_count > 0 or image_count > 0 or page_hits > 0) else 0
    total_text_chars = sum(len(s) for s in text_snippets)
    is_vector = (vector_op_count >= 4) or (text_op_count >= 2 and total_text_chars >= 12)
    if image_count >= 1 and vector_op_count < 4 and total_text_chars < 20:
        is_vector = False

    preflight: dict[str, Any] = {
        "page_count": page_count,
        "stream_count": stream_count,
        "vector_op_count": vector_op_count,
        "text_op_count": text_op_count,
        "image_count": image_count,
    }
    if embedded_raster_quality is not None:
        preflight.update(
            {
                "blur_variance": embedded_raster_quality["blur_variance"],
                "is_blurry": embedded_raster_quality["is_blurry"],
                "dynamic_range": embedded_raster_quality["dynamic_range"],
                "deskew_deg": embedded_raster_quality["deskew_deg"],
            }
        )

    if is_vector:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="pdf_vector",
            quarantined=False,
            quarantine_reason=None,
            preflight_quality=preflight,
            extracted_facts={
                "page_count": page_count,
                "vector_op_count": vector_op_count,
                "text_op_count": text_op_count,
                "image_count": image_count,
                "text_snippets": text_snippets[:25],
            },
            confidence_summary={
                "vector_geometry": "MEASURED_HIGH_CONF" if vector_op_count >= 4 else "ESTIMATED_LOW_CONF",
                "text_annotations": "MEASURED_HIGH_CONF" if text_snippets else "MISSING_ASSUMED",
                "scale_calibration": "ESTIMATED_LOW_CONF",
            },
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=False,
            clarification_reasons=[],
        )

    reasons = [
        "PDF appears to be a scanned raster drawing without selectable CAD vectors; please confirm drawing scale and key dimensions."
    ]
    if embedded_raster_quality and embedded_raster_quality.get("is_blurry"):
        reasons.append(
            f"Embedded scanned image sharpness is low (blur variance {embedded_raster_quality['blur_variance']} < {BLUR_VARIANCE_THRESHOLD})."
        )
    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format="pdf_scanned",
        quarantined=False,
        quarantine_reason=None,
        preflight_quality=preflight,
        extracted_facts={
            "page_count": page_count,
            "vector_op_count": vector_op_count,
            "text_op_count": text_op_count,
            "image_count": image_count,
            "text_snippets": text_snippets[:15],
        },
        confidence_summary={
            "scanned_raster": "ESTIMATED_LOW_CONF",
            "dimensions": "MISSING_ASSUMED",
            "scale_calibration": "MISSING_ASSUMED",
        },
        provenance_tag="IMAGE_ESTIMATED",
        readiness_cap="PRELIMINARY",
        requires_clarification=True,
        clarification_reasons=reasons,
    )
