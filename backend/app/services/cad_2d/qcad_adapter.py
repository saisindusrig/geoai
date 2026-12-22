"""QCAD CE (GPLv3) & Pro (Commercial, hard-gated behind QCAD_PRO_LICENSED) adapter (F15)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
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

QCAD_ENGINE_ID = "qcad"
QCAD_LABEL = "QCAD CE / Pro"
QCAD_CE_LICENSE = "GPL-3.0-with-exceptions (QCAD CE)"
QCAD_PRO_LICENSE = "Commercial (QCAD Pro)"
_PRO_SUBCOMMANDS: frozenset[str] = frozenset({"dwg2pdf", "dwg2svg", "dwg2bmp"})


@dataclass(frozen=True)
class QCadProbeResult:
    available: bool
    binary_path: str | None
    pro_licensed: bool
    supported_formats: tuple[str, ...]
    license: str
    reason: str | None = None


def is_qcad_pro_licensed() -> bool:
    return getattr(settings, "QCAD_PRO_LICENSED", False) is True


def discover_qcad_binary() -> Path | None:
    """Discover QCAD CLI via settings.QCAD_CMD_PATH or PATH (shutil.which only)."""
    configured = (getattr(settings, "QCAD_CMD_PATH", "") or "").strip()
    if configured:
        try:
            return validate_executable_path(configured)
        except SandboxSecurityError:
            return None
    for name in ("qcad", "qcad-cli", "qcadcmd"):
        found = shutil.which(name)
        if found:
            try:
                return validate_executable_path(found)
            except SandboxSecurityError:
                return None
    return None


def probe_qcad() -> QCadProbeResult:
    pro = is_qcad_pro_licensed()
    lic = QCAD_PRO_LICENSE if pro else QCAD_CE_LICENSE
    exe = discover_qcad_binary()
    if exe is None:
        return QCadProbeResult(
            available=False,
            binary_path=None,
            pro_licensed=pro,
            supported_formats=(),
            license=lic,
            reason="QCAD binary not configured or found on PATH.",
        )

    supported = ("dwg", "pdf", "svg", "png") if pro else ("pdf", "svg", "png")
    return QCadProbeResult(
        available=True,
        binary_path=str(exe),
        pro_licensed=pro,
        supported_formats=supported,
        license=lic,
        reason=None,
    )


def _build_qcad_ce_autostart_script(config_path: Path) -> str:
    """Generate a QCAD CE JS autostart script that reads job params from a temp JSON config file."""
    return f"""// StruvoCivil QCAD CE Headless Autostart Driver
include("scripts/Tools/arguments.js");
var cfgFile = new QFile({json.dumps(str(config_path))});
if (!cfgFile.open(QIODevice.ReadOnly)) {{
    qWarning("Failed to open QCAD job config JSON");
    exit(2);
}}
var ts = new QTextStream(cfgFile);
var cfg = JSON.parse(ts.readAll());
cfgFile.close();

