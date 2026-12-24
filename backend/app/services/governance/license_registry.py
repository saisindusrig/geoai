"""Licensed PE/SE Credential Registry & Verification Gate (Wave 2 DB-Backed + Audit Events).

Enforces real credential submission, independent admin/registry attestation
(no self-attestation), dynamic expiry checks, revocation/suspension, immutable
licensed_credential_audit_events tracking, and jurisdiction/discipline matching
prior to PROFESSIONALLY_APPROVED sign-off.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import inspect as sa_inspect, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import (
    AuditLog,
    CadSheetPublication,
    GeneratedFile,
    LicensedCredentialAuditEvent,
)

CredentialStatusLiteral = Literal[
    "PENDING_VERIFICATION",
    "VERIFIED",
    "EXPIRED",
    "REVOKED",
    "SUSPENDED",
]

VerificationMethodLiteral = Literal[
    "REGISTRY_API",
    "ADMIN_DOCUMENT_ATTESTATION",
    "DIGITAL_SIGNATURE_CERT",
]

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

_JURISDICTION_ALIASES: dict[str, str] = {
    "INDIA": "IN",
    "IN": "IN",
    "IS": "IN",
    "USA": "US",
    "US": "US",
    "EU": "EU",
    "EUROCODE": "EU",
    "UK": "UK",
    "GB": "UK",
    "INTL": "INTL",
    "GLOBAL": "INTL",
}


class LicensedCredentialRecord(BaseModel):
    """Strict licensed engineer credential record."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(min_length=1)
    user_id: int
    license_number: str = Field(min_length=2, max_length=120)
    licensing_authority: str = Field(min_length=2, max_length=160)
    jurisdiction: str = Field(min_length=2, max_length=32)
    disciplines: list[str] = Field(min_length=1)
    status: CredentialStatusLiteral
    verification_method: VerificationMethodLiteral
    verified_by_actor_id: int | None = None
    evidence_document_sha256: str | None = None
    issued_at: datetime | None = None
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    verified_at: datetime | None = None

    @field_validator("evidence_document_sha256")
    @classmethod
    def _validate_sha256(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not _SHA256_HEX_RE.fullmatch(v):
            raise ValueError("evidence_document_sha256 must be a 64-character hex SHA-256 digest.")
        return v.lower()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | str | None) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
    else:
        parsed = dt
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _norm_jurisdiction(raw: str) -> str:
    tok = str(raw or "").strip().upper()
    return _JURISDICTION_ALIASES.get(tok, tok)


def _norm_disciplines(disciplines: list[str]) -> list[str]:
    out: list[str] = []
    for d in disciplines:
        cleaned = str(d or "").strip().lower()
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out


def _has_wave2_table(db: Session) -> bool:
    try:
        conn = db.connection()
        return bool(sa_inspect(conn).has_table("licensed_engineer_credentials"))
    except Exception:
        return False


def _has_audit_events_table(db: Session) -> bool:
    try:
        conn = db.connection()
        return bool(sa_inspect(conn).has_table("licensed_credential_audit_events"))
    except Exception:
        return False


