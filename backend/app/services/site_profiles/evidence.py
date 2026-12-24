"""Project-scoped provenance-hashed evidence collection and retention."""

from __future__ import annotations

import re
from typing import Any, Literal

import sqlalchemy as sa

from app.domain.stage1 import Evidence
from app.services.assistant.storage import digest, identity, insert, now, table

UNKNOWN_CRS = {"status": "UNKNOWN"}
WGS84 = {"status": "RESOLVED", "definition": "EPSG:4326", "axisOrder": "XY", "unit": "DEGREE", "transformId": None}
UNKNOWN_VERTICAL = {"status": "UNKNOWN"}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
StandardEvidenceKind = Literal["STANDARD", "AMENDMENT", "PRODUCT_NOTICE"]


def vertical_reference(version):
    raw = version.get("vertical_reference_json") if version else None
    if not raw or version.get("vertical_resolution_state") != "RESOLVED" or raw.get("unit") != "METRE":
        return UNKNOWN_VERTICAL
    kind = raw.get("type")
    name = raw.get("datumName") or ("WGS84 ellipsoid" if kind == "ELLIPSOIDAL" else None)
    if kind not in {"ORTHOMETRIC", "ELLIPSOIDAL", "LOCAL_DATUM"} or not name:
        return UNKNOWN_VERTICAL
    return {"status": "RESOLVED", "kind": kind, "identifier": name, "unit": "METRE", "geoidModelVersion": raw.get("geoidModelVersion")}


