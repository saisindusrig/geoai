"""API routes for Equipment Datasheets & Substitutions (020)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user_id
from app.db.session import get_db
from app.services.design.equipment_service import (
    EquipmentDatasheetCreateRequest,
    EquipmentDatasheetService,
    EquipmentSubstituteRequest,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["equipment"])
_service = EquipmentDatasheetService()


@router.post("/equipment-datasheets")
def create_equipment_datasheet(
    project_id: int,
    payload: EquipmentDatasheetCreateRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.create_datasheet(db, project_id, user_id, payload)


@router.get("/equipment-datasheets")
def list_equipment_datasheets(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.list_datasheets(db, project_id, user_id)


@router.post("/equipment-datasheets/{code}/substitute")
def substitute_equipment_datasheet(
    project_id: int,
    code: str,
    payload: EquipmentSubstituteRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.substitute_equipment(db, project_id, user_id, code, payload)