def _fold_audit_credentials(db: Session) -> dict[str, LicensedCredentialRecord]:
    """Fold AuditLog credential lifecycle events deterministically in (created_at ASC, id ASC) order."""
    rows = (
        db.query(AuditLog)
        .filter(
            AuditLog.entity_type == "licensed_credential",
            AuditLog.action.in_(
                (
                    "license.credential.submitted",
                    "license.credential.verified",
                    "license.credential.revoked",
                    "license.credential.expired",
                )
            ),
        )
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
        .all()
    )
    folded: dict[str, dict[str, Any]] = {}
    for row in rows:
        meta = dict(row.metadata_json or {})
        cid = str(row.entity_id or meta.get("id") or "").strip()
        if not cid:
            continue
        if row.action == "license.credential.submitted":
            folded[cid] = {
                "id": cid,
                "user_id": int(meta.get("user_id") if meta.get("user_id") is not None else (row.user_id or 0)),
                "license_number": str(meta.get("license_number") or ""),
                "licensing_authority": str(meta.get("licensing_authority") or ""),
                "jurisdiction": str(meta.get("jurisdiction") or ""),
                "disciplines": list(meta.get("disciplines") or []),
                "status": "PENDING_VERIFICATION",
                "verification_method": str(meta.get("verification_method") or "ADMIN_DOCUMENT_ATTESTATION"),
                "verified_by_actor_id": None,
                "evidence_document_sha256": meta.get("evidence_document_sha256"),
                "issued_at": meta.get("issued_at"),
                "expires_at": meta.get("expires_at"),
                "revoked_at": None,
                "revocation_reason": None,
                "verified_at": None,
            }
        elif row.action == "license.credential.verified" and cid in folded:
            rec = folded[cid]
            rec["status"] = "VERIFIED"
            rec["verification_method"] = str(meta.get("verification_method") or rec["verification_method"])
            rec["verified_by_actor_id"] = int(meta["verified_by_actor_id"]) if meta.get("verified_by_actor_id") is not None else row.user_id
            rec["verified_at"] = meta.get("verified_at") or (row.created_at.isoformat() if row.created_at else _utcnow().isoformat())
        elif row.action == "license.credential.revoked" and cid in folded:
            rec = folded[cid]
            target_st = str(meta.get("target_status") or "REVOKED").upper()
            rec["status"] = target_st if target_st in ("REVOKED", "SUSPENDED") else "REVOKED"
            rec["revoked_at"] = meta.get("revoked_at") or (row.created_at.isoformat() if row.created_at else _utcnow().isoformat())
            rec["revocation_reason"] = meta.get("reason") or "Revoked"
        elif row.action == "license.credential.expired" and cid in folded:
            folded[cid]["status"] = "EXPIRED"

    result: dict[str, LicensedCredentialRecord] = {}
    for cid, payload in folded.items():
        result[cid] = LicensedCredentialRecord.model_validate(payload)
    return result


def _load_all_credentials(db: Session) -> dict[str, LicensedCredentialRecord]:
    if _has_wave2_table(db):
        rows = db.execute(
            text(
                "SELECT id, user_id, license_number, licensing_authority, jurisdiction, "
                "disciplines_json, status, verification_method, verified_by_actor_id, "
                "evidence_document_sha256, issued_at, expires_at, revoked_at, revocation_reason, verified_at "
                "FROM licensed_engineer_credentials"
            )
        ).mappings().all()
        out: dict[str, LicensedCredentialRecord] = {}
        for r in rows:
            disc_raw = r["disciplines_json"]
            if isinstance(disc_raw, str):
                disc_list = json.loads(disc_raw)
            else:
                disc_list = list(disc_raw or [])
            out[str(r["id"])] = LicensedCredentialRecord.model_validate(
                {
                    "id": str(r["id"]),
                    "user_id": int(r["user_id"]),
                    "license_number": str(r["license_number"]),
                    "licensing_authority": str(r["licensing_authority"]),
                    "jurisdiction": str(r["jurisdiction"]),
                    "disciplines": disc_list,
                    "status": str(r["status"]),
                    "verification_method": str(r["verification_method"] or "ADMIN_DOCUMENT_ATTESTATION"),
                    "verified_by_actor_id": r["verified_by_actor_id"],
                    "evidence_document_sha256": r["evidence_document_sha256"],
                    "issued_at": r["issued_at"],
                    "expires_at": r["expires_at"],
                    "revoked_at": r["revoked_at"],
                    "revocation_reason": r["revocation_reason"],
                    "verified_at": r["verified_at"],
                }
            )
        return out
    return _fold_audit_credentials(db)


def _add_credential_audit_event(
    db: Session,
    *,
    credential_id: str,
    actor_id: int,
    action: str,
    previous_status: str | None,
    new_status: str,
    reason: str | None,
    snapshot_hash: str,
) -> None:
    if not _has_audit_events_table(db):
        return
    db.add(
        LicensedCredentialAuditEvent(
            credential_id=credential_id,
            actor_id=int(actor_id),
            action=action,
            previous_status=previous_status,
            new_status=new_status,
            reason=reason,
            snapshot_hash=snapshot_hash,
        )
    )


def _write_audit_lifecycle_event(
    db: Session,
    *,
    user_id: int | None,
    action: str,
    credential_id: str,
    metadata: dict[str, Any],
) -> None:
    row = AuditLog(
        user_id=user_id,
        action=action,
        entity_type="licensed_credential",
        entity_id=credential_id,
        project_id=None,
        metadata_json=metadata,
    )
    db.add(row)
    db.commit()
    db.refresh(row)


def _normalized_license_key(licensing_authority: str, jurisdiction: str, license_number: str) -> tuple[str, str, str]:
    return (
        licensing_authority.strip().upper(),
        _norm_jurisdiction(jurisdiction),
        license_number.strip().upper(),
    )


