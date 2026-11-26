"""Read-only admission bindings; no package, browser or service execution."""
import hashlib
import json
from pathlib import Path
import tarfile
import unittest

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
V2 = BASE / "batch-1-frontend-admission-v2"
APP = BASE / "batch-1-application-admission-v1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Bindings(unittest.TestCase):
    def test_v2_packet_is_exact_unchanged_baseline(self):
        self.assertEqual(sha(BASE / "struvocivil-batch1-frontend-admission-v2.zip"),
                         "8904cf5928a90f48af771e081959c98c5e34771eacbc120e495847b2fae26d2e")
        self.assertEqual(sha(V2 / "SHA256SUMS"),
                         "de816dbe2e8742428af50a4431fc1aa486a313a8651adf425ff0dd4c77a6ee96")
        self.assertEqual(sha(V2 / "native_invocation_gate_v2.py"),
                         "ec8b4106cc20f13da5f22cd53bf216f17280f7c7949b7cd3a4507ddc40193e01")

    def test_copied_binary_manifest_matches_v2_and_lock(self):
        copied = HERE / "BINARY-INPUTS-v2.json"
        self.assertEqual(sha(copied),
                         "3dd7aa292280a888ca4affba9e20ca6891d84822d0975afc821cebfbff5ef7a6")
        self.assertEqual(copied.read_bytes(), (V2 / "BINARY-ACQUISITION.json").read_bytes())
        with tarfile.open(V2 / "frontend-source-v2.tar.gz", "r:gz") as tar:
            lock_bytes = tar.extractfile("frontend/package-lock.json").read()
        lock = json.loads(lock_bytes)
        data = json.loads(copied.read_text())
        self.assertEqual(hashlib.sha256(lock_bytes).hexdigest(), data["lock_sha256"])
        self.assertEqual(len(data["npm_linux_binaries"]), 8)
        for row in data["npm_linux_binaries"]:
            pin = lock["packages"]["node_modules/" + row["name"]]
            self.assertEqual((row["version"], row["resolved"], row["sri_sha512"]),
                             (pin["version"], pin["resolved"], pin["integrity"]))
        self.assertIsNone(data["browser"]["chromium_sha256"])
        self.assertIsNone(data["browser"]["headless_shell_sha256"])

    def test_platform_inapplicable_set_is_optional(self):
        with tarfile.open(V2 / "frontend-source-v2.tar.gz", "r:gz") as tar:
            lock = json.loads(tar.extractfile("frontend/package-lock.json").read())
        rows = [row for name, row in lock["packages"].items() if name]
        def applies(row):
            return all(not row.get(key) or value in row[key]
                       for key, value in (("os", "linux"), ("cpu", "x64"), ("libc", "glibc")))
        self.assertEqual((len(rows), sum(map(applies, rows))), (919, 803))
        self.assertTrue(all(row.get("optional") is True for row in rows if not applies(row)))

    def test_backend_catalogue_is_from_authenticated_archive(self):
        archive = APP / "application-source-v1.tar.gz"
        self.assertEqual(sha(archive),
                         "c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a")
        with tarfile.open(archive, "r:gz") as tar:
            catalogue = tar.extractfile("backend/app/core/asset-types.json").read()
        self.assertEqual(hashlib.sha256(catalogue).hexdigest(),
                         "76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9")


if __name__ == "__main__":
    unittest.main()
