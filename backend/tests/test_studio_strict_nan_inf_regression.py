"""Regression tests for strict finite-float (NaN/Inf) rejection across Studio API & tool schemas.

Reproduces bypasses where untyped ``dict[str, Any]`` fields (``parameters``, ``state``,
``strata`` dict items) on ``StrictModel`` / ``Strict`` classes allowed ``NaN`` and ``Infinity``
past request validation, causing HTTP 500 Internal Server Errors or silent fallback coercion.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.routes.studios import PropagateMutationRequest, StudioRunRequest
from app.db.models import Project, User
from app.services.assistant.site_tools import DesignStudioArgs
from app.services.design.geotech_fem_plaxis import BracedExcavationRequest


@pytest.mark.parametrize("bad_val", [float("nan"), float("inf"), float("-inf")])
def test_studio_request_and_tool_schemas_reject_non_finite_dict_values(bad_val: float):
    with pytest.raises((ValidationError, ValueError)):
        StudioRunRequest(jurisdiction="IN", prompt="test", parameters={"building_width_m": bad_val})

    with pytest.raises((ValidationError, ValueError)):
        StudioRunRequest(jurisdiction="IN", prompt="test", parameters={"nested": {"plot_width_m": bad_val}})

    with pytest.raises((ValidationError, ValueError)):
        PropagateMutationRequest(trigger_node="site_and_loads", state={"load_kn": bad_val})

    with pytest.raises((ValidationError, ValueError)):
        DesignStudioArgs(prompt="test", parameters={"building_width_m": bad_val})

    with pytest.raises((ValidationError, ValueError)):
        BracedExcavationRequest(strata=[{"es_kpa": bad_val}])


def test_studios_http_endpoints_reject_json_nan_and_inf_with_422(client, db_session):
    user = User(id=1, name="Regression User", email="reg@studios.test", role="admin", plan="admin")
    db_session.add(user)
    db_session.flush()
    proj = Project(
        user_id=1,
        name="NaN Regression Project",
        project_type="building",
        location_name="Pune",
        center_lat=18.5204,
        center_lng=73.8567,
    )
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)

    r_bw = client.post(
        f"/api/projects/{proj.id}/studios/architecture/run",
        content='{"jurisdiction":"IN","prompt":"x","parameters":{"building_width_m":NaN}}',
        headers={"Content-Type": "application/json"},
    )
    assert r_bw.status_code == 422

    r_pw = client.post(
        f"/api/projects/{proj.id}/studios/architecture/run",
        content='{"jurisdiction":"IN","prompt":"x","parameters":{"plot_width_m":NaN}}',
        headers={"Content-Type": "application/json"},
    )
    assert r_pw.status_code == 422

    r_inf = client.post(
        f"/api/projects/{proj.id}/studios/civil/run",
        content='{"jurisdiction":"IN","prompt":"x","parameters":{"design_speed_kmh":Infinity}}',
        headers={"Content-Type": "application/json"},
    )
    assert r_inf.status_code == 422

    r_prop = client.post(
        f"/api/projects/{proj.id}/studios/propagate",
        content='{"trigger_node":"site_and_loads","state":{"load_kn":NaN}}',
        headers={"Content-Type": "application/json"},
    )
    assert r_prop.status_code == 422