class EvidenceCollector:
    def __init__(self, project_id):
        self.project_id = project_id
        self.records = {}

    def add(
        self,
        source,
        observation,
        *,
        crs=None,
        vertical=None,
        status="UNVERIFIED",
        accuracy=None,
        dataset_id=None,
        version_id=None,
        supersedes_id=None,
        source_id=None,
        captured_at=None,
        valid_from=None,
        valid_to=None,
    ):
        content = {
            "source": source,
            "observation": observation,
            "crs": crs or WGS84,
            "vertical": vertical or UNKNOWN_VERTICAL,
            "status": status,
            "accuracy": accuracy or {},
            "datasetId": dataset_id,
            "versionId": version_id,
        }
        if supersedes_id is not None:
            content["supersedesId"] = supersedes_id
        content_hash = digest(content)
        eid = identity("evidence", self.project_id, content_hash)
        payload = {
            "id": eid,
            "projectId": str(self.project_id),
            "sourceType": source["kind"],
            "retrievedAt": now(),
            "horizontalCrs": content["crs"],
            "verticalReference": content["vertical"],
            "status": status,
            "accuracy": content["accuracy"],
            "source": source,
            "contentHash": content_hash,
            "datasetId": dataset_id,
            "datasetVersionId": version_id,
        }
        if supersedes_id is not None:
            payload["supersedesId"] = str(supersedes_id)
        if source_id is not None:
            payload["sourceId"] = str(source_id)
        if captured_at is not None:
            payload["capturedAt"] = captured_at
        if valid_from is not None:
            payload["validFrom"] = valid_from
        if valid_to is not None:
            payload["validTo"] = valid_to

        contract = Evidence.model_validate(payload)
        self.records[eid] = {"evidence": contract.model_dump(mode="json", by_alias=True), "observation": observation}
        return eid

    def derived(self, inputs, observation, algorithm="site-derivation", parameters=None):
        return self.add(
            {
                "kind": "DERIVED",
                "inputEvidenceIds": inputs,
                "algorithmId": algorithm,
                "algorithmVersion": "1",
                "parametersHash": digest(parameters or {}),
                "outputArtifactId": None,
            },
            observation,
        )

    def add_standard_evidence(
        self,
        *,
        record_kind: StandardEvidenceKind = "STANDARD",
        source_key: str,
        standard_name: str,
        edition: str,
        amendment: str = "",
        jurisdiction: str = "INTL",
        publisher: str = "",
        source_url: str | None = None,
        content_sha256: str | None = None,
        access_rights: str = "PUBLIC_OPEN",
        local_adoption_status: str = "ADOPTED",
        effective_date: str | None = None,
        valid_from: str | None = None,
        valid_to: str | None = None,
        supersedes_id: str | None = None,
        source_record_id: str | None = None,
        actor_id: str | None = None,
        status: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> str:
        """Record provenance-hashed standard, amendment, or product-notice evidence.

        When ``supersedes_id`` is provided, the new immutable evidence record links
        to the prior record while retaining the original superseded row in ``site_evidence``.
        """
        norm_sha = (content_sha256 or "").strip().lower()
        observation: dict[str, Any] = {
            "recordKind": record_kind,
            "sourceKey": source_key,
            "standardName": standard_name,
            "edition": edition,
            "amendment": amendment,
            "jurisdiction": jurisdiction,
            "publisher": publisher,
            "sourceUrl": source_url,
            "accessRights": access_rights,
            "localAdoptionStatus": local_adoption_status,
            "effectiveDate": effective_date,
            "payload": payload or {},
        }
        if not _SHA256_RE.fullmatch(norm_sha):
            norm_sha = digest(observation)
        observation["contentSha256"] = norm_sha

        clean_url = (source_url or "").strip()
        if clean_url.startswith(("https://", "http://")) and access_rights != "UNAVAILABLE":
            source: dict[str, Any] = {
                "kind": "PUBLIC_MAP",
                "provider": (publisher or jurisdiction or "Official Standards Publisher")[:128],
                "featureId": f"{source_key}:{edition}"[:128],
                "sourceUrl": clean_url[:2048],
                "license": (access_rights or "PUBLIC_OPEN")[:500],
                "queryExtentHash": norm_sha,
            }
            default_status = (
                "EXPIRED"
                if access_rights in {"EXPIRED", "REVOKED"}
                else (
                    "VERIFIED"
                    if local_adoption_status in {"ADOPTED", "TRANSITION"}
                    and access_rights in {"PUBLIC_OPEN", "LICENSED_ACTIVE"}
                    else "UNVERIFIED"
                )
            )
        elif source_record_id and actor_id is not None:
            source = {
                "kind": "USER_PROVIDED",
                "sourceRecordId": str(source_record_id),
                "actorId": str(actor_id),
            }
            default_status = "EXPIRED" if access_rights in {"EXPIRED", "REVOKED"} else "UNVERIFIED"
        else:
            source = {
                "kind": "UNKNOWN",
                "reason": "UNAVAILABLE",
            }
            default_status = "EXPIRED" if access_rights in {"EXPIRED", "REVOKED"} else "FAILED"

        resolved_status = status or default_status
        if source["kind"] == "UNKNOWN" and resolved_status == "VERIFIED":
            resolved_status = "UNVERIFIED"

        return self.add(
            source,
            observation,
            status=resolved_status,
            supersedes_id=supersedes_id,
            source_id=source_record_id or source_key,
            valid_from=valid_from,
            valid_to=valid_to,
        )

    def persist(self, db):
        t = table("site_evidence")
        # Persist base records before any superseding records that reference them.
        ordered = sorted(
            self.records.items(),
            key=lambda kv: 1 if kv[1]["evidence"].get("supersedesId") else 0,
        )
        for eid, payload in ordered:
            if not db.execute(t.select().where(t.c.id == eid)).first():
                e = payload["evidence"]
                insert(
                    db,
                    "site_evidence",
                    id=eid,
                    project_id=self.project_id,
                    source_type=e["sourceType"],
                    content_hash=e["contentHash"],
                    supersedes_id=e.get("supersedesId"),
                    payload=payload,
                )


def list_project_evidence(
    db,
    project_id: int,
    *,
    record_kind: StandardEvidenceKind | None = None,
    include_superseded: bool = True,
) -> list[dict[str, Any]]:
    """Return retained project evidence rows, preserving superseded records."""
    t = table("site_evidence")
    rows = [
        dict(r)
        for r in db.execute(
            sa.select(t).where(t.c.project_id == project_id).order_by(t.c.created_at.asc(), t.c.id.asc())
        ).mappings()
    ]
    superseded_ids = {
        str(r["supersedes_id"])
        for r in rows
        if r.get("supersedes_id")
    }
    out: list[dict[str, Any]] = []
    for row in rows:
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        obs = payload.get("observation") if isinstance(payload.get("observation"), dict) else {}
        if record_kind is not None and obs.get("recordKind") != record_kind:
            continue
        is_superseded = str(row["id"]) in superseded_ids
        if not include_superseded and is_superseded:
            continue
        out.append(
            {
                "id": row["id"],
                "projectId": row["project_id"],
                "sourceType": row["source_type"],
                "contentHash": row["content_hash"],
                "supersedesId": row.get("supersedes_id"),
                "superseded": is_superseded,
                "evidence": payload.get("evidence"),
                "observation": obs,
            }
        )
    return out


def unknown(fid, reason="NOT_COLLECTED", evidence=(), missing=()):
    return {
        "id": fid,
        "sourceKind": "UNKNOWN",
        "value": None,
        "reason": reason,
        "evidenceIds": list(evidence),
        "missingInformationIds": list(missing),
    }


def known(fid, value, evidence, source="DERIVED", use="CONCEPT"):
    return {
        "id": fid,
        "sourceKind": source,
        "value": value,
        "evidenceIds": list(evidence),
        "use": use,
        "verification": "UNVERIFIED",
    }
