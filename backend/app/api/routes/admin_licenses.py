"""Licensed engineer PE/SE credential submission & admin verification/revocation routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_admin_user, get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.audit import log_audit_event
from app.services.governance.license_registry import (
    VerificationMethodLiteral,
    flag_exports_for_revoked_credential,
    get_credential,
    list_all_credentials,
    list_credential_audit_events,
    list_credentials_for_user,
    revoke_credential,
    submit_credential,
    verify_credential,
)

router = APIRouter(tags=["licenses"])


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CredentialSubmitRequest(_StrictBody):
    license_number: str = Field(min_length=2, max_length=120)
    licensing_authority: str = Field(min_length=2, max_length=160)
    jurisdiction: str = Field(min_length=2, max_length=32)
    disciplines: list[str] = Field(min_length=1)
    evidence_document_sha256: str = Field(min_length=64, max_length=64)
    issued_at: datetime | None = None
    expires_at: datetime


class CredentialVerifyRequest(_StrictBody):
    verification_method: VerificationMethodLiteral = "ADMIN_DOCUMENT_ATTESTATION"
    notes: str | None = Field(default=None, max_length=1000)


class CredentialRevokeRequest(_StrictBody):
    reason: str = Field(min_length=2, max_length=1000)
    target_status: Literal["REVOKED", "SUSPENDED"] = "REVOKED"


@router.post("/api/licenses/submit", status_code=201)
def submit_my_credential(
    payload: CredentialSubmitRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    record = submit_credential(
        db,
        user_id=user.id,
        license_number=payload.license_number,
        licensing_authority=payload.licensing_authority,
        jurisdiction=payload.jurisdiction,
        disciplines=payload.disciplines,
        evidence_document_sha256=payload.evidence_document_sha256,
        issued_at=payload.issued_at,
        expires_at=payload.expires_at,
    )
    return {"credential": record.model_dump(mode="json")}


@router.get("/api/licenses/mine")
def get_my_credentials(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    records = list_credentials_for_user(db, user.id)
    return {
        "credentials": [r.model_dump(mode="json") for r in records],
        "total": len(records),
    }


@router.get("/api/admin/licenses")
def admin_list_credentials(
    status: str | None = Query(default=None),
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
) -> dict[str, Any]:
    records = list_all_credentials(db, status=status, user_id=user_id)
    log_audit_event(
        db,
        user_id=admin.id,
        action="admin.license.list",
        entity_type="licensed_credential",
        metadata={"status": status, "user_id": user_id, "count": len(records)},
    )
    return {
        "credentials": [r.model_dump(mode="json") for r in records],
        "total": len(records),
    }


@router.get("/api/admin/licenses/{credential_id}")
def admin_get_credential_detail(
    credential_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
) -> dict[str, Any]:
    rec = get_credential(db, credential_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Credential '{credential_id}' not found.")
    events = list_credential_audit_events(db, credential_id)
    return {
        "credential": rec.model_dump(mode="json"),
        "audit_events": events,
    }


@router.post("/api/admin/licenses/{credential_id}/verify")
def admin_verify_credential(
    credential_id: str,
    payload: CredentialVerifyRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
) -> dict[str, Any]:
    existing = get_credential(db, credential_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Credential '{credential_id}' not found.")
    if int(admin.id) == int(existing.user_id):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "SELF_VERIFICATION_FORBIDDEN",
                "message": "Administrators cannot self-verify their own PE/SE license credential.",
            },
        )
    updated = verify_credential(
        db,
        credential_id=credential_id,
        admin_user_id=admin.id,
        verification_method=payload.verification_method,
        notes=payload.notes,
    )
    log_audit_event(
        db,
        user_id=admin.id,
        action="admin.license.verify",
        entity_type="licensed_credential",
        entity_id=credential_id,
        metadata={
            "target_user_id": updated.user_id,
            "verification_method": updated.verification_method,
        },
    )
    return {"credential": updated.model_dump(mode="json")}


@router.post("/api/admin/licenses/{credential_id}/revoke")
def admin_revoke_credential(
    credential_id: str,
    payload: CredentialRevokeRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
) -> dict[str, Any]:
    updated = revoke_credential(
        db,
        credential_id=credential_id,
        actor_id=admin.id,
        reason=payload.reason,
        target_status=payload.target_status,
    )
    flagged = flag_exports_for_revoked_credential(
        db,
        credential_id=credential_id,
        reason=payload.reason,
    )
    log_audit_event(
        db,
        user_id=admin.id,
        action="admin.license.revoke",
        entity_type="licensed_credential",
        entity_id=credential_id,
        metadata={
            "target_user_id": updated.user_id,
            "target_status": updated.status,
            "reason": payload.reason,
            "flagged_exports": flagged,
        },
    )
    return {
        "credential": updated.model_dump(mode="json"),
        "flagged_exports": flagged,
    }
