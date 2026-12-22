"""LibreCAD 2.2+ subprocess adapter with individual subcommand & DWGSUPPORT probing (GPLv2) (F15)."""

from __future__ import annotations

from dataclasses import dataclass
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

LIBRECAD_ENGINE_ID = "librecad"
LIBRECAD_LABEL = "LibreCAD 2.2+"
LIBRECAD_LICENSE = "GPL-2.0-only"
_SUBCOMMANDS: tuple[str, ...] = ("dxf2pdf", "dxf2svg", "dxf2png")


@dataclass(frozen=True)
class LibreCADProbeResult:
    available: bool
    binary_path: str | None
    subcommands: dict[str, str | None]
    dwg_support: bool
    supported_formats: tuple[str, ...]
    license: str
    reason: str | None = None


def discover_librecad_binary() -> Path | None:
    """Discover librecad via settings.LIBRECAD_PATH or PATH (shutil.which only)."""
    configured = (getattr(settings, "LIBRECAD_PATH", "") or "").strip()
    if configured:
        try:
            return validate_executable_path(configured)
        except SandboxSecurityError:
            return None
    found = shutil.which("librecad")
    if found:
        try:
            return validate_executable_path(found)
        except SandboxSecurityError:
            return None
    return None


def _discover_subcommand_exe(main_exe: Path | None, subcmd: str) -> Path | None:
    if main_exe is not None:
        for candidate_name in (subcmd, f"{subcmd}.exe", f"{subcmd}.cmd", f"{subcmd}.bat"):
            sib = main_exe.parent / candidate_name
            if sib.exists():
                try:
                    return validate_executable_path(sib)
                except SandboxSecurityError:
                    pass
    found = shutil.which(subcmd)
    if found:
        try:
            return validate_executable_path(found)
        except SandboxSecurityError:
            return None
    return None


def _probe_single_subcommand(
    main_exe: Path | None,
    subcmd: str,
    work_dir: Path,
) -> tuple[bool, str | None, bool]:
    """Probe one subcommand (standalone or via `librecad <subcmd> --help`) and check DWGSUPPORT."""
    standalone = _discover_subcommand_exe(main_exe, subcmd)
    if standalone is not None:
        try:
            res = run_sandboxed_subprocess(standalone, ["--help"], work_dir=work_dir, timeout_s=10)
            txt = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace")
            if res.returncode == 0 or subcmd in txt.lower() or "usage" in txt.lower():
                has_dwg = "DWGSUPPORT" in txt.upper() or "DWG_SUPPORT=ON" in txt.upper()
                return True, str(standalone), has_dwg
        except Exception:
            pass

    if main_exe is not None:
        try:
            res = run_sandboxed_subprocess(main_exe, [subcmd, "--help"], work_dir=work_dir, timeout_s=10)
            txt = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace")
            low = txt.lower()
            if res.returncode == 0 and (subcmd in low or "usage" in low or "output" in low):
                has_dwg = "DWGSUPPORT" in txt.upper() or "DWG_SUPPORT=ON" in txt.upper()
                return True, str(main_exe), has_dwg
        except Exception:
            pass

    return False, None, False


def _probe_dwg_support(main_exe: Path | None, work_dir: Path) -> bool:
    """Explicitly probe DWGSUPPORT rather than assuming LibreCAD includes DWG support."""
    if main_exe is None:
        return False
    for flag in ("--dwgsupport", "--help", "--version"):
        try:
            res = run_sandboxed_subprocess(main_exe, [flag], work_dir=work_dir, timeout_s=10)
            txt = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace")
            upper = txt.upper()
            if "DWGSUPPORT=ON" in upper or "DWGSUPPORT: YES" in upper or "DWGSUPPORT=1" in upper:
                return True
            if "DWGSUPPORT=OFF" in upper or "DWGSUPPORT: NO" in upper or "DWGSUPPORT=0" in upper:
                return False
            if "DWGSUPPORT" in upper and "DISABLED" not in upper and "UNSUPPORTED" not in upper:
                return True
        except Exception:
            continue
    return False