def compute_credential_snapshot_hash(record: LicensedCredentialRecord) -> str:
    payload = {
        "id": record.id,
        "user_id": record.user_id,
        "license_number": record.license_number,
        "licensing_authority": record.licensing_authority,
        "jurisdiction": record.jurisdiction,
        "disciplines": sorted(record.disciplines),
        "status": record.status,
        "verification_method": record.verification_method,
        "verified_by_actor_id": record.verified_by_actor_id,
        "evidence_document_sha256": record.evidence_document_sha256,
        "expires_at": _ensure_utc(record.expires_at).isoformat(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def get_credential(db: Session, credential_id: str) -> LicensedCredentialRecord | None:
    return _load_all_credentials(db).get(credential_id)


def list_credentials_for_user(db: Session, user_id: int) -> list[LicensedCredentialRecord]:
    return [rec for rec in _load_all_credentials(db).values() if rec.user_id == int(user_id)]


def list_all_credentials(
    db: Session,
    *,
    status: str | None = None,
    user_id: int | None = None,
) -> list[LicensedCredentialRecord]:
    records = list(_load_all_credentials(db).values())
    if status is not None:
        want = str(status).strip().upper()
        records = [r for r in records if r.status == want]
    if user_id is not None:
        records = [r for r in records if int(r.user_id) == int(user_id)]
    return records


def list_credential_audit_events(db: Session, credential_id: str) -> list[dict[str, Any]]:
    if not _has_audit_events_table(db):
        return []
    rows = (
        db.query(LicensedCredentialAuditEvent)
        .filter(LicensedCredentialAuditEvent.credential_id == credential_id)
        .order_by(LicensedCredentialAuditEvent.id.asc())
        .all()
    )
    return [
        {
            "id": r.id,
            "credential_id": r.credential_id,
            "actor_id": r.actor_id,
            "action": r.action,
            "previous_status": r.previous_status,
            "new_status": r.new_status,
            "reason": r.reason,
            "snapshot_hash": r.snapshot_hash,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


def _persist_auto_expire_if_needed(
    db: Session,
    rec: LicensedCredentialRecord,
    *,
    actor_id: int,
) -> LicensedCredentialRecord:
    if rec.status not in ("PENDING_VERIFICATION", "VERIFIED"):
        return rec
    now = _utcnow()
    exp_utc = _ensure_utc(rec.expires_at)
    if exp_utc is None or exp_utc > now:
        return rec
    expired = rec.model_copy(update={"status": "EXPIRED"})
    if _has_wave2_table(db):
        db.execute(
            text(
                "UPDATE licensed_engineer_credentials "
                "SET status = 'EXPIRED', updated_at = :updated_at "
                "WHERE id = :id"
            ),
            {"id": expired.id, "updated_at": now},
        )
        _add_credential_audit_event(
            db,
            credential_id=expired.id,
            actor_id=actor_id,
            action="expired",
            previous_status=rec.status,
            new_status="EXPIRED",
            reason=f"Credential expired on {exp_utc.isoformat()}",
            snapshot_hash=compute_credential_snapshot_hash(expired),
        )
    _write_audit_lifecycle_event(
        db,
        user_id=actor_id,
        action="license.credential.expired",
        credential_id=expired.id,
        metadata={
            "id": expired.id,
            "previous_status": rec.status,
            "expired_at": now.isoformat(),
        },
    )
    return expired


def flag_exports_for_revoked_credential(
    db: Session,
    *,
    credential_id: str,
    reason: str,
) -> dict[str, list[int]]:
    """Flag unverified/unreleased exports referencing a revoked credential."""
    now_iso = _utcnow().isoformat()
    flagged_generated_ids: list[int] = []
    flagged_sheet_pub_ids: list[int] = []

    gen_rows = db.query(GeneratedFile).all()
    for row in gen_rows:
        meta = dict(row.metadata_json or {}) if isinstance(row.metadata_json, dict) else {}
        ref_cid = meta.get("credential_id") or meta.get("signoff_credential_id")
        if str(ref_cid or "") != credential_id:
            continue
        pub_state = str(meta.get("publication_state") or "").upper()
        released = bool(meta.get("released")) or bool(meta.get("verified_release"))
        if pub_state != "PUBLISHED" or not released:
            meta["credential_revoked"] = True
            meta["credential_revocation_reason"] = reason
            meta["credential_revocation_flagged_at"] = now_iso
            row.metadata_json = meta
            flag_modified(row, "metadata_json")
            flagged_generated_ids.append(int(row.id))

    sheet_rows = db.query(CadSheetPublication).all()
    for pub in sheet_rows:
        if str(pub.cde_state or "").lower() == "published":
            continue
        manifest = dict(pub.manifest_json or {}) if isinstance(pub.manifest_json, dict) else {}
        if str(manifest.get("credential_id") or "") == credential_id:
            manifest["credential_revoked"] = True
            manifest["credential_revocation_reason"] = reason
            manifest["credential_revocation_flagged_at"] = now_iso
            pub.manifest_json = manifest
            flag_modified(pub, "manifest_json")
            flagged_sheet_pub_ids.append(int(pub.id))

    if flagged_generated_ids or flagged_sheet_pub_ids:
        db.commit()

    return {
        "generated_file_ids": flagged_generated_ids,
        "sheet_publication_ids": flagged_sheet_pub_ids,
    }


def submit_credential(
    db: Session,
    *,
    user_id: int,
    license_number: str,
    licensing_authority: str,
    jurisdiction: str,
    disciplines: list[str],
    evidence_document_sha256: str,
    issued_at: datetime | None = None,
    expires_at: datetime,
) -> LicensedCredentialRecord:
    """Register a PE/SE credential in PENDING_VERIFICATION state with cross-user collision protection."""
    lic_no = str(license_number or "").strip()
    auth = str(licensing_authority or "").strip()
    jur = _norm_jurisdiction(jurisdiction)
    discs = _norm_disciplines(disciplines)
    sha = str(evidence_document_sha256 or "").strip().lower()
    if not lic_no or len(lic_no) < 2:
        raise HTTPException(422, "license_number must be at least 2 characters.")
    if not auth or len(auth) < 2:
        raise HTTPException(422, "licensing_authority must be at least 2 characters.")
    if not jur or len(jur) < 2:
        raise HTTPException(422, "jurisdiction must be provided.")
    if not discs:
        raise HTTPException(422, "At least one discipline must be specified.")
    if not _SHA256_HEX_RE.fullmatch(sha):
        raise HTTPException(422, "evidence_document_sha256 must be a valid 64-character hex SHA-256 digest.")

    exp_utc = _ensure_utc(expires_at)
    iss_utc = _ensure_utc(issued_at)
    assert exp_utc is not None

    target_key = _normalized_license_key(auth, jur, lic_no)
    existing = _load_all_credentials(db)
    for rec in existing.values():
        if rec.status in ("REVOKED", "SUSPENDED"):
            continue
        rec_key = _normalized_license_key(rec.licensing_authority, rec.jurisdiction, rec.license_number)
        if rec_key == target_key and int(rec.user_id) != int(user_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "LICENSE_CREDENTIAL_CONFLICT",
                    "message": (
                        f"License '{lic_no}' ({auth}, {jur}) is already registered to another user."
                    ),
                },
            )

    cred_id = f"cred-{uuid4().hex[:16]}"
    record = LicensedCredentialRecord(
        id=cred_id,
        user_id=int(user_id),
        license_number=lic_no,
        licensing_authority=auth,
        jurisdiction=jur,
        disciplines=discs,
        status="PENDING_VERIFICATION",
        verification_method="ADMIN_DOCUMENT_ATTESTATION",
        verified_by_actor_id=None,
        evidence_document_sha256=sha,
        issued_at=iss_utc,
        expires_at=exp_utc,
        revoked_at=None,
        revocation_reason=None,
        verified_at=None,
    )

    if _has_wave2_table(db):
        db.execute(
            text(
                "INSERT INTO licensed_engineer_credentials "
                "(id, user_id, license_number, licensing_authority, jurisdiction, disciplines_json, "
                "status, verification_method, verified_by_actor_id, evidence_document_sha256, issued_at, expires_at) "
                "VALUES (:id, :user_id, :license_number, :licensing_authority, :jurisdiction, :disciplines_json, "
                ":status, :verification_method, :verified_by_actor_id, :evidence_document_sha256, :issued_at, :expires_at)"
            ),
            {
                "id": record.id,
                "user_id": record.user_id,
                "license_number": record.license_number,
                "licensing_authority": record.licensing_authority,
                "jurisdiction": record.jurisdiction,
                "disciplines_json": json.dumps(record.disciplines),
                "status": record.status,
                "verification_method": record.verification_method,
                "verified_by_actor_id": None,
                "evidence_document_sha256": record.evidence_document_sha256,
                "issued_at": record.issued_at,
                "expires_at": record.expires_at,
            },
        )
        _add_credential_audit_event(
            db,
            credential_id=record.id,
            actor_id=int(user_id),
            action="submitted",
            previous_status=None,
            new_status=record.status,
            reason=None,
            snapshot_hash=compute_credential_snapshot_hash(record),
        )
        db.commit()

    _write_audit_lifecycle_event(
        db,
        user_id=int(user_id),
        action="license.credential.submitted",
        credential_id=cred_id,
        metadata={
            "id": cred_id,
            "user_id": int(user_id),
            "license_number": lic_no,
            "licensing_authority": auth,
            "jurisdiction": jur,
            "disciplines": discs,
            "verification_method": "ADMIN_DOCUMENT_ATTESTATION",
            "evidence_document_sha256": sha,
            "issued_at": iss_utc.isoformat() if iss_utc else None,
            "expires_at": exp_utc.isoformat(),
        },
    )
    return record


def verify_credential(
    db: Session,
    *,
    credential_id: str,
    admin_user_id: int,
    verification_method: VerificationMethodLiteral,
    notes: str | None = None,
) -> LicensedCredentialRecord:
    """Verify a submitted credential by an independent admin/authority (never self-attestation)."""
    records = _load_all_credentials(db)
    rec = records.get(credential_id)
    if rec is None:
        raise HTTPException(404, f"Credential '{credential_id}' not found.")

    if int(admin_user_id) == int(rec.user_id):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "SELF_ATTESTATION_FORBIDDEN",
                "message": "Engineers cannot self-verify their own PE/SE license credential.",
            },
        )
    if rec.status in ("REVOKED", "SUSPENDED"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_REVOKED",
                "message": f"Credential '{credential_id}' is {rec.status} and cannot be verified.",
            },
        )

    now = _utcnow()
    exp_utc = _ensure_utc(rec.expires_at)
    assert exp_utc is not None
    if exp_utc <= now:
        _persist_auto_expire_if_needed(db, rec, actor_id=int(admin_user_id))
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_EXPIRED",
                "message": f"Credential '{credential_id}' expired on {exp_utc.isoformat()}.",
            },
        )

    updated = rec.model_copy(
        update={
            "status": "VERIFIED",
            "verification_method": verification_method,
            "verified_by_actor_id": int(admin_user_id),
            "verified_at": now,
        }
    )

    if _has_wave2_table(db):
        db.execute(
            text(
                "UPDATE licensed_engineer_credentials "
                "SET status = :status, verification_method = :verification_method, "
                "verified_by_actor_id = :verified_by_actor_id, verified_at = :verified_at, "
                "updated_at = :updated_at "
                "WHERE id = :id"
            ),
            {
                "id": updated.id,
                "status": "VERIFIED",
                "verification_method": verification_method,
                "verified_by_actor_id": int(admin_user_id),
                "verified_at": now,
                "updated_at": now,
            },
        )
        _add_credential_audit_event(
            db,
            credential_id=updated.id,
            actor_id=int(admin_user_id),
            action="verified",
            previous_status=rec.status,
            new_status="VERIFIED",
            reason=notes or None,
            snapshot_hash=compute_credential_snapshot_hash(updated),
        )
        db.commit()

    _write_audit_lifecycle_event(
        db,
        user_id=int(admin_user_id),
        action="license.credential.verified",
        credential_id=updated.id,
        metadata={
            "id": updated.id,
            "verification_method": verification_method,
            "verified_by_actor_id": int(admin_user_id),
            "verified_at": now.isoformat(),
            "notes": notes or "",
        },
    )
    return updated


