"""CADCraft CLI adapter (MIT OR Apache-2.0; transitive acadrust MPL-2.0) (F15)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
from typing import Any

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from app.core.config import settings
from app.services.cad_2d.sandbox import (
    SandboxSecurityError,
    SandboxedTempDir,
    run_sandboxed_subprocess,
    validate_executable_path,
    validate_input_bytes,
    validate_output_file,
    validate_safe_filename,
    validate_work_dir_containment,
)

CADCRAFT_ENGINE_ID = "cadcraft"
CADCRAFT_LABEL = "CADCraft CLI"
CADCRAFT_LICENSE = "MIT OR Apache-2.0 (transitive acadrust: MPL-2.0)"
CADCRAFT_TRANSITIVE_NOTICES: tuple[str, ...] = ("acadrust: MPL-2.0",)

_SEMVER_RE = re.compile(r"(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)")


@dataclass(frozen=True)
class CadCraftProbeResult:
    available: bool
    binary_path: str | None
    version: str | None
    version_ok: bool
    pinned_spec: str
    supported_formats: tuple[str, ...]
    license: str
    reason: str | None = None


def discover_cadcraft_binary() -> Path | None:
    """Discover cadcraft-cli via settings.CADCRAFT_CLI_PATH or PATH (shutil.which only)."""
    configured = (getattr(settings, "CADCRAFT_CLI_PATH", "") or "").strip()
    if configured:
        try:
            return validate_executable_path(configured)
        except SandboxSecurityError:
            return None
    for name in ("cadcraft-cli", "cadcraft"):
        found = shutil.which(name)
        if found:
            try:
                return validate_executable_path(found)
            except SandboxSecurityError:
                return None
    return None


def parse_cadcraft_version(output_text: str) -> str | None:
    match = _SEMVER_RE.search(output_text or "")
    if not match:
        return None
    return match.group(1)


def check_cadcraft_version_spec(version_str: str | None, spec_str: str | None = None) -> bool:
    if not version_str:
        return False
    spec_text = (spec_str or getattr(settings, "CADCRAFT_PINNED_VERSION_SPEC", ">=0.18,<1.0") or ">=0.18,<1.0").strip()
    try:
        ver = Version(version_str.split("+")[0].split("-")[0])
        spec = SpecifierSet(spec_text)
        return ver in spec
    except (InvalidVersion, InvalidSpecifier):
        return False


def probe_cadcraft() -> CadCraftProbeResult:
    spec_text = (getattr(settings, "CADCRAFT_PINNED_VERSION_SPEC", ">=0.18,<1.0") or ">=0.18,<1.0").strip()
    exe = discover_cadcraft_binary()
    if exe is None:
        return CadCraftProbeResult(
            available=False,
            binary_path=None,
            version=None,
            version_ok=False,
            pinned_spec=spec_text,
            supported_formats=(),
            license=CADCRAFT_LICENSE,
            reason="cadcraft-cli binary not configured or found on PATH.",
        )

    try:
        with SandboxedTempDir("struvo-cc-probe-") as work_dir:
            res = run_sandboxed_subprocess(exe, ["info"], work_dir=work_dir, timeout_s=10)
        text = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace").strip()
        if res.returncode != 0:
            return CadCraftProbeResult(
                available=False,
                binary_path=str(exe),
                version=None,
                version_ok=False,
                pinned_spec=spec_text,
                supported_formats=(),
                license=CADCRAFT_LICENSE,
                reason=f"cadcraft-cli info exited with code {res.returncode}: {text[:200]}",
            )
        ver = parse_cadcraft_version(text)
        ver_ok = check_cadcraft_version_spec(ver, spec_text)
        if not ver_ok:
            return CadCraftProbeResult(
                available=False,
                binary_path=str(exe),
                version=ver,
                version_ok=False,
                pinned_spec=spec_text,
                supported_formats=(),
                license=CADCRAFT_LICENSE,
                reason=f"cadcraft-cli version {ver!r} does not satisfy pinned spec '{spec_text}'.",
            )
        return CadCraftProbeResult(
            available=True,
            binary_path=str(exe),
            version=ver,
            version_ok=True,
            pinned_spec=spec_text,
            supported_formats=("dxf", "dwg", "svg", "png", "pdf"),
            license=CADCRAFT_LICENSE,
            reason=None,
        )
    except Exception as exc:
        return CadCraftProbeResult(
            available=False,
            binary_path=str(exe),
            version=None,
            version_ok=False,
            pinned_spec=spec_text,
            supported_formats=(),
            license=CADCRAFT_LICENSE,
            reason=f"cadcraft-cli probe failed: {exc}",
        )


def validate_dxf_with_cadcraft(dxf_bytes: bytes, *, filename: str = "input.dxf") -> dict[str, Any]:
    validate_input_bytes(dxf_bytes)
    safe_name = validate_safe_filename(filename)
    probe = probe_cadcraft()
    if not probe.available or not probe.binary_path:
        raise RuntimeError(probe.reason or "CADCraft CLI is unavailable.")

    with SandboxedTempDir("struvo-cc-val-") as work_dir:
        in_path = validate_work_dir_containment(work_dir / safe_name, work_dir=work_dir)
        in_path.write_bytes(dxf_bytes)
        res = run_sandboxed_subprocess(probe.binary_path, ["run", "--cmd", "audit", str(in_path)], work_dir=work_dir)
        out_text = res.stdout.decode("utf-8", errors="replace").strip()
        err_text = res.stderr.decode("utf-8", errors="replace").strip()
        return {
            "engine_id": CADCRAFT_ENGINE_ID,
            "license": CADCRAFT_LICENSE,
            "version": probe.version,
            "valid": res.returncode == 0,
            "returncode": res.returncode,
            "stdout": out_text[:4000],
            "stderr": err_text[:2000],
        }


def convert_with_cadcraft(
    raw_bytes: bytes,
    *,
    input_filename: str,
    target_ext: str,
) -> dict[str, Any]:
    validate_input_bytes(raw_bytes)
    safe_in = validate_safe_filename(input_filename)
    norm_ext = validate_safe_filename(f"output.{target_ext.lower().lstrip('.')}")
    ext_only = norm_ext.rsplit(".", 1)[-1]
    if ext_only not in ("dxf", "dwg", "svg", "png", "pdf"):
        raise ValueError(f"Unsupported CADCraft target format '.{ext_only}'.")

    probe = probe_cadcraft()
    if not probe.available or not probe.binary_path:
        raise RuntimeError(probe.reason or "CADCraft CLI is unavailable.")

    with SandboxedTempDir("struvo-cc-conv-") as work_dir:
        in_path = validate_work_dir_containment(work_dir / safe_in, work_dir=work_dir)
        out_path = validate_work_dir_containment(work_dir / norm_ext, work_dir=work_dir)
        in_path.write_bytes(raw_bytes)
        res = run_sandboxed_subprocess(
            probe.binary_path,
            ["convert", str(in_path), str(out_path)],
            work_dir=work_dir,
        )
        if res.returncode != 0 or not out_path.is_file():
            err_msg = (res.stderr or res.stdout).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"CADCraft convert failed (exit {res.returncode}): {err_msg[:400]}")
        validated_out = validate_output_file(out_path, trusted_root=work_dir)
        return {
            "engine_id": CADCRAFT_ENGINE_ID,
            "license": CADCRAFT_LICENSE,
            "version": probe.version,
            "format": ext_only,
            "content": validated_out.read_bytes(),
        }
