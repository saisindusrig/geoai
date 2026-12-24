"""Tests for Wave 3: Sandboxed External 2D CAD Adapters, Registry, Qualify & Ingestion Hardening."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import ezdxf
import pytest

from app.core.config import settings
from app.services.cad_2d import cadcraft_adapter, freecad_adapter, librecad_adapter, qcad_adapter, qualify, registry, sandbox
from app.services.cad_2d.registry import CadEngineUnavailableError, export_via_external_engine, get_engine_qualification_status
from app.services.cad_2d.sandbox import (
    MAX_SANDBOX_INPUT_BYTES,
    SandboxSecurityError,
    SandboxTimeoutError,
    SandboxedTempDir,
    build_scrubbed_env,
    run_sandboxed_subprocess,
    safe_rmtree,
    validate_executable_path,
    validate_input_bytes,
    validate_output_file,
    validate_safe_filename,
    validate_untrusted_path,
)
from app.services.cad_kernel.models import CadDocumentV1, Line2D
from app.services.ingestion.cad_2d_ingestor import ingest_dwg, ingest_dxf
from app.services.ingestion.gateway import _DWG_MAGIC_VERSIONS, _verify_magic_and_header
from app.services.ingestion.store import MAX_ATTACHMENT_BYTES


def _write_fake_cli(directory: Path, name: str, python_body: str) -> Path:
    """Create a cross-platform executable wrapper invoking sys.executable on a Python script."""
    directory.mkdir(parents=True, exist_ok=True)
    py_script = directory / f"{name}_impl.py"
    py_script.write_text(python_body, encoding="utf-8")
    if sys.platform == "win32":
        wrapper = directory / f"{name}.cmd"
        wrapper.write_text(f'@echo off\n"{sys.executable}" "{py_script}" %*\n', encoding="utf-8")
    else:
        wrapper = directory / name
        wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" "$@"\n', encoding="utf-8")
        wrapper.chmod(0o755)
    return wrapper


def _make_sample_dxf_bytes() -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((0.0, 0.0), (5.0, 0.0))
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# 1. F16: Sandbox Path Validation, Size Caps, Scrubbed Env, Timeout & Cleanup
# ---------------------------------------------------------------------------


def test_sandbox_rejects_traversal_nul_leading_dash_and_symlinks(tmp_path, monkeypatch):
    real_exe = _write_fake_cli(tmp_path / "bin", "ok_tool", "import sys; print('ok')")
    assert validate_executable_path(real_exe) == real_exe.resolve()

    # NUL byte
    with pytest.raises(SandboxSecurityError, match="NUL"):
        validate_untrusted_path("plan.dxf\x00.exe")
    with pytest.raises(SandboxSecurityError, match="NUL"):
        validate_executable_path(str(real_exe) + "\x00")

    # '..' path traversal
    with pytest.raises(SandboxSecurityError, match="\\.\\."):
        validate_untrusted_path("../secret.dxf")
    with pytest.raises(SandboxSecurityError, match="\\.\\."):
        validate_safe_filename("..")

    # Leading '-' filename
    with pytest.raises(SandboxSecurityError, match="-"):
        validate_safe_filename("-rf")
    with pytest.raises(SandboxSecurityError, match="-"):
        validate_untrusted_path(tmp_path / "--checkpoint-action=exec.dxf")

    # Symlink rejection (real OS symlink if allowed, plus symlink parent check)
    sym_dir = tmp_path / "sym_parent"
    sym_file = tmp_path / "sym_exe.cmd"
    try:
        sym_file.symlink_to(real_exe)
        with pytest.raises(SandboxSecurityError, match="Symlink"):
            validate_executable_path(sym_file)
        sym_dir.symlink_to(tmp_path / "bin", target_is_directory=True)
        with pytest.raises(SandboxSecurityError, match="symlink"):
            validate_executable_path(sym_dir / real_exe.name)
    except OSError:
        # Windows without Developer Mode: verify symlink detection directly via Path.is_symlink
        target = tmp_path / "bin" / "mock_link.cmd"
        target.write_text("@echo off\n", encoding="utf-8")
        orig_is_symlink = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == target else orig_is_symlink(self))
        with pytest.raises(SandboxSecurityError, match="Symlink"):
            validate_executable_path(target)


def test_sandbox_enforces_25mb_input_and_50mb_output_limits(tmp_path, monkeypatch):
    assert MAX_SANDBOX_INPUT_BYTES == 25 * 1024 * 1024
    validate_input_bytes(b"a" * 1024)
    with pytest.raises(SandboxSecurityError, match="25 MB"):
        validate_input_bytes(b"a" * (MAX_SANDBOX_INPUT_BYTES + 1))

    # Test output limit against configured cap
    monkeypatch.setattr(settings, "CAD_2D_MAX_OUTPUT_BYTES", 2048)
    out_ok = tmp_path / "ok.svg"
    out_ok.write_bytes(b"<svg/>")
    assert validate_output_file(out_ok, trusted_root=tmp_path) == out_ok.resolve()

    out_big = tmp_path / "too_big.svg"
    out_big.write_bytes(b"x" * 2049)
    with pytest.raises(SandboxSecurityError, match="exceeds maximum"):
        validate_output_file(out_big, trusted_root=tmp_path)


def test_sandbox_scrubs_secrets_and_isolates_fontconfig_and_qt(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini-key")
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "secret-google-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@prod/db")
    monkeypatch.setenv("APP_SECRET", "top-secret-jwt")
    monkeypatch.setenv("SECRET_KEY", "another-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")

    env_dumper = _write_fake_cli(
        tmp_path / "tools",
        "dump_env",
        "import json, os; print(json.dumps(dict(os.environ)))",
    )
    with SandboxedTempDir("struvo-test-env-") as work_dir:
        res = run_sandboxed_subprocess(env_dumper, [], work_dir=work_dir)
        assert res.returncode == 0
        child_env = json.loads(res.stdout.decode("utf-8"))
        for forbidden in (
            "GEMINI_API_KEY",
            "GOOGLE_AI_STUDIO_API_KEY",
            "DATABASE_URL",
            "APP_SECRET",
            "SECRET_KEY",
            "OPENAI_API_KEY",
            "AWS_SECRET_ACCESS_KEY",
        ):
            assert forbidden not in child_env
        assert child_env.get("QT_QPA_PLATFORM") == "offscreen"
        assert Path(child_env["FONTCONFIG_PATH"]).is_dir()
        assert (Path(child_env["FONTCONFIG_PATH"]) / "fonts.conf").is_file()
        assert str(work_dir) in child_env["HOME"]
        assert str(work_dir) in child_env["XDG_CONFIG_HOME"]


def test_sandbox_timeout_kills_process_tree_and_retry_safe_cleanup(tmp_path, monkeypatch):
    pid_file = tmp_path / "grandchild.pid"
    sleeper = _write_fake_cli(
        tmp_path / "tools",
        "tree_sleeper",
        f"""
import subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
Path({json.dumps(str(pid_file))}).write_text(str(child.pid), encoding="utf-8")
child.wait()
""",
    )
    with SandboxedTempDir("struvo-test-kill-") as work_dir:
        with pytest.raises(SandboxTimeoutError):
            run_sandboxed_subprocess(sleeper, [], work_dir=work_dir, timeout_s=1.0)

    assert pid_file.is_file()
    gc_pid = int(pid_file.read_text(encoding="utf-8").strip())
    # Give OS brief moment to reap killed process
    time.sleep(0.15)
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        _STILL_ACTIVE = 259
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, gc_pid)
        if h:
            try:
                exit_code = wintypes.DWORD(0)
                if k32.GetExitCodeProcess(h, ctypes.byref(exit_code)):
                    assert exit_code.value != _STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
    else:
        with pytest.raises(ProcessLookupError):
            os.kill(gc_pid, 0)

    # Retry-safe cleanup recovers from transient WinError 32 / PermissionError
    target_dir = tmp_path / "locked_dir"
    target_dir.mkdir()
    (target_dir / "file.txt").write_text("busy", encoding="utf-8")
    attempts = {"n": 0}
    orig_rmtree = shutil.rmtree

    def flaky_rmtree(p, *args, **kwargs):
        if kwargs.get("ignore_errors"):
            return orig_rmtree(p, *args, **kwargs)
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise PermissionError(32, "WinError 32 simulated lock")
        return orig_rmtree(p, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", flaky_rmtree)
    safe_rmtree(target_dir, retries=5, delay_s=0.01)
    assert attempts["n"] == 3
    assert not target_dir.exists()


def test_sandbox_linux_xvfb_wrapper(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(settings, "CAD_2D_ENABLE_XVFB_WRAP", True)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/xvfb-run" if name == "xvfb-run" else None)
    env = build_scrubbed_env(tmp_path, source_env={})
    wrapped = sandbox._maybe_wrap_xvfb(["/usr/bin/librecad", "--help"], env)
    assert wrapped[:2] == ["/usr/bin/xvfb-run", "-a"]


# ---------------------------------------------------------------------------
# 2. F15: All 4 Adapters (CADCraft, FreeCAD 1.0+, LibreCAD, QCAD CE/Pro)
# ---------------------------------------------------------------------------


def test_cadcraft_adapter_version_pin_license_and_conversion(tmp_path, monkeypatch):
    cc_good = _write_fake_cli(
        tmp_path / "cc_good",
        "cadcraft-cli",
        """
