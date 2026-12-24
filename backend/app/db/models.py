from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import declarative_base, relationship

# Metadata imports must not construct/connect a runtime engine. Alembic imports
# these declarations before migrations exist. Engine startup is session.py's job.
from sqlalchemy.engine import make_url
from app.core.config import settings

IS_POSTGRES = make_url(settings.DATABASE_URL).get_backend_name() == 'postgresql'

Base = declarative_base()
from app.db.recovery_schema import tables as _recovery_tables
_recovery_tables(Base.metadata)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=True)
    role = Column(String(20), default="user", nullable=False, index=True)
    plan = Column(String(20), default="free", nullable=False, index=True)
    preferences_json = Column(JSON, nullable=True)
    billing_profile_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ProjectFolder(Base):
    __tablename__ = "project_folders"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_project_folders_user_name"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    color = Column(String(20), default="sage", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    projects = relationship("Project", back_populates="folder")


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    folder_id = Column(Integer, ForeignKey("project_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(255), nullable=False)
    project_type = Column(String(50), nullable=False, default="unclassified")  # Neutral workspace or legacy asset classification.
    status = Column(String(50), default="draft", nullable=False)
    units = Column(String(20), default="metric", nullable=False)
    location_name = Column(String(500), default="")
    center_lat = Column(Float, nullable=True)
    center_lng = Column(Float, nullable=True)
    # GeoJSON geometry is the source of truth in the API layer; on PostGIS we
    # additionally maintain a true geometry column for spatial queries.
    boundary_geojson = Column(JSON, nullable=True)   # Polygon
    alignment_geojson = Column(JSON, nullable=True)  # LineString (roads/pipelines/flyovers)
    # Survey workspace — engineering geometry stored in projected CRS (UTM)
    engineering_crs_epsg = Column(Integer, nullable=True)
    accuracy_tier = Column(String(32), default="visual", nullable=False)
    origin_lat = Column(Float, nullable=True)
    origin_lng = Column(Float, nullable=True)
    offset_e_m = Column(Float, nullable=True)
    offset_n_m = Column(Float, nullable=True)
    offset_h_m = Column(Float, nullable=True)
    survey_mode_enabled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    site_analyses = relationship("SiteAnalysis", back_populates="project", cascade="all, delete-orphan")
    scenarios = relationship("DesignScenario", back_populates="project", cascade="all, delete-orphan")
    files = relationship("GeneratedFile", back_populates="project", cascade="all, delete-orphan")
    survey_datasets = relationship("SurveyDataset", back_populates="project", cascade="all, delete-orphan")
    engineering_layers = relationship("EngineeringLayer", back_populates="project", cascade="all, delete-orphan")
    ground_control_points = relationship("GroundControlPoint", back_populates="project", cascade="all, delete-orphan")
    accuracy_reports = relationship("AccuracyReport", back_populates="project", cascade="all, delete-orphan")
    folder = relationship("ProjectFolder", back_populates="projects")


if IS_POSTGRES:
    from geoalchemy2 import Geometry

    Project.boundary_geom = Column("boundary_geom", Geometry("POLYGON", srid=4326), nullable=True)


class SiteAnalysis(Base):
    __tablename__ = "site_analyses"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    area_sqm = Column(Float, nullable=True)
    perimeter_m = Column(Float, nullable=True)
    elevation_min_m = Column(Float, nullable=True)
    elevation_max_m = Column(Float, nullable=True)
    slope_percent_estimate = Column(Float, nullable=True)
    nearby_roads_json = Column(JSON, nullable=True)
    existing_buildings_json = Column(JSON, nullable=True)
    risks_json = Column(JSON, nullable=True)
    raw_geojson = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    project = relationship("Project", back_populates="site_analyses")


class DesignScenario(Base):
    __tablename__ = "design_scenarios"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    input_parameters_json = Column(JSON, nullable=True)
    design_output_json = Column(JSON, nullable=True)
    assumptions_json = Column(JSON, nullable=True)
    status = Column(String(50), default="pending", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    project = relationship("Project", back_populates="scenarios")
    estimates = relationship("QuantityEstimate", back_populates="scenario", cascade="all, delete-orphan")
    model_revisions = relationship("ModelRevision", back_populates="scenario", cascade="all, delete-orphan")


class ModelRevision(Base):
    """Immutable editable-model snapshot for a design scenario."""

    __tablename__ = "model_revisions"
    __table_args__ = (
        UniqueConstraint("design_scenario_id", "revision_number", name="uq_model_revision_number"),
        UniqueConstraint("project_id", "id", name="uq_model_revision_project_id"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    design_scenario_id = Column(Integer, ForeignKey("design_scenarios.id"), nullable=False, index=True)
    revision_number = Column(Integer, nullable=False)
    document_json = Column(JSON, nullable=False)
    source = Column(String(32), default="manual_edit", nullable=False)
    prompt = Column(Text, nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)

    scenario = relationship("DesignScenario", back_populates="model_revisions")


class StructureGeneration(Base):
    """Durable canonical request and artifact publication record."""

    __tablename__ = "structure_generations"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key", name="uq_structure_generation_key"),)

    scenario_id = Column(Integer, ForeignKey("design_scenarios.id", ondelete="CASCADE"), primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    idempotency_key = Column(String(160), nullable=False)
    generation_request_hash = Column(String(64), nullable=False)
    job_id = Column(String(64), unique=True, nullable=True)
    state = Column(String(32), nullable=False, index=True)
    intent_json = Column(JSON, nullable=False)
    artifact_manifest_json = Column(JSON, nullable=True)
    result_json = Column(JSON, nullable=True)
    attempts = Column(Integer, default=0, nullable=False)
    last_error_json = Column(JSON, nullable=True)
    dispatch_after = Column(DateTime(timezone=True), index=True, nullable=True)


class BuildingPlan(Base):
    """Immutable AI proposal; approval pins a single generation job."""
    __tablename__ = "building_plans"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    parent_id = Column(Integer, ForeignKey("building_plans.id"), nullable=True)
    prompt = Column(Text, nullable=False)
    spec_json = Column(JSON, nullable=False)
    context_json = Column(JSON, nullable=False)
    context_hash = Column(String(64), nullable=False)
    provider_model = Column(String(255), nullable=False)
    scenario_id = Column(Integer, ForeignKey("design_scenarios.id"), nullable=True)
    job_id = Column(String(64), nullable=True, unique=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class QuantityEstimate(Base):
    __tablename__ = "quantity_estimates"

    id = Column(Integer, primary_key=True)
    design_scenario_id = Column(Integer, ForeignKey("design_scenarios.id"), nullable=False, index=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True, index=True)
    concrete_m3 = Column(Float, default=0)
    cement_bags = Column(Float, default=0)
    steel_kg = Column(Float, default=0)
    rebar_kg = Column(Float, default=0)
    excavation_m3 = Column(Float, default=0)
    backfill_m3 = Column(Float, default=0)
    formwork_sqm = Column(Float, default=0)
    asphalt_m3 = Column(Float, default=0)
    pipe_length_m = Column(Float, default=0)
    pipe_diameter_mm = Column(Float, default=0)
    total_cost_estimate = Column(Float, default=0)
    line_items_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    scenario = relationship("DesignScenario", back_populates="estimates")


class GeneratedFile(Base):
    __tablename__ = "generated_files"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    design_scenario_id = Column(Integer, ForeignKey("design_scenarios.id"), nullable=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True, index=True)
    file_type = Column(String(50), nullable=False)  # glb|pdf|csv|json|geojson
    file_url = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    project = relationship("Project", back_populates="files")


class RateItem(Base):
    __tablename__ = "rate_items"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    region = Column(String(100), default="default", nullable=False)
    item_code = Column(String(50), nullable=False, index=True)
    item_name = Column(String(255), nullable=False)
    unit = Column(String(20), nullable=False)
    rate = Column(Float, nullable=False)
    currency = Column(String(10), default="INR", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ProjectTemplate(Base):
    __tablename__ = "project_templates"

    id = Column(Integer, primary_key=True)
    project_type = Column(String(50), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    default_parameters_json = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SurveyDataset(Base):
    __tablename__ = "survey_datasets"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    kind = Column(String(32), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    storage_key = Column(String(512), nullable=True)
    source = Column(String(255), nullable=True)
    capture_date = Column(DateTime(timezone=True), nullable=True)
    crs_epsg = Column(Integer, nullable=True)
    pixel_size_m = Column(Float, nullable=True)
    rmse_h_m = Column(Float, nullable=True)
    rmse_v_m = Column(Float, nullable=True)
    accuracy_tier = Column(String(32), default="gis_grade", nullable=False)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    project = relationship("Project", back_populates="survey_datasets")
    layers = relationship("EngineeringLayer", back_populates="survey_dataset")


# Versioned terrain is introduced beside SurveyDataset.  The legacy table is
# intentionally retained until an audited backfill and cutover are complete.
class TerrainDataset(Base):
    __tablename__ = "terrain_datasets"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    kind = Column(String(32), nullable=False, default="SURVEY_TERRAIN")
    legacy_provenance = Column(Boolean, nullable=False, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    versions = relationship("TerrainDatasetVersion", back_populates="dataset", cascade="all, delete-orphan")


class TerrainDatasetVersion(Base):
    __tablename__ = "terrain_dataset_versions"
    __table_args__ = (UniqueConstraint("terrain_dataset_id", "version", name="uq_terrain_dataset_version"),)
    id = Column(Integer, primary_key=True)
    terrain_dataset_id = Column(Integer, ForeignKey("terrain_datasets.id"), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    processing_state = Column(String(32), nullable=False, default="UPLOADED")
    horizontal_crs_type = Column(String(32), nullable=False, default="UNKNOWN")
    horizontal_crs_code = Column(String(64), nullable=True)
    vertical_reference_json = Column(JSON, nullable=True)
    vertical_resolution_state = Column(String(32), nullable=False, default="NOT_CHECKED")
    source_unit = Column(String(32), nullable=False, default="UNKNOWN")
    coverage_geojson = Column(JSON, nullable=True)
    cesium_ion_asset_id = Column(Integer, nullable=True)
    source_file_name = Column(String(255), nullable=True)
    source_file_hash = Column(String(128), nullable=True)
    validation_state = Column(String(32), nullable=False, default="NOT_RUN")
    ready_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    dataset = relationship("TerrainDataset", back_populates="versions")


class ActiveTerrainConfiguration(Base):
    __tablename__ = "active_terrain_configuration"
    project_id = Column(Integer, ForeignKey("projects.id"), primary_key=True)
    terrain_dataset_id = Column(Integer, ForeignKey("terrain_datasets.id"), nullable=False)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=False)
    activated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    activated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    revision = Column(Integer, nullable=False, default=1)

class ModelPlacement(Base):
    __tablename__ = "model_placements"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=False, unique=True, index=True)
    placement_mode = Column(String(24), nullable=False, default="GROUND_RELATIVE")
    height_reference = Column(String(24), nullable=False, default="TERRAIN")
    placement_state = Column(String(24), nullable=False, default="UNPLACED")
    anchor_longitude = Column(Float, nullable=False)
    anchor_latitude = Column(Float, nullable=False)
    anchor_elevation = Column(Float, nullable=True)
    elevation_resolution = Column(String(24), nullable=False, default="UNKNOWN", server_default="UNKNOWN")
    elevation_provenance_json = Column(JSON, nullable=True)
    anchor_vertical_reference_json = Column(JSON, nullable=True)
    anchor_heading_deg = Column(Float, nullable=False, default=0)
    elevation_offset = Column(Float, nullable=False, default=0)
    anchor_locked = Column(Boolean, nullable=False, default=True)
    terrain_dataset_id = Column(Integer, ForeignKey("terrain_datasets.id"), nullable=True)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=True)
    local_transform_json = Column(JSON, nullable=False, default=dict)
    accepted_ground_sample_id = Column(Integer, nullable=True)
    legacy_placement = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

class GroundSample(Base):
    __tablename__ = "ground_samples"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    placement_id = Column(Integer, ForeignKey("model_placements.id"), nullable=True, index=True)
    longitude = Column(Float, nullable=False)
    latitude = Column(Float, nullable=False)
    elevation = Column(Float, nullable=True)
    status = Column(String(24), nullable=False, default="NOT_SAMPLED")
    source = Column(String(24), nullable=False, default="NONE")
    terrain_dataset_id = Column(Integer, ForeignKey("terrain_datasets.id"), nullable=True)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=True)
    vertical_reference_json = Column(JSON, nullable=True)
    failure_reason = Column(Text, nullable=True)
    sampled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class TerrainSourceFile(Base):
    __tablename__ = "terrain_source_files"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=False)
    storage_key = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SurveyControlPoint(Base):
    __tablename__ = "survey_control_points"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False)
    reference_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SurveyValidationRun(Base):
    __tablename__ = "survey_validation_runs"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=False)
    algorithm_version = Column(String(64), nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(24), nullable=False)
    result_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SurveyCheckpointResidual(Base):
    __tablename__ = "survey_checkpoint_residuals"
    id = Column(Integer, primary_key=True)
    validation_run_id = Column(Integer, ForeignKey("survey_validation_runs.id"), nullable=False, index=True)
    checkpoint_id = Column(Integer, ForeignKey("survey_control_points.id"), nullable=False)
    status = Column(String(24), nullable=False)
    result_json = Column(JSON, nullable=False)


class EngineeringAnalysis(Base):
    __tablename__ = "engineering_analyses"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=True)
    analysis_type = Column(String(64), nullable=False)
    algorithm_version = Column(String(64), nullable=False)
    constraint_versions_json = Column(JSON, nullable=False, default=list)
    dependency_ids_json = Column(JSON, nullable=False, default=list)
    status = Column(String(24), nullable=False, default="UNKNOWN")
    result_json = Column(JSON, nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StructureGroundCheck(Base):
    __tablename__ = "structure_ground_checks"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    analysis_id = Column(Integer, ForeignKey("engineering_analyses.id"), nullable=False)
    component_id = Column(String(255), nullable=False)
    ground_sample_id = Column(Integer, ForeignKey("ground_samples.id"), nullable=True)
    status = Column(String(24), nullable=False)
    result_json = Column(JSON, nullable=False)


class ConstraintDataset(Base):
    __tablename__ = "constraint_datasets"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    kind = Column(String(64), nullable=False)
    metadata_json = Column(JSON, nullable=False)
    geometry_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EngineeringAuditEvent(Base):
    __tablename__ = "engineering_audit_events"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(100), nullable=False)
    terrain_version_id = Column(Integer, ForeignKey("terrain_dataset_versions.id"), nullable=True)
    before_json = Column(JSON, nullable=True)
    after_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SavedCameraView(Base):
    __tablename__ = "saved_camera_views"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    camera_json = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ProjectMapPreferences(Base):
    __tablename__ = "project_map_preferences"
    project_id = Column(Integer, ForeignKey("projects.id"), primary_key=True)
    preferences_json = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class EngineeringLayer(Base):
    __tablename__ = "engineering_layers"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    survey_dataset_id = Column(Integer, ForeignKey("survey_datasets.id"), nullable=True, index=True)
    layer_type = Column(String(64), nullable=False, index=True)
    name = Column(String(255), default="", nullable=False)
    width_m = Column(Float, nullable=True)
    properties_json = Column(JSON, nullable=True)
    accuracy_tier = Column(String(32), default="gis_grade", nullable=False)
    source = Column(String(255), nullable=True)
    capture_date = Column(DateTime(timezone=True), nullable=True)
    crs_epsg = Column(Integer, nullable=True)
    pixel_size_m = Column(Float, nullable=True)
    rmse_h_m = Column(Float, nullable=True)
    rmse_v_m = Column(Float, nullable=True)
    geom_geojson = Column(JSON, nullable=True)
    geom_wgs84_geojson = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    project = relationship("Project", back_populates="engineering_layers")
    survey_dataset = relationship("SurveyDataset", back_populates="layers")


if IS_POSTGRES:
    EngineeringLayer.geom = Column("geom", Geometry("GEOMETRY", srid=0), nullable=True)


class GroundControlPoint(Base):
    __tablename__ = "ground_control_points"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(64), nullable=False)
    source = Column(String(32), default="manual", nullable=False)
    lng = Column(Float, nullable=False)
    lat = Column(Float, nullable=False)
    ellipsoid_h_m = Column(Float, nullable=True)
    easting_m = Column(Float, nullable=True)
    northing_m = Column(Float, nullable=True)
    orthometric_h_m = Column(Float, nullable=True)
    horizontal_accuracy_m = Column(Float, nullable=True)
    vertical_accuracy_m = Column(Float, nullable=True)
    map_derived_e_m = Column(Float, nullable=True)
    map_derived_n_m = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    project = relationship("Project", back_populates="ground_control_points")


class AccuracyReport(Base):
    __tablename__ = "accuracy_reports"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    tier_result = Column(String(32), nullable=False)
    passed = Column(Boolean, default=False, nullable=False)
    report_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    project = relationship("Project", back_populates="accuracy_reports")


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    units = Column(Integer, default=1, nullable=False)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(100), nullable=False, index=True)
    entity_type = Column(String(100), nullable=True, index=True)
    entity_id = Column(String(100), nullable=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    metadata_json = Column(JSON, nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class BimCoordinationIssue(Base):
    __tablename__ = "bim_coordination_issues"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    revision_id = Column(Integer, nullable=True, index=True)
    clash_key = Column(String(64), nullable=False, index=True)
    title = Column(String(280), nullable=False)
    description = Column(Text, nullable=True)
    discipline_a = Column(String(16), nullable=False, default="STR")
    discipline_b = Column(String(16), nullable=False, default="MEP")
    clash_type = Column(String(32), nullable=False, default="hard")  # hard | clearance | duplicate | manual
    severity = Column(String(24), nullable=False, default="major")  # critical | major | minor
    status = Column(String(32), nullable=False, default="open", index=True)  # open | in_review | resolved | approved_exception
    assigned_to = Column(String(120), nullable=True)
    component_a_id = Column(String(180), nullable=False, default="")
    component_b_id = Column(String(180), nullable=False, default="")
    component_a_name = Column(String(220), nullable=True)
    component_b_name = Column(String(220), nullable=True)
    centroid_xyz_json = Column(JSON, nullable=True)
    penetration_mm = Column(Float, nullable=False, default=0.0)
    viewpoint_json = Column(JSON, nullable=True)
    comments_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FederatedModel(Base):
    __tablename__ = "federated_models"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    discipline = Column(String(16), nullable=False, default="MEP", index=True)  # STR | ARCH | MEP | DET | GEO
    source_filename = Column(String(260), nullable=True)
    offset_xyz_json = Column(JSON, nullable=True)
    rotation_z_deg = Column(Float, nullable=False, default=0.0)
    component_count = Column(Integer, nullable=False, default=0)
    components_json = Column(JSON, nullable=False)
    visible = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class ProjectMember(Base):
    """Per-project collaborator membership and studio-scoped edit permissions."""

    __tablename__ = "project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_member_user"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False, default="viewer")  # owner | editor | reviewer | viewer
    allowed_studios_json = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProjectHead(Base):
    """Single authoritative head pointer and monotonic event sequence per project."""

    __tablename__ = "project_heads"

    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    canonical_scenario_id = Column(Integer, ForeignKey("design_scenarios.id"), nullable=True)
    head_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    head_etag = Column(String(128), nullable=False, default="")
    collaborative_mode = Column(Boolean, nullable=False, default=True)
    event_sequence = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PipelineCommand(Base):
    """Scoped idempotency, execution audit, and inverse-patch log for collaborative pipeline commands."""

    __tablename__ = "pipeline_commands"
    __table_args__ = (
        UniqueConstraint("project_id", "actor_id", "command_id", name="uq_pipeline_command_idempotency"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    command_id = Column(String(160), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    payload_hash = Column(String(64), nullable=False)
    base_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    result_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True, index=True)
    status = Column(String(20), nullable=False, default="running", index=True)  # running | succeeded | failed
    operation_patch_json = Column(JSON, nullable=True)
    response_json = Column(JSON, nullable=True)
    error_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ProjectEvent(Base):
    """Ordered project-level event stream for SSE synchronization and gap replay."""

    __tablename__ = "project_events"
    __table_args__ = (
        UniqueConstraint("project_id", "sequence", name="uq_project_event_sequence"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    event_type = Column(String(64), nullable=False, index=True)
    revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    etag = Column(String(128), nullable=False, default="")
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    zone_id = Column(String(64), nullable=True)
    studio_id = Column(String(32), nullable=True)
    part_id = Column(String(64), nullable=True)
    payload_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class CadDocumentBlob(Base):
    """Content-addressed, tenant-scoped compressed CadDocumentV1 snapshot blobs."""

    __tablename__ = "cad_document_blobs"

    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True, nullable=False)
    blob_sha256 = Column(String(64), primary_key=True, nullable=False)
    studio_id = Column(String(32), nullable=False, default="architecture", server_default="architecture", index=True)
    schema_version = Column(String(24), nullable=False, default="cad2d/1")
    compression = Column(String(16), nullable=False, default="zlib")
    byte_size = Column(Integer, nullable=False)
    entity_count = Column(Integer, nullable=False, default=0)
    sheet_count = Column(Integer, nullable=False, default=1)
    payload_bytes = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CadCommandJournal(Base):
    """Idempotent CAS command journal for 2D CAD operations with inverse undo patches."""

    __tablename__ = "cad_command_journal"
    __table_args__ = (
        UniqueConstraint("project_id", "studio_id", "journal_seq", name="uq_cad_journal_studio_seq"),
        UniqueConstraint("project_id", "studio_id", "actor_id", "command_id", name="uq_cad_journal_studio_idempotency"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, default="architecture", server_default="architecture", index=True)
    journal_seq = Column(Integer, nullable=False)
    command_id = Column(String(160), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    base_blob_sha256 = Column(String(64), nullable=False)
    result_blob_sha256 = Column(String(64), nullable=False)
    cad_etag = Column(String(128), nullable=False)
    ops_json = Column(JSON, nullable=False)
    inverse_patch_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CadEntityLock(Base):
    """Advisory entity/layer/sheet lease locks for multi-user 2D CAD collaboration."""

    __tablename__ = "cad_entity_locks"
    __table_args__ = (
        UniqueConstraint("project_id", "studio_id", "target_kind", "target_id", name="uq_cad_entity_lock_studio_target"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    target_kind = Column(String(16), nullable=False)  # entity | layer | sheet
    target_id = Column(String(128), nullable=False)
    holder_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, default="architecture", server_default="architecture")
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CadExternalRef(Base):
    """Pinned external drawing/underlay references (XREFs) with layer overrides."""

    __tablename__ = "cad_external_refs"
    __table_args__ = (
        UniqueConstraint("project_id", "studio_id", "xref_id", name="uq_cad_xref_studio_id"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, default="architecture", server_default="architecture")
    xref_id = Column(String(128), nullable=False)
    mode = Column(String(16), nullable=False, default="overlay")  # overlay | attach | bind
    source_kind = Column(String(32), nullable=False)
    source_ref_id = Column(String(128), nullable=False)
    pinned_sha256 = Column(String(64), nullable=False)
    transform_json = Column(JSON, nullable=False)
    layer_overrides_json = Column(JSON, nullable=False)
    status = Column(String(24), nullable=False, default="active")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CadSheetPublication(Base):
    """ISO 19650 CDE-tracked sheet publication manifest and SHA-256 provenance."""

    __tablename__ = "cad_sheet_publications"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, default="architecture", server_default="architecture", index=True)
    revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True, index=True)
    sheet_id = Column(String(128), nullable=False)
    container_id = Column(String(160), nullable=False)
    cde_state = Column(String(24), nullable=False, default="WIP")
    suitability_code = Column(String(8), nullable=False, default="S0")
    readiness_state = Column(String(32), nullable=False, default="PRELIMINARY")
    engine_id = Column(String(32), nullable=False)
    format = Column(String(16), nullable=False)
    file_sha256 = Column(String(64), nullable=False)
    manifest_json = Column(JSON, nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StudioWorkingModel(Base):
    """Per-studio isolated authoritative working model (drafts, AI proposals, review status)."""

    __tablename__ = "studio_working_models"
    __table_args__ = (
        UniqueConstraint("project_id", "studio_id", name="uq_studio_working_model"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="draft")  # draft | published | approved | rejected | stale | needs_pull
    working_revision_number = Column(Integer, nullable=False, default=1)
    working_etag = Column(String(64), nullable=False, default="")
    working_doc_sha256 = Column(String(64), nullable=False, default="")
    base_federated_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    published_federated_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    authoritative_doc_json = Column(JSON, nullable=False, default=dict)
    cad2d_blob_sha256 = Column(String(64), nullable=True)
    analysis_snapshot_json = Column(JSON, nullable=True)
    pending_ai_proposals_json = Column(JSON, nullable=False, default=list)
    rejection_reason = Column(Text, nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class StudioPublishHistory(Base):
    """Audit trail of per-studio checkpoints, publishes, pulls, approvals, rejections, and rollbacks."""

    __tablename__ = "studio_publish_history"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, index=True)
    action = Column(String(32), nullable=False)  # checkpoint | publish | pull | approve | reject | rollback
    working_revision_number = Column(Integer, nullable=False)
    federated_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    diff_summary_json = Column(JSON, nullable=False, default=dict)
    qa_passed = Column(Boolean, nullable=False, default=True)
    blocking_clash_count = Column(Integer, nullable=False, default=0)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class StudioRevalidationRun(Base):
    """Publish-triggered downstream studio revalidation DAG runs with supersession & fencing."""

    __tablename__ = "studio_revalidation_runs"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger_publish_id = Column(Integer, ForeignKey("studio_publish_history.id"), nullable=True)
    trigger_studio = Column(String(32), nullable=False)
    target_studio = Column(String(32), nullable=False, index=True)
    source_federated_revision_id = Column(Integer, ForeignKey("model_revisions.id"), nullable=True)
    affected_dag_nodes_json = Column(JSON, nullable=False, default=list)
    status = Column(String(32), nullable=False, default="queued", index=True)  # queued | running | passed | attention_required | failed | superseded
    summary_json = Column(JSON, nullable=False, default=dict)
    ai_proposal_json = Column(JSON, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ModelElementLease(Base):
    """Cross-modal advisory leases for 3D components/zones and 2D entities/layers/sheets."""

    __tablename__ = "model_element_leases"
    __table_args__ = (
        UniqueConstraint("project_id", "studio_id", "scope", "target_id", name="uq_model_element_lease"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, index=True)
    scope = Column(String(24), nullable=False)  # entity | layer | sheet | component | zone
    target_id = Column(String(128), nullable=False)
    holder_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StudioPresence(Base):
    """Live per-studio user presence and active workflow stage / element selection."""

    __tablename__ = "studio_presence"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", "studio_id", name="uq_studio_presence"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    studio_id = Column(String(32), nullable=False, index=True)
    workflow_stage = Column(String(24), nullable=False, default="plan")
    selected_element_uid = Column(String(128), nullable=True)
    last_seen_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class PreProjectConversation(Base):
    """Pre-project assistant conversation thread migrated atomically on project creation."""

    __tablename__ = "pre_project_conversations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','migrated','expired','dismissed')",
            name="ck_pre_project_conv_status",
        ),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False, default="New Design Session")
    status = Column(String(32), nullable=False, default="active")
    migrated_project_id = Column(Integer, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    migrated_conversation_id = Column(
        String(64),
        ForeignKey("project_conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)


class PreProjectMessage(Base):
    """Ordered messages in a pre-project assistant conversation."""

    __tablename__ = "pre_project_messages"
    __table_args__ = (
        UniqueConstraint("pre_conversation_id", "sequence", name="uq_pre_proj_msg_seq"),
        CheckConstraint("role IN ('USER','ASSISTANT','SYSTEM_EVENT')", name="ck_pre_proj_msg_role"),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    pre_conversation_id = Column(
        String(64),
        ForeignKey("pre_project_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_request_id = Column(String(128), nullable=True)
    sequence = Column(Integer, nullable=False)
    role = Column(String(24), nullable=False)
    content_json = Column(JSON, nullable=False)
    clarification_state_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class ProjectCreationReceipt(Base):
    """Idempotent receipt linking pre-project thread migration to created project."""

    __tablename__ = "project_creation_receipts"
    __table_args__ = (
        UniqueConstraint("owner_user_id", "creation_client_request_id", name="uq_proj_create_req"),
        UniqueConstraint("pre_conversation_id", name="uq_proj_create_preconv"),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    creation_client_request_id = Column(String(128), nullable=False)
    pre_conversation_id = Column(
        String(64),
        ForeignKey("pre_project_conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    project_conversation_id = Column(
        String(64),
        ForeignKey("project_conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    package_hash = Column(String(64), nullable=False)
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class LicensedEngineerCredential(Base):
    """Server-verified PE/SE credential registry backing PROFESSIONALLY_APPROVED sign-off."""

    __tablename__ = "licensed_engineer_credentials"
    __table_args__ = (
        UniqueConstraint(
            "licensing_authority",
            "jurisdiction",
            "license_number",
            name="uq_licensed_cred_authority_num",
        ),
        CheckConstraint(
            "status IN ('PENDING_VERIFICATION','VERIFIED','EXPIRED','REVOKED','SUSPENDED')",
            name="ck_licensed_cred_status",
        ),
        CheckConstraint(
            "verification_method IS NULL OR verification_method IN "
            "('REGISTRY_API','ADMIN_DOCUMENT_ATTESTATION','DIGITAL_SIGNATURE_CERT')",
            name="ck_licensed_cred_method",
        ),
        CheckConstraint(
            "verified_by_actor_id IS NULL OR verified_by_actor_id <> user_id",
            name="ck_licensed_cred_no_self_verify",
        ),
    )

    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    license_number = Column(String(128), nullable=False)
    licensing_authority = Column(String(160), nullable=False)
    jurisdiction = Column(String(64), nullable=False)
    disciplines_json = Column(JSON, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING_VERIFICATION")
    verification_method = Column(String(48), nullable=True)
    verified_by_actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    evidence_document_sha256 = Column(String(64), nullable=True)
    issued_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revocation_reason = Column(Text, nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class LicensedCredentialAuditEvent(Base):
    """Immutable lifecycle audit trail for PE/SE credential state transitions."""

    __tablename__ = "licensed_credential_audit_events"

    id = Column(Integer, primary_key=True)
    credential_id = Column(
        String(64),
        ForeignKey("licensed_engineer_credentials.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(32), nullable=False)
    previous_status = Column(String(32), nullable=True)
    new_status = Column(String(32), nullable=False)
    reason = Column(Text, nullable=True)
    snapshot_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class AssistantSpendReservation(Base):
    """Primary-DB per-user AI spend reservation and settlement ledger."""

    __tablename__ = "assistant_spend_reservations"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id", "round_index", name="uq_spend_res_user_req_round"),
        CheckConstraint(
            "status IN ('RESERVED','SETTLED','RELEASED','INTERRUPTED')",
            name="ck_spend_res_status",
        ),
    )

    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    project_id = Column(Integer, nullable=True)
    pre_conversation_id = Column(String(64), nullable=True)
    request_id = Column(String(64), nullable=False)
    round_index = Column(Integer, nullable=False, default=0)
    model = Column(String(96), nullable=False)
    status = Column(String(24), nullable=False)
    reserved_usd = Column(Float, nullable=False)
    actual_usd = Column(Float, nullable=True)
    reserved_tokens = Column(Integer, nullable=False)
    actual_tokens = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    settled_at = Column(DateTime(timezone=True), nullable=True)


class AssistantDraftSession(Base):
    """Isolated AI staging draft session before explicit human acceptance."""

    __tablename__ = "assistant_draft_sessions"
    __table_args__ = (
        CheckConstraint(
            "target_scope IN ('project_head','working_branch','new_project')",
            name="ck_draft_session_target",
        ),
        CheckConstraint(
            "status IN ('ACTIVE','STALE','CONFLICT','ACCEPTED','DISMISSED','CANCELLED_GATEWAY_DISABLED')",
            name="ck_draft_session_status",
        ),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    pre_conversation_id = Column(
        String(64),
        ForeignKey("pre_project_conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    studio_id = Column(String(32), nullable=True)
    target_scope = Column(String(24), nullable=False)
    status = Column(String(32), nullable=False, default="ACTIVE")
    current_version = Column(Integer, nullable=False, default=1)
    source_snapshot_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class AssistantDraftBlob(Base):
    """Content-addressed compressed payload blob for staged assistant drafts."""

    __tablename__ = "assistant_draft_blobs"

    sha256 = Column(String(64), primary_key=True)
    payload_bytes = Column(LargeBinary, nullable=False)
    byte_length = Column(Integer, nullable=False)
    compression = Column(String(16), nullable=False, default="zlib")
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class AssistantDraftVersion(Base):
    """Versioned snapshot of staged 2D/3D diffs and conflict checks for an assistant draft."""

    __tablename__ = "assistant_draft_versions"
    __table_args__ = (
        UniqueConstraint("draft_id", "version_number", name="uq_draft_version_num"),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    draft_id = Column(
        String(64),
        ForeignKey("assistant_draft_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number = Column(Integer, nullable=False)
    blob_sha256 = Column(String(64), ForeignKey("assistant_draft_blobs.sha256"), nullable=False)
    staged_2d_summary_json = Column(JSON, nullable=False)
    staged_3d_summary_json = Column(JSON, nullable=False)
    conflicts_json = Column(JSON, nullable=False, default=list)
    snapshot_hash = Column(String(64), nullable=False)
    package_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class AssistantReviewPackage(Base):
    """Owner-clear + engineer-ready review summary bound to a draft version."""

    __tablename__ = "assistant_review_packages"
    __table_args__ = {"info": {"stage1": True}}

    id = Column(String(64), primary_key=True)
    draft_id = Column(
        String(64),
        ForeignKey("assistant_draft_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    draft_version_id = Column(
        String(64),
        ForeignKey("assistant_draft_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    package_hash = Column(String(64), nullable=False)
    readiness_state = Column(String(32), nullable=False)
    payload_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class AssistantAcceptanceReceipt(Base):
    """Idempotent acceptance receipt emitted by Phase B of the 3-Phase Draft Saga."""

    __tablename__ = "assistant_acceptance_receipts"
    __table_args__ = (
        UniqueConstraint("project_id", "actor_id", "client_request_id", name="uq_accept_receipt_idemp"),
        CheckConstraint(
            "publication_state IN ('PENDING_ARTIFACTS','PUBLISHED','FAILED_RETRYABLE','DEAD_LETTER')",
            name="ck_accept_receipt_pub_state",
        ),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    draft_id = Column(
        String(64),
        ForeignKey("assistant_draft_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    client_request_id = Column(String(128), nullable=False)
    accepted_target = Column(String(24), nullable=False)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id", ondelete="SET NULL"), nullable=True)
    package_hash = Column(String(64), nullable=False)
    publication_state = Column(String(32), nullable=False, default="PENDING_ARTIFACTS")
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)


class ArtifactPublicationJob(Base):
    """Durable Phase-C outbox job for staged binary artifact publication."""

    __tablename__ = "artifact_publication_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','PUBLISHING','PUBLISHED','FAILED_RETRYABLE','DEAD_LETTER')",
            name="ck_artifact_pub_job_status",
        ),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    receipt_id = Column(
        String(64),
        ForeignKey("assistant_acceptance_receipts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id", ondelete="SET NULL"), nullable=True)
    generated_file_id = Column(Integer, ForeignKey("generated_files.id", ondelete="SET NULL"), nullable=True)
    artifact_kind = Column(String(32), nullable=False)
    staged_path = Column(Text, nullable=False)
    expected_sha256 = Column(String(64), nullable=False)
    expected_bytes = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_error_code = Column(String(64), nullable=True)
    last_error_message = Column(Text, nullable=True)
    locked_by = Column(String(64), nullable=True)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)


class EquipmentDatasheetRecord(Base):
    """Persisted equipment datasheet specs, port definitions, and maintenance clearances."""

    __tablename__ = "equipment_datasheet_records"
    __table_args__ = (
        UniqueConstraint("project_id", "equipment_code", name="uq_equip_proj_code"),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    equipment_code = Column(String(80), nullable=False)
    title = Column(String(255), nullable=False)
    discipline = Column(String(32), nullable=False)
    catalog_id = Column(String(96), nullable=False)
    variant_id = Column(String(96), nullable=False)
    source_sha256 = Column(String(64), nullable=True)
    rated_capacity_json = Column(JSON, nullable=False)
    dimensions_mm_json = Column(JSON, nullable=False)
    weight_kg = Column(Float, nullable=False)
    ports_json = Column(JSON, nullable=False)
    maintenance_clearance_json = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class ModelZoneBlob(Base):
    """Zlib-compressed, SHA-256-verified per-zone occurrence pattern & override blobs."""

    __tablename__ = "model_zone_blobs"
    __table_args__ = (
        UniqueConstraint("project_id", "model_revision_id", "zone_id", name="uq_zone_blob_rev_zone"),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    model_revision_id = Column(Integer, ForeignKey("model_revisions.id", ondelete="CASCADE"), nullable=False, index=True)
    zone_id = Column(String(64), nullable=False)
    blob_sha256 = Column(String(64), nullable=False, index=True)
    payload_bytes = Column(LargeBinary, nullable=False)
    byte_length = Column(Integer, nullable=False)
    compression = Column(String(16), nullable=False, default="zlib")
    occurrence_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)


class ReferenceSourceRecord(Base):
    """Cached official standards, amendments, and publisher metadata with SHA-256 provenance."""

    __tablename__ = "reference_source_records"
    __table_args__ = (
        UniqueConstraint("source_key", "edition", "content_sha256", name="uq_ref_source_key_ed_sha"),
        CheckConstraint(
            "local_adoption_status IN ('ADOPTED','NOT_ADOPTED','PENDING','TRANSITION','INAPPLICABLE','UNKNOWN')",
            name="ck_ref_src_adoption",
        ),
        CheckConstraint(
            "access_rights IN ('PUBLIC_OPEN','LICENSED_ACTIVE','EXPIRED','REVOKED','UNAVAILABLE')",
            name="ck_ref_src_access",
        ),
        CheckConstraint(
            "status IN ('ACTIVE','SUPERSEDED','EXPIRED','REVOKED','UNAVAILABLE')",
            name="ck_ref_src_status",
        ),
        {"info": {"stage1": True}},
    )

    id = Column(String(64), primary_key=True)
    source_key = Column(String(96), nullable=False, index=True)
    publisher = Column(String(160), nullable=False)
    domain = Column(String(160), nullable=False, index=True)
    source_url = Column(Text, nullable=False)
    jurisdiction = Column(String(32), nullable=False, index=True)
    standard_name = Column(String(160), nullable=False)
    edition = Column(String(64), nullable=False)
    amendment = Column(String(128), nullable=False, default="")
    effective_date = Column(String(32), nullable=True)
    local_adoption_status = Column(String(32), nullable=False, default="ADOPTED")
    access_rights = Column(String(32), nullable=False, default="PUBLIC_OPEN")
    status = Column(String(32), nullable=False, default="ACTIVE", index=True)
    content_sha256 = Column(String(64), nullable=False, index=True)
    superseded_by_id = Column(
        String(64),
        ForeignKey("reference_source_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    payload_json = Column(JSON, nullable=False, default=dict)
    retrieved_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.current_timestamp(),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


# Core tables are deliberate: foundation persistence has no behavioral ORM
# services yet. Existing terrain/models remain the sole authority.
from app.db.stage1_schema_v1 import register, install_guards
from sqlalchemy import event

STAGE1_TABLES = register(Base.metadata)
from app.db.stage1_workspace_schema import extend
STAGE1_TABLES.update(extend(Base.metadata))
from app.db.stage1_composition_schema import extend as extend_composition
extend_composition(Base.metadata)


@event.listens_for(Base.metadata, "after_create")
def _stage1_guards(metadata, connection, **kwargs):
    from sqlalchemy import inspect
    existing = set(inspect(connection).get_table_names())
    if "site_selection_versions" in existing:
        install_guards(connection, {name: table for name, table in STAGE1_TABLES.items() if name in existing})
