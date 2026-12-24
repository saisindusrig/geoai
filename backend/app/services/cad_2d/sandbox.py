"""Cross-platform subprocess sandbox for BYO external CAD CLI engines (F16)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Mapping, Sequence

from app.core.config import settings

MAX_SANDBOX_INPUT_BYTES: int = 25 * 1024 * 1024  # 26,214,400 bytes (25 MB)
DEFAULT_MAX_SANDBOX_OUTPUT_BYTES: int = 50 * 1024 * 1024  # 52,428,800 bytes (50 MB)

_SAFE_ENV_ALLOWLIST: frozenset[str] = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "OS",
        "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS",
    }
)

_SENSITIVE_ENV_PREFIXES: tuple[str, ...] = (
    "GEMINI_",
    "GOOGLE_",
    "OPENAI_",
    "ANTHROPIC_",
    "AWS_",
    "AZURE_",
    "GCP_",
    "FIREBASE_",
    "S3_",
    "STRIPE_",
    "SENTRY_",
    "DATABASE_",
    "REDIS_",
    "APP_SECRET",
    "SECRET_",
    "JWT_",
    "MAPBOX_",
    "CESIUM_",
    "OLLAMA_",
)

_SYSTEM_SYMLINK_EXCEPTIONS: frozenset[str] = frozenset(
    {
        "/bin",
        "/sbin",
        "/lib",
        "/lib64",
        "/var/run",
        "/tmp",
        "/var/tmp",
    }
)


class SandboxSecurityError(ValueError):
    """Raised when path, filename, size, or environment validation fails."""


class SandboxTimeoutError(TimeoutError):
    """Raised when a sandboxed CAD subprocess exceeds its timeout budget."""


@dataclass(frozen=True)
class SandboxExecutionResult:
    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool
    command: list[str]
    duration_s: float


def _max_output_bytes(override: int | None = None) -> int:
    if override is not None:
        return int(override)
    cfg = int(getattr(settings, "CAD_2D_MAX_OUTPUT_BYTES", DEFAULT_MAX_SANDBOX_OUTPUT_BYTES) or DEFAULT_MAX_SANDBOX_OUTPUT_BYTES)
    return max(1024, cfg)


def _check_no_nul_or_traversal(raw_value: str, label: str) -> None:
    if not raw_value or not isinstance(raw_value, str):
        raise SandboxSecurityError(f"{label} must be a non-empty string.")
    if "\x00" in raw_value:
        raise SandboxSecurityError(f"{label} contains forbidden NUL byte.")
    normalized = raw_value.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if ".." in parts:
        raise SandboxSecurityError(f"{label} contains forbidden '..' path traversal segment.")


def _check_no_untrusted_symlinks(path: Path, *, trusted_root: Path | None = None) -> None:
    if path.is_symlink():
        raise SandboxSecurityError(f"Symlink path rejected for security: {path}")
    stop_resolved = trusted_root.resolve() if trusted_root is not None else None
    cur = path.parent
    while cur != cur.parent:
        if stop_resolved is not None:
            try:
                if cur.resolve() == stop_resolved:
                    break
            except OSError:
                pass
        cur_str = cur.as_posix()
        if cur_str not in _SYSTEM_SYMLINK_EXCEPTIONS and cur.is_symlink():
            raise SandboxSecurityError(f"Untrusted symlink parent component rejected: {cur}")
        cur = cur.parent


def validate_safe_filename(filename: str) -> str:
    """Validate a single filename (no path separators, no NULs, no '..', no leading '-')."""
    _check_no_nul_or_traversal(filename, "filename")
    if "/" in filename or "\\" in filename:
        raise SandboxSecurityError(f"Filename must not contain path separators: {filename!r}")
    if filename.startswith("-"):
        raise SandboxSecurityError(f"Filename must not start with '-': {filename!r}")
    if filename in (".", ".."):
        raise SandboxSecurityError(f"Invalid filename: {filename!r}")
    return filename


def validate_untrusted_path(
    raw_path: str | Path,
    *,
    trusted_root: Path | None = None,
    must_exist: bool = False,
    allow_leading_dash: bool = False,
) -> Path:
    """Validate an untrusted file path against traversal, NULs, leading '-', and symlinks."""
    raw_str = str(raw_path)
    _check_no_nul_or_traversal(raw_str, "path")
    candidate = Path(raw_str)
    if not allow_leading_dash and candidate.name.startswith("-"):
        raise SandboxSecurityError(f"Path filename must not start with '-': {candidate.name!r}")
    _check_no_untrusted_symlinks(candidate, trusted_root=trusted_root)

    if must_exist:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise SandboxSecurityError(f"Path does not exist or cannot be resolved: {candidate}") from exc
    else:
        resolved = candidate.resolve(strict=False)

    if trusted_root is not None:
        root_resolved = trusted_root.resolve(strict=False)
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise SandboxSecurityError(f"Path '{resolved}' escapes trusted root '{root_resolved}'.") from exc
    return resolved


def validate_executable_path(
    raw_path: str | Path,
    *,
    trusted_root: Path | None = None,
) -> Path:
    """Strictly validate an external CAD executable path (resolve, file, executable, no symlinks)."""
    raw_str = str(raw_path).strip()
    _check_no_nul_or_traversal(raw_str, "executable_path")
    candidate = Path(raw_str)
    if candidate.name.startswith("-"):
        raise SandboxSecurityError(f"Executable filename must not start with '-': {candidate.name!r}")
    _check_no_untrusted_symlinks(candidate, trusted_root=trusted_root)

    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise SandboxSecurityError(f"Executable path does not exist: {raw_str}") from exc

    if not resolved.is_file():
        raise SandboxSecurityError(f"Executable path is not a regular file: {resolved}")
    if not os.access(resolved, os.X_OK):
        raise SandboxSecurityError(f"Executable path lacks execute permission: {resolved}")
    return resolved


def validate_work_dir_containment(path: str | Path, *, work_dir: Path, must_exist: bool = False) -> Path:
    """Ensure a file path is strictly contained inside the sandboxed work_dir without symlinks or traversal."""
    return validate_untrusted_path(path, trusted_root=work_dir, must_exist=must_exist)


def validate_input_bytes(data: bytes, *, max_bytes: int = MAX_SANDBOX_INPUT_BYTES) -> bytes:
    """Enforce input size <= 25 MB (26,214,400 bytes)."""
    if len(data) > max_bytes:
        raise SandboxSecurityError(
            f"Sandbox input size ({len(data)} bytes) exceeds maximum allowed {max_bytes} bytes (25 MB)."
        )
    return data


def validate_input_file(path: str | Path, *, trusted_root: Path | None = None, max_bytes: int = MAX_SANDBOX_INPUT_BYTES) -> Path:
    """Validate an input file path and enforce <= 25 MB size cap."""
    resolved = validate_untrusted_path(path, trusted_root=trusted_root, must_exist=True)
    if not resolved.is_file():
        raise SandboxSecurityError(f"Sandbox input path is not a file: {resolved}")
    size = resolved.stat().st_size
    if size > max_bytes:
        raise SandboxSecurityError(
            f"Sandbox input file '{resolved.name}' ({size} bytes) exceeds maximum {max_bytes} bytes (25 MB)."
        )
    return resolved


def validate_output_file(
    path: str | Path,
    *,
    trusted_root: Path | None = None,
    max_bytes: int | None = None,
) -> Path:
    """Validate an output file path and enforce <= 50 MB (CAD_2D_MAX_OUTPUT_BYTES) cap."""
    cap = _max_output_bytes(max_bytes)
    resolved = validate_untrusted_path(path, trusted_root=trusted_root, must_exist=True)
    if not resolved.is_file():
        raise SandboxSecurityError(f"Sandbox output path is not a file: {resolved}")
    size = resolved.stat().st_size
    if size > cap:
        raise SandboxSecurityError(
            f"Sandbox output file '{resolved.name}' ({size} bytes) exceeds maximum {cap} bytes."
        )
    return resolved


def _ensure_isolated_fontconfig(work_dir: Path) -> Path:
    fc_dir = work_dir / ".fontconfig"
    fc_dir.mkdir(parents=True, exist_ok=True)
    conf_path = fc_dir / "fonts.conf"
    if not conf_path.exists():
        cache_dir = fc_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        conf_path.write_text(
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
            "<fontconfig>\n"
            f"  <cachedir>{cache_dir.as_posix()}</cachedir>\n"
            "</fontconfig>\n",
            encoding="utf-8",
        )
    return fc_dir


def build_scrubbed_env(
    work_dir: Path,
    *,
    source_env: Mapping[str, str] | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build a strict allowlisted child environment with zero secrets and isolated Qt/Fontconfig paths."""
    src = source_env if source_env is not None else os.environ
    env: dict[str, str] = {}
    for key, val in src.items():
        ukey = key.upper()
        if any(ukey.startswith(pref) for pref in _SENSITIVE_ENV_PREFIXES):
            continue
        if ukey in _SAFE_ENV_ALLOWLIST:
            env[key] = val

    home_dir = work_dir / ".sandbox_home"
    xdg_cfg = home_dir / ".config"
    xdg_cache = home_dir / ".cache"
    xdg_data = home_dir / ".local" / "share"
    tmp_dir = work_dir / ".tmp"
    for d in (home_dir, xdg_cfg, xdg_cache, xdg_data, tmp_dir):
        d.mkdir(parents=True, exist_ok=True)

    fc_dir = _ensure_isolated_fontconfig(work_dir)
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    env["XDG_CONFIG_HOME"] = str(xdg_cfg)
    env["XDG_CACHE_HOME"] = str(xdg_cache)
    env["XDG_DATA_HOME"] = str(xdg_data)
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)
    env["TMPDIR"] = str(tmp_dir)
    env["FONTCONFIG_PATH"] = str(fc_dir)
    env["FONTCONFIG_FILE"] = str(fc_dir / "fonts.conf")
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_LOGGING_RULES"] = "*.debug=false;qt.qpa.*=false"

    if extra_env:
        for k, v in extra_env.items():
            uk = k.upper()
            if any(uk.startswith(pref) for pref in _SENSITIVE_ENV_PREFIXES):
                raise SandboxSecurityError(f"Refusing to pass sensitive env var '{k}' to child process.")
            env[k] = v

    return env