import sys
from pathlib import Path
args = sys.argv[1:]
if args == ["info"]:
    print("cadcraft-cli 0.22.1")
elif len(args) == 4 and args[:3] == ["run", "--cmd", "audit"]:
    assert Path(args[3]).is_file()
    print("AUDIT OK")
elif len(args) == 3 and args[0] == "convert":
    in_p = Path(args[1])
    out_p = Path(args[2])
    assert in_p.is_file()
    if out_p.suffix == ".svg":
        out_p.write_text("<svg xmlns='http://www.w3.org/2000/svg'><line x1='0' y1='0' x2='5' y2='0'/></svg>", encoding="utf-8")
    else:
        out_p.write_bytes(in_p.read_bytes())
else:
    sys.stderr.write(f"Unexpected args: {args}\\n")
    sys.exit(2)
""",
    )
    monkeypatch.setattr(settings, "CADCRAFT_CLI_PATH", str(cc_good))
    monkeypatch.setattr(settings, "CADCRAFT_PINNED_VERSION_SPEC", ">=0.18,<1.0")

    probe = cadcraft_adapter.probe_cadcraft()
    assert probe.available is True
    assert probe.version == "0.22.1"
    assert probe.version_ok is True
    assert "MPL-2.0" in probe.license and "acadrust" in probe.license

    dxf_bytes = _make_sample_dxf_bytes()
    val = cadcraft_adapter.validate_dxf_with_cadcraft(dxf_bytes)
    assert val["valid"] is True
    assert "acadrust" in val["license"]

    svg_res = cadcraft_adapter.convert_with_cadcraft(dxf_bytes, input_filename="plan.dxf", target_ext="svg")
    assert svg_res["engine_id"] == "cadcraft"
    assert b"<svg" in svg_res["content"]

    # Version outside >=0.18,<1.0 must fail qualification cleanly
    cc_old = _write_fake_cli(tmp_path / "cc_old", "cadcraft-cli", "print('cadcraft-cli 0.17.0')")
    monkeypatch.setattr(settings, "CADCRAFT_CLI_PATH", str(cc_old))
    bad_probe = cadcraft_adapter.probe_cadcraft()
    assert bad_probe.available is False
    assert bad_probe.version_ok is False


def test_freecad_adapter_uses_techdraw_project_ex_and_never_drawing_or_gui(tmp_path, monkeypatch):
    # Inspect generated script contract directly
    script = freecad_adapter.build_techdraw_hlr_script(config_json_path=tmp_path / "cfg.json")
    assert "TechDraw.projectEx" in script
    for grp in freecad_adapter.TECHDRAW_HLR_GROUPS:
        assert grp in script
    assert "import Drawing" not in script
    assert "TechDrawGui" not in script

    captured_script = tmp_path / "captured_freecad_script.py"
    fc_fake = _write_fake_cli(
        tmp_path / "fc",
        "freecadcmd",
        f"""
import json, re, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    print("FreeCAD 1.0.0 Revision: 39109")
    sys.exit(0)
script_p = Path(args[0])
script_txt = script_p.read_text(encoding="utf-8")
Path({json.dumps(str(captured_script))}).write_text(script_txt, encoding="utf-8")
m = re.search(r'cfg_path\\s*=\\s*(".*?")', script_txt)
cfg = json.loads(Path(json.loads(m.group(1))).read_text(encoding="utf-8"))
out_p = Path(cfg["output_path"])
if cfg["target_ext"] == "svg":
    out_p.write_text("<svg xmlns='http://www.w3.org/2000/svg'><path d='M0 0 L5 0'/></svg>", encoding="utf-8")
elif cfg["target_ext"] == "fcstd":
    out_p.write_bytes(b"PK\\x03\\x04FAKE_FCSTD")
