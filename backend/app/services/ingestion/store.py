"""Durable SQLite + bounded local disk store for ingested assistant attachments."""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
from app.services.governance.models import DesignReadinessLiteral

MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024  # 25 MB per file
MAX_TOTAL_CACHE_BYTES = 500 * 1024 * 1024  # 500 MB total disk cache cap
DEFAULT_TTL_SECONDS = 7 * 24 * 3600  # 7 days

DetectedFormatLiteral = Literal[
    "png",
    "jpeg",
    "webp",
    "pdf_vector",
    "pdf_scanned",
    "dxf",
    "dwg",
    "ifc",
    "step",
    "glb",
    "gltf",
    "obj",
    "stl",
    "geojson",
    "json",
    "csv",
    "txt",
    "unknown",
]

ConfidenceLevelLiteral = Literal[
    "MEASURED_HIGH_CONF",
    "ESTIMATED_LOW_CONF",
    "MISSING_ASSUMED",
]

ProvenanceTagLiteral = Literal[
    "IMAGE_ESTIMATED",
    "CAD_PARSED",
    "IFC_PARSED",
    "GEOMETRY_REFERENCE_ONLY",
    "USER",
]


class AttachmentRejectedError(ValueError):
    """Raised when an attachment fails firewall, size, or format validation."""

    def __init__(self, message: str, *, code: str = "ATTACHMENT_REJECTED", status_code: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class AttachmentNotFoundError(LookupError):
    """Raised when an attachment ID does not exist or has expired."""


class AttachmentAccessError(PermissionError):
    """Raised when a user attempts cross-owner or cross-project attachment access (IDOR)."""


def _validate_finite_nested(value: Any, path: str = "value") -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must be finite (NaN/Inf are forbidden).")
        return value
    if isinstance(value, dict):
        for k, v in value.items():
            _validate_finite_nested(v, f"{path}.{k}")
        return value
    if isinstance(value, (list, tuple, set)):
        for idx, item in enumerate(value):
            _validate_finite_nested(item, f"{path}[{idx}]")
        return value
    if not isinstance(value, (int, bool, str, type(None))):
        try:
            fval = float(value)
        except (TypeError, ValueError):
            return value
        if not math.isfinite(fval):
            raise ValueError(f"{path} must be finite (NaN/Inf are forbidden).")
    return value


class IngestedAttachmentSummary(BaseModel):
    """Strict provenance-tracked summary for any ingested user attachment."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    attachment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    filename: str = Field(min_length=1, max_length=255)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    byte_size: int = Field(ge=0, le=MAX_ATTACHMENT_BYTES)
    detected_format: DetectedFormatLiteral
    quarantined: bool
    quarantine_reason: str | None = None
    preflight_quality: dict[str, Any] = Field(default_factory=dict)
    extracted_facts: dict[str, Any] = Field(default_factory=dict)
    confidence_summary: dict[str, ConfidenceLevelLiteral] = Field(default_factory=dict)
    provenance_tag: ProvenanceTagLiteral
    readiness_cap: DesignReadinessLiteral | None = None
    requires_clarification: bool = False
    clarification_reasons: list[str] = Field(default_factory=list)

    @field_validator("sha256")
    @classmethod
    def _normalize_sha256(cls, value: str) -> str:
        return value.lower()

    @field_validator("preflight_quality", "extracted_facts", mode="after")
    @classmethod
    def _validate_finite_nested_dicts(cls, value: dict[str, Any], info: Any) -> dict[str, Any]:
        return _validate_finite_nested(value, info.field_name or "payload")


_STORE_LOCK = threading.RLock()


def _storage_root() -> Path:
    root = Path(settings.LOCAL_STORAGE_DIR) / "assistant_ingest"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _db_path() -> Path:
    return _storage_root() / "attachments.db"


@contextmanager
def _connect():
    with _STORE_LOCK:
        root = _storage_root()
        db = sqlite3.connect(str(root / "attachments.db"), timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS ingested_attachments (
                    attachment_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    project_id INTEGER,
                    sha256 TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    detected_format TEXT NOT NULL,
                    byte_size INTEGER NOT NULL,
                    storage_relpath TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            cols = {
                str(r["name"])
                for r in db.execute("PRAGMA table_info(ingested_attachments)").fetchall()
            }
            if "pinned" not in cols:
                db.execute(
                    "ALTER TABLE ingested_attachments ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
                )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_ingested_attachments_lru ON ingested_attachments(last_accessed_at)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_ingested_attachments_exp ON ingested_attachments(expires_at)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_ingested_attachments_pinned ON ingested_attachments(pinned)"
            )
            db.execute("BEGIN IMMEDIATE")
            yield db, root
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()


def _unlink_relpath(root: Path, relpath: str) -> None:
    if not relpath:
        return
    try:
        candidate = (root / relpath).resolve()
        root_resolved = root.resolve()
        if candidate.parent == root_resolved and candidate.is_file():
            candidate.unlink(missing_ok=True)
    except OSError:
        pass


def _unlink_attachment_files(root: Path, attachment_id: str, storage_relpath: str, summary_json: str | None = None) -> None:
    _unlink_relpath(root, storage_relpath)
    _unlink_relpath(root, f"{attachment_id}.normalized.png")
    if summary_json:
        try:
            payload = json.loads(summary_json)
            pq = payload.get("preflight_quality") if isinstance(payload, dict) else None
            if isinstance(pq, dict):
                norm_rel = pq.get("normalized_relpath")
                if isinstance(norm_rel, str) and norm_rel:
                    _unlink_relpath(root, norm_rel)
        except Exception:
            pass


def _evict_expired_and_overflow(
    db: sqlite3.Connection,
    root: Path,
    *,
    now: float,
    incoming_bytes: int = 0,
    max_total_bytes: int = MAX_TOTAL_CACHE_BYTES,
) -> int:
    evicted = 0
    expired_rows = db.execute(
        "SELECT attachment_id, storage_relpath, summary_json FROM ingested_attachments WHERE pinned = 0 AND expires_at <= ?",
        (now,),
    ).fetchall()
    for row in expired_rows:
        _unlink_attachment_files(
            root,
            str(row["attachment_id"]),
            str(row["storage_relpath"]),
            str(row["summary_json"] or ""),
        )
        db.execute("DELETE FROM ingested_attachments WHERE attachment_id = ?", (row["attachment_id"],))
        evicted += 1

    total_row = db.execute("SELECT COALESCE(SUM(byte_size), 0) AS total FROM ingested_attachments").fetchone()
    total_bytes = int(total_row["total"] if total_row else 0)
    if total_bytes + incoming_bytes <= max_total_bytes:
        return evicted

    lru_rows = db.execute(
        "SELECT attachment_id, byte_size, storage_relpath, summary_json FROM ingested_attachments "
        "WHERE pinned = 0 ORDER BY last_accessed_at ASC, created_at ASC"
    ).fetchall()
    for row in lru_rows:
        if total_bytes + incoming_bytes <= max_total_bytes:
            break
        _unlink_attachment_files(
            root,
            str(row["attachment_id"]),
            str(row["storage_relpath"]),
            str(row["summary_json"] or ""),
        )
        db.execute("DELETE FROM ingested_attachments WHERE attachment_id = ?", (row["attachment_id"],))
        total_bytes -= int(row["byte_size"] or 0)
        evicted += 1
    return evicted


def save_attachment(
    *,
    user_id: int,
    project_id: int | None,
    summary: IngestedAttachmentSummary,
    raw_bytes: bytes,
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
    max_total_bytes: int = MAX_TOTAL_CACHE_BYTES,
    sidecars: dict[str, bytes] | None = None,
) -> IngestedAttachmentSummary:
    """Persist metadata in SQLite and bytes on bounded disk with TTL/LRU eviction."""
    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise AttachmentRejectedError(
            f"Attachment exceeds {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB maximum upload limit.",
            code="ATTACHMENT_TOO_LARGE",
            status_code=413,
        )
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")

    now = time.time()
    relpath = f"{summary.attachment_id}.bin"
    summary_payload = json.dumps(summary.model_dump(mode="json"), allow_nan=False, separators=(",", ":"))

    with _connect() as (db, root):
        _evict_expired_and_overflow(
            db,
            root,
            now=now,
            incoming_bytes=len(raw_bytes),
            max_total_bytes=max_total_bytes,
        )
        blob_path = (root / relpath).resolve()
        if blob_path.parent != root.resolve():
            raise AttachmentRejectedError(
                "Invalid attachment storage path.",
                code="INVALID_ATTACHMENT_ID",
                status_code=422,
            )
        blob_path.write_bytes(raw_bytes)
        if sidecars:
            for sidecar_rel, sidecar_bytes in sidecars.items():
                if not sidecar_rel or not sidecar_bytes:
                    continue
                sidecar_path = (root / sidecar_rel).resolve()
                if sidecar_path.parent != root.resolve():
                    raise AttachmentRejectedError(
                        "Invalid attachment sidecar storage path.",
                        code="INVALID_ATTACHMENT_ID",
                        status_code=422,
                    )
                sidecar_path.write_bytes(sidecar_bytes)
        db.execute(
            """
            INSERT OR REPLACE INTO ingested_attachments (
                attachment_id, user_id, project_id, sha256, filename,
                detected_format, byte_size, storage_relpath, summary_json,
                created_at, last_accessed_at, expires_at, pinned
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT pinned FROM ingested_attachments WHERE attachment_id = ?), 0))
            """,
            (
                summary.attachment_id,
                int(user_id),
                int(project_id) if project_id is not None else None,
                summary.sha256,
                summary.filename,
                summary.detected_format,
                len(raw_bytes),
                relpath,
                summary_payload,
                now,
                now,
                now + float(ttl_seconds),
                summary.attachment_id,
            ),
        )
    return summary


def get_attachment_summary(
    attachment_id: str,
    *,
    user_id: int,
    project_id: int | None = None,
) -> IngestedAttachmentSummary:
    """Resolve an attachment summary while strictly enforcing user/project ownership."""
    now = time.time()
    with _connect() as (db, root):
        row = db.execute(
            "SELECT * FROM ingested_attachments WHERE attachment_id = ?",
            (attachment_id,),
        ).fetchone()
        if row is None:
            raise AttachmentNotFoundError(f"Attachment '{attachment_id}' was not found.")
        if int(row["pinned"] or 0) == 0 and float(row["expires_at"]) <= now:
            _unlink_attachment_files(
                root,
                attachment_id,
                str(row["storage_relpath"]),
                str(row["summary_json"] or ""),
            )
            db.execute("DELETE FROM ingested_attachments WHERE attachment_id = ?", (attachment_id,))
            raise AttachmentNotFoundError(f"Attachment '{attachment_id}' has expired.")
        if int(row["user_id"]) != int(user_id):
            raise AttachmentAccessError("You do not have access to this attachment.")
        bound_project = row["project_id"]
        if bound_project is not None and project_id is not None and int(bound_project) != int(project_id):
            raise AttachmentAccessError("Attachment belongs to a different project.")

        db.execute(
            "UPDATE ingested_attachments SET last_accessed_at = ? WHERE attachment_id = ?",
            (now, attachment_id),
        )
        return IngestedAttachmentSummary.model_validate_json(row["summary_json"])


def get_attachments_for_user(
    attachment_ids: list[str],
    *,
    user_id: int,
    project_id: int | None = None,
) -> list[IngestedAttachmentSummary]:
    """Resolve a list of attachment IDs in order, enforcing ownership on every item."""
    if not attachment_ids:
        return []
    seen: set[str] = set()
    ordered_ids: list[str] = []
    for aid in attachment_ids:
        if aid not in seen:
            seen.add(aid)
            ordered_ids.append(aid)
    return [
        get_attachment_summary(aid, user_id=user_id, project_id=project_id)
        for aid in ordered_ids
    ]


def read_attachment_bytes(
    attachment_id: str,
    *,
    user_id: int,
    project_id: int | None = None,
) -> tuple[IngestedAttachmentSummary, bytes]:
    """Read stored bytes for an owned attachment."""
    now = time.time()
    with _connect() as (db, root):
        row = db.execute(
            "SELECT * FROM ingested_attachments WHERE attachment_id = ?",
            (attachment_id,),
        ).fetchone()
        if row is None:
            raise AttachmentNotFoundError(f"Attachment '{attachment_id}' was not found.")
        if int(row["pinned"] or 0) == 0 and float(row["expires_at"]) <= now:
            _unlink_attachment_files(
                root,
                attachment_id,
                str(row["storage_relpath"]),
                str(row["summary_json"] or ""),
            )
            db.execute("DELETE FROM ingested_attachments WHERE attachment_id = ?", (attachment_id,))
            raise AttachmentNotFoundError(f"Attachment '{attachment_id}' has expired.")
        if int(row["user_id"]) != int(user_id):
            raise AttachmentAccessError("You do not have access to this attachment.")
        bound_project = row["project_id"]
        if bound_project is not None and project_id is not None and int(bound_project) != int(project_id):
            raise AttachmentAccessError("Attachment belongs to a different project.")

        blob_path = (root / str(row["storage_relpath"])).resolve()
        if blob_path.parent != root.resolve() or not blob_path.is_file():
            raise AttachmentNotFoundError(f"Attachment payload for '{attachment_id}' is unavailable.")
        data = blob_path.read_bytes()
        db.execute(
            "UPDATE ingested_attachments SET last_accessed_at = ? WHERE attachment_id = ?",
            (now, attachment_id),
        )
        return IngestedAttachmentSummary.model_validate_json(row["summary_json"]), data


def cleanup_store(*, max_total_bytes: int = MAX_TOTAL_CACHE_BYTES) -> int:
    """Explicitly run TTL + LRU cleanup; returns number of evicted entries."""
    now = time.time()
    with _connect() as (db, root):
        return _evict_expired_and_overflow(
            db,
            root,
            now=now,
            incoming_bytes=0,
            max_total_bytes=max_total_bytes,
        )


def cache_stats() -> dict[str, int]:
    """Return current item count and total stored bytes for diagnostics/tests."""
    with _connect() as (db, _root):
        row = db.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(byte_size), 0) AS total FROM ingested_attachments"
        ).fetchone()
        return {
            "count": int(row["cnt"] if row else 0),
            "total_bytes": int(row["total"] if row else 0),
        }


def repin_attachments_to_project(
    attachment_ids: list[str],
    *,
    user_id: int,
    project_id: int | None,
) -> int:
    """Atomically re-pin pre-project attachments owned by `user_id` onto `project_id`."""
    if not attachment_ids:
        return 0
    clean_ids = list(dict.fromkeys(str(aid).strip() for aid in attachment_ids if str(aid).strip()))
    if not clean_ids:
        return 0
    updated = 0
    with _connect() as (db, _root):
        for aid in clean_ids:
            row = db.execute(
                "SELECT user_id, project_id FROM ingested_attachments WHERE attachment_id = ?",
                (aid,),
            ).fetchone()
            if row is None:
                continue
            if int(row["user_id"]) != int(user_id):
                raise AttachmentAccessError("You do not have access to this attachment.")
            if row["project_id"] is not None and project_id is not None and int(row["project_id"]) != int(project_id):
                raise AttachmentAccessError("Attachment belongs to a different project.")
            db.execute(
                "UPDATE ingested_attachments SET project_id = ? WHERE attachment_id = ? AND user_id = ?",
                (int(project_id) if project_id is not None else None, aid, int(user_id)),
            )
            updated += 1
    return updated


def pin_attachments(
    attachment_ids: list[str],
    *,
    user_id: int,
    project_id: int | None = None,
) -> int:
    """Pin owned attachments so TTL and LRU cache eviction never removes them."""
    if not attachment_ids:
        return 0
    clean_ids = list(dict.fromkeys(str(aid).strip() for aid in attachment_ids if str(aid).strip()))
    if not clean_ids:
        return 0
    pinned_count = 0
    with _connect() as (db, _root):
        for aid in clean_ids:
            row = db.execute(
                "SELECT user_id, project_id FROM ingested_attachments WHERE attachment_id = ?",
                (aid,),
            ).fetchone()
            if row is None:
                continue
            if int(row["user_id"]) != int(user_id):
                raise AttachmentAccessError("You do not have access to this attachment.")
            if row["project_id"] is not None and project_id is not None and int(row["project_id"]) != int(project_id):
                raise AttachmentAccessError("Attachment belongs to a different project.")
            db.execute(
                "UPDATE ingested_attachments SET pinned = 1 WHERE attachment_id = ? AND user_id = ?",
                (aid, int(user_id)),
            )
            pinned_count += 1
    return pinned_count


def read_normalized_sidecar_bytes(
    attachment_id: str,
    *,
    user_id: int,
    project_id: int | None = None,
) -> bytes | None:
    """Read persisted normalized raster sidecar bytes for an owned attachment, if present."""
    summary = get_attachment_summary(attachment_id, user_id=user_id, project_id=project_id)
    norm_rel = summary.preflight_quality.get("normalized_relpath") or f"{attachment_id}.normalized.png"
    if not isinstance(norm_rel, str) or not norm_rel:
        return None
    with _connect() as (_db, root):
        sidecar_path = (root / norm_rel).resolve()
        if sidecar_path.parent != root.resolve() or not sidecar_path.is_file():
            return None
        return sidecar_path.read_bytes()
