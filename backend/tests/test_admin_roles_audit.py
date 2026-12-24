"""Admin roles, rate/template protection, and audit logging tests."""

import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import ROLE_ADMIN, ROLE_USER, create_access_token
from app.db.models import AuditLog, User
from app.db.session import SessionLocal
from app.main import app
from app.services import jobs

client = TestClient(app)


@pytest.fixture(autouse=True, scope="module")
def _ensure_tables():
    from app.db.init_db import init_db
    init_db()


def _auth(user_id: int) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _ensure_user(user_id: int, email: str, name: str, role: str = ROLE_USER) -> None:
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None:
            db.add(User(id=user_id, name=name, email=email, role=role))
        else:
            user.role = role
        db.commit()
    finally:
        db.close()


def test_new_users_default_to_role_user():
    email = "role_default@example.com"
    db = SessionLocal()
    try:
        db.query(User).filter(User.email == email).delete()
        db.commit()
    finally:
        db.close()
    r = client.post(
        "/api/auth/register",
        json={"name": "Role Test", "email": email, "password": "securepass1"},
    )
    assert r.status_code == 201
    assert r.json()["user"]["role"] == ROLE_USER


def test_normal_user_cannot_create_rate():
    _ensure_user(10, "user10@test.com", "User Ten", ROLE_USER)
    _ensure_user(11, "admin11@test.com", "Admin Eleven", ROLE_ADMIN)
    r = client.post(
        "/api/admin/rates",
        json={
            "region": "default",
            "item_code": "TEST-X",
            "item_name": "Test item",
            "unit": "m3",
            "rate": 100,
            "currency": "INR",
        },
        headers=_auth(10),
    )
    # Normal users can save personal custom overrides (is_custom=True), never global default rates.
    assert r.status_code == 201
    assert r.json()["is_custom"] is True

    adm = client.post(
        "/api/admin/rates",
        json={
            "region": "default",
            "item_code": "GLOBAL-ONLY-X",
            "item_name": "Global Rate",
            "unit": "m3",
            "rate": 500,
            "currency": "INR",
        },
        headers=_auth(11),
    )
    assert adm.status_code == 201
    global_id = adm.json()["id"]
    del_resp = client.delete(f"/api/admin/rates/{global_id}", headers=_auth(10))
    assert del_resp.status_code == 403


def test_admin_can_create_update_delete_rate():
    _ensure_user(11, "admin11@test.com", "Admin Eleven", ROLE_ADMIN)
    headers = _auth(11)
    r = client.post(
        "/api/admin/rates",
        json={
            "region": "default",
            "item_code": "ADM-TEST",
            "item_name": "Admin test",
            "unit": "m3",
            "rate": 123,
            "currency": "INR",
        },
        headers=headers,
    )
    assert r.status_code == 201
    rate_id = r.json()["id"]

    r2 = client.put(
        f"/api/admin/rates/{rate_id}",
        json={
            "region": "default",
            "item_code": "ADM-TEST",
            "item_name": "Admin test",
            "unit": "m3",
            "rate": 456,
            "currency": "INR",
        },
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["rate"] == 456

    r3 = client.delete(f"/api/admin/rates/{rate_id}", headers=headers)
    assert r3.status_code == 204


def test_normal_user_can_read_rates():
    _ensure_user(12, "reader12@test.com", "Reader", ROLE_USER)
    r = client.get("/api/admin/rates", headers=_auth(12))
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_normal_user_cannot_update_template():
    _ensure_user(13, "user13@test.com", "User 13", ROLE_USER)
    templates = client.get("/api/admin/templates", headers=_auth(13)).json()
    assert templates
    tid = templates[0]["id"]
    r = client.put(
        f"/api/admin/templates/{tid}",
        json={
            "project_type": templates[0]["project_type"],
            "name": templates[0]["name"],
            "default_parameters_json": templates[0]["default_parameters_json"],
        },
        headers=_auth(13),
    )
    assert r.status_code == 403


def test_dev_mock_user_is_admin_when_jwt_off():
    with patch.object(settings, "AUTH_REQUIRE_JWT", False):
        with patch.object(settings, "DEV_MOCK_USER_ROLE", "admin"):
            r = client.get("/api/auth/me")
            assert r.status_code == 200
            assert r.json()["role"] == ROLE_ADMIN


def test_audit_logged_on_login_and_register():
    import uuid

    db = SessionLocal()
    try:
        db.query(AuditLog).filter(AuditLog.action.in_(["auth.login", "auth.register"])).delete()
        db.commit()
    finally:
        db.close()

    email = f"audit_user_{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={"name": "Audit", "email": email, "password": "securepass1"},
    )
    assert reg.status_code == 201

    login = client.post("/api/auth/login", json={"email": email, "password": "securepass1"})
    assert login.status_code == 200

    db = SessionLocal()
    try:
        actions = {row.action for row in db.query(AuditLog).all()}
        assert "auth.register" in actions
        assert "auth.login" in actions
    finally:
        db.close()


