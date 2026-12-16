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

    project = Project(user_id=user.id, **payload.model_dump())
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
    project=get_owned_project(project_id,db,user_id)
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
    return (
        db.query(Project)
        .filter(Project.user_id == user_id)
        .order_by(Project.updated_at.desc())
        .all()
    )


@router.get("/summaries")
def project_summaries(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    """Batch health flags for dashboard — avoids N+1 per-project fetches."""
    from app.db.models import DesignScenario, QuantityEstimate, SiteAnalysis

    projects = (
        db.query(Project)
        .filter(Project.user_id == user_id)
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


@router.get("/demo", response_model=ProjectOut)
def get_demo_project(db: Session = Depends(get_db)):
    """Return the read-only seeded demo without exposing any private project."""
    from app.core.startup_security import is_secure_environment
    if is_secure_environment(settings.ENVIRONMENT):
        raise HTTPException(404, "Development demo is unavailable in production")
    from app.db.demo_seed import ensure_demo_project_for_user

    project = ensure_demo_project_for_user(db, DEV_USER_ID)
    if project is None:
        raise HTTPException(404, "Demo project not available")
    db.commit()
    db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    return get_owned_project(project_id, db, user_id)


@router.get("/{project_id}/validation")
def get_project_validation(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    """Readiness checks before design generation, BOQ, and exports."""
    from app.services.project_validation import validate_project

    project = get_owned_project(project_id, db, user_id)
    return validate_project(db, project)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    project = get_owned_project(project_id, db, user_id)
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
def delete_project(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    project = get_owned_project(project_id, db, user_id)
    # New engineering foreign keys retain provenance. Fail explicitly rather
    # than orphaning evidence on SQLite or surfacing a FK error on PostGIS.
    from app.db.models import AuditLog, Base, DesignScenario, GeneratedFile, QuantityEstimate, UsageEvent
    retained = ("building_plans", "terrain_datasets", "ground_samples", "model_placements", "survey_control_points", "survey_validation_runs",
                "engineering_analyses", "constraint_datasets", "engineering_audit_events", "saved_camera_views", "project_map_preferences")
    for name in retained:
        table = Base.metadata.tables[name]
        if db.execute(table.select().where(table.c.project_id == project_id).limit(1)).first():
            raise HTTPException(409, "Project contains retained engineering records. Deletion requires an explicit evidence-retention policy; no records were removed.")
    # Nullify nullable project audit/usage links and clear dependent BOQ/file children in FK order before deleting the project.
    db.query(UsageEvent).filter(UsageEvent.project_id == project_id).update({UsageEvent.project_id: None}, synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.project_id == project_id).update({AuditLog.project_id: None}, synchronize_session=False)
    db.query(GeneratedFile).filter(GeneratedFile.project_id == project_id).delete(synchronize_session=False)
    scenario_ids = [row[0] for row in db.query(DesignScenario.id).filter(DesignScenario.project_id == project_id).all()]
    if scenario_ids:
        db.query(QuantityEstimate).filter(QuantityEstimate.design_scenario_id.in_(scenario_ids)).delete(synchronize_session=False)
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
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    get_owned_project(project_id, db, user_id)
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty survey DEM file")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(413, "Survey DEM exceeds 50 MB limit")

    filename = file.filename or "survey"
    lower = filename.lower()
    from app.services.geospatial.terrain import (
        parse_csv_dem,
        parse_geojson_dem,
        parse_geotiff_dem,
        save_project_dem,
    )

    try:
        if lower.endswith((".tif", ".tiff")):
            dem = parse_geotiff_dem(raw, filename=filename)
        elif lower.endswith(".csv"):
            dem = parse_csv_dem(raw.decode("utf-8-sig"), filename=filename)
        elif lower.endswith((".geojson", ".json")):
            dem = parse_geojson_dem(json.loads(raw.decode("utf-8-sig")), filename=filename)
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

    save_project_dem(project_id, dem)
    return dem


@router.get("/{project_id}/survey-dem")
def get_project_survey_dem(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    get_owned_project(project_id, db, user_id)
    from app.services.geospatial.terrain import load_project_dem

    dem = load_project_dem(project_id)
    if dem is None:
        return {"available": False, "dem": None}
    return {"available": True, "dem": dem}


@router.delete("/{project_id}/survey-dem")
def remove_project_survey_dem(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    get_owned_project(project_id, db, user_id)
    from app.services.geospatial.terrain import delete_project_dem

    deleted = delete_project_dem(project_id)
    return {"deleted": deleted}


@router.post("/{project_id}/import-ifc")
async def import_project_ifc(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    get_owned_project(project_id, db, user_id)
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty IFC file")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(413, "IFC file exceeds 50 MB limit")

    filename = file.filename or "reference.ifc"
    from app.services.exports.ifc_import import parse_ifc_to_glb

    try:
        return parse_ifc_to_glb(raw, filename=filename)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"Could not parse IFC file: {exc}") from exc


@router.get("/{project_id}/spatial-hazards")
async def get_project_spatial_hazards(
    project_id: int,
    waterway_buffer_m: float = 30.0,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    project = get_owned_project(project_id, db, user_id)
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

    dem = load_project_dem(project_id)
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
