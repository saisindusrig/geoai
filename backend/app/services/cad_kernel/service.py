"""Authoritative 2D CAD Collaboration Service (Two-Tier CAS Journal, If-Match, Checkpoint & Exports)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import shutil
import uuid
import zipfile
import zlib
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.project_access import ALL_STUDIOS
from app.db.models import (
    CadCommandJournal,
    CadDocumentBlob,
    CadExternalRef,
    CadSheetPublication,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioWorkingModel,
)
from app.services.assistant.storage import lock_project
from app.services.cad_kernel.access import (
    _validate_studio_id,
    assert_no_foreign_locks,
    check_command_rbac,
    collect_element_uids,
    expand_ops_for_rbac,
    list_active_locks,
    require_cad_access,
)
from app.services.cad_kernel.associativity import recompute_dependents
from app.services.cad_kernel.dxf_codec import (
    diff_dxf_against_kernel,
    export_to_dxf,
    import_from_dxf,
)
from app.services.cad_kernel.geometry import tessellate_bulge_segment
from app.services.cad_kernel.identity import new_entity_id
from app.services.cad_kernel.models import (
    CadDocumentV1,
    CadSheetSpec,
    CadXrefSpec,
    CivilAlignment2D,
    CivilBorehole2D,
    CivilCorridorEdge2D,
    CivilDrainageNode2D,
    CivilDrainagePipe2D,
    CivilRetainingWall2D,
    Footing2D,
    Line2D,
    MepfCableTray2D,
    MepfDuctRun2D,
    MepfEquipment2D,
    MepfPipeRun2D,
    MepfRiser2D,
    Polyline2D,
    StructuralBeam2D,
    StructuralColumn2D,
    StructuralGrid2D,
    StructuralSlab2D,
    StudioLiteral,
    UnderlayRef2D,
    verify_cad_sheet_geometry,
)
from app.services.cad_kernel.topology import evaluate_document_topology
from app.services.cad_kernel.pdf_vector_underlay import extract_pdf_vector_underlay
from app.services.cad_kernel.plot_styles import (
    register_reportlab_cad_font,
    resolve_plot_pen,
)
from app.services.cad_kernel.transactions import CadCommandDispatcher, OperationPatch
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.ingestion.gateway import AttachmentRejectedError, ingest_attachment
from app.services.ingestion.store import MAX_ATTACHMENT_BYTES
from app.services.pipeline.command_service import (
    ProjectCommandService,
    canonical_hash,
)

SUPPORTED_EXPORT_EXTS: frozenset[str] = frozenset({"dxf", "pdf", "svg", "png", "dwg", "fcstd", "zip"})


@dataclass(frozen=True)
class CadExportArtifact:
    content: bytes
    media_type: str
    filename: str
    engine_id: str
    license_name: str
    file_sha256: str


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_cad_etag(
    project_id: int,
    journal_seq: int,
    blob_sha256: str,
    studio_id: str = "architecture",
) -> str:
    resolved = _validate_studio_id(studio_id)
    if resolved == "architecture":
        return f'"cad-{project_id}-{journal_seq}-{blob_sha256[:12]}"'
    return f'"cad-{project_id}-{resolved}-{journal_seq}-{blob_sha256[:12]}"'


def _normalize_etag(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val:
        return None
    if val.startswith("W/"):
        val = val[2:].strip()
    return val


def require_if_match(
    if_match: str | None,
    current_etag: str,
    *,
    changed_scope: str | None = None,
) -> None:
    """Enforce mandatory If-Match (428 when missing/empty, 412 when stale)."""
    norm_if = _normalize_etag(if_match)
    if norm_if is None:
        raise HTTPException(
            status_code=428,
            detail={
                "code": "PRECONDITION_REQUIRED",
                "message": "If-Match header is required on all mutating CAD 2D endpoints.",
                "current_etag": current_etag,
                "changed_scope": changed_scope,
            },
        )
    if norm_if == "*":
        return
    norm_cur = _normalize_etag(current_etag) or ""
    if norm_if != norm_cur and norm_if.strip('"') != norm_cur.strip('"'):
        raise HTTPException(
            status_code=412,
            detail={
                "code": "PRECONDITION_FAILED",
                "message": "If-Match ETag is stale; reload /cad2d/document and retry.",
                "expected_etag": if_match,
                "current_etag": current_etag,
                "changed_scope": changed_scope,
            },
        )


def _serialize_cad_doc(doc: CadDocumentV1) -> tuple[bytes, str, bytes]:
    raw_json = json.dumps(
        doc.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    sha = hashlib.sha256(raw_json).hexdigest()
    compressed = zlib.compress(raw_json, level=6)
    return raw_json, sha, compressed


def _ensure_blob(db: Session, project_id: int, doc: CadDocumentV1) -> tuple[str, CadDocumentBlob]:
    _, sha, compressed = _serialize_cad_doc(doc)
    existing = db.get(CadDocumentBlob, (project_id, sha))
    if existing is not None:
        return sha, existing
    ent_count = len(doc.entities) + len(doc.walls) + len(doc.openings) + len(doc.rooms)
    blob = CadDocumentBlob(
        project_id=project_id,
        blob_sha256=sha,
        studio_id=_validate_studio_id(getattr(doc, "studio_id", "architecture")),
        schema_version=doc.schema_version,
        compression="zlib",
        byte_size=len(compressed),
        entity_count=ent_count,
        sheet_count=len(doc.sheets),
        payload_bytes=compressed,
    )
    db.add(blob)
    db.flush()
    return sha, blob


def _load_blob_doc(db: Session, project_id: int, blob_sha256: str) -> CadDocumentV1:
    blob = db.get(CadDocumentBlob, (project_id, blob_sha256))
    if blob is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CAD_BLOB_NOT_FOUND",
                "message": f"CAD blob '{blob_sha256}' not found for project {project_id}.",
            },
        )
    if blob.compression == "zlib":
        raw = zlib.decompress(blob.payload_bytes)
    else:
        raw = blob.payload_bytes
    return CadDocumentV1.model_validate_json(raw.decode("utf-8"))


def _ensure_scenario_and_head(db: Session, project: Project) -> tuple[DesignScenario, ProjectHead]:
    """Auto-bootstrap canonical DesignScenario and ProjectHead on blank projects (F2)."""
    head = db.get(ProjectHead, project.id, populate_existing=True)
    scenario: DesignScenario | None = None
    if head is not None and head.canonical_scenario_id is not None:
        scenario = db.get(DesignScenario, head.canonical_scenario_id)
        if scenario is not None and scenario.project_id != project.id:
            scenario = None

    if scenario is None:
        scenario = (
            db.query(DesignScenario)
            .filter(DesignScenario.project_id == project.id)
            .order_by(DesignScenario.id.desc())
            .first()
        )

    if scenario is None:
        scenario = DesignScenario(
            project_id=project.id,
            name="Architecture 2D CAD Workspace",
            input_parameters_json={"source": "cad2d", "auto_bootstrapped": True},
            design_output_json={},
            assumptions_json=[],
            status="ready",
        )
        db.add(scenario)
        db.flush()

    if head is None:
        head = ProjectHead(
            project_id=project.id,
            canonical_scenario_id=scenario.id,
            head_revision_id=None,
            head_etag="",
            collaborative_mode=False,
            event_sequence=0,
        )
        db.add(head)
        db.flush()
    elif head.canonical_scenario_id is None:
        head.canonical_scenario_id = scenario.id
        db.flush()

    return scenario, head


def _compute_drift(
    db: Session,
    *,
    project_id: int,
    journal_seq: int,
    latest_row: CadCommandJournal | None,
    head_rev: ModelRevision | None,
) -> bool:
    if head_rev is None or not isinstance(head_rev.document_json, dict):
        return False
    meta = head_rev.document_json.get("metadata")
    cad_2d_ref = meta.get("cad_2d_ref") if isinstance(meta, dict) else None

    if (
        latest_row is not None
        and isinstance(latest_row.ops_json, dict)
        and latest_row.ops_json.get("action") == "reconcile_restore"
        and latest_row.ops_json.get("reconciled_revision_id") == head_rev.id
    ):
        return False

    if isinstance(cad_2d_ref, dict) and cad_2d_ref.get("journal_seq") is not None:
        return journal_seq != int(cad_2d_ref["journal_seq"])

    if journal_seq > 0:
        revs = db.query(ModelRevision).filter(ModelRevision.project_id == project_id).all()
        had_prior_cad_ref = any(
            r.id != head_rev.id
            and isinstance(r.document_json, dict)
            and isinstance((r.document_json.get("metadata") or {}).get("cad_2d_ref"), dict)
            for r in revs
        )
        return had_prior_cad_ref
    return False


def _load_current_cad_state(
    db: Session,
    project_id: int,
    studio_id: str = "architecture",
) -> dict[str, Any]:
    resolved_studio = _validate_studio_id(studio_id)
    latest_row = (
        db.query(CadCommandJournal)
        .filter(
            CadCommandJournal.project_id == project_id,
            CadCommandJournal.studio_id == resolved_studio,
        )
        .order_by(CadCommandJournal.journal_seq.desc())
        .first()
    )
    if latest_row is not None:
        doc = _load_blob_doc(db, project_id, latest_row.result_blob_sha256)
        if doc.studio_id != resolved_studio:
            doc.studio_id = resolved_studio  # type: ignore[assignment]
        journal_seq = int(latest_row.journal_seq)
        blob_sha256 = latest_row.result_blob_sha256
        cad_etag = latest_row.cad_etag
    else:
        doc = CadDocumentV1(studio_id=resolved_studio)  # type: ignore[arg-type]
        _, blob_sha256, _ = _serialize_cad_doc(doc)
        journal_seq = 0
        cad_etag = make_cad_etag(project_id, 0, blob_sha256, studio_id=resolved_studio)

    head = db.get(ProjectHead, project_id, populate_existing=True)
    head_rev = (
        db.get(ModelRevision, head.head_revision_id, populate_existing=True)
        if (head is not None and head.head_revision_id is not None)
        else None
    )
    scenario_id = head.canonical_scenario_id if head is not None else None
    if scenario_id is None:
        scen = (
            db.query(DesignScenario)
            .filter(DesignScenario.project_id == project_id)
            .order_by(DesignScenario.id.desc())
            .first()
        )
        scenario_id = scen.id if scen is not None else None

    head_etag = head.head_etag if (head is not None and head.head_etag) else '"rev-0-empty"'
    drift_detected = _compute_drift(
        db,
        project_id=project_id,
        journal_seq=journal_seq,
        latest_row=latest_row,
        head_rev=head_rev,
    )
    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "scenario_id": scenario_id,
        "revision_id": head_rev.id if head_rev is not None else None,
        "journal_seq": journal_seq,
        "blob_sha256": blob_sha256,
        "cad_etag": cad_etag,
        "head_etag": head_etag,
        "drift_detected": drift_detected,
        "document": doc,
        "latest_row": latest_row,
        "head": head,
        "head_rev": head_rev,
    }


def _check_cad_idempotency(
    db: Session,
    *,
    project_id: int,
    actor_id: int,
    command_id: str | None,
    payload_hash: str,
    studio_id: str = "architecture",
) -> CadCommandJournal | None:
    if not command_id:
        return None
    resolved_studio = _validate_studio_id(studio_id)
    existing = (
        db.query(CadCommandJournal)
        .filter(
            CadCommandJournal.project_id == project_id,
            CadCommandJournal.studio_id == resolved_studio,
            CadCommandJournal.actor_id == actor_id,
            CadCommandJournal.command_id == command_id,
        )
        .first()
    )
    if existing is None:
        return None
    stored_hash = (existing.ops_json or {}).get("payload_hash") if isinstance(existing.ops_json, dict) else None
    if stored_hash and stored_hash != payload_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "IDEMPOTENCY_PAYLOAD_MISMATCH",
                "message": f"command_id '{command_id}' was already used with a different CAD 2D payload.",
                "command_id": command_id,
                "studio_id": resolved_studio,
            },
        )
    return existing


def _commit_cad_delta(
    db: Session,
    *,
    project: Project,
    actor_id: int,
    command_id: str,
    base_doc: CadDocumentV1,
    base_sha: str,
    next_doc: CadDocumentV1,
    cur_seq: int,
    ops_payload: dict[str, Any],
    inverse_payload: dict[str, Any],
    event_summary: dict[str, Any],
    studio_id: str = "architecture",
    commit: bool = True,
    emit_event: bool = True,
) -> tuple[int, str, str]:
    resolved_studio = _validate_studio_id(studio_id)
    if next_doc.studio_id != resolved_studio:
        next_doc.studio_id = resolved_studio  # type: ignore[assignment]
    _, head = _ensure_scenario_and_head(db, project)
    _ensure_blob(db, project.id, base_doc)
    next_sha, _ = _ensure_blob(db, project.id, next_doc)

    next_seq = cur_seq + 1
    new_etag = make_cad_etag(project.id, next_seq, next_sha, studio_id=resolved_studio)

    journal_row = CadCommandJournal(
        project_id=project.id,
        studio_id=resolved_studio,
        journal_seq=next_seq,
        command_id=command_id,
        actor_id=actor_id,
        base_blob_sha256=base_sha,
        result_blob_sha256=next_sha,
        cad_etag=new_etag,
        ops_json=ops_payload,
        inverse_patch_json=inverse_payload,
    )
    db.add(journal_row)

    if emit_event:
        head.event_sequence = int(head.event_sequence or 0) + 1
        ev = ProjectEvent(
            project_id=project.id,
            sequence=head.event_sequence,
            event_type="cad2d.delta_applied",
            revision_id=head.head_revision_id,
            etag=new_etag,
            actor_id=actor_id,
            studio_id=resolved_studio,
            payload_json={
                "studio_id": resolved_studio,
                "journal_seq": next_seq,
                "cad_etag": new_etag,
                "blob_sha256": next_sha,
                "command_id": command_id,
                **event_summary,
            },
        )
        db.add(ev)
    if commit:
        db.commit()
    else:
        db.flush()
    return next_seq, new_etag, next_sha


def _compute_undo_redo_stacks(rows: list[CadCommandJournal]) -> tuple[list[CadCommandJournal], list[CadCommandJournal]]:
    undo_stack: list[CadCommandJournal] = []
    redo_stack: list[CadCommandJournal] = []
    by_seq = {int(r.journal_seq): r for r in rows}
    for row in rows:
        meta = row.ops_json if isinstance(row.ops_json, dict) else {}
        act = meta.get("action")
        if act == "undo":
            if undo_stack:
                popped = undo_stack.pop()
                redo_stack.append(popped)
        elif act == "redo":
            if redo_stack:
                popped = redo_stack.pop()
                undo_stack.append(popped)
            else:
                tseq = meta.get("target_seq")
                if tseq in by_seq:
                    undo_stack.append(by_seq[tseq])
        elif act == "reconcile_restore":
            undo_stack.clear()
            redo_stack.clear()
        else:
            undo_stack.append(row)
            redo_stack.clear()
    return undo_stack, redo_stack


_DISCIPLINE_OP_SPEC: dict[str, tuple[type[Any], str]] = {
    "add_structural_grid": (StructuralGrid2D, "sgrid"),
    "add_structural_column": (StructuralColumn2D, "scol"),
    "add_structural_beam": (StructuralBeam2D, "sbm"),
    "add_structural_slab": (StructuralSlab2D, "sslb"),
    "add_footing": (Footing2D, "fndn"),
    "add_mepf_duct_run": (MepfDuctRun2D, "duct"),
    "add_mepf_pipe_run": (MepfPipeRun2D, "pipe"),
    "add_mepf_cable_tray": (MepfCableTray2D, "tray"),
    "add_mepf_equipment": (MepfEquipment2D, "eqpm"),
    "add_mepf_riser": (MepfRiser2D, "riser"),
    "add_civil_alignment": (CivilAlignment2D, "algn"),
    "add_civil_corridor_edge": (CivilCorridorEdge2D, "corr"),
    "add_civil_drainage_node": (CivilDrainageNode2D, "mh"),
    "add_civil_drainage_pipe": (CivilDrainagePipe2D, "drnp"),
    "add_civil_retaining_wall": (CivilRetainingWall2D, "rwall"),
    "add_civil_borehole": (CivilBorehole2D, "bh"),
}
_DISCIPLINE_ENTITY_TYPES: tuple[type[Any], ...] = tuple(cls for cls, _ in _DISCIPLINE_OP_SPEC.values())


def _pt_transform_fn(op_name: str, op: Any) -> Any:
    if op_name in ("move_entities", "copy_entities", "stretch_entities"):
        dx, dy = float(op.dx), float(op.dy)
        return lambda p: (float(p[0]) + dx, float(p[1]) + dy)
    if op_name == "rotate_entities":
        px, py = float(op.pivot[0]), float(op.pivot[1])
        rad = math.radians(float(op.angle_deg))
        c, s = math.cos(rad), math.sin(rad)
        return lambda p: (px + (float(p[0]) - px) * c - (float(p[1]) - py) * s, py + (float(p[0]) - px) * s + (float(p[1]) - py) * c)
    if op_name == "scale_entities":
        px, py = float(op.pivot[0]), float(op.pivot[1])
        f = float(op.factor)
        return lambda p: (px + (float(p[0]) - px) * f, py + (float(p[1]) - py) * f)
    if op_name == "mirror_entities":
        p1, p2 = op.axis_p1, op.axis_p2
        dx, dy = float(p2[0] - p1[0]), float(p2[1] - p1[1])
        l2 = dx * dx + dy * dy
        if l2 <= 1e-15:
            return lambda p: (float(p[0]), float(p[1]))
        ux, uy = dx / math.sqrt(l2), dy / math.sqrt(l2)

        def _mir(p: tuple[float, float]) -> tuple[float, float]:
            vx, vy = float(p[0]) - float(p1[0]), float(p[1]) - float(p1[1])
            proj = vx * ux + vy * uy
            fx, fy = float(p1[0]) + proj * ux, float(p1[1]) + proj * uy
            return (2.0 * fx - float(p[0]), 2.0 * fy - float(p[1]))

        return _mir
    return lambda p: p


def _apply_transform_to_discipline_entity(ent: Any, op_name: str, op: Any, *, new_id: str | None = None) -> Any:
    nxt = ent.model_copy(deep=True)
    if new_id:
        nxt.entity_id = new_id
    fn = _pt_transform_fn(op_name, op)
    if hasattr(nxt, "start") and hasattr(nxt, "end"):
        nxt.start = fn(nxt.start)
        nxt.end = fn(nxt.end)
    if hasattr(nxt, "center"):
        nxt.center = fn(nxt.center)
    if hasattr(nxt, "position"):
        nxt.position = fn(nxt.position)
    if hasattr(nxt, "points"):
        nxt.points = [fn(p) for p in nxt.points]
    if hasattr(nxt, "polygon_xy"):
        nxt.polygon_xy = [fn(p) for p in nxt.polygon_xy]
    if hasattr(nxt, "pis_xy_m"):
        nxt.pis_xy_m = [fn(p) for p in nxt.pis_xy_m]
    if op_name == "rotate_entities" and hasattr(nxt, "rotation_deg"):
        nxt.rotation_deg = float(nxt.rotation_deg) + float(op.angle_deg)
    return nxt


def _diff_maps(before_m: dict[str, dict], after_m: dict[str, dict]) -> tuple[list, list, list, list]:
    added = [after_m[k] for k in after_m if k not in before_m]
    removed = [before_m[k] for k in before_m if k not in after_m]
    upd_fwd = [after_m[k] for k in after_m if k in before_m and after_m[k] != before_m[k]]
    upd_inv = [before_m[k] for k in after_m if k in before_m and after_m[k] != before_m[k]]
    return added, removed, upd_fwd, upd_inv


def _dispatch_commands_with_discipline(
    doc: CadDocumentV1,
    ops: list[Any],
    *,
    recompute_associativity: bool = True,
    refresh_topology: bool = False,
) -> Any:
    """Execute CadCommandOp list including discipline-specific entities & associativity."""
    dispatcher = CadCommandDispatcher()
    before_entities = {e.entity_id: e.model_dump(mode="json") for e in doc.entities}
    before_walls = {w.entity_id: w.model_dump(mode="json") for w in doc.walls}
    before_openings = {o.entity_id: o.model_dump(mode="json") for o in doc.openings}
    before_rooms = [r.model_dump(mode="json") for r in doc.rooms]
    before_constraints = {c.constraint_id: c.model_dump(mode="json") for c in doc.constraints}
    before_layers = {ly.id: ly.model_dump(mode="json") for ly in doc.layers}

    cur_doc = doc.model_copy(deep=True)
    created_ids: list[str] = []
    modified_ids: list[str] = []
    deleted_ids: list[str] = []
    dirty_ids: set[str] = set()
    walls_touched = False

    for op in ops:
        op_name = op.op
        if op_name in _DISCIPLINE_OP_SPEC:
            cls, prefix = _DISCIPLINE_OP_SPEC[op_name]
            payload = op.model_dump(exclude={"op"})
            payload["entity_id"] = payload.get("entity_id") or new_entity_id(prefix)
            if not payload.get("sheet_id"):
                payload["sheet_id"] = cur_doc.active_sheet_id
            ent = cls.model_validate(payload)
            if any(e.entity_id == ent.entity_id for e in cur_doc.entities):
                raise ValueError(f"Duplicate entity_id '{ent.entity_id}'.")
            cur_doc.entities.append(ent)
            created_ids.append(ent.entity_id)
            dirty_ids.add(ent.entity_id)
        elif op_name in ("move_entities", "stretch_entities", "rotate_entities", "scale_entities", "mirror_entities", "copy_entities"):
            wall_or_opening_ids = {w.entity_id for w in cur_doc.walls} | {o.entity_id for o in cur_doc.openings}
            disc_map = {
                e.entity_id: (idx, e)
                for idx, e in enumerate(cur_doc.entities)
                if isinstance(e, _DISCIPLINE_ENTITY_TYPES)
            }
            req_ids = list(getattr(op, "entity_ids", []) or [])
            if any(eid in wall_or_opening_ids for eid in req_ids):
                walls_touched = True
            disc_ids = [eid for eid in req_ids if eid in disc_map]
            std_ids = [eid for eid in req_ids if eid not in disc_map]
            if std_ids:
                std_op = op.model_copy(update={"entity_ids": std_ids})
                res = dispatcher.dispatch(cur_doc, [std_op], recompute_associativity=False, refresh_topology=False)
                cur_doc = res.document
                created_ids.extend(res.created_ids)
                modified_ids.extend(res.modified_ids)
                dirty_ids.update(res.created_ids)
                dirty_ids.update(res.modified_ids)
            for eid in disc_ids:
                idx, ent = disc_map[eid]
                if op_name == "copy_entities" or (op_name == "mirror_entities" and getattr(op, "keep_original", False)):
                    prefix = eid.split("-")[0] if "-" in eid else "ent"
                    new_eid = new_entity_id(prefix)
                    copied = _apply_transform_to_discipline_entity(ent, op_name, op, new_id=new_eid)
                    if hasattr(copied, "dxf_handle"):
                        copied.dxf_handle = None
                    cur_doc.entities.append(copied)
                    created_ids.append(copied.entity_id)
                    dirty_ids.add(copied.entity_id)
                else:
                    updated = _apply_transform_to_discipline_entity(ent, op_name, op)
                    cur_doc.entities[idx] = updated
                    modified_ids.append(eid)
                    dirty_ids.add(eid)
        else:
            if op_name in ("add_wall", "add_opening", "delete_entities"):
                if op_name != "delete_entities":
                    walls_touched = True
                else:
                    wall_or_op_ids = {w.entity_id for w in cur_doc.walls} | {o.entity_id for o in cur_doc.openings}
                    if any(eid in wall_or_op_ids for eid in (getattr(op, "entity_ids", None) or [])):
                        walls_touched = True
            res = dispatcher.dispatch(cur_doc, [op], recompute_associativity=False, refresh_topology=False)
            cur_doc = res.document
            created_ids.extend(res.created_ids)
            modified_ids.extend(res.modified_ids)
            deleted_ids.extend(res.deleted_ids)
            dirty_ids.update(res.created_ids)
            dirty_ids.update(res.modified_ids)
            dirty_ids.update(res.deleted_ids)

    if (
        {w.entity_id: w.model_dump(mode="json") for w in cur_doc.walls} != before_walls
        or {o.entity_id: o.model_dump(mode="json") for o in cur_doc.openings} != before_openings
    ):
        walls_touched = True

    if refresh_topology and walls_touched:
        evaluate_document_topology(cur_doc)
        for rm in cur_doc.rooms:
            dirty_ids.add(rm.entity_id)
            dirty_ids.add(rm.room_id)
    assoc_updated: list[str] = []
    if recompute_associativity and dirty_ids:
        assoc_updated = recompute_dependents(cur_doc, dirty_ids=dirty_ids)

    after_entities = {e.entity_id: e.model_dump(mode="json") for e in cur_doc.entities}
    after_walls = {w.entity_id: w.model_dump(mode="json") for w in cur_doc.walls}
    after_openings = {o.entity_id: o.model_dump(mode="json") for o in cur_doc.openings}
    after_rooms = [r.model_dump(mode="json") for r in cur_doc.rooms]
    after_constraints = {c.constraint_id: c.model_dump(mode="json") for c in cur_doc.constraints}
    after_layers = {ly.id: ly.model_dump(mode="json") for ly in cur_doc.layers}

    ent_add, ent_rem, ent_ufwd, ent_uinv = _diff_maps(before_entities, after_entities)
    wal_add, wal_rem, wal_ufwd, wal_uinv = _diff_maps(before_walls, after_walls)
    opn_add, opn_rem, opn_ufwd, opn_uinv = _diff_maps(before_openings, after_openings)
    con_add, con_rem, _, _ = _diff_maps(before_constraints, after_constraints)
    lay_add, lay_rem, lay_ufwd, lay_uinv = _diff_maps(before_layers, after_layers)
    rooms_changed = before_rooms != after_rooms

    forward = OperationPatch(
        added_entities=ent_add,
        removed_entities=ent_rem,
        updated_entities=ent_ufwd,
        added_walls=wal_add,
        removed_walls=wal_rem,
        updated_walls=wal_ufwd,
        added_openings=opn_add,
        removed_openings=opn_rem,
        updated_openings=opn_ufwd,
        rooms_before=before_rooms if rooms_changed else None,
        rooms_after=after_rooms if rooms_changed else None,
        added_constraints=con_add,
        removed_constraints=con_rem,
        added_layers=lay_add,
        removed_layers=lay_rem,
        updated_layers=lay_ufwd,
    )
    inverse = OperationPatch(
        added_entities=ent_rem,
        removed_entities=ent_add,
        updated_entities=ent_uinv,
        added_walls=wal_rem,
        removed_walls=wal_add,
        updated_walls=wal_uinv,
        added_openings=opn_rem,
        removed_openings=opn_add,
        updated_openings=opn_uinv,
        rooms_before=after_rooms if rooms_changed else None,
        rooms_after=before_rooms if rooms_changed else None,
        added_constraints=con_rem,
        removed_constraints=con_add,
        added_layers=lay_rem,
        removed_layers=lay_add,
        updated_layers=lay_uinv,
    )

    class _DispatchResult:
        def __init__(self) -> None:
            self.document = cur_doc
            self.applied_count = len(ops)
            self.created_ids = created_ids
            self.modified_ids = sorted(set(modified_ids))
            self.deleted_ids = deleted_ids
            self.associative_updated_ids = assoc_updated
            self.forward_patch = forward
            self.inverse_patch = inverse

    return _DispatchResult()


def build_federated_2d_underlay(
    db: Session,
    project_id: int,
    studio_id: StudioLiteral,
) -> dict[str, Any]:
    """Project the other 3 studios' published 3D components as read-only snap-able 2D primitives."""
    from app.services.studios.federated_bim_service import classify_component_owner, get_element_uid

    resolved_studio = _validate_studio_id(studio_id)
    head = db.get(ProjectHead, project_id, populate_existing=True)
    head_rev = (
        db.get(ModelRevision, head.head_revision_id, populate_existing=True)
        if (head is not None and head.head_revision_id is not None)
        else None
    )

    components: list[dict[str, Any]] = []
    seen_studios_in_head: set[str] = set()
    if head_rev is not None and isinstance(head_rev.document_json, dict):
        for comp in head_rev.document_json.get("components") or []:
            if not isinstance(comp, dict) or comp.get("visible", True) is False:
                continue
            owner = classify_component_owner(comp)
            seen_studios_in_head.add(owner)
            if owner != resolved_studio:
                components.append(comp)

    # Also include published/approved StudioWorkingModels for studios not yet merged into head_rev
    swms = (
        db.query(StudioWorkingModel)
        .filter(
            StudioWorkingModel.project_id == project_id,
            StudioWorkingModel.studio_id != resolved_studio,
            StudioWorkingModel.status.in_(("published", "approved")),
        )
        .all()
    )
    for swm in swms:
        if swm.studio_id in seen_studios_in_head:
            continue
        doc_json = swm.authoritative_doc_json if isinstance(swm.authoritative_doc_json, dict) else {}
        for comp in doc_json.get("components") or []:
            if isinstance(comp, dict) and comp.get("visible", True) is not False:
                components.append(comp)

    layer_prefix_map = {"architecture": "A", "structural": "S", "mepf": "M", "civil": "C"}
    items: list[dict[str, Any]] = []
    for idx, comp in enumerate(components):
        owner = classify_component_owner(comp)
        if owner == resolved_studio:
            continue
        uid = get_element_uid(comp)
        comp_id = str(comp.get("id") or uid or f"fed-{idx}")
        name = str(comp.get("name") or comp_id)
        cat_id = str(comp.get("catalog_id") or "").lower()
        cat_kind = str(comp.get("category") or "").lower()
        variant_id = str(comp.get("variant_id") or "").lower()
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
        xform = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
        pos = xform.get("position") or geom.get("position") or [0.0, 0.0, 0.0]
        size = geom.get("size") or [1.0, 1.0, 1.0]
        rot = xform.get("rotation_deg") or geom.get("rotation_deg") or [0.0, 0.0, 0.0]
        scale = xform.get("scale") or geom.get("scale") or [1.0, 1.0, 1.0]
        scx = abs(float(scale[0])) if len(scale) >= 1 and float(scale[0]) != 0.0 else 1.0
        scy = abs(float(scale[1])) if len(scale) >= 2 and float(scale[1]) != 0.0 else 1.0
        px = round(float(pos[0]) if len(pos) >= 1 else 0.0, 4)
        py = round(float(pos[1]) if len(pos) >= 2 else 0.0, 4)
        sx = max(0.05, (float(size[0]) if len(size) >= 1 else 1.0) * scx)
        sy = max(0.05, (float(size[1]) if len(size) >= 2 else 1.0) * scy)
        yaw = float(rot[2]) if len(rot) >= 3 else 0.0
        layer_name = f"{layer_prefix_map.get(owner, '0')}-UNDERLAY"
        shape = str(geom.get("shape") or geom.get("kind") or "").lower()

        base_item: dict[str, Any] = {
            "id": comp_id,
            "element_uid": uid,
            "owner_studio": owner,
            "name": name,
            "layer": layer_name,
            "editable": False,
        }

        pts_xy = meta.get("points_xy")
        if isinstance(pts_xy, list) and len(pts_xy) >= 2:
            verts = [{"x": round(float(p[0]), 4), "y": round(float(p[1]), 4), "bulge": 0.0} for p in pts_xy]
            base_item.update({
                "kind": "polyline",
                "vertices": verts,
                "closed": bool(meta.get("closed", False)),
                "snap_points": [[v["x"], v["y"]] for v in verts],
            })
        elif shape == "cylinder" or "cir" in variant_id or any(tok in cat_kind for tok in ("manhole", "riser", "borehole")):
            r = round(max(0.08, 0.5 * max(sx, sy)), 4)
            base_item.update({
                "kind": "circle",
                "center": [px, py],
                "radius_m": r,
                "snap_points": [[px, py], [round(px + r, 4), py], [round(px - r, 4), py], [px, round(py + r, 4)], [px, round(py - r, 4)]],
            })
        elif "wall" in cat_id or "wall" in cat_kind:
            rad = math.radians(yaw)
            hx, hy = 0.5 * sx * math.cos(rad), 0.5 * sx * math.sin(rad)
            p0 = [round(px - hx, 4), round(py - hy, 4)]
            p1 = [round(px + hx, 4), round(py + hy, 4)]
            base_item.update({
                "kind": "wall",
                "start": p0,
                "end": p1,
                "snap_points": [p0, p1, [px, py]],
            })
        elif (
            sx > max(sy, 0.05) * 1.8
            or any(tok in cat_id for tok in ("beam", "duct", "pipe", "tray", "girder", "pavement"))
        ):
            rad = math.radians(yaw)
            hx, hy = 0.5 * sx * math.cos(rad), 0.5 * sx * math.sin(rad)
            p0 = [round(px - hx, 4), round(py - hy, 4)]
            p1 = [round(px + hx, 4), round(py + hy, 4)]
            base_item.update({
                "kind": "line",
                "start": p0,
                "end": p1,
                "snap_points": [p0, p1, [px, py]],
            })
        elif abs(yaw % 90.0) < 1e-3:
            w, h = (sy, sx) if abs((yaw % 180.0) - 90.0) < 1e-3 else (sx, sy)
            x0, y0 = round(px - 0.5 * w, 4), round(py - 0.5 * h, 4)
            x1, y1 = round(px + 0.5 * w, 4), round(py + 0.5 * h, 4)
            base_item.update({
                "kind": "rect",
                "x": x0,
                "y": y0,
                "width": round(w, 4),
                "height": round(h, 4),
                "center": [px, py],
                "snap_points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [px, py]],
            })
        else:
            rad = math.radians(yaw)
            c, s = math.cos(rad), math.sin(rad)
            hw, hh = 0.5 * sx, 0.5 * sy
            corners = [
                (px + dx * c - dy * s, py + dx * s + dy * c)
                for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
            ]
            verts = [{"x": round(cx, 4), "y": round(cy, 4), "bulge": 0.0} for cx, cy in corners]
            base_item.update({
                "kind": "polyline",
                "vertices": verts,
                "closed": True,
                "snap_points": [[v["x"], v["y"]] for v in verts] + [[px, py]],
            })
        items.append(base_item)

    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "federated_revision_id": head_rev.id if head_rev is not None else None,
        "items": items,
    }


