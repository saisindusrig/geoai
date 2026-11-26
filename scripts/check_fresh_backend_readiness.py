"""Offline Gate 2N preflight, NOT a launcher or authentication admission authority.

Only stdlib, explicit source files and the already-empty Gate 2K stores are read.
No application/settings imports, environment files, credentials or network probes.
"""
from __future__ import annotations

import ast
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/release-phase-c/gate-2n"
DATA = ROOT / ".fresh-local/gate2k"
PROTECTED = (
    "run-website.bat", "start-copilot-review.ps1", "start-fresh-preview.ps1",
    "backend/app/main.py", "backend/app/core/config.py",
    "backend/app/core/firebase_auth.py", "backend/app/core/security.py",
    "backend/app/core/production.py", "backend/app/db/session.py",
    "backend/app/db/init_db.py", "backend/app/services/storage.py",
    "backend/app/services/identity_links.py",
    "frontend/lib/firebase-auth.ts", "frontend/lib/api.ts", "frontend/next.config.ts",
    "scripts/fresh_preview_gateway.py", "scripts/run_fresh_preview.py",
    "backend/dev.db", "backend/planning.db", "backend/assistant-history.db",
    ".fresh-local/gate2k/application.db", ".fresh-local/gate2k/assistant-history.db",
)


def fingerprint():
    result = {}
    for name in PROTECTED:
        p = ROOT / name
        with p.open("rb") as f:
            result[name] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def validate_contract(contract):
    """Reject unsafe review proposals; success NEVER permits starting a backend."""
    required = {
        "status": "INACTIVE_REVIEW_ONLY_NOT_ENV_OR_LAUNCHER",
        "startup_admission": "BLOCKED",
        "firebase_auth_enabled": False,
        "firebase_project_id": "struvocivil-918c9",
        "backend_adc": "ADC_IDENTITY_NOT_QUALIFIED",
        "auth_require_jwt": True,
        "legacy_authentication_allowed": False,
        "database_fallback_allowed": False,
        "automatic_seeding_allowed": False,
        "normal_environment_files_loaded": False,
        "inference_allowed": False,
        "solver_execution_allowed": False,
        "application_database_backend_required": "postgresql+psycopg2",
        "postgis_required": True,
        "application_database_url": None,
        "private_object_storage": None,
        "credential_source": None,
        "runtime_identity": None,
    }
    if set(contract) != set(required) | {"data_root", "assistant_history_database", "private_storage"}:
        raise ValueError("Unexpected/missing review fields")
    for key, value in required.items():
        if type(contract[key]) is not type(value) or contract[key] != value:
            raise ValueError(f"Unsafe or prematurely enabled review field: {key}")
    paths = {"data_root": DATA, "assistant_history_database": DATA / "assistant-history.db",
             "private_storage": DATA / "private-files"}
    for name, expected in paths.items():
        if contract[name] != str(expected):
            raise ValueError(f"Unapproved data path: {name}")
        for p in (expected, *expected.parents):
            if p.is_symlink() or p.is_junction():
                raise ValueError("Linked/reparse data paths refused")
            if p == ROOT:
                break
    return {"review_contract_valid": True, "backend_start_authorized": False}


def fresh_state():
    expected = json.loads((ROOT / "docs/release-phase-c/gate-2k/status.json").read_text())["new_database_hashes"]
    rows = {}
    for name in ("application.db", "assistant-history.db"):
        p = DATA / name
        if p.is_symlink() or p.is_junction() or p.resolve() != DATA.resolve() / name:
            raise ValueError("Linked/unexpected fresh database refused before reading")
        # Reuse the preview's exact empty-state fingerprints; no schema changes.
        if hashlib.sha256(p.read_bytes()).hexdigest() != expected[p.relative_to(ROOT).as_posix()]:
            raise ValueError("Fresh database no longer matches the qualified empty store")
        with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("PRAGMA query_only=ON")
            tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
            rows[name] = {t: conn.execute('SELECT COUNT(*) FROM "' + t.replace('"', '""') + '"').fetchone()[0] for (t,) in tables}
    if any(n for counts in rows.values() for n in counts.values()):
        raise ValueError("Fresh store contains records")
    files = list((DATA / "private-files").rglob("*"))
    if any(p.is_file() or p.is_symlink() or p.is_junction() for p in files):
        raise ValueError("Fresh private storage is not empty/unlinked")
    if (DATA / "assistant-history.workspace.jsonl").exists():
        raise ValueError("Unexpected workspace-history sidecar")
    return {"rows": rows, "private_files": 0, "workspace_history_sidecar": "ABSENT"}


def migration_chain():
    revisions = {}
    for p in (ROOT / "backend/alembic/versions").glob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8-sig"))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                        values[target.id] = ast.literal_eval(node.value)
        if "revision" in values:
            if values["revision"] in revisions:
                raise ValueError("Duplicate migration revision")
            revisions[values["revision"]] = values["down_revision"]
    heads = set(revisions) - {v for v in revisions.values() if v is not None}
    if len(heads) != 1:
        raise ValueError("Migration heads need review")
    seen = set()
    current = next(iter(heads))
    while current is not None:
        if current in seen or current not in revisions:
            raise ValueError("Broken migration chain")
        seen.add(current)
        current = revisions[current]
    if seen != set(revisions):
        raise ValueError("Disconnected migration chain")
    return {"head": next(iter(heads)), "revisions": len(revisions), "runtime_execution": "NOT_PERFORMED"}


def main():
    contract = json.loads((OUT / "backend-contract.review.json").read_text())
    validation = validate_contract(contract)
    before = fingerprint()
    (OUT / "preservation-before.json").write_text(json.dumps(before, indent=2) + "\n")
    state = fresh_state()
    chain = migration_chain()
    after = fingerprint()
    comparison = {name: before[name] == after[name] for name in before}
    result = {**validation, "decision": "BLOCKED_REAL_AUTHENTICATED_BACKEND",
              "fresh_state": state, "migration_chain": chain,
              "preservation": comparison, "all_selected_fingerprints_unchanged": all(comparison.values()),
              "network_probes": "NOT_IMPLEMENTED_OR_INVOKED", "application_imports": "NONE",
              "live_identity_or_infrastructure_qualified": False,
              "checks_scope": "Offline review only; no connection, migration, seed, solver or runtime admission"}
    (OUT / "preservation-after.json").write_text(json.dumps(after, indent=2) + "\n")
    (OUT / "offline-readiness.json").write_text(json.dumps(result, indent=2) + "\n")
    if not all(comparison.values()):
        raise RuntimeError("Selected fingerprint changed; inspect before further work")
    print(json.dumps({"decision": result["decision"], "empty_tables": sum(map(len, state["rows"].values())),
                      "private_files": 0, "unchanged_fingerprints": len(comparison), "migration_chain": chain}))


if __name__ == "__main__":
    main()