def probe_librecad() -> LibreCADProbeResult:
    main_exe = discover_librecad_binary()
    sub_map: dict[str, str | None] = {s: None for s in _SUBCOMMANDS}
    supported: list[str] = []
    dwg_ok = False

    with SandboxedTempDir("struvo-lc-probe-") as work_dir:
        for sub in _SUBCOMMANDS:
            ok, exe_used, sub_dwg = _probe_single_subcommand(main_exe, sub, work_dir)
            if ok:
                sub_map[sub] = exe_used
                supported.append(sub.replace("dxf2", ""))
                if sub_dwg:
                    dwg_ok = True

        if main_exe is not None and not dwg_ok:
            dwg_ok = _probe_dwg_support(main_exe, work_dir)

    if dwg_ok and (main_exe is not None or any(sub_map.values())):
        supported.append("dwg")

    any_available = main_exe is not None or any(v is not None for v in sub_map.values())
    reason = None if any_available else "librecad and dxf2pdf/dxf2svg/dxf2png binaries not found."
    if any_available and not supported:
        reason = "librecad binary found, but none of dxf2pdf/dxf2svg/dxf2png subcommands passed probe."

    return LibreCADProbeResult(
        available=bool(any_available and supported),
        binary_path=str(main_exe) if main_exe is not None else next((v for v in sub_map.values() if v), None),
        subcommands=sub_map,
        dwg_support=dwg_ok,
        supported_formats=tuple(supported),
        license=LIBRECAD_LICENSE,
        reason=reason,
    )


def convert_dxf_with_librecad(
    dxf_bytes: bytes,
    *,
    target_ext: str,
    input_filename: str = "input.dxf",
) -> dict[str, Any]:
    validate_input_bytes(dxf_bytes)
    safe_in = validate_safe_filename(input_filename)
    ext = target_ext.lower().lstrip(".")
    subcmd = f"dxf2{ext}"
    if subcmd not in _SUBCOMMANDS:
        raise ValueError(f"LibreCAD supports dxf2pdf/dxf2svg/dxf2png; got '.{ext}'.")

    probe = probe_librecad()
    sub_exe = probe.subcommands.get(subcmd)
    if not probe.available or not sub_exe:
        raise RuntimeError(f"LibreCAD subcommand '{subcmd}' is unavailable on this host.")

    main_exe = discover_librecad_binary()
    use_subcmd_arg = main_exe is not None and str(main_exe) == sub_exe and Path(sub_exe).stem.lower() != subcmd

    with SandboxedTempDir("struvo-lc-conv-") as work_dir:
        in_path = work_dir / safe_in
        out_path = work_dir / f"output.{ext}"
        in_path.write_bytes(dxf_bytes)
        args = [subcmd, "-o", str(out_path), str(in_path)] if use_subcmd_arg else ["-o", str(out_path), str(in_path)]
        res = run_sandboxed_subprocess(sub_exe, args, work_dir=work_dir)
        if res.returncode != 0 or not out_path.is_file():
            err = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"LibreCAD {subcmd} failed (exit {res.returncode}): {err[:400]}")
        validated_out = validate_output_file(out_path, trusted_root=work_dir)
        return {
            "engine_id": LIBRECAD_ENGINE_ID,
            "license": LIBRECAD_LICENSE,
            "subcommand": subcmd,
            "dwg_support": probe.dwg_support,
            "format": ext,
            "content": validated_out.read_bytes(),
        }


def convert_dwg_to_dxf_with_librecad(dwg_bytes: bytes, *, input_filename: str = "drawing.dwg") -> bytes:
    """Convert DWG to DXF only when LibreCAD DWGSUPPORT probe explicitly succeeded."""
    validate_input_bytes(dwg_bytes)
    safe_in = validate_safe_filename(input_filename)
    probe = probe_librecad()
    if not probe.available or not probe.dwg_support or not probe.binary_path:
        raise RuntimeError("LibreCAD DWGSUPPORT is not enabled on this host.")

    with SandboxedTempDir("struvo-lc-dwg-") as work_dir:
        in_path = work_dir / safe_in
        out_path = work_dir / "converted.dxf"
        in_path.write_bytes(dwg_bytes)
        res = run_sandboxed_subprocess(
            probe.binary_path,
            ["dwg2dxf", "-o", str(out_path), str(in_path)],
            work_dir=work_dir,
        )
        if res.returncode != 0 or not out_path.is_file():
            err = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"LibreCAD DWG conversion failed: {err[:300]}")
        return validate_output_file(out_path, trusted_root=work_dir).read_bytes()
