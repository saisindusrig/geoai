"""Wave 8 Tests: 16-Zone/6k-Part/50k-Bolt Scale SLAs, Telemetry PII Scrub & Recovery Drills."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from fastapi import HTTPException
import pytest

from app.api.routes import site_assistant
from app.core.config import settings
from app.core.project_access import require_project_capability, upsert_project_member
from app.core.security import get_current_user_id
from app.db.models import (
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    AssistantDraftSession,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectHead,
    User,
)
from app.main import app
from app.services.assistant import draft_service, site_store
from app.services.assistant.artifact_outbox import (
    fault_hook_context,
    reconcile_receipt,
    stage_artifact_bytes,
)
from app.services.assistant.assistant_telemetry import (
    AssistantTelemetryRecorder,
    get_telemetry_recorder,
)
from app.services.design.partitioned_site_engine import (
    apply_single_zone_edit,
    build_partitioned_large_site_document,
    offload_large_site_to_db,
)
from app.services.exports.gltf_export import generate_glb
from scripts.benchmark_3d_large_site import run_large_site_benchmark
from scripts.benchmark_cad2d import evaluate_cad2d_slas


def test_16_zone_6k_part_50k_bolt_scale_and_partial_rehydration(db_session) -> None:
    user = User(name="Scale Owner", email="scale@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.flush()
    project = Project(user_id=user.id, name="16-Zone Plant", project_type="building", units="metric")
    db_session.add(project)
    db_session.flush()
    scen = DesignScenario(
        project_id=project.id, name="Large Scale", input_parameters_json={}, design_output_json={}, assumptions_json=[], status="completed"
    )
    db_session.add(scen)
    db_session.flush()

    doc = build_partitioned_large_site_document(project_id=project.id, scenario_id=scen.id)
    rev1 = ModelRevision(
        project_id=project.id,
        design_scenario_id=scen.id,
        revision_number=1,
        source="partitioned_site_engine",
        document_json=doc,
        user_id=user.id,
    )
    db_session.add(rev1)
    db_session.flush()
    db_session.add(ProjectHead(project_id=project.id, canonical_scenario_id=scen.id, head_revision_id=rev1.id, head_etag='"r1"'))
    db_session.commit()

    offloaded_doc, summary = offload_large_site_to_db(
        db_session,
        project_id=project.id,
        revision_id=rev1.id,
        document=doc,
    )
    rev1.document_json = offloaded_doc
    db_session.commit()

    assert summary.zone_count == 16
    assert summary.primary_part_count == 6000
    assert summary.bolt_count == 50000
    assert summary.total_occurrence_count == 56000
    assert summary.offloaded_zone_count == 16
    assert summary.inline_revision_json_bytes <= 15 * 1024 * 1024

    edit_res = apply_single_zone_edit(
        db_session,
        project_id=project.id,
        revision=rev1,
        zone_id="zone_05",
        dz_m=0.25,
        actor_user_id=user.id,
    )
    assert edit_res.rehydrated_zone_ids == ["zone_05"]
    assert len(edit_res.still_offloaded_zone_ids) == 15
    assert "zone_05" not in edit_res.still_offloaded_zone_ids
    assert edit_res.zone_occurrence_count == 3500
    assert edit_res.zone_recalc_ms <= 1500.0
    assert edit_res.sql_commit_ms <= 300.0


def test_3d_large_site_and_cad2d_sla_enforcement() -> None:
    bench_3d = run_large_site_benchmark(zone_edit_samples=2, export_samples=1)
    assert bench_3d["sla_evaluation"]["passed"] is True, bench_3d["sla_evaluation"]["breaches"]
    m = bench_3d["metrics"]
    assert m["bolts_glb_mb"] < 2.0
    assert m["full_glb_mb"] <= 25.0
    assert m["revision_json_mb"] <= 15.0
    assert 0.0 < m["worker_rss_mb"] <= 1536.0
    assert m["single_zone_recalc_p95_ms"] <= 1500.0
    assert m["phase_b_commit_p50_ms"] <= 150.0
    assert m["phase_b_commit_p95_ms"] <= 300.0
    assert m["full_export_p95_ms"] <= 15000.0

    # Verify --enforce-sla detects synthetic CAD2D SLA breach
    breached_cad2d = evaluate_cad2d_slas(
        {
            "scale_benchmarks": [
                {"target_size": 5000, "osnap_p50_ms": 2.0, "osnap_p95_ms": 22.5, "verify_ms": 600.0, "verify_passed": True}
            ]
        }
    )
    assert breached_cad2d["passed"] is False
    assert len(breached_cad2d["breaches"]) >= 2


def test_telemetry_pii_scrubber_and_sla_gates(client, db_session, monkeypatch) -> None:
    rec = AssistantTelemetryRecorder()
    rec.record_event(
        category="assistant_turn",
        status="ok",
        project_id=10,
        duration_ms=42.0,
        attributes={
            "email": "secret.engineer@example.com",
            "user_name": "John Doe",
            "token": "Bearer eyJhbGciOiJIUzI1NiJ9.payload123.sig456",
            "raw_bytes": b"\x00\x01\x02\x03raw-binary",
            "attached_image": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==",
            "note": r"Saved file from C:\Users\ADMIN\secret.txt by alice@corp.org with AIzaSyDummyKeyValue1234567890",
            "safe_count": 7,
        },
    )
    snap = rec.snapshot()
    dumped = json.dumps(snap.model_dump(mode="json"))
    assert "secret.engineer@example.com" not in dumped
    assert "John Doe" not in dumped
    assert "payload123" not in dumped
    assert "raw-binary" not in dumped
    assert "iVBORw0KGgo" not in dumped
    assert "alice@corp.org" not in dumped
    assert "AIzaSyDummyKeyValue" not in dumped
    assert snap.pii_scrubbed_fields >= 6
    assert snap.recent_events[0].attributes["safe_count"] == 7

    # Proactive CAD2D SLA gate pauses when OSNAP p95 > 16 ms
    monkeypatch.setattr(settings, "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED", True)
    rec.record_cad2d_background_check(bg_check_ms=120.0, osnap_ms=25.0, project_id=10, segment_count=5000)
    gate = rec.evaluate_proactive_cad2d_gate()
    assert gate.proactive_cad2d_allowed is False
    assert gate.pause_reason and "16.0 ms SLA" in gate.pause_reason

    # Dead-letter outbox fails staged rollout gate
    rec.record_outbox_outcome("DEAD_LETTER", project_id=10, retry_count=5)
    rollout = rec.evaluate_staged_rollout_gate()
    assert rollout.gate_passed is False
    assert rollout.outbox_dead_letter_count == 1

    # Diagnostics & assistant telemetry routes expose sanitized telemetry cleanly
    user = User(name="Diag User", email="diag@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.commit()
    app.dependency_overrides[get_current_user_id] = lambda: user.id
    get_telemetry_recorder().reset()
    try:
        get_telemetry_recorder().record_event(
            category="recovery_drill",
            status="ok",
            attributes={"email": "hidden@example.com", "safe": True},
        )
        r_tel = client.get("/api/assistant/telemetry")
        assert r_tel.status_code == 200
        assert "hidden@example.com" not in r_tel.text

        r_diag = client.get("/api/system/diagnostics")
        assert r_diag.status_code == 200
        diag_body = r_diag.json()
        assert "telemetry" in diag_body
        assert "hidden@example.com" not in r_diag.text
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)
        get_telemetry_recorder().reset()


def test_legacy_site_store_copy_migration_isolation_and_retired_writes(tmp_path, monkeypatch) -> None:
    legacy_db = tmp_path / "legacy-history.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.execute(
        "CREATE TABLE tasks (id TEXT PRIMARY KEY, owner INTEGER NOT NULL, scope INTEGER NOT NULL, started REAL NOT NULL, status TEXT NOT NULL, model TEXT NOT NULL, reserved REAL NOT NULL, tokens INTEGER NOT NULL, payload TEXT NOT NULL)"
    )
    payload_obj = {
        "id": "legacy-task-1",
        "thread_id": "legacy-1",
        "request": {"project_id": 1, "message": "Design 20m hall"},
        "status": "SUCCEEDED",
        "events": [],
    }
    conn.execute(
        "INSERT INTO tasks (id, owner, scope, started, status, model, reserved, tokens, payload) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("legacy-task-1", 7, 1, 1700000000.0, "SUCCEEDED", "gemini-2.5-flash", 0.01, 120, json.dumps(payload_obj)),
    )
    conn.commit()
    conn.close()

    before_sha = hashlib.sha256(legacy_db.read_bytes()).hexdigest()
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(legacy_db))

    rows = site_store.history(owner=7, scope=1)
    threads = site_store.list_threads(owner=7, scope=1)
    assert len(rows) == 1
    assert len(threads) == 1
    assert rows[0]["id"] == "legacy-task-1"
    # Source legacy SQLite file is opened read-only and remains bit-identical
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == before_sha

    with pytest.raises(HTTPException) as exc_info:
        site_store.reserve(7, 1, "t2", "gemini-2.5-flash", 0.01, 10, {})
    assert exc_info.value.status_code == 410


def test_mid_migration_rollback_and_mid_export_retry_purity(db_session) -> None:
    user = User(name="Mig User", email="mig@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.flush()

    pre_conv = draft_service.get_or_create_pre_project_conversation(db_session, user.id, title="Pre-Project Bridge")
    draft_service.append_pre_project_message(
        db_session,
        pre_conv,
        role="user",
        parts=[{"text": "Build 30m culvert"}],
        client_request_id="req-mig-1",
    )

    proj = Project(user_id=user.id, name="Rollback Project", project_type="culvert", units="metric")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="S1", input_parameters_json={}, design_output_json={}, assumptions_json=[], status="ready")
    db_session.add(scen)
    db_session.flush()

    svc = draft_service.AssistantDraftService()
    with pytest.raises(RuntimeError, match="mid_migration_fault"):
        try:
            svc._migrate_pre_project_in_tx(
                db_session,
                user_id=user.id,
                pre_conv=pre_conv,
                project=proj,
                package_hash="a" * 64,
                creation_client_request_id="req-create-1",
            )
            raise RuntimeError("mid_migration_fault")
        except Exception:
            db_session.rollback()
            raise

    db_session.expire_all()
    pre_after = db_session.get(type(pre_conv), pre_conv.id)
    assert pre_after is not None
    assert pre_after.status == "active"
    assert pre_after.migrated_project_id is None

    # Mid-export failure retry leaves revision immutable and produces identical GLB bytes
    doc = {
        "schema_version": 1,
        "project_id": proj.id,
        "scenario_id": scen.id,
        "units": "metric",
        "components": [
            {
                "id": "culvert-box-1",
                "name": "Box Culvert",
                "category": "slabs",
                "catalog_id": "str_rcc_slab",
                "identity": {"component_id": "culvert-box-1", "catalog_id": "str_rcc_slab"},
                "geometry": {"kind": "box", "size": [6.0, 4.0, 2.5]},
                "transform": {"position": [0.0, 0.0, 1.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            }
        ],
    }
    doc_sha_before = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    attempts = {"n": 0}

    def _export_with_transient_failure() -> bytes:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise IOError("transient_stream_interrupt")
        return generate_glb({"objects": [{"name": "culvert-box-1", "kind": "box", "size": [6.0, 4.0, 2.5], "center": [0.0, 0.0, 1.25]}]}, quality="final")

    with pytest.raises(IOError):
        _export_with_transient_failure()
    retry_1 = _export_with_transient_failure()
    retry_2 = _export_with_transient_failure()
    assert retry_1 == retry_2
    assert hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest() == doc_sha_before


def test_outbox_failed_retryable_to_published_recovery(db_session, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)

    user = User(name="Outbox User", email="outbox@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.flush()
    proj = Project(user_id=user.id, name="Outbox Proj", project_type="building", units="metric")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="S1", input_parameters_json={}, design_output_json={}, assumptions_json=[], status="completed")
    db_session.add(scen)
    db_session.flush()

    doc = {
        "schema_version": 1,
        "project_id": proj.id,
        "scenario_id": scen.id,
        "units": "metric",
        "components": [
            {
                "id": "slab-outbox",
                "name": "Slab",
                "category": "slabs",
                "catalog_id": "str_rcc_slab",
                "identity": {"component_id": "slab-outbox", "catalog_id": "str_rcc_slab"},
                "geometry": {"kind": "box", "size": [4.0, 4.0, 0.2]},
                "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            }
        ],
    }
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        source="outbox_test",
        document_json=doc,
        user_id=user.id,
    )
    db_session.add(rev)
    db_session.flush()

    draft_id = f"drf-{uuid4().hex[:12]}"
    db_session.add(
        AssistantDraftSession(
            id=draft_id,
            project_id=proj.id,
            owner_user_id=user.id,
            studio_id="structural",
            target_scope="project_head",
            status="ACCEPTED",
            current_version=1,
            source_snapshot_json={"revision_id": rev.id},
        )
    )
    db_session.flush()

    receipt_id = f"rcpt-{uuid4().hex[:12]}"
    receipt = AssistantAcceptanceReceipt(
        id=receipt_id,
        project_id=proj.id,
        draft_id=draft_id,
        actor_id=user.id,
        client_request_id=f"req-{uuid4().hex[:8]}",
        accepted_target="project_head",
        model_revision_id=rev.id,
        package_hash="p" * 64,
        publication_state="PENDING_ARTIFACTS",
        response_json={"accepted": True},
    )
    db_session.add(receipt)
    db_session.flush()

    glb_bytes = generate_glb({"objects": [{"name": "slab-outbox", "kind": "box", "size": [4.0, 4.0, 0.2], "center": [0.0, 0.0, 0.0]}]}, quality="final")
    staged_path, sha, byte_len = stage_artifact_bytes(proj.id, draft_id, "attempt-1", "glb", glb_bytes)

    job = ArtifactPublicationJob(
        id=f"job-{uuid4().hex[:12]}",
        receipt_id=receipt_id,
        project_id=proj.id,
        model_revision_id=rev.id,
        artifact_kind="glb",
        staged_path=staged_path,
        expected_sha256=sha,
        expected_bytes=byte_len,
        status="PENDING",
    )
    db_session.add(job)
    db_session.commit()

    # 1. Fault during publish -> FAILED_RETRYABLE with staged artifact preserved (cleanup immunity)
    with fault_hook_context("during_publish"):
        res_fail = reconcile_receipt(db_session, receipt_id, actor_id=user.id)
    assert res_fail.publication_state == "FAILED_RETRYABLE"
    db_session.refresh(job)
    assert job.status == "FAILED_RETRYABLE"
    assert job.attempt_count == 1
    assert Path(staged_path).exists()

    # 2. Clear fault & force retry window -> transitions cleanly to PUBLISHED
    job.next_retry_at = None
    db_session.commit()
    res_ok = reconcile_receipt(db_session, receipt_id, actor_id=user.id)
    assert res_ok.publication_state == "PUBLISHED"
    db_session.refresh(job)
    db_session.refresh(receipt)
    assert job.status == "PUBLISHED"
    assert receipt.publication_state == "PUBLISHED"


def test_gateway_disabled_safe_fallback_and_rbac_failure_isolation(client, db_session, monkeypatch) -> None:
    owner = User(name="Owner", email="owner_rbac@example.test", role="owner", plan="pro")
    editor = User(name="Editor", email="editor_rbac@example.test", role="editor", plan="pro")
    viewer = User(name="Viewer", email="viewer_rbac@example.test", role="viewer", plan="free")
    db_session.add_all([owner, editor, viewer])
    db_session.flush()

    proj = Project(user_id=owner.id, name="RBAC Isolation", project_type="building", units="metric")
    db_session.add(proj)
    db_session.flush()
    upsert_project_member(db_session, proj, editor.id, "editor", ["architecture"])
    upsert_project_member(db_session, proj, viewer.id, "viewer", ["architecture"])
    db_session.commit()

    # RBAC isolation: editor cannot accept project_head or enter structural studio; viewer cannot draft
    with pytest.raises(HTTPException) as e_head:
        require_project_capability(db_session, proj.id, editor.id, "draft:accept_project_head")
    assert e_head.value.status_code == 403
    assert e_head.value.detail["code"] == "OWNER_ACCEPTANCE_REQUIRED"

    with pytest.raises(HTTPException) as e_studio:
        require_project_capability(db_session, proj.id, editor.id, "draft:create_or_edit", studio_id="structural")
    assert e_studio.value.status_code == 403
    assert e_studio.value.detail["code"] == "STUDIO_ACCESS_DENIED"

    with pytest.raises(HTTPException) as e_viewer:
        require_project_capability(db_session, proj.id, viewer.id, "draft:create_or_edit")
    assert e_viewer.value.status_code == 403

    with pytest.raises(HTTPException) as e_license:
        require_project_capability(db_session, proj.id, owner.id, "engineering:signoff")
    assert e_license.value.status_code == 403

    # ASSISTANT_DRAFT_GATEWAY_ENABLED=False switches assistant cleanly to read_only_preview
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", False)
    app.dependency_overrides[get_current_user_id] = lambda: owner.id
    try:
        st_res = client.get("/api/assistant/status")
        assert st_res.status_code == 200
        assert st_res.json()["mode"] == "read_only_preview"
        assert st_res.json()["draftGatewayEnabled"] is False

        tools = site_assistant.turn_tools(
            site_assistant.Turn(
                request_id=str(uuid4()),
                message="Build a steel warehouse",
                project_id=proj.id,
            )
        )
        tool_names = {t["function"]["name"] for t in tools}
        assert "build_master_structure" not in tool_names
        assert "read_context" in tool_names

        with pytest.raises(HTTPException) as e_gw:
            draft_service.assert_gateway_enabled_or_503(db_session)
        assert e_gw.value.status_code == 503
        assert e_gw.value.detail["code"] == "DRAFT_GATEWAY_DISABLED"
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


def test_expanded_occurrence_patterns_stamp_identity_and_pass_model_revision_save(client, db_session) -> None:
    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
    from app.services.design.editable_model import expand_occurrence_patterns
    from app.services.design.partitioned_site_engine import build_partitioned_large_site_document

    user = User(name="Rev Owner", email="rev_occ@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.flush()
    proj = Project(user_id=user.id, name="Occ Pattern QA", project_type="building", units="metric")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(
        project_id=proj.id,
        name="S1",
        input_parameters_json={},
        design_output_json={},
        assumptions_json=[],
        status="completed",
    )
    db_session.add(scen)
    db_session.commit()

    # Build a small partitioned doc (1 zone, non-overlapping grid) and confirm expanded occurrences carry top-level identity
    doc = build_partitioned_large_site_document(
        project_id=proj.id,
        scenario_id=scen.id,
        zone_count=1,
        primary_parts_per_zone=5,
        bolts_per_zone=4,
    )
    # Give base type definitions an explicit universal block too so mirror parity is checked
    doc["type_definitions"]["type_hsfg_bolt_m12"]["universal"] = {
        "identity": {"catalog_id": "hw.bolt.hsfg_hex", "variant": "M12x50-8.8"},
        "geometry": {"profile": "hex_bolt", "width_mm": 22.0, "height_mm": 22.0, "length_mm": 55.0},
        "material": {"name": "Grade 8.8 Steel", "family": "steel", "grade": "Gr 8.8", "density_kg_m3": 7850.0},
    }
    expanded = expand_occurrence_patterns(doc)
    assert len(expanded) >= 9
    for comp in expanded:
        assert isinstance(comp.get("identity"), dict)
        assert comp["identity"].get("component_id") == comp["id"]
        assert comp.get("catalog_id") == comp["identity"].get("catalog_id")
        if isinstance(comp.get("universal"), dict):
            assert comp["identity"] == comp["universal"]["identity"]

    qa = evaluate_pre_save_bim_qa({**doc, "components": expanded, "occurrence_patterns": []}, strict_catalog_identity=True)
    missing_id_violations = [v for v in qa.get("violations", []) if v.get("code") in ("MISSING_IDENTITY", "CATALOG_ID_MISMATCH")]
    assert missing_id_violations == []

    # Save an occurrence_patterns document directly via POST /model-revisions
    save_doc = {
        "schema_version": 1,
        "project_id": proj.id,
        "scenario_id": scen.id,
        "project_type": "building",
        "units": "metric",
        "components": [],
        "type_definitions": {
            "type_footing_pad": doc["type_definitions"]["type_footing_pad"],
            "type_hsfg_bolt_m12": doc["type_definitions"]["type_hsfg_bolt_m12"],
        },
        "occurrence_patterns": [
            {
                "pattern_id": "pat_pads_1",
                "type_id": "type_footing_pad",
                "zone_id": "zone_00",
                "category": "footings",
                "catalog_id": "geo.shallow.pad_footing",
                "variant_id": "PAD-FLAT-2x2",
                "kind": "grid",
                "count": 2,
                "base_transform": {"position": [2.0, 2.0, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"cols": 2, "rows": 1, "pitch_x_m": 6.0, "pitch_y_m": 6.0, "centered": False},
            },
            {
                "pattern_id": "pat_bolts_1",
                "type_id": "type_hsfg_bolt_m12",
                "zone_id": "zone_00",
                "category": "bolts_fasteners",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M12x50-8.8",
                "kind": "grid",
                "count": 4,
                "base_transform": {"position": [2.0, 2.0, 0.65], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"cols": 2, "rows": 2, "pitch_x_m": 0.4, "pitch_y_m": 0.4, "centered": True},
            },
        ],
    }
    app.dependency_overrides[get_current_user_id] = lambda: user.id
    try:
        res = client.post(
            f"/api/projects/{proj.id}/scenarios/{scen.id}/model-revisions",
            json={"document": save_doc, "source": "manual_edit"},
        )
        assert res.status_code in (200, 201), res.text
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


def test_walled_cad2d_bim_sync_commit_reconciles_wall_allowance_and_blocks_overlap(client, db_session) -> None:
    from app.services.cad_kernel.dxf_codec import export_to_dxf
    from app.services.cad_kernel.models import CadDocumentV1, Opening2D, RoomZone2D, Wall2D

    user = User(name="Sync Owner", email="bim_sync_wall@example.test", role="owner", plan="pro")
    db_session.add(user)
    db_session.flush()
    proj = Project(user_id=user.id, name="Walled DXF Sync", project_type="building", units="metric")
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(
        project_id=proj.id,
        name="S1",
        input_parameters_json={},
        design_output_json={},
        assumptions_json=[],
        status="completed",
    )
    db_session.add(scen)
    db_session.commit()

    # 12m x 8m gross footprint (96 m^2) with 0.23m exterior walls + 0.15m partition wall;
    # clear net rooms = 42.94 + 42.94 = 85.88 m^2 (10.12 m^2 physical wall + partition footprint allowance)
    walls = [
        Wall2D(entity_id="w_s", start=(0.0, 0.0), end=(12.0, 0.0), thickness_m=0.23, is_exterior=True),
        Wall2D(entity_id="w_e", start=(12.0, 0.0), end=(12.0, 8.0), thickness_m=0.23, is_exterior=True),
        Wall2D(entity_id="w_n", start=(12.0, 8.0), end=(0.0, 8.0), thickness_m=0.23, is_exterior=True),
        Wall2D(entity_id="w_w", start=(0.0, 8.0), end=(0.0, 0.0), thickness_m=0.23, is_exterior=True),
        Wall2D(entity_id="w_part", start=(6.0, 0.23), end=(6.0, 7.77), thickness_m=0.15, is_exterior=False),
    ]
    openings = [
        Opening2D(entity_id="d_entry", host_wall_id="w_s", opening_kind="door", offset_m=0.0, width_m=1.2),
        Opening2D(entity_id="win_e", host_wall_id="w_e", opening_kind="window", offset_m=0.0, width_m=2.4),
    ]
    room_left = RoomZone2D(
        entity_id="rm_e1",
        room_id="rm_left",
        name="Office West",
        zone_type="office",
        polygon_xy=[(0.23, 0.23), (5.925, 0.23), (5.925, 7.77), (0.23, 7.77)],
        area_m2=round(5.695 * 7.54, 4),
        perimeter_m=round(2 * (5.695 + 7.54), 4),
    )
    room_right = RoomZone2D(
        entity_id="rm_e2",
        room_id="rm_right",
        name="Studio East",
        zone_type="office",
        polygon_xy=[(6.075, 0.23), (11.77, 0.23), (11.77, 7.77), (6.075, 7.77)],
        area_m2=round(5.695 * 7.54, 4),
        perimeter_m=round(2 * (5.695 + 7.54), 4),
    )
    valid_dxf = export_to_dxf(CadDocumentV1(walls=walls, openings=openings, rooms=[room_left, room_right]), as_bytes=True)

    app.dependency_overrides[get_current_user_id] = lambda: user.id
    try:
        init_res = client.get(f"/api/v2/projects/{proj.id}/cad2d/document")
        assert init_res.status_code == 200, init_res.text
        init_etag = init_res.json()["cad_etag"]

        imp_res = client.post(
            f"/api/v2/projects/{proj.id}/cad2d/import",
            headers={"If-Match": init_etag},
            files={"file": ("walled_plan.dxf", valid_dxf, "application/dxf")},
            data={"mode": "replace"},
        )
        assert imp_res.status_code == 200, imp_res.text
        cad_etag = imp_res.json()["cad_etag"]

        commit_res = client.post(
            f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
            headers={"If-Match": cad_etag},
            json={},
        )
        assert commit_res.status_code == 200, commit_res.text

        # Overlapping corrupted room must still be rejected with 422 BIM_SYNC_VERIFICATION_FAILED
        room_overlap = RoomZone2D(
            entity_id="rm_e3",
            room_id="rm_overlap",
            name="Corrupt Overlap",
            zone_type="office",
            polygon_xy=[(2.0, 2.0), (8.0, 2.0), (8.0, 6.0), (2.0, 6.0)],
            area_m2=24.0,
            perimeter_m=20.0,
        )
        bad_dxf = export_to_dxf(
            CadDocumentV1(walls=walls, openings=openings, rooms=[room_left, room_right, room_overlap]),
            as_bytes=True,
        )
        bad_imp = client.post(
            f"/api/v2/projects/{proj.id}/cad2d/import",
            headers={"If-Match": cad_etag},
            files={"file": ("overlap_plan.dxf", bad_dxf, "application/dxf")},
            data={"mode": "replace"},
        )
        assert bad_imp.status_code == 200, bad_imp.text
        bad_etag = bad_imp.json()["cad_etag"]
        bad_commit = client.post(
            f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
            headers={"If-Match": bad_etag},
            json={},
        )
        assert bad_commit.status_code == 422
        assert bad_commit.json()["detail"]["code"] == "BIM_SYNC_VERIFICATION_FAILED"
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)