class Cad2DService:
    """Authoritative 2D CAD collaboration & CAS service."""

    def get_document(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        require_cad_access(db, project_id, user_id, min_role="viewer", studio_id=resolved_studio)
        state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
        locks = list_active_locks(db, project_id, studio_id=resolved_studio)
        return {
            "project_id": project_id,
            "studio_id": resolved_studio,
            "scenario_id": state["scenario_id"],
            "revision_id": state["revision_id"],
            "journal_seq": state["journal_seq"],
            "blob_sha256": state["blob_sha256"],
            "cad_etag": state["cad_etag"],
            "head_etag": state["head_etag"],
            "drift_detected": state["drift_detected"],
            "locks": locks,
            "document": state["document"].model_dump(mode="json"),
        }

    def get_federated_underlay(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        require_cad_access(db, project_id, user_id, min_role="viewer", studio_id=resolved_studio)
        return build_federated_2d_underlay(db, project_id, resolved_studio)  # type: ignore[arg-type]

    def apply_commands(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        commands: list[dict[str, Any]],
        if_match: str | None,
        command_id: str | None = None,
        recompute_associativity: bool = True,
        refresh_topology: bool = False,
        studio_id: str = "architecture",
        commit: bool = True,
        emit_event: bool = True,
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, role, _ = require_cad_access(
            db, project_id, user_id, min_role="reviewer", studio_id=resolved_studio
        )
        lock_project(db, project.id)

        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.commands")

        eff_cmd_id = (command_id or "").strip() or f"cadcmd-{uuid.uuid4().hex[:16]}"
        payload_hash = canonical_hash({"action": "commands", "studio_id": resolved_studio, "commands": commands})
        replay = _check_cad_idempotency(
            db,
            project_id=project.id,
            actor_id=user_id,
            command_id=command_id,
            payload_hash=payload_hash,
            studio_id=resolved_studio,
        )
        if replay is not None:
            replay_doc = _load_blob_doc(db, project.id, replay.result_blob_sha256)
            return {
                "project_id": project.id,
                "studio_id": resolved_studio,
                "journal_seq": int(replay.journal_seq),
                "cad_etag": replay.cad_etag,
                "blob_sha256": replay.result_blob_sha256,
                "applied_count": len(commands),
                "created_ids": [],
                "modified_ids": [],
                "deleted_ids": [],
                "associative_updated_ids": [],
                "idempotent_replay": True,
                "document": replay_doc.model_dump(mode="json"),
            }

        cur_doc: CadDocumentV1 = state["document"]
        expanded_ops = expand_ops_for_rbac(cur_doc, commands)
        touched_entities, touched_layers, touched_sheets = check_command_rbac(
            cur_doc, role=role, ops=expanded_ops, studio_id=resolved_studio
        )
        touched_uids = collect_element_uids(cur_doc, touched_entities)
        assert_no_foreign_locks(
            db,
            project_id=project.id,
            studio_id=resolved_studio,
            user_id=user_id,
            entity_ids=touched_entities,
            layer_ids=touched_layers,
            sheet_ids=touched_sheets,
            element_uids=touched_uids,
        )

        try:
            dispatch_res = _dispatch_commands_with_discipline(
                cur_doc,
                expanded_ops,
                recompute_associativity=recompute_associativity,
                refresh_topology=refresh_topology,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "CAD2D_COMMAND_INVALID", "message": str(exc)},
            ) from exc

        next_doc = dispatch_res.document
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=eff_cmd_id,
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={
                "action": "commands",
                "payload_hash": payload_hash,
                "ops": [op.model_dump(mode="json") for op in expanded_ops],
                "forward_patch": dispatch_res.forward_patch.model_dump(mode="json"),
            },
            inverse_payload=dispatch_res.inverse_patch.model_dump(mode="json"),
            event_summary={
                "action": "commands",
                "created_ids": dispatch_res.created_ids,
                "modified_ids": dispatch_res.modified_ids,
                "deleted_ids": dispatch_res.deleted_ids,
            },
            studio_id=resolved_studio,
            commit=commit,
            emit_event=emit_event,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "applied_count": dispatch_res.applied_count,
            "created_ids": dispatch_res.created_ids,
            "modified_ids": dispatch_res.modified_ids,
            "deleted_ids": dispatch_res.deleted_ids,
            "associative_updated_ids": dispatch_res.associative_updated_ids,
            "document": next_doc.model_dump(mode="json"),
        }

    def undo(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        if_match: str | None,
        command_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.undo")

        rows = (
            db.query(CadCommandJournal)
            .filter(
                CadCommandJournal.project_id == project.id,
                CadCommandJournal.studio_id == resolved_studio,
            )
            .order_by(CadCommandJournal.journal_seq.asc())
            .all()
        )
        undo_stack, _ = _compute_undo_redo_stacks(rows)
        if not undo_stack:
            raise HTTPException(
                status_code=409,
                detail={"code": "NOTHING_TO_UNDO", "message": "No reversible CAD 2D command to undo."},
            )

        target_row = undo_stack[-1]
        cur_doc: CadDocumentV1 = state["document"]
        inv = target_row.inverse_patch_json if isinstance(target_row.inverse_patch_json, dict) else {}
        if inv.get("kind") == "snapshot_restore" and inv.get("before_blob_sha256"):
            next_doc = _load_blob_doc(db, project.id, str(inv["before_blob_sha256"]))
            forward_patch_payload = {"kind": "snapshot_restore", "after_blob_sha256": target_row.result_blob_sha256}
        else:
            next_doc = CadCommandDispatcher().apply_patch(cur_doc, inv)
            forward_patch_payload = (
                (target_row.ops_json or {}).get("forward_patch")
                if isinstance(target_row.ops_json, dict)
                else {}
            ) or {}

        eff_cmd_id = (command_id or "").strip() or f"cadundo-{uuid.uuid4().hex[:16]}"
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=eff_cmd_id,
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "undo", "target_seq": int(target_row.journal_seq), "forward_patch": forward_patch_payload},
            inverse_payload=forward_patch_payload,
            event_summary={"action": "undo", "undone_seq": int(target_row.journal_seq)},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "undone_seq": int(target_row.journal_seq),
            "document": next_doc.model_dump(mode="json"),
        }

    def redo(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        if_match: str | None,
        command_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.redo")

        rows = (
            db.query(CadCommandJournal)
            .filter(
                CadCommandJournal.project_id == project.id,
                CadCommandJournal.studio_id == resolved_studio,
            )
            .order_by(CadCommandJournal.journal_seq.asc())
            .all()
        )
        _, redo_stack = _compute_undo_redo_stacks(rows)
        if not redo_stack:
            raise HTTPException(
                status_code=409,
                detail={"code": "NOTHING_TO_REDO", "message": "No undone CAD 2D command to redo."},
            )

        target_row = redo_stack[-1]
        cur_doc: CadDocumentV1 = state["document"]
        t_ops = target_row.ops_json if isinstance(target_row.ops_json, dict) else {}
        t_inv = target_row.inverse_patch_json if isinstance(target_row.inverse_patch_json, dict) else {}
        if t_inv.get("kind") == "snapshot_restore":
            next_doc = _load_blob_doc(db, project.id, target_row.result_blob_sha256)
        else:
            fwd = t_ops.get("forward_patch") or {}
            next_doc = CadCommandDispatcher().apply_patch(cur_doc, fwd)

        eff_cmd_id = (command_id or "").strip() or f"cadredo-{uuid.uuid4().hex[:16]}"
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=eff_cmd_id,
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "redo", "target_seq": int(target_row.journal_seq)},
            inverse_payload=t_inv,
            event_summary={"action": "redo", "redone_seq": int(target_row.journal_seq)},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "redone_seq": int(target_row.journal_seq),
            "document": next_doc.model_dump(mode="json"),
        }

    def checkpoint(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        if_match: str | None,
        prompt: str | None = None,
        command_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)

        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.checkpoint")

        cad_doc: CadDocumentV1 = state["document"]
        verification = verify_cad_sheet_geometry(cad_doc)
        if not verification["passed"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CAD2D_VERIFICATION_FAILED",
                    "message": "; ".join(verification["errors"]) or "2D CAD sheet verification failed.",
                    "verification": verification,
                },
            )

        scenario, head = _ensure_scenario_and_head(db, project)
        blob_sha, _ = _ensure_blob(db, project.id, cad_doc)

        head_rev = state["head_rev"]
        if head_rev is not None and isinstance(head_rev.document_json, dict):
            doc_3d = deepcopy(head_rev.document_json)
        else:
            doc_3d = {
                "schema_version": 1,
                "project_id": project.id,
                "scenario_id": scenario.id,
                "project_type": project.project_type,
                "units": getattr(project, "units", None) or "metric",
                "origin": {
                    "lng": float(getattr(project, "origin_lng", None) if getattr(project, "origin_lng", None) is not None else (getattr(project, "center_lng", None) or 0.0)),
                    "lat": float(getattr(project, "origin_lat", None) if getattr(project, "origin_lat", None) is not None else (getattr(project, "center_lat", None) or 0.0)),
                    "elevation_m": float(getattr(project, "offset_h_m", None) or 0.0),
                    "heading_deg": 0.0,
                },
                "generator_parameters": {},
                "components": [],
                "metadata": {
                    "source": "cad2d_checkpoint",
                    "frame": "local_enu_meters",
                },
            }

        doc_3d.setdefault("metadata", {})["cad_2d_ref"] = {
            "studio_id": resolved_studio,
            "blob_sha256": blob_sha,
            "journal_seq": state["journal_seq"],
            "cad_etag": state["cad_etag"],
        }

        has_3d_components = len(doc_3d.get("components") or []) > 0
        bim_qa_mode = "enforce" if has_3d_components else "none"
        qa_bypass_reason = None if has_3d_components else "2d_only_cad_checkpoint_verified_by_2d_verifier"

        commit_res = ProjectCommandService().commit_external_revision(
            db,
            project_id=project.id,
            scenario_id=scenario.id,
            actor_id=user_id,
            document=doc_3d,
            source="cad2d_checkpoint",
            action="cad2d_checkpoint",
            event_type="cad2d.checkpoint_committed",
            prompt=prompt or f"CAD 2D checkpoint ({resolved_studio})",
            studio_id=resolved_studio,
            min_role="editor",
            command_id=command_id,
            if_match=head.head_etag if head.head_etag else '"rev-0-empty"',
            allow_in_collaborative_mode=True,
            preserve_pipeline_metadata=True,
            normalize_document=True,
            validate_doc=True,
            bim_qa_mode=bim_qa_mode,
            qa_bypass_reason=qa_bypass_reason,
            event_payload={
                "studio_id": resolved_studio,
                "blob_sha256": blob_sha,
                "journal_seq": state["journal_seq"],
                "cad_etag": state["cad_etag"],
            },
            commit=True,
        )

        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "scenario_id": scenario.id,
            "revision_id": commit_res.revision.id,
            "revision_number": commit_res.revision.revision_number,
            "head_etag": commit_res.etag,
            "cad_etag": state["cad_etag"],
            "journal_seq": state["journal_seq"],
            "blob_sha256": blob_sha,
            "bim_qa_mode": bim_qa_mode,
            "verification": verification,
            "drift_detected": False,
        }

    def reconcile_head(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        mode: Literal["restore_2d_to_revision", "advance_revision_to_2d"],
        if_match: str | None,
        command_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.reconcile_head")

        if mode == "advance_revision_to_2d":
            res = self.checkpoint(
                db,
                project_id,
                user_id,
                if_match=if_match,
                prompt="Reconcile 3D head to 2D CAD cursor",
                command_id=command_id,
                studio_id=resolved_studio,
            )
            res["mode"] = mode
            res["document"] = state["document"].model_dump(mode="json")
            return res

        if mode != "restore_2d_to_revision":
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_RECONCILE_MODE", "message": f"Unsupported mode '{mode}'."},
            )

        head_rev = state["head_rev"]
        if head_rev is None or not isinstance(head_rev.document_json, dict):
            target_doc = CadDocumentV1(studio_id=resolved_studio)  # type: ignore[arg-type]
            ref_seq = 0
        else:
            cad_ref = (head_rev.document_json.get("metadata") or {}).get("cad_2d_ref")
            if isinstance(cad_ref, dict) and cad_ref.get("blob_sha256"):
                target_doc = _load_blob_doc(db, project.id, str(cad_ref["blob_sha256"]))
                ref_seq = int(cad_ref.get("journal_seq") or 0)
            else:
                target_doc = CadDocumentV1(studio_id=resolved_studio)  # type: ignore[arg-type]
                ref_seq = 0

        eff_cmd_id = (command_id or "").strip() or f"cadreconcile-{uuid.uuid4().hex[:16]}"
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=eff_cmd_id,
            base_doc=state["document"],
            base_sha=state["blob_sha256"],
            next_doc=target_doc,
            cur_seq=state["journal_seq"],
            ops_payload={
                "action": "reconcile_restore",
                "reconciled_revision_id": head_rev.id if head_rev else None,
                "restored_ref_seq": ref_seq,
            },
            inverse_payload={
                "kind": "snapshot_restore",
                "before_blob_sha256": state["blob_sha256"],
            },
            event_summary={
                "action": "reconcile_restore",
                "reconciled_revision_id": head_rev.id if head_rev else None,
            },
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "scenario_id": state["scenario_id"],
            "revision_id": head_rev.id if head_rev else None,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "head_etag": state["head_etag"],
            "blob_sha256": next_sha,
            "mode": mode,
            "drift_detected": False,
            "document": target_doc.model_dump(mode="json"),
        }

    def upsert_sheet(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        sheet_id: str,
        payload: dict[str, Any],
        if_match: str | None,
        studio_id: str = "architecture",
        commit: bool = True,
        emit_event: bool = True,
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, role, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope=f"cad2d.sheet.{sheet_id}")

        cur_doc: CadDocumentV1 = state["document"]
        next_doc = cur_doc.model_copy(deep=True)
        existing_idx = next((i for i, s in enumerate(next_doc.sheets) if s.sheet_id == sheet_id), None)
        existing_sheet = next_doc.sheets[existing_idx] if existing_idx is not None else None

        requested_frozen = payload.get("frozen")
        if role != "owner":
            if existing_sheet is not None and existing_sheet.frozen:
                raise HTTPException(
                    status_code=403,
                    detail={"code": "SHEET_FROZEN", "message": f"Sheet '{sheet_id}' is frozen; only owner may modify it."},
                )
            if requested_frozen is True or (existing_sheet is not None and requested_frozen is not None and bool(requested_frozen) != bool(existing_sheet.frozen)):
                raise HTTPException(
                    status_code=403,
                    detail={"code": "OWNER_REQUIRED_FOR_SHEET_FREEZE", "message": "Only the project owner may freeze or unfreeze sheets."},
                )

        assert_no_foreign_locks(
            db, project_id=project.id, studio_id=resolved_studio, user_id=user_id, sheet_ids=[sheet_id]
        )

        merged = existing_sheet.model_dump() if existing_sheet is not None else {"sheet_id": sheet_id, "title": f"Sheet {sheet_id}"}
        merged.update({k: v for k, v in payload.items() if k != "activate"})
        merged["sheet_id"] = sheet_id
        try:
            spec = CadSheetSpec.model_validate(merged)
        except Exception as exc:
            raise HTTPException(status_code=422, detail={"code": "INVALID_SHEET_SPEC", "message": str(exc)}) from exc

        if existing_idx is not None:
            next_doc.sheets[existing_idx] = spec
        else:
            next_doc.sheets.append(spec)
        if payload.get("activate"):
            next_doc.active_sheet_id = sheet_id

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadsheet-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "upsert_sheet", "sheet_id": sheet_id},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "upsert_sheet", "sheet_id": sheet_id},
            studio_id=resolved_studio,
            commit=commit,
            emit_event=emit_event,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "sheet": spec.model_dump(mode="json"),
            "document": next_doc.model_dump(mode="json"),
        }

    def delete_sheet(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        sheet_id: str,
        if_match: str | None,
        studio_id: str = "architecture",
        commit: bool = True,
        emit_event: bool = True,
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, role, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope=f"cad2d.sheet.{sheet_id}")

        cur_doc: CadDocumentV1 = state["document"]
        target = next((s for s in cur_doc.sheets if s.sheet_id == sheet_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail={"code": "SHEET_NOT_FOUND", "message": f"Sheet '{sheet_id}' not found."})
        if target.frozen and role != "owner":
            raise HTTPException(status_code=403, detail={"code": "SHEET_FROZEN", "message": f"Sheet '{sheet_id}' is frozen."})
        if len(cur_doc.sheets) <= 1:
            raise HTTPException(status_code=422, detail={"code": "LAST_SHEET_CANNOT_BE_DELETED", "message": "Document must retain at least one sheet."})

        assert_no_foreign_locks(
            db, project_id=project.id, studio_id=resolved_studio, user_id=user_id, sheet_ids=[sheet_id]
        )

        next_doc = cur_doc.model_copy(deep=True)
        next_doc.sheets = [s for s in next_doc.sheets if s.sheet_id != sheet_id]
        if next_doc.active_sheet_id == sheet_id:
            next_doc.active_sheet_id = next_doc.sheets[0].sheet_id

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadsheetdel-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "delete_sheet", "sheet_id": sheet_id},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "delete_sheet", "sheet_id": sheet_id},
            studio_id=resolved_studio,
            commit=commit,
            emit_event=emit_event,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "deleted_sheet_id": sheet_id,
            "document": next_doc.model_dump(mode="json"),
        }

    def attach_xref(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        payload: dict[str, Any],
        if_match: str | None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.xrefs.attach")

        xref_id = str(payload.get("xref_id") or new_entity_id("xref"))
        mode = str(payload.get("mode") or "overlay")
        if mode not in ("overlay", "attach"):
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_XREF_MODE", "message": "Attach mode must be 'overlay' or 'attach'; use /bind for binding."},
            )
        source_kind = str(payload.get("source_kind") or "project_sheet")
        source_ref_id = str(payload.get("source_ref_id") or "")
        pinned_sha256 = str(payload.get("pinned_sha256") or hashlib.sha256(f"{source_kind}:{source_ref_id}".encode("utf-8")).hexdigest())
        offset_xy = tuple(payload.get("offset_xy") or (0.0, 0.0))
        rotation_deg = float(payload.get("rotation_deg") or 0.0)
        scale = float(payload.get("scale") or 1.0)
        layer_overrides = dict(payload.get("layer_overrides") or {})

        spec = CadXrefSpec(
            xref_id=xref_id,
            mode=mode,  # type: ignore[arg-type]
            source_kind=source_kind,
            source_ref_id=source_ref_id,
            pinned_sha256=pinned_sha256,
            offset_xy=(float(offset_xy[0]), float(offset_xy[1])),
            rotation_deg=rotation_deg,
            scale=scale,
            layer_overrides=layer_overrides,
        )

        existing_ref = (
            db.query(CadExternalRef)
            .filter(
                CadExternalRef.project_id == project.id,
                CadExternalRef.studio_id == resolved_studio,
                CadExternalRef.xref_id == xref_id,
            )
            .first()
        )
        transform_json = {"offset_xy": list(spec.offset_xy), "rotation_deg": spec.rotation_deg, "scale": spec.scale}
        if existing_ref is None:
            existing_ref = CadExternalRef(
                project_id=project.id,
                studio_id=resolved_studio,
                xref_id=xref_id,
                mode=spec.mode,
                source_kind=spec.source_kind,
                source_ref_id=spec.source_ref_id,
                pinned_sha256=spec.pinned_sha256,
                transform_json=transform_json,
                layer_overrides_json=spec.layer_overrides,
                status="active",
            )
            db.add(existing_ref)
        else:
            existing_ref.mode = spec.mode
            existing_ref.source_kind = spec.source_kind
            existing_ref.source_ref_id = spec.source_ref_id
            existing_ref.pinned_sha256 = spec.pinned_sha256
            existing_ref.transform_json = transform_json
            existing_ref.layer_overrides_json = spec.layer_overrides
            existing_ref.status = "active"

        cur_doc: CadDocumentV1 = state["document"]
        next_doc = cur_doc.model_copy(deep=True)
        next_doc.xrefs = [x for x in next_doc.xrefs if x.xref_id != xref_id]
        next_doc.xrefs.append(spec)

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadxref-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "xref_attach", "xref_id": xref_id},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "xref_attach", "xref_id": xref_id},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "xref": spec.model_dump(mode="json"),
            "document": next_doc.model_dump(mode="json"),
        }

    def bind_xref(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        xref_id: str,
        if_match: str | None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="owner", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope=f"cad2d.xrefs.bind.{xref_id}")

        ref_row = (
            db.query(CadExternalRef)
            .filter(
                CadExternalRef.project_id == project.id,
                CadExternalRef.studio_id == resolved_studio,
                CadExternalRef.xref_id == xref_id,
            )
            .first()
        )
        cur_doc: CadDocumentV1 = state["document"]
        next_doc = cur_doc.model_copy(deep=True)
        doc_xref = next((x for x in next_doc.xrefs if x.xref_id == xref_id), None)
        if ref_row is None and doc_xref is None:
            raise HTTPException(status_code=404, detail={"code": "XREF_NOT_FOUND", "message": f"XREF '{xref_id}' not found."})

        if ref_row is not None:
            ref_row.mode = "bind"
            ref_row.status = "bound"
        if doc_xref is not None:
            doc_xref.mode = "bind"

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadxrefbind-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "xref_bind", "xref_id": xref_id},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "xref_bind", "xref_id": xref_id},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "xref_id": xref_id,
            "mode": "bind",
            "status": "bound",
            "document": next_doc.model_dump(mode="json"),
        }

    def calibrate_underlay(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        underlay_id: str | None,
        pts_src: list[tuple[float, float]],
        pts_dst: list[tuple[float, float]],
        if_match: str | None,
        studio_id: str = "architecture",
        commit: bool = True,
        emit_event: bool = True,
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.underlays.calibrate")

        if len(pts_src) != 2 or len(pts_dst) != 2:
            raise HTTPException(
                status_code=422,
                detail={"code": "CALIBRATION_POINTS_INVALID", "message": "2-point calibration requires exactly 2 source and 2 destination points."},
            )
        (sx0, sy0), (sx1, sy1) = pts_src
        (dx0, dy0), (dx1, dy1) = pts_dst
        vsx, vsy = sx1 - sx0, sy1 - sy0
        vdx, vdy = dx1 - dx0, dy1 - dy0
        len_src = math.hypot(vsx, vsy)
        len_dst = math.hypot(vdx, vdy)
        if len_src <= 1e-9 or len_dst <= 1e-9:
            raise HTTPException(
                status_code=422,
                detail={"code": "DEGENERATE_CALIBRATION_BASELINE", "message": "Calibration points must be distinct."},
            )

        scale = len_dst / len_src
        angle_rad = math.atan2(vdy, vdx) - math.atan2(vsy, vsx)
        rotation_deg = math.degrees(angle_rad)
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)
        rx = scale * (cos_a * sx0 - sin_a * sy0)
        ry = scale * (sin_a * sx0 + cos_a * sy0)
        origin_xy = (dx0 - rx, dy0 - ry)

        cur_doc: CadDocumentV1 = state["document"]
        next_doc = cur_doc.model_copy(deep=True)
        uid = underlay_id or (next_doc.underlays[0].underlay_id if next_doc.underlays else new_entity_id("ul"))
        target_ul = next((u for u in next_doc.underlays if u.underlay_id == uid), None)
        if target_ul is None:
            target_ul = UnderlayRef2D(
                underlay_id=uid,
                source_kind="pdf",
                origin_xy=origin_xy,
                scale=scale,
                rotation_deg=rotation_deg,
                calibration_pts_src=list(pts_src),
                calibration_pts_dst=list(pts_dst),
            )
            next_doc.underlays.append(target_ul)
        else:
            target_ul.origin_xy = origin_xy
            target_ul.scale = scale
            target_ul.rotation_deg = rotation_deg
            target_ul.calibration_pts_src = list(pts_src)
            target_ul.calibration_pts_dst = list(pts_dst)

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadcal-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "calibrate_underlay", "underlay_id": uid},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "calibrate_underlay", "underlay_id": uid, "scale": scale, "rotation_deg": rotation_deg},
            studio_id=resolved_studio,
            commit=commit,
            emit_event=emit_event,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "underlay": target_ul.model_dump(mode="json"),
            "transform": {
                "origin_xy": list(origin_xy),
                "scale": scale,
                "rotation_deg": rotation_deg,
            },
            "document": next_doc.model_dump(mode="json"),
        }

    def wasm_bridge_diff(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        dxf_text: str,
        apply: bool = True,
        if_match: str | None,
        command_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, role, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.wasm_bridge.diff")

        cur_doc: CadDocumentV1 = state["document"]
        try:
            ops = diff_dxf_against_kernel(dxf_text, cur_doc)
        except Exception as exc:
            raise HTTPException(status_code=422, detail={"code": "INVALID_DXF_DIFF", "message": str(exc)}) from exc

        serialized_ops = [op.model_dump(mode="json") for op in ops]
        if not apply or not ops:
            return {
                "project_id": project.id,
                "studio_id": resolved_studio,
                "journal_seq": state["journal_seq"],
                "cad_etag": state["cad_etag"],
                "blob_sha256": state["blob_sha256"],
                "op_count": len(serialized_ops),
                "ops": serialized_ops,
                "applied": False,
                "document": cur_doc.model_dump(mode="json"),
            }

        touched_entities, touched_layers, touched_sheets = check_command_rbac(
            cur_doc, role=role, ops=ops, studio_id=resolved_studio
        )
        assert_no_foreign_locks(
            db,
            project_id=project.id,
            studio_id=resolved_studio,
            user_id=user_id,
            entity_ids=touched_entities,
            layer_ids=touched_layers,
            sheet_ids=touched_sheets,
            element_uids=collect_element_uids(cur_doc, touched_entities),
        )
        dispatch_res = CadCommandDispatcher().dispatch(cur_doc, ops)
        next_doc = dispatch_res.document
        eff_cmd_id = (command_id or "").strip() or f"cadwasm-{uuid.uuid4().hex[:16]}"
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=eff_cmd_id,
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={
                "action": "wasm_bridge_diff",
                "ops": serialized_ops,
                "forward_patch": dispatch_res.forward_patch.model_dump(mode="json"),
            },
            inverse_payload=dispatch_res.inverse_patch.model_dump(mode="json"),
            event_summary={"action": "wasm_bridge_diff", "op_count": len(serialized_ops)},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "op_count": len(serialized_ops),
            "ops": serialized_ops,
            "applied": True,
            "document": next_doc.model_dump(mode="json"),
        }

    def import_file(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        raw_bytes: bytes,
        filename: str,
        if_match: str | None,
        mode: str = "merge",
        trace_pdf_vectors: bool = True,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.import")

        if not raw_bytes:
            raise HTTPException(status_code=422, detail={"code": "EMPTY_FILE", "message": "Uploaded CAD import file is empty."})
        if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "ATTACHMENT_TOO_LARGE",
                    "message": f"Import exceeds maximum allowed size of {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB.",
                },
            )

        try:
            summary = ingest_attachment(raw_bytes, filename=filename, user_id=user_id, project_id=project.id)
        except AttachmentRejectedError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc

        if summary.quarantined:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "IMPORT_QUARANTINED",
                    "message": summary.quarantine_reason or "Uploaded file failed validation.",
                    "ingestion_summary": summary.model_dump(mode="json"),
                },
            )

        cur_doc: CadDocumentV1 = state["document"]
        next_doc = cur_doc.model_copy(deep=True)
        extracted_info: dict[str, Any] = {}

        ext = Path(filename).suffix.lower()
        if ext == ".dxf":
            imported_doc = import_from_dxf(raw_bytes, base_doc=cur_doc)
            imported_doc.studio_id = resolved_studio  # type: ignore[assignment]
            if mode == "replace":
                next_doc = imported_doc
            else:
                existing_eids = {e.entity_id for e in next_doc.entities}
                for ent in imported_doc.entities:
                    if ent.entity_id not in existing_eids:
                        next_doc.entities.append(ent)
                existing_wids = {w.entity_id for w in next_doc.walls}
                for w in imported_doc.walls:
                    if w.entity_id not in existing_wids:
                        next_doc.walls.append(w)
                existing_oids = {o.entity_id for o in next_doc.openings}
                for op in imported_doc.openings:
                    if op.entity_id not in existing_oids:
                        next_doc.openings.append(op)
            extracted_info = {
                "imported_entities": len(imported_doc.entities),
                "imported_walls": len(imported_doc.walls),
                "imported_openings": len(imported_doc.openings),
            }
        elif ext == ".pdf":
            xref_layer_prefix = {"architecture": "A", "structural": "S", "mepf": "M", "civil": "C"}.get(resolved_studio, "A")
            vec_res = extract_pdf_vector_underlay(
                raw_bytes,
                layer=f"{xref_layer_prefix}-XREF",
                sheet_id=next_doc.active_sheet_id,
                source_tag=summary.sha256[:12],
            )
            ul = UnderlayRef2D(
                underlay_id=new_entity_id("ul"),
                source_kind="pdf",
                source_ref=summary.attachment_id,
                xdata={"bbox": list(vec_res["bbox"]), "path_count": vec_res["path_count"]},
            )
            next_doc.underlays.append(ul)
            if trace_pdf_vectors and vec_res["entities"]:
                existing_eids = {e.entity_id for e in next_doc.entities}
                for ent in vec_res["entities"]:
                    if ent.entity_id not in existing_eids:
                        next_doc.entities.append(ent)
            extracted_info = {
                "underlay_id": ul.underlay_id,
                "path_count": vec_res["path_count"],
                "bbox": list(vec_res["bbox"]),
                "is_vector": vec_res["is_vector"],
            }
        elif ext in (".png", ".jpg", ".jpeg", ".webp"):
            ul = UnderlayRef2D(
                underlay_id=new_entity_id("ul"),
                source_kind="image",
                source_ref=summary.attachment_id,
            )
            next_doc.underlays.append(ul)
            extracted_info = {"underlay_id": ul.underlay_id}
        elif ext == ".dwg":
            # External DWG converter required (Wave 3 cad_2d registry)
            engines = self.list_engines(db, project.id, user_id, studio_id=resolved_studio)["engines"]
            dwg_ready = any(e["available"] and "dwg" in (e.get("supported_formats") or []) for e in engines)
            if not dwg_ready:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "CAD_ENGINE_UNAVAILABLE",
                        "format": "dwg",
                        "message": "No qualified DWG converter is configured or installed.",
                        "available_engines": engines,
                    },
                )
        else:
            raise HTTPException(
                status_code=422,
                detail={"code": "UNSUPPORTED_CAD2D_IMPORT", "message": f"Format '{ext}' is not supported for 2D CAD workspace import."},
            )

        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"cadimport-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={"action": "import", "filename": filename, "sha256": summary.sha256},
            inverse_payload={"kind": "snapshot_restore", "before_blob_sha256": state["blob_sha256"]},
            event_summary={"action": "import", "filename": filename, "detected_format": summary.detected_format},
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "ingestion_summary": summary.model_dump(mode="json"),
            "extracted": extracted_info,
            "document": next_doc.model_dump(mode="json"),
        }

    def list_engines(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        require_cad_access(db, project_id, user_id, min_role="viewer", studio_id=resolved_studio)
        # Delegate to Wave 3 registry when installed
        try:
            from app.services.cad_2d.registry import get_engine_qualification_status  # type: ignore

            return get_engine_qualification_status()
        except ImportError:
            pass

        def _probe_bin(configured: str, fallback_names: tuple[str, ...]) -> tuple[bool, str | None]:
            if configured and configured.strip():
                p = Path(configured.strip())
                if p.is_file():
                    return True, str(p)
            for name in fallback_names:
                found = shutil.which(name)
                if found:
                    return True, found
            return False, None

        cc_ok, cc_path = _probe_bin(settings.CADCRAFT_CLI_PATH, ("cadcraft-cli", "cadcraft"))
        fc_ok, fc_path = _probe_bin(settings.FREECAD_CMD_PATH, ("freecadcmd", "FreeCADCmd"))
        lc_ok, lc_path = _probe_bin(settings.LIBRECAD_PATH, ("librecad",))
        qc_ok, qc_path = _probe_bin(settings.QCAD_CMD_PATH, ("qcad",))

        engines = [
            {
                "engine_id": "ezdxf",
                "label": "ezdxf Built-in Kernel",
                "license": "MIT",
                "available": True,
                "builtin": True,
                "supported_formats": ["dxf"],
                "binary_path": None,
            },
            {
                "engine_id": "reportlab",
                "label": "ReportLab Vector PDF Plotter",
                "license": "BSD-3-Clause",
                "available": True,
                "builtin": True,
                "supported_formats": ["pdf"],
                "binary_path": None,
            },
            {
                "engine_id": "struvocivil-svg",
                "label": "StruvoCivil Vector SVG Plotter",
                "license": "MIT",
                "available": True,
                "builtin": True,
                "supported_formats": ["svg", "zip"],
                "binary_path": None,
            },
            {
                "engine_id": "cadcraft",
                "label": "CADCraft CLI",
                "license": "MIT/Apache-2.0 (acadrust MPL-2.0)",
                "available": cc_ok,
                "builtin": False,
                "supported_formats": ["dxf", "dwg"] if cc_ok else [],
                "binary_path": cc_path,
            },
            {
                "engine_id": "freecad",
                "label": "FreeCAD 1.0+ TechDraw",
                "license": "LGPL-2.0-or-later",
                "available": fc_ok,
                "builtin": False,
                "supported_formats": ["fcstd", "svg", "pdf"] if fc_ok else [],
                "binary_path": fc_path,
            },
            {
                "engine_id": "librecad",
                "label": "LibreCAD 2.2+",
                "license": "GPL-2.0-only",
                "available": lc_ok,
                "builtin": False,
                "supported_formats": ["pdf", "svg", "png"] if lc_ok else [],
                "binary_path": lc_path,
            },
            {
                "engine_id": "qcad",
                "label": "QCAD CE / Pro",
                "license": "GPL-3.0-only" if not settings.QCAD_PRO_LICENSED else "Proprietary-QCAD-Pro",
                "available": qc_ok,
                "builtin": False,
                "qcad_pro_licensed": bool(settings.QCAD_PRO_LICENSED),
                "supported_formats": (["dwg", "pdf", "svg", "png"] if settings.QCAD_PRO_LICENSED else ["pdf", "svg", "png"]) if qc_ok else [],
                "binary_path": qc_path,
            },
        ]
        return {"project_id": project_id, "engines": engines}

    def export_sheet(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        ext: str,
        sheet_id: str | None = None,
        ctb: str | None = None,
        publish: bool = False,
        studio_id: str = "architecture",
        commit: bool = True,
    ) -> CadExportArtifact:
        resolved_studio = _validate_studio_id(studio_id)
        if publish:
            project, _, _ = require_cad_access(
                db, project_id, user_id, min_role="editor", studio_id=resolved_studio
            )
        else:
            project, _, _ = require_cad_access(
                db, project_id, user_id, min_role="viewer", studio_id=resolved_studio
            )
        norm_ext = (ext or "").strip().lower().lstrip(".")
        if norm_ext not in SUPPORTED_EXPORT_EXTS:
            raise HTTPException(
                status_code=422,
                detail={"code": "UNSUPPORTED_EXPORT_FORMAT", "message": f"Unsupported sheet export format '.{norm_ext}'."},
            )

        state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
        doc: CadDocumentV1 = state["document"]
        target_sheet_id = sheet_id or doc.active_sheet_id
        sheet = next((s for s in doc.sheets if s.sheet_id == target_sheet_id), doc.sheets[0])
        ctb_name = ctb or sheet.plot_style or doc.plot_style_table or "monochrome.ctb"
        pub_manifest: dict[str, Any] | None = None

        from app.services.design import arch_sheet_publisher

        try:
            if norm_ext == "dxf":
                raw_bytes = arch_sheet_publisher.render_sheet_dxf_bytes(
                    doc,
                    sheet=sheet,
                    ctb_name=ctb_name,
                    project_name=project.name,
                )
                sha = hashlib.sha256(raw_bytes).hexdigest()
                artifact = CadExportArtifact(
                    content=raw_bytes,
                    media_type="application/dxf",
                    filename=f"sheet-{sheet.sheet_id}.dxf",
                    engine_id="ezdxf",
                    license_name="MIT",
                    file_sha256=sha,
                )
            elif norm_ext == "pdf":
                pdf_bytes = arch_sheet_publisher.render_sheet_pdf_bytes(
                    doc,
                    sheet,
                    ctb_name,
                    project_name=project.name,
                )
                sha = hashlib.sha256(pdf_bytes).hexdigest()
                artifact = CadExportArtifact(
                    content=pdf_bytes,
                    media_type="application/pdf",
                    filename=f"sheet-{sheet.sheet_id}.pdf",
                    engine_id="reportlab",
                    license_name="BSD-3-Clause",
                    file_sha256=sha,
                )
            elif norm_ext == "svg":
                svg_bytes = arch_sheet_publisher.render_sheet_svg_bytes(
                    doc,
                    sheet,
                    ctb_name,
                    project_name=project.name,
                )
                sha = hashlib.sha256(svg_bytes).hexdigest()
                artifact = CadExportArtifact(
                    content=svg_bytes,
                    media_type="image/svg+xml",
                    filename=f"sheet-{sheet.sheet_id}.svg",
                    engine_id="struvocivil-svg",
                    license_name="MIT",
                    file_sha256=sha,
                )
            elif norm_ext == "zip":
                zip_b, pub_manifest = arch_sheet_publisher.publish_sheet_batch_zip(
                    doc,
                    project_id=project_id,
                    project_name=project.name,
                    revision_id=state["revision_id"],
                    journal_seq=state["journal_seq"],
                    sheets=[sheet],
                    ctb_name=ctb_name,
                )
                sha = hashlib.sha256(zip_b).hexdigest()
                artifact = CadExportArtifact(
                    content=zip_b,
                    media_type="application/zip",
                    filename=f"sheet-set-{sheet.sheet_id}.zip",
                    engine_id="ezdxf+reportlab",
                    license_name="MIT/BSD-3-Clause",
                    file_sha256=sha,
                )
            else:
                # External BYO formats: dwg, fcstd, png — delegate to Wave 3 registry if available, else honest 503
                try:
                    from app.services.cad_2d.registry import export_via_external_engine  # type: ignore

                    ext_res = export_via_external_engine(doc, ext=norm_ext, sheet=sheet, ctb_name=ctb_name)
                    artifact = CadExportArtifact(
                        content=ext_res["content"],
                        media_type=ext_res["media_type"],
                        filename=f"sheet-{sheet.sheet_id}.{norm_ext}",
                        engine_id=ext_res["engine_id"],
                        license_name=ext_res["license"],
                        file_sha256=hashlib.sha256(ext_res["content"]).hexdigest(),
                    )
                except ImportError:
                    engines_info = self.list_engines(db, project_id, user_id, studio_id=resolved_studio)["engines"]
                    raise HTTPException(
                        status_code=503,
                        detail={
                            "code": "CAD_ENGINE_UNAVAILABLE",
                            "format": norm_ext,
                            "message": f"No qualified external CAD engine is installed for '.{norm_ext}' export.",
                            "available_engines": engines_info,
                        },
                    )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "SHEET_PUBLICATION_VALIDATION_ERROR", "message": str(exc)},
            ) from exc

        if publish:
            manifest_payload = dict(pub_manifest) if pub_manifest is not None else {
                "filename": artifact.filename,
                "ctb": ctb_name,
                "studio_id": resolved_studio,
                "journal_seq": state["journal_seq"],
            }
            manifest_payload.setdefault("studio_id", resolved_studio)
            pub = CadSheetPublication(
                project_id=project_id,
                studio_id=resolved_studio,
                revision_id=state["revision_id"],
                sheet_id=sheet.sheet_id,
                container_id=f"STRUVO-{project_id}-{resolved_studio.upper()}-{sheet.sheet_id}",
                cde_state=sheet.cde_state,
                suitability_code=sheet.suitability_code,
                readiness_state=sheet.readiness_state,
                engine_id=artifact.engine_id,
                format=norm_ext,
                file_sha256=artifact.file_sha256,
                manifest_json=manifest_payload,
                actor_id=user_id,
            )
            db.add(pub)
            if commit:
                db.commit()
            else:
                db.flush()

        return artifact

    def publish_batch(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
        ctb: str | None = None,
        format: str = "zip",
        draft_preview: bool = False,
    ) -> dict[str, Any]:
        """Publish multi-sheet bundle with ISO 19650 CadSheetPublication CDE metadata."""
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="viewer", studio_id=resolved_studio
        )
        norm_fmt = (format or "zip").strip().lower().lstrip(".")
        if norm_fmt not in ("zip", "json", "pdf"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "UNSUPPORTED_PUBLISH_FORMAT",
                    "message": f"Unsupported publish-batch format '{norm_fmt}'; expected 'zip', 'json', or 'pdf'.",
                },
            )

        state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
        doc: CadDocumentV1 = state["document"]
        sheets = list(doc.sheets or [])
        ctb_name = ctb or doc.plot_style_table or "monochrome.ctb"

        from app.services.design import arch_sheet_publisher

        publications_meta: list[dict[str, Any]] = []
        artifact: CadExportArtifact | None = None
        pub_manifest: dict[str, Any] = {}

        if norm_fmt == "pdf":
            target_sheet = next((s for s in sheets if s.sheet_id == doc.active_sheet_id), sheets[0])
            pdf_bytes = arch_sheet_publisher.render_sheet_pdf_bytes(
                doc, target_sheet, ctb_name, project_name=project.name
            )
            sha = hashlib.sha256(pdf_bytes).hexdigest()
            artifact = CadExportArtifact(
                content=pdf_bytes,
                media_type="application/pdf",
                filename=f"publish-batch-{resolved_studio}.pdf",
                engine_id="reportlab",
                license_name="BSD-3-Clause",
                file_sha256=sha,
            )
            pub_manifest = {
                "project_id": project_id,
                "studio_id": resolved_studio,
                "ctb": ctb_name,
                "journal_seq": state["journal_seq"],
                "draft_preview": bool(draft_preview),
                "sheet_ids": [target_sheet.sheet_id],
            }
        else:
            zip_bytes, raw_manifest = arch_sheet_publisher.publish_sheet_batch_zip(
                doc,
                project_id=project_id,
                project_name=project.name,
                revision_id=state["revision_id"],
                journal_seq=state["journal_seq"],
                sheets=sheets,
                ctb_name=ctb_name,
            )
            pub_manifest = dict(raw_manifest or {})
            pub_manifest["studio_id"] = resolved_studio
            pub_manifest["draft_preview"] = bool(draft_preview)
            sha = hashlib.sha256(zip_bytes).hexdigest()
            artifact = CadExportArtifact(
                content=zip_bytes,
                media_type="application/zip",
                filename=f"publish-batch-{resolved_studio}.zip",
                engine_id="ezdxf+reportlab",
                license_name="MIT/BSD-3-Clause",
                file_sha256=sha,
            )

        target_sheets = [next((s for s in sheets if s.sheet_id == doc.active_sheet_id), sheets[0])] if norm_fmt == "pdf" else sheets
        for sh in target_sheets:
            eff_cde = "WIP" if draft_preview else sh.cde_state
            eff_suit = "S0" if draft_preview else sh.suitability_code
            container_id = f"STRUVO-{project_id}-{resolved_studio.upper()}-{sh.sheet_id}"
            pub_entry = {
                "project_id": project_id,
                "studio_id": resolved_studio,
                "revision_id": state["revision_id"],
                "sheet_id": sh.sheet_id,
                "container_id": container_id,
                "cde_state": eff_cde,
                "suitability_code": eff_suit,
                "readiness_state": sh.readiness_state,
                "engine_id": artifact.engine_id if artifact else "ezdxf+reportlab",
                "format": norm_fmt,
                "file_sha256": artifact.file_sha256 if artifact else "",
                "draft_preview": bool(draft_preview),
            }
            publications_meta.append(pub_entry)
            if not draft_preview:
                db.add(
                    CadSheetPublication(
                        project_id=project_id,
                        studio_id=resolved_studio,
                        revision_id=state["revision_id"],
                        sheet_id=sh.sheet_id,
                        container_id=container_id,
                        cde_state=eff_cde,
                        suitability_code=eff_suit,
                        readiness_state=sh.readiness_state,
                        engine_id=pub_entry["engine_id"],
                        format=norm_fmt,
                        file_sha256=pub_entry["file_sha256"],
                        manifest_json={**pub_manifest, "sheet_publication": pub_entry},
                        actor_id=user_id,
                    )
                )

        if not draft_preview:
            db.commit()

        return {
            "project_id": project_id,
            "studio_id": resolved_studio,
            "format": norm_fmt,
            "draft_preview": bool(draft_preview),
            "journal_seq": state["journal_seq"],
            "blob_sha256": state["blob_sha256"],
            "ctb": ctb_name,
            "sheet_count": len(target_sheets),
            "publications": publications_meta,
            "manifest": pub_manifest,
            "artifact": artifact,
        }

    def preview_bim_sync(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="viewer", studio_id=resolved_studio
        )
        state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
        cad_doc: CadDocumentV1 = state["document"]

        # Delegate to Wave 4 / M2A bim_sync
        try:
            from app.services.cad_kernel import bim_sync  # type: ignore

            return bim_sync.preview_bim_sync(
                db,
                project=project,
                cad_doc=cad_doc,
                head_rev=state["head_rev"],
                cad_etag=state["cad_etag"],
                journal_seq=state["journal_seq"],
                studio_id=resolved_studio,
            )
        except ImportError:
            pass

        verification = verify_cad_sheet_geometry(cad_doc)
        curved_walls = [w for w in cad_doc.walls if abs(w.bulge) > 1e-12]
        tessellated_segments = sum(
            max(1, len(tessellate_bulge_segment(w.start, w.end, w.bulge, max_sagitta_m=0.005)) - 1)
            for w in curved_walls
        )

        head_rev = state["head_rev"]
        approved_warnings: list[str] = []
        if head_rev is not None and isinstance(head_rev.document_json, dict):
            pipe = (head_rev.document_json.get("metadata") or {}).get("pipeline")
            parts = pipe.get("parts") if isinstance(pipe, dict) else {}
            if isinstance(parts, dict):
                for pk, pval in parts.items():
                    if isinstance(pval, dict) and pval.get("state") == "approved":
                        approved_warnings.append(f"Pipeline part '{pk}' is approved.")

        candidate_doc = _build_candidate_bim_doc(project, state["scenario_id"], cad_doc, head_rev)
        qa_report = evaluate_pre_save_bim_qa(candidate_doc, strict_catalog_identity=True) if candidate_doc.get("components") else None

        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "cad_etag": state["cad_etag"],
            "journal_seq": state["journal_seq"],
            "verification_2d": verification,
            "wall_count": len(cad_doc.walls),
            "curved_wall_count": len(curved_walls),
            "curved_tessellated_segments": tessellated_segments,
            "opening_count": len(cad_doc.openings),
            "room_count": len(cad_doc.rooms),
            "approved_part_warnings": approved_warnings,
            "bim_qa_preview": qa_report,
        }

    def commit_bim_sync(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        if_match: str | None,
        command_id: str | None = None,
        studio_id: str = "architecture",
        target: str | None = None,
    ) -> dict[str, Any]:
        resolved_studio = _validate_studio_id(studio_id)
        project, role, _ = require_cad_access(
            db, project_id, user_id, min_role="editor", studio_id=resolved_studio
        )
        lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.bim_sync.commit")

        cad_doc: CadDocumentV1 = state["document"]
        verification = verify_cad_sheet_geometry(cad_doc)
        if not verification["passed"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CAD2D_VERIFICATION_FAILED",
                    "message": "; ".join(verification["errors"]),
                    "verification": verification,
                },
            )

        # Delegate to Wave 4 / M2A bim_sync
        try:
            from app.services.cad_kernel import bim_sync  # type: ignore

            return bim_sync.commit_bim_sync(
                db,
                project=project,
                user_id=user_id,
                role=role,
                cad_doc=cad_doc,
                state=state,
                command_id=command_id,
                studio_id=resolved_studio,
                target=target,
            )
        except ImportError:
            pass

        scenario, head = _ensure_scenario_and_head(db, project)
        blob_sha, _ = _ensure_blob(db, project.id, cad_doc)
        head_rev = state["head_rev"]

        if str(project.project_type or "").strip().lower() == "unclassified":
            project.project_type = "building"
            db.flush()

        candidate_doc = _build_candidate_bim_doc(project, scenario.id, cad_doc, head_rev)
        candidate_doc.setdefault("metadata", {})["cad_2d_ref"] = {
            "blob_sha256": blob_sha,
            "journal_seq": state["journal_seq"],
            "cad_etag": state["cad_etag"],
        }

        if not candidate_doc.get("components"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "BIM_QA_FAILED",
                    "message": "Cannot commit 3D BIM sync without at least one wall or structural/architectural component.",
                },
            )

        commit_res = ProjectCommandService().commit_external_revision(
            db,
            project_id=project.id,
            scenario_id=scenario.id,
            actor_id=user_id,
            document=candidate_doc,
            source="cad2d_bim_sync",
            action="cad2d_bim_sync",
            event_type="cad2d.bim_synced",
            prompt="Bidirectional 2D-to-3D BIM sync",
            studio_id="architecture",
            min_role="editor",
            command_id=command_id,
            if_match=head.head_etag if head.head_etag else '"rev-0-empty"',
            allow_in_collaborative_mode=True,
            preserve_pipeline_metadata=True,
            normalize_document=True,
            validate_doc=True,
            bim_qa_mode="enforce",
            commit=True,
        )
        return {
            "project_id": project.id,
            "scenario_id": scenario.id,
            "revision_id": commit_res.revision.id,
            "revision_number": commit_res.revision.revision_number,
            "head_etag": commit_res.etag,
            "cad_etag": state["cad_etag"],
            "journal_seq": state["journal_seq"],
            "blob_sha256": blob_sha,
            "quantities": commit_res.quantities,
        }

    def list_sections(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        from app.services.cad_kernel.models import SectionCutMarker2D

        resolved_studio = _validate_studio_id(studio_id)
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role="viewer", studio_id=resolved_studio
        )
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        doc: CadDocumentV1 = state["document"]
        markers = [
            e.model_dump(mode="json")
            for e in doc.entities
            if isinstance(e, SectionCutMarker2D)
        ]
        section_sheets = [
            s.model_dump(mode="json")
            for s in doc.sheets
            if s.view_kind == "section"
        ]
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "cad_etag": state["cad_etag"],
            "journal_seq": state["journal_seq"],
            "markers": markers,
            "section_sheets": section_sheets,
        }

    def slice_section(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        plane_payload: dict[str, Any],
        components_override: list[dict[str, Any]] | None = None,
        commit: bool = False,
        if_match: str | None = None,
        plan_sheet_id: str | None = None,
        studio_id: str = "architecture",
    ) -> dict[str, Any]:
        from app.services.cad_kernel.models import SectionPlaneSpec
        from app.services.cad_kernel.section_cut_projector import (
            slice_components_by_section_plane,
            sync_section_slice_to_document,
        )

        resolved_studio = _validate_studio_id(studio_id)
        min_role = "editor" if commit else "viewer"
        project, _, _ = require_cad_access(
            db, project_id, user_id, min_role=min_role, studio_id=resolved_studio
        )
        if commit:
            lock_project(db, project.id)
        state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
        if commit:
            require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.section.slice")

        try:
            plane = SectionPlaneSpec.model_validate(plane_payload)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_SECTION_PLANE", "message": str(exc)},
            ) from exc

        if components_override is not None:
            components = list(components_override)
        elif state["head_rev"] is not None and isinstance(state["head_rev"].document_json, dict):
            components = list(state["head_rev"].document_json.get("components") or [])
        else:
            components = []

        cur_doc: CadDocumentV1 = state["document"]
        resolved_plan_sheet = plan_sheet_id or cur_doc.active_sheet_id
        slice_result = slice_components_by_section_plane(
            components,
            plane,
            target_sheet_id=plane.sheet_id,
            plan_sheet_id=resolved_plan_sheet,
        )

        if not commit:
            return {
                "project_id": project.id,
                "studio_id": resolved_studio,
                "committed": False,
                "journal_seq": state["journal_seq"],
                "cad_etag": state["cad_etag"],
                "blob_sha256": state["blob_sha256"],
                "slice": slice_result.model_dump(mode="json"),
            }

        next_doc = sync_section_slice_to_document(
            cur_doc,
            slice_result,
            plan_sheet_id=resolved_plan_sheet,
        )
        next_seq, new_etag, next_sha = _commit_cad_delta(
            db,
            project=project,
            actor_id=user_id,
            command_id=f"sec-{uuid.uuid4().hex[:16]}",
            base_doc=cur_doc,
            base_sha=state["blob_sha256"],
            next_doc=next_doc,
            cur_seq=state["journal_seq"],
            ops_payload={
                "action": "section_slice",
                "section_id": slice_result.section_id,
                "section_label": slice_result.section_label,
                "sheet_id": slice_result.sheet_id,
            },
            inverse_payload={
                "kind": "snapshot_restore",
                "before_blob_sha256": state["blob_sha256"],
            },
            event_summary={
                "action": "section_slice",
                "section_id": slice_result.section_id,
                "section_label": slice_result.section_label,
            },
            studio_id=resolved_studio,
        )
        return {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "committed": True,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "blob_sha256": next_sha,
            "slice": slice_result.model_dump(mode="json"),
            "document": next_doc.model_dump(mode="json"),
        }


