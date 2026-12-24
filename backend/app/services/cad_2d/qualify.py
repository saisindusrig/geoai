"""Qualification runner & golden corpus verifier for built-in and BYO 2D CAD engines."""

from __future__ import annotations

import argparse
import io
import json
import sys
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

from app.services.cad_2d.cadcraft_adapter import discover_cadcraft_binary, validate_dxf_with_cadcraft
from app.services.cad_2d.freecad_adapter import export_dxf_to_fcstd
from app.services.cad_2d.librecad_adapter import convert_dxf_with_librecad
from app.services.cad_2d.qcad_adapter import run_qcad_ce_autostart
from app.services.cad_2d.registry import get_engine_qualification_status
from app.services.cad_kernel.dxf_codec import export_to_dxf, import_from_dxf
from app.services.cad_kernel.models import CadDocumentV1, Line2D, Wall2D


def _build_golden_cad_doc() -> CadDocumentV1:
    return CadDocumentV1(
        entities=[
            Line2D(entity_id="qual_ln_1", layer="A-WALL", start=(0.0, 0.0), end=(6.0, 0.0)),
        ],
        walls=[
            Wall2D(
                entity_id="qual_wall_1",
                layer="A-WALL",
                start=(0.0, 0.0),
                end=(6.0, 0.0),
                thickness_m=0.23,
                height_m=3.0,
            ),
        ],
    )


def _check_builtin_ezdxf(golden_doc: CadDocumentV1) -> dict[str, Any]:
    dxf_bytes = export_to_dxf(golden_doc, as_bytes=True)
    assert isinstance(dxf_bytes, bytes)
    restored = import_from_dxf(dxf_bytes)
    ok = len(restored.entities) == 1 and len(restored.walls) == 1 and len(dxf_bytes) > 100
    return {
        "engine_id": "ezdxf",
        "status": "passed" if ok else "failed",
        "dxf_bytes": len(dxf_bytes),
        "entities_roundtripped": len(restored.entities),
        "walls_roundtripped": len(restored.walls),
    }


def _check_builtin_reportlab() -> dict[str, Any]:
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 10)
    c.drawString(40, 800, "StruvoCivil CAD2D Qualification Golden Check")
    c.line(40, 780, 240, 780)
    c.showPage()
    c.save()
    pdf_bytes = buf.getvalue()
    ok = pdf_bytes.startswith(b"%PDF-") and len(pdf_bytes) > 200
    return {
        "engine_id": "reportlab",
        "status": "passed" if ok else "failed",
        "pdf_bytes": len(pdf_bytes),
    }


def _check_builtin_svg(golden_doc: CadDocumentV1) -> dict[str, Any]:
    from app.services.cad_kernel.service import _render_sheet_svg_bytes

    svg_bytes = _render_sheet_svg_bytes(golden_doc, golden_doc.sheets[0], "monochrome.ctb")
    ok = b"<svg" in svg_bytes and b"<line" in svg_bytes
    return {
        "engine_id": "struvocivil-svg",
        "status": "passed" if ok else "failed",
        "svg_bytes": len(svg_bytes),
    }


def _check_external_engine(engine_meta: dict[str, Any], golden_dxf: bytes) -> dict[str, Any]:
    eid = engine_meta["engine_id"]
    if not engine_meta.get("available"):
        no_binary = (
            discover_cadcraft_binary() is None
            if eid == "cadcraft"
            else (engine_meta.get("binary_path") is None)
        )
        return {
            "engine_id": eid,
            "status": "skipped_unavailable",
            "skip_code": "SKIPPED_NO_BINARY" if no_binary else "SKIPPED_UNAVAILABLE",
            "reason": engine_meta.get("reason") or "External BYO binary not installed.",
        }

    try:
        if eid == "cadcraft":
            res = validate_dxf_with_cadcraft(golden_dxf, filename="golden.dxf")
            return {"engine_id": eid, "status": "passed" if res["valid"] else "failed", "detail": res}
        if eid == "freecad":
            res = export_dxf_to_fcstd(golden_dxf)
            return {"engine_id": eid, "status": "passed" if len(res["content"]) > 0 else "failed", "bytes": len(res["content"])}
        if eid == "librecad":
            fmts = [f for f in ("svg", "pdf", "png") if f in (engine_meta.get("supported_formats") or [])]
            if not fmts:
                return {"engine_id": eid, "status": "skipped_unavailable", "reason": "No supported subcommand."}
            res = convert_dxf_with_librecad(golden_dxf, target_ext=fmts[0], input_filename="golden.dxf")
            return {"engine_id": eid, "status": "passed" if len(res["content"]) > 0 else "failed", "format": fmts[0], "bytes": len(res["content"])}
        if eid == "qcad":
            res = run_qcad_ce_autostart(golden_dxf, target_ext="svg", input_filename="golden.dxf")
            return {"engine_id": eid, "status": "passed" if len(res["content"]) > 0 else "failed", "bytes": len(res["content"])}
    except Exception as exc:
        return {"engine_id": eid, "status": "failed", "reason": str(exc)}

    return {"engine_id": eid, "status": "skipped_unavailable"}


def qualify_all_engines(*, run_golden_corpus: bool = True) -> dict[str, Any]:
    """Qualify built-in and optional BYO CAD engines, auto-skipping uninstalled binaries cleanly."""
    status = get_engine_qualification_status()
    engines = status["engines"]
    golden_doc = _build_golden_cad_doc()
    golden_dxf = export_to_dxf(golden_doc, as_bytes=True)
    assert isinstance(golden_dxf, bytes)

    golden_results: list[dict[str, Any]] = []
    if run_golden_corpus:
        golden_results.append(_check_builtin_ezdxf(golden_doc))
        golden_results.append(_check_builtin_reportlab())
        golden_results.append(_check_builtin_svg(golden_doc))
        for eng in engines:
            if not eng.get("builtin"):
                golden_results.append(_check_external_engine(eng, golden_dxf))

    builtin_ok = all(r["status"] == "passed" for r in golden_results if r["engine_id"] in {"ezdxf", "reportlab", "struvocivil-svg"})
    return {
        "schema_version": "cad2d-qualify/1",
        "builtin_ready": builtin_ok,
        "engines": engines,
        "golden_corpus": golden_results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Qualify StruvoCivil 2D CAD built-in and BYO external engines.")
    parser.add_argument("--json", action="store_true", help="Emit qualification report as JSON.")
    parser.add_argument("--no-golden", action="store_true", help="Skip golden corpus execution checks.")
    args = parser.parse_args(argv)

    report = qualify_all_engines(run_golden_corpus=not args.no_golden)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"builtin_ready={report['builtin_ready']} engines={len(report['engines'])}")
        for row in report["golden_corpus"]:
            print(f"  - {row['engine_id']}: {row['status']}")
    return 0 if report["builtin_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