else:
    out_p.write_bytes(b"0\\nSECTION\\n2\\nENTITIES\\n0\\nENDSEC\\n0\\nEOF\\n")
""",
    )
    monkeypatch.setattr(settings, "FREECAD_CMD_PATH", str(fc_fake))
    probe = freecad_adapter.probe_freecad()
    assert probe.available is True
    assert probe.version == "1.0.0"
    assert "LGPL" in probe.license

    hlr_res = freecad_adapter.project_step_to_hlr(b"ISO-10303-21;END-ISO-10303-21;", target_ext="svg")
    assert b"<svg" in hlr_res["content"]
    executed = captured_script.read_text(encoding="utf-8")
    assert "TechDraw.projectEx" in executed
    assert "TechDrawGui" not in executed
    assert "import Drawing" not in executed

    fcstd_res = freecad_adapter.export_dxf_to_fcstd(_make_sample_dxf_bytes())
    assert fcstd_res["content"].startswith(b"PK\x03\x04")


def test_librecad_adapter_individual_subcommand_and_dwgsupport_probes(tmp_path, monkeypatch):
    # Case 1: Only dxf2svg works and DWGSUPPORT=OFF -> DWG is False, SVG is True, PDF/PNG False
    lc_no_dwg = _write_fake_cli(
        tmp_path / "lc1",
        "librecad",
        """
import sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--help"] or args == ["--version"] or args == ["--dwgsupport"]:
    print("LibreCAD 2.2.0 DWGSUPPORT=OFF")
    sys.exit(0)
if args[0] == "dxf2svg":
    if "--help" in args:
        print("Usage: dxf2svg -o out.svg in.dxf")
        sys.exit(0)
    out_p = Path(args[args.index("-o") + 1])
    out_p.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    sys.exit(0)
sys.exit(1)
""",
    )
    monkeypatch.setattr(settings, "LIBRECAD_PATH", str(lc_no_dwg))
    monkeypatch.setattr(shutil, "which", lambda cmd: None)
    p1 = librecad_adapter.probe_librecad()
    assert p1.available is True
    assert p1.dwg_support is False
    assert "svg" in p1.supported_formats
    assert "pdf" not in p1.supported_formats
    assert "dwg" not in p1.supported_formats

    svg_res = librecad_adapter.convert_dxf_with_librecad(_make_sample_dxf_bytes(), target_ext="svg")
    assert b"<svg" in svg_res["content"]
    with pytest.raises(RuntimeError, match="DWGSUPPORT"):
        librecad_adapter.convert_dwg_to_dxf_with_librecad(b"AC1032" + b"\x00" * 64)

    # Case 2: DWGSUPPORT=ON enables DWG conversion
    sample_dxf = _make_sample_dxf_bytes()
    lc_with_dwg = _write_fake_cli(
        tmp_path / "lc2",
        "librecad",
        f"""
import sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--dwgsupport"] or args == ["--help"]:
    print("LibreCAD 2.2.0 DWGSUPPORT=ON")
    sys.exit(0)
if args[0] == "dxf2pdf":
    if "--help" in args:
        print("Usage: dxf2pdf")
        sys.exit(0)
    Path(args[args.index("-o") + 1]).write_bytes(b"%PDF-1.4\\n")
    sys.exit(0)
if args[0] == "dwg2dxf":
    Path(args[args.index("-o") + 1]).write_bytes({sample_dxf!r})
    sys.exit(0)
sys.exit(1)
""",
    )
    monkeypatch.setattr(settings, "LIBRECAD_PATH", str(lc_with_dwg))
    p2 = librecad_adapter.probe_librecad()
    assert p2.available is True
    assert p2.dwg_support is True
    assert "dwg" in p2.supported_formats
    dxf_out = librecad_adapter.convert_dwg_to_dxf_with_librecad(b"AC1032" + b"\x00" * 64)
    assert b"SECTION" in dxf_out


def test_qcad_adapter_ce_json_autostart_and_pro_hard_gate(tmp_path, monkeypatch):
    seen_args_file = tmp_path / "qcad_args.json"
    qcad_fake = _write_fake_cli(
        tmp_path / "qcad",
        "qcad",
        f"""
import json, re, sys
from pathlib import Path
args = sys.argv[1:]
Path({json.dumps(str(seen_args_file))}).write_text(json.dumps(args), encoding="utf-8")
if "-autostart" in args:
    js_path = Path(args[args.index("-autostart") + 1])
    js_txt = js_path.read_text(encoding="utf-8")
    m = re.search(r'new QFile\\((".*?")\\)', js_txt)
    cfg = json.loads(Path(json.loads(m.group(1))).read_text(encoding="utf-8"))
    Path(cfg["output_path"]).write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    sys.exit(0)
