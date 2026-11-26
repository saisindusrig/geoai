"""Small offline contract regressions. Never import the FastAPI application."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
import ast
import re
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("readiness", ROOT / "scripts/check_fresh_backend_readiness.py")
readiness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readiness)


class OfflineReadinessTests(unittest.TestCase):
    def setUp(self):
        self.contract = json.loads((Path(__file__).parent / "backend-contract.review.json").read_text())

    def test_valid_contract_does_not_authorize_startup(self):
        self.assertEqual(readiness.validate_contract(self.contract),
                         {"review_contract_valid": True, "backend_start_authorized": False})

    def test_unsafe_flags_rejected(self):
        for key in ("firebase_auth_enabled", "legacy_authentication_allowed", "database_fallback_allowed",
                    "automatic_seeding_allowed", "normal_environment_files_loaded", "inference_allowed", "solver_execution_allowed"):
            with self.subTest(key=key):
                proposal = copy.deepcopy(self.contract)
                proposal[key] = True
                with self.assertRaises(ValueError):
                    readiness.validate_contract(proposal)

    def test_weakened_auth_and_premature_identity_rejected(self):
        for key, value in (("auth_require_jwt", False), ("backend_adc", "READY"),
                           ("runtime_identity", "developer@example.invalid"), ("firebase_project_id", "another-project"),
                           ("startup_admission", "ALLOWED"), ("credential_source", "ambient_adc")):
            with self.subTest(key=key):
                proposal = dict(self.contract, **{key: value})
                with self.assertRaises(ValueError):
                    readiness.validate_contract(proposal)

    def test_original_and_traversal_paths_rejected(self):
        for key in ("data_root", "assistant_history_database", "private_storage"):
            for value in (str(ROOT / "backend/dev.db"), str(ROOT / ".fresh-local/gate2k/../../backend/storage")):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError):
                        readiness.validate_contract(dict(self.contract, **{key: value}))

    def test_sqlite_or_unreviewed_connection_rejected(self):
        for key, value in (("application_database_backend_required", "sqlite"),
                           ("application_database_url", "postgresql://unreviewed"), ("private_object_storage", "original-bucket")):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    readiness.validate_contract(dict(self.contract, **{key: value}))

    def test_missing_extra_and_boolean_type_confusion_rejected(self):
        for proposal in ({k: v for k, v in self.contract.items() if k != "startup_admission"},
                         dict(self.contract, unknown="value"), dict(self.contract, firebase_auth_enabled=0)):
            with self.assertRaises(ValueError):
                readiness.validate_contract(proposal)

    def test_migration_graph_only_not_execution(self):
        self.assertEqual(readiness.migration_chain(),
                         {"head": "011", "revisions": 11, "runtime_execution": "NOT_PERFORMED"})

    def adapter_functions(self, enabled, project="struvocivil-918c9"):
        # Execute unchanged gate functions without importing settings/app/SDK.
        # The real application import has database/storage side effects.
        source = ast.parse((ROOT / "backend/app/core/firebase_auth.py").read_text())
        names = {"_credential_mode_error", "readiness", "_sdk_verify"}
        tree = ast.Module(body=[n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
        class Rejected(Exception):
            def __init__(self, status_code, detail):
                self.status_code = status_code
                self.detail = detail
        def forbidden(*args, **kwargs):
            self.fail("Credential path or ambient source must not be accessed")
        namespace = dict(settings=SimpleNamespace(FIREBASE_AUTH_ENABLED=enabled, AUTH_REQUIRE_JWT=True,
                         FIREBASE_PROJECT_ID=project, FIREBASE_AUTH_CREDENTIAL_MODE="adc"),
                         _APPROVED_ADC_PROJECT="struvocivil-918c9", re=re,
                         os=SimpleNamespace(environ={}),
                         importlib=SimpleNamespace(util=SimpleNamespace(find_spec=lambda _: object())),
                         Path=forbidden, HTTPException=Rejected)
        exec(compile(tree, "<unchanged-adapter-gates>", "exec"), namespace)
        return namespace, Rejected

    def test_actual_disabled_adapter_gate_without_app_or_credentials(self):
        functions, _ = self.adapter_functions(False)
        self.assertEqual(functions["readiness"]()["code"], "DISABLED")

    def test_actual_adc_gate_rejects_before_sdk_import_or_credential_lookup(self):
        for project, expected in (("struvocivil-918c9", "ADC_IDENTITY_NOT_QUALIFIED"),
                                  ("wrong-project", "ADC_PROJECT_NOT_APPROVED")):
            with self.subTest(project=project):
                functions, rejection = self.adapter_functions(True, project)
                self.assertEqual(functions["readiness"]()["code"], expected)
                with self.assertRaises(rejection) as denied:
                    functions["_sdk_verify"]("synthetic-no-live-verification")
                self.assertEqual(denied.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main(verbosity=2)
