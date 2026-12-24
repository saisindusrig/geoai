"""Unified Multi-Format Ingestion Gateway with magic-byte firewall & SHA-256 provenance."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import struct
from pathlib import Path
from typing import Any
from uuid import uuid4

from .bim_cad_3d_ingestor import ingest_ifc, ingest_step
from .cad_2d_ingestor import ingest_dxf, ingest_dwg
from .mesh_3d_ingestor import ingest_mesh_3d
from .raster_pdf_preflight import ingest_pdf, ingest_raster_with_sidecar
from .store import (
    MAX_ATTACHMENT_BYTES,
    AttachmentRejectedError,
    IngestedAttachmentSummary,
    save_attachment,
)

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".pdf",
        ".dxf",
        ".dwg",
        ".ifc",
        ".step",
        ".stp",
        ".glb",
        ".gltf",
        ".obj",
        ".stl",
        ".geojson",
        ".json",
        ".csv",
        ".txt",
    }
)

_DWG_MAGIC_VERSIONS: frozenset[bytes] = frozenset(
    {b"AC1012", b"AC1014", b"AC1015", b"AC1018", b"AC1021", b"AC1024", b"AC1027", b"AC1032"}
)
_BINARY_SPOOF_PREFIXES: tuple[bytes, ...] = (
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"%PDF-",
    b"glTF",
    b"PK\x03\x04",
    b"MZ",
    b"\x7fELF",
    b"RIFF",
)
_OBJ_LINE_RE = re.compile(r"^\s*(?:v|vt|vn|vp|f|l|p|o|g|s|mtllib|usemtl|#)\b", re.MULTILINE)
_GEOJSON_TYPES: frozenset[str] = frozenset(
    {
        "FeatureCollection",
        "Feature",
        "Point",
        "LineString",
        "Polygon",
        "MultiPoint",
        "MultiLineString",
        "MultiPolygon",
        "GeometryCollection",
    }
)


def _sanitize_filename(filename: str) -> str:
    base = Path((filename or "attachment").replace("\\", "/")).name.strip()
    if not base:
        return "attachment"
    return base[:255]


def _reject_magic(ext: str, reason: str) -> AttachmentRejectedError:
    return AttachmentRejectedError(
        f"Magic-byte firewall rejected '{ext}' attachment: {reason}",
        code="MAGIC_BYTE_MISMATCH",
        status_code=422,
    )


def _assert_text_safe(ext: str, raw_bytes: bytes) -> str:
    if b"\x00" in raw_bytes[:16384]:
        raise _reject_magic(ext, "contains binary NUL bytes incompatible with text format")
    for prefix in _BINARY_SPOOF_PREFIXES:
        if raw_bytes.lstrip().startswith(prefix):
            raise _reject_magic(ext, "binary header does not match text extension")
    if ext == ".dxf":
        try:
            return raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                return raw_bytes.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise _reject_magic(ext, "DXF file is not valid UTF-8 or cp1252 text") from exc
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _reject_magic(ext, "file is not valid UTF-8 text") from exc


def _verify_magic_and_header(ext: str, raw_bytes: bytes) -> None:
    if ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise _reject_magic(ext, "missing PNG signature (\\x89PNG)")
        return
    if ext in (".jpg", ".jpeg"):
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise _reject_magic(ext, "missing JPEG SOI signature (\\xff\\xd8\\xff)")
        return
    if ext == ".webp":
        if len(raw_bytes) < 12 or raw_bytes[:4] != b"RIFF" or raw_bytes[8:12] != b"WEBP":
            raise _reject_magic(ext, "missing RIFF....WEBP signature")
        return
    if ext == ".pdf":
        head = raw_bytes[:64].lstrip(b"\xef\xbb\xbf \t\r\n")
        if not head.startswith(b"%PDF-"):
            raise _reject_magic(ext, "missing %PDF- header")
        return
    if ext == ".glb":
        if len(raw_bytes) < 12 or raw_bytes[:4] != b"glTF":
            raise _reject_magic(ext, "missing binary glTF magic header")
        return
    if ext == ".gltf":
        text = _assert_text_safe(ext, raw_bytes)
        try:
            doc = json.loads(text)
        except Exception as exc:
            raise _reject_magic(ext, "invalid JSON payload for .gltf") from exc
        if not isinstance(doc, dict) or "asset" not in doc:
            raise _reject_magic(ext, "missing required glTF 'asset' object")
        return
    if ext == ".obj":
        text = _assert_text_safe(ext, raw_bytes)
        if not _OBJ_LINE_RE.search(text[:16384]):
            raise _reject_magic(ext, "missing Wavefront OBJ geometry records")
        return
    if ext == ".stl":
        is_binary_stl = False
        if len(raw_bytes) >= 84 and not raw_bytes.lstrip().startswith(_BINARY_SPOOF_PREFIXES):
            tri_count = struct.unpack("<I", raw_bytes[80:84])[0]
            if 84 + tri_count * 50 == len(raw_bytes):
                is_binary_stl = True
        if not is_binary_stl:
            text = _assert_text_safe(ext, raw_bytes)
            stripped = text.lstrip()
            if not (stripped.lower().startswith("solid") and ("facet" in stripped.lower() or "endsolid" in stripped.lower())):
                raise _reject_magic(ext, "neither valid binary STL byte length nor ASCII STL 'solid'/'facet' header")
        return
    if ext == ".ifc":
        text = _assert_text_safe(ext, raw_bytes)
        head = text[:8192]
        if "ISO-10303-21;" not in head or "IFC" not in head.upper():
            raise _reject_magic(ext, "missing ISO-10303-21; and IFC schema header")
        return
    if ext in (".step", ".stp"):
        text = _assert_text_safe(ext, raw_bytes)
        if "ISO-10303-21;" not in text[:8192]:
            raise _reject_magic(ext, "missing ISO-10303-21; STEP header")
        return
    if ext == ".dxf":
        if raw_bytes.startswith(b"AutoCAD Binary DXF"):
            return
        text = _assert_text_safe(ext, raw_bytes)
        head = text[:16384]
        if "SECTION" not in head and "AC10" not in head:
            raise _reject_magic(ext, "missing DXF SECTION/AC10 header markers")
        return
    if ext == ".dwg":
        if len(raw_bytes) < 6 or raw_bytes[:6] not in _DWG_MAGIC_VERSIONS:
            raise _reject_magic(ext, "missing DWG version header (AC1012..AC1032)")
        return
    if ext == ".geojson":
        text = _assert_text_safe(ext, raw_bytes)
        try:
            doc = json.loads(text)
        except Exception as exc:
            raise _reject_magic(ext, "invalid JSON payload for .geojson") from exc
        if not isinstance(doc, dict) or doc.get("type") not in _GEOJSON_TYPES:
            raise _reject_magic(ext, "missing valid GeoJSON 'type'")
        return
    if ext == ".json":
        text = _assert_text_safe(ext, raw_bytes)
        try:
            json.loads(text)
        except Exception as exc:
            raise _reject_magic(ext, "invalid JSON syntax") from exc
        return
    if ext in (".csv", ".txt"):
        _assert_text_safe(ext, raw_bytes)
        return


def _ingest_structured_text(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
    ext: str,
) -> IngestedAttachmentSummary:
    text = raw_bytes.decode("utf-8")
    if ext == ".geojson":
        data = json.loads(text)
        features = data.get("features") if isinstance(data.get("features"), list) else []
        geom_types = sorted(
            {
                str((ft.get("geometry") or {}).get("type"))
                for ft in features
                if isinstance(ft, dict) and isinstance(ft.get("geometry"), dict) and (ft.get("geometry") or {}).get("type")
            }
        )
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="geojson",
            quarantined=False,
            preflight_quality={"valid_json": True},
            extracted_facts={
                "geojson_type": data.get("type"),
                "feature_count": len(features) if data.get("type") == "FeatureCollection" else 1,
                "geometry_types": geom_types,
                "excerpt": text[:4000],
            },
            confidence_summary={"geojson_features": "MEASURED_HIGH_CONF"},
            provenance_tag="USER",
            readiness_cap=None,
        )
    if ext == ".json":
        data = json.loads(text)
        facts: dict[str, Any] = {
            "top_level_type": type(data).__name__,
            "excerpt": text[:4000],
        }
        if isinstance(data, dict):
            facts["keys"] = [str(k) for k in list(data.keys())[:40]]
        elif isinstance(data, list):
            facts["item_count"] = len(data)
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="json",
            quarantined=False,
            preflight_quality={"valid_json": True},
            extracted_facts=facts,
            confidence_summary={"json_structure": "MEASURED_HIGH_CONF"},
            provenance_tag="USER",
            readiness_cap=None,
        )
    if ext == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        headers = rows[0][:40] if rows else []
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="csv",
            quarantined=False,
            preflight_quality={"valid_utf8": True},
            extracted_facts={
                "row_count": len(rows),
                "column_count": len(headers),
                "headers": headers,
                "excerpt": text[:4000],
            },
            confidence_summary={"tabular_rows": "MEASURED_HIGH_CONF"},
            provenance_tag="USER",
            readiness_cap=None,
        )
    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format="txt",
        quarantined=False,
        preflight_quality={"valid_utf8": True},
        extracted_facts={
            "line_count": text.count("\n") + 1,
            "char_count": len(text),
            "excerpt": text[:4000],
        },
        confidence_summary={"text_content": "MEASURED_HIGH_CONF"},
        provenance_tag="USER",
        readiness_cap=None,
    )


def ingest_attachment(
    raw_bytes: bytes,
    *,
    filename: str,
    user_id: int,
    project_id: int | None = None,
) -> IngestedAttachmentSummary:
    """Validate, inspect, classify, and durably store an uploaded assistant attachment."""
    safe_name = _sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise AttachmentRejectedError(
            f"Unsupported file type '{ext or 'none'}'. Supported formats: PNG, JPEG, WEBP, PDF, DXF, DWG, IFC, STEP, GLB, GLTF, OBJ, STL, GeoJSON, JSON, CSV, TXT.",
            code="UNSUPPORTED_FILE_TYPE",
            status_code=422,
        )

    if not raw_bytes:
        raise AttachmentRejectedError(
            "Uploaded attachment is empty (0 bytes).",
            code="EMPTY_ATTACHMENT",
            status_code=422,
        )

    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise AttachmentRejectedError(
            f"Attachment exceeds maximum allowed size of {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB.",
            code="ATTACHMENT_TOO_LARGE",
            status_code=413,
        )

    _verify_magic_and_header(ext, raw_bytes)

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    attachment_id = str(uuid4())
    sidecars: dict[str, bytes] | None = None

    if ext == ".png":
        summary, sidecar_bytes = ingest_raster_with_sidecar(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
            detected_format="png",
        )
        if sidecar_bytes and not summary.quarantined:
            norm_rel = summary.preflight_quality.get("normalized_relpath")
            if isinstance(norm_rel, str) and norm_rel:
                sidecars = {norm_rel: sidecar_bytes}
    elif ext in (".jpg", ".jpeg"):
        summary, sidecar_bytes = ingest_raster_with_sidecar(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
            detected_format="jpeg",
        )
        if sidecar_bytes and not summary.quarantined:
            norm_rel = summary.preflight_quality.get("normalized_relpath")
            if isinstance(norm_rel, str) and norm_rel:
                sidecars = {norm_rel: sidecar_bytes}
    elif ext == ".webp":
        summary, sidecar_bytes = ingest_raster_with_sidecar(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
            detected_format="webp",
        )
        if sidecar_bytes and not summary.quarantined:
            norm_rel = summary.preflight_quality.get("normalized_relpath")
            if isinstance(norm_rel, str) and norm_rel:
                sidecars = {norm_rel: sidecar_bytes}
    elif ext == ".pdf":
        summary = ingest_pdf(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
        )
    elif ext == ".dxf":
        summary = ingest_dxf(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
        )
    elif ext == ".dwg":
        summary = ingest_dwg(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
        )
    elif ext == ".ifc":
        summary = ingest_ifc(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
        )
    elif ext in (".step", ".stp"):
        summary = ingest_step(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
        )
    elif ext in (".glb", ".gltf", ".obj", ".stl"):
        summary = ingest_mesh_3d(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
            detected_format=ext.lstrip("."),
        )
    else:
        summary = _ingest_structured_text(
            raw_bytes,
            attachment_id=attachment_id,
            filename=safe_name,
            sha256=sha256,
            ext=ext,
        )

    return save_attachment(
        user_id=user_id,
        project_id=project_id,
        summary=summary,
        raw_bytes=raw_bytes,
        sidecars=sidecars,
    )
