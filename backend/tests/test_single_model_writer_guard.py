"""AST guardrail ensuring ProjectCommandService is the sole ModelRevision writer."""

from __future__ import annotations

import ast
import pathlib

APP_ROOT = pathlib.Path(__file__).resolve().parent.parent / "app"
ALLOWED_MODEL_REVISION_WRITER = (APP_ROOT / "services" / "pipeline" / "command_service.py").resolve()


def test_only_command_service_instantiates_model_revision():
    violations: list[str] = []
    for path in sorted(APP_ROOT.rglob("*.py")):
        resolved = path.resolve()
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
                if name == "ModelRevision" and resolved != ALLOWED_MODEL_REVISION_WRITER:
                    rel = path.relative_to(APP_ROOT.parent)
                    violations.append(f"{rel}:{node.lineno}")
    assert violations == [], f"External ModelRevision() instantiations found: {violations}"


def test_no_post_commit_document_json_mutations():
    violations: list[str] = []
    for path in sorted(APP_ROOT.rglob("*.py")):
        resolved = path.resolve()
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and target.attr == "document_json":
                        if resolved != ALLOWED_MODEL_REVISION_WRITER:
                            rel = path.relative_to(APP_ROOT.parent)
                            violations.append(f"{rel}:{node.lineno}")
    assert violations == [], f"External .document_json assignments found: {violations}"
