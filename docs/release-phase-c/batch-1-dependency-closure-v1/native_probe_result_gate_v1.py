"""Read-only semantic gate for a future captured native probe result.

An exit code of zero alone is never native evidence. This gate accepts only
the complete PASS_NATIVE_PROBE_ONLY shape and still does not approve suites.
"""
import argparse
import json
from pathlib import Path

AUDIT_SHA256 = "64f452b4d344e2d7cdb1b0d6ffde642c286b39c9986b0c6a45a8a8ffa7f50eb7"
SONAMES = {"ld-linux-x86-64.so.2", "libc.so.6", "libdl.so.2", "libexpat.so.1",
           "libgcc_s.so.1", "libm.so.6", "libpthread.so.0", "libresolv.so.2",
           "librt.so.1", "libstdc++.so.6", "libz.so.1"}
IMPORTS = {"_cffi_backend", "charset_normalizer", "cryptography", "ezdxf", "fiona",
           "fontTools", "google_crc32c", "greenlet", "grpc", "hiredis", "httptools",
           "markupsafe", "msgpack", "numpy", "pandas", "PIL", "google.protobuf",
           "psycopg2", "pydantic_core", "pyogrio", "pyproj", "rasterio", "scipy",
           "shapely", "sqlalchemy", "uvloop", "watchfiles", "websockets", "yaml"}


def accept(result, process_exit):
    if process_exit != 0 or not isinstance(result, dict) or result.get("status") != "PASS_NATIVE_PROBE_ONLY":
        raise ValueError("Native probe status or process exit is not PASS")
    if result.get("audit_sha256") != AUDIT_SHA256 or not str(result.get("python", "")).startswith("3.12."):
        raise ValueError("Native probe target or audit pin mismatch")
    if result.get("failures") != [] or result.get("qualification") != "PENDING_SEVEN_SUITES_AND_SIGNED_PACKAGE_ADMISSION":
        raise ValueError("Native probe failure or qualification boundary mismatch")
    checks = result.get("checks")
    if not isinstance(checks, dict):
        raise ValueError("Missing native checks")
    for soname in SONAMES:
        if checks.get("soname:" + soname, {}).get("loaded") is not True:
            raise ValueError("Missing SONAME evidence")
    for module in IMPORTS:
        if checks.get("import:" + module, {}).get("imported") is not True:
            raise ValueError("Missing wheel import evidence")
    linkage = checks.get("elf_linkage", {})
    if (checks.get("installed_elf_objects") != 357 or linkage.get("checked") != 357
            or linkage.get("failures") != [] or len(linkage.get("records", [])) != 357):
        raise ValueError("Incomplete ELF linkage evidence")
    for row in linkage["records"]:
        if row.get("exit") != 0 or row.get("not_found") is not False or row.get("unexpected_opt_resolution") is not False:
            raise ValueError("Bad ELF linkage")
    scipy = checks.get("scipy_linkage", {})
    dynamic = checks.get("scipy_runpath", {})
    if (scipy.get("exit") != 0 or scipy.get("not_found") is not False
            or scipy.get("unexpected_opt_resolution") is not False or dynamic.get("exit") != 0
            or "/opt/_internal/cpython-3.12.11/lib/python3.12/site-packages/scipy_openblas32/lib" not in dynamic.get("stdout", "")):
        raise ValueError("SciPy RUNPATH or resolution not proven")
    gis = checks.get("gis", {})
    if not all(gis.get(x) for x in ("proj", "proj_data", "rasterio_gdal", "fiona_gdal", "pyogrio_gdal", "geos", "transform")):
        raise ValueError("GIS data or version evidence absent")
    if checks.get("font", {}).get("registered") is not True or not checks["font"].get("sha256"):
        raise ValueError("Font evidence absent")
    return {"status": "PROBE_EVIDENCE_ACCEPTED_ONLY", "native_qualification": "PENDING",
            "signed_packages": "PENDING", "seven_suites": "PENDING"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--probe-json", type=Path, required=True)
    p.add_argument("--probe-exit-code", type=int, required=True)
    args = p.parse_args()
    try:
        print(json.dumps(accept(json.loads(args.probe_json.read_text()), args.probe_exit_code), sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error_type": type(exc).__name__}))
        raise SystemExit(2)
