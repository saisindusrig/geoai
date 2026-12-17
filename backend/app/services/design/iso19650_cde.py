"""ISO 19650-1 / ISO 19650-2 Common Data Environment (CDE) governance service."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import re
from typing import Any

CDE_VALID_STATES: tuple[str, ...] = ("WIP", "Shared", "Submitted", "Published", "Archived")

CDE_SUITABILITY_CODES: dict[str, str] = {
    "WIP": "S0",
    "Shared": "S1",
    "Submitted": "S4",
    "Published": "A1",
    "Archived": "CR",
}

CDE_SUITABILITY_DEFINITIONS: dict[str, dict[str, str]] = {
    "S0": {
        "title": "Initial status (WIP)",
        "purpose": "work_in_progress",
        "allowed_states": "WIP",
        "description": "Work in progress within task team originators only.",
    },
    "S1": {
        "title": "Suitable for coordination",
        "purpose": "coordination",
        "allowed_states": "Shared",
        "description": "Suitable for multi-discipline spatial and technical coordination ONLY (distinct from S2 information).",
    },
    "S2": {
        "title": "Suitable for information",
        "purpose": "information",
        "allowed_states": "Shared",
        "description": "Suitable for reference and background information ONLY (distinct from S1 coordination).",
    },
    "S3": {
        "title": "Suitable for review and comment",
        "purpose": "review_and_comment",
        "allowed_states": "Shared",
        "description": "Issued for formal review and comment; open comments block S4/Published unless closed or exception-backed.",
    },
    "S4": {
        "title": "Suitable for stage approval",
        "purpose": "stage_approval",
        "allowed_states": "Shared,Submitted",
        "description": "Submitted for client/lead appointed party stage approval after S3 comment resolution.",
    },
    "S5": {
        "title": "Suitable for manufacture",
        "purpose": "manufacture_or_construction",
        "allowed_states": "Shared,Submitted",
        "description": "Suitable for fabrication, manufacture, or off-site prefabrication check.",
    },
    "CR": {
        "title": "As-constructed / Record information",
        "purpose": "record",
        "allowed_states": "Archived",
        "description": "Record and as-constructed archive container state.",
    },
}

_DEPRECATED_BS1192_RE = re.compile(r"^B\d*$", re.IGNORECASE)
_VALID_SUITABILITY_RE = re.compile(r"^(?:S[0-5]|A[1-9]\d*|CR)$")
_CONTAINER_FIELD_RE = re.compile(r"^[A-Za-z0-9_]{1,24}$")
_BAKED_REVISION_TOKEN_RE = re.compile(r"^(?:P\d+(?:\.\d+)?|C\d+|S[0-5]|A\d+|B\d+|CR)$", re.IGNORECASE)

_CLOSED_COMMENT_STATUSES = {"closed", "resolved", "accepted", "superseded"}

DEFAULT_ISO12006_2_CLASSIFICATION: dict[str, str] = {
    "system": "ISO 12006-2 / Uniclass 2015",
    "table": "EF",
    "code": "EF_20",
    "title": "Structural elements",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_suitability_code(
    code: str,
    *,
    target_state: str | None = None,
    intended_purpose: str | None = None,
) -> dict[str, str]:
    """Validate ISO 19650 suitability code, enforcing S1/S2 distinction and rejecting BS 1192 B1-Bn."""
    norm = str(code or "").strip().upper()
    if not norm:
        raise ValueError("ISO 19650 suitability code must be non-empty.")
    if _DEPRECATED_BS1192_RE.match(norm):
        raise ValueError(
            f"Deprecated BS 1192 suitability code {norm!r} is prohibited under ISO 19650-2; "
            "use S0-S5, A1-An, or CR."
        )
    if not _VALID_SUITABILITY_RE.match(norm):
        raise ValueError(
            f"Unsupported ISO 19650 suitability code {norm!r}; expected S0-S5, A1-An, or CR."
        )

    if norm.startswith("A"):
        defn = {
            "title": f"Accepted / Authorised ({norm})",
            "purpose": "authorised_published",
            "allowed_states": "Published",
            "description": "Authorised and accepted information container for stage/construction issue.",
        }
    else:
        defn = CDE_SUITABILITY_DEFINITIONS[norm]

    if intended_purpose:
        purpose_norm = intended_purpose.strip().lower()
        if norm == "S1" and purpose_norm in {"information", "reference", "non_coordination"}:
            raise ValueError(
                "S1 is strictly reserved for coordination; use S2 for reference/information-only containers."
            )
        if norm == "S2" and purpose_norm in {"coordination", "clash_coordination", "spatial_coordination"}:
            raise ValueError(
                "S2 is strictly reserved for information-only issue; use S1 for multi-discipline coordination."
            )

    if target_state is not None:
        if target_state not in CDE_VALID_STATES:
            raise ValueError(f"Unsupported ISO 19650 CDE state: {target_state!r}; expected one of {CDE_VALID_STATES}")
        allowed_states = [s.strip() for s in defn["allowed_states"].split(",")]
        if target_state not in allowed_states:
            raise ValueError(
                f"Suitability code {norm!r} is incompatible with CDE state {target_state!r}; "
                f"expected one of {allowed_states}."
            )

    return {"code": norm, **defn}


def validate_container_id(container_id: str) -> dict[str, str]:
    """Validate 7-field ISO 19650 container ID (project-originator-volume-level-type-role-number).

    Revision and status codes (P01.01, P01, C01, S1, A1, etc.) must NEVER be baked into
    the immutable base container ID.
    """
    raw = str(container_id or "").strip()
    if not raw:
        raise ValueError("ISO 19650 container_id must be a non-empty 7-field identifier.")
    if "." in raw:
        raise ValueError(
            f"Container ID {raw!r} must not embed dotted revision tokens such as P01.01; "
            "store revisions strictly as metadata."
        )
    parts = raw.split("-")
    if len(parts) != 7:
        raise ValueError(
            f"ISO 19650 container ID {raw!r} must contain exactly 7 hyphen-delimited fields "
            "(project-originator-volume-level-type-role-number)."
        )
    field_names = ("project", "originator", "volume", "level", "type", "role", "number")
    for fname, val in zip(field_names, parts):
        if not _CONTAINER_FIELD_RE.match(val):
            raise ValueError(f"Invalid ISO 19650 container ID field {fname}={val!r} in {raw!r}.")
        if fname == "number" and _BAKED_REVISION_TOKEN_RE.match(val):
            raise ValueError(
                f"Revision/status token {val!r} must not be baked into container ID {raw!r}; "
                "store P01.01/P01/C01 in metadata only."
            )
    return {"container_id": raw, **dict(zip(field_names, parts))}


def format_export_container_filename(
    base_container_id: str,
    *,
    suitability_code: str,
    revision_code: str = "P01.01",
    extension: str = "ifc",
) -> str:
    """Format an export filename with suitability and revision metadata without mutating base container ID."""
    parsed = validate_container_id(base_container_id)
    suit = validate_suitability_code(suitability_code)["code"]
    rev = str(revision_code or "P01.01").strip().upper()
    if not rev:
        raise ValueError("revision_code must be non-empty.")
    ext = str(extension or "ifc").lstrip(".").lower()
    return f"{parsed['container_id']}-{suit}-{rev}.{ext}"


def _extract_meta(doc_or_meta: dict[str, Any]) -> dict[str, Any]:
    if isinstance(doc_or_meta.get("metadata"), dict):
        return doc_or_meta["metadata"]
    return doc_or_meta


def _validate_exception_record(comment: dict[str, Any]) -> bool:
    exc = comment.get("exception") if isinstance(comment.get("exception"), dict) else comment
    name = str(exc.get("name") or exc.get("title") or exc.get("exception_id") or "").strip()
    owner = str(exc.get("owner") or exc.get("action_owner") or exc.get("approved_by") or "").strip()
    date_val = str(exc.get("date") or exc.get("approved_date") or exc.get("target_date") or "").strip()
    return bool(name and owner and date_val)


def _evaluate_open_comments(
    doc_or_meta: dict[str, Any],
    meta: dict[str, Any],
    open_comments: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_comments: list[dict[str, Any]] = []
    for source in (open_comments, meta.get("cde_comments"), doc_or_meta.get("comments")):
        if isinstance(source, list):
            for item in source:
                if isinstance(item, dict):
                    raw_comments.append(item)

    blocking: list[dict[str, Any]] = []
    waived: list[dict[str, Any]] = []
    for idx, c in enumerate(raw_comments):
        status = str(c.get("status") or "open").strip().lower()
        if status in _CLOSED_COMMENT_STATUSES:
            continue
        cid = str(c.get("id") or c.get("comment_id") or f"COMMENT-{idx + 1}")
        if _validate_exception_record(c):
            waived.append({**c, "comment_id": cid})
        else:
            blocking.append({**c, "comment_id": cid})
    return blocking, waived


def _normalize_iso12006_2(meta: dict[str, Any], iso12006_2: dict[str, Any] | None) -> dict[str, str]:
    raw = iso12006_2 if isinstance(iso12006_2, dict) else meta.get("iso12006_2")
    if not isinstance(raw, dict):
        raw = DEFAULT_ISO12006_2_CLASSIFICATION
    return {
        "system": str(raw.get("system") or DEFAULT_ISO12006_2_CLASSIFICATION["system"]).strip(),
        "table": str(raw.get("table") or DEFAULT_ISO12006_2_CLASSIFICATION["table"]).strip(),
        "code": str(raw.get("code") or DEFAULT_ISO12006_2_CLASSIFICATION["code"]).strip(),
        "title": str(raw.get("title") or DEFAULT_ISO12006_2_CLASSIFICATION["title"]).strip(),
    }


def evaluate_cde_transition(
    doc_or_meta: dict[str, Any],
    target_state: str,
    *,
    suitability_code: str | None = None,
    open_comments: list[dict[str, Any]] | None = None,
    actor: str = "system",
    container_id: str | None = None,
    revision_code: str | None = None,
    national_annex: str | None = None,
    intended_purpose: str | None = None,
    iso12006_2: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate whether a CDE state transition satisfies ISO 19650-2 rules without mutating input."""
    if target_state not in CDE_VALID_STATES:
        raise ValueError(f"Unsupported ISO 19650 CDE state: {target_state!r}; expected one of {CDE_VALID_STATES}")

    meta = _extract_meta(doc_or_meta)
    current_state = str(meta.get("cde_state") or "WIP")
    eff_suit = suitability_code or CDE_SUITABILITY_CODES[target_state]
    suit_info = validate_suitability_code(
        eff_suit,
        target_state=target_state,
        intended_purpose=intended_purpose,
    )

    blocked_reasons: list[str] = []

    existing_container_id = meta.get("cde_container_id")
    eff_container_id = container_id or existing_container_id
    if existing_container_id and container_id and str(container_id).strip() != str(existing_container_id).strip():
        blocked_reasons.append(
            f"Base container ID {existing_container_id!r} is immutable and cannot be changed to {container_id!r}."
        )
    if eff_container_id:
        try:
            validate_container_id(str(eff_container_id))
        except ValueError as exc:
            blocked_reasons.append(str(exc))

    existing_annex = meta.get("cde_national_annex")
    annex_locked = bool(meta.get("cde_national_annex_locked", False))
    eff_annex = str(national_annex or existing_annex or "UK").strip().upper()
    if annex_locked and existing_annex and national_annex and eff_annex != str(existing_annex).strip().upper():
        blocked_reasons.append(
            f"National Annex is locked to {existing_annex!r}; cannot switch mid-project to {eff_annex!r}."
        )

    blocking_comments, waived_comments = _evaluate_open_comments(doc_or_meta, meta, open_comments)
    prev_suit = str(meta.get("cde_suitability") or "")
    s3_gate_applies = (
        target_state in ("Submitted", "Published")
        or suit_info["code"] in ("S4", "S5")
        or suit_info["code"].startswith("A")
    )
    if s3_gate_applies and blocking_comments:
        ids = ", ".join(c["comment_id"] for c in blocking_comments[:5])
        blocked_reasons.append(
            f"S3 review gate blocks promotion to {target_state}/{suit_info['code']}: "
            f"{len(blocking_comments)} open comment(s) ({ids}) lack closure or a named, owned, dated exception record."
        )

    if revision_code is not None:
        rev = str(revision_code).strip().upper()
    elif target_state in ("Published", "Archived"):
        prev_rev = str(meta.get("cde_revision") or "C01").strip().upper()
        rev = prev_rev if prev_rev.startswith("C") else "C01"
    elif target_state in ("Shared", "Submitted"):
        prev_rev = str(meta.get("cde_revision") or "P01").strip().upper()
        rev = prev_rev if prev_rev.startswith("P") and "." not in prev_rev else "P01"
    else:
        rev = str(meta.get("cde_revision") or "P01.01").strip().upper()

    norm_iso = _normalize_iso12006_2(meta, iso12006_2)
    allowed = len(blocked_reasons) == 0

    audit_entry = {
        "timestamp": _utc_now_iso(),
        "actor": actor or "system",
        "from_state": current_state,
        "to_state": target_state,
        "from_suitability": prev_suit or CDE_SUITABILITY_CODES.get(current_state, "S0"),
        "to_suitability": suit_info["code"],
        "revision_code": rev,
        "allowed": allowed,
        "blocked_reasons": list(blocked_reasons),
        "waived_comment_ids": [c["comment_id"] for c in waived_comments],
    }

    return {
        "allowed": allowed,
        "current_state": current_state,
        "target_state": target_state,
        "suitability_code": suit_info["code"],
        "suitability_title": suit_info["title"],
        "suitability_purpose": suit_info["purpose"],
        "suitability_description": suit_info["description"],
        "s1_vs_s2_note": (
            "S1 is exclusively for coordination; S2 is exclusively for information."
            if suit_info["code"] in ("S1", "S2")
            else ""
        ),
        "container_id": str(eff_container_id) if eff_container_id else None,
        "revision_code": rev,
        "national_annex": eff_annex,
        "national_annex_locked": True,
        "iso12006_2": norm_iso,
        "open_comment_count": len(blocking_comments),
        "waived_comment_count": len(waived_comments),
        "blocked_reasons": blocked_reasons,
        "audit_entry": audit_entry,
    }


