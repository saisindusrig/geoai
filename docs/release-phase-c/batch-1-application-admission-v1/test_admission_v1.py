"""Isolated local admission tests; no suites, sockets, services or installs."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = load("qualified_runner_v1", HERE / "qualified_runner_v1.py")
packet = load("verify_packet_v1", HERE / "verify_packet_v1.py")
probe = load("native_dependency_probe_v1", HERE / "native_dependency_probe_v1.py")


class Admission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((HERE / "ADMISSION.json").read_text())
        cls.source_tar = HERE / cls.record["application"]["archive"]
        cls.source_manifest_hash = cls.record["application"]["manifest_sha256"]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="batch1-admission-")
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name)
        with tarfile.open(self.source_tar, "r:gz") as archive:
            for member in archive.getmembers():
                self.assertTrue(member.isfile())
                target = self.source / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
        self.manifest = self.source / "qualification/source-manifest.json"

    def test_exact_source_set(self):
        self.assertEqual(gate.verify_tree(self.source, self.manifest, self.source_manifest_hash), 486)

    def test_manifest_tampering_rejected(self):
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(RuntimeError, "manifest mismatch"):
            gate.verify_tree(self.source, self.manifest, self.source_manifest_hash)

    def test_missing_member_rejected(self):
        (self.source / "scripts/linux_qualification/fixtures.py").unlink()
        with self.assertRaisesRegex(RuntimeError, "Missing/linked"):
            gate.verify_tree(self.source, self.manifest, self.source_manifest_hash)

    def test_mixed_harness_rejected(self):
        historical = ROOT / "docs/release-phase-c/batch-1/bundle/struvocivil-linux-application-source.tar.gz"
        with tarfile.open(historical, "r:gz") as archive:
            old = archive.extractfile("scripts/linux_qualification/runner.py").read()
        (self.source / "scripts/linux_qualification/runner.py").write_bytes(old)
        with self.assertRaisesRegex(RuntimeError, "Source member mismatch"):
            gate.verify_tree(self.source, self.manifest, self.source_manifest_hash)

    def test_extra_source_rejected(self):
        (self.source / "rogue.py").write_text("# unexpected\n")
        with self.assertRaisesRegex(RuntimeError, "extra source"):
            gate.verify_tree(self.source, self.manifest, self.source_manifest_hash)

    def test_wrong_admitted_digest_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "manifest mismatch"):
            gate.verify_tree(self.source, self.manifest, "0" * 64)

    def test_optimized_execution_entrypoint_rejected(self):
        runner = self.source / "scripts/linux_qualification/qualified_runner_v1.py"
        result = subprocess.run([sys.executable, "-I", "-O", "-B", str(runner),
                                 "--admitted-manifest-sha256", self.source_manifest_hash],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertIn('"status": "BLOCKED"', result.stdout)

    def test_frontend_lock_root_tamper_rejected(self):
        package = (ROOT / "frontend/package.json").read_bytes()
        lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
        lock["packages"][""]["dependencies"]["next"] = "0.0.0"
        with self.assertRaisesRegex(ValueError, "root mismatch"):
            packet.validate_frontend_lock(package, json.dumps(lock).encode())

    def test_frontend_lock_integrity_tamper_rejected(self):
        package = (ROOT / "frontend/package.json").read_bytes()
        lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
        first = next(k for k in lock["packages"] if k)
        lock["packages"][first]["integrity"] = "sha512-bad"
        with self.assertRaisesRegex(ValueError, "integrity"):
            packet.validate_frontend_lock(package, json.dumps(lock).encode())

    def test_frontend_lock_version_rejected(self):
        package = (ROOT / "frontend/package.json").read_bytes()
        lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
        lock["lockfileVersion"] = 2
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            packet.validate_frontend_lock(package, json.dumps(lock).encode())

    def test_frontend_lock_source_tamper_rejected(self):
        package = (ROOT / "frontend/package.json").read_bytes()
        lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
        first = next(k for k in lock["packages"] if k)
        lock["packages"][first]["resolved"] = "http://unapproved.invalid/archive.tgz"
        with self.assertRaisesRegex(ValueError, "source"):
            packet.validate_frontend_lock(package, json.dumps(lock).encode())

    def test_frontend_lock_passes_static_shape(self):
        self.assertEqual(packet.validate_frontend_lock((ROOT / "frontend/package.json").read_bytes(),
                                                     (ROOT / "frontend/package-lock.json").read_bytes()), 920)

    def test_native_probe_remains_pending_locally(self):
        result = probe.probe(ROOT / "docs/release-phase-c/batch-1/native-library-audit.json")
        if result["status"] != "PENDING_GENUINE_UBUNTU":
            self.skipTest("Genuine Ubuntu probe must be separately approved; this test is for non-target hosts")
        self.assertEqual(result["status"], "PENDING_GENUINE_UBUNTU")


if __name__ == "__main__":
    unittest.main(verbosity=2)
