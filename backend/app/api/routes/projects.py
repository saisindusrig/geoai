import hashlib
import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.disclaimer import DISCLAIMER
from app.core.config import settings
from app.core.project_catalog import PROJECT_TYPES, UNIT_OPTIONS
from app.core.security import DEV_USER_ID, get_current_user, get_current_user_id
from app.db.models import Project, ProjectFolder, User
from app.db.session import IS_POSTGRES, get_db
from app.services.usage import enforce_usage_limit, record_usage_event

router = APIRouter(prefix="/api/projects", tags=["projects"])

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    project_type: str = "unclassified"
    units: str = "metric"
    location_name: str = ""
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    boundary_geojson: dict[str, Any] | None = None
    alignment_geojson: dict[str, Any] | None = None
    folder_id: int | None = None

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class ProjectUpdate(BaseModel):
    name: str | None = None
    project_type: str | None = None
    status: str | None = None
    units: str | None = None
    location_name: str | None = None
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    boundary_geojson: dict[str, Any] | None = None
    alignment_geojson: dict[str, Any] | None = None
    folder_id: int | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    project_type: str
    status: str
    units: str
    location_name: str
    center_lat: float | None
    center_lng: float | None
    boundary_geojson: dict[str, Any] | None
    alignment_geojson: dict[str, Any] | None
    folder_id: int | None
    created_at: datetime
    updated_at: datetime
    disclaimer: str = DISCLAIMER

    model_config = {"from_attributes": True}


def _validate_geojson(geojson: dict | None, expected: set[str]) -> None:
    if geojson is not None and geojson.get("type") not in expected:
        raise HTTPException(422, f"Expected GeoJSON geometry of type {expected}, got {geojson.get('type')}")


def _sync_postgis_geometry(db: Session, project: Project) -> None:
    """Keep the PostGIS geometry column in sync with the GeoJSON boundary."""
    if not IS_POSTGRES or project.boundary_geojson is None:
        return
    import json

    db.execute(
        text("UPDATE projects SET boundary_geom = ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326) WHERE id = :id"),
        {"gj": json.dumps(project.boundary_geojson), "id": project.id},
    )