def revoke_credential(
    db: Session,
    *,
    credential_id: str,
    actor_id: int,
    reason: str,
    target_status: Literal["REVOKED", "SUSPENDED"] = "REVOKED",
) -> LicensedCredentialRecord:
    """Revoke or suspend a credential immediately and flag unverified/unreleased exports."""
    records = _load_all_credentials(db)
    rec = records.get(credential_id)
    if rec is None:
        raise HTTPException(404, f"Credential '{credential_id}' not found.")

    now = _utcnow()
    clean_reason = str(reason or "Revoked").strip() or "Revoked"
    updated = rec.model_copy(
        update={
            "status": target_status,
            "revoked_at": now,
            "revocation_reason": clean_reason,
        }
    )

    if _has_wave2_table(db):
        db.execute(
            text(
                "UPDATE licensed_engineer_credentials "
                "SET status = :status, revoked_at = :revoked_at, revocation_reason = :revocation_reason, "
                "updated_at = :updated_at "
                "WHERE id = :id"
            ),
            {
                "id": updated.id,
                "status": target_status,
                "revoked_at": now,
                "revocation_reason": clean_reason,
                "updated_at": now,
            },
        )
        _add_credential_audit_event(
            db,
            credential_id=updated.id,
            actor_id=int(actor_id),
            action="revoked" if target_status == "REVOKED" else "suspended",
            previous_status=rec.status,
            new_status=target_status,
            reason=clean_reason,
            snapshot_hash=compute_credential_snapshot_hash(updated),
        )
        db.commit()

    _write_audit_lifecycle_event(
        db,
        user_id=int(actor_id),
        action="license.credential.revoked",
        credential_id=updated.id,
        metadata={
            "id": updated.id,
            "target_status": target_status,
            "revoked_at": now.isoformat(),
            "reason": clean_reason,
        },
    )
    flag_exports_for_revoked_credential(
        db,
        credential_id=updated.id,
        reason=clean_reason,
    )
    return updated


