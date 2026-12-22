"""FreeCAD 1.0+ TechDraw.projectEx (10-group HLR) subprocess adapter (LGPLv2+) (F15)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
from typing import Any

from app.core.config import settings
from app.services.cad_2d.sandbox import (
    SandboxSecurityError,
    SandboxedTempDir,
    run_sandboxed_subprocess,
    validate_executable_path,
    validate_input_bytes,
    validate_output_file,
    validate_safe_filename,
)

FREECAD_ENGINE_ID = "freecad"
FREECAD_LABEL = "FreeCAD 1.0+ TechDraw"
FREECAD_LICENSE = "LGPL-2.0-or-later"

TECHDRAW_HLR_GROUPS: tuple[str, ...] = (
    "VHard",
    "VSmooth",
    "VSeam",
    "VOutline",
    "VIso",
    "HHard",
    "HSmooth",
    "HSeam",
    "HOutline",
    "HIso",
)

_VER_RE = re.compile(r"(\d+\.\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class FreeCADProbeResult:
    available: bool
    binary_path: str | None
    version: str | None
    supported_formats: tuple[str, ...]
    license: str
    reason: str | None = None


def discover_freecad_binary() -> Path | None:
    """Discover freecadcmd via settings.FREECAD_CMD_PATH or PATH (shutil.which only)."""
    configured = (getattr(settings, "FREECAD_CMD_PATH", "") or "").strip()
    if configured:
        try:
            return validate_executable_path(configured)
        except SandboxSecurityError:
            return None
    for name in ("freecadcmd", "FreeCADCmd"):
        found = shutil.which(name)
        if found:
            try:
                return validate_executable_path(found)
            except SandboxSecurityError:
                return None
    return None


def probe_freecad() -> FreeCADProbeResult:
    exe = discover_freecad_binary()
    if exe is None:
        return FreeCADProbeResult(
            available=False,
            binary_path=None,
            version=None,
            supported_formats=(),
            license=FREECAD_LICENSE,
            reason="freecadcmd binary not configured or found on PATH.",
        )

    try:
        with SandboxedTempDir("struvo-fc-probe-") as work_dir:
            res = run_sandboxed_subprocess(exe, ["--version"], work_dir=work_dir, timeout_s=15)
        text = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace").strip()
        if res.returncode != 0:
            return FreeCADProbeResult(
                available=False,
                binary_path=str(exe),
                version=None,
                supported_formats=(),
                license=FREECAD_LICENSE,
                reason=f"freecadcmd --version failed ({res.returncode}): {text[:200]}",
            )
        m = _VER_RE.search(text)
        ver = m.group(1) if m else None
        return FreeCADProbeResult(
            available=True,
            binary_path=str(exe),
            version=ver,
            supported_formats=("fcstd", "svg", "dxf", "pdf"),
            license=FREECAD_LICENSE,
            reason=None,
        )
    except Exception as exc:
        return FreeCADProbeResult(
            available=False,
            binary_path=str(exe),
            version=None,
            supported_formats=(),
            license=FREECAD_LICENSE,
            reason=f"freecadcmd probe failed: {exc}",
        )


def build_techdraw_hlr_script(
    *,
    config_json_path: Path,
) -> str:
    """Generate a FreeCAD 1.0+ headless Python script using TechDraw.projectEx (never Drawing or TechDrawGui)."""
    return f"""import json
import sys
import FreeCAD
import Part
import TechDraw

cfg_path = {json.dumps(str(config_json_path))}
with open(cfg_path, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)

mode = cfg["mode"]
in_path = cfg["input_path"]
out_path = cfg["output_path"]
direction = tuple(cfg.get("direction", [0.0, 0.0, 1.0]))

HLR_GROUP_NAMES = (
    "VHard",
    "VSmooth",
    "VSeam",
    "VOutline",
    "VIso",
    "HHard",
    "HSmooth",
    "HSeam",
    "HOutline",
    "HIso",
)