def safe_rmtree(path: Path, *, retries: int = 6, delay_s: float = 0.08) -> None:
    """Retry-safe directory cleanup handling Windows WinError 32 / PermissionError gracefully."""
    if not path.exists():
        return
    for attempt in range(retries):
        try:
            shutil.rmtree(path)
            return
        except (PermissionError, OSError):
            if attempt < retries - 1:
                time.sleep(delay_s * (attempt + 1))
    shutil.rmtree(path, ignore_errors=True)


class SandboxedTempDir:
    """Context manager creating an isolated work dir with retry-safe Windows WinError 32 cleanup."""

    def __init__(self, prefix: str = "struvo-cad2d-") -> None:
        self._prefix = prefix
        self.path: Path | None = None

    def __enter__(self) -> Path:
        self.path = Path(tempfile.mkdtemp(prefix=self._prefix)).resolve()
        return self.path

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.path is not None:
            safe_rmtree(self.path)


# ---------------------------------------------------------------------------
# Windows Job Object helpers (KILL_ON_JOB_CLOSE)
# ---------------------------------------------------------------------------

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200


if sys.platform == "win32":

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.c_uint32),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint32),
            ("SchedulingClass", ctypes.c_uint32),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL


def _create_kill_on_close_job() -> int | None:
    if sys.platform != "win32":
        return None
    try:
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = _kernel32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            _kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def _kill_process_tree(proc: subprocess.Popen[bytes], job_handle: int | None) -> None:
    if sys.platform == "win32":
        if job_handle is not None:
            try:
                _kernel32.TerminateJobObject(wintypes.HANDLE(job_handle), 1)
            except Exception:
                pass
        if proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=5,
                    shell=False,
                    check=False,
                )
            except Exception:
                pass
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
    else:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def _maybe_wrap_xvfb(cmd: list[str], env: Mapping[str, str]) -> list[str]:
    if not sys.platform.startswith("linux"):
        return cmd
    if not bool(getattr(settings, "CAD_2D_ENABLE_XVFB_WRAP", True)):
        return cmd
    if env.get("DISPLAY"):
        return cmd
    xvfb = shutil.which("xvfb-run")
    if not xvfb:
        return cmd
    return [xvfb, "-a", *cmd]


