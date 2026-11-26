"""Read-only Cesium/catalogue check for an approved isolated frontend tree."""
import argparse
import hashlib
import json
from pathlib import Path


def files(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Missing/linked asset root")
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Linked asset")
        if path.is_file():
            result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def check(frontend, backend, phase):
    frontend = Path(frontend)
    backend = Path(backend)
    package = json.loads((frontend / "package.json").read_text())
    lock = json.loads((frontend / "package-lock.json").read_text())
    cesium_version = lock["packages"]["node_modules/cesium"]["version"]
    if cesium_version != "1.142.0" or package["dependencies"]["cesium"] != "^1.142.0":
        raise ValueError("Unexpected Cesium pin")
    installed = json.loads((frontend / "node_modules/cesium/package.json").read_text())
    if installed.get("version") != cesium_version:
        raise ValueError("Cesium package version mismatch")
    catalog = (backend / "app/core/asset-types.json").read_bytes()
    generated = (frontend / "lib/asset-types.generated.json").read_bytes()
    if catalog != generated:
        raise ValueError("Generated asset catalogue mismatch")
    source = files(frontend / "node_modules/cesium/Build/Cesium")
    if "Cesium.js" not in source or len(source) < 2:
        raise ValueError("Cesium package assets unavailable")
    destination = frontend / "public/cesium"
    if phase == "before":
        if destination.exists() or destination.is_symlink():
            raise ValueError("Cesium destination must be absent before copy")
    elif phase == "after":
        if files(destination) != source:
            raise ValueError("Generated Cesium bytes differ from pinned package")
    else:
        raise ValueError("Invalid phase")
    return {"status": "PASS_ASSET_BYTES_ONLY", "phase": phase, "cesium_version": cesium_version,
            "asset_files": len(source), "catalog_sha256": hashlib.sha256(catalog).hexdigest()}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--frontend", type=Path, required=True)
    p.add_argument("--backend", type=Path, required=True)
    p.add_argument("--phase", choices=("before", "after"), required=True)
    args = p.parse_args()
    try:
        print(json.dumps(check(args.frontend, args.backend, args.phase), sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error_type": type(exc).__name__}))
        raise SystemExit(2)