def _jurisdiction_matches(cred_jur: str, target_jur: str) -> bool:
    cj = _norm_jurisdiction(cred_jur)
    tj = _norm_jurisdiction(target_jur)
    return cj == tj or cj == "INTL" or tj == "INTL"


def _disciplines_cover(cred_disciplines: list[str], required_disciplines: list[str] | None) -> bool:
    if not required_disciplines:
        return True
    owned = {d.strip().lower() for d in cred_disciplines if d.strip()}
    if "all" in owned or "general" in owned:
        return True
    req = {d.strip().lower() for d in required_disciplines if d.strip()}
    return req.issubset(owned)


def resolve_active_credential_for_signoff(
    db: Session,
    *,
    user_id: int,
    jurisdiction: str,
    disciplines: list[str] | None = None,
    credential_id: str | None = None,
) -> LicensedCredentialRecord:
    """Resolve an active, verified, unexpired, non-revoked credential for professional sign-off."""
    all_records = _load_all_credentials(db)
    now = _utcnow()

    if credential_id is not None:
        rec = all_records.get(str(credential_id).strip())
        if rec is None or int(rec.user_id) != int(user_id):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "LICENSE_CREDENTIAL_UNVERIFIED",
                    "message": "No verified PE/SE credential owned by the signing user matches credential_id.",
                },
            )
        candidates = [rec]
    else:
        candidates = [rec for rec in all_records.values() if int(rec.user_id) == int(user_id)]

    if not candidates:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_UNVERIFIED",
                "message": "Signing user has no verified PE/SE credential in the license registry.",
            },
        )

    saw_revoked = False
    saw_expired = False
    saw_scope_mismatch = False

    for rec in candidates:
        if rec.status in ("REVOKED", "SUSPENDED"):
            saw_revoked = True
            continue
        if rec.status == "EXPIRED":
            saw_expired = True
            continue
        if rec.status != "VERIFIED":
            continue
        exp_utc = _ensure_utc(rec.expires_at)
        assert exp_utc is not None
        if exp_utc <= now:
            _persist_auto_expire_if_needed(db, rec, actor_id=int(user_id))
            saw_expired = True
            continue
        if not _jurisdiction_matches(rec.jurisdiction, jurisdiction) or not _disciplines_cover(rec.disciplines, disciplines):
            saw_scope_mismatch = True
            continue
        return rec

    if saw_expired:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_EXPIRED",
                "message": "PE/SE license credential has expired and cannot be used for sign-off.",
            },
        )
    if saw_revoked:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_REVOKED",
                "message": "PE/SE license credential is revoked or suspended.",
            },
        )
    if saw_scope_mismatch:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "LICENSE_CREDENTIAL_UNVERIFIED",
                "message": f"Verified PE/SE credential does not cover jurisdiction '{jurisdiction}' or required discipline(s).",
            },
        )
    raise HTTPException(
        status_code=403,
        detail={
            "code": "LICENSE_CREDENTIAL_UNVERIFIED",
            "message": "PE/SE credential is not verified in the license registry.",
        },
    )