var doc = new RDocument(new RMemoryStorage(), new RSpatialIndexNavel());
var di = new RDocumentInterface(doc);
if (di.importFile(cfg.input_path) !== RDocumentInterface.IoErrorNoError) {{
    qWarning("Failed to import input DXF: " + cfg.input_path);
    exit(3);
}}
var ok = di.exportFile(cfg.output_path, cfg.format);
if (!ok) {{
    qWarning("Failed to export output: " + cfg.output_path);
    exit(4);
}}
exit(0);
"""


def run_qcad_ce_autostart(
    dxf_bytes: bytes,
    *,
    target_ext: str,
    input_filename: str = "sheet.dxf",
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run QCAD CE with `-no-gui -allow-multiple-instances -autostart <script.js>` + JSON config."""
    validate_input_bytes(dxf_bytes)
    safe_in = validate_safe_filename(input_filename)
    ext = target_ext.lower().lstrip(".")
    if ext not in ("pdf", "svg", "png", "dxf"):
        raise ValueError(f"QCAD CE autostart supports pdf/svg/png/dxf, got '.{ext}'.")

    probe = probe_qcad()
    if not probe.available or not probe.binary_path:
        raise RuntimeError(probe.reason or "QCAD binary is unavailable.")

    with SandboxedTempDir("struvo-qcad-ce-") as work_dir:
        in_path = work_dir / safe_in
        out_path = work_dir / f"sheet_out.{ext}"
        cfg_path = work_dir / "qcad_config.json"
        js_path = work_dir / "qcad_autostart.js"

        in_path.write_bytes(dxf_bytes)
        cfg_payload = {
            "input_path": str(in_path),
            "output_path": str(out_path),
            "format": ext,
            "options": options or {},
        }
        cfg_path.write_text(json.dumps(cfg_payload, indent=2), encoding="utf-8")
        js_path.write_text(_build_qcad_ce_autostart_script(cfg_path), encoding="utf-8")

        res = run_sandboxed_subprocess(
            probe.binary_path,
            ["-no-gui", "-allow-multiple-instances", "-autostart", str(js_path)],
            work_dir=work_dir,
        )
        if res.returncode != 0 or not out_path.is_file():
            err = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"QCAD CE autostart failed (exit {res.returncode}): {err[:400]}")

        validated_out = validate_output_file(out_path, trusted_root=work_dir)
        return {
            "engine_id": QCAD_ENGINE_ID,
            "license": probe.license,
            "mode": "ce_autostart",
            "format": ext,
            "content": validated_out.read_bytes(),
        }


def run_qcad_pro_command(
    raw_bytes: bytes,
    *,
    subcommand: str,
    input_filename: str,
    output_filename: str,
) -> dict[str, Any]:
    """Run QCAD Pro command (dwg2pdf, dwg2svg, dwg2bmp, ODA .dwg) strictly gated by QCAD_PRO_LICENSED."""
    if not is_qcad_pro_licensed():
        raise PermissionError(
            "QCAD Professional commands (dwg2pdf, dwg2svg, dwg2bmp, ODA .dwg) are disabled because QCAD_PRO_LICENSED is False."
        )
    if subcommand not in _PRO_SUBCOMMANDS:
        raise ValueError(f"Unsupported QCAD Pro subcommand: {subcommand!r}")

    validate_input_bytes(raw_bytes)
    safe_in = validate_safe_filename(input_filename)
    safe_out = validate_safe_filename(output_filename)

    probe = probe_qcad()
    if not probe.available or not probe.binary_path:
        raise RuntimeError(probe.reason or "QCAD Pro binary is unavailable.")

    main_exe = Path(probe.binary_path)
    sub_exe: Path | None = None
    for cand in (subcommand, f"{subcommand}.exe", f"{subcommand}.cmd", f"{subcommand}.bat"):
        p = main_exe.parent / cand
        if p.exists():
            sub_exe = validate_executable_path(p)
            break
    if sub_exe is None:
        found = shutil.which(subcommand)
        if found:
            sub_exe = validate_executable_path(found)

    target_exe = sub_exe or main_exe
    with SandboxedTempDir("struvo-qcad-pro-") as work_dir:
        in_path = work_dir / safe_in
        out_path = work_dir / safe_out
        in_path.write_bytes(raw_bytes)
        args = ["-f", "-o", str(out_path), str(in_path)] if sub_exe else [subcommand, "-f", "-o", str(out_path), str(in_path)]
        res = run_sandboxed_subprocess(target_exe, args, work_dir=work_dir)
        if res.returncode != 0 or not out_path.is_file():
            err = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"QCAD Pro '{subcommand}' failed (exit {res.returncode}): {err[:400]}")
        validated_out = validate_output_file(out_path, trusted_root=work_dir)
        return {
            "engine_id": QCAD_ENGINE_ID,
            "license": QCAD_PRO_LICENSE,
            "mode": "pro",
            "subcommand": subcommand,
            "format": safe_out.rsplit(".", 1)[-1].lower(),
            "content": validated_out.read_bytes(),
        }