# ---------------------------------------------------------------------------
# Baseline Vector Plotters (ReportLab PDF + Pure-Python SVG) & BIM Builder
# ---------------------------------------------------------------------------


def _document_bbox(doc: CadDocumentV1) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for ent in doc.entities:
        if isinstance(ent, Line2D):
            xs.extend([ent.start[0], ent.end[0]])
            ys.extend([ent.start[1], ent.end[1]])
        elif isinstance(ent, Polyline2D):
            for v in ent.vertices:
                xs.append(v.x)
                ys.append(v.y)
        elif hasattr(ent, "center") and hasattr(ent, "radius_m"):
            c = getattr(ent, "center")
            r = float(getattr(ent, "radius_m"))
            xs.extend([c[0] - r, c[0] + r])
            ys.extend([c[1] - r, c[1] + r])
        elif hasattr(ent, "position"):
            p = getattr(ent, "position")
            xs.append(p[0])
            ys.append(p[1])
        elif hasattr(ent, "p1") and hasattr(ent, "p2"):
            xs.extend([ent.p1[0], ent.p2[0]])
            ys.extend([ent.p1[1], ent.p2[1]])
    for w in doc.walls:
        xs.extend([w.start[0], w.end[0]])
        ys.extend([w.start[1], w.end[1]])
    if not xs or not ys:
        return (0.0, 0.0, 10.0, 10.0)
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    pad = max(1.0, 0.1 * max(max_x - min_x, max_y - min_y))
    return (min_x - pad, min_y - pad, max_x + pad, max_y + pad)


