"""Non-mocked Golden Thread E2E acceptance test (Wave 3 W3-M4 / SPEC_WAVE3 §3.3)."""

from __future__ import annotations

import hashlib
import io
import time
from uuid import uuid4

import ezdxf
from ezdxf.math import Matrix44
from fastapi.testclient import TestClient
import pytest

from app.api.routes.site_assistant import Turn

from app.core.config import settings
from app.core.project_access import ALL_STUDIOS
from app.core.security import get_current_user_id
from app.db.models import (
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    AssistantDraftSession,
    DesignScenario,
    GeneratedFile,
    ModelRevision,
    Project,
    ProjectHead,
    ProjectMember,
    QuantityEstimate,
    RateItem,
    User,
)
from app.db.session import get_db
from app.main import app
from app.services.assistant import artifact_outbox, site_tools
from app.services.assistant.artifact_outbox import (
    assert_artifacts_published_or_409,
    fault_hook_context,
    get_draft_staging_root,
    reconcile_receipt,
)
from app.services.assistant.draft_service import AssistantDraftService
from app.services.cad_kernel.dxf_codec import export_to_dxf
from app.services.cad_kernel.models import (
    AddOpeningOp,
    AddPolylineOp,
    AddWallOp,
    CadDocumentV1,
    PolyVertex2D,
)
from app.services.cad_kernel.service import Cad2DService, _load_current_cad_state
from app.services.cad_kernel.topology import evaluate_document_topology
from app.services.cad_kernel.transactions import CadCommandDispatcher
from app.services.design.catalog_identity import ensure_component_identity
from app.services.governance.dependency_graph import propagate_draft_mutation
from app.services.ingestion.gateway import ingest_attachment


def _seed_golden_thread_project(db_session):
    owner = User(name="Golden Owner", email="golden_owner@example.test", role="user", plan="pro")
    db_session.add(owner)
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="Golden Thread Tower",
        project_type="building",
        status="draft",
        units="metric",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    db_session.add(
        ProjectMember(
            project_id=proj.id,
            user_id=owner.id,
            role="owner",
            allowed_studios_json=list(ALL_STUDIOS),
        )
    )

    scen = DesignScenario(
        project_id=proj.id,
        name="Primary",
        input_parameters_json={},
        design_output_json={},
        assumptions_json=[],
        status="ready",
    )
    db_session.add(scen)
    db_session.flush()

    seeded_col = ensure_component_identity(
        {
            "id": "col-seed",
            "name": "Seed Column",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.4, 0.4, 3.2]},
            "transform": {
                "position": [0.0, 0.0, 1.6],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {"name": "M30 Concrete", "color": "#cbd5e1", "roughness": 0.7, "metalness": 0.1},
        },
        in_place=True,
    )
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json={
            "schema_version": 1,
            "project_id": proj.id,
            "scenario_id": scen.id,
            "project_type": "building",
            "units": "metric",
            "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 0.0, "heading_deg": 0.0},
            "components": [seeded_col],
            "metadata": {"cde_state": "WIP", "cde_suitability": "S0"},
        },
    )
    db_session.add(rev)
    db_session.flush()

    head = ProjectHead(
        project_id=proj.id,
        canonical_scenario_id=scen.id,
        head_revision_id=rev.id,
        head_etag='"rev-1-golden"',
        collaborative_mode=False,
        event_sequence=1,
    )
    db_session.add(head)

    # Seed a unit-mismatched RateItem on GLAZING-CW so real 5-node DAG cost_estimate
    # surfaces rate=None, pricing_status="unknown", total_status="PARTIAL_EXCLUSIONS".
    db_session.add(
        RateItem(
            user_id=None,
            region="default",
            item_code="GLAZING-CW",
            item_name="Glazing Unit Mismatch Probe",
            unit="nos",
            rate=4200.0,
            currency="INR",
        )
    )
    db_session.commit()
    return owner, proj, scen, rev


def _client_for(db_session, user_id: int) -> TestClient:
    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    return TestClient(app)


