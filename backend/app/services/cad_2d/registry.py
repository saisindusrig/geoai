"""Capability-qualified 2D CAD engine registry and honest HTTP 503 dispatch."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.config import settings
from app.services.cad_2d.cadcraft_adapter import (
    CADCRAFT_ENGINE_ID,
    CADCRAFT_LABEL,
    CADCRAFT_LICENSE,
    CADCRAFT_TRANSITIVE_NOTICES,
    convert_with_cadcraft,
    probe_cadcraft,
)
from app.services.cad_2d.freecad_adapter import (
    FREECAD_ENGINE_ID,
    FREECAD_LABEL,
    FREECAD_LICENSE,
    export_dxf_to_fcstd,
    probe_freecad,
)
from app.services.cad_2d.librecad_adapter import (
    LIBRECAD_ENGINE_ID,
    LIBRECAD_LABEL,
    LIBRECAD_LICENSE,
    convert_dxf_with_librecad,
    probe_librecad,
)
from app.services.cad_2d.qcad_adapter import (
    QCAD_ENGINE_ID,
    QCAD_LABEL,
    probe_qcad,
    run_qcad_ce_autostart,
)
from app.services.cad_kernel.dxf_codec import export_to_dxf
from app.services.cad_kernel.models import CadDocumentV1

_MEDIA_TYPES: dict[str, str] = {
    "dxf": "application/dxf",
    "dwg": "application/acad",
    "fcstd": "application/x-freecad",
    "pdf": "application/pdf",
    "svg": "image/svg+xml",
    "png": "image/png",
}


class CadEngineUnavailableError(HTTPException):
    """Structured HTTP 503 error raised when a required external CAD engine or format is unavailable."""

    def __init__(
        self,
        *,
        format_name: str,
        message: str,
        available_engines: list[dict[str, Any]],
        engine_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=503,
            detail={
                "code": "CAD_ENGINE_UNAVAILABLE",
                "format": format_name,
                "engine_id": engine_id,
                "message": message,
                "available_engines": available_engines,
            },
        )


def get_engine_qualification_status(*, project_id: int | None = None) -> dict[str, Any]:
    """Return honest capability, version, and license status for built-in and external engines."""
    cc = probe_cadcraft()
    fc = probe_freecad()
    lc = probe_librecad()
    qc = probe_qcad()

    engines: list[dict[str, Any]] = [
        {
            "engine_id": "ezdxf",
            "label": "ezdxf Built-in Kernel",
            "license": "MIT",
            "available": True,
            "builtin": True,
            "status": "ready",
            "supported_formats": ["dxf"],
            "binary_path": None,
        },
        {
            "engine_id": "reportlab",
            "label": "ReportLab Vector PDF Plotter",
            "license": "BSD-3-Clause",
            "available": True,
            "builtin": True,
            "status": "ready",
            "supported_formats": ["pdf"],
            "binary_path": None,
        },
        {
            "engine_id": "struvocivil-svg",
            "label": "StruvoCivil Vector SVG Plotter",
            "license": "MIT",
            "available": True,
            "builtin": True,
            "status": "ready",
            "supported_formats": ["svg", "zip"],
            "binary_path": None,
        },
        {
            "engine_id": CADCRAFT_ENGINE_ID,
            "label": CADCRAFT_LABEL,
            "license": CADCRAFT_LICENSE,
            "transitive_notices": list(CADCRAFT_TRANSITIVE_NOTICES),
            "available": cc.available,
            "builtin": False,
            "status": "ready" if cc.available else "unavailable",
            "version": cc.version,
            "pinned_version_spec": cc.pinned_spec,
            "version_ok": cc.version_ok,
            "supported_formats": list(cc.supported_formats),
            "binary_path": cc.binary_path,
            "reason": cc.reason,
        },
        {
            "engine_id": FREECAD_ENGINE_ID,
            "label": FREECAD_LABEL,
            "license": FREECAD_LICENSE,
            "available": fc.available,
            "builtin": False,
            "status": "ready" if fc.available else "unavailable",
            "version": fc.version,
            "hlr_engine": "TechDraw.projectEx",
            "supported_formats": list(fc.supported_formats),
            "binary_path": fc.binary_path,
            "reason": fc.reason,
        },
        {
            "engine_id": LIBRECAD_ENGINE_ID,
            "label": LIBRECAD_LABEL,
            "license": LIBRECAD_LICENSE,
            "available": lc.available,
            "builtin": False,
            "status": "ready" if lc.available else "unavailable",
            "subcommands": dict(lc.subcommands),
            "dwg_support": lc.dwg_support,
            "supported_formats": list(lc.supported_formats),
            "binary_path": lc.binary_path,
            "reason": lc.reason,
        },
        {
            "engine_id": QCAD_ENGINE_ID,
            "label": QCAD_LABEL,
            "license": qc.license,
            "available": qc.available,
            "builtin": False,
            "status": "ready" if qc.available else "unavailable",
            "qcad_pro_licensed": bool(qc.pro_licensed),
            "pro_gate_active": not bool(getattr(settings, "QCAD_PRO_LICENSED", False)),
            "supported_formats": list(qc.supported_formats),
            "binary_path": qc.binary_path,
            "reason": qc.reason,
        },
    ]
    payload: dict[str, Any] = {"engines": engines}
    if project_id is not None:
        payload["project_id"] = project_id
    return payload


def export_via_external_engine(
    doc: CadDocumentV1,
    *,
    ext: str,
    sheet: Any = None,
    ctb_name: str = "monochrome.ctb",
    preferred_engine: str | None = None,
) -> dict[str, Any]:
    """Export a CadDocumentV1 via a qualified external engine, or raise HTTP 503 honestly."""
    norm_ext = (ext or "").strip().lower().lstrip(".")
    status = get_engine_qualification_status()
    engines = status["engines"]

    dxf_bytes = export_to_dxf(doc, as_bytes=True)
    assert isinstance(dxf_bytes, bytes)

    def _by_id(eid: str) -> dict[str, Any] | None:
        return next((e for e in engines if e["engine_id"] == eid), None)

    candidates: list[str]
    if preferred_engine:
        candidates = [preferred_engine]
    elif norm_ext == "dwg":
        candidates = [CADCRAFT_ENGINE_ID]
    elif norm_ext == "fcstd":
        candidates = [FREECAD_ENGINE_ID]
    elif norm_ext == "png":
        candidates = [CADCRAFT_ENGINE_ID, LIBRECAD_ENGINE_ID, QCAD_ENGINE_ID]
    elif norm_ext in ("pdf", "svg"):
        candidates = [CADCRAFT_ENGINE_ID, LIBRECAD_ENGINE_ID, QCAD_ENGINE_ID, FREECAD_ENGINE_ID]
    else:
        candidates = []

    for eid in candidates:
        meta = _by_id(eid)
        if not meta or not meta.get("available") or norm_ext not in (meta.get("supported_formats") or []):
            continue
        if eid == CADCRAFT_ENGINE_ID:
            res = convert_with_cadcraft(dxf_bytes, input_filename="sheet.dxf", target_ext=norm_ext)
            return {
                "content": res["content"],
                "media_type": _MEDIA_TYPES.get(norm_ext, "application/octet-stream"),
                "engine_id": res["engine_id"],
                "license": res["license"],
            }
        if eid == FREECAD_ENGINE_ID and norm_ext == "fcstd":
            res = export_dxf_to_fcstd(dxf_bytes)
            return {
                "content": res["content"],
                "media_type": _MEDIA_TYPES["fcstd"],
                "engine_id": res["engine_id"],
                "license": res["license"],
            }
        if eid == LIBRECAD_ENGINE_ID and norm_ext in ("pdf", "svg", "png"):
            res = convert_dxf_with_librecad(dxf_bytes, target_ext=norm_ext, input_filename="sheet.dxf")
            return {
                "content": res["content"],
                "media_type": _MEDIA_TYPES[norm_ext],
                "engine_id": res["engine_id"],
                "license": res["license"],
            }
        if eid == QCAD_ENGINE_ID and norm_ext in ("pdf", "svg", "png"):
            res = run_qcad_ce_autostart(dxf_bytes, target_ext=norm_ext, input_filename="sheet.dxf", options={"ctb": ctb_name})
            return {
                "content": res["content"],
                "media_type": _MEDIA_TYPES[norm_ext],
                "engine_id": res["engine_id"],
                "license": res["license"],
            }

    raise CadEngineUnavailableError(
        format_name=norm_ext,
        engine_id=preferred_engine,
        message=f"No qualified external CAD engine is installed or licensed for '.{norm_ext}' export.",
        available_engines=engines,
    )
