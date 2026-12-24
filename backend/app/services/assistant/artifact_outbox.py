"""Durable Phase-C Artifact Publication Outbox, Reconciliation & Staging Sweeper."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
from pathlib import Path
import tempfile
from typing import Any, Callable
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.startup_security import is_secure_environment
from app.db.models import (
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    GeneratedFile,
    ModelRevision,
    ProjectEvent,
    ProjectHead,
)

logger = logging.getLogger(__name__)

_fault_hook_var: ContextVar[Callable[..., None] | None] = ContextVar("assistant_draft_fault_hook", default=None)
_global_fault_hook: Callable[..., None] | None = None

_OPEN_JOB_STATUSES = ("PENDING", "PUBLISHING", "FAILED_RETRYABLE", "DEAD_LETTER")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fault_hook(stage: str, **kwargs: Any) -> None:
    fn = _fault_hook_var.get() or _global_fault_hook
    if fn is not None:
        fn(stage, **kwargs)


def _coerce_fault_hook(fn: Callable[..., None] | str | None) -> Callable[..., None] | None:
    if fn is None or callable(fn):
        return fn
    target_stage = str(fn)

    def _named_hook(stage: str, **_kwargs: Any) -> None:
        if stage == target_stage:
            raise RuntimeError(f"fault:{stage}")

    return _named_hook


def set_fault_hook(fn: Callable[..., None] | str | None) -> None:
    global _global_fault_hook
    _global_fault_hook = _coerce_fault_hook(fn)


@contextmanager
def fault_hook_context(fn: Callable[..., None] | str | None):
    token = _fault_hook_var.set(_coerce_fault_hook(fn))
    try:
        yield
    finally:
        _fault_hook_var.reset(token)


def get_draft_staging_root() -> Path:
    root = Path(settings.LOCAL_STORAGE_DIR).resolve() / "draft_staging"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_segment(raw: str | int, fallback: str = "item") -> str:
    txt = "".join(ch if (ch.isalnum() or ch in ("-", "_", ".")) else "_" for ch in str(raw or fallback))
    txt = txt.strip("._") or fallback
    return txt[:80]


def stage_artifact_bytes(
    scope_id: str | int,
    draft_id: str,
    attempt_uuid: str,
    artifact_kind: str,
    data: bytes,
) -> tuple[str, str, int]:
    """Write staged artifact bytes atomically to draft_staging and return (staged_path, sha256, byte_len)."""
    if not isinstance(data, (bytes, bytearray)) or len(data) <= 0:
        raise ValueError(f"Staged artifact '{artifact_kind}' must be non-empty bytes.")
    raw = bytes(data)
    root = get_draft_staging_root()
    attempt_dir = (
        root
        / _safe_segment(scope_id, "pre")
        / _safe_segment(draft_id, "draft")
        / _safe_segment(attempt_uuid, "attempt")
    ).resolve()
    if not attempt_dir.is_relative_to(root):
        raise ValueError("Invalid draft staging directory.")
    attempt_dir.mkdir(parents=True, exist_ok=True)
    target = (attempt_dir / _safe_segment(artifact_kind, "artifact")).resolve()
    if target.parent != attempt_dir:
        raise ValueError("Invalid artifact kind filename.")

    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=attempt_dir, delete=False) as tf:
            tmp_name = tf.name
            tf.write(raw)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_name, target)
        tmp_name = None
    finally:
        if tmp_name is not None:
            Path(tmp_name).unlink(missing_ok=True)

    sha = hashlib.sha256(raw).hexdigest()
    return str(target), sha, len(raw)


def cleanup_attempt_staging(staged_paths: list[str]) -> None:
    """Best-effort cleanup of staged files and empty parent attempt directories on rollback."""
    root = get_draft_staging_root()
    dirs_to_prune: set[Path] = set()
    for sp in staged_paths:
        try:
            p = Path(sp).resolve()
            if p.is_relative_to(root):
                if p.is_file():
                    p.unlink(missing_ok=True)
                dirs_to_prune.add(p.parent)
        except OSError:
            pass
    for d in sorted(dirs_to_prune, key=lambda x: len(x.parts), reverse=True):
        try:
            if d.is_relative_to(root) and d != root and d.is_dir():
                if not any(d.iterdir()):
                    d.rmdir()
                parent = d.parent
                if parent != root and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
        except OSError:
            pass


def _media_type_and_filename_for_kind(kind: str) -> tuple[str, str]:
    mapping = {
        "glb": ("model/gltf-binary", "model.glb"),
        "excavation_glb": ("model/gltf-binary", "model_excavation.glb"),
        "ifc": ("application/x-step", "model.ifc"),
        "step": ("application/step", "model.step"),
        "dxf": ("application/dxf", "model.dxf"),
        "nc1": ("application/octet-stream", "model.nc1"),
        "pdf": ("application/pdf", "model.pdf"),
        "landxml": ("application/xml", "alignment_landxml.xml"),
        "zip": ("application/zip", "deliverables.zip"),
    }
    return mapping.get(kind, ("application/octet-stream", f"model.{kind}"))


def _read_published_local_or_s3_bytes(file_url: str, metadata_json: dict[str, Any] | None) -> bytes | None:
    meta = metadata_json if isinstance(metadata_json, dict) else {}
    storage_key = meta.get("storage_key")
    if not storage_key and isinstance(file_url, str) and file_url.startswith("/files/"):
        storage_key = file_url[len("/files/"):]
    if not storage_key:
        return None
    from app.services import storage
    if storage._s3_configured():
        client = storage._get_s3()
        if client is not None:
            obj = client.get_object(Bucket=settings.S3_BUCKET, Key=storage_key)
            body = obj["Body"]
            try:
                return body.read()
            finally:
                body.close()
    target = (Path(settings.LOCAL_STORAGE_DIR).resolve() / str(storage_key)).resolve()
    if target.is_relative_to(Path(settings.LOCAL_STORAGE_DIR).resolve()) and target.is_file():
        return target.read_bytes()
    return None


def _publish_single_job(
    db: Session,
    *,
    receipt: AssistantAcceptanceReceipt,
    job: ArtifactPublicationJob,
    actor_id: int,
) -> None:
    staged_file = Path(job.staged_path)
    if not staged_file.is_file():
        raise FileNotFoundError(f"Staged artifact missing at '{job.staged_path}'.")
    staged_bytes = staged_file.read_bytes()
    actual_sha = hashlib.sha256(staged_bytes).hexdigest()
    if len(staged_bytes) != int(job.expected_bytes) or actual_sha != job.expected_sha256:
        raise ValueError(
            f"Staged artifact checksum/size mismatch for job '{job.id}': "
            f"expected ({job.expected_bytes}, {job.expected_sha256}), got ({len(staged_bytes)}, {actual_sha})."
        )

    _fault_hook("during_publish", job=job)
    _fault_hook("during_artifact_publish", job=job)

    from app.services.private_publication import (
        document_digest,
        finish_generated,
        generated_enabled,
        record_local_export_receipt,
    )

    if generated_enabled():
        if job.generated_file_id is None:
            raise RuntimeError(f"Outbox job '{job.id}' missing generated_file_id while private publication is enabled.")
        gen_row = db.get(GeneratedFile, job.generated_file_id)
        if gen_row is None or not isinstance(gen_row.metadata_json, dict):
            raise RuntimeError(f"GeneratedFile {job.generated_file_id} unavailable for outbox job '{job.id}'.")
        gen_key = str(gen_row.metadata_json.get("key") or "")
        from app.api.routes.files import private_store

        store = private_store()
        _, verified_bytes = finish_generated(
            db,
            actor_id,
            receipt.project_id,
            gen_key,
            staged_bytes,
            store,
            allow_non_pg=not is_secure_environment(settings.ENVIRONMENT),
        )
        if hashlib.sha256(verified_bytes).hexdigest() != job.expected_sha256:
            raise ValueError("Published private artifact SHA-256 readback mismatch.")
    else:
        rev = db.get(ModelRevision, job.model_revision_id) if job.model_revision_id else None
        if rev is not None:
            scenario_id = int(rev.design_scenario_id)
            rev_id = int(rev.id)
            rev_num = int(rev.revision_number or 1)
            doc_dig = document_digest(rev)
        else:
            from app.db.models import DesignScenario

            scen = (
                db.query(DesignScenario)
                .filter(DesignScenario.project_id == receipt.project_id)
                .order_by(DesignScenario.id.desc())
                .first()
            )
            if scen is None:
                scen = DesignScenario(
                    project_id=receipt.project_id,
                    name="Assistant Published Artifact",
                    input_parameters_json={},
                    design_output_json={},
                    assumptions_json=[],
                    status="completed",
                )
                db.add(scen)
                db.flush()
            scenario_id = int(scen.id)
            rev_id = int(job.model_revision_id or 0)
            rev_num = 1
            doc_dig = job.expected_sha256

        media_type, filename = _media_type_and_filename_for_kind(job.artifact_kind)
        if rev_id > 0:
            gf = record_local_export_receipt(
                db,
                project_id=receipt.project_id,
                scenario_id=scenario_id,
                revision_id=rev_id,
                revision_number=rev_num,
                kind=job.artifact_kind,
                digest=doc_dig,
                data=staged_bytes,
                media_type=media_type,
                filename=filename,
            )
            job.generated_file_id = gf.id
            read_back = _read_published_local_or_s3_bytes(gf.file_url, gf.metadata_json)
        else:
            from app.services.storage import save_file

            storage_key = f"projects/{receipt.project_id}/drafts/{receipt.id}/{filename}"
            file_url = save_file(storage_key, staged_bytes, media_type)
            read_back = _read_published_local_or_s3_bytes(file_url, {"storage_key": storage_key})

        if read_back is None or hashlib.sha256(read_back).hexdigest() != job.expected_sha256:
            raise IOError(f"SHA-256 readback verification failed after publishing '{job.artifact_kind}'.")


def _refresh_receipt_publication_state(db: Session, receipt: AssistantAcceptanceReceipt) -> int:
    jobs = (
        db.query(ArtifactPublicationJob)
        .filter(ArtifactPublicationJob.receipt_id == receipt.id)
        .all()
    )
    pending = [j for j in jobs if j.status != "PUBLISHED"]
    pending_count = len(pending)
    now = _utcnow()
    was_published = receipt.publication_state == "PUBLISHED"

    if pending_count == 0:
        receipt.publication_state = "PUBLISHED"
        if receipt.published_at is None:
            receipt.published_at = now
        if not was_published:
            head = db.get(ProjectHead, receipt.project_id, populate_existing=True)
            if head is not None:
                head.event_sequence = int(head.event_sequence or 0) + 1
                db.add(
                    ProjectEvent(
                        project_id=receipt.project_id,
                        sequence=head.event_sequence,
                        event_type="artifacts.published",
                        revision_id=receipt.model_revision_id,
                        etag=head.head_etag or '"rev-0-empty"',
                        actor_id=receipt.actor_id,
                        payload_json={
                            "receipt_id": receipt.id,
                            "draft_id": receipt.draft_id,
                            "revision_id": receipt.model_revision_id,
                            "artifact_count": len(jobs),
                        },
                    )
                )
    elif any(j.status == "DEAD_LETTER" for j in pending):
        receipt.publication_state = "DEAD_LETTER"
    elif any(j.status == "FAILED_RETRYABLE" for j in pending):
        receipt.publication_state = "FAILED_RETRYABLE"
    else:
        receipt.publication_state = "PENDING_ARTIFACTS"

    resp = dict(receipt.response_json or {})
    resp["publicationState"] = receipt.publication_state
    resp["pendingArtifactJobs"] = pending_count
    receipt.response_json = resp
    db.commit()
    db.refresh(receipt)
    return pending_count


def reconcile_receipt(
    db: Session,
    receipt_id: str,
    *,
    actor_id: int | None = None,
    worker_id: str | None = None,
    force_due: bool = True,
) -> AssistantAcceptanceReceipt:
    """Claim and publish any non-PUBLISHED outbox jobs for `receipt_id`."""
    receipt = db.get(AssistantAcceptanceReceipt, receipt_id, populate_existing=True)
    if receipt is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RECEIPT_NOT_FOUND", "message": f"Acceptance receipt '{receipt_id}' not found."},
        )

    eff_worker = worker_id or f"outbox-{uuid4().hex[:8]}"
    now = _utcnow()
    lock_ttl = max(15, int(getattr(settings, "ARTIFACT_OUTBOX_LOCK_TTL_SECONDS", 120) or 120))

    q = (
        db.query(ArtifactPublicationJob)
        .filter(
            ArtifactPublicationJob.receipt_id == receipt_id,
            ArtifactPublicationJob.status.in_(("PENDING", "FAILED_RETRYABLE", "PUBLISHING")),
        )
        .order_by(ArtifactPublicationJob.created_at.asc(), ArtifactPublicationJob.id.asc())
    )
    bind = db.get_bind()
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        q = q.with_for_update(skip_locked=True)

    candidates = q.all()
    claimed_ids: list[str] = []
    for job in candidates:
        if job.status == "PUBLISHING" and job.locked_until is not None and _ensure_utc(job.locked_until) > now:
            continue
        if (
            not force_due
            and job.status == "FAILED_RETRYABLE"
            and job.next_retry_at is not None
            and _ensure_utc(job.next_retry_at) > now
        ):
            continue
        job.status = "PUBLISHING"
        job.locked_by = eff_worker
        job.locked_until = now + timedelta(seconds=lock_ttl)
        claimed_ids.append(job.id)

    if claimed_ids:
        db.commit()

    eff_actor = actor_id or int(receipt.actor_id)
    for job_id in claimed_ids:
        job = db.get(ArtifactPublicationJob, job_id, populate_existing=True)
        if job is None or job.status == "PUBLISHED":
            continue
        staged_to_unlink = job.staged_path
        try:
            _publish_single_job(db, receipt=receipt, job=job, actor_id=eff_actor)
            _fault_hook("after_publish_before_mark_published", job=job)
            job = db.get(ArtifactPublicationJob, job_id, populate_existing=True)
            receipt = db.get(AssistantAcceptanceReceipt, receipt_id, populate_existing=True)
            assert job is not None and receipt is not None
            job.status = "PUBLISHED"
            job.published_at = _utcnow()
            job.locked_by = None
            job.locked_until = None
            job.next_retry_at = None
            job.last_error_code = None
            job.last_error_message = None
            db.commit()
            cleanup_attempt_staging([staged_to_unlink])
        except Exception as exc:
            logger.warning("Outbox job %s failed during publication: %r", job_id, exc)
            db.rollback()
            job = db.get(ArtifactPublicationJob, job_id, populate_existing=True)
            receipt = db.get(AssistantAcceptanceReceipt, receipt_id, populate_existing=True)
            if job is not None:
                attempts = int(job.attempt_count or 0) + 1
                job.attempt_count = attempts
                job.locked_by = None
                job.locked_until = None
                err_code = getattr(exc, "code", None)
                if not err_code and isinstance(exc, HTTPException) and isinstance(exc.detail, dict):
                    err_code = exc.detail.get("code")
                job.last_error_code = str(err_code or type(exc).__name__)[:64]
                job.last_error_message = str(getattr(exc, "detail", None) or exc)[:1000]
                if attempts >= int(job.max_attempts or 5):
                    job.status = "DEAD_LETTER"
                    job.next_retry_at = None
                else:
                    job.status = "FAILED_RETRYABLE"
                    backoff_s = min(300, (2 ** attempts) * 2)
                    job.next_retry_at = _utcnow() + timedelta(seconds=backoff_s)
                db.commit()

    receipt = db.get(AssistantAcceptanceReceipt, receipt_id, populate_existing=True)
    assert receipt is not None
    _refresh_receipt_publication_state(db, receipt)
    return receipt


def reconcile_pending_outbox(db: Session, *, limit: int = 50) -> dict[str, int]:
    """Reconcile due PENDING / FAILED_RETRYABLE outbox receipts."""
    now = _utcnow()
    rows = (
        db.query(ArtifactPublicationJob)
        .filter(ArtifactPublicationJob.status.in_(("PENDING", "FAILED_RETRYABLE", "PUBLISHING")))
        .order_by(ArtifactPublicationJob.created_at.asc())
        .limit(max(1, int(limit) * 4))
        .all()
    )
    receipt_ids: list[str] = []
    seen: set[str] = set()
    for job in rows:
        if job.status == "PUBLISHING" and job.locked_until is not None and _ensure_utc(job.locked_until) > now:
            continue
        if job.status == "FAILED_RETRYABLE" and job.next_retry_at is not None and _ensure_utc(job.next_retry_at) > now:
            continue
        if job.receipt_id not in seen:
            seen.add(job.receipt_id)
            receipt_ids.append(job.receipt_id)
            if len(receipt_ids) >= limit:
                break

    published = 0
    pending_or_failed = 0
    for rid in receipt_ids:
        rec = reconcile_receipt(db, rid, force_due=False)
        if rec.publication_state == "PUBLISHED":
            published += 1
        else:
            pending_or_failed += 1
    return {
        "processed_receipts": len(receipt_ids),
        "published_receipts": published,
        "pending_or_failed_receipts": pending_or_failed,
    }


def sweep_orphan_draft_staging(db: Session, *, ttl_hours: float | None = None) -> int:
    """Remove expired orphaned staging files while strictly protecting non-PUBLISHED outbox jobs."""
    eff_ttl = (
        float(ttl_hours)
        if ttl_hours is not None
        else float(getattr(settings, "ASSISTANT_DRAFT_STAGING_TTL_HOURS", 24) or 24)
    )
    cutoff_ts = _utcnow().timestamp() - (eff_ttl * 3600.0)
    root = get_draft_staging_root()

    active_rows = (
        db.query(ArtifactPublicationJob.staged_path)
        .filter(ArtifactPublicationJob.status.in_(_OPEN_JOB_STATUSES))
        .all()
    )
    protected_files: set[Path] = set()
    protected_dirs: set[Path] = {root}
    for (sp,) in active_rows:
        if not sp:
            continue
        try:
            resolved = Path(str(sp)).resolve()
            protected_files.add(resolved)
            protected_dirs.add(resolved.parent)
            protected_dirs.add(resolved.parent.parent)
        except OSError:
            pass

    deleted = 0
    if not root.exists():
        return 0
    for cur_dir, _dirnames, filenames in os.walk(root, topdown=False):
        dir_path = Path(cur_dir).resolve()
        for fname in filenames:
            fpath = (dir_path / fname).resolve()
            if fpath in protected_files or dir_path in protected_dirs:
                continue
            try:
                if eff_ttl <= 0 or fpath.stat().st_mtime <= cutoff_ts:
                    fpath.unlink(missing_ok=True)
                    deleted += 1
            except OSError:
                pass
        if dir_path not in protected_dirs and dir_path != root:
            try:
                if not any(dir_path.iterdir()):
                    dir_path.rmdir()
            except OSError:
                pass
    return deleted


def assert_artifacts_published_or_409(
    db: Session,
    project_id: int,
    *,
    revision_id: int | None = None,
    model_revision_id: int | None = None,
    kind: str | None = None,
    key: str | None = None,
) -> None:
    """Fail with 409 ARTIFACT_PUBLISHING if any matching outbox job or GeneratedFile is not PUBLISHED."""
    if revision_id is None and model_revision_id is not None:
        revision_id = model_revision_id
    matched_gf: GeneratedFile | None = None
    if key is not None:
        matched_gf = (
            db.query(GeneratedFile)
            .filter(GeneratedFile.project_id == project_id, GeneratedFile.file_url == f"/files/{key}")
            .first()
        )
        if matched_gf is not None and isinstance(matched_gf.metadata_json, dict):
            pub_state = matched_gf.metadata_json.get("publication_state")
            if pub_state is not None and pub_state != "PUBLISHED":
                job_for_gf = (
                    db.query(ArtifactPublicationJob)
                    .filter(
                        ArtifactPublicationJob.project_id == project_id,
                        ArtifactPublicationJob.generated_file_id == matched_gf.id,
                        ArtifactPublicationJob.status.in_(_OPEN_JOB_STATUSES),
                    )
                    .first()
                )
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "ARTIFACT_PUBLISHING",
                        "message": "Artifact publication is in progress; retry shortly or reconcile downloads.",
                        "receipt_id": job_for_gf.receipt_id if job_for_gf else None,
                        "job_status": job_for_gf.status if job_for_gf else pub_state,
                    },
                )
        if matched_gf is not None:
            revision_id = revision_id or matched_gf.model_revision_id
            kind = kind or (
                (matched_gf.metadata_json or {}).get("generated_kind")
                if isinstance(matched_gf.metadata_json, dict)
                else matched_gf.file_type
            )

    job_q = db.query(ArtifactPublicationJob).filter(
        ArtifactPublicationJob.project_id == project_id,
        ArtifactPublicationJob.status.in_(_OPEN_JOB_STATUSES),
    )
    if revision_id is not None:
        job_q = job_q.filter(ArtifactPublicationJob.model_revision_id == revision_id)
    elif kind is not None:
        job_q = job_q.filter(ArtifactPublicationJob.artifact_kind == kind)
    pending_job = job_q.order_by(ArtifactPublicationJob.created_at.desc()).first()
    if pending_job is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ARTIFACT_PUBLISHING",
                "message": "Artifact publication is still in progress or awaiting retry; download blocked until PUBLISHED.",
                "receipt_id": pending_job.receipt_id,
                "job_id": pending_job.id,
                "job_status": pending_job.status,
                "artifact_kind": pending_job.artifact_kind,
            },
        )

    if revision_id is not None:
        gf_q = db.query(GeneratedFile).filter(
            GeneratedFile.project_id == project_id,
            GeneratedFile.model_revision_id == revision_id,
        )
        for gf in gf_q.all():
            if not isinstance(gf.metadata_json, dict):
                continue
            gf_kind = gf.metadata_json.get("generated_kind") or gf.file_type
            if kind is not None and gf_kind != kind:
                continue
            pub_state = gf.metadata_json.get("publication_state")
            if pub_state is not None and pub_state != "PUBLISHED":
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "ARTIFACT_PUBLISHING",
                        "message": "Generated file publication is still pending; download blocked until PUBLISHED.",
                        "artifact_kind": gf_kind,
                        "job_status": pub_state,
                    },
                )
