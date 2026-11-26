"""Offline integrity and rejection tests; no installation or service access."""
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Admission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((HERE / "ADMISSION-v2.json").read_text())
        cls.v1 = load("build_candidate_v2")

    def test_v1_source_authenticated(self):
        self.assertEqual(sha(self.v1.V1.read_bytes()), self.record["source_v1_sha256"])

    def test_candidate_archive_manifest_and_every_member(self):
        data = (HERE / "frontend-source-v2.tar.gz").read_bytes()
        self.assertEqual(sha(data), self.record["source_v2_sha256"])
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            members = archive.getmembers()
            names = [m.name for m in members]
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(len(names), 779)
            manifest = archive.extractfile("frontend/ADMISSION-MANIFEST.json").read()
            self.assertEqual(sha(manifest), self.record["source_v2_manifest_sha256"])
            rows = json.loads(manifest)
            self.assertEqual(len(rows), 778)
            self.assertEqual(set(names), {r["path"] for r in rows} | {"frontend/ADMISSION-MANIFEST.json"})
            for row in rows:
                self.assertEqual(set(row), {"path", "bytes", "sha256"})
                self.assertTrue(row["path"].startswith("frontend/"))
                self.assertNotIn("..", Path(row["path"]).parts)
                member = archive.getmember(row["path"])
                self.assertTrue(member.isfile())
                content = archive.extractfile(member).read()
                self.assertEqual(len(content), row["bytes"])
                self.assertEqual(sha(content), row["sha256"])

    def test_exact_derived_source_set_and_lock(self):
        expected, manifest = self.v1.derive()
        self.assertEqual(sha(manifest), self.record["source_v2_manifest_sha256"])
        with tarfile.open(HERE / "frontend-source-v2.tar.gz", "r:gz") as archive:
            self.assertEqual(set(archive.getnames()), set(expected))
            for name, data in expected.items():
                self.assertEqual(archive.extractfile(name).read(), data, name)
        self.assertEqual(sha(expected["frontend/package-lock.json"]), self.record["lock_sha256"])
        package = json.loads(expected["frontend/package.json"])
        self.assertEqual(package["engines"], {"node": "24.12.0", "npm": "11.6.2"})
        self.assertEqual(package["packageManager"], "npm@11.6.2")

    def test_missing_or_changed_input_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fake"
            path.write_bytes(b"wrong")
            old = self.v1.V1
            try:
                self.v1.V1 = path
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    self.v1.derive()
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    self.v1.derive()
            finally:
                self.v1.V1 = old

    def test_native_binding_rejects_forged_input_and_bad_unit(self):
        gate = load("native_invocation_gate_v2")
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "forged-pass.json"
            fake.write_text('{"status":"PASS_NATIVE_PROBE_ONLY"}')
            with self.assertRaisesRegex(RuntimeError, "changed"):
                gate.pinned(fake, "0" * 64)
            evidence = Path(d) / "evidence"
            with self.assertRaisesRegex(RuntimeError, "Optimized|unit" if sys.flags.optimize else "unit"):
                gate.run_bound_probe(evidence, unit="arbitrary.service", systemctl_show=lambda _: {})
            self.assertFalse(evidence.exists())

    def test_native_binding_rejects_invalid_actual_identity(self):
        gate = load("native_invocation_gate_v2")
        with tempfile.TemporaryDirectory() as d:
            evidence = Path(d) / "evidence"
            with self.assertRaisesRegex(RuntimeError, "Optimized|identity" if sys.flags.optimize else "identity"):
                gate.run_bound_probe(evidence, unit="batch1-qualification-test.service",
                                     systemctl_show=lambda _: {"InvocationID": "wrong", "ControlGroup": "/", "MainPID": "1"})
            self.assertFalse(evidence.exists())


if __name__ == "__main__":
    unittest.main()