if args[0] in ("dwg2pdf", "dwg2svg", "dwg2bmp"):
    out_p = Path(args[args.index("-o") + 1])
    out_p.write_bytes(b"%PDF-1.4\\n")
    sys.exit(0)
sys.exit(1)
""",
    )
    monkeypatch.setattr(settings, "QCAD_CMD_PATH", str(qcad_fake))
    monkeypatch.setattr(settings, "QCAD_PRO_LICENSED", False)

    probe_ce = qcad_adapter.probe_qcad()
    assert probe_ce.available is True
    assert probe_ce.pro_licensed is False
    assert "dwg" not in probe_ce.supported_formats
    assert "GPL" in probe_ce.license

    ce_res = qcad_adapter.run_qcad_ce_autostart(_make_sample_dxf_bytes(), target_ext="svg")
    assert b"<svg" in ce_res["content"]
    invoked_args = json.loads(seen_args_file.read_text(encoding="utf-8"))
    assert invoked_args[:3] == ["-no-gui", "-allow-multiple-instances", "-autostart"]
    assert invoked_args[3].endswith("qcad_autostart.js")

    # Pro commands hard-gated when QCAD_PRO_LICENSED=False
    with pytest.raises(PermissionError, match="QCAD_PRO_LICENSED"):
        qcad_adapter.run_qcad_pro_command(
            b"AC1032" + b"\x00" * 64,
            subcommand="dwg2pdf",
            input_filename="plan.dwg",
            output_filename="plan.pdf",
        )

    # Unlocked when QCAD_PRO_LICENSED=True
    monkeypatch.setattr(settings, "QCAD_PRO_LICENSED", True)
    probe_pro = qcad_adapter.probe_qcad()
    assert probe_pro.pro_licensed is True
    assert "dwg" in probe_pro.supported_formats
    pro_res = qcad_adapter.run_qcad_pro_command(
        b"AC1032" + b"\x00" * 64,
        subcommand="dwg2pdf",
        input_filename="plan.dwg",
        output_filename="plan.pdf",
    )
    assert pro_res["content"].startswith(b"%PDF-")


# ---------------------------------------------------------------------------
# 3. Registry & Qualification Runner (Honest 503 + Auto-Skip Uninstalled BYO)
# ---------------------------------------------------------------------------


def test_registry_and_qualify_honest_503_when_external_absent(monkeypatch, capsys):
    for attr in ("CADCRAFT_CLI_PATH", "FREECAD_CMD_PATH", "LIBRECAD_PATH", "QCAD_CMD_PATH"):
        monkeypatch.setattr(settings, attr, "")
    monkeypatch.setattr(shutil, "which", lambda cmd: None)

    status = get_engine_qualification_status()
    by_id = {e["engine_id"]: e for e in status["engines"]}
    assert by_id["ezdxf"]["available"] is True and by_id["ezdxf"]["builtin"] is True
    assert by_id["reportlab"]["available"] is True and by_id["reportlab"]["builtin"] is True
    assert by_id["struvocivil-svg"]["available"] is True and by_id["struvocivil-svg"]["builtin"] is True
    for ext_id in ("cadcraft", "freecad", "librecad", "qcad"):
        assert by_id[ext_id]["available"] is False
        assert by_id[ext_id]["status"] == "unavailable"

    doc = CadDocumentV1(entities=[Line2D(entity_id="l1", start=(0.0, 0.0), end=(4.0, 0.0))])
    with pytest.raises(CadEngineUnavailableError) as exc_info:
        export_via_external_engine(doc, ext="dwg")
    assert exc_info.value.status_code == 503
    assert exc_info.value.detail["code"] == "CAD_ENGINE_UNAVAILABLE"
    assert isinstance(exc_info.value.detail["available_engines"], list)

    with pytest.raises(CadEngineUnavailableError) as exc_unknown:
        export_via_external_engine(doc, ext="svg", preferred_engine="nonexistent_engine")
    assert exc_unknown.value.status_code == 503
    assert isinstance(exc_unknown.value.detail["available_engines"], list)

    rc = qualify.main(["--json"])
    assert rc == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["builtin_ready"] is True
    corpus_rows = {r["engine_id"]: r for r in captured["golden_corpus"]}
    corpus = {k: v["status"] for k, v in corpus_rows.items()}
    assert corpus["ezdxf"] == "passed"
    assert corpus["reportlab"] == "passed"
    assert corpus["struvocivil-svg"] == "passed"
    assert corpus["cadcraft"] == "skipped_unavailable"
    assert corpus_rows["cadcraft"]["skip_code"] == "SKIPPED_NO_BINARY"
    assert corpus["freecad"] == "skipped_unavailable"
    assert corpus["librecad"] == "skipped_unavailable"
    assert corpus["qcad"] == "skipped_unavailable"


# ---------------------------------------------------------------------------
# 4. Ingestion Gateway (AC1012/AC1014 + 25 MB Limit) & cad_2d_ingestor Wiring
# ---------------------------------------------------------------------------


def test_gateway_accepts_ac1012_ac1014_and_ingestor_wires_qualified_engines(tmp_path, monkeypatch):
    assert MAX_ATTACHMENT_BYTES == 25 * 1024 * 1024
    assert b"AC1012" in _DWG_MAGIC_VERSIONS
    assert b"AC1014" in _DWG_MAGIC_VERSIONS

    for magic in (b"AC1012", b"AC1014", b"AC1015", b"AC1032"):
        _verify_magic_and_header(".dwg", magic + b"\x00" * 32)

    # Clear all converters -> ingest_dwg quarantines AC1012 cleanly
    for attr in ("CADCRAFT_CLI_PATH", "LIBRECAD_PATH"):
        monkeypatch.setattr(settings, attr, "")
    for env_key in ("ODA_FILE_CONVERTER_PATH", "LIBREDWG_DWG2DXF_PATH"):
        monkeypatch.delenv(env_key, raising=False)
    monkeypatch.setattr(shutil, "which", lambda cmd: None)

    dwg_raw = b"AC1012" + b"\x00" * 64
    sha = hashlib.sha256(dwg_raw).hexdigest()
    q_sum = ingest_dwg(dwg_raw, attachment_id="att_r13", filename="r13.dwg", sha256=sha)
    assert q_sum.quarantined is True
    assert q_sum.extracted_facts["dwg_version"] == "AC1012"

    # Wire valid DXF bytes returned by fake qualified cadcraft-cli for DWG ingestion
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_line((0.0, 0.0), (6000.0, 0.0), dxfattribs={"layer": "GRID"})
    msp.add_line((0.0, 0.0), (0.0, 8000.0), dxfattribs={"layer": "GRID"})
    buf = io.StringIO()
    doc.write(buf)
    valid_dxf_bytes = buf.getvalue().replace("\n", "\r\n").encode("utf-8")

    cc_dwg = _write_fake_cli(
        tmp_path / "cc_dwg",
        "cadcraft-cli",
        f"""
