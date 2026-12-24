"""Equipment Datasheet Persistence, Substitution & 3D Port/OBB Clearance Service (020)."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.project_access import require_project_access
from app.db.models import (
    EngineeringAuditEvent,
    EquipmentDatasheetRecord,
    ModelRevision,
    ProjectHead,
)
from app.services.design.bim_coordination import (
    check_mepf_port_alignment_3d,
    check_rotated_obb_maintenance_clearance,
    run_bim_clash_detection,
)
from app.services.design.mep_catalog import _mep_by_id
from app.services.governance.dependency_graph import (
    build_default_multidiscipline_handlers,
    propagate_studio_mutation,
)


class _StrictEquipModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EquipmentPortSpec(_StrictEquipModel):
    port_id: str = Field(min_length=1, max_length=64)
    system_id: str = Field(min_length=1, max_length=64)
    local_offset_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    normal_local: tuple[float, float, float] = (1.0, 0.0, 0.0)
    diameter_mm: float = Field(gt=0.0)
    required_clearance_m: float = Field(default=0.5, ge=0.0)
    connected_to: str | None = None
    target_port_id: str | None = None


class EquipmentDimensionsMm(_StrictEquipModel):
    width_mm: float = Field(gt=0.0)
    depth_mm: float = Field(gt=0.0)
    height_mm: float = Field(gt=0.0)


class MaintenanceClearanceSpec(_StrictEquipModel):
    front_m: float = Field(default=1.0, ge=0.0)
    rear_m: float = Field(default=0.5, ge=0.0)
    left_m: float = Field(default=0.8, ge=0.0)
    right_m: float = Field(default=0.8, ge=0.0)
    top_m: float = Field(default=0.6, ge=0.0)


class EquipmentDatasheetCreateRequest(_StrictEquipModel):
    equipment_code: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=255)
    discipline: str = Field(default="mepf", min_length=1, max_length=32)
    catalog_id: str = Field(min_length=1, max_length=96)
    variant_id: str = Field(min_length=1, max_length=96)
    source_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    rated_capacity: dict[str, Any] = Field(default_factory=dict)
    dimensions_mm: EquipmentDimensionsMm
    weight_kg: float = Field(gt=0.0)
    ports: list[EquipmentPortSpec] = Field(default_factory=list)
    maintenance_clearance: MaintenanceClearanceSpec = Field(default_factory=MaintenanceClearanceSpec)


class EquipmentSubstituteRequest(_StrictEquipModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    catalog_id: str | None = Field(default=None, min_length=1, max_length=96)
    variant_id: str = Field(min_length=1, max_length=96)
    source_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    rated_capacity: dict[str, Any] | None = None
    dimensions_mm: EquipmentDimensionsMm | None = None
    weight_kg: float | None = Field(default=None, gt=0.0)
    ports: list[EquipmentPortSpec] | None = None
    maintenance_clearance: MaintenanceClearanceSpec | None = None
    component_id: str | None = None
    position_m: tuple[float, float, float] | None = None
    rotation_deg: tuple[float, float, float] | None = None
    scene_components: list[dict[str, Any]] | None = None
    enforce_clearances: bool = False


def _validate_catalog_variant(catalog_id: str, variant_id: str) -> None:
    cat_map = _mep_by_id()
    if catalog_id in cat_map:
        entry = cat_map[catalog_id]
        if not any(v["variant_id"] == variant_id for v in entry.get("variants") or []):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "UNKNOWN_VARIANT_ID",
                    "message": f"Unknown variant_id '{variant_id}' for catalog_id '{catalog_id}'.",
                },
            )


def _record_to_dict(row: EquipmentDatasheetRecord) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "equipment_code": row.equipment_code,
        "title": row.title,
        "discipline": row.discipline,
        "catalog_id": row.catalog_id,
        "variant_id": row.variant_id,
        "source_sha256": row.source_sha256,
        "rated_capacity": dict(row.rated_capacity_json or {}),
        "dimensions_mm": dict(row.dimensions_mm_json or {}),
        "weight_kg": float(row.weight_kg),
        "ports": list(row.ports_json or []),
        "maintenance_clearance": dict(row.maintenance_clearance_json or {}),
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _apply_equipment_to_component(
    comp: dict[str, Any],
    rec: dict[str, Any],
    *,
    position_m: tuple[float, float, float] | None = None,
    rotation_deg: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    c = deepcopy(comp)
    dims = rec["dimensions_mm"]
    sx = float(dims["width_mm"]) / 1000.0
    sy = float(dims["depth_mm"]) / 1000.0
    sz = float(dims["height_mm"]) / 1000.0
    c.setdefault("geometry", {})["size"] = [round(sx, 4), round(sy, 4), round(sz, 4)]
    tf = c.setdefault("transform", {})
    if position_m is not None:
        tf["position"] = [float(v) for v in position_m]
    if rotation_deg is not None:
        tf["rotation_deg"] = [float(v) for v in rotation_deg]
    c["ports"] = deepcopy(rec["ports"])
    c["maintenance_clearance"] = deepcopy(rec["maintenance_clearance"])
    c.setdefault("metadata", {}).update(
        {
            "equipment_code": rec["equipment_code"],
            "catalog_id": rec["catalog_id"],
            "variant_id": rec["variant_id"],
            "weight_kg": rec["weight_kg"],
            "rated_capacity": rec["rated_capacity"],
            "maintenance_clearance": rec["maintenance_clearance"],
        }
    )
    u = c.setdefault("universal", {})
    u.setdefault("identity", {}).update({"catalog_id": rec["catalog_id"], "variant": rec["variant_id"]})
    u.setdefault("geometry", {}).update(
        {
            "width_mm": dims["width_mm"],
            "thickness_mm": dims["depth_mm"],
            "height_mm": dims["height_mm"],
            "ports": deepcopy(rec["ports"]),
            "maintenance_clearance": rec["maintenance_clearance"],
        }
    )
    u.setdefault("quantities", {})["mass_kg"] = rec["weight_kg"]
    return c


class EquipmentDatasheetService:
    def create_datasheet(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: EquipmentDatasheetCreateRequest,
    ) -> dict[str, Any]:
        require_project_access(db, project_id, user_id, min_role="editor")
        _validate_catalog_variant(req.catalog_id, req.variant_id)

        existing = (
            db.query(EquipmentDatasheetRecord)
            .filter(
                EquipmentDatasheetRecord.project_id == project_id,
                EquipmentDatasheetRecord.equipment_code == req.equipment_code,
            )
            .first()
        )
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EQUIPMENT_CODE_EXISTS",
                    "message": f"Equipment code '{req.equipment_code}' already exists in project {project_id}.",
                },
            )

        now = datetime.now(timezone.utc)
        row = EquipmentDatasheetRecord(
            id=f"eq-{uuid4().hex[:16]}",
            project_id=project_id,
            equipment_code=req.equipment_code,
            title=req.title,
            discipline=req.discipline,
            catalog_id=req.catalog_id,
            variant_id=req.variant_id,
            source_sha256=req.source_sha256,
            rated_capacity_json=dict(req.rated_capacity),
            dimensions_mm_json=req.dimensions_mm.model_dump(mode="json"),
            weight_kg=float(req.weight_kg),
            ports_json=[p.model_dump(mode="json") for p in req.ports],
            maintenance_clearance_json=req.maintenance_clearance.model_dump(mode="json"),
            created_by=user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        db.add(
            EngineeringAuditEvent(
                project_id=project_id,
                actor_user_id=user_id,
                action="equipment.create",
                before_json=None,
                after_json={"equipment_code": req.equipment_code, "variant_id": req.variant_id},
            )
        )
        db.commit()
        db.refresh(row)
        return _record_to_dict(row)

    def list_datasheets(
        self,
        db: Session,
        project_id: int,
        user_id: int,
    ) -> dict[str, Any]:
        require_project_access(db, project_id, user_id, min_role="viewer")
        rows = (
            db.query(EquipmentDatasheetRecord)
            .filter(EquipmentDatasheetRecord.project_id == project_id)
            .order_by(EquipmentDatasheetRecord.equipment_code.asc())
            .all()
        )
        return {
            "project_id": project_id,
            "count": len(rows),
            "items": [_record_to_dict(r) for r in rows],
        }

    def substitute_equipment(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        equipment_code: str,
        req: EquipmentSubstituteRequest,
    ) -> dict[str, Any]:
        require_project_access(db, project_id, user_id, min_role="editor")
        row = (
            db.query(EquipmentDatasheetRecord)
            .filter(
                EquipmentDatasheetRecord.project_id == project_id,
                EquipmentDatasheetRecord.equipment_code == equipment_code,
            )
            .first()
        )
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "EQUIPMENT_NOT_FOUND",
                    "message": f"Equipment datasheet '{equipment_code}' not found in project {project_id}.",
                },
            )

        target_catalog = req.catalog_id or row.catalog_id
        _validate_catalog_variant(target_catalog, req.variant_id)

        before = _record_to_dict(row)
        old_weight = float(row.weight_kg)
        old_power_kw = float((row.rated_capacity_json or {}).get("power_kw", 0.0) or 0.0)

        row.catalog_id = target_catalog
        row.variant_id = req.variant_id
        if req.title is not None:
            row.title = req.title
        if req.source_sha256 is not None:
            row.source_sha256 = req.source_sha256
        if req.rated_capacity is not None:
            row.rated_capacity_json = dict(req.rated_capacity)
        if req.dimensions_mm is not None:
            row.dimensions_mm_json = req.dimensions_mm.model_dump(mode="json")
        if req.weight_kg is not None:
            row.weight_kg = float(req.weight_kg)
        if req.ports is not None:
            row.ports_json = [p.model_dump(mode="json") for p in req.ports]
        if req.maintenance_clearance is not None:
            row.maintenance_clearance_json = req.maintenance_clearance.model_dump(mode="json")
        row.updated_at = datetime.now(timezone.utc)
        db.flush()

        updated = _record_to_dict(row)

        # Build candidate 3D scene for clearance, port alignment, and clash verification
        if req.scene_components is not None:
            scene_comps = deepcopy(req.scene_components)
        else:
            head = db.get(ProjectHead, project_id)
            rev = (
                db.get(ModelRevision, head.head_revision_id)
                if (head is not None and head.head_revision_id is not None)
                else (
                    db.query(ModelRevision)
                    .filter(ModelRevision.project_id == project_id)
                    .order_by(ModelRevision.revision_number.desc(), ModelRevision.id.desc())
                    .first()
                )
            )
            scene_comps = (
                deepcopy(rev.document_json.get("components") or [])
                if (rev is not None and isinstance(rev.document_json, dict))
                else []
            )

        matched_idx = None
        for idx, comp in enumerate(scene_comps):
            if not isinstance(comp, dict):
                continue
            cid = str(comp.get("id") or "")
            eq_meta = (comp.get("metadata") or {}).get("equipment_code")
            if (req.component_id and cid == req.component_id) or (eq_meta == equipment_code) or cid == equipment_code:
                matched_idx = idx
                break

        if matched_idx is not None:
            scene_comps[matched_idx] = _apply_equipment_to_component(
                scene_comps[matched_idx],
                updated,
                position_m=req.position_m,
                rotation_deg=req.rotation_deg,
            )
        else:
            # Synthesize virtual component for clearance/port checks if scene had no prior node
            base_comp = {
                "id": req.component_id or equipment_code,
                "name": updated["title"],
                "category": "hvac" if updated["discipline"] == "mepf" else updated["discipline"],
                "layer": "hvac_equipment",
                "visible": True,
                "geometry": {"kind": "box", "size": [1.0, 1.0, 1.0]},
                "transform": {
                    "position": list(req.position_m or (0.0, 0.0, 0.0)),
                    "rotation_deg": list(req.rotation_deg or (0.0, 0.0, 0.0)),
                    "scale": [1.0, 1.0, 1.0],
                },
            }
            scene_comps.append(_apply_equipment_to_component(base_comp, updated))

        breaches = check_rotated_obb_maintenance_clearance(scene_comps)
        port_issues = check_mepf_port_alignment_3d(scene_comps)
        clash_rep = run_bim_clash_detection(scene_comps)
        hard_clashes = [c for c in (clash_rep.get("clashes") or []) if c.get("clash_type") in ("hard", "duplicate")]

        # Propagate across 24-node DAG (equipment -> MEPF networks, electrical, thermal, plenum, exports, BOM)
        all_rows = (
            db.query(EquipmentDatasheetRecord)
            .filter(EquipmentDatasheetRecord.project_id == project_id)
            .all()
        )
        dag_state: dict[str, Any] = {
            "equipment_datasheets": [_record_to_dict(r) for r in all_rows],
            "db": db,
            "project_id": project_id,
            "user_id": user_id,
        }
        handlers = build_default_multidiscipline_handlers()
        dag_res = propagate_studio_mutation(
            "mepf_hvac_plumbing_fire_networks",
            dag_state,
            handlers=handlers,
        )
        elec_res = propagate_studio_mutation(
            "mepf_electrical_sld_etap",
            dag_state,
            handlers=handlers,
        )
        therm_res = propagate_studio_mutation(
            "mepf_thermal_loads_hap",
            dag_state,
            handlers=handlers,
        )
        bom_res = propagate_studio_mutation(
            "piece_mark_bom",
            dag_state,
            handlers=handlers,
        )

        new_weight = float(updated["weight_kg"])
        new_power_kw = float((updated["rated_capacity"] or {}).get("power_kw", 0.0) or 0.0)
        passed = len(breaches) == 0 and len(port_issues) == 0 and len(hard_clashes) == 0

        if req.enforce_clearances and not passed:
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "EQUIPMENT_SUBSTITUTION_FAILED",
                    "message": "Equipment substitution violates 3D port alignment, rotated OBB clearance, or BIM clash checks.",
                    "clearance_breaches": breaches,
                    "port_alignment_issues": port_issues,
                    "hard_clashes": hard_clashes,
                },
            )

        db.add(
            EngineeringAuditEvent(
                project_id=project_id,
                actor_user_id=user_id,
                action="equipment.substitute",
                before_json=before,
                after_json=updated,
            )
        )
        db.commit()
        db.refresh(row)

        dirty_union = list(
            dict.fromkeys([*therm_res["dirty_nodes"], *dag_res["dirty_nodes"], *elec_res["dirty_nodes"], *bom_res["dirty_nodes"]])
        )
        recalc_union = list(
            dict.fromkeys(
                [*therm_res["recalculated_nodes"], *dag_res["recalculated_nodes"], *elec_res["recalculated_nodes"], *bom_res["recalculated_nodes"]]
            )
        )
        return {
            "equipment": _record_to_dict(row),
            "passed": passed,
            "structural_weight_delta_kg": round(new_weight - old_weight, 3),
            "electrical_power_delta_kw": round(new_power_kw - old_power_kw, 3),
            "clearance_check": {"passed": len(breaches) == 0, "breaches": breaches},
            "port_alignment_check": {"passed": len(port_issues) == 0, "issues": port_issues},
            "clash_check": {"passed": len(hard_clashes) == 0, "hard_clash_count": len(hard_clashes), "clashes": hard_clashes},
            "dag_propagation": {
                "trigger_node": "mepf_thermal_loads_hap",
                "dirty_nodes": dirty_union,
                "recalculated_nodes": recalc_union,
                "mepf_thermal": dag_state.get("mepf_thermal"),
                "mepf_networks": dag_state.get("mepf_networks"),
                "mepf_electrical": dag_state.get("mepf_electrical"),
                "mepf_plenum": dag_state.get("mepf_plenum"),
                "piece_mark_bom": dag_state.get("piece_mark_bom_summary"),
            },
        }
