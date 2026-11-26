"""Verify five archived InRelease signatures with existing keyrings only.

No network, package or service use. Writes only an explicitly named new receipt.
Key fingerprint provenance is a separate admission decision.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

ARCHIVE = Path(r"C:\Users\ADMIN\Downloads\struvocivil-noble-amd64-offline.tar.gz")
ARCHIVE_SHA256 = "b4893cd2b342baa0f59f38d7ca4cc3845d6324ef6bca022223468b12331c4937"
GPG = Path(r"C:\Program Files\Git\usr\bin\gpg.exe")
GPGV = Path(r"C:\Program Files\Git\usr\bin\gpgv.exe")
RELEASES = {
    "apt.postgresql.org_pub_repos_apt_dists_noble-pgdg": ("pgdg", "B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8"),
    "archive.ubuntu.com_ubuntu_dists_noble-updates": ("ubuntu", "F6ECB3762474EDA9D21B7022871920D1991BC93C"),
    "archive.ubuntu.com_ubuntu_dists_noble": ("ubuntu", "F6ECB3762474EDA9D21B7022871920D1991BC93C"),
    "packages.redis.io_deb_dists_noble": ("redis", "54318FA4052D1E61A6B6F7BB5F4349D6BF53AA0C"),
    "security.ubuntu.com_ubuntu_dists_noble-security": ("ubuntu", "F6ECB3762474EDA9D21B7022871920D1991BC93C"),
}


def run(output):
    if hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise RuntimeError("Offline archive pin changed")
    records = []
    with tempfile.TemporaryDirectory(prefix="batch1-gpgv-") as temp, tarfile.open(ARCHIVE, "r:gz") as archive:
        root = Path(temp)
        keypaths = {}
        for name in ("ubuntu", "pgdg", "redis"):
            member = f"struvocivil-offline/evidence/keys/{name}.gpg"
            path = root / f"{name}.gpg"
            path.write_bytes(archive.extractfile(member).read())
            keypaths[name] = path
        for label, (key, expected_fingerprint) in RELEASES.items():
            member = f"struvocivil-offline/evidence/apt-lists/{label}_InRelease"
            data = archive.extractfile(member).read()
            release = root / "InRelease"
            release.write_bytes(data)
            result = subprocess.run([str(GPGV), "--status-fd", "1", "--keyring", "./" + keypaths[key].name, release.name],
                                    cwd=root, capture_output=True, text=True, timeout=30, check=False)
            fingerprints = [parts[2] for line in result.stdout.splitlines()
                            if (parts := line.split()) and len(parts) >= 3 and parts[:2] == ["[GNUPG:]", "VALIDSIG"]]
            record = {"release": label, "sha256": hashlib.sha256(data).hexdigest(),
                      "keyring_sha256": hashlib.sha256(keypaths[key].read_bytes()).hexdigest(),
                      "expected_signer": expected_fingerprint,
                      "observed_valid_signers": fingerprints, "gpgv_exit": result.returncode,
                      "gpgv_stderr": result.stderr[:500],
                      "cryptographic_pass": result.returncode == 0 and expected_fingerprint in fingerprints}
            records.append(record)
    receipt = {"status": "PASS_CRYPTOGRAPHIC_SIGNATURES" if all(x["cryptographic_pass"] for x in records)
               else "FAIL_OR_UNAVAILABLE", "scope": "existing archived releases and archived public keyrings only",
               "archive_sha256": ARCHIVE_SHA256, "records": records,
               "trust_provenance": "Ubuntu and PGDG fingerprints cross-checked against publisher pages; Redis fingerprint provenance still requires independent primary confirmation"}
    if output.exists():
        raise RuntimeError("Refusing to overwrite signature receipt")
    output.write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({"status": result["status"], "passed": sum(x["cryptographic_pass"] for x in result["records"]),
                      "total": len(result["records"])}))
    raise SystemExit(0 if result["status"] == "PASS_CRYPTOGRAPHIC_SIGNATURES" else 2)
