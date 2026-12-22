"""Collaborative Staged Project Pipeline — 8 Required Acceptance Tests + Increment 1 Regressions.

Every assertion compares stable component IDs, canonical content hashes, parent/host relationships,
and quantities (never component counts alone), using separate DB sessions/connections for
concurrency and atomic failure preservation.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from typing import Any

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.project_access import upsert_project_member
from app.db.models import (
    Base,
    ModelRevision,
    PipelineCommand,
    Project,
    ProjectEvent,
    ProjectHead,
    QuantityEstimate,
    User,
)
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    FinalReleaseRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PartPlanRequest,
    PartPreviewRequest,
    PartReviseRequest,
    PartUndoRequest,
    PipelineZoneSpec,
    QaCheckLedgerItem,
    SharedInterfaceSpec,
    SharedInterfaceUpdateRequest,
)
from app.services.pipeline.command_service import ProjectCommandService, canonical_hash


def _make_session_factory(tmp_path):
    db_path = tmp_path / "collab_pipeline.sqlite"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _seed_project_and_users(db):
    owner = User(name="Owner", email="owner@example.com", role="user", plan="free")
    str_editor = User(name="Struct Editor", email="struct@example.com", role="user", plan="free")
    arch_editor = User(name="Arch Editor", email="arch@example.com", role="user", plan="free")
    viewer = User(name="Viewer", email="viewer@example.com", role="user", plan="free")
    db.add_all([owner, str_editor, arch_editor, viewer])
    db.flush()

    proj = Project(
        user_id=owner.id,
        name="Industrial Hangar & Office Campus",
        project_type="building",
        status="draft",
        units="metric",
    )
    db.add(proj)
    db.flush()

    upsert_project_member(db, proj, str_editor.id, "editor", ["structural"])
    upsert_project_member(db, proj, arch_editor.id, "editor", ["architecture"])
    upsert_project_member(db, proj, viewer.id, "viewer", ["architecture", "structural", "mepf", "civil"])
    db.commit()
    return proj.id, owner.id, str_editor.id, arch_editor.id, viewer.id


def _bootstrap_approved_foundations(svc: ProjectCommandService, db, proj_id: int, owner_id: int):
    """Draft concept with Z1 (hangar) + Z2 (office), approve concept, build & approve 1A foundations for both."""
    draft_req = ConceptDraftRequest(
        command_id="cmd-draft-1",
        title="Campus Concept v1",
        summary="PEB Hangar + 2-Storey Office",
        zones=[
            PipelineZoneSpec(
                zone_id="z1_hangar",
                title="Z1 Crane Hangar",
                typology="hangar",
                origin_m=(0.0, 0.0, 0.0),
                width_m=24.0,
                depth_m=18.0,
                height_m=9.0,
                floors=1,
                primary_studio="structural",
                parameters={"bays_x": 1, "bays_y": 1},
            ),
            PipelineZoneSpec(
                zone_id="z2_office",
                title="Z2 Admin Office",
                typology="office",
                origin_m=(40.0, 0.0, 0.0),
                width_m=16.0,
                depth_m=12.0,
                height_m=7.0,
                floors=2,
                primary_studio="architecture",
                parameters={"bays_x": 1, "bays_y": 1},
            ),
        ],
    )
    d_res, d_etag = svc.draft_concept(db, proj_id, owner_id, draft_req)
    assert d_res["revision_id"] is not None
    assert d_res["pipeline"]["stage"] == "concept"

    # Approve concept
    a_res, a_etag = svc.approve_concept(db, proj_id, owner_id, ConceptApproveRequest(command_id="cmd-approve-concept"), if_match=d_etag)
    assert a_res["pipeline"]["concept"]["status"] == "approved"

    # Build & approve 1A foundations for Z1 and Z2 so 1B frames are unlocked
    cur_etag = a_etag
    for zid in ("z1_hangar", "z2_office"):
        _, cur_etag = svc.execute_part(
            db, proj_id, owner_id,
            PartExecuteRequest(command_id=f"cmd-exec-1a-{zid}", zone_id=zid, part_id="1a_foundations"),
            if_match=cur_etag,
        )
        _, cur_etag = svc.approve_part(
            db, proj_id, owner_id,
            PartApproveRequest(command_id=f"cmd-appr-1a-{zid}", zone_id=zid, part_id="1a_foundations"),
            if_match=cur_etag,
        )
    return svc.get_state(db, proj_id, owner_id)


def _component_hashes(db, rev_id: int) -> dict[str, str]:
    rev = db.get(ModelRevision, rev_id)
    assert rev is not None
    return {c["id"]: canonical_hash(c) for c in (rev.document_json.get("components") or [])}





# ---------------------------------------------------------------------------
# Test 1: Concurrent Edit (R10 -> R11 -> R12)
# ---------------------------------------------------------------------------
def test_01_concurrent_edit_stale_rejected_then_replan_merges(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db_a = SessionLocal()
    db_b = SessionLocal()
    try:
        proj_id, owner_id, str_id, arch_id, _ = _seed_project_and_users(db_a)
        base_state, r10_etag = _bootstrap_approved_foundations(svc, db_a, proj_id, owner_id)
        r10_id = base_state["head_revision_id"]

        # Both preview read-only (0 DB writes) from R10
        rev_count_before = db_a.query(ModelRevision).filter_by(project_id=proj_id).count()
        prev_a = svc.preview_part(db_a, proj_id, str_id, PartPreviewRequest(zone_id="z1_hangar", part_id="1b_primary_frame"))
        prev_b = svc.preview_part(db_b, proj_id, arch_id, PartPreviewRequest(zone_id="z2_office", part_id="1b_primary_frame"))
        assert prev_a["base_revision_id"] == r10_id
        assert prev_b["base_revision_id"] == r10_id
        assert db_a.query(ModelRevision).filter_by(project_id=proj_id).count() == rev_count_before

        # Structural commits Z1/1B hangar frame as R11
        r11_res, r11_etag = svc.execute_part(
            db_a, proj_id, str_id,
            PartExecuteRequest(command_id="cmd-A1", zone_id="z1_hangar", part_id="1b_primary_frame"),
            if_match=r10_etag,
        )
        r11_id = r11_res["revision_id"]
        assert r11_id > r10_id
        z1_ids = set(r11_res["created_ids"])
        assert len(z1_ids) > 0
        r11_hashes = _component_hashes(db_a, r11_id)

        # Architecture submits stale R10 ETag -> 412 Precondition Failed
        with pytest.raises(HTTPException) as exc:
            svc.execute_part(
                db_b, proj_id, arch_id,
                PartExecuteRequest(command_id="cmd-B1", zone_id="z2_office", part_id="1b_primary_frame"),
                if_match=r10_etag,
            )
        assert exc.value.status_code == 412
        assert exc.value.detail["current_head_revision_id"] == r11_id

        # Refresh & replan against R11, then commit Z2/1B as R12
        db_b.expire_all()
        _, refreshed_etag = svc.get_state(db_b, proj_id, arch_id)
        assert refreshed_etag == r11_etag
        r12_res, r12_etag = svc.execute_part(
            db_b, proj_id, arch_id,
            PartExecuteRequest(command_id="cmd-B2", zone_id="z2_office", part_id="1b_primary_frame"),
            if_match=refreshed_etag,
        )
        r12_id = r12_res["revision_id"]
        z2_ids = set(r12_res["created_ids"])
        assert len(z2_ids) > 0
        assert z1_ids.isdisjoint(z2_ids)

        r12_hashes = _component_hashes(db_a, r12_id)
        for cid in z1_ids:
            assert r12_hashes[cid] == r11_hashes[cid], f"Z1 component {cid} mutated by Z2 commit!"
        for cid in z2_ids:
            assert cid in r12_hashes
        assert r12_res["quantities"]["steel_kg"] > 0
        assert r12_res["quantities"]["concrete_m3"] > base_state["quantities"]["concrete_m3"]
    finally:
        db_a.close()
        db_b.close()


# ---------------------------------------------------------------------------
# Test 2: Inverse-Patch Undo (R11 undone from R12 -> R13)
# ---------------------------------------------------------------------------
def test_02_inverse_patch_undo_preserves_independent_edits(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, arch_id, _ = _seed_project_and_users(db)
        base_state, r10_etag = _bootstrap_approved_foundations(svc, db, proj_id, owner_id)
        r10_hashes = _component_hashes(db, base_state["head_revision_id"])

        r11_res, r11_etag = svc.execute_part(
            db, proj_id, str_id,
            PartExecuteRequest(command_id="cmd-A1", zone_id="z1_hangar", part_id="1b_primary_frame"),
            if_match=r10_etag,
        )
        r12_res, r12_etag = svc.execute_part(
            db, proj_id, arch_id,
            PartExecuteRequest(command_id="cmd-B1", zone_id="z2_office", part_id="1b_primary_frame"),
            if_match=r11_etag,
        )
        z1_ids = set(r11_res["created_ids"])
        z2_ids = set(r12_res["created_ids"])
        r12_hashes = _component_hashes(db, r12_res["revision_id"])

        # Undo R11 while head is R12
        r13_res, _ = svc.undo_command(
            db, proj_id, str_id,
            PartUndoRequest(command_id="cmd-A2-undo", target_revision_id=r11_res["revision_id"]),
            if_match=r12_etag,
        )
        r13_hashes = _component_hashes(db, r13_res["revision_id"])

        # Every Z2 office component hash preserved verbatim
        for cid in z2_ids:
            assert r13_hashes[cid] == r12_hashes[cid]
        # Z1/1B components removed
        for cid in z1_ids:
            assert cid not in r13_hashes
        # Pre-R11 components intact
        for cid, h in r10_hashes.items():
            assert r13_hashes[cid] == h
        # Z1 foundations marked stale
        assert "z1_hangar:1a_foundations" in r13_res["stale_parts"]
        assert r13_res["pipeline"]["parts"]["z1_hangar:1a_foundations"]["state"] == "stale"
        assert r13_res["pipeline"]["parts"]["z2_office:1a_foundations"]["state"] == "approved"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 3: Conflicting Undo
# ---------------------------------------------------------------------------
def test_03_conflicting_undo_returns_409_and_leaves_head_untouched(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, _, _ = _seed_project_and_users(db)
        _, r10_etag = _bootstrap_approved_foundations(svc, db, proj_id, owner_id)

        r11_res, r11_etag = svc.execute_part(
            db, proj_id, str_id,
            PartExecuteRequest(command_id="cmd-A1", zone_id="z1_hangar", part_id="1b_primary_frame"),
            if_match=r10_etag,
        )
        target_col = next(cid for cid in r11_res["created_ids"] if ".col." in cid)

        # Modify target column in a later commit (e.g. simulate manual edit on head doc)
        r12_res, r12_etag = svc.execute_part(
            db, proj_id, str_id,
            PartExecuteRequest(command_id="cmd-A1-mod", zone_id="z1_hangar", part_id="1b_primary_frame", parameters={"governing_reaction_kn": 550.0}),
            if_match=r11_etag,
        )
        # Mutate the column's geometry on R12 directly to ensure hash mismatch on target_col
        head = db.get(ProjectHead, proj_id)
        rev12 = db.get(ModelRevision, head.head_revision_id)
        doc12 = deepcopy(rev12.document_json)
        for c in doc12["components"]:
            if c["id"] == target_col:
                c["transform"]["position"][2] += 0.25
        rev12.document_json = doc12
        db.commit()

        before_hashes = _component_hashes(db, rev12.id)
        before_head_id = head.head_revision_id

        with pytest.raises(HTTPException) as exc:
            svc.undo_command(
                db, proj_id, str_id,
                PartUndoRequest(command_id="cmd-undo-conflict", target_revision_id=r11_res["revision_id"]),
            )
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "UNDO_CONFLICT"
        assert target_col in exc.value.detail["conflicting_ids"]
        assert db.get(ProjectHead, proj_id).head_revision_id == before_head_id
        assert _component_hashes(db, before_head_id) == before_hashes
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 4: Idempotent Retry on Lost Response + Payload Mismatch
# ---------------------------------------------------------------------------
def test_04_idempotent_retry_and_payload_mismatch(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, _, _ = _seed_project_and_users(db)
        _, r10_etag = _bootstrap_approved_foundations(svc, db, proj_id, owner_id)
        rev_before = db.query(ModelRevision).filter_by(project_id=proj_id).count()
        qe_before = db.query(QuantityEstimate).count()

        req = PartExecuteRequest(command_id="cmd-idem-1", zone_id="z1_hangar", part_id="1b_primary_frame")
        res1, _ = svc.execute_part(db, proj_id, str_id, req, if_match=r10_etag)
        # Sequential retry with same command_id and payload
        res2, _ = svc.execute_part(db, proj_id, str_id, req, if_match=r10_etag)
        assert res1["revision_id"] == res2["revision_id"]
        assert db.query(ModelRevision).filter_by(project_id=proj_id).count() == rev_before + 1
        assert db.query(QuantityEstimate).count() == qe_before + 1
        assert db.query(PipelineCommand).filter_by(project_id=proj_id, actor_id=str_id, command_id="cmd-idem-1").count() == 1

        # Concurrent retry threads
        def _worker():
            s = SessionLocal()
            try:
                r, _ = svc.execute_part(s, proj_id, str_id, req, if_match=r10_etag)
                return r["revision_id"]
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: _worker(), range(4)))
        assert all(rid == res1["revision_id"] for rid in ids)
        assert db.query(ModelRevision).filter_by(project_id=proj_id).count() == rev_before + 1

        # Altered payload with same command_id -> 409 IDEMPOTENCY_PAYLOAD_MISMATCH
        bad_req = PartExecuteRequest(command_id="cmd-idem-1", zone_id="z1_hangar", part_id="1b_primary_frame", parameters={"bays_x": 3})
        with pytest.raises(HTTPException) as exc:
            svc.execute_part(db, proj_id, str_id, bad_req)
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 5: Atomic Failure Preservation (empty solver, BIM QA fail, mid-commit DB exception)
# ---------------------------------------------------------------------------
def test_05_atomic_failure_preservation(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    base_svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, _, _ = _seed_project_and_users(db)
        base_state, r10_etag = _bootstrap_approved_foundations(base_svc, db, proj_id, owner_id)
        head_id = base_state["head_revision_id"]
        rev_count = db.query(ModelRevision).filter_by(project_id=proj_id).count()
        qe_count = db.query(QuantityEstimate).count()

        # 5a. Empty solver result
        empty_svc = ProjectCommandService(part_builder=lambda **_kw: ([], {}))
        with pytest.raises(HTTPException) as exc:
            empty_svc.execute_part(db, proj_id, str_id, PartExecuteRequest(command_id="cmd-empty", zone_id="z1_hangar", part_id="1b_primary_frame"), if_match=r10_etag)
        assert exc.value.status_code == 422
        assert exc.value.detail["code"] == "EMPTY_SOLVER_OUTPUT"
        assert db.get(ProjectHead, proj_id).head_revision_id == head_id
        assert db.query(ModelRevision).filter_by(project_id=proj_id).count() == rev_count
        assert db.query(PipelineCommand).filter_by(command_id="cmd-empty", status="failed").count() == 1

        # 5b. BIM QA clash failure
        fail_qa_svc = ProjectCommandService(qa_evaluator=lambda _d, **_kw: {"passed": False, "counts": {"bim_clashes": 1}, "violations": ["clash"]})
        with pytest.raises(HTTPException) as exc:
            fail_qa_svc.execute_part(db, proj_id, str_id, PartExecuteRequest(command_id="cmd-qafail", zone_id="z1_hangar", part_id="1b_primary_frame"), if_match=r10_etag)
        assert exc.value.status_code == 422
        assert exc.value.detail["code"] == "BIM_QA_FAILED"
        assert db.get(ProjectHead, proj_id).head_revision_id == head_id
        assert db.query(PipelineCommand).filter_by(command_id="cmd-qafail", status="failed").count() == 1

        # 5c. Mid-commit DB exception
        def _boom(_session):
            raise RuntimeError("simulated disk full mid-commit")

        boom_svc = ProjectCommandService(pre_commit_hook=_boom)
        with pytest.raises(HTTPException) as exc:
            boom_svc.execute_part(db, proj_id, str_id, PartExecuteRequest(command_id="cmd-boom", zone_id="z1_hangar", part_id="1b_primary_frame"), if_match=r10_etag)
        assert exc.value.status_code == 500
        assert exc.value.detail["code"] == "PIPELINE_COMMIT_FAILED"
        db.expire_all()
        assert db.get(ProjectHead, proj_id).head_revision_id == head_id
        assert db.query(ModelRevision).filter_by(project_id=proj_id).count() == rev_count
        assert db.query(QuantityEstimate).count() == qe_count
        assert db.query(PipelineCommand).filter_by(command_id="cmd-boom", status="failed").count() == 1
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 6: Direct Studio Route Enforcement
# ---------------------------------------------------------------------------
def test_06_direct_studio_route_enforces_rbac_and_concept_gate(tmp_path):
    from app.api.routes.studios import StudioRunRequest, run_studio
    from starlette.requests import Request as StarletteRequest

    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, arch_id, viewer_id = _seed_project_and_users(db)
        # Draft concept (NOT approved yet) -> enables collaborative_mode
        svc.draft_concept(db, proj_id, owner_id, ConceptDraftRequest(command_id="cmd-d", title="Draft", zones=[]))

        fake_req = StarletteRequest({"type": "http", "headers": []})
        viewer_user = db.get(User, viewer_id)
        arch_user = db.get(User, arch_id)
        str_user = db.get(User, str_id)

        # Viewer -> 403
        with pytest.raises(HTTPException) as exc:
            run_studio(proj_id, "structural", StudioRunRequest(), fake_req, db=db, current_user=viewer_user)
        assert exc.value.status_code == 403

        # Wrong-studio editor (arch calling structural) -> 403
        with pytest.raises(HTTPException) as exc:
            run_studio(proj_id, "structural", StudioRunRequest(), fake_req, db=db, current_user=arch_user)
        assert exc.value.status_code == 403

        # Right-studio editor before concept approval -> 409 CONCEPT_APPROVAL_REQUIRED
        with pytest.raises(HTTPException) as exc:
            run_studio(proj_id, "structural", StudioRunRequest(), fake_req, db=db, current_user=str_user)
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "CONCEPT_APPROVAL_REQUIRED"

        # After concept approval, replace_all (omitted merge_mode) -> 403 COLLABORATIVE_REPLACE_DISABLED
        svc.approve_concept(db, proj_id, owner_id, ConceptApproveRequest(command_id="cmd-a"))
        with pytest.raises(HTTPException) as exc:
            run_studio(proj_id, "structural", StudioRunRequest(), fake_req, db=db, current_user=str_user)
        assert exc.value.status_code == 403
        assert exc.value.detail["code"] == "COLLABORATIVE_REPLACE_DISABLED"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 7: Auto-Run Approval Boundary & Event Reconnect
# ---------------------------------------------------------------------------
def test_07_auto_run_pauses_at_awaiting_review_and_events_replay(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, str_id, _, viewer_id = _seed_project_and_users(db)
        base_state, r10_etag = _bootstrap_approved_foundations(svc, db, proj_id, owner_id)
        seq_before = base_state["event_sequence"]

        # Execute with auto_run_stage_parts=True -> stops at awaiting_review, NEVER auto-approves
        res, _ = svc.execute_part(
            db, proj_id, str_id,
            PartExecuteRequest(command_id="cmd-auto", zone_id="z1_hangar", part_id="1b_primary_frame", auto_run_stage_parts=True),
            if_match=r10_etag,
        )
        assert res["paused_for_review"] is True
        assert res["pipeline"]["parts"]["z1_hangar:1b_primary_frame"]["state"] == "awaiting_review"
        assert res["pipeline"]["parts"]["z1_hangar:1b_primary_frame"]["approval"] is None
        # Downstream 1C stays locked until 1B is approved
        assert res["pipeline"]["parts"]["z1_hangar:1c_roof_facade"]["state"] == "locked"

        # Second client reconnects and replays events since seq_before
        missed = (
            db.query(ProjectEvent)
            .filter(ProjectEvent.project_id == proj_id, ProjectEvent.sequence > seq_before)
            .order_by(ProjectEvent.sequence.asc())
            .all()
        )
        assert len(missed) == 1
        assert missed[0].event_type == "part.executed"
        assert missed[0].payload_json["paused_for_review"] is True
        assert missed[0].sequence == res["event_sequence"]

        # Viewer reading state sees exact same awaiting_review
        v_state, _ = svc.get_state(db, proj_id, viewer_id)
        assert v_state["pipeline"]["parts"]["z1_hangar:1b_primary_frame"]["state"] == "awaiting_review"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 8: Shared Datum Change & Deferred Check Release Block
# ---------------------------------------------------------------------------
def test_08_shared_datum_change_and_deferred_check_block_release(tmp_path):
    SessionLocal, _ = _make_session_factory(tmp_path)
    svc = ProjectCommandService()
    db = SessionLocal()
    try:
        proj_id, owner_id, _, _, _ = _seed_project_and_users(db)
        draft_req = ConceptDraftRequest(
            command_id="cmd-d8",
            title="Datum Test",
            zones=[
                PipelineZoneSpec(zone_id="z1_hangar", title="Hangar", typology="hangar", primary_studio="structural"),
                PipelineZoneSpec(zone_id="z3_road", title="Access Road", typology="road", primary_studio="civil"),
            ],
            interfaces=[
                SharedInterfaceSpec(
                    interface_id="iface_z1_z3",
                    title="Hangar-to-Road Datum",
                    owner_studio="civil",
                    referenced_zone_ids=["z1_hangar", "z3_road"],
                    datum_elevation_m=100.0,
                )
            ],
        )
        _, etag = svc.draft_concept(db, proj_id, owner_id, draft_req)
        _, etag = svc.approve_concept(db, proj_id, owner_id, ConceptApproveRequest(command_id="cmd-a8"), if_match=etag)
        _, etag = svc.execute_part(db, proj_id, owner_id, PartExecuteRequest(command_id="cmd-e8", zone_id="z1_hangar", part_id="1a_foundations"), if_match=etag)
        _, etag = svc.approve_part(db, proj_id, owner_id, PartApproveRequest(command_id="cmd-p8", zone_id="z1_hangar", part_id="1a_foundations"), if_match=etag)

        # Update shared datum elevation -> connected z1_hangar:1a_foundations becomes stale
        u_res, etag = svc.update_shared_interface(
            db, proj_id, owner_id,
            SharedInterfaceUpdateRequest(command_id="cmd-u8", interface_id="iface_z1_z3", datum_elevation_m=100.75),
            if_match=etag,
        )
        assert "z1_hangar:1a_foundations" in u_res["stale_parts"]
        assert u_res["pipeline"]["parts"]["z1_hangar:1a_foundations"]["state"] == "stale"

        # Inject a deferred QA check on head pipeline state
        head = db.get(ProjectHead, proj_id)
        rev = db.get(ModelRevision, head.head_revision_id)
        doc = deepcopy(rev.document_json)
        doc["metadata"]["pipeline"]["qa_ledger"].append(
            QaCheckLedgerItem(
                check_id="proj:geotech_sbc_verify",
                gate="evidence_and_false_pass",
                status="deferred",
                reason="Awaiting borehole report",
                unblock_role="site_survey",
            ).model_dump(mode="json")
        )
        rev.document_json = doc
        db.commit()

        # Final release -> 409 RELEASE_BLOCKED listing stale part and deferred check
        with pytest.raises(HTTPException) as exc:
            svc.finalize_release(db, proj_id, owner_id, FinalReleaseRequest(command_id="cmd-rel8"))
        assert exc.value.status_code == 409
        assert exc.value.detail["code"] == "RELEASE_BLOCKED"
        blockers = exc.value.detail["blockers"]
        assert any(b.get("part_id") == "1a_foundations" and b.get("status") == "stale" for b in blockers)
        assert any(b.get("check_id") == "proj:geotech_sbc_verify" and b.get("status") == "deferred" for b in blockers)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Increment 1 Backend Regressions
# ---------------------------------------------------------------------------
def test_inc1_mega_project_composer_rejects_ambiguous_zone_without_residential_fallback():
    from app.domain.routing_errors import AmbiguousStructureIntentError
    from app.services.design.mega_project_composer import MegaProjectZoneSpec, _resolve_master_registry_id

    ambiguous = MegaProjectZoneSpec(
        zone_id="mystery",
        title="Unclassified Quantum Widget",
        brief_text="Something totally unspecified with zero structural cues xyzzy",
    )
    with pytest.raises(AmbiguousStructureIntentError):
        _resolve_master_registry_id(ambiguous)


def test_inc1_residential_door_sill_clears_actual_rcc_slab_top():
    from app.services.design.arch_generator import ResidentialBuildingSpec, generate_residential_building

    res = generate_residential_building(ResidentialBuildingSpec(floors=2, width_m=12.0, depth_m=10.0, floor_height_m=3.2))
    comps = res["components"]
    slab_tops = []
    for c in comps:
        role = str((c.get("metadata") or {}).get("assembly_role") or c.get("category") or "").lower()
        if "slab" in role:
            pos = c["transform"]["position"]
            size = c["geometry"]["size"]
            slab_tops.append(pos[2] + size[2] * 0.5)
    assert slab_tops
    l2_slab_top = max(st for st in slab_tops if 2.8 <= st <= 3.6)

    bed_door_l2 = next(c for c in comps if c["id"].endswith("-door-bed-1"))
    door_bot = bed_door_l2["transform"]["position"][2] - bed_door_l2["geometry"]["size"][2] * 0.5
    assert door_bot >= l2_slab_top + 0.015, f"Door bottom {door_bot} clashes with L2 slab top {l2_slab_top}"
