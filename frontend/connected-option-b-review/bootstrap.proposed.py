"""REVIEW ONLY: no application, settings, database, SDK or filesystem imports.

TEST COMPOSITION PROPOSED — NOT EXECUTED — NOT QUALIFIED.
This is a rejection boundary and an interface draft, NOT a runnable app factory.
"""


def validate_admission_shape(receipt):
    """Shape validation is not signature verification or independent approval."""
    if not isinstance(receipt, dict):
        raise ValueError("ADMISSION_MISSING")
    if receipt.get("status") != "INDEPENDENT_REVIEW_REQUIRED":
        raise ValueError("ADMISSION_STATUS_INVALID")
    for key in ("isolation_reference", "tool_manifest_reference", "database_receipt_reference"):
        if not isinstance(receipt.get(key), str) or not receipt[key]:
            raise ValueError("ADMISSION_REFERENCE_MISSING")
    if receipt.get("database_kind") != "postgresql":
        raise ValueError("POSTGRESQL_ONLY")
    if receipt.get("identity_verification") != "MOCKED_SYNTHETIC_ONLY":
        raise ValueError("IDENTITY_SCOPE_INVALID")


def build_test_app(receipt):
    validate_admission_shape(receipt)
    # No receipt/flag can unblock this source. Required existing-interface changes
    # must be separately proposed/reviewed before any application imports occur.
    raise RuntimeError(
        "BLOCKED_IMPORT_BOUNDARY: models imports db.session.IS_POSTGRES; routers "
        "import global settings/session; settings enforces protected startup. "
        "A session-neutral model/config/router composition interface is missing. "
        "No app.main import, sys.modules shim, development fallback or startup "
        "monkeypatch is permitted."
    )


def provision_fresh_context(receipt):
    validate_admission_shape(receipt)
    # Scenario ORM writes alone are insufficient: the proposal also requires
    # actual current selection/profile dependency manifests and related rows.
    raise RuntimeError(
        "BLOCKED_PROVISIONER: requires admitted session-neutral model interfaces "
        "and a synthetic-only current selection/profile construction contract "
        "without SiteProfileService retrieval or old fixture-module imports."
    )


if __name__ == "__main__":
    raise SystemExit("REVIEW_ONLY_NOT_AN_EXECUTION_ENTRYPOINT")
