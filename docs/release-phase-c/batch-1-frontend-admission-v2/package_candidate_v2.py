"""Create a reproducible, non-overwriting review ZIP and internal hashes."""
import hashlib
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.parent / "struvocivil-batch1-frontend-admission-v2.zip"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def members():
    return sorted(p for p in HERE.iterdir() if p.is_file() and p.name != "SHA256SUMS")


def create():
    sums = HERE / "SHA256SUMS"
    if sums.exists() or ZIP.exists():
        raise RuntimeError("Candidate package already exists; refuse overwrite")
    rows = [sha(p.read_bytes()) + "  " + p.name for p in members()]
    sums.write_text("\n".join(rows) + "\n", newline="\n")
    with zipfile.ZipFile(ZIP, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for p in sorted([*members(), sums]):
            info = zipfile.ZipInfo(HERE.name + "/" + p.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, p.read_bytes())
    return {"zip_sha256": sha(ZIP.read_bytes()), "manifest_sha256": sha(sums.read_bytes()),
            "manifest_rows": len(rows)}


if __name__ == "__main__":
    import json
    print(json.dumps(create(), sort_keys=True))
