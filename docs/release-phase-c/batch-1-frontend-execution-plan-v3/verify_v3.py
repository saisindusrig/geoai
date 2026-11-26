"""Read-only v3 packet and checksum verifier."""
import hashlib
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.parent / "struvocivil-batch1-frontend-execution-plan-v3.zip"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    rows = (HERE / "SHA256SUMS").read_text().splitlines()
    seen = set()
    for row in rows:
        digest, name = row.split("  ", 1)
        if name in seen or not (HERE / name).is_file() or sha((HERE / name).read_bytes()) != digest:
            raise RuntimeError("v3 checksum mismatch: " + name)
        seen.add(name)
    actual = {p.name for p in HERE.iterdir() if p.is_file()} - {"SHA256SUMS"}
    if seen != actual:
        raise RuntimeError("v3 inventory mismatch")
    with zipfile.ZipFile(ZIP) as archive:
        names = archive.namelist()
        wanted = {HERE.name + "/" + name for name in seen | {"SHA256SUMS"}}
        if len(names) != len(set(names)) or set(names) != wanted or archive.testzip() is not None:
            raise RuntimeError("v3 ZIP structure mismatch")
        for name in wanted:
            if archive.read(name) != (HERE / Path(name).name).read_bytes():
                raise RuntimeError("v3 ZIP byte mismatch")
    return {"status": "PASS", "rows": len(rows),
            "manifest_sha256": sha((HERE / "SHA256SUMS").read_bytes()),
            "zip_sha256": sha(ZIP.read_bytes())}


if __name__ == "__main__":
    import json
    print(json.dumps(verify(), sort_keys=True))
