"""Tests for Round 4 engineering dependency recheck/notification thresholds,
final release export completeness, and catalog/coverage registry invariants.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.db.models import GeneratedFile, Project, User
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    FinalReleaseRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PipelineZoneSpec,
    SharedInterfaceSpec,
    SharedInterfaceUpdateRequest,
)
from app.services.pipeline.command_service import ProjectCommandService


def _box(cid: str, *, zone_id: str, studio: str, part_id: str) -> dict:
    return {
        "id": cid,
        "name": f"Box {cid}",
        "category": "foundation",
        "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
        "transform": {"position": [0.0, 0.0, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "concrete", "color": "#9ca3af"},
        "visible": True,
        "metadata": {
            "ownership": {"zone_id": zone_id, "owner_studio": studio, "part_id": part_id, "source": "solver"}
        },
    }


def _seed(db, prefix: str):
    u = User(name="Eng", email=f"{prefix}@example.com", role="user", plan="pro")
    db.add(u)
    db.flush()
    p = Project(user_id=u.id, name="Gov Test", project_type="building")
    db.add(p)
    db.commit()
    return u, p


def test_interface_update_rechecks_all_and_notifies_at_10mm_threshold(db_session):
    owner, proj = _seed(db_session, "iface_thr")
    svc = ProjectCommandService(
        part_builder=lambda *, concept, zone, part, existing_components, parameters: (
            [_box(f"{zone.zone_id}-{part.part_id}", zone_id=zone.zone_id, studio=part.owner_studio, part_id=part.part_id)],
            {},
        ),
        qa_evaluator=lambda d, **kw: {"passed": True},
    )
    _, etag = svc.draft_concept(
        db_session, proj.id, owner.id,
        ConceptDraftRequest(
            command_id="d1",
            title="T",
            zones=[PipelineZoneSpec(zone_id="z1", title="Z1")],
            interfaces=[SharedInterfaceSpec(interface_id="if-ffl", title="FFL", owner_studio="architecture", referenced_zone_ids=["z1"], datum_elevation_m=0.0)],
        ),
    )
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)
    _, etag = svc.execute_part(db_session, proj.id, owner.id, PartExecuteRequest(command_id="e1", zone_id="z1", part_id="1a_foundations"), if_match=etag)
    _, etag = svc.approve_part(db_session, proj.id, owner.id, PartApproveRequest(command_id="ap1", zone_id="z1", part_id="1a_foundations"), if_match=etag)

    # 5mm change -> rechecks affected dependency, does NOT fire notification, does NOT mark stale
    r_small, etag = svc.update_shared_interface(
        db_session, proj.id, owner.id,
        SharedInterfaceUpdateRequest(command_id="if-1", interface_id="if-ffl", datum_elevation_m=0.005),
        if_match=etag,
    )
    assert any(d["part_key"] == "z1:1a_foundations" for d in r_small["rechecked_dependencies"])
    assert r_small["notifications"] == []
    assert r_small["stale_parts"] == []

    # 15mm change (0.005 -> 0.020) -> rechecks, marks stale, AND emits notification
    r_big, etag = svc.update_shared_interface(
        db_session, proj.id, owner.id,
        SharedInterfaceUpdateRequest(command_id="if-2", interface_id="if-ffl", datum_elevation_m=0.020),
        if_match=etag,
    )
    assert any(d["part_key"] == "z1:1a_foundations" for d in r_big["rechecked_dependencies"])
    assert "z1:1a_foundations" in r_big["stale_parts"]
    assert len(r_big["notifications"]) == 1
    assert "structural" in r_big["notifications"][0]["notify_studios"]


def test_reaction_delta_rechecks_all_and_notifies_above_5pct(db_session):
    owner, proj = _seed(db_session, "rxn_thr")

    def _builder(*, concept, zone, part, existing_components, parameters):
        if part.part_id == "1a_foundations":
            return [_box("z1-1a", zone_id="z1", studio=part.owner_studio, part_id="1a_foundations")], {"preliminary_reaction_kn": 100.0}
        if part.part_id == "1b_primary_frame":
            return [_box("z1-1b", zone_id="z1", studio=part.owner_studio, part_id="1b_primary_frame")], {"governing_reaction_kn": parameters.get("gov_kn", 102.0)}
        return [_box(f"z1-{part.part_id}", zone_id="z1", studio=part.owner_studio, part_id=part.part_id)], {}

    svc = ProjectCommandService(part_builder=_builder, qa_evaluator=lambda d, **kw: {"passed": True})
    _, etag = svc.draft_concept(db_session, proj.id, owner.id, ConceptDraftRequest(command_id="d1", title="T", zones=[PipelineZoneSpec(zone_id="z1", title="Z1")]))
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)
    _, etag = svc.execute_part(db_session, proj.id, owner.id, PartExecuteRequest(command_id="e1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)
    _, etag = svc.approve_part(db_session, proj.id, owner.id, PartApproveRequest(command_id="ap1a", zone_id="z1", part_id="1a_foundations"), if_match=etag)

    # 2% reaction delta -> rechecked, no notification, 1a stays approved
    r2, etag = svc.execute_part(db_session, proj.id, owner.id, PartExecuteRequest(command_id="e1b-1", zone_id="z1", part_id="1b_primary_frame", parameters={"gov_kn": 102.0}), if_match=etag)
    assert any(d["part_key"] == "z1:1a_foundations" and d["exceeds_threshold"] is False for d in r2["rechecked_dependencies"])
    assert r2["notifications"] == []
    assert r2["pipeline"]["parts"]["z1:1a_foundations"]["state"] == "approved"

    # 10% reaction delta -> rechecked, notification emitted, 1a marked stale
    r10, etag = svc.execute_part(db_session, proj.id, owner.id, PartExecuteRequest(command_id="e1b-2", zone_id="z1", part_id="1b_primary_frame", parameters={"gov_kn": 110.0}), if_match=etag)
    assert any(d["part_key"] == "z1:1a_foundations" and d["exceeds_threshold"] is True for d in r10["rechecked_dependencies"])
    assert len(r10["notifications"]) == 1
    assert r10["pipeline"]["parts"]["z1:1a_foundations"]["state"] == "stale"


def test_final_release_requires_verified_exports_before_complete(db_session):
    owner, proj = _seed(db_session, "rel_exp")
    svc = ProjectCommandService(
        part_builder=lambda *, concept, zone, part, existing_components, parameters: (
            [_box(f"{zone.zone_id}-{part.part_id}", zone_id=zone.zone_id, studio=part.owner_studio, part_id=part.part_id)],
            {},
        ),
        qa_evaluator=lambda d, **kw: {"passed": True},
    )
    _, etag = svc.draft_concept(db_session, proj.id, owner.id, ConceptDraftRequest(command_id="d1", title="T", zones=[PipelineZoneSpec(zone_id="z1", title="Z1", typology="office")]))
    _, etag = svc.approve_concept(db_session, proj.id, owner.id, ConceptApproveRequest(command_id="a1"), if_match=etag)

    # Approve all applicable parts in topological order
    for step in range(40):
        snap, etag = svc.get_state(db_session, proj.id, owner.id)
        pending = [k for k, p in snap["pipeline"]["parts"].items() if p["state"] == "pending"]
        if not pending:
            break
        for pk in pending:
            zid, pid = pk.split(":", 1)
            _, etag = svc.execute_part(db_session, proj.id, owner.id, PartExecuteRequest(command_id=f"e-{step}-{pk}", zone_id=zid, part_id=pid), if_match=etag)
            _, etag = svc.approve_part(db_session, proj.id, owner.id, PartApproveRequest(command_id=f"a-{step}-{pk}", zone_id=zid, part_id=pid), if_match=etag)

    # Explicit require_verified_exports=True fails with 409 before exports exist
    with pytest.raises(HTTPException) as exc:
        svc.finalize_release(db_session, proj.id, owner.id, FinalReleaseRequest(command_id="rel-strict", require_verified_exports=True), if_match=etag)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "RELEASE_BLOCKED"
    assert "glb" in exc.value.detail["missing_required_exports"]
    assert "ifc" in exc.value.detail["missing_required_exports"]

    # Initial finalize_release approves gate, but status is pending_exports (NOT complete!)
    rel_res, etag = svc.finalize_release(db_session, proj.id, owner.id, FinalReleaseRequest(command_id="rel-1"), if_match=etag)
    assert rel_res["final_release_approved"] is True
    assert rel_res["final_release_complete"] is False
    assert rel_res["final_release_status"] == "pending_exports"
    rel_rev_id = rel_res["revision_id"]

    # PENDING receipt does NOT complete release
    db_session.add(GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id, file_type="glb", file_url="/files/x.glb", metadata_json={"publication_state": "PENDING"}))
    db_session.commit()
    snap_p, _ = svc.get_state(db_session, proj.id, owner.id)
    assert snap_p["pipeline"]["final_release_complete"] is False

    # PUBLISHED receipts for glb + ifc flip release to complete!
    db_session.query(GeneratedFile).filter_by(project_id=proj.id, model_revision_id=rel_rev_id, file_type="glb").delete()
    db_session.add_all([
        GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id, file_type="glb", file_url="/files/ok.glb", metadata_json={"publication_state": "PUBLISHED", "sha256": "a" * 64}),
        GeneratedFile(project_id=proj.id, model_revision_id=rel_rev_id, file_type="ifc", file_url="/files/ok.ifc", metadata_json={"publication_state": "PUBLISHED", "sha256": "b" * 64}),
    ])
    db_session.commit()
    snap_ok, _ = svc.get_state(db_session, proj.id, owner.id)
    assert snap_ok["pipeline"]["final_release_complete"] is True
    assert snap_ok["pipeline"]["final_release_status"] == "complete"
    assert snap_ok["pipeline"]["missing_required_exports"] == []

    # Re-calling finalize_release(require_verified_exports=True) must NOT mint an exportless revision or regress status!
    rel_confirm, _ = svc.finalize_release(
        db_session, proj.id, owner.id,
        FinalReleaseRequest(command_id="rel-confirm", require_verified_exports=True),
        if_match=etag,
    )
    assert rel_confirm["revision_id"] == rel_rev_id
    assert rel_confirm["final_release_complete"] is True
    assert rel_confirm["final_release_status"] == "complete"
    snap_after, _ = svc.get_state(db_session, proj.id, owner.id)
    assert snap_after["pipeline"]["final_release_complete"] is True
    assert snap_after["pipeline"]["final_release_revision_id"] == rel_rev_id


def test_catalog_and_coverage_invariants_exact():
    from app.core.coverage_registry import load_coverage_registry
    from app.services.design.catalog_identity import get_catalog_registry_index
    from tests.test_native_catalog import catalogs

    assert len(catalogs()) == 9
    assert len(get_catalog_registry_index()) == 155
    reg = load_coverage_registry()
    assert reg["summary"]["total_registry_entries"] == 775