def _render_sheet_pdf_bytes(doc: CadDocumentV1, sheet: CadSheetSpec, ctb_name: str) -> bytes:
    from reportlab.lib.pagesizes import A0, A1, A2, A3, A4, landscape, portrait
    from reportlab.pdfgen import canvas as rl_canvas

    size_map = {"A0": A0, "A1": A1, "A2": A2, "A3": A3, "A4": A4}
    base_size = size_map.get(sheet.paper_size, A3)
    pagesize = landscape(base_size) if sheet.orientation == "landscape" else portrait(base_size)

    font_info = register_reportlab_cad_font()
    font_name = font_info["font_name"]

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=pagesize)
    pw, ph = pagesize
    margin = 28.0
    c.setStrokeColorRGB(0.06, 0.09, 0.16)
    c.setLineWidth(1.0)
    c.rect(margin, margin, pw - 2 * margin, ph - 2 * margin)

    # ISO 7200 Title Block
    tb_w, tb_h = 210.0, 52.0
    c.rect(pw - margin - tb_w, margin, tb_w, tb_h)
    c.setFont(font_name, 9)
    c.drawString(pw - margin - tb_w + 8, margin + 34, f"{sheet.title[:36]}")
    c.setFont(font_name, 7)
    c.drawString(pw - margin - tb_w + 8, margin + 20, f"Sheet: {sheet.sheet_id} | Scale: {sheet.scale_label}")
    c.drawString(pw - margin - tb_w + 8, margin + 8, f"CDE: {sheet.cde_state}/{sheet.suitability_code} | {sheet.readiness_state}")

    min_x, min_y, max_x, max_y = _document_bbox(doc)
    span_x = max(1e-3, max_x - min_x)
    span_y = max(1e-3, max_y - min_y)
    draw_w = pw - 2 * margin - 24
    draw_h = ph - 2 * margin - tb_h - 24
    sc = min(draw_w / span_x, draw_h / span_y)
    ox = margin + 12 + 0.5 * (draw_w - span_x * sc)
    oy = margin + tb_h + 12 + 0.5 * (draw_h - span_y * sc)

    def _px(pt: tuple[float, float]) -> tuple[float, float]:
        return (ox + (pt[0] - min_x) * sc, oy + (pt[1] - min_y) * sc)

    layer_map = {ly.id: ly for ly in doc.layers}
    for ent in doc.entities:
        ly = layer_map.get(ent.layer)
        pen = resolve_plot_pen(ly.aci_color if ly else 7, ly.lineweight_mm if ly else 0.25, ctb_name)
        hx = pen["plot_color_hex"].lstrip("#")
        c.setStrokeColorRGB(int(hx[0:2], 16) / 255.0, int(hx[2:4], 16) / 255.0, int(hx[4:6], 16) / 255.0)
        c.setLineWidth(max(0.3, float(pen["lineweight_mm"]) * 2.0))
        if isinstance(ent, Line2D):
            p0, p1 = _px(ent.start), _px(ent.end)
            c.line(p0[0], p0[1], p1[0], p1[1])
        elif isinstance(ent, Polyline2D) and len(ent.vertices) >= 2:
            pts = [_px((v.x, v.y)) for v in ent.vertices]
            p = c.beginPath()
            p.moveTo(pts[0][0], pts[0][1])
            for pt in pts[1:]:
                p.lineTo(pt[0], pt[1])
            if ent.closed:
                p.close()
            c.drawPath(p, stroke=1, fill=0)

    for w in doc.walls:
        pen = resolve_plot_pen(7, 0.50, ctb_name)
        hx = pen["plot_color_hex"].lstrip("#")
        c.setStrokeColorRGB(int(hx[0:2], 16) / 255.0, int(hx[2:4], 16) / 255.0, int(hx[4:6], 16) / 255.0)
        c.setLineWidth(max(0.8, w.thickness_m * sc * 0.5))
        p0, p1 = _px(w.start), _px(w.end)
        c.line(p0[0], p0[1], p1[0], p1[1])

    c.showPage()
    c.save()
    return buf.getvalue()