def test_audit_logged_on_rate_update():
    _ensure_user(14, "admin14@test.com", "Admin 14", ROLE_ADMIN)
    headers = _auth(14)
    created = client.post(
        "/api/admin/rates",
        json={
            "region": "default",
            "item_code": "AUDIT-R",
            "item_name": "Audit rate",
            "unit": "m3",
            "rate": 1,
            "currency": "INR",
        },
        headers=headers,
    ).json()
    client.put(
        f"/api/admin/rates/{created['id']}",
        json={**created, "rate": 2},
        headers=headers,
    )
    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "rate.update").count() >= 1
    finally:
        db.close()
    client.delete(f"/api/admin/rates/{created['id']}", headers=headers)


def test_generation_started_and_cancel_audit(monkeypatch):
    # This audit test uses persistent dev storage. Prior suite runs must not
    # consume its daily generation allowance; quota behavior has its own tests.
    from app.services import usage
    current_usage = usage._current_usage
    monkeypatch.setattr(usage, "_current_usage", lambda db, user, key, project_id:
        0 if key == "max_generations_per_day" else current_usage(db, user, key, project_id))
    _ensure_user(15, "gen15@test.com", "Gen User", ROLE_USER)
    headers = _auth(15)
    project = client.post(
        "/api/projects",
        json={"name": "Audit Gen", "project_type": "flyover"},
        headers=headers,
    ).json()
    pid = project["id"]

    gen = client.post(
        f"/api/projects/{pid}/design/generate",
        json={"scenario_name": "Audit scenario", "parameters": {}, "generation_mode": "fast_preview"},
        headers=headers,
    )
    assert gen.status_code == 200
    job_id = gen.json()["job_id"]

    client.post(f"/api/jobs/{job_id}/cancel", headers=headers)

    db = SessionLocal()
    try:
        actions = {row.action for row in db.query(AuditLog).filter(AuditLog.project_id == pid).all()}
        assert "generation.started" in actions
        assert "generation.cancelled" in actions
    finally:
        db.close()

    client.delete(f"/api/projects/{pid}", headers=headers)


def test_normal_user_cannot_view_audit_logs():
    _ensure_user(16, "user16@test.com", "User 16", ROLE_USER)
    r = client.get("/api/admin/audit", headers=_auth(16))
    assert r.status_code == 403


def test_admin_can_view_audit_logs():
    _ensure_user(17, "admin17@test.com", "Admin 17", ROLE_ADMIN)
    r = client.get("/api/admin/audit", headers=_auth(17))
    assert r.status_code == 200
    body = r.json()
    assert "entries" in body
    assert isinstance(body["entries"], list)


def test_system_status_includes_roles_and_audit_flags():
    r = client.get("/api/system/status")
    prod = r.json()["production"]
    assert prod["roles_enabled"] is True
    assert prod["audit_enabled"] is True
    assert prod["admin_routes_protected"] is True


def test_job_owner_context_still_stored():
    async def noop(_job_id: str):
        await asyncio.sleep(0)
        return {"ok": True}

    async def run_case():
        return jobs.submit(noop, user_id=99, project_id=88)

    job_id = asyncio.run(run_case())
    status = jobs.get_status(job_id)
    assert status["user_id"] == 99
    assert status["project_id"] == 88


