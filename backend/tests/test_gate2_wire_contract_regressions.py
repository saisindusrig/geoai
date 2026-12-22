"""Gate 2 regression tests for backend-to-frontend studio wire contracts."""

from __future__ import annotations

from types import SimpleNamespace

from app.db.models import Project, User
from app.services.assistant import site_tools


def _seed_project(db_session) -> Project:
    user = db_session.get(User, 1)
    if user is None:
        user = User(id=1, name="Regression User", email="gate2@struvocivil.test", role="admin", plan="admin")
        db_session.add(user)
        db_session.flush()
    project = Project(
        user_id=1,
        name="Gate 2 Wire Contract Project",
        project_type="building",
        location_name="Pune",
        center_lat=18.5204,
        center_lng=73.8567,
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    return project


def test_all_studio_2d_views_carry_renderable_payload(client, db_session):
    """Every Studio2DViewPayload emitted by POST /{studio}/run must carry at least one renderable field."""
    project = _seed_project(db_session)
    for studio_id in ("architecture", "structural", "mepf", "civil"):
        resp = client.post(f"/api/projects/{project.id}/studios/{studio_id}/run", json={"jurisdiction": "IN"})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        for view in data["views_2d"]:
            has_content = any(
                [
                    bool(view.get("svg")),
                    bool(view.get("layers")),
                    bool(view.get("graph") and (view["graph"].get("nodes") or [])),
                    bool(view.get("series")),
                    bool(view.get("scalar_grid")),
                ]
            )
            assert has_content, (
                f"{studio_id} view {view['view_id']!r} (kind={view['kind']!r}) has no renderable payload "
                "(svg/layers/graph/series/scalar_grid are all empty/None)."
            )


def test_mepf_views_do_not_collide_hap_and_cfd_on_same_kind(client, db_session):
    """MEPF HAP 24h load profile and CFD thermal slice must not share the same view kind."""
    project = _seed_project(db_session)
    resp = client.post(f"/api/projects/{project.id}/studios/mepf/run", json={"jurisdiction": "IN"})
    assert resp.status_code == 200, resp.text
    views = resp.json()["views_2d"]
    kinds_by_id = {v["view_id"]: v["kind"] for v in views}
    assert "mepf_hap_24h_load_profile" in kinds_by_id
    assert "mepf_cfd_thermal_slice" in kinds_by_id
    assert kinds_by_id["mepf_hap_24h_load_profile"] != kinds_by_id["mepf_cfd_thermal_slice"], (
        f"MEPF views collide on kind={kinds_by_id['mepf_hap_24h_load_profile']!r}; "
        "Studio2DCanvasPane keys tabs by kind so the second view is unreachable."
    )


def test_generate_studio_2d_sheet_respects_storey_index(db_session):
    """Requesting storey_index=1 for architecture plan must return storey 1, not always storey 0."""
    project = _seed_project(db_session)
    req = SimpleNamespace(
        page=f"/projects/{project.id}/workspace",
        project_id=project.id,
        revision_id=None,
        selected_ids=[],
        dirty=False,
        active_studio="architecture",
    )
    res0 = site_tools.execute(
        "generate_studio_2d_sheet",
        {"project_id": project.id, "studio_id": "architecture", "view_kind": "plan", "storey_index": 0},
        db_session,
        1,
        req,
    )
    res1 = site_tools.execute(
        "generate_studio_2d_sheet",
        {"project_id": project.id, "studio_id": "architecture", "view_kind": "plan", "storey_index": 1},
        db_session,
        1,
        req,
    )
    assert res0["view"]["view_id"] != res1["view"]["view_id"], (
        f"generate_studio_2d_sheet ignored storey_index=1 and returned {res1['view']['view_id']!r} again."
    )