def get_owned_project(project_id: int, db: Session, user_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user_id:
        raise HTTPException(404, "Project not found")
    return project


def _validate_owned_folder(folder_id: int | None, db: Session, user_id: int) -> None:
    """A project can reference only one folder belonging to its owner."""
    if folder_id is None:
        return
    folder = db.get(ProjectFolder, folder_id)
    if folder is None or folder.user_id != user_id:
        raise HTTPException(404, "Folder not found")


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(
    payload: ProjectCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.project_type != "unclassified" and payload.project_type not in PROJECT_TYPES:
        raise HTTPException(422, f"project_type must be one of {sorted(PROJECT_TYPES)}")
    if payload.units not in UNIT_OPTIONS:
        raise HTTPException(422, f"units must be one of {sorted(UNIT_OPTIONS)}")
    _validate_geojson(payload.boundary_geojson, {"Polygon"})
    _validate_geojson(payload.alignment_geojson, {"LineString"})
    _validate_owned_folder(payload.folder_id, db, user.id)

    enforce_usage_limit(db, user, "project.create", request=request)

    data = payload.model_dump()
    if "units" not in payload.model_fields_set:
        from app.domain.user_preferences import resolve_user_preferences

        data["units"] = resolve_user_preferences(user.preferences_json).units
    project = Project(user_id=user.id, **data)
    db.add(project)
    db.flush()
    _sync_postgis_geometry(db, project)
    db.commit()
    db.refresh(project)
    record_usage_event(db, user_id=user.id, event_type="project.create", project_id=project.id)
    return project


@router.get("/{project_id}/workspace-state")
def workspace_state(project_id:int,db:Session=Depends(get_db),user_id:int=Depends(get_current_user_id)):
    """Read-only starter eligibility; no asset classification or setup is required."""
    from app.db.models import Base
    from sqlalchemy import inspect, select
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    populated = bool(project.boundary_geojson or project.alignment_geojson or project.location_name or
        project.center_lat is not None or project.center_lng is not None)
    inspector = inspect(db.get_bind())
    for name in ("asset_instances","design_proposals","model_revisions","design_scenarios","survey_datasets",
        "terrain_datasets","engineering_layers","site_selections","site_profiles","site_analyses","generated_files","conversation_messages"):
        if populated: break
        if not inspector.has_table(name) or name not in Base.metadata.tables:
            continue
        table=Base.metadata.tables[name]
        populated = db.execute(select(table.c.id).where(table.c.project_id==project_id).limit(1)).first() is not None
    return {"isEmpty":not populated}


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from sqlalchemy import or_
    member_pids = [
        r[0] for r in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == user_id).all()
    ]
    cond = or_(Project.user_id == user_id, Project.id.in_(member_pids)) if member_pids else (Project.user_id == user_id)
    return (
        db.query(Project)
        .filter(cond)
        .order_by(Project.updated_at.desc())
        .all()
    )


@router.get("/summaries")
def project_summaries(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    """Batch health flags for dashboard — avoids N+1 per-project fetches."""
    from sqlalchemy import or_
    from app.db.models import DesignScenario, QuantityEstimate, SiteAnalysis

    member_pids = [
        r[0] for r in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == user_id).all()
    ]
    cond = or_(Project.user_id == user_id, Project.id.in_(member_pids)) if member_pids else (Project.user_id == user_id)
    projects = (
        db.query(Project)
        .filter(cond)
        .order_by(Project.updated_at.desc())
        .all()
    )
    if not projects:
        return []

    ids = [p.id for p in projects]
    scenario_rows = (
        db.query(DesignScenario)
        .filter(DesignScenario.project_id.in_(ids))
        .order_by(DesignScenario.created_at.desc())
        .all()
    )
    scenarios_by_project: dict[int, list] = {}
    for s in scenario_rows:
        scenarios_by_project.setdefault(s.project_id, []).append(s)

    estimate_project_ids = {
        row[0]
        for row in db.query(DesignScenario.project_id)
        .join(QuantityEstimate, QuantityEstimate.design_scenario_id == DesignScenario.id)
        .filter(DesignScenario.project_id.in_(ids))
        .distinct()
        .all()
    }
    analysis_project_ids = {
        row[0]
        for row in db.query(SiteAnalysis.project_id)
        .filter(SiteAnalysis.project_id.in_(ids))
        .distinct()
        .all()
    }

    out = []
    for p in projects:
        sc = scenarios_by_project.get(p.id, [])
        completed = [s for s in sc if s.status == "completed"]
        latest = completed[0] if completed else (sc[0] if sc else None)
        has_design = p.status == "designed" or bool(completed)
        has_params = bool(latest and latest.input_parameters_json)
        out.append(
            {
                "project_id": p.id,
                "has_location": bool(p.location_name or p.center_lat is not None),
                "has_boundary": bool(p.boundary_geojson),
                "has_analysis": p.id in analysis_project_ids,
                "has_parameters": has_params,
                "has_design": has_design,
                "has_estimate": p.id in estimate_project_ids,
                "scenario_count": len(sc),
                "progress": round(
                    sum(
                        [
                            bool(p.location_name or p.center_lat is not None),
                            bool(p.boundary_geojson),
                            p.id in analysis_project_ids,
                            has_params,
                            has_design,
                            p.id in estimate_project_ids,
                        ]
                    )
                    / 6
                    * 100
                ),
            }
        )
    return out


def _safe_vec3(raw: Any, default: list[float]) -> list[float]:
    import math

    if not isinstance(raw, (list, tuple)) or len(raw) < 3:
        return list(default)
    vals: list[float] = []
    for i in range(3):
        try:
            v = float(raw[i])
            vals.append(v if math.isfinite(v) else default[i])
        except (TypeError, ValueError):
            vals.append(default[i])
    return vals


def _compact_preview_component(comp: Any) -> dict[str, Any] | None:
    import math

    if not isinstance(comp, dict) or comp.get("visible") is False:
        return None
    geom = comp.get("geometry")
    if not isinstance(geom, dict):
        return None
    kind = str(geom.get("kind") or "").lower()
    transform = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    pos = _safe_vec3(transform.get("position"), [0.0, 0.0, 0.0])
    rot = _safe_vec3(transform.get("rotation_deg"), [0.0, 0.0, 0.0])
    scale = _safe_vec3(transform.get("scale"), [1.0, 1.0, 1.0])
    mat = comp.get("material") if isinstance(comp.get("material"), dict) else {}
    color = str(mat.get("color") or "#94a3b8")
    category = str(comp.get("category") or "")

    if kind in ("box", "extrusion"):
        fp = geom.get("footprint_xy")
        if kind == "extrusion" and isinstance(fp, list) and len(fp) >= 3:
            pts: list[list[float]] = []
            for p in fp[:24]:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    try:
                        px, py = float(p[0]), float(p[1])
                        if math.isfinite(px) and math.isfinite(py):
                            pts.append([round(px, 3), round(py, 3)])
                    except (TypeError, ValueError):
                        pass
            if len(pts) >= 3:
                size_raw = _safe_vec3(geom.get("size"), [1.0, 1.0, 1.0])
                try:
                    h = float(geom.get("height_m", size_raw[2]))
                    if not math.isfinite(h):
                        h = size_raw[2]
                except (TypeError, ValueError):
                    h = size_raw[2]
                return {
                    "kind": "extrusion",
                    "footprint_xy": pts,
                    "height_m": round(max(0.05, h), 3),
                    "pos": [round(v, 3) for v in pos],
                    "rot": [round(v, 2) for v in rot],
                    "scale": [round(v, 3) for v in scale],
                    "color": color,
                    "category": category,
                }
        size = _safe_vec3(geom.get("size"), [1.0, 1.0, 1.0])
        return {
            "kind": "box",
            "size": [round(max(0.02, abs(v)), 3) for v in size],
            "pos": [round(v, 3) for v in pos],
            "rot": [round(v, 2) for v in rot],
            "scale": [round(v, 3) for v in scale],
            "color": color,
            "category": category,
        }
    if kind in ("cylinder", "sweep"):
        start = _safe_vec3(geom.get("start"), [0.0, 0.0, 0.0])
        end = _safe_vec3(geom.get("end"), [0.0, 0.0, 1.0])
        try:
            radius = float(geom.get("radius_m", 0.25))
            if not math.isfinite(radius):
                radius = 0.25
        except (TypeError, ValueError):
            radius = 0.25
        return {
            "kind": "cylinder",
            "start": [round(v, 3) for v in start],
            "end": [round(v, 3) for v in end],
            "radius_m": round(max(0.02, abs(radius)), 3),
            "pos": [round(v, 3) for v in pos],
            "rot": [round(v, 2) for v in rot],
            "scale": [round(v, 3) for v in scale],
            "color": color,
            "category": category,
        }
    if kind == "cad_mesh":
        bounds = geom.get("bounds_m")
        if isinstance(bounds, (list, tuple)) and len(bounds) >= 6:
            try:
                bx = [float(b) for b in bounds[:6]]
                if all(math.isfinite(v) for v in bx):
                    size = [max(0.05, abs(bx[3] - bx[0])), max(0.05, abs(bx[4] - bx[1])), max(0.05, abs(bx[5] - bx[2]))]
                    center = [(bx[0] + bx[3]) * 0.5, (bx[1] + bx[4]) * 0.5, (bx[2] + bx[5]) * 0.5]
                    return {
                        "kind": "box",
                        "size": [round(v, 3) for v in size],
                        "pos": [round(pos[i] + center[i] * scale[i], 3) for i in range(3)],
                        "rot": [round(v, 2) for v in rot],
                        "scale": [round(v, 3) for v in scale],
                        "color": color,
                        "category": category,
                    }
            except (TypeError, ValueError):
                pass
    return None


def _component_visual_weight(c: dict[str, Any]) -> float:
    kind = c.get("kind")
    if kind == "box":
        s = c["size"]
        sc = c["scale"]
        return abs(s[0] * sc[0] * s[1] * sc[1] * s[2] * sc[2])
    if kind == "extrusion":
        return float(abs(c.get("height_m", 1.0))) * 12.0
    if kind == "cylinder":
        st, en = c["start"], c["end"]
        dx, dy, dz = en[0] - st[0], en[1] - st[1], en[2] - st[2]
        return (dx * dx + dy * dy + dz * dz) ** 0.5 * max(0.1, c.get("radius_m", 0.25))
    return 0.0


@router.get("/preview-geometries")
def project_preview_geometries(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    """Return compact real 3D model geometry for dashboard project card backgrounds (zero N+1)."""
    from sqlalchemy import func, or_
    from app.db.models import ModelRevision

    member_pids = [
        r[0] for r in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == user_id).all()
    ]
    cond = or_(Project.user_id == user_id, Project.id.in_(member_pids)) if member_pids else (Project.user_id == user_id)
    projects = db.query(Project.id).filter(cond).all()
    ids = [row[0] for row in projects]
    if not ids:
        return {}

    latest_sub = (
        db.query(
            ModelRevision.project_id.label("pid"),
            func.max(ModelRevision.id).label("max_id"),
        )
        .filter(ModelRevision.project_id.in_(ids))
        .group_by(ModelRevision.project_id)
        .subquery()
    )
    revs = (
        db.query(ModelRevision)
        .join(latest_sub, ModelRevision.id == latest_sub.c.max_id)
        .all()
    )

    result: dict[str, dict[str, Any]] = {}
    for rev in revs:
        doc = rev.document_json if isinstance(rev.document_json, dict) else {}
        raw_comps = doc.get("components")
        if not isinstance(raw_comps, list) or not raw_comps:
            continue
        compact: list[dict[str, Any]] = []
        for comp in raw_comps:
            c = _compact_preview_component(comp)
            if c is not None:
                compact.append(c)
        if not compact:
            continue
        # Prioritize largest visible architectural/structural components up to 220 so cards stay fast and accurate.
        if len(compact) > 220:
            compact.sort(key=_component_visual_weight, reverse=True)
            compact = compact[:220]
        result[str(rev.project_id)] = {
            "source": "model_revision",
            "revision_id": rev.id,
            "components": compact,
        }
    return result


@router.get("/demo", response_model=ProjectOut)
def get_demo_project(db: Session = Depends(get_db)):
    """Demo project seeding has been removed."""
    raise HTTPException(404, "Demo project is unavailable")


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    return project


@router.get("/{project_id}/validation")
def get_project_validation(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Readiness checks before design generation, BOQ, and exports."""
    from app.services.project_validation import validate_project

    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    return validate_project(db, project)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, user_id, min_role="owner")
    _validate_geojson(payload.boundary_geojson, {"Polygon"})
    _validate_geojson(payload.alignment_geojson, {"LineString"})
    data = payload.model_dump(exclude_unset=True)
    if "project_type" in data:
        pt = data["project_type"]
        if pt is None or (pt != "unclassified" and pt not in PROJECT_TYPES):
            raise HTTPException(422, f"project_type must be one of {sorted(PROJECT_TYPES | {'unclassified'})}")
    if "units" in data and data["units"] not in UNIT_OPTIONS:
        raise HTTPException(422, f"units must be one of {sorted(UNIT_OPTIONS)}")
    if "folder_id" in data:
        _validate_owned_folder(data["folder_id"], db, user_id)
    for key, value in data.items():
        setattr(project, key, value)
    if project.center_lat is None or project.center_lng is None:
        from app.services.project_validation import geometry_centroid
        centroid = geometry_centroid(project.boundary_geojson, project.alignment_geojson)
        if centroid is not None:
            project.center_lng, project.center_lat = centroid
    if project.engineering_crs_epsg is None and project.center_lng is not None and project.center_lat is not None:
        from app.services.geospatial.crs import estimate_utm_epsg
        project.engineering_crs_epsg = estimate_utm_epsg(project.center_lng, project.center_lat)
    _sync_postgis_geometry(db, project)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: int,
    force: bool = False,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, user_id, min_role="owner")
    # New engineering foreign keys retain provenance. Require explicit force=true
    # before cascading removal of retained engineering evidence records.
    from app.db.models import AuditLog, Base, DesignScenario, GeneratedFile, QuantityEstimate, UsageEvent
    retained = ("building_plans", "terrain_datasets", "ground_samples", "model_placements", "survey_control_points", "survey_validation_runs",
                "engineering_analyses", "constraint_datasets", "engineering_audit_events", "saved_camera_views", "project_map_preferences")
    if not force:
        for name in retained:
            table = Base.metadata.tables[name]
            if db.execute(table.select().where(table.c.project_id == project_id).limit(1)).first():
                raise HTTPException(409, "Project contains retained engineering records. Confirm permanent deletion to remove the project and its saved records.")
    else:
        for name in reversed(retained):
            table = Base.metadata.tables.get(name)
            if table is not None and "project_id" in table.c:
                db.execute(table.delete().where(table.c.project_id == project_id))
    # Nullify nullable project audit/usage links and clear dependent BOQ/file children in FK order before deleting the project.
    db.query(UsageEvent).filter(UsageEvent.project_id == project_id).update({UsageEvent.project_id: None}, synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.project_id == project_id).update({AuditLog.project_id: None}, synchronize_session=False)
    db.query(GeneratedFile).filter(GeneratedFile.project_id == project_id).delete(synchronize_session=False)
    scenario_ids = [row[0] for row in db.query(DesignScenario.id).filter(DesignScenario.project_id == project_id).all()]
    if scenario_ids:
        db.query(QuantityEstimate).filter(QuantityEstimate.design_scenario_id.in_(scenario_ids)).delete(synchronize_session=False)
    if force:
        # Clear pre-project migration back-references so FK constraints never block deletion
        from app.db.models import PreProjectConversation
        db.query(PreProjectConversation).filter(PreProjectConversation.migrated_project_id == project_id).update(
            {
                PreProjectConversation.migrated_project_id: None,
                PreProjectConversation.migrated_conversation_id: None,
            },
            synchronize_session=False,
        )
        # Clean all child tables referencing project_id in reverse FK dependency order so
        # strict foreign keys (SQLite/PostGIS) never block explicit confirmed deletion.
        # Stage-1 immutable tables are strictly protected by DB triggers; surface 409 cleanly if populated.
        for tbl in reversed(Base.metadata.sorted_tables):
            if tbl.name in ("projects", "users", "usage_events", "audit_logs", "project_folders"):
                continue
            if "project_id" in tbl.c:
                if tbl.info.get("immutable"):
                    if db.execute(tbl.select().where(tbl.c.project_id == project_id).limit(1)).first():
                        db.rollback()
                        raise HTTPException(
                            409,
                            "Project contains immutable Stage 1 audit history and cannot be permanently deleted.",
                        )
                    continue
                db.execute(tbl.delete().where(tbl.c.project_id == project_id))
    db.flush()
    db.delete(project)
    db.commit()
    try:
        from app.services.assistant import site_store
        site_store.delete_project_history(user_id, project_id)
    except Exception:
        pass


@router.post("/{project_id}/survey-dem")
async def upload_project_survey_dem(
    project_id: int,
    file: UploadFile = File(...),
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    require_project_access(db, project_id, user_id, min_role="editor")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty survey DEM file")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(413, "Survey DEM exceeds 50 MB limit")

    filename = file.filename or "survey"
    lower = filename.lower()
    if lower.endswith((".tif", ".tiff")):
        if len(raw) < 4 or raw[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
            raise HTTPException(422, "Magic-byte firewall rejected '.tif' attachment: invalid GeoTIFF header")
        source_sha256 = hashlib.sha256(raw).hexdigest()
        attachment_id: str | None = None
    elif lower.endswith((".csv", ".geojson", ".json")):
        from app.services.ingestion.gateway import ingest_attachment
        from app.services.ingestion.store import AttachmentRejectedError

        try:
            ingested = ingest_attachment(
                raw,
                filename=filename,
                user_id=user_id,
                project_id=project_id,
            )
        except AttachmentRejectedError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
        source_sha256 = ingested.sha256
        attachment_id = ingested.attachment_id
    else:
        raise HTTPException(
            400,
            "Unsupported DEM format. Upload a GeoTIFF (.tif/.tiff), CSV (.csv), or GeoJSON (.geojson).",
        )

    from app.services.geospatial.terrain import (
        parse_csv_dem,
        parse_geojson_dem,
        parse_geotiff_dem,
        save_project_dem,
    )

    try:
        if lower.endswith((".tif", ".tiff")):
            dem = parse_geotiff_dem(
                raw,
                filename=filename,
                vertical_datum=vertical_datum,
                elevation_unit=elevation_unit,
            )
        elif lower.endswith(".csv"):
            dem = parse_csv_dem(
                raw.decode("utf-8-sig"),
                filename=filename,
                vertical_datum=vertical_datum,
                elevation_unit=elevation_unit,
            )
        elif lower.endswith((".geojson", ".json")):
            dem = parse_geojson_dem(
                json.loads(raw.decode("utf-8-sig")),
                filename=filename,
                vertical_datum=vertical_datum,
                elevation_unit=elevation_unit,
            )
        else:
            raise HTTPException(
                400,
                "Unsupported DEM format. Upload a GeoTIFF (.tif/.tiff), CSV (.csv), or GeoJSON (.geojson).",
            )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"Could not parse survey DEM: {exc}") from exc

    if isinstance(dem, dict):
        dem["source_sha256"] = source_sha256
        if attachment_id is not None:
            dem["attachment_id"] = attachment_id
    try:
        save_project_dem(project_id, dem, db=db, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    return dem


@router.get("/{project_id}/survey-dem")
def get_project_survey_dem(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    require_project_access(db, project_id, user_id, min_role="viewer")
    from app.services.geospatial.terrain import load_project_dem

    try:
        dem = load_project_dem(project_id, db=db, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    if dem is None:
        return {"available": False, "dem": None}
    return {"available": True, "dem": dem}


@router.delete("/{project_id}/survey-dem")
def remove_project_survey_dem(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    require_project_access(db, project_id, user_id, min_role="owner")
    from app.services.geospatial.terrain import delete_project_dem

    try:
        deleted = delete_project_dem(project_id, db=db, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    return {"deleted": deleted}


@router.post("/{project_id}/import-ifc")
async def import_project_ifc(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    require_project_access(db, project_id, user_id, min_role="editor")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty IFC file")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(413, "IFC file exceeds 50 MB limit")

    filename = file.filename or "reference.ifc"
    from app.services.exports.ifc_import import parse_ifc_to_glb
    from app.services.ingestion.gateway import ingest_attachment
    from app.services.ingestion.store import AttachmentRejectedError

    gw_name = filename if filename.lower().endswith(".ifc") else f"{filename}.ifc"
    try:
        ingested = ingest_attachment(
            raw,
            filename=gw_name,
            user_id=user_id,
            project_id=project_id,
        )
    except AttachmentRejectedError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc

    try:
        result = parse_ifc_to_glb(raw, filename=filename)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"Could not parse IFC file: {exc}") from exc
    if isinstance(result, dict):
        result.setdefault("source_sha256", ingested.sha256)
        result.setdefault("attachment_id", ingested.attachment_id)
    return result


@router.get("/{project_id}/spatial-hazards")
async def get_project_spatial_hazards(
    project_id: int,
    waterway_buffer_m: float = 30.0,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    site_geojson = project.boundary_geojson or project.alignment_geojson
    if site_geojson is None and project.center_lat is not None and project.center_lng is not None:
        pad = 0.0012
        lng, lat = float(project.center_lng), float(project.center_lat)
        site_geojson = {
            "type": "Polygon",
            "coordinates": [[[lng - pad, lat - pad], [lng + pad, lat - pad], [lng + pad, lat + pad], [lng - pad, lat + pad], [lng - pad, lat - pad]]],
        }
    if site_geojson is None:
        return {"type": "FeatureCollection", "features": [], "summary": {}}

    from app.services.geospatial.osm_overpass import fetch_osm_features
    from app.services.geospatial.spatial_analysis import bbox_with_buffer, build_spatial_hazards
    from app.services.geospatial.terrain import load_project_dem

    bbox = bbox_with_buffer(site_geojson)
    osm_features: list[dict[str, Any]] = []
    try:
        osm_data = await fetch_osm_features(bbox)
        osm_features = osm_data.get("features") or []
    except Exception:
        osm_features = []

    try:
        dem = load_project_dem(project_id, db=db, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    elev_grid = dem.get("grid") if dem else None
    grid_bounds = (
        (
            float(dem["bounds"]["south"]),
            float(dem["bounds"]["west"]),
            float(dem["bounds"]["north"]),
            float(dem["bounds"]["east"]),
        )
        if dem and dem.get("bounds")
        else None
    )

    return build_spatial_hazards(
        site_geojson=site_geojson,
        context_features=osm_features,
        elevation_grid=elev_grid,
        grid_bounds=grid_bounds,
        waterway_buffer_m=max(10.0, min(150.0, float(waterway_buffer_m))),
        db=db,
        use_postgis=IS_POSTGRES,
    )


from pydantic import BaseModel, ConfigDict, Field as PydField  # noqa: E402
from typing import Literal as _Literal  # noqa: E402
from app.core.project_access import (  # noqa: E402
    ALL_STUDIOS,
    require_project_access,
    upsert_project_member,
)
from app.db.models import ProjectMember  # noqa: E402


class ProjectMemberUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    user_id: int | None = PydField(default=None, gt=0)
    email: str | None = PydField(default=None, min_length=3, max_length=255)
    role: _Literal["owner", "editor", "reviewer", "viewer"] = "editor"
    allowed_studios: list[_Literal["architecture", "structural", "mepf", "civil"]] = PydField(
        default_factory=lambda: list(ALL_STUDIOS)
    )


class ProjectMemberOut(BaseModel):
    user_id: int
    name: str | None = None
    email: str | None = None
    role: str
    allowed_studios: list[str]
    is_owner: bool = False


@router.get("/{project_id}/members", response_model=list[ProjectMemberOut])
def list_project_members_route(
    project_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, current_user_id, min_role="viewer")
    rows = db.query(ProjectMember).filter(ProjectMember.project_id == project.id).all()
    by_uid: dict[int, ProjectMemberOut] = {}
    if project.user_id is not None:
        owner = db.get(User, project.user_id)
        by_uid[project.user_id] = ProjectMemberOut(
            user_id=project.user_id,
            name=owner.name if owner else None,
            email=owner.email if owner else None,
            role="owner",
            allowed_studios=list(ALL_STUDIOS),
            is_owner=True,
        )
    for m in rows:
        u = db.get(User, m.user_id)
        by_uid[m.user_id] = ProjectMemberOut(
            user_id=m.user_id,
            name=u.name if u else None,
            email=u.email if u else None,
            role="owner" if m.user_id == project.user_id else m.role,
            allowed_studios=list(ALL_STUDIOS) if m.user_id == project.user_id else list(m.allowed_studios_json or []),
            is_owner=m.user_id == project.user_id,
        )
    return sorted(by_uid.values(), key=lambda x: (not x.is_owner, x.user_id))


@router.post("/{project_id}/members", response_model=ProjectMemberOut, status_code=201)
def add_or_update_project_member_route(
    project_id: int,
    payload: ProjectMemberUpsertRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, current_user_id, min_role="owner")
    target_uid = payload.user_id
    if target_uid is None:
        if not payload.email:
            raise HTTPException(status_code=422, detail="Provide either user_id or email.")
        target_user = db.query(User).filter(User.email.ilike(payload.email.strip())).first()
        if target_user is None:
            raise HTTPException(status_code=404, detail="Target user not found")
        target_uid = target_user.id
    member = upsert_project_member(db, project, target_uid, payload.role, list(payload.allowed_studios))
    db.commit()
    u = db.get(User, member.user_id)
    return ProjectMemberOut(
        user_id=member.user_id,
        name=u.name if u else None,
        email=u.email if u else None,
        role=member.role,
        allowed_studios=list(member.allowed_studios_json or []),
        is_owner=member.user_id == project.user_id,
    )


@router.delete("/{project_id}/members/{member_user_id}", status_code=204)
def remove_project_member_route(
    project_id: int,
    member_user_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    project, _, _ = require_project_access(db, project_id, current_user_id, min_role="owner")
    if member_user_id == project.user_id:
        raise HTTPException(status_code=400, detail="Cannot remove the primary project owner")
    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project.id, ProjectMember.user_id == member_user_id)
        .first()
    )
    if member is not None:
        db.delete(member)
        db.commit()

