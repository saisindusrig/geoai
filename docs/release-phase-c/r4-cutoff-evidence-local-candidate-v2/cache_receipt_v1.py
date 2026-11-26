"""Read-only 169-DEB evidence builder; requires separately authenticated index rows.

This module performs no work at import and has no native CLI in this review packet.
The query callback must invoke real /usr/bin/dpkg-deb on a future admitted VM.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys


ALLOWED_ORIGINS = frozenset({"ubuntu-noble", "ubuntu-noble-updates", "ubuntu-noble-security",
                             "pgdg-noble-pgdg", "redis-noble"})


class CacheEvidenceFailure(ValueError):
    pass


def need(value, message):
    if not value:
        raise CacheEvidenceFailure(message)


def hex64(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def regular_under(root: Path, rel: str, require_root: bool) -> Path:
    path = PurePosixPath(rel)
    need(not path.is_absolute() and ".." not in path.parts and "\\" not in rel
         and str(path) == rel and len(path.parts) == 4
         and path.parts[:3] == ("solver", "cache", "archives")
         and path.name.endswith(".deb"), "unsafe cache member")
    root = Path(root)
    need(root.is_dir() and not root.is_symlink(), "unsafe cache root")
    current = root
    for part in path.parts:
        current = current / part
        mode = current.lstat()
        need(not stat.S_ISLNK(mode.st_mode), "linked cache member")
        need(mode.st_uid == 0 if require_root else True, "untrusted cache owner")
        need(mode.st_mode & 0o022 == 0 if require_root else True, "writable cache member")
    item = current.lstat()
    need(stat.S_ISREG(item.st_mode) and item.st_nlink == 1, "nonregular/hardlinked cache DEB")
    return current


def capture(records: list, signed_index_rows: dict, root: Path, dpkg_query,
            require_root: bool = False) -> dict:
    """Return a full record only after every pinned byte and identity check succeeds.

    signed_index_rows is path -> identity, origin, signed index digests and byte pins.
    It must be created from separately verified InRelease/Packages data, not names.
    """
    need(isinstance(records, list), "missing pinned cache inventory")
    cache = [r for r in records if isinstance(r, dict)
             and str(r.get("path", "")).startswith("solver/cache/archives/")]
    need(len(cache) == 169 and len({r.get("path") for r in cache}) == 169,
         "cache inventory is not exactly 169 unique records")
    need(isinstance(signed_index_rows, dict) and set(signed_index_rows) ==
         {r["path"] for r in cache}, "signed index mapping incomplete/extra")
    result = []
    for row in sorted(cache, key=lambda x: x["path"]):
        need(set(row) == {"path", "sha256", "size"} and hex64(row["sha256"])
             and type(row["size"]) is int and row["size"] > 0,
             "invalid pinned inventory record")
        expected = signed_index_rows[row["path"]]
        need(isinstance(expected, dict) and set(expected) ==
             {"package", "version", "architecture", "origin", "sha256", "size",
              "inrelease_sha256", "packages_index_sha256"},
             "incomplete signed identity row")
        need(expected["origin"] in ALLOWED_ORIGINS and hex64(expected["inrelease_sha256"])
             and hex64(expected["packages_index_sha256"]) and
             expected["sha256"] == row["sha256"] and expected["size"] == row["size"],
             "signed metadata differs from pinned cache inventory")
        need(all(isinstance(expected[k], str) and expected[k] for k in
                 ("package", "version", "architecture"))
             and expected["architecture"] in ("amd64", "all"), "invalid signed identity")
        path = regular_under(root, row["path"], require_root)
        digest = hashlib.sha256()
        size = 0
        before = path.lstat()
        need(not require_root or (sys.platform == "linux" and hasattr(os, "O_NOFOLLOW")),
             "native no-follow open unavailable")
        with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb") as stream:
            opened = os.fstat(stream.fileno())
            need(stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1
                 and (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                 "cache member changed during open")
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(block)
                digest.update(block)
        actual_hash = digest.hexdigest()
        need(size == row["size"] and actual_hash == row["sha256"], "cache byte/size mismatch")
        identity = dpkg_query(path)
        need(isinstance(identity, (tuple, list)) and len(identity) == 3 and
             tuple(identity) == tuple(expected[k] for k in ("package", "version", "architecture")),
             "dpkg-deb identity mismatch")
        result.append({"path": row["path"], "size": size, "sha256": actual_hash,
                       "package": identity[0], "version": identity[1], "architecture": identity[2],
                       "origin": expected["origin"],
                       "inrelease_sha256": expected["inrelease_sha256"],
                       "packages_index_sha256": expected["packages_index_sha256"],
                       "status": "PASS"})
    need(len(result) == 169, "incomplete cache evidence")
    return {"schema": 1, "status": "CACHE_169_BYTE_IDENTITY_PASS_REQUIRES_SIGNED_ORIGIN_REVIEW",
            "count": 169, "records": result}