def test_unified_rbac_capability_matrix_blocks_editor_from_review_and_head_accept():
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException
    from app.core.project_access import require_project_capability, upsert_project_member
    from app.db.models import Project
    from app.services.governance.license_registry import submit_credential, verify_credential

    _ensure_user(201, "rbac_owner@test.com", "Owner", ROLE_USER)
    _ensure_user(202, "rbac_editor@test.com", "Editor", ROLE_USER)
    _ensure_user(203, "rbac_reviewer@test.com", "Reviewer", ROLE_USER)
    _ensure_user(204, "rbac_viewer@test.com", "Viewer", ROLE_USER)
    _ensure_user(205, "rbac_admin@test.com", "Admin", ROLE_ADMIN)

    db = SessionLocal()
    try:
        proj = Project(user_id=201, name="RBAC Matrix Proj", project_type="building")
        db.add(proj)
        db.flush()
        upsert_project_member(db, proj, 202, "editor", ["architecture"])
        upsert_project_member(db, proj, 203, "reviewer", ["structural"])
        upsert_project_member(db, proj, 204, "viewer", ["architecture"])
        db.commit()

        # Editor CANNOT perform studio:technical_review, pipeline:approve_gate, engineering:signoff, or draft:accept_project_head
        for cap in (
            "studio:technical_review",
            "pipeline:approve_gate",
            "engineering:signoff",
            "draft:accept_project_head",
            "project:admin",
        ):
            with pytest.raises(HTTPException) as exc:
                require_project_capability(db, proj.id, 202, cap, studio_id="architecture")
            assert exc.value.status_code == 403

        # Editor CAN edit & accept working branch in allowed studio, and use cad2d:markup_review / cad2d:publish_cde
        for cap in ("project:read", "draft:create_or_edit", "draft:accept_working_branch", "cad2d:markup_review", "cad2d:publish_cde"):
            _, role, _ = require_project_capability(db, proj.id, 202, cap, studio_id="architecture")
            assert role == "editor"

        # Reviewer CAN review & approve gate in structural studio, and cad2d:markup_review, CANNOT edit or accept head or publish CDE
        for cap in ("project:read", "studio:technical_review", "pipeline:approve_gate", "cad2d:markup_review"):
            _, role, _ = require_project_capability(db, proj.id, 203, cap, studio_id="structural")
            assert role == "reviewer"
        for cap in ("draft:create_or_edit", "draft:accept_working_branch", "draft:accept_project_head", "cad2d:publish_cde"):
            with pytest.raises(HTTPException) as exc:
                require_project_capability(db, proj.id, 203, cap, studio_id="structural")
            assert exc.value.status_code == 403

        # Viewer can only read
        require_project_capability(db, proj.id, 204, "project:read")
        with pytest.raises(HTTPException) as exc_v:
            require_project_capability(db, proj.id, 204, "cad2d:markup_review", studio_id="architecture")
        assert exc_v.value.status_code == 403

        # engineering:signoff enforces verified license credential
        with pytest.raises(HTTPException) as exc_no_lic:
            require_project_capability(db, proj.id, 203, "engineering:signoff", studio_id="structural", jurisdiction="IN")
        assert exc_no_lic.value.status_code == 403

        cred = submit_credential(
            db,
            user_id=203,
            license_number="IN-PE-9921",
            licensing_authority="COA-IN",
            jurisdiction="IN",
            disciplines=["structural"],
            evidence_document_sha256="a" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=90),
        )
        verify_credential(
            db,
            credential_id=cred.id,
            admin_user_id=205,
            verification_method="ADMIN_DOCUMENT_ATTESTATION",
        )
        _, role, _ = require_project_capability(
            db,
            proj.id,
            203,
            "engineering:signoff",
            studio_id="structural",
            jurisdiction="IN",
            disciplines=["structural"],
        )
        assert role == "reviewer"

        # Owner can accept project_head
        _, owner_role, _ = require_project_capability(db, proj.id, 201, "draft:accept_project_head")
        assert owner_role == "owner"
    finally:
        db.close()