import sys
from pathlib import Path
args = sys.argv[1:]
if args == ["info"]:
    print("cadcraft-cli 0.22.1")
elif len(args) == 3 and args[0] == "convert":
    assert Path(args[1]).is_file()
    Path(args[2]).write_bytes({valid_dxf_bytes!r})
else:
    sys.exit(2)
""",
    )
    monkeypatch.setattr(settings, "CADCRAFT_CLI_PATH", str(cc_dwg))
    ok_sum = ingest_dwg(dwg_raw, attachment_id="att_r13_ok", filename="r13.dwg", sha256=sha)
    assert ok_sum.quarantined is False
    assert ok_sum.detected_format == "dwg"
    assert ok_sum.extracted_facts["dwg_version"] == "AC1012"
    assert ok_sum.extracted_facts["dwg_converter"] == "cadcraft"
    assert ok_sum.extracted_facts["bounds_m"]["span_x_m"] == pytest.approx(6.0, abs=1e-6)
    assert ok_sum.extracted_facts["bounds_m"]["span_y_m"] == pytest.approx(8.0, abs=1e-6)

    # ezdxf DXF ingestor remains primary and untouched
    dxf_sum = ingest_dxf(valid_dxf_bytes, attachment_id="att_dxf", filename="plan.dxf", sha256=hashlib.sha256(valid_dxf_bytes).hexdigest())
    assert dxf_sum.quarantined is False
    assert dxf_sum.detected_format == "dxf"
    assert dxf_sum.extracted_facts["bounds_m"]["span_x_m"] == pytest.approx(6.0, abs=1e-6)
