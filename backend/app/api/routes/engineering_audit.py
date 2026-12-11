"""Auditable Engineering Code-Check Dossier & Engineer Sign-Off API routes."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.projects import get_owned_project
from app.core.security import get_current_user
from app.db.models import DesignScenario, ModelRevision, User
from app.db.session import get_db
from app.services.audit import log_audit_event
from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit

router = APIRouter(prefix="/api/projects/{project_id}", tags=["engineering-audit"])


class SignOffRequest(BaseModel):
    reviewer_name: str = Field(min_length=2, max_length=120)
    license_id: str = Field(min_length=2, max_length=80)
    design_code: str = Field(default="IS", max_length=32)
    notes: str = Field(default="", max_length=1000)
    confirmed_site_geotech: bool = False


def _latest_revision_and_context(db: Session, project_id: int) -> tuple[ModelRevision, str, dict[str, Any], list[dict[str, Any]], str]:
    rev = (
        db.query(ModelRevision)
        .filter(ModelRevision.project_id == project_id)
        .order_by(ModelRevision.id.desc())
        .first()
    )
    if rev is None or not isinstance(rev.document_json, dict):
        raise HTTPException(404, "No saved 3D model revision exists for this project yet.")
    scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
    meta = rev.document_json.get("metadata") or {}
    scen_params = (scen.input_parameters_json if scen else {}) or {}
    spec_meta = meta.get("design_spec") or scen_params.get("design_spec") or {}
    dims_meta = dict(spec_meta.get("dimensions") or {})
    for k_src, k_dst in (
        ("floors", "floors"),
        ("width_m", "width_m"),
        ("depth_m", "depth_m"),
        ("deck_width_m", "width_m"),
        ("pier_spacing_m", "span_length_m"),
        ("clearance_m", "clearance_m"),
        ("height_m", "height_m"),
    ):
        if k_dst not in dims_meta and scen_params.get(k_src) is not None:
            dims_meta[k_dst] = scen_params[k_src]
    archetype = str(meta.get("archetype") or spec_meta.get("archetype") or scen_params.get("archetype") or "bridge_i_girder")
    comps = rev.document_json.get("components") or rev.document_json.get("objects") or []
    doc_sha = hashlib.sha256(
        json.dumps(rev.document_json, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return rev, archetype, dims_meta, comps, doc_sha


@router.post("/engineering-audit")
def run_project_engineering_audit(
    project_id: int,
    config: DesignBasisConfig | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Run coupled 3D direct stiffness analysis + multi-code auditable checks + BBS/Steel/Zero-Gap audits."""
    project = get_owned_project(project_id, db, user.id)
    rev, archetype, dims_meta, comps, doc_sha = _latest_revision_and_context(db, project_id)
    cfg = config or DesignBasisConfig()
    audit_out = run_engineering_code_audit(comps, archetype=archetype, dims=dims_meta, config=cfg)
    return {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        **audit_out,
    }


@router.post("/engineering-signoff")
def record_engineering_signoff(
    project_id: int,
    payload: SignOffRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Record an auditable PE/Engineer Review Sign-Off bound to the exact model revision SHA-256."""
    project = get_owned_project(project_id, db, user.id)
    rev, archetype, _dims, _comps, doc_sha = _latest_revision_and_context(db, project_id)
    signed_at = datetime.now(timezone.utc).isoformat()
    receipt = {
        "projectId": project.id,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        "reviewerName": payload.reviewer_name,
        "licenseId": payload.license_id,
        "designCode": payload.design_code,
        "confirmedSiteGeotech": payload.confirmed_site_geotech,
        "notes": payload.notes,
        "signedAt": signed_at,
        "status": "ENGINEER_REVIEW_RECORDED",
    }
    log_audit_event(
        db,
        user_id=user.id,
        action="engineering.signoff",
        entity_type="model_revision",
        entity_id=str(rev.id),
        project_id=project.id,
        metadata=receipt,
    )
    return receipt
