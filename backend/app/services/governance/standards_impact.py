"""Deterministic Standards Impact Assessment Engine (7-Case Governance Matrix)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Literal

from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    ReferenceSourceRecord,
    StudioWorkingModel,
)
from app.domain.assistant_drafts import (
    LocalAdoptionStatus,
    StandardsAccessRights,
    StandardsImpactItemContract,
    StandardsImpactStatus,
)
from app.services.assistant.draft_service import AssistantDraftService
from app.services.assistant.storage import lock_project
from app.services.governance.audit_trail import extract_governance_metadata
from app.services.governance.code_registry import REGISTERED_CODES, get_studio_code_matrix
from app.services.governance.models import CodeCoverageRecord, GovernanceReport, StrictModel
from app.services.governance.standards_lookup import (
    StandardLookupQuery,
    StandardsLookupResult,
    lookup_standard,
)
from app.services.site_profiles.evidence import EvidenceCollector

CURRENT_SOLVER_VERSION = "struvocivil-solver/2.0.0"

_JURISDICTION_ALIASES: dict[str, str] = {
    "INDIA": "IN",
    "IS": "IN",
    "USA": "US",
    "US": "US",
    "EUROCODE": "EU",
    "EU": "EU",
    "UK": "UK",
    "GB": "UK",
    "ALL": "INTL",
    "INTL": "INTL",
}

_DISCIPLINE_CODE_HINTS: dict[str, tuple[str, ...]] = {
    "structural": ("IS_800", "IS_2062", "IS_808", "IS_456", "IS_1893", "IS_13920", "IS_875", "AISC", "ACI", "ASCE", "EN_1992", "EN_1993", "EN_1998", "EN_1995", "IS_883", "TIA_222", "IEC_61400"),
    "architecture": ("NBC_INDIA", "IBC_", "ASHRAE_90_1", "EN_17037"),
    "mepf": ("ASHRAE_62", "ASHRAE_HANDBOOK", "NFPA_", "IEC_60909", "IEEE_1584", "IPC_"),
    "civil": ("IRC_", "IS_6403", "AASHTO_", "AREMA_", "EN_1997", "FHWA_", "IS_6512", "USACE_", "IS_3370", "AWWA_", "IS_4651", "BS_6349"),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _norm_jur(value: str | None) -> str:
    cleaned = (value or "IN").strip().upper()
    return _JURISDICTION_ALIASES.get(cleaned, cleaned or "IN")


def _norm_str(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


class StandardCandidateInput(StrictModel):
    """Explicit or lookup-backed standard source candidate for impact assessment."""

    source_key: str = Field(min_length=1, max_length=96)
    standard_name: str | None = Field(default=None, max_length=160)
    latest_edition: str | None = Field(default=None, max_length=64)
    amendment: str = Field(default="", max_length=128)
    jurisdiction: str | None = Field(default=None, max_length=32)
    effective_date: str | None = Field(default=None, max_length=32)
    local_adoption_status: LocalAdoptionStatus | None = None
    access_rights: StandardsAccessRights | None = None
    status: Literal["ACTIVE", "SUPERSEDED", "EXPIRED", "REVOKED", "UNAVAILABLE"] | None = None
    offline_fallback: bool | None = None
    source_sha256: str | None = Field(default=None, max_length=64)
    unresolved_question: str | None = Field(default=None, max_length=2000)
    affected_checks: list[str] = Field(default_factory=list)
    unsupported_amendment: bool = False
    in_scope: bool | None = None


class StandardsImpactAssessmentResult(StrictModel):
    """Complete deterministic assessment output; never transfers PE/SE sign-offs."""

    project_id: int
    revision_id: int | None = None
    jurisdiction: str
    current_solver_version: str
    saved_solver_version: str | None = None
    items: list[StandardsImpactItemContract] = Field(default_factory=list)
    signoff_transferred: Literal[False] = False
    prior_signoff_present: bool = False
    prior_signoff_invalidated: bool = False
    compliance_claim_blocked: bool = False
    blocked_clauses: list[str] = Field(default_factory=list)
    advisory_notices: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    staged_draft_id: str | None = None
    staged_draft: dict[str, Any] | None = None
    evidence_ids: list[str] = Field(default_factory=list)


def _infer_project_studios(doc: dict[str, Any], meta: dict[str, Any]) -> set[str]:
    studios: set[str] = set()
    studios_meta = meta.get("studios")
    if isinstance(studios_meta, dict):
        for k, v in studios_meta.items():
            if k in ("architecture", "structural", "mepf", "civil") and isinstance(v, dict):
                studios.add(k)
    for comp in doc.get("components") or []:
        if not isinstance(comp, dict):
            continue
        cmeta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        cat = str(comp.get("category") or comp.get("layer") or cmeta.get("discipline") or "").lower()
        if any(t in cat for t in ("col", "beam", "slab", "footing", "foundation", "truss", "steel", "brace", "base_plate")):
            studios.add("structural")
        elif any(t in cat for t in ("wall", "door", "window", "room", "roof", "stair", "arch")):
            studios.add("architecture")
        elif any(t in cat for t in ("pipe", "duct", "hvac", "elec", "panel", "sprinkler", "plumb", "mep")):
            studios.add("mepf")
        elif any(t in cat for t in ("road", "bridge", "pier", "dam", "culvert", "retaining", "civil", "soil")):
            studios.add("civil")
    return studios or {"structural"}


def _matching_elements_for_code(
    doc: dict[str, Any],
    source_key: str,
    standard_name: str,
) -> list[str]:
    matched: list[str] = []
    comps = [c for c in (doc.get("components") or []) if isinstance(c, dict)]
    key_norm = source_key.lower()
    std_norm = standard_name.lower()

    target_studio: str | None = None
    for studio, prefixes in _DISCIPLINE_CODE_HINTS.items():
        if any(source_key.upper().startswith(p) for p in prefixes):
            target_studio = studio
            break

    for comp in comps:
        cmeta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        uid = str(cmeta.get("element_uid") or comp.get("id") or "").strip()
        if not uid:
            continue
        explicit_stds: list[str] = []
        for src_list in (
            cmeta.get("standards"),
            (comp.get("universal") or {}).get("engineering", {}).get("standards")
            if isinstance(comp.get("universal"), dict)
            and isinstance((comp.get("universal") or {}).get("engineering"), dict)
            else None,
        ):
            if isinstance(src_list, list):
                explicit_stds.extend(str(s).lower() for s in src_list)
        if cmeta.get("design_code"):
            explicit_stds.append(str(cmeta["design_code"]).lower())

        if any(key_norm in s or std_norm in s for s in explicit_stds):
            matched.append(uid)
            continue

        cat = str(comp.get("category") or comp.get("layer") or cmeta.get("discipline") or "").lower()
        if target_studio == "structural" and any(t in cat for t in ("col", "beam", "slab", "footing", "foundation", "truss", "steel", "brace", "base_plate", "str")):
            matched.append(uid)
        elif target_studio == "architecture" and any(t in cat for t in ("wall", "door", "window", "room", "roof", "stair", "arch")):
            matched.append(uid)
        elif target_studio == "mepf" and any(t in cat for t in ("pipe", "duct", "hvac", "elec", "panel", "sprinkler", "plumb", "mep")):
            matched.append(uid)
        elif target_studio == "civil" and any(t in cat for t in ("road", "bridge", "pier", "dam", "culvert", "retaining", "civil", "soil", "geo")):
            matched.append(uid)

    return matched[:500]


def _extract_pinned_basis(
    doc: dict[str, Any],
    gov: GovernanceReport | None,
) -> tuple[dict[str, dict[str, Any]], str | None, str]:
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    pinned: dict[str, dict[str, Any]] = {}

    if gov is not None:
        for cov in gov.code_coverage:
            pinned[cov.code_id] = {
                "edition": cov.edition,
                "amendments": list(cov.amendments),
                "check_coverage": dict(cov.check_coverage),
                "jurisdiction": cov.jurisdiction,
                "standard": cov.standard,
            }
        saved_solver = gov.solver_version
    else:
        raw_gov = meta.get("governance") if isinstance(meta.get("governance"), dict) else {}
        for raw_cov in raw_gov.get("code_coverage") or []:
            if isinstance(raw_cov, dict) and raw_cov.get("code_id"):
                pinned[str(raw_cov["code_id"])] = {
                    "edition": str(raw_cov.get("edition") or ""),
                    "amendments": list(raw_cov.get("amendments") or []),
                    "check_coverage": dict(raw_cov.get("check_coverage") or {}),
                    "jurisdiction": str(raw_cov.get("jurisdiction") or "IN"),
                    "standard": str(raw_cov.get("standard") or raw_cov["code_id"]),
                }
        solver_meta = meta.get("solver_meta") if isinstance(meta.get("solver_meta"), dict) else {}
        saved_solver = raw_gov.get("solver_version") or solver_meta.get("version")

    # Explicit revision standards pinning overlay if present
    explicit_pins = meta.get("pinned_standards") or meta.get("standards_basis")
    if isinstance(explicit_pins, dict):
        for cid, info in explicit_pins.items():
            if not isinstance(info, dict):
                continue
            entry = pinned.setdefault(str(cid), {"edition": "", "amendments": [], "check_coverage": {}, "jurisdiction": "IN", "standard": str(cid)})
            if info.get("edition") is not None:
                entry["edition"] = str(info["edition"])
            if info.get("amendment"):
                entry["amendments"] = [str(info["amendment"])]
            elif isinstance(info.get("amendments"), list):
                entry["amendments"] = [str(a) for a in info["amendments"]]
            if info.get("jurisdiction"):
                entry["jurisdiction"] = str(info["jurisdiction"])

    jur = _norm_jur(
        meta.get("jurisdiction")
        or meta.get("design_code")
        or (next(iter(pinned.values())).get("jurisdiction") if pinned else "IN")
    )
    return pinned, (str(saved_solver) if saved_solver else None), jur


def _has_professional_signoff(db: Session, project_id: int, rev: ModelRevision | None, doc: dict[str, Any]) -> bool:
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    if str(meta.get("readiness_state") or "").upper() == "PROFESSIONALLY_APPROVED":
        return True
    if rev is None:
        return False
    rows = (
        db.query(AuditLog)
        .filter(
            AuditLog.project_id == project_id,
            AuditLog.action == "engineering.signoff",
            AuditLog.entity_type == "model_revision",
            AuditLog.entity_id == str(rev.id),
        )
        .all()
    )
    return any(
        isinstance(r.metadata_json, dict)
        and str(r.metadata_json.get("status") or "").upper() == "PROFESSIONALLY_APPROVED"
        for r in rows
    )


def _emit_standards_event(
    db: Session,
    *,
    project_id: int,
    actor_id: int,
    revision_id: int | None,
    items: list[StandardsImpactItemContract],
    staged_draft_id: str | None,
) -> None:
    lock_project(db, project_id)
    head = db.get(ProjectHead, project_id, populate_existing=True)
    if head is None:
        return
    max_seq = db.query(func.max(ProjectEvent.sequence)).filter(ProjectEvent.project_id == project_id).scalar() or 0
    next_seq = max(int(head.event_sequence or 0), int(max_seq)) + 1
    head.event_sequence = next_seq
    ev = ProjectEvent(
        project_id=project_id,
        sequence=next_seq,
        event_type="standards.update_detected",
        revision_id=revision_id if revision_id is not None else head.head_revision_id,
        etag=head.head_etag or '"rev-0-empty"',
        actor_id=actor_id,
        studio_id=None,
        payload_json={
            "projectId": project_id,
            "revisionId": revision_id,
            "signoffTransferred": False,
            "stagedDraftId": staged_draft_id,
            "items": [i.model_dump(mode="json", by_alias=True) for i in items],
        },
    )
    db.add(ev)
    db.flush()
    try:
        from app.services.governance.revalidation_orchestrator import notify_sse_wakeup

        notify_sse_wakeup(project_id, "standards.update_detected", sequence=int(ev.sequence))
    except Exception:
        pass


def assess_standards_impact(
    db: Session,
    *,
    project_id: int,
    revision_id: int | None = None,
    candidates: list[StandardCandidateInput | StandardsLookupResult | ReferenceSourceRecord | dict[str, Any]] | None = None,
    code_ids: list[str] | None = None,
    current_solver_version: str = CURRENT_SOLVER_VERSION,
    assessment_date: str | None = None,
    actor_id: int | None = None,
    studio_id: str | None = None,
    stage_draft: bool = True,
    record_evidence: bool = True,
    emit_events: bool = True,
    offline_only: bool | None = None,
    now_utc: datetime | None = None,
) -> StandardsImpactAssessmentResult:
    """Assess retrieved/cached standards against REGISTERED_CODES and saved revision basis.

    Deterministically evaluates all 7 governance cases without ever transferring
    prior ``PROFESSIONALLY_APPROVED`` sign-offs onto updated drafts.
    """
    now = _ensure_utc(now_utc) or _utcnow()
    today_iso = (assessment_date or now.date().isoformat()).strip()[:10]

    rev_q = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        rev = rev_q.filter(ModelRevision.id == revision_id).first()
    else:
        head = db.get(ProjectHead, project_id)
        if head is not None and head.head_revision_id is not None:
            rev = rev_q.filter(ModelRevision.id == head.head_revision_id).first()
        else:
            rev = rev_q.order_by(ModelRevision.revision_number.desc(), ModelRevision.id.desc()).first()

    doc: dict[str, Any] = dict(rev.document_json) if (rev is not None and isinstance(rev.document_json, dict)) else {}
    meta: dict[str, Any] = dict(doc.get("metadata") or {}) if isinstance(doc.get("metadata"), dict) else {}
    gov = extract_governance_metadata(doc) if doc else None
    pinned_basis, saved_solver_version, project_jur = _extract_pinned_basis(doc, gov)
    project_studios = _infer_project_studios(doc, meta)
    prior_signoff = _has_professional_signoff(db, project_id, rev, doc)

    # Determine studio-matrix in-scope codes for this project's active studios & jurisdiction
    in_scope_matrix_codes: set[str] = set(pinned_basis.keys())
    for st in project_studios:
        try:
            for rec in get_studio_code_matrix(st, project_jur):
                in_scope_matrix_codes.add(rec.code_id)
        except ValueError:
            pass

    # Normalize incoming candidates or pull from DB/lookup
    normalized_sources: list[dict[str, Any]] = []
    if candidates:
        for cand in candidates:
            if isinstance(cand, StandardsLookupResult):
                normalized_sources.append(
                    {
                        "source_key": cand.source_key,
                        "standard_name": cand.standard_name,
                        "latest_edition": cand.edition,
                        "amendment": cand.amendment,
                        "jurisdiction": cand.jurisdiction,
                        "effective_date": cand.effective_date,
                        "local_adoption_status": cand.local_adoption_status,
                        "access_rights": cand.access_rights,
                        "status": cand.status,
                        "offline_fallback": cand.offline_fallback,
                        "source_sha256": cand.content_sha256,
                        "unresolved_question": cand.unresolved_question,
                        "metadata": cand.metadata,
                        "source_url": cand.source_url,
                        "publisher": cand.publisher,
                    }
                )
            elif isinstance(cand, ReferenceSourceRecord):
                exp = _ensure_utc(cand.expires_at)
                is_exp = (exp is not None and exp <= now) or cand.access_rights in ("EXPIRED", "REVOKED") or cand.status in ("EXPIRED", "REVOKED")
                eff_access = "EXPIRED" if (is_exp and cand.access_rights not in ("EXPIRED", "REVOKED")) else cand.access_rights
                eff_status = "EXPIRED" if (is_exp and cand.status not in ("EXPIRED", "REVOKED")) else cand.status
                normalized_sources.append(
                    {
                        "source_key": cand.source_key,
                        "standard_name": cand.standard_name,
                        "latest_edition": cand.edition,
                        "amendment": cand.amendment,
                        "jurisdiction": cand.jurisdiction,
                        "effective_date": cand.effective_date,
                        "local_adoption_status": cand.local_adoption_status,
                        "access_rights": eff_access,
                        "status": eff_status,
                        "offline_fallback": False,
                        "source_sha256": cand.content_sha256,
                        "unresolved_question": None,
                        "metadata": cand.payload_json or {},
                        "source_url": cand.source_url,
                        "publisher": cand.publisher,
                    }
                )
            else:
                c_obj = cand if isinstance(cand, StandardCandidateInput) else StandardCandidateInput.model_validate(cand)
                reg = REGISTERED_CODES.get(c_obj.source_key)
                normalized_sources.append(
                    {
                        "source_key": c_obj.source_key,
                        "standard_name": c_obj.standard_name or (reg.standard if reg else c_obj.source_key),
                        "latest_edition": c_obj.latest_edition,
                        "amendment": c_obj.amendment,
                        "jurisdiction": c_obj.jurisdiction or (reg.jurisdiction if reg else project_jur),
                        "effective_date": c_obj.effective_date,
                        "local_adoption_status": c_obj.local_adoption_status or "ADOPTED",
                        "access_rights": c_obj.access_rights or "PUBLIC_OPEN",
                        "status": c_obj.status or "ACTIVE",
                        "offline_fallback": bool(c_obj.offline_fallback),
                        "source_sha256": c_obj.source_sha256,
                        "unresolved_question": c_obj.unresolved_question,
                        "affected_checks": list(c_obj.affected_checks),
                        "unsupported_amendment": c_obj.unsupported_amendment,
                        "in_scope": c_obj.in_scope,
                        "metadata": {},
                    }
                )
    else:
        target_keys = list(code_ids or pinned_basis.keys() or sorted(in_scope_matrix_codes))
        for cid in target_keys:
            res = lookup_standard(
                db,
                StandardLookupQuery(code_id=cid),
                offline_only=offline_only,
                now_utc=now,
            )
            normalized_sources.append(
                {
                    "source_key": res.source_key,
                    "standard_name": res.standard_name,
                    "latest_edition": res.edition,
                    "amendment": res.amendment,
                    "jurisdiction": res.jurisdiction,
                    "effective_date": res.effective_date,
                    "local_adoption_status": res.local_adoption_status,
                    "access_rights": res.access_rights,
                    "status": res.status,
                    "offline_fallback": res.offline_fallback,
                    "source_sha256": res.content_sha256,
                    "unresolved_question": res.unresolved_question,
                    "metadata": res.metadata,
                    "source_url": res.source_url,
                    "publisher": res.publisher,
                }
            )

    items: list[StandardsImpactItemContract] = []
    blocked_clauses: list[str] = []
    advisory_notices: list[str] = []
    unresolved_questions: list[str] = []
    draft_checks: list[dict[str, Any]] = []
    draft_changed_elements: list[str] = []
    evidence_collector = EvidenceCollector(project_id)

    for src in normalized_sources:
        source_key = str(src["source_key"])
        reg: CodeCoverageRecord | None = REGISTERED_CODES.get(source_key)
        pin = pinned_basis.get(source_key)
        pinned_edition = pin.get("edition") if pin else None
        pinned_amendments = {_norm_str(a) for a in (pin.get("amendments") or []) if _norm_str(a)} if pin else set()

        standard_name = str(src.get("standard_name") or (reg.standard if reg else source_key))
        latest_edition = src.get("latest_edition")
        amendment = str(src.get("amendment") or "")
        src_jur = _norm_jur(src.get("jurisdiction") or (reg.jurisdiction if reg else project_jur))
        local_adoption: LocalAdoptionStatus = src.get("local_adoption_status") or "UNKNOWN"  # type: ignore[assignment]
        access_rights: StandardsAccessRights = src.get("access_rights") or "UNAVAILABLE"  # type: ignore[assignment]
        rec_status = str(src.get("status") or "ACTIVE")
        offline_fallback = bool(src.get("offline_fallback", False))
        source_sha = src.get("source_sha256")
        if source_sha is not None and not re.fullmatch(r"[0-9a-f]{64}", str(source_sha).strip().lower()):
            source_sha = None
        elif source_sha is not None:
            source_sha = str(source_sha).strip().lower()

        affected_ids = _matching_elements_for_code(doc, source_key, standard_name)
        explicit_in_scope = src.get("in_scope")

        impact_status: StandardsImpactStatus
        unresolved_q: str | None = src.get("unresolved_question")

        # Case 5: Access expired or source unavailable (checked first so stale/missing sources fail closed)
        if access_rights in ("EXPIRED", "REVOKED") or rec_status in ("EXPIRED", "REVOKED"):
            impact_status = "ACCESS_EXPIRED"
            if not unresolved_q:
                unresolved_q = (
                    f"Access to '{standard_name}' ({latest_edition or 'cached'}) has expired or been revoked; "
                    "cached reference retained, renew access before release."
                )
        elif access_rights == "UNAVAILABLE" or rec_status == "UNAVAILABLE" or not latest_edition:
            impact_status = "SOURCE_UNAVAILABLE"
            if not unresolved_q:
                unresolved_q = (
                    f"Official source for '{standard_name}' is unavailable; retained cached provenance only."
                )

        # Case 7: Out-of-scope standard (non-blocking notice; independent discipline work continues)
        elif explicit_in_scope is False or (
            explicit_in_scope is None
            and source_key not in pinned_basis
            and source_key not in in_scope_matrix_codes
            and not affected_ids
        ):
            impact_status = "OUT_OF_SCOPE"
            advisory_notices.append(
                f"Standard '{standard_name}' ({src_jur}) is outside the active discipline/project scope; independent work continues."
            )

        # Case 2: Published but inapplicable / not locally adopted / future effective date
        elif local_adoption in ("NOT_ADOPTED", "PENDING", "INAPPLICABLE") or (
            src.get("effective_date") and str(src["effective_date"])[:10] > today_iso
        ):
            impact_status = "NOT_ADOPTED_OR_INAPPLICABLE"
            advisory_notices.append(
                f"Advisory: '{standard_name}' ({latest_edition}) is '{local_adoption}'"
                + (f" (effective {src['effective_date']})" if src.get("effective_date") else "")
                + "; no model draft mutation applied."
            )
            if local_adoption in ("PENDING", "TRANSITION") and not unresolved_q:
                unresolved_q = (
                    f"'{standard_name}' ({latest_edition}) is pending local adoption; confirm whether to retain pinned edition '{pinned_edition or 'current'}'."
                )

        else:
            # Check edition/amendment delta vs pinned basis
            edition_matches = pinned_edition is not None and _norm_str(pinned_edition) == _norm_str(latest_edition)
            amendment_norm = _norm_str(amendment)
            amendment_matches = (not amendment_norm) or (amendment_norm in pinned_amendments)
            solver_superseded = bool(
                saved_solver_version
                and current_solver_version
                and _norm_str(saved_solver_version) != _norm_str(current_solver_version)
            )

            # Determine whether REGISTERED_CODES supports the new edition/amendment
            reg_amendments = {_norm_str(a) for a in (reg.amendments if reg else [])}
            requested_checks = list(src.get("affected_checks") or [])
            if reg is not None:
                checks_to_verify = requested_checks or list(reg.check_coverage.keys())
                has_unsupported_check = any(
                    reg.check_coverage.get(chk, "UNSUPPORTED") in ("UNSUPPORTED", "PARTIAL")
                    for chk in checks_to_verify
                )
                edition_implemented = _norm_str(latest_edition) == _norm_str(reg.edition)
                amendment_implemented = (not amendment_norm) or (amendment_norm in reg_amendments)
            else:
                has_unsupported_check = True
                edition_implemented = False
                amendment_implemented = False

            is_unsupported = bool(
                src.get("unsupported_amendment")
                or reg is None
                or has_unsupported_check
                or not edition_implemented
                or not amendment_implemented
            )

            if edition_matches and amendment_matches:
                # Case 6: Solver superseded even when standard edition is unchanged
                if solver_superseded:
                    impact_status = "SOLVER_SUPERSEDED"
                    unresolved_q = (
                        f"Checks for '{standard_name}' were run under older solver '{saved_solver_version}' "
                        f"(current: '{current_solver_version}'); stage draft re-verification."
                    )
                    draft_checks.append(
                        {
                            "check_id": f"reverify-{source_key}",
                            "discipline": next(iter(project_studios), "structural"),
                            "code_clause": f"{standard_name} ({latest_edition})",
                            "status": "PENDING",
                            "source": "CODE_TABLE",
                            "tolerance": "standard",
                            "verifier_version": current_solver_version,
                            "amendment": amendment or "base",
                        }
                    )
                    draft_changed_elements.extend(affected_ids)
                else:
                    # Case 1: Unchanged edition
                    impact_status = "UNCHANGED"
            else:
                # Applicable change detected (edition or amendment differs)
                if is_unsupported:
                    # Case 4: Applicable change with unsupported amendment / clause
                    impact_status = "APPLICABLE_UNSUPPORTED"
                    clause_label = f"{standard_name} {latest_edition or ''} {amendment}".strip()
                    blocked_clauses.append(clause_label)
                    unresolved_q = (
                        f"Compliance claim blocked for '{clause_label}': deterministic solver coverage is UNSUPPORTED "
                        "for this edition/amendment."
                    )
                    draft_checks.append(
                        {
                            "check_id": f"unsupported-{source_key}",
                            "discipline": next(iter(project_studios), "structural"),
                            "code_clause": clause_label[:160],
                            "status": "UNSUPPORTED",
                            "source": "CODE_TABLE",
                            "tolerance": "blocked",
                            "verifier_version": current_solver_version,
                            "amendment": amendment or "unimplemented",
                        }
                    )
                else:
                    # Case 3 (or Case 6 if solver also superseded and edition supported):
                    impact_status = "APPLICABLE_SUPPORTED"
                    draft_checks.append(
                        {
                            "check_id": f"std-update-{source_key}",
                            "discipline": next(iter(project_studios), "structural"),
                            "code_clause": f"{standard_name} ({latest_edition}) {amendment}".strip()[:160],
                            "status": "PENDING",
                            "source": "CODE_TABLE",
                            "tolerance": "standard",
                            "verifier_version": current_solver_version,
                            "amendment": amendment or "base",
                        }
                    )
                    draft_changed_elements.extend(affected_ids)
                    if solver_superseded:
                        advisory_notices.append(
                            f"Solver upgraded from '{saved_solver_version}' to '{current_solver_version}' alongside '{standard_name}' update."
                        )

        if unresolved_q:
            unresolved_questions.append(unresolved_q)

        item = StandardsImpactItemContract(
            source_key=source_key,
            standard_name=standard_name,
            pinned_edition=pinned_edition,
            latest_edition=latest_edition,
            amendment=amendment,
            jurisdiction=src_jur,
            impact_status=impact_status,
            local_adoption_status=local_adoption,
            access_rights=access_rights,
            offline_fallback=offline_fallback,
            signoff_transferred=False,
            affected_element_ids=affected_ids,
            unresolved_question=unresolved_q,
            source_sha256=source_sha,
        )
        items.append(item)

        if record_evidence and impact_status != "OUT_OF_SCOPE":
            eid = evidence_collector.add_standard_evidence(
                record_kind="AMENDMENT" if amendment else "STANDARD",
                source_key=source_key,
                standard_name=standard_name,
                edition=latest_edition or pinned_edition or "unknown",
                amendment=amendment,
                jurisdiction=src_jur,
                publisher=str(src.get("publisher") or src_jur),
                source_url=src.get("source_url"),
                content_sha256=source_sha,
                access_rights=access_rights,
                local_adoption_status=local_adoption,
                effective_date=src.get("effective_date"),
                payload={"impact_status": impact_status},
            )
            evidence_collector.records[eid]["impact_status"] = impact_status

    evidence_ids: list[str] = []
    if record_evidence and evidence_collector.records and db.get(Project, project_id) is not None:
        evidence_collector.persist(db)
        evidence_ids = list(evidence_collector.records.keys())
        db.flush()

    should_stage = stage_draft and any(
        i.impact_status in ("APPLICABLE_SUPPORTED", "SOLVER_SUPERSEDED") for i in items
    )
    staged_draft: dict[str, Any] | None = None
    staged_draft_id: str | None = None

    if should_stage:
        eff_actor_id = actor_id
        if eff_actor_id is None:
            proj = db.get(Project, project_id)
            if proj is not None:
                eff_actor_id = int(proj.user_id)
        if eff_actor_id is not None:
            eff_studio = studio_id
            eff_target_scope = "project_head"
            if eff_studio:
                wm = (
                    db.query(StudioWorkingModel)
                    .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == eff_studio)
                    .first()
                )
                if wm is not None:
                    eff_target_scope = "working_branch"
            actionable = [
                f"{i.standard_name} ({i.pinned_edition or 'unpinned'} -> {i.latest_edition or 'latest'}) [{i.impact_status}]"
                for i in items
                if i.impact_status in ("APPLICABLE_SUPPORTED", "SOLVER_SUPERSEDED")
            ]
            summary = (
                "Standards / solver re-verification staged for: "
                + "; ".join(actionable[:5])
                + ". Existing PE/SE sign-off does not transfer."
            )
            staged_draft = AssistantDraftService().stage_tool_draft(
                db,
                user_id=eff_actor_id,
                project_id=project_id,
                tool_name="standards_impact_reverification",
                arguments={
                    "target": "working_model" if eff_target_scope == "working_branch" else "project_head",
                    "standards": [i.source_key for i in items if i.impact_status in ("APPLICABLE_SUPPORTED", "SOLVER_SUPERSEDED")],
                    "current_solver_version": current_solver_version,
                },
                target_scope=eff_target_scope,
                studio_id=eff_studio,
                owner_summary=summary[:4000],
                readiness_state="DETAILED" if not blocked_clauses and not unresolved_questions else "PRELIMINARY",
                changed_3d_count=len(set(draft_changed_elements)),
                checks=draft_checks,
                staged_payload_extra={
                    "touched_ids": sorted(set(draft_changed_elements)),
                    "standards_impacts": [i.model_dump(mode="json", by_alias=True) for i in items],
                    "signoff_transferred": False,
                    "prior_signoff_invalidated": prior_signoff,
                },
            )
            staged_draft_id = str(staged_draft.get("draftId") or "")

    prior_signoff_invalidated = bool(
        prior_signoff
        and any(
            i.impact_status in ("APPLICABLE_SUPPORTED", "APPLICABLE_UNSUPPORTED", "SOLVER_SUPERSEDED")
            for i in items
        )
    )

    if emit_events and any(i.impact_status != "UNCHANGED" for i in items):
        eff_actor = actor_id
        if eff_actor is None:
            proj = db.get(Project, project_id)
            eff_actor = int(proj.user_id) if proj is not None else None
        if eff_actor is not None:
            _emit_standards_event(
                db,
                project_id=project_id,
                actor_id=eff_actor,
                revision_id=rev.id if rev is not None else None,
                items=items,
                staged_draft_id=staged_draft_id,
            )
            db.commit()

    return StandardsImpactAssessmentResult(
        project_id=project_id,
        revision_id=rev.id if rev is not None else None,
        jurisdiction=project_jur,
        current_solver_version=current_solver_version,
        saved_solver_version=saved_solver_version,
        items=items,
        signoff_transferred=False,
        prior_signoff_present=prior_signoff,
        prior_signoff_invalidated=prior_signoff_invalidated,
        compliance_claim_blocked=bool(blocked_clauses),
        blocked_clauses=blocked_clauses,
        advisory_notices=advisory_notices,
        unresolved_questions=unresolved_questions,
        staged_draft_id=staged_draft_id,
        staged_draft=staged_draft,
        evidence_ids=evidence_ids,
    )
