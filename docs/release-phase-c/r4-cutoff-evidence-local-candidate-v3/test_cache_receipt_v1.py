"""Synthetic 169-file completeness tests; no DEB package or native dpkg execution."""

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import cache_receipt_v1 as gate


class CacheReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        cache = self.root / "solver/cache/archives"
        cache.mkdir(parents=True)
        self.records = []
        self.signed = {}
        self.queries = []
        for i in range(169):
            name = f"p{i:03d}"
            rel = f"solver/cache/archives/{name}_1_amd64.deb"
            data = f"synthetic-deb-{i}".encode()
            (self.root / rel).write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            self.records.append({"path": rel, "size": len(data), "sha256": sha})
            self.signed[rel] = {"package": name, "version": "1", "architecture": "amd64",
                                "origin": "ubuntu-noble", "sha256": sha, "size": len(data),
                                "inrelease_sha256": "a" * 64,
                                "packages_index_sha256": "b" * 64}

    def query(self, path):
        self.queries.append(path)
        return (path.name.split("_", 1)[0], "1", "amd64")

    def test_all_169_receive_separate_byte_identity_and_origin_records(self):
        value = gate.capture(self.records, self.signed, self.root, self.query)
        self.assertEqual(value["count"], 169)
        self.assertEqual(len(value["records"]), 169)
        self.assertEqual(len(self.queries), 169)
        self.assertTrue(all(x["status"] == "PASS" and x["origin"] == "ubuntu-noble"
                            for x in value["records"]))

    def test_missing_duplicate_or_extra_signed_row_fails(self):
        for records, signed in ((self.records[:-1], self.signed),
                                (self.records[:-1] + [self.records[0]], self.signed),
                                (self.records, {k: v for k, v in list(self.signed.items())[:-1]})):
            with self.assertRaises(gate.CacheEvidenceFailure):
                gate.capture(records, signed, self.root, self.query)

    def test_last_file_byte_or_size_drift_fails(self):
        rel = self.records[-1]["path"]
        path = self.root / rel
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(gate.CacheEvidenceFailure, "byte/size mismatch"):
            gate.capture(self.records, self.signed, self.root, self.query)
        path.write_bytes(b"synthetic-deb-168")
        self.records[-1]["size"] += 1
        self.signed[rel]["size"] += 1
        with self.assertRaisesRegex(gate.CacheEvidenceFailure, "byte/size mismatch"):
            gate.capture(self.records, self.signed, self.root, self.query)

    def test_wrong_dpkg_identity_or_query_error_fails(self):
        with self.assertRaisesRegex(gate.CacheEvidenceFailure, "identity mismatch"):
            gate.capture(self.records, self.signed, self.root,
                         lambda path: ("wrong", "1", "amd64") if path.name.startswith("p168")
                         else self.query(path))
        with self.assertRaisesRegex(OSError, "dpkg-deb failed"):
            gate.capture(self.records, self.signed, self.root,
                         lambda path: (_ for _ in ()).throw(OSError("dpkg-deb failed"))
                         if path.name.startswith("p168") else self.query(path))

    def test_unauthenticated_origin_or_metadata_mismatch_fails(self):
        signed = copy.deepcopy(self.signed)
        signed[self.records[-1]["path"]]["origin"] = "unknown"
        with self.assertRaisesRegex(gate.CacheEvidenceFailure, "signed metadata"):
            gate.capture(self.records, signed, self.root, self.query)
        signed = copy.deepcopy(self.signed)
        signed[self.records[-1]["path"]]["sha256"] = "0" * 64
        with self.assertRaisesRegex(gate.CacheEvidenceFailure, "signed metadata"):
            gate.capture(self.records, signed, self.root, self.query)

    def test_linked_or_missing_cache_file_fails(self):
        path = self.root / self.records[-1]["path"]
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            gate.capture(self.records, self.signed, self.root, self.query)
        path.write_bytes(b"synthetic-deb-168")
        original = Path.lstat
        def linked_mode(item):
            value = original(item)
            return mock.Mock(st_mode=(value.st_mode & ~0o170000) | 0o120000,
                             st_uid=value.st_uid, st_nlink=value.st_nlink) if item == path else value
        with mock.patch.object(Path, "lstat", linked_mode):
            with self.assertRaisesRegex(gate.CacheEvidenceFailure, "linked"):
                gate.capture(self.records, self.signed, self.root, self.query)


if __name__ == "__main__":
    unittest.main()
