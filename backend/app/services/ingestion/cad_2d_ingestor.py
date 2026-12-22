"""Deterministic 2D CAD ingestor for DXF (via ezdxf) and DWG (converter or quarantine)."""

from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import ezdxf

from .store import ConfidenceLevelLiteral, IngestedAttachmentSummary

_INSUNITS_MAP: dict[int, tuple[str, float | None]] = {
    0: ("unitless", None),
    1: ("inches", 0.0254),
    2: ("feet", 0.3048),
    3: ("miles", 1609.344),
    4: ("mm", 0.001),
    5: ("cm", 0.01),
    6: ("m", 1.0),
    7: ("km", 1000.0),
    8: ("microinches", 2.54e-8),
    9: ("mils", 2.54e-5),
    10: ("yards", 0.9144),
}


def _finite_xy(pt: Any) -> tuple[float, float] | None:
    try:
        x = float(pt[0])
        y = float(pt[1])
        if math.isfinite(x) and math.isfinite(y):
            return x, y
    except (TypeError, ValueError, IndexError):
        return None
    return None


def _is_grid_layer(layer_name: str) -> bool:
    upper = layer_name.upper()
    return any(tok in upper for tok in ("GRID", "AXIS", "AXES", "CL-", "CENTERLINE"))


def _is_column_layer(layer_name: str) -> bool:
    upper = layer_name.upper()
    return any(tok in upper for tok in ("COL", "PIER", "PILAR", "STANCHION"))


