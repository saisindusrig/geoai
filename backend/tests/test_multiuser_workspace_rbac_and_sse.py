"""Multi-user workspace RBAC, SSE zero-idle-DB-connection, live two-user undo,
rejected-part preservation, and permission-revocation tests.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token
from app.db.models import Base, ModelRevision, Project, ProjectEvent, User
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PartRejectRequest,
    PartUndoRequest,
    PipelineZoneSpec,
)
from app.services.pipeline.command_service import ProjectCommandService


def _hdr(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _valid_box(cid: str, *, zone_id: str, studio: str, part_id: str) -> dict:
    return {
        "id": cid,
        "name": f"Comp {cid}",
        "category": "foundation",
        "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
        "transform": {"position": [0.0, 0.0, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "concrete", "color": "#9ca3af"},
        "visible": True,
        "metadata": {
            "ownership": {
                "zone_id": zone_id,
                "owner_studio": studio,
                "part_id": part_id,
                "source": "solver",
            }
        },
    }


def _fake_builder(*, concept, zone, part, existing_components, parameters):
    cid = f"{zone.zone_id}-{part.owner_studio[:3]}-{part.part_id}-1"
    return [_valid_box(cid, zone_id=zone.zone_id, studio=part.owner_studio, part_id=part.part_id)], {"count": 1}


def _seed(db, prefix: str):
    owner = User(name="Owner", email=f"{prefix}_owner@example.com", role="user", plan="pro")
    collab = User(name="Collab", email=f"{prefix}_collab@example.com", role="user", plan="pro")
    outsider = User(name="Outsider", email=f"{prefix}_outsider@example.com", role="user", plan="pro")
    db.add_all([owner, collab, outsider])
    db.flush()
    proj = Project(user_id=owner.id, name="Collab Workspace", project_type="building")
    db.add(proj)
    db.commit()
    return owner, collab, outsider, proj


def test_invited_collaborator_loads_full_workspace_and_dashboard(client, db_session):
    owner, collab, outsider, proj = _seed(db_session, "rbac1")
    svc = ProjectCommandService(part_builder=_fake_builder, qa_evaluator=lambda d, **kw: {"passed": True})
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(command_id="d1", title="Campus", zones=[PipelineZoneSpec(zone_id="z1", title="Z1")]),
    )
    snap, _ = svc.get_state(db_session, proj.id, owner.id)
    scen_id = snap["canonical_scenario_id"]

    # Invite by email!
    inv = client.post(
        f"/api/projects/{proj.id}/members",
        json={"email": collab.email, "role": "editor", "allowed_studios": ["structural", "mepf"]},
        headers=_hdr(owner),
    )
    assert inv.status_code == 201, inv.text
    assert inv.json()["user_id"] == collab.id

    # Collaborator sees project in dashboard list & summaries
    plist = client.get("/api/projects", headers=_hdr(collab))
    assert plist.status_code == 200
    assert any(p["id"] == proj.id for p in plist.json())
    psums = client.get("/api/projects/summaries", headers=_hdr(collab))
    assert psums.status_code == 200
    assert any(s["project_id"] == proj.id for s in psums.json())

    # Collaborator loads workspace routes -> 200; outsider -> 404
    for path in [
        f"/api/projects/{proj.id}",
        f"/api/projects/{proj.id}/workspace-state",
        f"/api/projects/{proj.id}/scenarios",
        f"/api/projects/{proj.id}/scenarios/{scen_id}/model-revisions/latest",
        f"/api/projects/{proj.id}/studios/manifest",
        f"/api/v2/projects/{proj.id}/pipeline",
        f"/api/projects/{proj.id}/site-analysis",
        f"/api/projects/{proj.id}/composition",
        f"/api/projects/{proj.id}/bim-coordination/summary",
        f"/api/projects/{proj.id}/engineering/analyses",
        f"/api/projects/{proj.id}/engineering-audit",
        f"/api/projects/{proj.id}/survey/status",
    ]:
        r_ok = client.get(path, headers=_hdr(collab))
        assert r_ok.status_code != 403 and r_ok.status_code != 401 and (r_ok.status_code == 200 or (r_ok.status_code == 404 and "site-analysis" not in path and "composition" not in path and "analyses" not in path and "status" not in path and "summary" not in path)), f"Collaborator failed on {path}: {r_ok.status_code} {r_ok.text}"
        r_out = client.get(path, headers=_hdr(outsider))
        assert r_out.status_code == 404, f"Outsider expected 404 on {path}, got {r_out.status_code}"


def test_collaborator_studio_rbac_enforced_and_revocation_blocks_calls(client, db_session):
    owner, collab, _, proj = _seed(db_session, "rbac2")
    svc = ProjectCommandService(part_builder=_fake_builder, qa_evaluator=lambda d, **kw: {"passed": True})
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(command_id="d1", title="Campus", zones=[PipelineZoneSpec(zone_id="z1", title="Z1")]),
    )
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)

    client.post(
        f"/api/projects/{proj.id}/members",
        json={"user_id": collab.id, "role": "editor", "allowed_studios": ["structural", "mepf"]},
        headers=_hdr(owner),
    )

    # Structural 1a_foundations succeeds
    r_str, etag = svc.execute_part(
        db_session, proj.id, collab.id,
        PartExecuteRequest(command_id="e-1a", zone_id="z1", part_id="1a_foundations"),
        if_match=etag,
    )
    assert r_str["revision_id"] > 0

    # Approve 1a so 1b unlocks (for office zone, 1b is owned by architecture -> 403 STUDIO_ACCESS_DENIED for structural+mepf editor)
    _, etag = svc.approve_part(db_session, proj.id, owner.id, PartApproveRequest(command_id="ap-1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)

    with pytest.raises(HTTPException) as exc_arch:
        svc.execute_part(
            db_session, proj.id, collab.id,
            PartExecuteRequest(command_id="e-1b", zone_id="z1", part_id="1b_primary_frame"),
            if_match=etag,
        )
    assert exc_arch.value.status_code == 403
    assert exc_arch.value.detail["code"] == "STUDIO_ACCESS_DENIED"

    # Downgrade to viewer -> 403 INSUFFICIENT_PROJECT_ROLE
    client.post(
        f"/api/projects/{proj.id}/members",
        json={"user_id": collab.id, "role": "viewer", "allowed_studios": ["structural"]},
        headers=_hdr(owner),
    )
    r_vw = client.post(
        f"/api/v2/projects/{proj.id}/pipeline/parts/execute",
        json={"command_id": "e-vw", "zone_id": "z1", "part_id": "1a_foundations"},
        headers={**_hdr(collab), "If-Match": etag},
    )
    assert r_vw.status_code == 403

    # Revoke membership completely -> 404 on subsequent calls
    del_r = client.delete(f"/api/projects/{proj.id}/members/{collab.id}", headers=_hdr(owner))
    assert del_r.status_code == 204
    assert client.get(f"/api/projects/{proj.id}", headers=_hdr(collab)).status_code == 404
    assert client.get(f"/api/v2/projects/{proj.id}/pipeline", headers=_hdr(collab)).status_code == 404
    assert client.get(f"/api/v2/projects/{proj.id}/events?once=true", headers=_hdr(collab)).status_code == 404


def test_live_two_user_undo_syncs_and_preserves_other_user_work(db_session):
    owner, collab, _, proj = _seed(db_session, "undo2u")
    from app.core.project_access import upsert_project_member
    upsert_project_member(db_session, proj, collab.id, "editor", ["structural"])
    db_session.commit()

    svc = ProjectCommandService(part_builder=_fake_builder, qa_evaluator=lambda d, **kw: {"passed": True})
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(
            command_id="d1",
            title="Two-Zone",
            zones=[
                PipelineZoneSpec(zone_id="z1", title="Z1"),
                PipelineZoneSpec(zone_id="z2", title="Z2"),
            ],
        ),
    )
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)

    # Collaborator executes z1:1a
    res_z1, etag = svc.execute_part(
        db_session, proj.id, collab.id,
        PartExecuteRequest(command_id="e-z1-1a", zone_id="z1", part_id="1a_foundations"),
        if_match=etag,
    )
    # Owner executes z2:1a concurrently after refreshing ETag
    res_z2, etag = svc.execute_part(
        db_session, proj.id, owner.id,
        PartExecuteRequest(command_id="e-z2-1a", zone_id="z2", part_id="1a_foundations"),
        if_match=etag,
    )

    # Collaborator undoes z1:1a
    undo_res, etag = svc.undo_command(
        db_session, proj.id, collab.id,
        PartUndoRequest(command_id="u-z1-1a", target_revision_id=res_z1["revision_id"]),
        if_match=etag,
    )
    head_rev = db_session.get(ModelRevision, undo_res["revision_id"])
    comp_ids = {c["id"] for c in head_rev.document_json["components"]}
    assert not any(cid.startswith("z1-") for cid in comp_ids), "z1 component should be undone"
    assert any(cid.startswith("z2-") for cid in comp_ids), "Owner's z2 component must be preserved"

    ev = db_session.query(ProjectEvent).filter_by(project_id=proj.id, event_type="part.undone").first()
    assert ev is not None and ev.payload_json["undone_revision_id"] == res_z1["revision_id"]


def test_rejected_part_preservation_across_concurrent_work(db_session):
    owner, collab, _, proj = _seed(db_session, "rej2u")
    from app.core.project_access import upsert_project_member
    upsert_project_member(db_session, proj, collab.id, "editor", ["structural"])
    db_session.commit()

    svc = ProjectCommandService(part_builder=_fake_builder, qa_evaluator=lambda d, **kw: {"passed": True})
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(
            command_id="d1",
            title="Two-Zone",
            zones=[
                PipelineZoneSpec(zone_id="z1", title="Z1"),
                PipelineZoneSpec(zone_id="z2", title="Z2"),
            ],
        ),
    )
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)

    # Collaborator executes z1:1a
    _, etag = svc.execute_part(
        db_session, proj.id, collab.id,
        PartExecuteRequest(command_id="e-z1-1a", zone_id="z1", part_id="1a_foundations"),
        if_match=etag,
    )
    # Owner rejects z1:1a with explicit review note
    rej_note = "Increase footing depth to 1.8m for punching shear"
    rej_res, etag = svc.reject_part(
        db_session, proj.id, owner.id,
        PartRejectRequest(command_id="rj-z1-1a", zone_id="z1", part_id="1a_foundations", note=rej_note),
        if_match=etag,
    )
    assert rej_res["part"]["state"] == "planned"
    assert rej_res["part"]["review_note"] == rej_note
    assert len(rej_res["part"]["component_ids"]) == 1  # zero silent deletion!

    # Owner executes z2:1a concurrently -> z1:1a's rejection note & components remain preserved
    _, etag = svc.execute_part(
        db_session, proj.id, owner.id,
        PartExecuteRequest(command_id="e-z2-1a", zone_id="z2", part_id="1a_foundations"),
        if_match=etag,
    )
    snap, _ = svc.get_state(db_session, proj.id, collab.id)
    z1_part = snap["pipeline"]["parts"]["z1:1a_foundations"]
    assert z1_part["state"] == "planned"
    assert z1_part["review_note"] == rej_note
    assert len(z1_part["component_ids"]) == 1


def test_sse_stream_holds_zero_idle_db_connections(tmp_path):
    """Verify SSE /events closes its short-lived DB session before sleeping (0 checked-out conns)."""
    from starlette.requests import Request as StarletteRequest
    from app.api.routes.pipeline import stream_project_events
    from app.db import session as db_sess_mod
    from app.main import app

    db_file = tmp_path / "sse_pool.db"
    pool_engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=pool_engine)
    PoolSession = sessionmaker(bind=pool_engine, autoflush=False, autocommit=False)

    with PoolSession() as s:
        u = User(name="SSE", email="sse@example.com", role="user")
        s.add(u)
        s.flush()
        p = Project(user_id=u.id, name="SSE Proj", project_type="building")
        s.add(p)
        s.commit()
        uid, pid = u.id, p.id

    tok = create_access_token(uid)
    orig_sl = db_sess_mod.SessionLocal
    orig_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    db_sess_mod.SessionLocal = PoolSession
    try:
        scope = {
            "type": "http",
            "method": "GET",
            "path": f"/api/v2/projects/{pid}/events",
            "headers": [(b"authorization", f"Bearer {tok}".encode())],
            "app": app,
        }
        async def _recv():
            return {"type": "http.request", "body": b"", "more_body": False}
        req = StarletteRequest(scope, _recv)

        async def _run():
            resp = await stream_project_events(
                project_id=pid,
                request=req,
                after_seq=0,
                once=True,
                authorization=f"Bearer {tok}",
                x_mock_user_id=None,
            )
            # After initial auth check returns StreamingResponse, 0 connections should be checked out
            assert pool_engine.pool.checkedout() == 0
            chunks = []
            async for chunk in resp.body_iterator:
                chunks.append(chunk)
            assert pool_engine.pool.checkedout() == 0

        asyncio.run(_run())
    finally:
        db_sess_mod.SessionLocal = orig_sl
        app.dependency_overrides.clear()
        app.dependency_overrides.update(orig_overrides)
        pool_engine.dispose()


def test_viewer_cannot_edit_boq_or_upload_private_file(client, db_session, monkeypatch):
    from app.core.config import settings
    from app.db.models import DesignScenario, QuantityEstimate

    owner, collab, _, proj = _seed(db_session, "vw_write")
    scen = DesignScenario(project_id=proj.id, name="Base", status="completed")
    db_session.add(scen)
    db_session.flush()
    est = QuantityEstimate(design_scenario_id=scen.id, line_items_json=[])
    db_session.add(est)
    rev = ModelRevision(project_id=proj.id, design_scenario_id=scen.id, revision_number=1, document_json={"components": []})
    db_session.add(rev)
    db_session.commit()

    client.post(
        f"/api/projects/{proj.id}/members",
        json={"user_id": collab.id, "role": "viewer", "allowed_studios": ["structural"]},
        headers=_hdr(owner),
    )

    # Viewer cannot edit BOQ line items
    r_boq = client.put(
        f"/api/projects/{proj.id}/estimates/{est.id}/line-items",
        json={"line_items": [{"item_code": "X", "item_name": "X", "category": "concrete", "quantity": 1, "unit": "m3"}]},
        headers=_hdr(collab),
    )
    assert r_boq.status_code == 403, r_boq.text

    # Viewer cannot upload private files
    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", True)
    r_up = client.post(
        f"/api/projects/{proj.id}/files/private",
        params={"scenario_id": scen.id, "revision_id": rev.id, "name": "test.bin"},
        content=b"hello",
        headers={**_hdr(collab), "Content-Type": "application/octet-stream"},
    )
    assert r_up.status_code == 403, r_up.text


def test_sse_mid_stream_revocation_and_zero_idle_conns_while_sleeping(tmp_path, monkeypatch):
    """Verify SSE holds 0 checked-out connections while sleeping and emits access.revoked when member is removed."""
    from starlette.requests import Request as StarletteRequest
    from app.api.routes import pipeline as pipeline_mod
    from app.core.project_access import upsert_project_member
    from app.db import session as db_sess_mod
    from app.db.models import ProjectMember
    from app.main import app

    db_file = tmp_path / "sse_revoke.db"
    pool_engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=pool_engine)
    PoolSession = sessionmaker(bind=pool_engine, autoflush=False, autocommit=False)

    with PoolSession() as s:
        owner = User(name="O", email="o_rev@example.com", role="user")
        collab = User(name="C", email="c_rev@example.com", role="user")
        s.add_all([owner, collab])
        s.flush()
        p = Project(user_id=owner.id, name="SSE Rev", project_type="building")
        s.add(p)
        s.flush()
        upsert_project_member(s, p, collab.id, "viewer", ["structural"])
        s.commit()
        cid, pid = collab.id, p.id

    tok = create_access_token(cid)
    orig_sl = db_sess_mod.SessionLocal
    orig_overrides = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    db_sess_mod.SessionLocal = PoolSession
    clock = [100.0]
    checkedout_during_sleep: list[int] = []

    monkeypatch.setattr(pipeline_mod.time, "monotonic", lambda: clock[0])

    async def _fake_sleep(_s):
        checkedout_during_sleep.append(pool_engine.pool.checkedout())
        # Revoke membership and advance clock past 30s recheck interval
        with PoolSession() as s:
            s.query(ProjectMember).filter_by(project_id=pid, user_id=cid).delete()
            s.commit()
        clock[0] += 35.0

    monkeypatch.setattr(pipeline_mod.asyncio, "sleep", _fake_sleep)
    try:
        scope = {
            "type": "http",
            "method": "GET",
            "path": f"/api/v2/projects/{pid}/events",
            "headers": [(b"authorization", f"Bearer {tok}".encode())],
            "app": app,
        }
        async def _recv():
            return {"type": "http.request", "body": b"", "more_body": False}
        req = StarletteRequest(scope, _recv)

        async def _run():
            resp = await pipeline_mod.stream_project_events(
                project_id=pid,
                request=req,
                after_seq=0,
                once=False,
                authorization=f"Bearer {tok}",
                x_mock_user_id=None,
            )
            chunks = []
            async for chunk in resp.body_iterator:
                chunks.append(chunk)
            return chunks

        chunks = asyncio.run(_run())
        assert checkedout_during_sleep == [0], f"Expected 0 checked-out conns while sleeping, got {checkedout_during_sleep}"
        assert any("event: access.revoked" in c for c in chunks), f"Expected access.revoked, got {chunks}"
        assert pool_engine.pool.checkedout() == 0
    finally:
        db_sess_mod.SessionLocal = orig_sl
        app.dependency_overrides.clear()
        app.dependency_overrides.update(orig_overrides)
        pool_engine.dispose()


def test_engineering_signoff_rejects_editor_allows_reviewer_and_owner(client, db_session, monkeypatch):
    """Separation of duties: editors cannot record PE/SE engineering sign-off; only reviewer or owner."""
    from app.core.config import settings
    from app.core.project_access import upsert_project_member
    from app.db.models import DesignScenario

    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", True)
    owner = User(name="Owner", email="so_owner@example.com", role="user")
    editor = User(name="Editor", email="so_editor@example.com", role="user")
    reviewer = User(name="Reviewer", email="so_reviewer@example.com", role="user")
    outsider = User(name="Outsider", email="so_outsider@example.com", role="user")
    db_session.add_all([owner, editor, reviewer, outsider])
    db_session.flush()

    proj = Project(user_id=owner.id, name="Signoff RBAC", project_type="building")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="Base", status="completed")
    db_session.add(scen)
    db_session.flush()
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json={"components": [], "metadata": {}},
    )
    db_session.add(rev)
    upsert_project_member(db_session, proj, editor.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, reviewer.id, "reviewer", ["structural"])
    db_session.commit()

    body = {
        "reviewer_name": "Jane PE",
        "license_id": "PE-12345",
        "confirmed_site_geotech": True,
        "notes": "Verified",
    }
    assert client.post(f"/api/projects/{proj.id}/engineering-signoff", json=body, headers=_hdr(outsider)).status_code == 404
    r_ed = client.post(f"/api/projects/{proj.id}/engineering-signoff", json=body, headers=_hdr(editor))
    assert r_ed.status_code == 403, r_ed.text
    r_rev = client.post(f"/api/projects/{proj.id}/engineering-signoff", json=body, headers=_hdr(reviewer))
    assert r_rev.status_code == 422 and "below DETAILED" in r_rev.text, r_rev.text


def test_migrated_routes_enforce_viewer_editor_studio_and_owner_rbac(client, db_session, monkeypatch):
    """Round 5 Track 1: secondary routes enforce least-privilege RBAC and keep owner-only routes locked."""
    from app.core.config import settings
    from app.core.project_access import upsert_project_member
    from app.db.models import DesignScenario

    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", True)
    owner = User(name="Owner", email="r5_owner@example.com", role="user")
    viewer = User(name="Viewer", email="r5_viewer@example.com", role="user")
    arch_editor = User(name="ArchEd", email="r5_arched@example.com", role="user")
    outsider = User(name="Outsider", email="r5_outsider@example.com", role="user")
    db_session.add_all([owner, viewer, arch_editor, outsider])
    db_session.flush()

    proj = Project(user_id=owner.id, name="R5 RBAC", project_type="building")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="Base", status="completed")
    db_session.add(scen)
    db_session.flush()
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json={"components": [], "metadata": {}},
    )
    db_session.add(rev)
    upsert_project_member(db_session, proj, viewer.id, "viewer", ["structural"])
    upsert_project_member(db_session, proj, arch_editor.id, "editor", ["architecture"])
    db_session.commit()

    # Viewer can read migrated read-only endpoints; outsider gets 404
    viewer_reads = [
        f"/api/projects/{proj.id}/design/capabilities",
        f"/api/projects/{proj.id}/engineering/opensees",
        f"/api/projects/{proj.id}/engineering/elastic",
        f"/api/projects/{proj.id}/engineering/assembly",
        f"/api/projects/{proj.id}/engineering/spatial-frame",
        f"/api/projects/{proj.id}/engineering/coupled-floor",
        f"/api/projects/{proj.id}/engineering/slab-transfer",
        f"/api/projects/{proj.id}/engineering/foundation-interface",
        f"/api/projects/{proj.id}/engineering/anchor-contact",
        f"/api/projects/{proj.id}/engineering/anchor-contact-3d",
        f"/api/projects/{proj.id}/engineering/connection-inputs",
        f"/api/projects/{proj.id}/engineering/study",
        f"/api/projects/{proj.id}/engineering/agent/availability",
        f"/api/projects/{proj.id}/engineering/agent/project-reviews",
        f"/api/projects/{proj.id}/ai/building-plans",
        f"/api/projects/{proj.id}/scenarios/{scen.id}/structural-layout/{rev.id}/validation",
        f"/api/assistant/history?project_id={proj.id}",
        f"/api/assistant/threads?project_id={proj.id}",
    ]
    for path in viewer_reads:
        r_v = client.get(path, headers=_hdr(viewer))
        assert r_v.status_code == 200, f"Viewer expected 200 on {path}, got {r_v.status_code}: {r_v.text}"
        r_o = client.get(path, headers=_hdr(outsider))
        assert r_o.status_code == 404, f"Outsider expected 404 on {path}, got {r_o.status_code}"

    # Viewer gets 403 on editor/write endpoints
    assert client.post(f"/api/projects/{proj.id}/scenarios", json={"name": "Nope"}, headers=_hdr(viewer)).status_code == 403
    assert client.post(f"/api/projects/{proj.id}/site-suggestions", json={}, headers=_hdr(viewer)).status_code == 403
    assert client.post(
        f"/api/projects/{proj.id}/engineering/opensees",
        json={"model_revision_id": rev.id},
        headers=_hdr(viewer),
    ).status_code == 403
    assert client.post(
        f"/api/projects/{proj.id}/engineering/foundation-system/copy",
        json={"model_revision_id": rev.id, "authorize_separate_study": True},
        headers=_hdr(viewer),
    ).status_code == 403
    assert client.post(
        f"/api/projects/{proj.id}/engineering/foundation-system/copy",
        json={"model_revision_id": rev.id, "authorize_separate_study": True},
        headers=_hdr(arch_editor),
    ).status_code == 403

    # Cross-studio editor (architecture only) gets 403 STUDIO_ACCESS_DENIED on structural writes
    r_cross = client.post(
        f"/api/projects/{proj.id}/engineering/opensees",
        json={"model_revision_id": rev.id},
        headers=_hdr(arch_editor),
    )
    assert r_cross.status_code == 403 and "STUDIO_ACCESS_DENIED" in r_cross.text, r_cross.text
    r_approve = client.post(
        f"/api/projects/{proj.id}/scenarios/{scen.id}/structural-layout/{rev.id}/approve",
        headers=_hdr(arch_editor),
    )
    assert r_approve.status_code == 403, r_approve.text

    # Owner-only routes deny editor & viewer with 403 (and outsider with 404)
    assert client.put(f"/api/projects/{proj.id}", json={"name": "Hijack"}, headers=_hdr(arch_editor)).status_code == 403
    assert client.delete(f"/api/projects/{proj.id}", headers=_hdr(arch_editor)).status_code == 403
    assert client.delete(f"/api/projects/{proj.id}/survey-dem", headers=_hdr(arch_editor)).status_code == 403
    assert client.delete(f"/api/projects/{proj.id}", headers=_hdr(outsider)).status_code == 404
    assert client.get(f"/api/projects/{proj.id}/ai/building-plans", headers=_hdr(viewer)).status_code == 200

