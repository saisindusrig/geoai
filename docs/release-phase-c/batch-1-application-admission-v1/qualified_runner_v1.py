"""Fail-closed entrypoint for the separately admitted Batch 1 source set.

Use only from the sealed candidate source root. Native --run remains subject to
separate approval; this module performs no qualification work on import.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

EXPECTED_ROWS = 486  # Original 484, plus owned_process and this entrypoint.


def verify_tree(root: Path, manifest: Path, expected_sha256: str) -> int:
    root = root.resolve(strict=True)
    if manifest.resolve(strict=True) != root / "qualification/source-manifest.json":
        raise RuntimeError("Noncanonical source manifest")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise RuntimeError("Malformed admitted manifest digest")
    data = manifest.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise RuntimeError("Admitted source manifest mismatch")
    rows = json.loads(data)
    if not isinstance(rows, list) or len(rows) != EXPECTED_ROWS:
        raise RuntimeError("Incomplete source manifest")
    declared = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}:
            raise RuntimeError("Malformed source row")
        rel = row["path"]
        if (not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel
                or rel.startswith("/") or any(x in {"", ".", ".."} for x in rel.split("/"))
                or any(x.startswith(".env") or x in {".git", "node_modules", "storage", "dev.db"}
                       for x in rel.split("/"))):
            raise RuntimeError("Unsafe source path")
        if rel in declared or rel == "qualification/source-manifest.json":
            raise RuntimeError("Duplicate/self source row")
        declared.add(rel)
        p = root / rel
        if p.is_symlink() or not p.is_file() or p.resolve() != p:
            raise RuntimeError("Missing/linked source member: " + rel)
        data = p.read_bytes()
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise RuntimeError("Source member mismatch: " + rel)
    actual = set()
    for p in root.rglob("*"):
        if p.is_symlink():
            raise RuntimeError("Linked source path")
        if p.is_file():
            actual.add(p.relative_to(root).as_posix())
    if actual != declared | {"qualification/source-manifest.json"}:
        raise RuntimeError("Missing or extra source file")
    return len(rows)


def main() -> int:
    if sys.flags.optimize:
        raise RuntimeError("Optimized Python disables qualification assertions")
    gate = argparse.ArgumentParser(add_help=False)
    gate.add_argument("--admitted-manifest-sha256", required=True)
    args, remaining = gate.parse_known_args()
    root = Path(__file__).resolve().parents[2]
    manifest = root / "qualification/source-manifest.json"
    verify_tree(root, manifest, args.admitted_manifest_sha256)
    # The original runner independently checks every declared source hash.
    # Its normal --run gate and native dependency checks remain in force.
    sys.argv = [str(root / "scripts/linux_qualification/runner.py"),
                "--manifest", str(manifest), *remaining]
    module_path = root / "scripts/linux_qualification/runner.py"
    spec = importlib.util.spec_from_file_location("admitted_runtime_runner", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error_type": type(exc).__name__}))
        raise SystemExit(2)
