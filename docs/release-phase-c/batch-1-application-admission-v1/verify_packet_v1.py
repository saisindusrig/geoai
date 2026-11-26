"""Read-only verifier for Batch 1 admission packet; no target services."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile
import base64


def validate_frontend_lock(package_bytes, lock_bytes):
    package = json.loads(package_bytes)
    lock = json.loads(lock_bytes)
    if lock.get("lockfileVersion") != 3 or not isinstance(lock.get("packages"), dict):
        raise ValueError("Unsupported frontend lock")
    entries = lock["packages"]
    root = entries.get("")
    if (not isinstance(root, dict) or
            any(root.get(k) != package.get(k) for k in ("name", "version", "dependencies", "devDependencies"))):
        raise ValueError("Frontend lock root mismatch")
    if len(entries) < 2:
        raise ValueError("Empty frontend lock")
    for name, entry in entries.items():
        if name == "":
            continue
        if not name.startswith("node_modules/") or not isinstance(entry, dict):
            raise ValueError("Invalid frontend package entry")
        integrity = entry.get("integrity", "")
        if not isinstance(integrity, str) or not integrity.startswith("sha512-"):
            raise ValueError("Missing frontend package integrity")
        try:
            if len(base64.b64decode(integrity[7:], validate=True)) != 64:
                raise ValueError("Invalid frontend package integrity")
        except Exception as exc:
            raise ValueError("Invalid frontend package integrity") from exc
        if not entry.get("resolved", "").startswith("https://registry.npmjs.org/"):
            raise ValueError("Unapproved frontend package source")
    return len(entries)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inspect_archive(path, expected_sha, manifest_name, expected_rows):
    if sha(path) != expected_sha:
        raise ValueError("Archive hash mismatch")
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        names = [m.name for m in members]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate archive member")
        for m in members:
            p = PurePosixPath(m.name)
            if (not m.isfile() or p.is_absolute() or not m.name or "\\" in m.name
                    or ":" in m.name or any(x in {"", ".", ".."} for x in m.name.split("/"))):
                raise ValueError("Unsafe archive member")
        if manifest_name not in names:
            raise ValueError("Missing archive manifest")
        manifest_bytes = archive.extractfile(manifest_name).read()
        rows = json.loads(manifest_bytes)
        if len(rows) != expected_rows:
            raise ValueError("Incomplete archive manifest")
        declared = {r["path"] for r in rows}
        if len(declared) != len(rows) or set(names) != declared | {manifest_name}:
            raise ValueError("Archive set mismatch")
        for r in rows:
            if set(r) != {"path", "bytes", "sha256"}:
                raise ValueError("Malformed manifest row")
            b = archive.extractfile(r["path"]).read()
            if len(b) != r["bytes"] or hashlib.sha256(b).hexdigest() != r["sha256"]:
                raise ValueError("Archive member mismatch: " + r["path"])
    return hashlib.sha256(manifest_bytes).hexdigest()


def verify(root):
    root = Path(root)
    admission = json.loads((root / "ADMISSION.json").read_text())
    if admission.get("status") != "LOCAL_STATIC_ONLY" or admission.get("version") != "batch1-admission-v1":
        raise ValueError("Wrong admission record")
    if sha(root / "requirements.linux.lock") != admission["wheel_lock_sha256"] or sha(root / "NATIVE-LIBRARY-AUDIT.json") != admission["native_audit_sha256"]:
        raise ValueError("Native input pin mismatch")
    for key, count in (("application", 486), ("frontend", admission["frontend"]["members"])):
        record = admission[key]
        actual = inspect_archive(root / record["archive"], record["sha256"],
                                 record["manifest_member"], count)
        if actual != record["manifest_sha256"]:
            raise ValueError("Inner manifest hash mismatch")
    with tarfile.open(root / admission["frontend"]["archive"], "r:gz") as archive:
        package_bytes = archive.extractfile("frontend/package.json").read()
        lock_bytes = archive.extractfile("frontend/package-lock.json").read()
        validate_frontend_lock(package_bytes, lock_bytes)
        if sha(root / "FRONTEND-DEPENDENCIES.json") != admission["frontend"]["metadata_sha256"]:
            raise ValueError("Frontend metadata mismatch")
        metadata = json.loads((root / "FRONTEND-DEPENDENCIES.json").read_text())
        if metadata["package_sha256"] != hashlib.sha256(package_bytes).hexdigest() or metadata["lock_sha256"] != hashlib.sha256(lock_bytes).hexdigest():
            raise ValueError("Frontend package binding mismatch")
        lock = json.loads(lock_bytes)
        expected_records = [
            {"path": name, "version": value.get("version"), "resolved": value.get("resolved"), "integrity": value.get("integrity")}
            for name, value in sorted(lock["packages"].items()) if name
        ]
        if metadata["package_entries"] != len(lock["packages"]) or metadata["package_records"] != expected_records:
            raise ValueError("Frontend dependency metadata mismatch")
        required = {"frontend/package.json", "frontend/package-lock.json", "frontend/next.config.ts",
                    "frontend/scripts/sync-asset-catalogue.js", "frontend/scripts/copy-cesium.js",
                    "frontend/lib/asset-types.generated.json"}
        if not required.issubset(set(archive.getnames())):
            raise ValueError("Frontend build input missing")
        if any(n.startswith("frontend/public/cesium/") for n in archive.getnames()):
            raise ValueError("Generated Cesium bytes included")
        catalog = archive.extractfile("frontend/lib/asset-types.generated.json").read()
        if hashlib.sha256(catalog).hexdigest() != metadata["backend_asset_catalog_sha256"]:
            raise ValueError("Frontend catalog mismatch")
    with tarfile.open(root / admission["application"]["archive"], "r:gz") as archive:
        backend_catalog = archive.extractfile("backend/app/core/asset-types.json").read()
        if hashlib.sha256(backend_catalog).hexdigest() != metadata["backend_asset_catalog_sha256"]:
            raise ValueError("Backend/frontend catalog binding mismatch")
    sums = (root / "SHA256SUMS").read_text().splitlines()
    seen = set()
    for line in sums:
        digest, name = line.split("  ", 1)
        if name in seen or not (root / name).is_file() or sha(root / name) != digest:
            raise ValueError("Packet checksum mismatch")
        seen.add(name)
    if seen != {p.name for p in root.iterdir() if p.is_file()} - {"SHA256SUMS"}:
        raise ValueError("Incomplete packet checksums")
    return admission


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("packet", type=Path)
    print(json.dumps({"status": "PASS_LOCAL_STATIC", "version": verify(p.parse_args().packet)["version"]}))
