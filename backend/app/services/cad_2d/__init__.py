"""Capability-qualified, process-isolated external 2D CAD engine adapters."""

from __future__ import annotations

from app.services.cad_2d.registry import (
    CadEngineUnavailableError,
    export_via_external_engine,
    get_engine_qualification_status,
)
from app.services.cad_2d.sandbox import (
    MAX_SANDBOX_INPUT_BYTES,
    SandboxExecutionResult,
    SandboxSecurityError,
    SandboxTimeoutError,
    build_scrubbed_env,
    run_sandboxed_subprocess,
    safe_rmtree,
    validate_executable_path,
    validate_input_bytes,
    validate_output_file,
    validate_safe_filename,
)

__all__ = [
    "CadEngineUnavailableError",
    "MAX_SANDBOX_INPUT_BYTES",
    "SandboxExecutionResult",
    "SandboxSecurityError",
    "SandboxTimeoutError",
    "build_scrubbed_env",
    "export_via_external_engine",
    "get_engine_qualification_status",
    "run_sandboxed_subprocess",
    "safe_rmtree",
    "validate_executable_path",
    "validate_input_bytes",
    "validate_output_file",
    "validate_safe_filename",
]