doc = FreeCAD.newDocument("StruvoJob")
if mode == "step_hlr":
    shape = Part.read(in_path)
    hlr_groups = TechDraw.projectEx(shape, FreeCAD.Vector(*direction))
    if len(hlr_groups) < 10:
        raise RuntimeError(f"Expected 10 TechDraw.projectEx HLR groups, got {{len(hlr_groups)}}")
    grouped = dict(zip(HLR_GROUP_NAMES, hlr_groups[:10]))
    if cfg["target_ext"] == "svg":
        svg_text = TechDraw.projectToSVG(shape, FreeCAD.Vector(*direction))
        with open(out_path, "w", encoding="utf-8") as out_fh:
            out_fh.write(svg_text)
    elif cfg["target_ext"] == "dxf":
        import importDXF
        objs = []
        for gname, comp in grouped.items():
            if comp and not comp.isNull():
                feat = doc.addObject("Part::Feature", gname)
                feat.Shape = comp
                objs.append(feat)
        doc.recompute()
        importDXF.export(objs, out_path)
    else:
        raise ValueError("Unsupported step_hlr target_ext")
elif mode == "dxf_to_fcstd":
    import importDXF
    importDXF.insert(in_path, doc.Name)
    doc.recompute()
    doc.saveAs(out_path)
elif mode == "fcstd_to_dxf":
    import importDXF
    opened = FreeCAD.openDocument(in_path)
    importDXF.export(opened.Objects, out_path)
elif mode == "step_to_fcstd":
    shape = Part.read(in_path)
    feat = doc.addObject("Part::Feature", "StepPart")
    feat.Shape = shape
    doc.recompute()
    doc.saveAs(out_path)
else:
    raise ValueError(f"Unsupported FreeCAD job mode: {{mode}}")
"""


def run_freecad_job(
    raw_bytes: bytes,
    *,
    input_filename: str,
    output_filename: str,
    mode: str,
    target_ext: str,
    direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> dict[str, Any]:
    """Execute a sandboxed FreeCAD 1.0+ job using TechDraw.projectEx (zero in-process OCCT)."""
    validate_input_bytes(raw_bytes)
    safe_in = validate_safe_filename(input_filename)
    safe_out = validate_safe_filename(output_filename)

    probe = probe_freecad()
    if not probe.available or not probe.binary_path:
        raise RuntimeError(probe.reason or "FreeCADCmd is unavailable.")

    with SandboxedTempDir("struvo-fc-job-") as work_dir:
        in_path = work_dir / safe_in
        out_path = work_dir / safe_out
        cfg_path = work_dir / "job_config.json"
        script_path = work_dir / "job_script.py"

        in_path.write_bytes(raw_bytes)
        cfg_path.write_text(
            json.dumps(
                {
                    "mode": mode,
                    "input_path": str(in_path),
                    "output_path": str(out_path),
                    "target_ext": target_ext,
                    "direction": list(direction),
                }
            ),
            encoding="utf-8",
        )
        script_path.write_text(build_techdraw_hlr_script(config_json_path=cfg_path), encoding="utf-8")

        res = run_sandboxed_subprocess(probe.binary_path, [str(script_path)], work_dir=work_dir)
        if res.returncode != 0 or not out_path.is_file():
            err = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"FreeCAD job '{mode}' failed (exit {res.returncode}): {err[:400]}")

        validated_out = validate_output_file(out_path, trusted_root=work_dir)
        return {
            "engine_id": FREECAD_ENGINE_ID,
            "license": FREECAD_LICENSE,
            "version": probe.version,
            "format": target_ext,
            "content": validated_out.read_bytes(),
        }


def project_step_to_hlr(
    step_bytes: bytes,
    *,
    target_ext: str = "svg",
    direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> dict[str, Any]:
    norm = target_ext.lower().lstrip(".")
    if norm not in ("svg", "dxf"):
        raise ValueError(f"FreeCAD HLR projection supports 'svg' or 'dxf', got {target_ext!r}.")
    return run_freecad_job(
        step_bytes,
        input_filename="model.step",
        output_filename=f"hlr_out.{norm}",
        mode="step_hlr",
        target_ext=norm,
        direction=direction,
    )


def export_dxf_to_fcstd(dxf_bytes: bytes) -> dict[str, Any]:
    return run_freecad_job(
        dxf_bytes,
        input_filename="sheet.dxf",
        output_filename="sheet.fcstd",
        mode="dxf_to_fcstd",
        target_ext="fcstd",
    )


def import_fcstd_to_dxf(fcstd_bytes: bytes) -> dict[str, Any]:
    return run_freecad_job(
        fcstd_bytes,
        input_filename="model.fcstd",
        output_filename="model.dxf",
        mode="fcstd_to_dxf",
        target_ext="dxf",
    )
