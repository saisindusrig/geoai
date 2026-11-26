"""Synthetic, disposable tests of result and asset admission; no installs."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


native = load("native_probe_result_gate_v1")
assets = load("frontend_asset_gate_v1")


def passing_probe():
    checks = {"soname:" + name: {"loaded": True} for name in native.SONAMES}
    checks.update({"import:" + name: {"imported": True} for name in native.IMPORTS})
    checks.update(installed_elf_objects=357,
                  elf_linkage={"checked": 357, "failures": [],
                               "records": [{"exit": 0, "not_found": False,
                                            "unexpected_opt_resolution": False} for _ in range(357)]},
                  scipy_linkage={"exit": 0, "not_found": False, "unexpected_opt_resolution": False},
                  scipy_runpath={"exit": 0, "stdout": "/opt/_internal/cpython-3.12.11/lib/python3.12/site-packages/scipy_openblas32/lib"},
                  gis={x: "present" for x in ("proj", "proj_data", "rasterio_gdal", "fiona_gdal", "pyogrio_gdal", "geos", "transform")},
                  font={"registered": True, "sha256": "a" * 64})
    return {"status": "PASS_NATIVE_PROBE_ONLY", "audit_sha256": native.AUDIT_SHA256,
            "python": "3.12.3", "failures": [],
            "qualification": "PENDING_SEVEN_SUITES_AND_SIGNED_PACKAGE_ADMISSION", "checks": checks}


class NativeGate(unittest.TestCase):
    def test_pending_zero_exit_rejected(self):
        with self.assertRaisesRegex(ValueError, "status"):
            native.accept({"status": "PENDING_GENUINE_UBUNTU"}, 0)

    def test_pending_nonzero_exit_rejected(self):
        with self.assertRaises(ValueError):
            native.accept({"status": "PENDING_GENUINE_UBUNTU"}, 2)

    def test_complete_probe_stays_pending_for_qualification(self):
        result = native.accept(passing_probe(), 0)
        self.assertEqual(result["status"], "PROBE_EVIDENCE_ACCEPTED_ONLY")
        self.assertEqual(result["seven_suites"], "PENDING")

    def test_pass_status_with_nonzero_process_exit_rejected(self):
        with self.assertRaises(ValueError):
            native.accept(passing_probe(), 2)

    def test_missing_elf_record_rejected(self):
        result = passing_probe()
        result["checks"]["elf_linkage"]["records"].pop()
        with self.assertRaisesRegex(ValueError, "ELF"):
            native.accept(result, 0)

    def test_failed_soname_rejected(self):
        result = passing_probe()
        result["checks"]["soname:libz.so.1"] = {"loaded": False}
        with self.assertRaisesRegex(ValueError, "SONAME"):
            native.accept(result, 0)


class AssetGate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="batch1-assets-")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.front = root / "frontend"
        self.backend = root / "backend"
        self.source = self.front / "node_modules/cesium/Build/Cesium"
        self.destination = self.front / "public/cesium"
        (self.front / "lib").mkdir(parents=True)
        (self.front / "node_modules/cesium").mkdir(parents=True)
        (self.backend / "app/core").mkdir(parents=True)
        self.source.mkdir(parents=True)
        (self.front / "package.json").write_text(json.dumps({"dependencies": {"cesium": "^1.142.0"}}))
        (self.front / "package-lock.json").write_text(json.dumps({"packages": {"node_modules/cesium": {"version": "1.142.0"}}}))
        (self.front / "node_modules/cesium/package.json").write_text(json.dumps({"version": "1.142.0"}))
        (self.backend / "app/core/asset-types.json").write_text('{"assets":[]}')
        (self.front / "lib/asset-types.generated.json").write_text('{"assets":[]}')
        (self.source / "Cesium.js").write_text("// pinned")
        (self.source / "worker.js").write_text("// worker")

    def test_fresh_prebuild_passes(self):
        self.assertEqual(assets.check(self.front, self.backend, "before")["asset_files"], 2)

    def test_existing_destination_rejected(self):
        self.destination.mkdir(parents=True)
        (self.destination / "Cesium.js").write_text("// stale")
        with self.assertRaisesRegex(ValueError, "absent"):
            assets.check(self.front, self.backend, "before")

    def test_exact_postbuild_passes(self):
        self.destination.mkdir(parents=True)
        for p in self.source.iterdir():
            (self.destination / p.name).write_bytes(p.read_bytes())
        self.assertEqual(assets.check(self.front, self.backend, "after")["status"], "PASS_ASSET_BYTES_ONLY")

    def test_stale_worker_rejected(self):
        self.destination.mkdir(parents=True)
        (self.destination / "Cesium.js").write_bytes((self.source / "Cesium.js").read_bytes())
        (self.destination / "worker.js").write_text("// stale")
        with self.assertRaisesRegex(ValueError, "differ"):
            assets.check(self.front, self.backend, "after")

    def test_missing_source_rejected(self):
        (self.source / "Cesium.js").unlink()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            assets.check(self.front, self.backend, "before")

    def test_catalog_mismatch_rejected(self):
        (self.front / "lib/asset-types.generated.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "catalogue"):
            assets.check(self.front, self.backend, "before")


if __name__ == "__main__":
    unittest.main(verbosity=2)
