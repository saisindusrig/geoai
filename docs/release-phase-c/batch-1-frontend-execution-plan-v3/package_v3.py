"""Seal review-only v3 files, refusing to replace an existing packet."""
import hashlib
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.parent / "struvocivil-batch1-frontend-execution-plan-v3.zip"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def create():
    manifest = HERE / "SHA256SUMS"
    if ZIP.exists() or manifest.exists():
        raise RuntimeError("Refusing to overwrite v3 review packet")
    members = sorted(p for p in HERE.iterdir() if p.is_file() and p != manifest)
    manifest.write_text("".join(f"{sha(p.read_bytes())}  {p.name}\n" for p in members), newline="\n")
    with zipfile.ZipFile(ZIP, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted([*members, manifest]):
            info = zipfile.ZipInfo(HERE.name + "/" + path.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    return len(members), sha(manifest.read_bytes()), sha(ZIP.read_bytes())


if __name__ == "__main__":
    import json
    rows, manifest, packet = create()
    print(json.dumps({"rows": rows, "manifest_sha256": manifest, "zip_sha256": packet}))