def run_sandboxed_subprocess(
    executable: str | Path,
    args: Sequence[str],
    *,
    work_dir: Path,
    timeout_s: float | None = None,
    extra_env: Mapping[str, str] | None = None,
    max_output_bytes: int | None = None,
    trusted_exe_root: Path | None = None,
    allow_xvfb: bool = True,
) -> SandboxExecutionResult:
    """Execute an external CAD binary in a scrubbed, process-tree-isolated sandbox."""
    if not work_dir.is_dir() or work_dir.is_symlink():
        raise SandboxSecurityError(f"Sandbox work_dir must be a real existing directory: {work_dir}")
    resolved_work_dir = work_dir.resolve(strict=True)
    exe_path = validate_executable_path(executable, trusted_root=trusted_exe_root)
    for arg in args:
        if "\x00" in str(arg):
            raise SandboxSecurityError("Subprocess argument contains forbidden NUL byte.")

    eff_timeout = float(timeout_s if timeout_s is not None else getattr(settings, "CAD_2D_SUBPROCESS_TIMEOUT_S", 45) or 45)
    if eff_timeout <= 0 or not (eff_timeout < 3600):
        raise SandboxSecurityError(f"Invalid sandbox timeout_s={eff_timeout!r}; must be in (0, 3600).")
    cap_bytes = _max_output_bytes(max_output_bytes)
    env = build_scrubbed_env(resolved_work_dir, extra_env=extra_env)

    cmd = [str(exe_path), *[str(a) for a in args]]
    if allow_xvfb:
        cmd = _maybe_wrap_xvfb(cmd, env)

    t0 = time.monotonic()
    job_handle: int | None = _create_kill_on_close_job() if sys.platform == "win32" else None
    popen_kwargs: dict[str, object] = {
        "cwd": str(resolved_work_dir),
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "shell": False,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = _CREATE_NEW_PROCESS_GROUP | _CREATE_BREAKAWAY_FROM_JOB
    else:
        popen_kwargs["start_new_session"] = True

    proc: subprocess.Popen[bytes] | None = None
    try:
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
        except PermissionError:
            # Parent job may disallow CREATE_BREAKAWAY_FROM_JOB; fall back to CREATE_NEW_PROCESS_GROUP.
            if sys.platform == "win32":
                popen_kwargs["creationflags"] = _CREATE_NEW_PROCESS_GROUP
                proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
            else:
                raise

        if sys.platform == "win32" and job_handle is not None:
            try:
                assigned = _kernel32.AssignProcessToJobObject(
                    wintypes.HANDLE(job_handle),
                    wintypes.HANDLE(int(proc._handle)),
                )
                if not assigned:
                    # Nested job without breakaway on older Windows; taskkill /T still cleans tree.
                    pass
            except Exception:
                pass

        try:
            stdout, stderr = proc.communicate(timeout=eff_timeout)
        except subprocess.TimeoutExpired:
            _kill_process_tree(proc, job_handle)
            try:
                stdout, stderr = proc.communicate(timeout=3)
            except Exception:
                stdout, stderr = b"", b""
            raise SandboxTimeoutError(
                f"Sandboxed process '{exe_path.name}' timed out after {eff_timeout:.1f}s and its process tree was terminated."
            )

        if len(stdout) > cap_bytes:
            raise SandboxSecurityError(
                f"Sandboxed stdout ({len(stdout)} bytes) exceeded maximum {cap_bytes} bytes."
            )
        if len(stderr) > cap_bytes:
            stderr = stderr[:cap_bytes]

        return SandboxExecutionResult(
            returncode=int(proc.returncode or 0),
            stdout=stdout,
            stderr=stderr,
            timed_out=False,
            command=cmd,
            duration_s=round(time.monotonic() - t0, 4),
        )
    finally:
        if proc is not None and proc.poll() is None:
            _kill_process_tree(proc, job_handle)
        if sys.platform == "win32" and job_handle is not None:
            try:
                _kernel32.CloseHandle(wintypes.HANDLE(job_handle))
            except Exception:
                pass
