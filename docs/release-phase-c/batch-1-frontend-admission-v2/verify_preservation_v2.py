"""Read-only preservation check of registered historical source and evidence."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT / "docs/release-phase-c"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(folder):
    rows = (folder / "SHA256SUMS").read_text().splitlines()
    for row in rows:
        expected, name = row.split("  ", 1)
        path = folder / name
        if not path.is_file() or sha(path) != expected:
            raise RuntimeError("Historical pin mismatch: " + str(path))
    return len(rows)


def main():
    groups = {}
    for name in ("r4-cutoff-evidence-local-candidate-v1", "r4-cutoff-evidence-local-candidate-v2",
                 "r4-cutoff-evidence-local-candidate-v3", "batch-1-application-admission-v1",
                 "batch-1-dependency-closure-v1"):
        groups[name] = verify_manifest(BASE / name)
    fixed = {
        BASE / "r3-posttrial-local-review/R3-ARCHIVE-INDEX.tsv": "ca10c5dcbb670fed8b357f08b5b4808c005f9c0b4eec4fbf3db92557721711d2",
        Path(r"C:\Users\ADMIN\Downloads\struvocivil-r3-final-20261031.tar"): "93272b714c09880f92c927205cfface5c94de7fd10303f755431016f46f98f2d",
        BASE / "struvocivil-trial04b-r3-1400-native-candidate.zip": "ce81c777fba033b4a601abb86f9aa7a8bc4f62c82589229d626d4ca21dfc0812",
        BASE / "batch-1-application-admission-v1/frontend-source-v1.tar.gz": "d12bcbcce6dec0ebdd57dd80088fea67271fdf8d2b07e9109569d8032c7962dd",
        BASE / "batch-1-application-admission-v1/application-source-v1.tar.gz": "c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a",
    }
    for path, expected in fixed.items():
        if not path.is_file() or sha(path) != expected:
            raise RuntimeError("Historical fixed pin mismatch: " + str(path))
    return {"status": "PASS", "registered_manifest_rows": groups, "fixed_sha256_pins": len(fixed)}


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True))
