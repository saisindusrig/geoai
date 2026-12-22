"""Unit tests for ProjectCommandService.commit_external_revision & record_dag_propagation.

Covers Round 4 corrections:
- Permissions: never auto-assign project owner when actor_id is missing; require explicit
  actor_id or allowlisted service_identity (OWASP Authorization Cheat Sheet).
- Mandatory QA: bim_qa_mode defaults to 'enforce'; 'none' requires qa_bypass_reason.
- Collaborative mode guard, pipeline metadata preservation, studio ownership checks,
  commit=False rollback atomicity, normalize_document=False SHA-256 preservation,
  and non-mutating record_dag_propagation.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.core.project_access import upsert_project_member
from app.db.models import AuditLog, DesignScenario, ModelRevision, PipelineCommand, Project, ProjectEvent, ProjectHead, User
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PipelineZoneSpec,
)
from app.services.pipeline.command_service import (
    ProjectCommandService,
    canonical_hash,
    make_etag,
)


def _seed_project(db, email_prefix: str = "gw"):
    owner = User(name="Owner", email=f"{email_prefix}_owner@example.com", role="user")
    collab = User(name="Collab", email=f"{email_prefix}_collab@example.com", role="user")
    outsider = User(name="Outsider", email=f"{email_prefix}_outsider@example.com", role="user")
    db.add_all([owner, collab, outsider])
    db.flush()
    proj = Project(user_id=owner.id, name="Gateway Test Project", project_type="building")
    db.add(proj)
    db.flush()
    scen = DesignScenario(project_id=proj.id, name="Scenario 1")
    db.add(scen)
    db.commit()
    return owner, collab, outsider, proj, scen


def _valid_box(cid: str = "box-1", *, metadata: dict | None = None) -> dict:
    return {
        "id": cid,
        "name": "Test Box",
        "category": "foundation",
        "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
        "transform": {"position": [0.0, 0.0, 0.25], "rotation": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "concrete", "color": "#9ca3af"},
        "visible": True,
        "metadata": metadata or {},
    }


def _minimal_doc(proj_id: int, scen_id: int) -> dict:
    return {
        "schema_version": 1,
        "project_id": proj_id,
        "scenario_id": scen_id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": [_valid_box("ftg-init")],
        "metadata": {"source": "test", "frame": "local_enu_meters"},
    }


def test_external_commit_creates_non_collaborative_head_and_event(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t1")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    doc = _minimal_doc(proj.id, scen.id)

    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=doc,
        source="manual_edit",
        action="manual_save",
    )

    assert res.head.collaborative_mode is False
    assert res.head.head_revision_id == res.revision.id
    assert res.head.head_etag == make_etag(res.revision.id, res.revision.document_json)
    assert res.event_sequence == 1
    ev = db_session.query(ProjectEvent).filter_by(project_id=proj.id, sequence=1).first()
    assert ev is not None
    assert ev.revision_id == res.revision.id
    assert ev.actor_id == owner.id


def test_external_commit_rejects_null_actor_id(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t2")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    doc = _minimal_doc(proj.id, scen.id)

    with pytest.raises(HTTPException) as exc:
        svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=scen.id,
            actor_id=None,
            document=doc,
            source="manual_edit",
            action="manual_save",
        )
    assert exc.value.status_code == 401
    assert exc.value.detail["code"] == "MISSING_ACTOR_IDENTITY"
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == 0


def test_external_commit_allows_explicit_authorized_service_identity(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t3")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    doc = _minimal_doc(proj.id, scen.id)

    # Unknown service identity is rejected
    with pytest.raises(HTTPException) as bad:
        svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=scen.id,
            actor_id=None,
            service_identity="rogue_worker",
            document=doc,
            source="ai_generate",
            action="ai_gen",
        )
    assert bad.value.status_code == 403
    assert bad.value.detail["code"] == "UNAUTHORIZED_SERVICE_IDENTITY"

    # Allowlisted service identity succeeds with a dedicated service user distinct from owner
    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=None,
        service_identity="design_orchestrator",
        document=doc,
        source="ai_generate",
        action="ai_gen",
    )
    assert res.revision.user_id != owner.id
    svc_user = db_session.get(User, res.revision.user_id)
    assert svc_user is not None and svc_user.role == "service"
    cmd = db_session.query(PipelineCommand).filter_by(project_id=proj.id, result_revision_id=res.revision.id).first()
    assert cmd is not None and cmd.actor_id == svc_user.id
    audit = db_session.query(AuditLog).filter_by(project_id=proj.id, entity_id=str(res.revision.id)).first()
    assert audit is not None and audit.metadata_json.get("actor_type") == "service"
    assert audit.metadata_json.get("service_identity") == "design_orchestrator"


def test_external_commit_enforces_bim_qa_by_default_and_requires_bypass_reason(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t4")
    failing_svc = ProjectCommandService(
        qa_evaluator=lambda doc, **kw: {"passed": False, "errors": ["synthetic clash"]}
    )
    doc = _minimal_doc(proj.id, scen.id)

    # Default bim_qa_mode is 'enforce' -> blocks failing doc
    with pytest.raises(HTTPException) as exc:
        failing_svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=scen.id,
            actor_id=owner.id,
            document=doc,
            source="manual_edit",
            action="manual_save",
        )
    assert exc.value.status_code == 422
    assert exc.value.detail["code"] == "BIM_QA_FAILED"

    # bim_qa_mode='none' without qa_bypass_reason is rejected
    with pytest.raises(HTTPException) as exc2:
        failing_svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=scen.id,
            actor_id=owner.id,
            document=doc,
            source="manual_edit",
            action="manual_save",
            bim_qa_mode="none",
        )
    assert exc2.value.status_code == 422
    assert exc2.value.detail["code"] == "QA_BYPASS_REASON_REQUIRED"

    # Explicit qa_bypass_reason is allowed and logged in AuditLog
    res = failing_svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=doc,
        source="manual_edit",
        action="manual_save",
        bim_qa_mode="none",
        qa_bypass_reason="sha256_pinned_benchmark_fixture",
    )
    audit = db_session.query(AuditLog).filter_by(project_id=proj.id, entity_id=str(res.revision.id)).first()
    assert audit.metadata_json.get("qa_bypass_reason") == "sha256_pinned_benchmark_fixture"


def test_external_commit_blocks_whole_scene_replace_in_collaborative_mode(db_session):
    owner, _, _, proj, _ = _seed_project(db_session, "t5")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    draft_res, _ = svc.draft_concept(
        db_session,
        proj.id,
        owner.id,
        ConceptDraftRequest(
            command_id="c-draft",
            title="Test",
            zones=[PipelineZoneSpec(zone_id="z1", title="Z1", typology="office")],
        ),
    )
    head = db_session.get(ProjectHead, proj.id)
    assert head.collaborative_mode is True
    doc = _minimal_doc(proj.id, head.canonical_scenario_id)

    with pytest.raises(HTTPException) as exc:
        svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=head.canonical_scenario_id,
            actor_id=owner.id,
            document=doc,
            source="studio_pipeline",
            action="studio_run",
            allow_in_collaborative_mode=False,
        )
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "COLLABORATIVE_REPLACE_DISABLED"


def test_external_commit_preserves_pipeline_metadata_and_studio_ownership(db_session):
    owner, collab, outsider, proj, _ = _seed_project(db_session, "t6")
    upsert_project_member(db_session, proj, collab.id, "editor", ["architecture"])
    db_session.commit()

    def _fake_builder(*, concept, zone, part, existing_components, parameters):
        return (
            [_valid_box(
                f"{zone.zone_id}-str-ftg-1",
                metadata={
                    "ownership": {
                        "zone_id": zone.zone_id,
                        "owner_studio": part.owner_studio,
                        "part_id": part.part_id,
                        "source": "solver",
                    }
                },
            )],
            {},
        )

    svc = ProjectCommandService(part_builder=_fake_builder, qa_evaluator=lambda doc, **kw: {"passed": True})
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(command_id="d1", title="T", zones=[PipelineZoneSpec(zone_id="z1", title="Z1")]),
    )
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)
    _, etag = svc.execute_part(
        db_session, proj.id, owner.id,
        PartExecuteRequest(command_id="e1", zone_id="z1", part_id="1a_foundations"),
        if_match=etag,
    )
    _, etag = svc.approve_part(
        db_session, proj.id, owner.id,
        PartApproveRequest(command_id="ap1", zone_id="z1", part_id="1a_foundations"),
        if_match=etag,
    )

    head = db_session.get(ProjectHead, proj.id)
    prev_rev = db_session.get(ModelRevision, head.head_revision_id)

    # Outsider gets 404
    with pytest.raises(HTTPException) as out_exc:
        svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=head.canonical_scenario_id,
            actor_id=outsider.id,
            document=_minimal_doc(proj.id, head.canonical_scenario_id),
            source="manual_edit",
            action="edit",
            allow_in_collaborative_mode=True,
            validate_doc=False,
        )
    assert out_exc.value.status_code == 404

    # Collaborator (architecture only) deleting structural footing -> 403 OWNERSHIP_VIOLATION
    bad_doc = _minimal_doc(proj.id, head.canonical_scenario_id)
    with pytest.raises(HTTPException) as own_exc:
        svc.commit_external_revision(
            db_session,
            project_id=proj.id,
            scenario_id=head.canonical_scenario_id,
            actor_id=collab.id,
            document=bad_doc,
            source="manual_edit",
            action="edit",
            allow_in_collaborative_mode=True,
            validate_doc=False,
        )
    assert own_exc.value.status_code == 403
    assert own_exc.value.detail["code"] == "OWNERSHIP_VIOLATION"

    # Owner keeping components and omitting metadata.pipeline -> pipeline metadata preserved!
    ok_doc = _minimal_doc(proj.id, head.canonical_scenario_id)
    ok_doc["components"] = list(prev_rev.document_json["components"])
    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=head.canonical_scenario_id,
        actor_id=owner.id,
        document=ok_doc,
        source="manual_edit",
        action="edit",
        allow_in_collaborative_mode=True,
        validate_doc=False,
    )
    assert "pipeline" in res.revision.document_json.get("metadata", {})


def test_external_commit_commit_false_rolls_back_head_event_and_revision(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t7")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    doc = _minimal_doc(proj.id, scen.id)

    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=doc,
        source="manual_edit",
        action="manual_save",
        commit=False,
    )
    assert res.revision.id is not None
    db_session.rollback()

    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == 0
    assert db_session.query(ProjectEvent).filter_by(project_id=proj.id).count() == 0
    assert db_session.get(ProjectHead, proj.id) is None


def test_external_commit_normalize_false_preserves_exact_sha256(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t8")
    svc = ProjectCommandService()
    fixture_doc = {"fixture_key": "coupled_floor_v1", "nested": {"a": 1, "b": [2, 3]}}
    expected_hash = canonical_hash(fixture_doc)

    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=fixture_doc,
        source="fixture",
        action="fixture_seed",
        normalize_document=False,
        validate_doc=False,
        bim_qa_mode="none",
        qa_bypass_reason="sha256_pinned_benchmark_fixture",
    )
    assert canonical_hash(res.revision.document_json) == expected_hash
    assert "schema_version" not in res.revision.document_json


def test_record_dag_propagation_does_not_mutate_revision_document_json(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t9")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=_minimal_doc(proj.id, scen.id),
        source="manual_edit",
        action="manual_save",
    )
    before_hash = canonical_hash(res.revision.document_json)

    seq = svc.record_dag_propagation(
        db_session,
        project_id=proj.id,
        actor_id=owner.id,
        trigger_node="structural.frame",
        trigger_studio="structural",
        dirty_nodes=["geotech.foundation"],
        affected_studios=["structural"],
        recalculated_nodes=[],
    )
    assert seq == 2
    db_session.expire_all()
    rev_after = db_session.get(ModelRevision, res.revision.id)
    assert canonical_hash(rev_after.document_json) == before_hash
    ev = db_session.query(ProjectEvent).filter_by(project_id=proj.id, sequence=2).first()
    assert ev is not None and ev.event_type == "dag.propagated"
    assert ev.payload_json["dirty_nodes"] == ["geotech.foundation"]


def test_external_commit_overwrites_forged_pipeline_metadata(db_session):
    owner, collab, _, proj, _ = _seed_project(db_session, "t10")
    upsert_project_member(db_session, proj, collab.id, "editor", ["architecture"])
    db_session.commit()
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": True})
    svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(command_id="d1", title="T", zones=[PipelineZoneSpec(zone_id="z1", title="Z1")]),
    )
    head = db_session.get(ProjectHead, proj.id)
    prev_rev = db_session.get(ModelRevision, head.head_revision_id)
    forged_doc = {
        **prev_rev.document_json,
        "metadata": {
            **(prev_rev.document_json.get("metadata") or {}),
            "pipeline": {
                **(prev_rev.document_json["metadata"]["pipeline"]),
                "final_release_approved": True,
                "final_release_complete": True,
            },
        },
    }
    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=head.canonical_scenario_id,
        actor_id=collab.id,
        document=forged_doc,
        source="manual_edit",
        action="manual_save",
        allow_in_collaborative_mode=True,
        preserve_pipeline_metadata=True,
        validate_doc=False,
    )
    saved_pipe = res.revision.document_json["metadata"]["pipeline"]
    assert saved_pipe["final_release_approved"] is False
    assert saved_pipe["final_release_complete"] is False


def test_external_commit_retries_failed_command_id_without_unique_violation(db_session):
    from app.db.models import PipelineCommand
    owner, _, _, proj, scen = _seed_project(db_session, "t11")
    doc = _minimal_doc(proj.id, scen.id)
    expected_payload_hash = canonical_hash(
        {"action": "manual_save", "scenario_id": scen.id, "source": "manual_edit", "doc_hash": canonical_hash(doc)}
    )
    db_session.add(
        PipelineCommand(
            project_id=proj.id,
            actor_id=owner.id,
            command_id="retry-ext-1",
            action="manual_save",
            payload_hash=expected_payload_hash,
            status="failed",
            error_json={"code": "TRANSIENT"},
        )
    )
    db_session.commit()
    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=doc,
        source="manual_edit",
        action="manual_save",
        command_id="retry-ext-1",
    )
    row = db_session.query(PipelineCommand).filter_by(project_id=proj.id, command_id="retry-ext-1").one()
    assert row.status == "succeeded"
    assert row.result_revision_id == res.revision.id


def test_external_commit_warn_mode_records_audit_summary_and_doc_updater_order(db_session):
    owner, _, _, proj, scen = _seed_project(db_session, "t12")
    svc = ProjectCommandService(qa_evaluator=lambda doc, **kw: {"passed": False, "summary": "missing identity"})
    seen_in_hook: list[str] = []

    def _updater(rev, doc):
        doc.setdefault("metadata", {})["stamped_rev_id"] = rev.id

    def _hook(rev, doc):
        db_session.refresh(rev)
        if rev.document_json.get("metadata", {}).get("stamped_rev_id") == rev.id:
            seen_in_hook.append("ok")

    res = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=_minimal_doc(proj.id, scen.id),
        source="manual_edit",
        action="manual_save",
        bim_qa_mode="warn",
        after_flush_doc_updater=_updater,
        after_flush_hook=_hook,
    )
    assert seen_in_hook == ["ok"]
    audit = db_session.query(AuditLog).filter_by(project_id=proj.id, entity_id=str(res.revision.id)).one()
    assert audit.metadata_json.get("bim_qa_passed") is False
    assert audit.metadata_json.get("bim_qa_summary") == "missing identity"