def _build_baseline_cad_ops() -> list[dict]:
    """Closed 6m x 4m enclosure (north wall at y=4.0m), D01x2, D02x1, Window W1, and stair_1."""
    return [
        AddWallOp(entity_id="wall_s1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23, height_m=3.2).model_dump(mode="json"),
        AddWallOp(entity_id="wall_e1", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23, height_m=3.2).model_dump(mode="json"),
        AddWallOp(entity_id="wall_n1", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.23, height_m=3.2).model_dump(mode="json"),
        AddWallOp(entity_id="wall_w1", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.23, height_m=3.2).model_dump(mode="json"),
        AddOpeningOp(entity_id="door_d01_a", host_wall_id="wall_s1", opening_kind="door", offset_m=-1.5, width_m=0.9, height_m=2.1, tag="D01").model_dump(mode="json"),
        AddOpeningOp(entity_id="door_d01_b", host_wall_id="wall_e1", opening_kind="door", offset_m=0.0, width_m=0.9, height_m=2.1, tag="D01").model_dump(mode="json"),
        AddOpeningOp(entity_id="door_d02_a", host_wall_id="wall_w1", opening_kind="door", offset_m=0.0, width_m=1.0, height_m=2.1, tag="D02").model_dump(mode="json"),
        AddOpeningOp(entity_id="window_w1", host_wall_id="wall_s1", opening_kind="window", offset_m=1.0, width_m=1.2, height_m=1.2, tag="W1").model_dump(mode="json"),
        AddPolylineOp(
            entity_id="stair_1",
            layer="A-STAIR",
            vertices=[
                PolyVertex2D(x=4.5, y=0.5),
                PolyVertex2D(x=5.5, y=0.5),
                PolyVertex2D(x=5.5, y=2.0),
                PolyVertex2D(x=4.5, y=2.0),
            ],
            closed=True,
        ).model_dump(mode="json"),
    ]


def _make_crlf_mm_dxf_bytes(doc: CadDocumentV1) -> bytes:
    """Export CadDocumentV1 to a CRLF DXF in millimetres ($INSUNITS=4) preserving STRUVO_CAD2D XDATA."""
    lf_dxf = export_to_dxf(doc)
    assert isinstance(lf_dxf, str)
    ez = ezdxf.read(io.StringIO(lf_dxf))
    ez.header["$INSUNITS"] = 4  # Millimetres
    mat = Matrix44.scale(1000.0, 1000.0, 1.0)
    for ent in ez.modelspace():
        try:
            ent.transform(mat)
        except Exception:
            pass
    buf = io.StringIO()
    ez.write(buf)
    crlf_text = buf.getvalue().replace("\r\n", "\n").replace("\n", "\r\n")
    return crlf_text.encode("utf-8")


def test_assistant_golden_thread_e2e_non_mocked(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    owner, proj, _scen, rev = _seed_golden_thread_project(db_session)
    cad_svc = Cad2DService()
    client = _client_for(db_session, owner.id)

    try:
        # 1. Seed baseline CadDocumentV1 (walls at 4.0m, D01x2, D02x1, Window W1, stair_1)
        init_state = _load_current_cad_state(db_session, proj.id, studio_id="architecture")
        base_res = cad_svc.apply_commands(
            db_session,
            proj.id,
            owner.id,
            commands=_build_baseline_cad_ops(),
            if_match=init_state["cad_etag"],
            command_id="seed-base-golden",
            refresh_topology=True,
            recompute_associativity=True,
            studio_id="architecture",
        )
        base_doc = _load_current_cad_state(db_session, proj.id, studio_id="architecture")["document"]
        base_dxf_text = export_to_dxf(base_doc)
        assert isinstance(base_dxf_text, str)
        assert any(w.entity_id == "wall_n1" and abs(w.start[1] - 4.0) < 1e-6 for w in base_doc.walls)
        assert any(e.entity_id == "stair_1" for e in base_doc.entities)

        # 2. Competing user manual edit stretching north bay from y=4.0m -> y=4.5m (keeping enclosure closed)
        mine_res = cad_svc.apply_commands(
            db_session,
            proj.id,
            owner.id,
            commands=[
                {
                    "op": "stretch_entities",
                    "entity_ids": ["wall_e1", "wall_n1", "wall_w1"],
                    "dx": 0.0,
                    "dy": 0.5,
                    "window_min": [-0.5, 3.8],
                    "window_max": [6.5, 4.2],
                    "endpoint_mode": "inside_window",
                },
            ],
            if_match=base_res["cad_etag"],
            command_id="manual-move-45",
            refresh_topology=True,
            recompute_associativity=True,
            studio_id="architecture",
        )
        current_doc = _load_current_cad_state(db_session, proj.id, studio_id="architecture")["document"]
        wall_n1_mine = next(w for w in current_doc.walls if w.entity_id == "wall_n1")
        assert wall_n1_mine.start[1] == pytest.approx(4.5, abs=1e-6)
        journal_seq_before = mine_res["journal_seq"]

        # 3. Build incoming CRLF DXF ($INSUNITS=4 mm):
        #    - north wall stretched 4.0 -> 4.2m (competes with user's 4.5m)
        #    - window_w1 moved along unrelated wall_s1 (offset 1.0 -> 1.8m, width 1.2 -> 1.5m)
        #    - stair_1 omitted by AI
        incoming_doc = CadCommandDispatcher().dispatch(
            base_doc,
            [
                {
                    "op": "stretch_entities",
                    "entity_ids": ["wall_e1", "wall_n1", "wall_w1"],
                    "dx": 0.0,
                    "dy": 0.2,
                    "window_min": [-0.5, 3.8],
                    "window_max": [6.5, 4.2],
                    "endpoint_mode": "inside_window",
                },
                {"op": "delete_entities", "entity_ids": ["window_w1", "stair_1"]},
                AddOpeningOp(
                    entity_id="window_w1",
                    host_wall_id="wall_s1",
                    opening_kind="window",
                    offset_m=1.8,
                    width_m=1.5,
                    height_m=1.2,
                    tag="W1",
                ).model_dump(mode="json"),
            ],
            refresh_topology=True,
            recompute_associativity=True,
        ).document
        crlf_mm_bytes = _make_crlf_mm_dxf_bytes(incoming_doc)
        assert b"\r\n" in crlf_mm_bytes

        # Verify ingest_attachment accepts CRLF $INSUNITS=4 mm DXF cleanly with SHA-256 provenance
        att = ingest_attachment(
            crlf_mm_bytes,
            filename="revised_plan_crlf_mm.dxf",
            user_id=owner.id,
            project_id=proj.id,
        )
        assert att.quarantined is False
        assert att.detected_format == "dxf"
        assert att.sha256 == hashlib.sha256(crlf_mm_bytes).hexdigest()
        assert att.extracted_facts["insunits_code"] == 4
        assert att.extracted_facts["unit_to_m"] == pytest.approx(0.001)
        assert att.extracted_facts["bounds_m"]["span_x_m"] >= 6.0
        assert att.extracted_facts["bounds_m"]["span_y_m"] >= 4.2

        # 4. Stage 3-way merge draft via tool gateway -> NO ModelRevision or CadCommandJournal write
        rev_count_before = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
        req_ctx = Turn(
            request_id=str(uuid4()),
            message="Merge revised CRLF DXF",
            page=f"/projects/{proj.id}/workspace",
            project_id=proj.id,
        )
        stage_res = site_tools.execute(
            "cad2d_dxf_three_way_merge",
            {
                "project_id": proj.id,
                "studio_id": "architecture",
                "incoming_attachment_id": att.attachment_id,
                "base_dxf_text": base_dxf_text,
                "summary": "Golden thread 3-way CRLF DXF merge",
            },
            db_session,
            owner.id,
            req_ctx,
        )
        assert stage_res.get("saved") is False
        draft_id = stage_res["draftId"]
        assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before
        assert _load_current_cad_state(db_session, proj.id, studio_id="architecture")["journal_seq"] == journal_seq_before

        detail = client.get(f"/api/assistant/drafts/{draft_id}").json()
        conflicts = detail["conflicts"]
        conflict_targets = {c["entityOrComponentId"]: c for c in conflicts}
        assert "wall_n1" in conflict_targets
        c0 = conflict_targets["wall_n1"]
        assert c0["conflictKind"] == "concurrent_manual_edit"
        assert tuple(c0["resolutionOptions"]) == ("keep_mine", "use_ai", "keep_both", "manual_merge")

        s2d = detail["staged2dSummary"]
        preserved_ids = s2d.get("preserved_omitted_ids") or []
        assert "stair_1" in preserved_ids
        assert isinstance(s2d["modified"], int)
        assert "window_w1" in (s2d.get("modified_ids") or [])
        c_details = (s2d.get("conflict_details_by_id") or {}).get(c0["conflictId"])
        assert c_details is not None
        assert c_details["current_value"]["start"][1] == pytest.approx(4.5, abs=1e-6)
        assert c_details["incoming_value"]["start"][1] == pytest.approx(4.2, abs=1e-6)

        # 5. Resolve conflicts via HTTP POST /conflicts/{cid}/resolve -> updates staged ops & runs 5-node DAG <= 1.5s
        t0 = time.perf_counter()
        resolved_detail = None
        for c_item in conflicts:
            res_resp = client.post(
                f"/api/assistant/drafts/{draft_id}/conflicts/{c_item['conflictId']}/resolve",
                json={"resolution": "use_ai"},
            )
            assert res_resp.status_code == 200, res_resp.text
            resolved_detail = res_resp.json()
        resolve_elapsed_s = time.perf_counter() - t0
        assert resolved_detail is not None
        assert resolve_elapsed_s <= 1.5
        assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before

        assert all(c["resolved"] is True and c["chosenResolution"] == "use_ai" for c in resolved_detail["conflicts"])
        recalc = resolved_detail["staged2dSummary"]["recalculation_summary"]
        assert recalc["recalculated_nodes"] == [
            "arch_2d_walls_openings",
            "arch_room_topology",
            "mepf_clearance_check",
            "boq_quantities",
            "cost_estimate",
        ]
        assert recalc["elapsed_ms"] <= 1500.0
        ai_copy = incoming_doc.model_copy(deep=True)
        evaluate_document_topology(ai_copy)
        assert len(ai_copy.rooms) >= 1
        expected_ai_area = sum(float(r.area_m2) for r in ai_copy.rooms)
        assert expected_ai_area > 20.0
        assert recalc["topology_report"]["total_room_area_m2"] == pytest.approx(expected_ai_area, abs=0.05)

        cost_sum = recalc["cost_summary"]
        assert cost_sum["total_status"] == "PARTIAL_EXCLUSIONS"
        assert cost_sum["unpriced_item_count"] >= 1
        assert "GLAZING-CW" in cost_sum["unpriced_item_codes"]

        # Direct 5-node DAG verification with completely unrated item -> rate: None, pricing_status: "unknown"
        dag_unrated = propagate_draft_mutation(
            draft_id=draft_id,
            expected_draft_version=1,
            state={
                "cad_doc": current_doc,
                "db": db_session,
                "user_id": owner.id,
                "quantities": [
                    {"item_code": "CONC-M25", "item_name": "Wall", "unit": "m3", "quantity": 10.0},
                    {"item_code": "CUSTOM-UNRATED-PANEL", "item_name": "Custom Panel", "unit": "sqm", "quantity": 12.0},
                ],
            },
        )
        unrated_items = [li for li in dag_unrated["recalculation_summary"].get("boq_quantities") or []]
        assert len(unrated_items) == 2
        assert dag_unrated["recalculation_summary"]["cost_summary"]["total_status"] == "PARTIAL_EXCLUSIONS"
        assert "CUSTOM-UNRATED-PANEL" in dag_unrated["recalculation_summary"]["cost_summary"]["unpriced_item_codes"]

        pkg_hash = resolved_detail["draft"]["packageHash"]

        # 6. Stale snapshot accept returns HTTP 409 (if draft snapshot predates a newer CAD edit)
        stale_stage = site_tools.execute(
            "cad2d_dxf_three_way_merge",
            {
                "project_id": proj.id,
                "studio_id": "architecture",
                "incoming_attachment_id": att.attachment_id,
                "base_dxf_text": base_dxf_text,
            },
            db_session,
            owner.id,
            Turn(
                request_id=str(uuid4()),
                message="Stage stale check",
                page=f"/projects/{proj.id}/workspace",
                project_id=proj.id,
            ),
        )
        stale_id = stale_stage["draftId"]
        stale_detail = client.get(f"/api/assistant/drafts/{stale_id}").json()
        for sc in stale_detail["conflicts"]:
            assert client.post(
                f"/api/assistant/drafts/{stale_id}/conflicts/{sc['conflictId']}/resolve",
                json={"resolution": "keep_mine"},
            ).status_code == 200
        # Advance underlying CAD journal so stale_id's snapshot is outdated
        cad_after = cad_svc.apply_commands(
            db_session,
            proj.id,
            owner.id,
            commands=[{"op": "add_line", "x1": 0.0, "y1": -1.0, "x2": 1.0, "y2": -1.0}],
            if_match=mine_res["cad_etag"],
            command_id="advance-cad-seq",
            studio_id="architecture",
        )
        stale_accept = client.post(
            f"/api/assistant/drafts/{stale_id}/accept",
            json={
                "client_request_id": "req-stale-accept",
                "target": "project_head",
                "expected_package_hash": stale_detail["draft"]["packageHash"],
            },
        )
        assert stale_accept.status_code == 409
        assert stale_accept.json()["detail"]["code"] == "DRAFT_STALE"

        # 7. Dismiss cleanly without mutating head or manual edits
        dismiss_resp = client.post(f"/api/assistant/drafts/{stale_id}/dismiss")
        assert dismiss_resp.status_code == 200
        assert dismiss_resp.json()["draft"]["status"] == "DISMISSED"
        doc_after_dismiss = _load_current_cad_state(db_session, proj.id, studio_id="architecture")["document"]
        assert next(w for w in doc_after_dismiss.walls if w.entity_id == "wall_n1").start[1] == pytest.approx(4.5, abs=1e-6)

        # Undo extra line so original draft_id snapshot matches current CAD seq, OR stage fresh resolved draft
        # Re-stage draft_id cleanly against latest CAD seq for accept/replay/fault-hook tests:
        fresh_stage = site_tools.execute(
            "cad2d_dxf_three_way_merge",
            {
                "project_id": proj.id,
                "studio_id": "architecture",
                "incoming_attachment_id": att.attachment_id,
                "base_dxf_text": base_dxf_text,
            },
            db_session,
            owner.id,
            Turn(
                request_id=str(uuid4()),
                message="Stage final merge",
                page=f"/projects/{proj.id}/workspace",
                project_id=proj.id,
            ),
        )
        final_draft_id = fresh_stage["draftId"]
        final_detail = client.get(f"/api/assistant/drafts/{final_draft_id}").json()
        for fc in final_detail["conflicts"]:
            assert client.post(
                f"/api/assistant/drafts/{final_draft_id}/conflicts/{fc['conflictId']}/resolve",
                json={"resolution": "use_ai"},
            ).status_code == 200
        final_pkg_hash = client.get(f"/api/assistant/drafts/{final_draft_id}").json()["draft"]["packageHash"]

        # 8. _fault_hook("after_staging") rolls back cleanly with zero orphan revisions/staging files
        with pytest.raises(RuntimeError, match="fault:after_staging"):
            with fault_hook_context("after_staging"):
                AssistantDraftService().accept_draft(
                    db_session,
                    owner.id,
                    final_draft_id,
                    client_request_id="req-fault-after-staging",
                    target="project_head",
                    expected_package_hash=final_pkg_hash,
                )
        assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before
        assert db_session.query(AssistantAcceptanceReceipt).filter_by(client_request_id="req-fault-after-staging").first() is None
        assert db_session.get(AssistantDraftSession, final_draft_id).status == "ACTIVE"
        staging_files = [p for p in get_draft_staging_root().rglob("*") if p.is_file()]
        assert staging_files == []

        # 9. _fault_hook("during_publish") -> FAILED_RETRYABLE -> reconcile_receipt -> PUBLISHED (SHA-256 verified)
        with fault_hook_context("during_publish"):
            accept_resp = client.post(
                f"/api/assistant/drafts/{final_draft_id}/accept",
                json={
                    "client_request_id": "req-golden-accept",
                    "target": "project_head",
                    "expected_package_hash": final_pkg_hash,
                },
            )
        assert accept_resp.status_code == 200, accept_resp.text
        accept_body = accept_resp.json()
        receipt_id = accept_body["receiptId"]
        assert accept_body["publicationState"] == "FAILED_RETRYABLE"
        assert accept_body["pendingArtifactJobs"] >= 2

        jobs_failed = db_session.query(ArtifactPublicationJob).filter_by(receipt_id=receipt_id).all()
        assert len(jobs_failed) >= 2
        assert all(j.status == "FAILED_RETRYABLE" for j in jobs_failed)

        # Recover via reconcile_receipt -> PUBLISHED & SHA-256 verified
        reconciled = reconcile_receipt(db_session, receipt_id, actor_id=owner.id)
        assert reconciled.publication_state == "PUBLISHED"
        jobs_pub = db_session.query(ArtifactPublicationJob).filter_by(receipt_id=receipt_id).all()
        assert all(j.status == "PUBLISHED" for j in jobs_pub)
        assert_artifacts_published_or_409(db_session, project_id=proj.id, revision_id=rev.id)

        # Verify published CAD2D state: wall_n1 at 4.2m (use_ai), window_w1 auto-merged, stair_1 & all doors preserved!
        merged_final_doc = _load_current_cad_state(db_session, proj.id, studio_id="architecture")["document"]
        assert next(w for w in merged_final_doc.walls if w.entity_id == "wall_n1").start[1] == pytest.approx(4.2, abs=1e-6)
        assert next(o for o in merged_final_doc.openings if o.entity_id == "window_w1").offset_m == pytest.approx(1.8, abs=1e-6)
        assert {"door_d01_a", "door_d01_b", "door_d02_a", "window_w1"}.issubset({o.entity_id for o in merged_final_doc.openings})
        assert any(e.entity_id == "stair_1" for e in merged_final_doc.entities)

        # Verify published GeneratedFile bytes match expected_sha256 on disk
        for j in jobs_pub:
            if j.generated_file_id is not None:
                gf = db_session.get(GeneratedFile, j.generated_file_id)
                assert gf is not None
                assert (gf.metadata_json or {}).get("publication_state") == "PUBLISHED"
                assert (gf.metadata_json or {}).get("sha256") == j.expected_sha256

        # 10. Idempotent replay returns cached receipt (200, zero duplicate revision/BOQ)
        rev_count_after = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
        est_count_after = db_session.query(QuantityEstimate).filter_by(design_scenario_id=_scen.id).count()
        replay_resp = client.post(
            f"/api/assistant/drafts/{final_draft_id}/accept",
            json={
                "client_request_id": "req-golden-accept",
                "target": "project_head",
                "expected_package_hash": final_pkg_hash,
            },
        )
        assert replay_resp.status_code == 200
        assert replay_resp.json()["receiptId"] == receipt_id
        assert replay_resp.json()["publicationState"] == "PUBLISHED"
        assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_after
        assert db_session.query(QuantityEstimate).filter_by(design_scenario_id=_scen.id).count() == est_count_after
    finally:
        app.dependency_overrides.clear()