def ingest_dxf(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
    source_format: str = "dxf",
) -> IngestedAttachmentSummary:
    """Parse a DXF deterministically and enforce $INSUNITS / bounds sanity checks."""
    try:
        if raw_bytes.startswith(b"AutoCAD Binary DXF"):
            with tempfile.TemporaryDirectory(prefix="struvo-dxf-") as tmpdir:
                tmp_path = Path(tmpdir) / "input.dxf"
                tmp_path.write_bytes(raw_bytes)
                doc = ezdxf.readfile(str(tmp_path))
        else:
            text = raw_bytes.decode("utf-8", errors="replace")
            doc = ezdxf.read(io.StringIO(text))
    except Exception as exc:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=source_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason=f"Corrupt or unparseable DXF file: {str(exc)[:180]}",
            preflight_quality={"dxf_valid": False},
            extracted_facts={},
            confidence_summary={"dxf_structure": "MISSING_ASSUMED"},
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The uploaded DXF file appears corrupt or invalid; please re-export as ASCII DXF (R2010+)."],
        )

    insunits_raw = doc.header.get("$INSUNITS", 0)
    try:
        insunits_code = int(insunits_raw)
    except (TypeError, ValueError):
        insunits_code = 0
    unit_name, unit_to_m = _INSUNITS_MAP.get(insunits_code, ("unknown", None))

    layers = [str(layer.dxf.name) for layer in doc.layers][:200]
    msp = doc.modelspace()

    entity_counts: dict[str, int] = {}
    xs: list[float] = []
    ys: list[float] = []
    grid_x: set[float] = set()
    grid_y: set[float] = set()
    grid_lines_count = 0
    column_blocks: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    text_labels: list[str] = []

    for ent in msp:
        dxftype = ent.dxftype()
        entity_counts[dxftype] = entity_counts.get(dxftype, 0) + 1
        layer_name = str(getattr(ent.dxf, "layer", "0") or "0")

        if dxftype == "LINE":
            p0 = _finite_xy(ent.dxf.start)
            p1 = _finite_xy(ent.dxf.end)
            if p0 and p1:
                xs.extend([p0[0], p1[0]])
                ys.extend([p0[1], p1[1]])
                dx = abs(p1[0] - p0[0])
                dy = abs(p1[1] - p0[1])
                if _is_grid_layer(layer_name) or (dx < 1e-4 and dy > 0) or (dy < 1e-4 and dx > 0):
                    if _is_grid_layer(layer_name):
                        grid_lines_count += 1
                        if dx <= 1e-3:
                            grid_x.add(round(0.5 * (p0[0] + p1[0]), 4))
                        if dy <= 1e-3:
                            grid_y.add(round(0.5 * (p0[1] + p1[1]), 4))
        elif dxftype == "LWPOLYLINE":
            try:
                pts = list(ent.get_points("xy"))
            except Exception:
                pts = []
            for pt in pts:
                xy = _finite_xy(pt)
                if xy:
                    xs.append(xy[0])
                    ys.append(xy[1])
        elif dxftype == "POLYLINE":
            try:
                for pt in ent.points():
                    xy = _finite_xy(pt)
                    if xy:
                        xs.append(xy[0])
                        ys.append(xy[1])
            except Exception:
                pass
        elif dxftype in ("CIRCLE", "ARC"):
            cxy = _finite_xy(getattr(ent.dxf, "center", None))
            r = float(getattr(ent.dxf, "radius", 0.0) or 0.0)
            if cxy and math.isfinite(r) and r >= 0:
                xs.extend([cxy[0] - r, cxy[0] + r])
                ys.extend([cxy[1] - r, cxy[1] + r])
        elif dxftype == "INSERT":
            ixy = _finite_xy(getattr(ent.dxf, "insert", None))
            bname = str(getattr(ent.dxf, "name", "") or "")
            if ixy:
                xs.append(ixy[0])
                ys.append(ixy[1])
                if (_is_column_layer(layer_name) or _is_column_layer(bname)) and len(column_blocks) < 200:
                    column_blocks.append(
                        {
                            "block_name": bname,
                            "layer": layer_name,
                            "x": round(ixy[0], 4),
                            "y": round(ixy[1], 4),
                        }
                    )
        elif dxftype == "DIMENSION":
            for attr in ("defpoint", "defpoint2", "defpoint3", "text_midpoint"):
                dxy = _finite_xy(getattr(ent.dxf, attr, None))
                if dxy:
                    xs.append(dxy[0])
                    ys.append(dxy[1])
            if len(dimensions) < 80:
                meas_val: float | None = None
                try:
                    raw_m = ent.get_measurement()
                    if isinstance(raw_m, (int, float)) and math.isfinite(float(raw_m)):
                        meas_val = round(float(raw_m), 4)
                except Exception:
                    actual = getattr(ent.dxf, "actual_measurement", None)
                    if isinstance(actual, (int, float)) and math.isfinite(float(actual)):
                        meas_val = round(float(actual), 4)
                override = str(getattr(ent.dxf, "text", "") or "").strip()
                dimensions.append(
                    {
                        "layer": layer_name,
                        "measurement": meas_val,
                        "text": override[:80] if override else None,
                    }
                )
        elif dxftype in ("TEXT", "MTEXT"):
            ixy = _finite_xy(getattr(ent.dxf, "insert", None))
            if ixy:
                xs.append(ixy[0])
                ys.append(ixy[1])
            if len(text_labels) < 100:
                try:
                    txt = (ent.dxf.text if dxftype == "TEXT" else ent.plain_text()).strip()
                except Exception:
                    txt = str(getattr(ent.dxf, "text", "") or "").strip()
                if txt:
                    text_labels.append(txt[:160])

    total_entities = sum(entity_counts.values())
    if total_entities == 0 or not xs or not ys:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=source_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason="DXF modelspace contains no measurable geometry entities.",
            preflight_quality={"dxf_valid": True, "entity_count": total_entities, "insunits_code": insunits_code},
            extracted_facts={"layers": layers, "entity_counts": entity_counts},
            confidence_summary={"geometry_bounds": "MISSING_ASSUMED"},
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The DXF modelspace appears empty (all geometry may be in paper space or xrefs); export modelspace geometry and re-upload."],
        )

    min_x, max_x = float(min(xs)), float(max(xs))
    min_y, max_y = float(min(ys)), float(max(ys))
    span_x = float(max_x - min_x)
    span_y = float(max_y - min_y)

    if not (math.isfinite(span_x) and math.isfinite(span_y)):
        reason = (
            "DXF coordinate span overflows finite bounds (coordinates near +/-1e308); "
            "move geometry closer to local origin or clean corrupt entities."
        )
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=source_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason=reason,
            preflight_quality={
                "dxf_valid": True,
                "entity_count": total_entities,
                "insunits_code": insunits_code,
                "insunits_name": unit_name,
                "span_overflow": True,
            },
            extracted_facts={
                "dxf_version": str(getattr(doc, "dxfversion", "") or ""),
                "insunits_code": insunits_code,
                "insunits_name": unit_name,
                "layers": layers,
                "entity_counts": entity_counts,
                "span_overflow": True,
            },
            confidence_summary={
                "geometry_bounds": "MISSING_ASSUMED",
                "units": "ESTIMATED_LOW_CONF",
                "layers": "MEASURED_HIGH_CONF",
            },
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=[reason],
        )

    max_span = max(span_x, span_y)

    sorted_gx = sorted(grid_x)
    sorted_gy = sorted(grid_y)
    spans_x = [round(b - a, 4) for a, b in zip(sorted_gx, sorted_gx[1:]) if math.isfinite(b - a) and b - a > 1e-4]
    spans_y = [round(b - a, 4) for a, b in zip(sorted_gy, sorted_gy[1:]) if math.isfinite(b - a) and b - a > 1e-4]

    bounds_raw = {
        "min_x": round(min_x, 4),
        "max_x": round(max_x, 4),
        "min_y": round(min_y, 4),
        "max_y": round(max_y, 4),
        "span_x": round(span_x, 4),
        "span_y": round(span_y, 4),
    }

    bounds_m: dict[str, float] | None = None
    if unit_to_m is not None:
        sx_m = span_x * unit_to_m
        sy_m = span_y * unit_to_m
        if math.isfinite(sx_m) and math.isfinite(sy_m):
            bounds_m = {
                "span_x_m": round(sx_m, 4),
                "span_y_m": round(sy_m, 4),
            }

    quarantine_reason: str | None = None
    if max_span <= 1e-9:
        quarantine_reason = (
            "DXF geometry has zero extent (point-only or degenerate zero-length linework); "
            "cannot extract building spans or layout."
        )
    elif insunits_code == 4 and max_span < 100.0:
        quarantine_reason = (
            f"Unit mismatch detected: DXF $INSUNITS=4 (mm), but maximum drawing span is only {max_span:.2f} units (< 100 mm). "
            "Drawing appears to be drafted in metres or feet while tagged as millimetres."
        )
    elif insunits_code == 5 and max_span < 10.0:
        quarantine_reason = (
            f"Unit mismatch detected: DXF $INSUNITS=5 (cm), but maximum drawing span is only {max_span:.2f} units (< 10 cm)."
        )
    elif insunits_code == 6 and max_span > 500_000.0:
        quarantine_reason = (
            f"Unit mismatch detected: DXF $INSUNITS=6 (m), but maximum drawing span is {max_span:.1f} (> 500,000 m), "
            "suggesting millimetre coordinates tagged as metres."
        )
    elif insunits_code == 0 or unit_to_m is None or bounds_m is None:
        quarantine_reason = (
            f"Ambiguous DXF units: $INSUNITS={insunits_code} ({unit_name}) with raw span {span_x:.2f} x {span_y:.2f}. "
            "Cannot safely determine whether coordinates are in mm, cm, m, or ft."
        )

    extracted_facts: dict[str, Any] = {
        "dxf_version": str(getattr(doc, "dxfversion", "") or ""),
        "insunits_code": insunits_code,
        "insunits_name": unit_name,
        "unit_to_m": unit_to_m,
        "layers": layers,
        "entity_counts": entity_counts,
        "bounds_raw": bounds_raw,
        "bounds_m": bounds_m,
        "grid_lines_count": grid_lines_count,
        "grid_x": sorted_gx[:50],
        "grid_y": sorted_gy[:50],
        "spans_x": spans_x[:50],
        "spans_y": spans_y[:50],
        "column_blocks": column_blocks,
        "dimensions": dimensions,
        "text_labels": text_labels,
    }

    if quarantine_reason is not None:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=source_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason=quarantine_reason,
            preflight_quality={
                "dxf_valid": True,
                "entity_count": total_entities,
                "insunits_code": insunits_code,
                "insunits_name": unit_name,
                "max_span_raw": round(max_span, 4),
            },
            extracted_facts=extracted_facts,
            confidence_summary={
                "units": "MISSING_ASSUMED",
                "geometry_bounds": "ESTIMATED_LOW_CONF",
                "layers": "MEASURED_HIGH_CONF",
            },
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=[quarantine_reason],
        )

    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format=source_format,  # type: ignore[arg-type]
        quarantined=False,
        quarantine_reason=None,
        preflight_quality={
            "dxf_valid": True,
            "entity_count": total_entities,
            "insunits_code": insunits_code,
            "insunits_name": unit_name,
            "max_span_raw": round(max_span, 4),
        },
        extracted_facts=extracted_facts,
        confidence_summary={
            "units": "MEASURED_HIGH_CONF",
            "geometry_bounds": "MEASURED_HIGH_CONF",
            "layers": "MEASURED_HIGH_CONF",
            "grid_and_spans": "MEASURED_HIGH_CONF" if (spans_x or spans_y or dimensions) else "ESTIMATED_LOW_CONF",
        },
        provenance_tag="CAD_PARSED",
        readiness_cap=None,
        requires_clarification=False,
        clarification_reasons=[],
    )


