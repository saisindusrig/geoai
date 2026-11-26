"""Build a new local admission packet from authenticated, immutable inputs.

Run only in this new candidate directory. No services, network or installers.
"""
import hashlib
import gzip
import io
import json
from pathlib import Path
import tarfile

from verify_packet_v1 import validate_frontend_lock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT / "docs/release-phase-c/batch-1/bundle"
BASE_SHA = "23a3a9c91bb85b11d8e3259ebc11c8d2e85bbc64ada694bf497598f54772be1e"
BASE_MANIFEST_SHA = "cce35b53044a691d921d2519dc70056a41bb09eb938545d63eb0a97c011328fd"
OVERLAY = ["database.py", "fixtures.py", "runner.py", "suites.py", "test_preparation.py"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def row(name, data):
    return {"path": name, "bytes": len(data), "sha256": digest(data)}


def write_tar(path, files):
    if path.exists():
        raise RuntimeError("Candidate output already exists")
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as out:
                for name, data in sorted(files.items()):
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o644
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    out.addfile(info, io.BytesIO(data))


def source_files():
    archive_path = BASE / "struvocivil-linux-application-source.tar.gz"
    if digest(archive_path.read_bytes()) != BASE_SHA:
        raise RuntimeError("Historical archive hash mismatch")
    manifest_bytes = (BASE / "source-manifest.json").read_bytes()
    if digest(manifest_bytes) != BASE_MANIFEST_SHA:
        raise RuntimeError("Historical manifest hash mismatch")
    rows = json.loads(manifest_bytes)
    if len(rows) != 484 or sum(x["path"].startswith("backend/") for x in rows) != 458:
        raise RuntimeError("Unexpected historical source set")
    files = {}
    with tarfile.open(archive_path, "r:gz") as archive:
        if archive.extractfile("qualification/source-manifest.json").read() != manifest_bytes:
            raise RuntimeError("Internal manifest mismatch")
        for r in rows:
            name = r["path"]
            member = archive.getmember(name)
            if not member.isfile() or name in files:
                raise RuntimeError("Unexpected source member")
            data = archive.extractfile(member).read()
            if row(name, data) != r:
                raise RuntimeError("Historical member mismatch")
            files[name] = data
    for name in OVERLAY:
        rel = "scripts/linux_qualification/" + name
        files[rel] = (ROOT / rel).read_bytes()
    files["scripts/linux_qualification/owned_process.py"] = (ROOT / "scripts/linux_qualification/owned_process.py").read_bytes()
    files["scripts/linux_qualification/qualified_runner_v1.py"] = (HERE / "qualified_runner_v1.py").read_bytes()
    if len(files) != 486:
        raise RuntimeError("Candidate source set size mismatch")
    manifest = json.dumps([row(n, b) for n, b in sorted(files.items())], indent=2).encode() + b"\n"
    files["qualification/source-manifest.json"] = manifest
    return files, manifest


FRONT_DIRS = ("app", "components", "hooks", "lib", "stores", "scripts", "e2e", "public")
FRONT_ROOT = ("package.json", "package-lock.json", "next.config.ts", "postcss.config.mjs",
              "eslint.config.mjs", "eslint.workflow.config.mjs", "playwright.config.ts",
              "playwright.beta.config.ts", "vitest.config.ts", "vitest.setup.ts",
              "saved-results-test-guard.cjs")


def frontend_files():
    front = ROOT / "frontend"
    files = {}
    for dirname in FRONT_DIRS:
        directory = front / dirname
        for p in directory.rglob("*"):
            if p.is_symlink():
                raise RuntimeError("Linked frontend input")
            if not p.is_file():
                continue
            rel = p.relative_to(front).as_posix()
            if rel.startswith("public/cesium/") or "node_modules" in p.parts:
                continue  # Prebuild regenerates Cesium from the admitted npm package.
            if any(part.startswith(".env") for part in p.parts):
                raise RuntimeError("Protected frontend input")
            files["frontend/" + rel] = p.read_bytes()
    for name in FRONT_ROOT:
        files["frontend/" + name] = (front / name).read_bytes()
    for p in front.glob("tsconfig*.json"):
        files["frontend/" + p.name] = p.read_bytes()
    for p in front.glob("vitest*.mjs"):
        files["frontend/" + p.name] = p.read_bytes()
    package = files["frontend/package.json"]
    lock = files["frontend/package-lock.json"]
    count = validate_frontend_lock(package, lock)
    catalog = (ROOT / "backend/app/core/asset-types.json").read_bytes()
    if files["frontend/lib/asset-types.generated.json"] != catalog:
        raise RuntimeError("Frontend catalogue differs from backend source")
    metadata = {
        "status": "STATIC_LOCK_ONLY", "lockfile_version": 3, "package_entries": count,
        "package_sha256": digest(package), "lock_sha256": digest(lock),
        "backend_asset_catalog_sha256": digest(catalog),
        "node_version": "PENDING_EXACT_PIN", "npm_version": "PENDING_EXACT_PIN",
        "cesium_public_assets": "GENERATE_FROM_PINNED_PACKAGE_AT_BUILD_AND_VERIFY",
        "package_records": [
            {"path": name, "version": v.get("version"), "resolved": v.get("resolved"), "integrity": v.get("integrity")}
            for name, v in sorted(json.loads(lock)["packages"].items()) if name
        ],
    }
    manifest = json.dumps([row(n, b) for n, b in sorted(files.items())], indent=2).encode() + b"\n"
    files["frontend/ADMISSION-MANIFEST.json"] = manifest
    return files, manifest, metadata


def main():
    source, source_manifest = source_files()
    frontend, frontend_manifest, metadata = frontend_files()
    source_path = HERE / "application-source-v1.tar.gz"
    frontend_path = HERE / "frontend-source-v1.tar.gz"
    write_tar(source_path, source)
    write_tar(frontend_path, frontend)
    metadata_bytes = json.dumps(metadata, indent=2).encode() + b"\n"
    (HERE / "FRONTEND-DEPENDENCIES.json").write_bytes(metadata_bytes)
    admission = {
        "version": "batch1-admission-v1", "status": "LOCAL_STATIC_ONLY",
        "historical_source_sha256": BASE_SHA, "historical_manifest_sha256": BASE_MANIFEST_SHA,
        "wheel_lock_sha256": "288aa4e43e05779f20a59d53009dcf449b582c26f1c707d3ea54986778fd8dd1",
        "native_audit_sha256": "64f452b4d344e2d7cdb1b0d6ffde642c286b39c9986b0c6a45a8a8ffa7f50eb7",
        "harness_selection": "authenticated archive plus five live safety revisions, owned_process and strict wrapper",
        "application": {"archive": source_path.name, "sha256": digest(source_path.read_bytes()),
                        "manifest_member": "qualification/source-manifest.json", "manifest_sha256": digest(source_manifest)},
        "frontend": {"archive": frontend_path.name, "sha256": digest(frontend_path.read_bytes()),
                     "manifest_member": "frontend/ADMISSION-MANIFEST.json", "manifest_sha256": digest(frontend_manifest),
                     "members": len(frontend) - 1, "metadata_sha256": digest(metadata_bytes)},
        "native_runtime": "PENDING_GENUINE_UBUNTU", "seven_suites": "PENDING_GENUINE_UBUNTU",
    }
    (HERE / "ADMISSION.json").write_text(json.dumps(admission, indent=2) + "\n")


if __name__ == "__main__":
    main()