def _render_sheet_svg_bytes(doc: CadDocumentV1, sheet: CadSheetSpec, ctb_name: str) -> bytes:
    min_x, min_y, max_x, max_y = _document_bbox(doc)
    vb_y = -max_y
    vb_h = max(1e-3, max_y - min_y)
    vb_w = max(1e-3, max_x - min_x)
    layer_map = {ly.id: ly for ly in doc.layers}
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{min_x:.4f} {vb_y:.4f} {vb_w:.4f} {vb_h:.4f}">',
        f'<title>{sheet.title}</title>',
        '<g transform="scale(1,-1)">',
    ]
    for ent in doc.entities:
        ly = layer_map.get(ent.layer)
        pen = resolve_plot_pen(ly.aci_color if ly else 7, ly.lineweight_mm if ly else 0.25, ctb_name)
        sw = max(0.01, float(pen["lineweight_mm"]) * 0.05)
        col = pen["plot_color_hex"]
        if isinstance(ent, Line2D):
            parts.append(
                f'<line x1="{ent.start[0]:.4f}" y1="{ent.start[1]:.4f}" x2="{ent.end[0]:.4f}" y2="{ent.end[1]:.4f}" stroke="{col}" stroke-width="{sw:.4f}" fill="none"/>'
            )
        elif isinstance(ent, Polyline2D) and len(ent.vertices) >= 2:
            pts_str = " ".join(f"{v.x:.4f},{v.y:.4f}" for v in ent.vertices)
            tag = "polygon" if ent.closed else "polyline"
            parts.append(f'<{tag} points="{pts_str}" stroke="{col}" stroke-width="{sw:.4f}" fill="none"/>')
    for w in doc.walls:
        pen = resolve_plot_pen(7, 0.50, ctb_name)
        parts.append(
            f'<line x1="{w.start[0]:.4f}" y1="{w.start[1]:.4f}" x2="{w.end[0]:.4f}" y2="{w.end[1]:.4f}" stroke="{pen["plot_color_hex"]}" stroke-width="{w.thickness_m:.4f}" fill="none"/>'
        )
    parts.append("</g></svg>")
    return "\n".join(parts).encode("utf-8")