def test_admin_license_routes_submit_verify_self_block_and_revoke():
    from datetime import datetime, timedelta, timezone
    from app.db.models import GeneratedFile, LicensedCredentialAuditEvent, Project

    _ensure_user(210, "lic_eng@test.com", "Lic Eng", ROLE_USER)
    _ensure_user(211, "lic_admin@test.com", "Lic Admin", ROLE_ADMIN)
    _ensure_user(212, "lic_self_admin@test.com", "Lic Self Admin", ROLE_ADMIN)

    exp = (datetime.now(timezone.utc) + timedelta(days=120)).isoformat()

    # Non-admin cannot list admin licenses
    assert client.get("/api/admin/licenses", headers=_auth(210)).status_code == 403

    # Engineer submits credential -> 201 PENDING_VERIFICATION
    sub_r = client.post(
        "/api/licenses/submit",
        json={
            "license_number": "ROUTE-PE-101",
            "licensing_authority": "NSPE",
            "jurisdiction": "US",
            "disciplines": ["structural"],
            "evidence_document_sha256": "b" * 64,
            "expires_at": exp,
        },
        headers=_auth(210),
    )
    assert sub_r.status_code == 201, sub_r.text
    cred_id = sub_r.json()["credential"]["id"]
    assert sub_r.json()["credential"]["status"] == "PENDING_VERIFICATION"

    # Mine lists it
    mine_r = client.get("/api/licenses/mine", headers=_auth(210))
    assert mine_r.status_code == 200
    assert any(c["id"] == cred_id for c in mine_r.json()["credentials"])

    # Admin self-verification blocked -> 403 SELF_VERIFICATION_FORBIDDEN
    self_sub = client.post(
        "/api/licenses/submit",
        json={
            "license_number": "SELF-PE-202",
            "licensing_authority": "NSPE",
            "jurisdiction": "US",
            "disciplines": ["civil"],
            "evidence_document_sha256": "c" * 64,
            "expires_at": exp,
        },
        headers=_auth(212),
    )
    assert self_sub.status_code == 201
    self_cid = self_sub.json()["credential"]["id"]
    self_ver = client.post(
        f"/api/admin/licenses/{self_cid}/verify",
        json={"verification_method": "REGISTRY_API"},
        headers=_auth(212),
    )
    assert self_ver.status_code == 403
    assert self_ver.json()["detail"]["code"] == "SELF_VERIFICATION_FORBIDDEN"

    # Independent admin verifies -> 200 VERIFIED
    ver_r = client.post(
        f"/api/admin/licenses/{cred_id}/verify",
        json={"verification_method": "ADMIN_DOCUMENT_ATTESTATION", "notes": "Checked registry"},
        headers=_auth(211),
    )
    assert ver_r.status_code == 200, ver_r.text
    assert ver_r.json()["credential"]["status"] == "VERIFIED"

    # Seed an unverified GeneratedFile referencing this credential to confirm revocation flags it
    db = SessionLocal()
    try:
        proj = Project(user_id=210, name="Revoke Flag Proj", project_type="building")
        db.add(proj)
        db.flush()
        gf = GeneratedFile(
            project_id=proj.id,
            file_type="pdf",
            file_url="/files/test.pdf",
            metadata_json={"credential_id": cred_id, "publication_state": "PENDING"},
        )
        db.add(gf)
        db.commit()
        gf_id = gf.id
    finally:
        db.close()

    # Revoke -> 200 REVOKED + flags export + writes audit events
    rev_r = client.post(
        f"/api/admin/licenses/{cred_id}/revoke",
        json={"reason": "License suspended for review"},
        headers=_auth(211),
    )
    assert rev_r.status_code == 200, rev_r.text
    assert rev_r.json()["credential"]["status"] == "REVOKED"
    assert gf_id in rev_r.json()["flagged_exports"]["generated_file_ids"]

    detail_r = client.get(f"/api/admin/licenses/{cred_id}", headers=_auth(211))
    assert detail_r.status_code == 200
    actions = [ev["action"] for ev in detail_r.json()["audit_events"]]
    assert actions == ["submitted", "verified", "revoked"]

    db = SessionLocal()
    try:
        gf_check = db.get(GeneratedFile, gf_id)
        assert gf_check.metadata_json.get("credential_revoked") is True
        assert db.query(LicensedCredentialAuditEvent).filter_by(credential_id=cred_id).count() == 3
    finally:
        db.close()
