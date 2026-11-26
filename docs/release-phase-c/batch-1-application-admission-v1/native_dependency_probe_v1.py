"""Future read-only Ubuntu probe. Stdout JSON only; never installs or starts services.

Invoke with the admitted CPython 3.12 venv and --audit pointing at the separately
hash-verified Batch 1 native-library-audit.json. This is not a suite runner.
"""
import argparse
import ctypes
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

sys.dont_write_bytecode = True

SONAMES = (
    "ld-linux-x86-64.so.2", "libc.so.6", "libdl.so.2", "libexpat.so.1",
    "libgcc_s.so.1", "libm.so.6", "libpthread.so.0", "libresolv.so.2",
    "librt.so.1", "libstdc++.so.6", "libz.so.1",
)
IMPORTS = (
    "_cffi_backend", "charset_normalizer", "cryptography", "ezdxf", "fiona",
    "fontTools", "google_crc32c", "greenlet", "grpc", "hiredis", "httptools",
    "markupsafe", "msgpack", "numpy", "pandas", "PIL", "google.protobuf",
    "psycopg2", "pydantic_core", "pyogrio", "pyproj", "rasterio", "scipy",
    "shapely", "sqlalchemy", "uvloop", "watchfiles", "websockets", "yaml",
)
AUDIT_SHA256 = "64f452b4d344e2d7cdb1b0d6ffde642c286b39c9986b0c6a45a8a8ffa7f50eb7"


def command(argv):
    proc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, timeout=30, check=False)
    return {"exit": proc.returncode, "stdout": proc.stdout[:16000],
            "stderr": proc.stderr[:2000], "not_found": "not found" in proc.stdout,
            "unexpected_opt_resolution": "/opt/_internal/" in proc.stdout,
            "stdout_sha256": hashlib.sha256(proc.stdout.encode()).hexdigest(),
            "stdout_bytes": len(proc.stdout.encode())}


def probe(audit_path):
    report = {"status": "PENDING_GENUINE_UBUNTU", "host": platform.platform(),
              "python": sys.version.split()[0], "checks": {}}
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12):
        return report
    release = dict(line.split("=", 1) for line in Path("/etc/os-release").read_text().splitlines() if "=" in line)
    if release.get("ID", "").strip('"') != "ubuntu" or release.get("VERSION_ID", "").strip('"') != "24.04":
        return report
    if os.geteuid() == 0 or sys.prefix == sys.base_prefix:
        report["status"] = "BLOCKED_NONISOLATED_TARGET"
        return report
    audit_bytes = Path(audit_path).read_bytes()
    report["audit_sha256"] = hashlib.sha256(audit_bytes).hexdigest()
    if not AUDIT_SHA256 or report["audit_sha256"] != AUDIT_SHA256:
        report["status"] = "BLOCKED_AUDIT_PIN"
        return report
    audit = json.loads(audit_bytes)
    if len(audit["native_objects"]) != 357 or set(audit["external_sonames"]) != set(SONAMES):
        report["status"] = "BLOCKED_AUDIT_SHAPE"
        return report
    failures = []
    for name in SONAMES:
        try:
            lib = ctypes.CDLL(name)
            report["checks"]["soname:" + name] = {"loaded": True, "name": lib._name}
        except OSError as exc:
            report["checks"]["soname:" + name] = {"loaded": False, "error_type": type(exc).__name__}
            failures.append("soname:" + name)
    for name in IMPORTS:
        try:
            module = importlib.import_module(name)
            report["checks"]["import:" + name] = {"imported": True, "file": getattr(module, "__file__", None)}
        except Exception as exc:
            report["checks"]["import:" + name] = {"imported": False, "error_type": type(exc).__name__}
            failures.append("import:" + name)
    installed = []
    for item in audit["native_objects"]:
        wheel = item["wheel"]
        dist_name = wheel.split("-")[0].replace("_", "-")
        try:
            path = Path(importlib.metadata.distribution(dist_name).locate_file(item["member"]))
            if not path.is_file():
                raise FileNotFoundError(path.name)
            installed.append(path)
        except Exception as exc:
            failures.append("object:" + item["member"])
    report["checks"]["installed_elf_objects"] = len(installed)
    linkage_failures = []
    linkage_records = []
    for path in installed:
        result = command(["/usr/bin/ldd", "-v", str(path)])
        linkage_records.append({"path": str(path), "exit": result["exit"],
            "not_found": result["not_found"], "unexpected_opt_resolution": result["unexpected_opt_resolution"],
            "stdout_sha256": result["stdout_sha256"], "stdout_bytes": result["stdout_bytes"]})
        if result["exit"] or result["not_found"] or result["unexpected_opt_resolution"]:
            linkage_failures.append(str(path))
    report["checks"]["elf_linkage"] = {"checked": len(installed), "failures": linkage_failures,
                                        "records": linkage_records}
    if linkage_failures:
        failures.append("elf_linkage")
    scipy = next((p for p in installed if p.name.startswith("cython_special.") and "scipy" in p.parts), None)
    if scipy is None:
        failures.append("scipy_runpath")
    else:
        dynamic = command(["/usr/bin/readelf", "-d", str(scipy)])
        linkage = command(["/usr/bin/ldd", "-v", str(scipy)])
        report["checks"]["scipy_runpath"] = dynamic
        report["checks"]["scipy_linkage"] = linkage
        expected_runpath = "/opt/_internal/cpython-3.12.11/lib/python3.12/site-packages/scipy_openblas32/lib"
        if (dynamic["exit"] or expected_runpath not in dynamic["stdout"] or linkage["exit"]
                or linkage["not_found"] or linkage["unexpected_opt_resolution"]):
            failures.append("scipy_linkage")
    try:
        import pyproj, rasterio, fiona, shapely, pyogrio
        from pyproj import Transformer
        if os.environ.get("PROJ_NETWORK", "OFF").upper() != "OFF":
            failures.append("proj_network")
        transform = Transformer.from_crs(4326, 32643, always_xy=True).transform(77.5946, 12.9716)
        report["checks"]["gis"] = {
            "proj": pyproj.proj_version_str, "proj_data": pyproj.datadir.get_data_dir(),
            "rasterio_gdal": rasterio.__gdal_version__, "fiona_gdal": fiona.__gdal_version__,
            "pyogrio_gdal": pyogrio.__gdal_version__, "geos": shapely.geos_version_string,
            "transform": transform,
        }
    except Exception as exc:
        failures.append("gis")
        report["checks"]["gis"] = {"error_type": type(exc).__name__}
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        pdfmetrics.registerFont(TTFont("AdmissionDejaVu", str(font)))
        report["checks"]["font"] = {"file": str(font),
            "sha256": hashlib.sha256(font.read_bytes()).hexdigest(), "registered": True}
    except Exception as exc:
        failures.append("font")
        report["checks"]["font"] = {"registered": False, "error_type": type(exc).__name__}
    report["failures"] = failures
    report["status"] = "PASS_NATIVE_PROBE_ONLY" if not failures else "FAIL_NATIVE_PROBE"
    report["qualification"] = "PENDING_SEVEN_SUITES_AND_SIGNED_PACKAGE_ADMISSION"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, required=True)
    result = probe(parser.parse_args().audit)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["status"] in {"PASS_NATIVE_PROBE_ONLY", "PENDING_GENUINE_UBUNTU"} else 2)
