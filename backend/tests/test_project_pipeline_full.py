"""End-to-end 3-zone collaborative pipeline walkthrough (Increment 3 & 4 verification).

Covers:
  - Z1 PEB Crane Hangar + Z2 2-Storey Office + Z3 Road & Bridge
  - Typology-based inapplicable part skipping
  - Full part progression (1A..1C, 2A..2C, 3A..3C, 4A..4C) into Stage 5 Final Release
  - Geometry-aware MEPF trunk clearance (>= 45 mm below actual built beam soffit)
  - >5% reaction delta reopening 1A foundations as stale
  - All 7 Assistant pipeline tools registered in site_tools.REGISTRY
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Project, User
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    FinalReleaseRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PipelineZoneSpec,
    SharedInterfaceSpec,
)
from app.services.pipeline.command_service import ProjectCommandService





def test_full_three_zone_walkthrough_geometry_aware_mepf_and_final_release(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'full_pipeline.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        owner = User(name="Owner", email="full@example.com", role="user", plan="free")
        db.add(owner)
        db.flush()
        proj = Project(user_id=owner.id, name="3-Zone Campus", project_type="building", status="draft", units="metric")
        db.add(proj)
        db.commit()

        svc = ProjectCommandService()
        draft = ConceptDraftRequest(
            command_id="f-draft",
            title="3-Zone Logistics Hub",
            datum_elevation_m=10.0,
            zones=[
                PipelineZoneSpec(zone_id="z1_hangar", title="Z1 Hangar", typology="hangar", origin_m=(0, 0, 0), width_m=24, depth_m=18, height_m=9, floors=1, datum_elevation_m=10.0, primary_studio="structural"),
                PipelineZoneSpec(zone_id="z2_office", title="Z2 Office", typology="office", origin_m=(40, 0, 0), width_m=16, depth_m=12, height_m=7, floors=2, datum_elevation_m=10.0, primary_studio="architecture"),
                PipelineZoneSpec(zone_id="z3_road", title="Z3 Road & Bridge", typology="road", origin_m=(0, 35, 0), width_m=14, depth_m=60, height_m=2, floors=1, datum_elevation_m=10.0, primary_studio="civil"),
            ],
            interfaces=[
                SharedInterfaceSpec(interface_id="iface_z1_z3", title="Site Datum", owner_studio="civil", referenced_zone_ids=["z1_hangar", "z2_office", "z3_road"], datum_elevation_m=10.0),
            ],
        )
        _, etag = svc.draft_concept(db, proj.id, owner.id, draft)
        res, etag = svc.approve_concept(db, proj.id, owner.id, ConceptApproveRequest(command_id="f-appr"), if_match=etag)
        parts = res["pipeline"]["parts"]

        # Typology-based inapplicable checks
        assert parts["z3_road:1a_foundations"]["state"] == "inapplicable"
        assert parts["z3_road:2c_rooms_partitions"]["state"] == "inapplicable"
        assert parts["z1_hangar:4b_roads_corridors"]["state"] == "inapplicable"
        assert parts["z1_hangar:2c_rooms_partitions"]["state"] == "inapplicable"  # single-storey hangar

        # Execute & approve every applicable part in topological order
        step = 0
        while True:
            state_snap, etag = svc.get_state(db, proj.id, owner.id)
            cur_parts = state_snap["pipeline"]["parts"]
            ready = [k for k, p in cur_parts.items() if p["state"] in ("pending", "planned", "stale")]
            if not ready:
                break
            for pk in sorted(ready):
                step += 1
                zid, pid = pk.split(":", 1)
                ex_res, etag = svc.execute_part(
                    db, proj.id, owner.id,
                    PartExecuteRequest(command_id=f"f-ex-{step}", zone_id=zid, part_id=pid),
                    if_match=etag,
                )
                assert ex_res["part"]["state"] == "awaiting_review"
                _, etag = svc.approve_part(
                    db, proj.id, owner.id,
                    PartApproveRequest(command_id=f"f-ap-{step}", zone_id=zid, part_id=pid),
                    if_match=etag,
                )

        # Verify geometry-aware MEPF trunk clearance on Z2 Office (>= 45 mm below built beam soffit)
        final_snap, etag = svc.get_state(db, proj.id, owner.id)
        trunk_metrics = final_snap["pipeline"]["parts"]["z2_office:3b_main_trunks"]["metrics"]
        assert trunk_metrics["beam_soffit_z"] is not None
        assert trunk_metrics["clearance_mm"] >= 45.0

        # Final release succeeds once all applicable parts are approved
        rel_res, rel_etag = svc.finalize_release(db, proj.id, owner.id, FinalReleaseRequest(command_id="f-rel"), if_match=etag)
        assert rel_res["final_release_approved"] is True
        assert rel_res["pipeline"]["stage"] == "final_release"
        rel_rev_id = rel_res["revision_id"]
        assert rel_res["pipeline"]["final_release_revision_id"] == rel_rev_id
        from app.db.models import GeneratedFile, ProjectHead
        from app.services.pipeline.command_service import _build_release_export_artifacts

        head_after_rel = db.get(ProjectHead, proj.id)
        assert head_after_rel is not None and head_after_rel.head_revision_id == rel_rev_id

        artifacts = rel_res["export_artifacts"]
        assert artifacts == rel_res["pipeline"]["final_release_artifacts"]
        by_fmt = {a["format"]: a for a in artifacts}
        assert set(by_fmt.keys()) == {"glb", "ifc", "dstv", "landxml"}
        for fmt, desc in by_fmt.items():
            assert desc["revision_id"] == rel_rev_id
            assert f"revision_id={rel_rev_id}" in desc["url"]
            assert desc["status"] == "not_yet_generated", f"{fmt} should not false-pass as available"
        assert by_fmt["glb"]["url"].startswith(f"/api/projects/{proj.id}/exports/model.glb?")
        assert by_fmt["ifc"]["url"].startswith(f"/api/projects/{proj.id}/exports/model.ifc?")
        assert by_fmt["dstv"]["url"].startswith(f"/api/projects/{proj.id}/exports/model.nc1?")
        assert by_fmt["landxml"]["url"].startswith(f"/api/projects/{proj.id}/studios/civil/exports/landxml?")

        # Verify _build_release_export_artifacts flips only revision-matched, non-empty, PUBLISHED/legacy rows
        db.add_all([
            GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id - 1, file_type="ifc", file_url="/stale.ifc"),
            GeneratedFile(
                project_id=proj.id,
                model_revision_id=rel_rev_id,
                file_type="ifc",
                file_url="/pending.ifc",
                metadata_json={"publication_state": "PENDING"},
            ),
            GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id, file_type="landxml", file_url=""),
            GeneratedFile(
                project_id=proj.id,
                model_revision_id=rel_rev_id,
                file_type="glb",
                file_url="/current.glb",
                metadata_json={"publication_state": "PUBLISHED"},
            ),
            GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id, file_type="nc1", file_url="/current.nc1"),
        ])
        db.commit()
        refreshed = {a["format"]: a for a in _build_release_export_artifacts(db, proj.id, rel_rev_id)}
        assert refreshed["glb"]["status"] == "available"
        assert refreshed["dstv"]["status"] == "available"
        assert refreshed["ifc"]["status"] == "not_yet_generated"  # stale and PENDING rows must not false-pass
        assert refreshed["landxml"]["status"] == "not_yet_generated"  # empty file_url must not false-pass

        # get_state dynamically refreshes final_release_artifacts without altering head ETag
        live_snap, live_etag = svc.get_state(db, proj.id, owner.id)
        assert live_etag == rel_etag
        live_by_fmt = {a["format"]: a for a in live_snap["pipeline"]["final_release_artifacts"]}
        assert live_by_fmt["glb"]["status"] == "available"
        assert live_by_fmt["dstv"]["status"] == "available"
        assert live_by_fmt["ifc"]["status"] == "not_yet_generated"
        assert live_by_fmt["landxml"]["status"] == "not_yet_generated"
    finally:
        db.close()


def test_reaction_delta_above_5_percent_reopens_foundations_as_stale(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'rxn_pipeline.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        owner = User(name="Owner", email="rxn@example.com", role="user", plan="free")
        db.add(owner)
        db.flush()
        proj = Project(user_id=owner.id, name="Reaction Delta", project_type="building", status="draft", units="metric")
        db.add(proj)
        db.commit()

        svc = ProjectCommandService()
        _, etag = svc.draft_concept(db, proj.id, owner.id, ConceptDraftRequest(
            command_id="r-d", title="Hangar",
            zones=[PipelineZoneSpec(zone_id="z1", title="Z1", typology="hangar", primary_studio="structural")],
        ))
        _, etag = svc.approve_concept(db, proj.id, owner.id, ConceptApproveRequest(command_id="r-a"), if_match=etag)
        _, etag = svc.execute_part(db, proj.id, owner.id, PartExecuteRequest(command_id="r-e1", zone_id="z1", part_id="1a_foundations", parameters={"preliminary_reaction_kn": 200.0}), if_match=etag)
        _, etag = svc.approve_part(db, proj.id, owner.id, PartApproveRequest(command_id="r-a1", zone_id="z1", part_id="1a_foundations"), if_match=etag)

        # Frame reaction increases from 200 -> 260 kN (+30% > 5%) -> 1a_foundations becomes stale
        res, _ = svc.execute_part(db, proj.id, owner.id, PartExecuteRequest(command_id="r-e2", zone_id="z1", part_id="1b_primary_frame", parameters={"governing_reaction_kn": 260.0}), if_match=etag)
        ftg = res["pipeline"]["parts"]["z1:1a_foundations"]
        assert ftg["state"] == "stale"
        assert "+30.0%" in ftg["stale_reason"]
    finally:
        db.close()


def test_assistant_registers_all_7_pipeline_tools():
    from app.services.assistant import site_tools

    expected = {
        "get_project_pipeline_state",
        "draft_project_concept",
        "approve_project_concept",
        "preview_and_plan_pipeline_part",
        "execute_pipeline_part",
        "approve_pipeline_part",
        "undo_pipeline_part",
    }
    assert expected.issubset(set(site_tools.REGISTRY.keys()))


def test_security_and_state_regressions(tmp_path):
    """Verify RBAC on auto_run_stage_parts, locked/approved plan rejection, failed command retry,
    persisted current_revision_id, and 404 on uninitialized reject/revise."""
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import pytest

    from app.core.project_access import upsert_project_member
    from app.db.models import Base, ModelRevision, Project, User
    from app.domain.project_pipeline import (
        ConceptApproveRequest,
        ConceptDraftRequest,
        PartApproveRequest,
        PartExecuteRequest,
        PartPlanRequest,
        PartRejectRequest,
        PartReviseRequest,
        PipelineZoneSpec,
    )
    from app.services.pipeline.command_service import ProjectCommandService

    engine = create_engine(f"sqlite:///{tmp_path / 'reg.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        owner = User(name="O", email="o@e.com", role="user", plan="free")
        str_ed = User(name="S", email="s@e.com", role="user", plan="free")
        db.add_all([owner, str_ed])
        db.flush()
        proj = Project(user_id=owner.id, name="Reg", project_type="building", status="draft", units="metric")
        db.add(proj)
        db.flush()
        upsert_project_member(db, proj, str_ed.id, "editor", ["structural"])
        db.commit()

        svc = ProjectCommandService()

        # reject/revise on uninitialized pipeline -> 404 (not AttributeError)
        with pytest.raises(HTTPException) as exc:
            svc.reject_part(db, proj.id, owner.id, PartRejectRequest(command_id="rj-0", zone_id="z1", part_id="1a_foundations"))
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException) as exc:
            svc.revise_part(db, proj.id, owner.id, PartReviseRequest(command_id="rv-0", zone_id="z1", part_id="1a_foundations"))
        assert exc.value.status_code == 404

        # Draft & approve concept with 2-storey office (has both structural 2b and architecture 2c)
        _, etag = svc.draft_concept(
            db, proj.id, owner.id,
            ConceptDraftRequest(
                command_id="d1",
                title="Office",
                zones=[PipelineZoneSpec(zone_id="z1", title="Z1", typology="office", width_m=16, depth_m=12, height_m=7, floors=2, primary_studio="structural")],
            ),
        )
        _, etag = svc.approve_concept(db, proj.id, owner.id, ConceptApproveRequest(command_id="a0"), if_match=etag)

        # plan_part on locked 1b -> 409 PREREQUISITES_NOT_MET
        with pytest.raises(HTTPException) as exc:
            svc.plan_part(db, proj.id, str_ed.id, PartPlanRequest(command_id="pl-lock", zone_id="z1", part_id="1b_primary_frame"), if_match=etag)
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "PREREQUISITES_NOT_MET"

        # Execute 1a with forced failure, then retry the EXACT SAME command_id -> must succeed (no IntegrityError)
        fail_svc = ProjectCommandService(part_builder=lambda **_kw: ([], {}))
        with pytest.raises(HTTPException) as exc:
            fail_svc.execute_part(db, proj.id, str_ed.id, PartExecuteRequest(command_id="retry-1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)
        assert exc.value.status_code == 422

        ex_res, etag = svc.execute_part(db, proj.id, str_ed.id, PartExecuteRequest(command_id="retry-1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)
        # current_revision_id must be persisted in ModelRevision.document_json (not only HTTP response)
        db.expire_all()
        snap, _ = svc.get_state(db, proj.id, str_ed.id)
        assert snap["pipeline"]["parts"]["z1:1a_foundations"]["current_revision_id"] == ex_res["revision_id"]
        rev_row = db.get(ModelRevision, ex_res["revision_id"])
        assert rev_row.document_json["metadata"]["pipeline"]["parts"]["z1:1a_foundations"]["current_revision_id"] == ex_res["revision_id"]

        # Approve 1a, then plan_part on approved 1a -> 409 PART_APPROVED_REVISION_REQUIRED
        _, etag = svc.approve_part(db, proj.id, owner.id, PartApproveRequest(command_id="ap-1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)
        with pytest.raises(HTTPException) as exc:
            svc.plan_part(db, proj.id, str_ed.id, PartPlanRequest(command_id="pl-app", zone_id="z1", part_id="1a_foundations"), if_match=etag)
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "PART_APPROVED_REVISION_REQUIRED"

        # Approve 1b and 2a so both 2b (structural) and 2c (architecture) are unlocked in internal_structure
        for pid in ("1b_primary_frame", "2a_slabs_cores"):
            _, etag = svc.execute_part(db, proj.id, owner.id, PartExecuteRequest(command_id=f"ex-{pid}", zone_id="z1", part_id=pid), if_match=etag)
            _, etag = svc.approve_part(db, proj.id, owner.id, PartApproveRequest(command_id=f"ap-{pid}", zone_id="z1", part_id=pid), if_match=etag)

        # Structural-only editor runs 2b with auto_run_stage_parts=True -> must NOT execute architecture-owned 2c!
        ar_res, _ = svc.execute_part(
            db, proj.id, str_ed.id,
            PartExecuteRequest(command_id="ex-2b-ar", zone_id="z1", part_id="2b_connections_rebar", auto_run_stage_parts=True),
            if_match=etag,
        )
        assert "z1:2b_connections_rebar" in ar_res["executed_parts"]
        assert "z1:2c_rooms_partitions" not in ar_res["executed_parts"]
        assert ar_res["pipeline"]["parts"]["z1:2c_rooms_partitions"]["state"] == "pending"
    finally:
        db.close()


def test_http_pipeline_routes_events_and_members(tmp_path):
    """HTTP-level TestClient test for /api/v2/projects/{id}/pipeline/..., /events?once=true,
    ETag / If-Match 412, /api/projects/{id}/members, and studio federate_part guard."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.security import get_current_user, get_current_user_id
    from app.db.models import Base, Project, User
    from app.db.session import get_db
    from app.main import app

    engine = create_engine(f"sqlite:///{tmp_path / 'http_pipe.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    seed_db = SessionLocal()
    owner = User(name="Owner", email="ho@e.com", role="user", plan="free")
    collab = User(name="Collab", email="hc@e.com", role="user", plan="free")
    seed_db.add_all([owner, collab])
    seed_db.flush()
    proj = Project(user_id=owner.id, name="HTTP Pipe", project_type="building", status="draft", units="metric")
    seed_db.add(proj)
    seed_db.commit()
    proj_id, owner_id, collab_id = proj.id, owner.id, collab.id
    seed_db.close()

    active_user = {"id": owner_id}

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    def _override_uid():
        return active_user["id"]

    def _override_user():
        s = SessionLocal()
        try:
            u = s.get(User, active_user["id"])
            s.expunge(u)
            return u
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user_id] = _override_uid
    app.dependency_overrides[get_current_user] = _override_user
    try:
        client = TestClient(app)
        # Add collaborator via /api/projects/{id}/members
        r_mem = client.post(
            f"/api/projects/{proj_id}/members",
            json={"user_id": collab_id, "role": "editor", "allowed_studios": ["structural"]},
        )
        assert r_mem.status_code in (200, 201), r_mem.text
        r_list = client.get(f"/api/projects/{proj_id}/members")
        assert r_list.status_code == 200
        members_data = r_list.json()
        assert any(m["user_id"] == collab_id for m in members_data)

        # Collaborator can read studio manifest (viewer RBAC)
        active_user["id"] = collab_id
        r_man = client.get(f"/api/projects/{proj_id}/studios/manifest")
        assert r_man.status_code == 200, r_man.text
        active_user["id"] = owner_id

        # Draft concept via HTTP
        r_d = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/concept/draft",
            json={
                "command_id": "http-d1",
                "title": "HTTP Concept",
                "zones": [{"zone_id": "z1", "title": "Z1", "typology": "hangar", "width_m": 20, "depth_m": 15, "height_m": 8, "floors": 1, "primary_studio": "structural"}],
            },
        )
        assert r_d.status_code == 200, r_d.text
        etag1 = r_d.headers["etag"]

        # Approve concept
        r_a = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/concept/approve",
            headers={"If-Match": etag1},
            json={"command_id": "http-a1"},
        )
        assert r_a.status_code == 200, r_a.text
        etag2 = r_a.headers["etag"]
        assert etag2 != etag1

        # Stale If-Match -> 412
        r_stale = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/parts/execute",
            headers={"If-Match": etag1},
            json={"command_id": "http-e-stale", "zone_id": "z1", "part_id": "1a_foundations"},
        )
        assert r_stale.status_code == 412

        # Execute 1a with fresh ETag
        r_e = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/parts/execute",
            headers={"If-Match": etag2},
            json={"command_id": "http-e1", "zone_id": "z1", "part_id": "1a_foundations"},
        )
        assert r_e.status_code == 200, r_e.text
        etag3 = r_e.headers["etag"]

        # Direct studio run with merge_mode='federate_part' missing zone_id/part_id -> 422 (no whole-scene overwrite!)
        r_st = client.post(
            f"/api/projects/{proj_id}/studios/structural/run",
            headers={"If-Match": etag3},
            json={"merge_mode": "federate_part", "persist_revision": True},
        )
        assert r_st.status_code == 422, r_st.text

        # SSE /events?once=true&after_seq=1 replays seq 2 and 3
        r_ev = client.get(f"/api/v2/projects/{proj_id}/events?once=true&after_seq=1")
        assert r_ev.status_code == 200
        assert "event: concept.approved" in r_ev.text
        assert "event: part.executed" in r_ev.text
        assert "event: concept.drafted" not in r_ev.text

        # GET /pipeline returns ETag matching etag3
        r_get = client.get(f"/api/v2/projects/{proj_id}/pipeline")
        assert r_get.status_code == 200
        assert r_get.headers["etag"] == etag3

        # LandXML export respects revision_id (unknown revision -> 404)
        r_lxml = client.get(f"/api/projects/{proj_id}/studios/civil/exports/landxml?revision_id=999999")
        assert r_lxml.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_http_studio_run_federate_part_happy_path(tmp_path, monkeypatch):
    """Happy-path HTTP TestClient test for POST /api/projects/{id}/studios/{studio}/run
    with merge_mode='federate_part' and valid zone_id/part_id:
    - delegates through ProjectCommandService.execute_part
    - updates project_heads
    - emits project_events
    - preserves unrelated zones and unrelated studios (exact stable IDs & content hashes).
    """
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.security import get_current_user, get_current_user_id
    from app.db.models import Base, ModelRevision, Project, ProjectEvent, ProjectHead, User
    from app.db.session import get_db
    from app.main import app
    from app.services.pipeline.command_service import ProjectCommandService, canonical_hash

    engine = create_engine(f"sqlite:///{tmp_path / 'http_fed.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    seed_db = SessionLocal()
    owner = User(name="Owner", email="fed-owner@example.com", role="user", plan="free")
    seed_db.add(owner)
    seed_db.flush()
    proj = Project(user_id=owner.id, name="Federate Happy Path", project_type="building", status="draft", units="metric")
    seed_db.add(proj)
    seed_db.commit()
    proj_id, owner_id = proj.id, owner.id
    seed_db.close()

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    def _override_user():
        s = SessionLocal()
        try:
            u = s.get(User, owner_id)
            s.expunge(u)
            return u
        finally:
            s.close()

    execute_calls: list[tuple[int, str, str, str]] = []
    real_execute_part = ProjectCommandService.execute_part

    def _spy_execute_part(self, db, project_id, user_id, req, *, if_match=None):
        execute_calls.append((project_id, req.zone_id, req.part_id, req.command_id))
        return real_execute_part(self, db, project_id, user_id, req, if_match=if_match)

    monkeypatch.setattr(ProjectCommandService, "execute_part", _spy_execute_part)
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user_id] = lambda: owner_id
    app.dependency_overrides[get_current_user] = _override_user
    try:
        client = TestClient(app)
        # 1. Draft & approve concept with 2 structural zones + 1 civil zone
        r_d = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/concept/draft",
            json={
                "command_id": "fed-draft-1",
                "title": "Federate Campus",
                "zones": [
                    {"zone_id": "z1_hangar", "title": "Z1 Hangar", "typology": "hangar", "origin_m": [0, 0, 0], "width_m": 20, "depth_m": 15, "height_m": 8, "floors": 1, "primary_studio": "structural"},
                    {"zone_id": "z2_office", "title": "Z2 Office", "typology": "office", "origin_m": [40, 0, 0], "width_m": 14, "depth_m": 12, "height_m": 7, "floors": 2, "primary_studio": "architecture"},
                    {"zone_id": "z3_road", "title": "Z3 Road", "typology": "road", "origin_m": [0, 35, 0], "width_m": 12, "depth_m": 50, "height_m": 2, "floors": 1, "primary_studio": "civil"},
                ],
            },
        )
        assert r_d.status_code == 200, r_d.text
        etag = r_d.headers["etag"]

        r_a = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/concept/approve",
            headers={"If-Match": etag},
            json={"command_id": "fed-appr-1"},
        )
        assert r_a.status_code == 200, r_a.text
        etag = r_a.headers["etag"]

        # 2. Populate unrelated zone (z1_hangar, structural) and unrelated studio (z3_road, civil)
        r_z1 = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/parts/execute",
            headers={"If-Match": etag},
            json={"command_id": "fed-z1-1a", "zone_id": "z1_hangar", "part_id": "1a_foundations"},
        )
        assert r_z1.status_code == 200, r_z1.text
        etag = r_z1.headers["etag"]

        r_z3 = client.post(
            f"/api/v2/projects/{proj_id}/pipeline/parts/execute",
            headers={"If-Match": etag},
            json={"command_id": "fed-z3-4a", "zone_id": "z3_road", "part_id": "4a_grading_retaining"},
        )
        assert r_z3.status_code == 200, r_z3.text
        etag = r_z3.headers["etag"]

        # Snapshot head + unrelated components (ID -> canonical SHA-256 content hash)
        check_db = SessionLocal()
        try:
            head_before = check_db.get(ProjectHead, proj_id)
            assert head_before is not None and head_before.head_revision_id is not None
            prev_rev_id = head_before.head_revision_id
            prev_seq = head_before.event_sequence
            rev_before = check_db.get(ModelRevision, prev_rev_id)
            assert rev_before is not None
            comps_before = rev_before.document_json.get("components") or []
            unrelated_before = {
                str(c["id"]): canonical_hash(c)
                for c in comps_before
                if (c.get("metadata") or {}).get("zone_id") in ("z1_hangar", "z3_road")
            }
            civil_before = {
                str(c["id"]): canonical_hash(c)
                for c in comps_before
                if (c.get("metadata") or {}).get("owner_studio") == "civil"
            }
            assert len(unrelated_before) > 0
            assert len(civil_before) > 0
            assert not any((c.get("metadata") or {}).get("zone_id") == "z2_office" for c in comps_before)
        finally:
            check_db.close()

        execute_calls.clear()

        # 3. Call POST /api/projects/{id}/studios/structural/run with merge_mode='federate_part'
        r_run = client.post(
            f"/api/projects/{proj_id}/studios/structural/run",
            headers={"If-Match": etag, "Idempotency-Key": "http-fed-z2-1a"},
            json={
                "merge_mode": "federate_part",
                "persist_revision": True,
                "zone_id": "z2_office",
                "part_id": "1a_foundations",
                "parameters": {},
            },
        )
        assert r_run.status_code == 200, r_run.text
        body = r_run.json()
        new_rev_id = body.get("revision_id")
        assert isinstance(new_rev_id, int) and new_rev_id > prev_rev_id

        # 4. Assert delegated through ProjectCommandService.execute_part
        assert execute_calls == [(proj_id, "z2_office", "1a_foundations", "http-fed-z2-1a")]

        # 5. Assert project_heads updated, project_events emitted, and unrelated zones/studios preserved
        check_db = SessionLocal()
        try:
            head_after = check_db.get(ProjectHead, proj_id)
            assert head_after is not None
            assert head_after.head_revision_id == new_rev_id
            assert head_after.event_sequence == prev_seq + 1
            assert head_after.head_etag != etag

            ev = (
                check_db.query(ProjectEvent)
                .filter(ProjectEvent.project_id == proj_id, ProjectEvent.sequence == head_after.event_sequence)
                .first()
            )
            assert ev is not None
            assert ev.event_type == "part.executed"
            assert ev.zone_id == "z2_office"
            assert ev.part_id == "1a_foundations"
            assert ev.revision_id == new_rev_id

            rev_after = check_db.get(ModelRevision, new_rev_id)
            assert rev_after is not None
            comps_after = rev_after.document_json.get("components") or []
            z2_after = [c for c in comps_after if (c.get("metadata") or {}).get("zone_id") == "z2_office"]
            assert len(z2_after) > 0

            unrelated_after = {
                str(c["id"]): canonical_hash(c)
                for c in comps_after
                if (c.get("metadata") or {}).get("zone_id") in ("z1_hangar", "z3_road")
            }
            civil_after = {
                str(c["id"]): canonical_hash(c)
                for c in comps_after
                if (c.get("metadata") or {}).get("owner_studio") == "civil"
            }
            assert unrelated_after == unrelated_before
            assert civil_after == civil_before

            pipeline_after = (rev_after.document_json.get("metadata") or {}).get("pipeline") or {}
            assert pipeline_after["parts"]["z2_office:1a_foundations"]["state"] == "awaiting_review"
        finally:
            check_db.close()
    finally:
        app.dependency_overrides.clear()
