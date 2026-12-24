"""Server-owned, default-off experimental CAD authorization.

No chat-tool registration and no production generator routing.
"""
import os
from fastapi import HTTPException
from app.core.project_access import require_project_access


def _ids(name):
    try:
        return {int(value.strip()) for value in os.environ.get(name, "").split(",") if value.strip()}
    except ValueError:
        # Malformed deployment configuration denies access.
        return set()


def require_cad(db, project_id, user_id):
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    if (os.environ.get("GEOAI_EXPERIMENTAL_CAD", "").lower() != "true"
            or user_id not in _ids("GEOAI_CAD_TEST_USER_IDS")
            or project_id not in _ids("GEOAI_CAD_TEST_PROJECT_IDS")):
        raise HTTPException(403, detail={"code": "CAD_EXPERIMENT_DISABLED", "message": "CAD requires an authorized experimental test project and user."})
    return project