def transition_cde_state(
    document: dict[str, Any],
    target_state: str,
    *,
    suitability_code: str | None = None,
    open_comments: list[dict[str, Any]] | None = None,
    actor: str = "system",
    container_id: str | None = None,
    revision_code: str | None = None,
    national_annex: str | None = None,
    intended_purpose: str | None = None,
    iso12006_2: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply an ISO 19650 CDE transition to a document copy, enforcing all gates and append-only audit."""
    evaluation = evaluate_cde_transition(
        document,
        target_state,
        suitability_code=suitability_code,
        open_comments=open_comments,
        actor=actor,
        container_id=container_id,
        revision_code=revision_code,
        national_annex=national_annex,
        intended_purpose=intended_purpose,
        iso12006_2=iso12006_2,
    )
    if not evaluation["allowed"]:
        raise ValueError("; ".join(evaluation["blocked_reasons"]))

    updated = deepcopy(document)
    meta = updated.setdefault("metadata", {})
    meta["cde_state"] = evaluation["target_state"]
    meta["cde_suitability"] = evaluation["suitability_code"]
    meta["cde_suitability_purpose"] = evaluation["suitability_purpose"]
    meta["cde_locked"] = evaluation["target_state"] in ("Published", "Archived")
    meta["cde_revision"] = evaluation["revision_code"]
    meta["cde_national_annex"] = evaluation["national_annex"]
    meta["cde_national_annex_locked"] = True
    meta["iso12006_2"] = evaluation["iso12006_2"]
    if evaluation["container_id"]:
        meta["cde_container_id"] = evaluation["container_id"]
    if actor:
        meta["cde_reviewer"] = actor

    prior_trail = list(meta.get("cde_audit_trail") or [])
    prior_trail.append(evaluation["audit_entry"])
    meta["cde_audit_trail"] = prior_trail
    return updated