def _find_dwg_converter() -> tuple[str, str] | None:
    oda = os.environ.get("ODA_FILE_CONVERTER_PATH", "").strip() or shutil.which("ODAFileConverter")
    if oda and Path(oda).is_file():
        return ("oda", oda)
    dwg2dxf = os.environ.get("LIBREDWG_DWG2DXF_PATH", "").strip() or shutil.which("dwg2dxf")
    if dwg2dxf and Path(dwg2dxf).is_file():
        return ("libredwg", dwg2dxf)
    return None


def ingest_dwg(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
) -> IngestedAttachmentSummary:
    """Convert binary DWG via qualified cadcraft-cli, DWGSUPPORT-probed LibreCAD, or ODA/LibreDWG, else quarantine."""
    header_version = raw_bytes[:6].decode("ascii", errors="replace")

    # 1. Qualified CADCraft CLI (version-pinned & sandboxed)
    try:
        from app.services.cad_2d.cadcraft_adapter import convert_with_cadcraft, probe_cadcraft

        cc_probe = probe_cadcraft()
        if cc_probe.available and "dwg" in cc_probe.supported_formats:
            cc_res = convert_with_cadcraft(raw_bytes, input_filename="drawing.dwg", target_ext="dxf")
            dxf_bytes = cc_res["content"]
            if dxf_bytes:
                summary = ingest_dxf(
                    dxf_bytes,
                    attachment_id=attachment_id,
                    filename=filename,
                    sha256=sha256,
                    source_format="dwg",
                )
                summary.extracted_facts["dwg_version"] = header_version
                summary.extracted_facts["dwg_converter"] = "cadcraft"
                return summary
    except Exception:
        pass

    # 2. Qualified LibreCAD (strictly gated on individual DWGSUPPORT probe)
    try:
        from app.services.cad_2d.librecad_adapter import convert_dwg_to_dxf_with_librecad, probe_librecad

        lc_probe = probe_librecad()
        if lc_probe.available and lc_probe.dwg_support:
            dxf_bytes = convert_dwg_to_dxf_with_librecad(raw_bytes, input_filename="drawing.dwg")
            if dxf_bytes:
                summary = ingest_dxf(
                    dxf_bytes,
                    attachment_id=attachment_id,
                    filename=filename,
                    sha256=sha256,
                    source_format="dwg",
                )
                summary.extracted_facts["dwg_version"] = header_version
                summary.extracted_facts["dwg_converter"] = "librecad"
                return summary
    except Exception:
        pass

    # 3. Configured ODAFileConverter or LibreDWG dwg2dxf
    converter = _find_dwg_converter()
    if converter is not None:
        kind, exe_path = converter
        try:
            with tempfile.TemporaryDirectory(prefix="struvo-dwg-") as tmpdir:
                in_dir = Path(tmpdir) / "in"
                out_dir = Path(tmpdir) / "out"
                in_dir.mkdir(parents=True, exist_ok=True)
                out_dir.mkdir(parents=True, exist_ok=True)
                dwg_path = in_dir / "drawing.dwg"
                dxf_path = out_dir / "drawing.dxf"
                dwg_path.write_bytes(raw_bytes)
                safe_env = {
                    k: v
                    for k, v in os.environ.items()
                    if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL"}
                }
                if kind == "oda":
                    cmd = [exe_path, str(in_dir), str(out_dir), "ACAD2018", "DXF", "0", "1"]
                else:
                    cmd = [exe_path, "-o", str(dxf_path), str(dwg_path)]
                proc = subprocess.run(cmd, env=safe_env, capture_output=True, timeout=25, check=False)
                if proc.returncode == 0 and dxf_path.is_file() and dxf_path.stat().st_size > 0:
                    dxf_bytes = dxf_path.read_bytes()
                    summary = ingest_dxf(
                        dxf_bytes,
                        attachment_id=attachment_id,
                        filename=filename,
                        sha256=sha256,
                        source_format="dwg",
                    )
                    summary.extracted_facts["dwg_version"] = header_version
                    summary.extracted_facts["dwg_converter"] = kind
                    return summary
        except Exception:
            pass

    reason = (
        f"Binary .dwg ({header_version}) cannot be parsed directly because no qualified DWG converter (CADCraft, DWGSUPPORT LibreCAD, ODA, or LibreDWG) is available. "
        "Please export the drawing from AutoCAD, BricsCAD, or DraftSight as DXF (R2010 or newer), IFC, or vector PDF and re-upload."
    )
    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format="dwg",
        quarantined=True,
        quarantine_reason=reason,
        preflight_quality={"dwg_version": header_version, "converter_available": False},
        extracted_facts={
            "dwg_version": header_version,
            "recommended_exports": ["DXF (R2010+)", "IFC 4 / 4x3", "Vector PDF"],
        },
        confidence_summary={"dwg_binary": "MISSING_ASSUMED"},
        provenance_tag="CAD_PARSED",
        readiness_cap="PRELIMINARY",
        requires_clarification=True,
        clarification_reasons=[reason],
    )