def _build_candidate_bim_doc(
    project: Project,
    scenario_id: int | None,
    cad_doc: CadDocumentV1,
    head_rev: ModelRevision | None,
) -> dict[str, Any]:
    from app.services.design.arch_catalog import build_arch_component

    if head_rev is not None and isinstance(head_rev.document_json, dict):
        doc_3d = deepcopy(head_rev.document_json)
    else:
        doc_3d = {
            "schema_version": 1,
            "project_id": project.id,
            "scenario_id": scenario_id or 1,
            "project_type": project.project_type,
            "units": "metric",
            "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
            "generator_parameters": {},
            "components": [],
            "metadata": {"source": "cad2d_bim_sync", "frame": "local_enu_meters"},
        }

    existing_non_arch = [
        c for c in (doc_3d.get("components") or [])
        if isinstance(c, dict) and ((c.get("metadata") or {}).get("owner_studio") not in (None, "architecture"))
    ]
    wall_comps: list[dict[str, Any]] = []
    for w in cad_doc.walls:
        pts = tessellate_bulge_segment(w.start, w.end, w.bulge, max_sagitta_m=0.005) if abs(w.bulge) > 1e-12 else [w.start, w.end]
        for idx in range(len(pts) - 1):
            p0, p1 = pts[idx], pts[idx + 1]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            seg_len = math.hypot(dx, dy)
            if seg_len <= 1e-4:
                continue
            cx, cy = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
            ang = math.degrees(math.atan2(dy, dx))
            comp = build_arch_component(
                catalog_id="arch_masonry_cavity_wall",
                component_id=f"arch-wall-{w.entity_id}-{idx}",
                name=f"Wall {w.entity_id}",
                position_m=(round(cx, 4), round(cy, 4), round(0.5 * w.height_m, 4)),
                rotation_deg=(0.0, 0.0, round(ang, 4)),
                dimension_overrides_mm={
                    "length_mm": round(seg_len * 1000.0, 2),
                    "thickness_mm": round(w.thickness_m * 1000.0, 2),
                    "height_mm": round(w.height_m * 1000.0, 2),
                },
                floor_index=w.storey_index,
                extras={
                    "owner_studio": "architecture",
                    "cad2d_entity_id": w.entity_id,
                    "ownership": {"owner_studio": "architecture", "source": "cad2d_bim_sync"},
                },
            )
            comp["visible"] = True
            wall_comps.append(comp)
    doc_3d["components"] = [*existing_non_arch, *wall_comps]
    return doc_3d
