"""Verify exact current candidate files, ZIP names, and byte-for-byte equality."""
import hashlib
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.parent / "struvocivil-batch1-frontend-admission-v2.zip"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    rows = (HERE / "SHA256SUMS").read_text().splitlines()
    expected = set()
    for row in rows:
        digest, name = row.split("  ", 1)
        if name in expected or not (HERE / name).is_file() or sha((HERE / name).read_bytes()) != digest:
            raise RuntimeError("Candidate member pin mismatch: " + name)
        expected.add(name)
    actual = {p.name for p in HERE.iterdir() if p.is_file() and p.name != "SHA256SUMS"}
    if actual != expected:
        raise RuntimeError("Unexpected candidate file set")
    with zipfile.ZipFile(ZIP) as archive:
        names = archive.namelist()
        wanted = {HERE.name + "/" + name for name in expected | {"SHA256SUMS"}}
        if len(names) != len(set(names)) or set(names) != wanted or archive.testzip() is not None:
            raise RuntimeError("Candidate ZIP inventory/integrity mismatch")
        for name in wanted:
            if archive.read(name) != (HERE / Path(name).name).read_bytes():
                raise RuntimeError("Candidate ZIP byte mismatch: " + name)
    return {"status": "PASS", "manifest_rows": len(rows), "zip_sha256": sha(ZIP.read_bytes()),
            "manifest_sha256": sha((HERE / "SHA256SUMS").read_bytes())}


if __name__ == "__main__":
    import json
    print(json.dumps(verify(), sort_keys=True))
