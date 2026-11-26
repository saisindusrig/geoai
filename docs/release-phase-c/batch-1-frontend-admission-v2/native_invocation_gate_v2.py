"""Review-only direct native-probe binding; never accepts a caller PASS file.

The future launcher must call this inside its own admitted systemd service, before
releasing suites. This module does not itself qualify a host or run suites.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

HERE = Path(__file__).resolve().parent
ADMISSION = HERE.parent / "batch-1-application-admission-v1"
CLOSURE = HERE.parent / "batch-1-dependency-closure-v1"
PROBE = ADMISSION / "native_dependency_probe_v1.py"
GATE = CLOSURE / "native_probe_result_gate_v1.py"
AUDIT = ADMISSION / "NATIVE-LIBRARY-AUDIT.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, expected):
    data = path.read_bytes()
    if digest(data) != expected:
        raise RuntimeError("Admitted native input changed: " + path.name)
    return data


def run_bound_probe(evidence_dir, *, unit, systemctl_show, python=sys.executable):
    """Capture probe output and semantic result in one owned invocation.

    `systemctl_show` is injected only for disposable local tests. A future
    launcher must supply a direct, checked `systemctl show <own unit>` call.
    """
    if sys.flags.optimize:
        raise RuntimeError("Optimized Python is not admitted")
    expected = json.loads((HERE / "NATIVE-BINDING-PINS.json").read_text())
    probe_bytes = pinned(PROBE, expected["probe_sha256"])
    pinned(GATE, expected["gate_sha256"])
    pinned(AUDIT, expected["audit_sha256"])
    if not unit or not unit.startswith("batch1-qualification-") or not unit.endswith(".service"):
        raise RuntimeError("Unadmitted launcher unit")
    props = systemctl_show(unit)
    invocation = props.get("InvocationID", "")
    cgroup = props.get("ControlGroup", "")
    pid = props.get("MainPID", "")
    if (len(invocation) != 32 or any(c not in "0123456789abcdef" for c in invocation.lower())
            or pid != str(os.getpid()) or not cgroup.startswith("/system.slice/" + unit)):
        raise RuntimeError("Launcher systemd identity mismatch")
    cgroup_self = Path("/proc/self/cgroup").read_text()
    if cgroup not in cgroup_self:
        raise RuntimeError("Launcher outside registered cgroup")
    evidence_dir = Path(evidence_dir)
    if evidence_dir.exists() or evidence_dir.is_symlink():
        raise RuntimeError("Evidence directory must be new")
    evidence_dir.mkdir(mode=0o700)
    if evidence_dir.stat().st_mode & 0o077:
        raise RuntimeError("Evidence directory is not private")
    attempt = uuid.uuid4().hex
    command = [python, "-B", str(PROBE), "--audit", str(AUDIT)]
    process = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, timeout=900, check=False)
    raw = process.stdout
    result = {"status": "BLOCKED"}
    try:
        if len(raw) > 8_000_000:
            raise ValueError("Probe output too large")
        payload = json.loads(raw)
        spec = importlib.util.spec_from_file_location("admitted_native_gate", GATE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.accept(payload, process.returncode)
    except (ValueError, TypeError, KeyError, UnicodeError, OSError) as exc:
        result = {"status": "BLOCKED", "error_type": type(exc).__name__}
    record = {"attempt": attempt, "unit": unit, "invocation_id": invocation,
              "cgroup": cgroup, "main_pid": int(pid),
              "probe_sha256": digest(probe_bytes), "probe_exit": process.returncode,
              "stdout_sha256": digest(raw), "stderr_sha256": digest(process.stderr),
              "semantic": result}
    for name, content in (("probe.stdout", raw), ("probe.stderr", process.stderr),
                          ("receipt.json", (json.dumps(record, sort_keys=True) + "\n").encode())):
        path = evidence_dir / name
        with path.open("xb") as output:
            os.chmod(path, 0o600)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
    if result.get("status") != "PROBE_EVIDENCE_ACCEPTED_ONLY":
        raise RuntimeError("Native semantic gate rejected direct probe capture")
    return record
