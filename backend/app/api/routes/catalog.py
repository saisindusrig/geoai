"""Universal Coverage Registry & Micro-Hardware Catalog API Routes (Plan 01)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from app.domain.universal_component import UniversalComponentProperties
from app.core.security import get_current_user_id
from pydantic import BaseModel, Field

from app.core.coverage_registry import load_coverage_registry, search_coverage_registry
from app.services.design.hardware_assemblies import (
    BoltedPlateAssemblySpec,
    HardwareArraySpec,
    generate_bolted_plate_assembly,
    generate_hardware_array,
    regenerate_hardware_assemblies,
)
from app.services.design.hardware_catalog import (
    build_hardware_component,
    export_hardware_catalog_payload,
)
from app.services.design.rebar_catalog import (
    build_detailing_component,
    export_detailing_catalog_payload,
)
from app.services.design.rebar_generator import (
    ConcreteJointInterfaceSpec,
    PrestressedGirderSpec,
    ReinforcedBeamSpec,
    ReinforcedColumnSpec,
    ReinforcedFootingSpec,
    ReinforcedPileCapSpec,
    ReinforcedPileSpec,
    ReinforcedShearWallSpec,
    ReinforcedSlabSpec,
    generate_concrete_joint_interface,
    generate_prestressed_girder,
    generate_reinforced_beam,
    generate_reinforced_column,
    generate_reinforced_footing,
    generate_reinforced_pile,
    generate_reinforced_pile_cap,
    generate_reinforced_shear_wall,
    generate_reinforced_slab,
)
from app.services.design.bbs_and_clash import (
    check_internal_rebar_clearances,
    export_bbs_csv,
    generate_bar_bending_schedule,
    sync_reinforcement_to_host,
)
from app.domain.rebar_standards import CODE_PROFILES, serialize_code_profile_summary
from app.services.design.rebar_anchorage_seismic import compute_development_and_lap, compute_seismic_confinement_spec
from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix
from app.services.design.geotech_catalog import (
    build_geotech_component,
    export_geotech_catalog_payload,
)
from app.services.design.terrain_geotech import (
    BoreholeLog,
    DeepFoundationSpec,
    RetainingWallSpec,
    ShallowFoundationSpec,
    TerrainSurfaceModel,
    generate_deep_foundation_system,
    generate_retaining_system,
    generate_shallow_foundation_system,
    generate_terrain_and_strata_system,
    parse_survey_csv,
    recalculate_terrain_and_foundations,
)
from app.services.design.geotech_calculations import (
    PileCapacityRequest,
    RetainingStabilityRequest,
    ShallowBearingRequest,
    compute_pile_capacity,
    compute_retaining_stability,
    compute_shallow_bearing_settlement,
)
from app.services.design.structural_catalog import list_structural_catalog
from app.services.design.structural_frames import (
    LongSpanSpec,
    PebShedSpec,
    RccFrameSpec,
    generate_rcc_building_frame,
    generate_steel_peb_shed,
    generate_timber_long_span_roof,
)
from app.services.design.structural_analysis_adapter import analyze_universal_structure
from app.services.design.arch_catalog import list_arch_catalog
from app.services.design.arch_generator import (
    CommercialOfficeSpec,
    ResidentialBuildingSpec,
    generate_commercial_office,
    generate_residential_building,
)
from app.services.design.arch_parametric import (
    generate_architectural_schedules,
    update_floor_heights_and_envelope,
)
from app.services.design.mep_catalog import list_mep_catalog
from app.services.design.mep_routing import (
    BuildingMepfSpec,
    audit_mepf_coordination,
    generate_coordinated_building_mepf,
    reroute_mep_segment,
)
from app.services.design.mep_calculations import (
    ElectricalFeederRequest,
    FireSprinklerRequest,
    HvacDuctSizingRequest,
    PlumbingSizingRequest,
    size_electrical_feeder_voltage_drop,
    size_fire_sprinkler_nfpa13,
    size_hvac_duct_equal_friction,
    size_plumbing_hazen_williams_and_manning,
)
from app.services.design.transport_catalog import list_transport_catalog
from app.services.design.transport_generator import (
    AviationSpec,
    BridgeSpec,
    RailwayCorridorSpec,
    RoadCorridorSpec,
    TunnelSpec,
    generate_aviation_facility,
    generate_bridge_assembly,
    generate_railway_corridor,
    generate_road_corridor,
    generate_tunnel_assembly,
    update_transport_alignment,
)
from app.services.design.transport_alignment import (
    EarthworkRequest,
    HighwayGeometryRequest,
    RailwayCantRequest,
    TunnelLiningRequest,
    calculate_earthwork_cut_fill,
    calculate_highway_geometry,
    calculate_railway_cant,
    calculate_tunnel_lining,
)
from app.services.design.special_infra_catalog import list_special_infra_catalog
from app.services.design.special_infra_generator import (
    DamHydraulicSpec,
    EnergyTelecomSpec,
    IndustrialProjectSpec,
    MarineProjectSpec,
    WaterTreatmentSpec,
    generate_dam_hydraulic_project,
    generate_energy_telecom_project,
    generate_industrial_project,
    generate_marine_project,
    generate_water_treatment_project,
)
from app.services.design.special_infra_calculations import (
    BreakwaterArmorRequest,
    GravityDamStabilityRequest,
    HydraulicFlowRequest,
    TankSiloHoopRequest,
    TowerWindRequest,
    calculate_breakwater_armor,
    calculate_gravity_dam_stability,
    calculate_hydraulic_flow,
    calculate_tank_silo_hoop,
    calculate_tower_wind_overturning,
)
from app.services.design.temp_works_catalog import list_temp_works_catalog
from app.services.design.lod_sequencing_reality import (
    RealityCaptureRequest,
    analyze_reality_capture_deviation,
    audit_extended_bim_coordination,
    build_4d_construction_schedule,
    evaluate_lod_status,
    record_lod_tbd,
    set_viewport_resolution,
)
from app.services.design.structure_assembly_catalog import (
    generate_master_structure,
    list_master_structures,
)
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
    revise_orchestrated_project,
)
from app.services.design.engineering_platform import ProjectEngineeringBrief
from app.services.design.deliverables_package import build_synchronized_deliverables_package

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


class NativeCatalogRequest(BaseModel):
    components: list[dict[str,Any]] = Field(min_length=1,max_length=32)
    detail: Literal["detailed","simplified","metrics"] = "detailed"


@router.post("/native-geometry")
def native_geometry(body: NativeCatalogRequest, user_id: int = Depends(get_current_user_id)):
    from app.services.design.catalog_cad import native_results, WorkerFailure
    try:
        if not all(c.get("id") and c.get("universal") for c in body.components):
            raise ValueError("A catalog identity and universal parameters are required")
        return native_results(body.components,body.detail)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    except WorkerFailure as exc:
        raise HTTPException(503,str(exc)) from exc


class CatalogPartRequest(BaseModel):
    universal: UniversalComponentProperties
    size: tuple[float, float, float] | None = None


@router.post("/part/{format}")
def export_catalog_part(
    format: Literal["step", "ifc"], body: CatalogPartRequest, user_id: int = Depends(get_current_user_id),
) -> Response:
    """Export one definition at its local origin. Project exports use immutable revisions."""
    from app.services.design.catalog_cad import WorkerFailure, export_step
    from app.services.exports.ifc_export import generate_ifc

    u = body.universal.model_dump(mode="json", exclude_none=True)
    u["quantities"]["count"] = 1
    identity = body.universal.identity
    name = f"{identity.catalog_id} {identity.variant}"
    part = {
        "id": identity.component_id,
        "name": name,
        "universal": u,
        "geometry": {"kind": "box", "size": body.size or [1, 1, 1]},
        "transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
    }
    document = {"project_id": name, "components": [part]}
    try:
        data = export_step(document) if format == "step" else generate_ifc(document, project_name=name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except WorkerFailure as exc:
        raise HTTPException(503, str(exc)) from exc
    return Response(data, media_type="application/step" if format == "step" else "application/x-step",
                    headers={"Content-Disposition": f"attachment; filename=component.{format}",
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


class InstantiateHardwareRequest(BaseModel):
    catalog_id: str
    component_id: str
    variant_id: str | None = None
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    custom_dimensions: dict[str, Any] | None = None
    custom_material: dict[str, Any] | None = None
    custom_note: str | None = None
    host_component_id: str | None = None
    assembly_id: str | None = None
    assembly_role: str | None = None
    count: int = Field(default=1, ge=1)
    requested_lod: int = Field(default=400, ge=100, le=500)


class RegenerateDocumentRequest(BaseModel):
    document: dict[str, Any]


@router.get("/coverage-registry")
def get_coverage_registry(
    q: str = Query(default="", description="Keyword filter across IDs, labels, categories, and sub-items"),
    source_document: str | None = Query(default=None),
    discipline: str | None = Query(default=None),
    status: str | None = Query(default=None),
    target_plan: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return search_coverage_registry(
        query=q,
        source_document=source_document,
        discipline=discipline,
        status=status,
        target_plan=target_plan,
        limit=limit,
    )


@router.get("/coverage-registry/summary")
def get_coverage_registry_summary() -> dict[str, Any]:
    registry = load_coverage_registry()
    return registry.get("summary", {})


@router.get("/hardware")
def get_hardware_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    payload = export_hardware_catalog_payload()
    items = payload["items"]
    if family:
        items = [item for item in items if item.get("family") == family]
    if q.strip():
        tokens = q.strip().lower().split()
        items = [
            item
            for item in items
            if all(
                tok
                in (
                    f"{item.get('catalog_id', '')} {item.get('name', '')} {item.get('family', '')} "
                    f"{' '.join(item.get('standards', []))} "
                    f"{' '.join(v.get('variant_id', '') for v in item.get('variants', []))}"
                ).lower()
                for tok in tokens
            )
        ]
    return {
        "schema_version": payload["schema_version"],
        "families": payload["families"],
        "items": items,
    }


@router.post("/hardware/component")
def instantiate_hardware_component(body: InstantiateHardwareRequest) -> dict[str, Any]:
    try:
        comp = build_hardware_component(
            body.catalog_id,
            component_id=body.component_id,
            variant_id=body.variant_id,
            position_m=body.position_m,
            rotation_deg=body.rotation_deg,
            custom_dimensions=body.custom_dimensions,
            custom_material=body.custom_material,
            custom_note=body.custom_note,
            host_component_id=body.host_component_id,
            assembly_id=body.assembly_id,
            assembly_role=body.assembly_role,
            count=body.count,
            requested_lod=body.requested_lod,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"component": comp}


@router.post("/hardware/bolted-plate-assembly")
def build_bolted_plate_assembly(spec: BoltedPlateAssemblySpec) -> dict[str, Any]:
    try:
        return generate_bolted_plate_assembly(spec)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/hardware/array")
def build_hardware_array(spec: HardwareArraySpec) -> dict[str, Any]:
    try:
        components = generate_hardware_array(spec)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"components": components, "count": len(components)}


@router.post("/hardware/regenerate")
def regenerate_assemblies(body: RegenerateDocumentRequest) -> dict[str, Any]:
    return {"document": regenerate_hardware_assemblies(body.document)}


class InstantiateDetailingRequest(BaseModel):
    catalog_id: str
    component_id: str
    variant_id: str | None = None
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    centerline_m: list[tuple[float, float, float]] | None = None
    custom_dimensions: dict[str, Any] | None = None
    host_component_id: str | None = None
    assembly_id: str | None = None
    bar_mark: str | None = None
    cover_m: float | None = None
    override_approved: bool = False
    requested_lod: int = Field(default=400, ge=100, le=500)


class GenerateDetailingAssemblyRequest(BaseModel):
    kind: str = "beam"  # beam | column | slab | pile_cap | footing | shear_wall | pile | prestressed_girder | joint_interface
    spec: dict[str, Any] = Field(default_factory=dict)


class SyncHostRequest(BaseModel):
    document: dict[str, Any]
    host_component_id: str | None = None


class AuditBbsRequest(BaseModel):
    document: dict[str, Any]
    steel_grade: str = "Fe500D"
    code_profile_id: str | None = None
    jurisdiction: str | None = None
    max_aggregate_mm: float = 20.0
    vibrator_needle_mm: float = 50.0
    seismic_zone: str | None = "III"
    exposure_class: str = "moderate"
    as_built_records: list[dict[str, Any]] = Field(default_factory=list)
    hold_points: list[dict[str, Any]] = Field(default_factory=list)
    project_overrides: list[dict[str, Any]] = Field(default_factory=list)
    package_ref: str = "BBS-PKG-01"
    revision_id: int | str = 1
    issue_status: str = "DRAFT"
    previous_bbs: dict[str, Any] | None = None


class ExplodeMemberRequest(BaseModel):
    document: dict[str, Any]
    member_component_id: str


class HoldPointAuditRequest(BaseModel):
    document: dict[str, Any]
    code_profile_id: str | None = None
    design_revision: int = 1
    hold_points: list[dict[str, Any]] = Field(default_factory=list)
    as_built_records: list[dict[str, Any]] = Field(default_factory=list)
    project_overrides: list[dict[str, Any]] = Field(default_factory=list)


class AnchorageSeismicCalcRequest(BaseModel):
    code_profile_id: str = "IN_IS456_2000_IS13920_2016"
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    bar_dia_mm: float = 20.0
    tie_dia_mm: float = 10.0
    member_type: str = "column"
    width_mm: float = 450.0
    depth_mm: float = 450.0
    clear_span_or_height_mm: float = 3500.0
    cover_mm: float = 40.0
    seismic_zone: str = "III"
    bundle_count: int = 1
    splice_pct_at_section: float = 50.0


@router.get("/detailing")
def get_detailing_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    payload = export_detailing_catalog_payload()
    items = payload["items"]
    if family:
        items = [item for item in items if item.get("family") == family]
    if q.strip():
        tokens = q.strip().lower().split()
        items = [
            item
            for item in items
            if all(
                tok
                in (
                    f"{item.get('catalog_id', '')} {item.get('name', '')} {item.get('family', '')} "
                    f"{' '.join(item.get('standards', []))} "
                    f"{' '.join(v.get('variant_id', '') for v in item.get('variants', []))}"
                ).lower()
                for tok in tokens
            )
        ]
    return {"schema_version": payload["schema_version"], "families": payload["families"], "items": items}


@router.post("/detailing/component")
def instantiate_detailing_component(body: InstantiateDetailingRequest) -> dict[str, Any]:
    try:
        comp = build_detailing_component(
            body.catalog_id,
            component_id=body.component_id,
            variant_id=body.variant_id,
            position_m=body.position_m,
            rotation_deg=body.rotation_deg,
            centerline_m=body.centerline_m,
            custom_dimensions=body.custom_dimensions,
            host_component_id=body.host_component_id,
            assembly_id=body.assembly_id,
            bar_mark=body.bar_mark,
            cover_m=body.cover_m,
            override_approved=body.override_approved,
            requested_lod=body.requested_lod,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"component": comp}


@router.post("/detailing/generate")
def generate_detailing_assembly(body: GenerateDetailingAssemblyRequest) -> dict[str, Any]:
    kind = body.kind.lower()
    if kind == "beam":
        return generate_reinforced_beam(ReinforcedBeamSpec.model_validate(body.spec))
    if kind == "column":
        return generate_reinforced_column(ReinforcedColumnSpec.model_validate(body.spec))
    if kind == "slab":
        return generate_reinforced_slab(ReinforcedSlabSpec.model_validate(body.spec))
    if kind == "pile_cap":
        return generate_reinforced_pile_cap(ReinforcedPileCapSpec.model_validate(body.spec))
    if kind == "footing":
        return generate_reinforced_footing(ReinforcedFootingSpec.model_validate(body.spec))
    if kind == "shear_wall":
        return generate_reinforced_shear_wall(ReinforcedShearWallSpec.model_validate(body.spec))
    if kind == "pile":
        return generate_reinforced_pile(ReinforcedPileSpec.model_validate(body.spec))
    if kind == "prestressed_girder":
        return generate_prestressed_girder(PrestressedGirderSpec.model_validate(body.spec))
    if kind == "joint_interface":
        return generate_concrete_joint_interface(ConcreteJointInterfaceSpec.model_validate(body.spec))
    raise HTTPException(status_code=400, detail=f"Unsupported detailing assembly kind: {body.kind}")


@router.get("/detailing/code-profiles")
def list_detailing_code_profiles() -> dict[str, Any]:
    return {"profiles": [serialize_code_profile_summary(p) for p in CODE_PROFILES.values()]}


@router.post("/detailing/calc-anchorage-seismic")
def calc_anchorage_and_seismic(body: AnchorageSeismicCalcRequest) -> dict[str, Any]:
    tension = compute_development_and_lap(
        code_profile_id=body.code_profile_id,
        concrete_grade=body.concrete_grade,
        rebar_grade=body.rebar_grade,
        bar_dia_mm=body.bar_dia_mm,
        stress_state="tension",
        bundle_count=body.bundle_count,
        splice_pct_at_section=body.splice_pct_at_section,
    )
    compression = compute_development_and_lap(
        code_profile_id=body.code_profile_id,
        concrete_grade=body.concrete_grade,
        rebar_grade=body.rebar_grade,
        bar_dia_mm=body.bar_dia_mm,
        stress_state="compression",
        bundle_count=body.bundle_count,
        splice_pct_at_section=body.splice_pct_at_section,
    )
    confinement = compute_seismic_confinement_spec(
        code_profile_id=body.code_profile_id,
        member_type=body.member_type,  # type: ignore[arg-type]
        width_mm=body.width_mm,
        depth_mm=body.depth_mm,
        clear_span_or_height_mm=body.clear_span_or_height_mm,
        cover_mm=body.cover_mm,
        main_bar_dia_mm=body.bar_dia_mm,
        tie_dia_mm=body.tie_dia_mm,
        concrete_grade=body.concrete_grade,
        rebar_grade=body.rebar_grade,
        seismic_zone=body.seismic_zone,
    )
    return {"tension": tension, "compression": compression, "seismic_confinement": confinement}


@router.post("/detailing/sync-host")
def sync_detailing_host(body: SyncHostRequest) -> dict[str, Any]:
    return sync_reinforcement_to_host(body.document, host_component_id=body.host_component_id)


@router.post("/detailing/audit-bbs")
def audit_detailing_bbs(body: AuditBbsRequest) -> dict[str, Any]:
    components = list((body.document or {}).get("components") or [])
    bbs = generate_bar_bending_schedule(
        components,
        steel_grade=body.steel_grade,
        code_profile_id=body.code_profile_id,
        jurisdiction=body.jurisdiction,
        package_ref=body.package_ref,
        revision_id=body.revision_id,
        issue_status=body.issue_status,
        previous_bbs=body.previous_bbs,
    )
    clearance = check_internal_rebar_clearances(
        components,
        code_profile_id=body.code_profile_id,
        jurisdiction=body.jurisdiction,
        seismic_zone=body.seismic_zone,
        exposure_class=body.exposure_class,
        max_aggregate_mm=body.max_aggregate_mm,
        vibrator_needle_mm=body.vibrator_needle_mm,
        as_built_records=body.as_built_records,
        hold_points=body.hold_points,
        project_overrides=body.project_overrides,
    )
    return {"bbs": bbs, "clearance": clearance}


@router.post("/detailing/validate")
def validate_detailing_matrix(body: AuditBbsRequest) -> dict[str, Any]:
    components = list((body.document or {}).get("components") or [])
    return evaluate_reinforcement_validation_matrix(
        components,
        code_profile_id=body.code_profile_id,
        jurisdiction=body.jurisdiction,
        seismic_zone=body.seismic_zone,
        exposure_class=body.exposure_class,
        max_aggregate_mm=body.max_aggregate_mm,
        vibrator_needle_mm=body.vibrator_needle_mm,
        design_revision=int(body.revision_id) if isinstance(body.revision_id, int) else 1,
        as_built_records=body.as_built_records,
        hold_points=body.hold_points,
        project_overrides=body.project_overrides,
    )


@router.post("/detailing/bbs-export")
def export_detailing_bbs(body: AuditBbsRequest) -> dict[str, Any]:
    components = list((body.document or {}).get("components") or [])
    bbs = generate_bar_bending_schedule(
        components,
        steel_grade=body.steel_grade,
        code_profile_id=body.code_profile_id,
        jurisdiction=body.jurisdiction,
        package_ref=body.package_ref,
        revision_id=body.revision_id,
        issue_status=body.issue_status,
        previous_bbs=body.previous_bbs,
    )
    validation = evaluate_reinforcement_validation_matrix(
        components,
        code_profile_id=body.code_profile_id,
        jurisdiction=body.jurisdiction,
        seismic_zone=body.seismic_zone,
        exposure_class=body.exposure_class,
        max_aggregate_mm=body.max_aggregate_mm,
        vibrator_needle_mm=body.vibrator_needle_mm,
        design_revision=int(body.revision_id) if isinstance(body.revision_id, int) else 1,
        as_built_records=body.as_built_records,
        hold_points=body.hold_points,
        project_overrides=body.project_overrides,
    )
    return {
        "bbs": bbs,
        "csv": export_bbs_csv(bbs),
        "validation_matrix": validation,
        "release_status": validation["release_status"],
    }


@router.post("/detailing/hold-point")
def evaluate_hold_points(body: HoldPointAuditRequest) -> dict[str, Any]:
    components = list((body.document or {}).get("components") or [])
    return evaluate_reinforcement_validation_matrix(
        components,
        code_profile_id=body.code_profile_id,
        design_revision=body.design_revision,
        as_built_records=body.as_built_records,
        hold_points=body.hold_points,
        project_overrides=body.project_overrides,
    )


@router.post("/detailing/explode-member")
def explode_hybrid_member_cage(body: ExplodeMemberRequest) -> dict[str, Any]:
    from app.services.design.rebar_member_integration import explode_member_cage_to_components

    return explode_member_cage_to_components(body.document, body.member_component_id)


class TerrainSetupRequest(BaseModel):
    csv_text: str | None = None
    proposed_csv_text: str | None = None
    existing_surface: TerrainSurfaceModel | None = None
    proposed_surface: TerrainSurfaceModel | None = None
    crs: str = "EPSG:32643"
    vertical_datum: str = "MSL"
    boreholes: list[BoreholeLog] = Field(default_factory=list)
    groundwater_elev_m: float | None = None


class GenerateGeotechRequest(BaseModel):
    kind: str = "shallow"  # shallow | deep | retaining
    spec: dict[str, Any] = Field(default_factory=dict)
    terrain: TerrainSurfaceModel | None = None


class RecalculateTerrainRequest(BaseModel):
    document: dict[str, Any]
    updated_terrain: TerrainSurfaceModel | None = None
    ground_delta_m: float | None = None


class GeotechCalcRequest(BaseModel):
    calc_type: str = "shallow_bearing"  # shallow_bearing | pile_capacity | retaining_stability
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/geotech")
def get_geotech_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    payload = export_geotech_catalog_payload()
    items = payload["items"]
    if family:
        items = [item for item in items if item.get("family") == family]
    if q.strip():
        tokens = q.strip().lower().split()
        items = [
            item
            for item in items
            if all(
                tok in (
                    f"{item.get('catalog_id', '')} {item.get('name', '')} {item.get('family', '')} "
                    f"{' '.join(item.get('standards', []))} {' '.join(v.get('variant_id', '') for v in item.get('variants', []))}"
                ).lower()
                for tok in tokens
            )
        ]
    return {"schema_version": payload["schema_version"], "families": payload["families"], "items": items}


@router.post("/geotech/terrain")
def build_terrain_and_strata(body: TerrainSetupRequest) -> dict[str, Any]:
    if body.csv_text:
        try:
            existing = parse_survey_csv(body.csv_text, crs=body.crs, vertical_datum=body.vertical_datum)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif body.existing_surface is not None:
        existing = body.existing_surface
    else:
        existing = TerrainSurfaceModel(crs=body.crs, vertical_datum=body.vertical_datum)

    proposed = body.proposed_surface
    if body.proposed_csv_text and proposed is None:
        try:
            proposed = parse_survey_csv(body.proposed_csv_text, surface_id="proposed-ground", crs=body.crs, vertical_datum=body.vertical_datum)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    res = generate_terrain_and_strata_system(
        existing,
        proposed=proposed,
        boreholes=body.boreholes,
        groundwater_elev_m=body.groundwater_elev_m,
    )
    res["existing_surface"] = existing.model_dump(mode="json")
    return res


@router.post("/geotech/generate")
def generate_geotech_system(body: GenerateGeotechRequest) -> dict[str, Any]:
    kind = body.kind.lower()
    if kind == "shallow":
        return generate_shallow_foundation_system(ShallowFoundationSpec.model_validate(body.spec), terrain=body.terrain)
    if kind == "deep":
        return generate_deep_foundation_system(DeepFoundationSpec.model_validate(body.spec), terrain=body.terrain)
    if kind == "retaining":
        return generate_retaining_system(RetainingWallSpec.model_validate(body.spec), terrain=body.terrain)
    raise HTTPException(status_code=400, detail=f"Unsupported geotech system kind: {body.kind}")


@router.post("/geotech/recalculate")
def recalculate_terrain_foundations(body: RecalculateTerrainRequest) -> dict[str, Any]:
    return recalculate_terrain_and_foundations(
        body.document,
        updated_terrain=body.updated_terrain,
        ground_delta_m=body.ground_delta_m,
    )


@router.post("/geotech/calculate")
def run_geotech_calculation(body: GeotechCalcRequest) -> dict[str, Any]:
    ct = body.calc_type.lower()
    if ct == "shallow_bearing":
        return compute_shallow_bearing_settlement(ShallowBearingRequest.model_validate(body.payload))
    if ct == "pile_capacity":
        return compute_pile_capacity(PileCapacityRequest.model_validate(body.payload))
    if ct == "retaining_stability":
        return compute_retaining_stability(RetainingStabilityRequest.model_validate(body.payload))
    raise HTTPException(status_code=400, detail=f"Unsupported geotech calculation type: {body.calc_type}")


class GenerateStructuralRequest(BaseModel):
    system: str = "rcc"  # rcc | peb | longspan
    spec: dict[str, Any] = Field(default_factory=dict)


class AnalyzeStructuralRequest(BaseModel):
    components: list[dict[str, Any]]
    lateral_wind_kn: float = 0.0
    annotate_components: bool = True


@router.get("/structural")
def get_structural_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_structural_catalog(family=family, query=q)


@router.post("/structural/generate")
def generate_structural_frame_route(body: GenerateStructuralRequest) -> dict[str, Any]:
    sys_kind = body.system.lower()
    if sys_kind == "rcc":
        return generate_rcc_building_frame(RccFrameSpec.model_validate(body.spec))
    if sys_kind == "peb":
        return generate_steel_peb_shed(PebShedSpec.model_validate(body.spec))
    if sys_kind == "longspan":
        return generate_timber_long_span_roof(LongSpanSpec.model_validate(body.spec))
    raise HTTPException(status_code=400, detail=f"Unsupported structural system: {body.system}")


@router.post("/structural/analyze")
def analyze_structural_frame_route(body: AnalyzeStructuralRequest) -> dict[str, Any]:
    return analyze_universal_structure(
        body.components,
        lateral_wind_kn=body.lateral_wind_kn,
        annotate_components=body.annotate_components,
    )


class GenerateArchRequest(BaseModel):
    building_type: str = "residential"  # residential | commercial
    spec: dict[str, Any] = Field(default_factory=dict)


class UpdateFloorHeightRequest(BaseModel):
    document: dict[str, Any]
    new_floor_height_m: float
    old_floor_height_m: float | None = None


class ArchSchedulesRequest(BaseModel):
    components: list[dict[str, Any]]


@router.get("/arch")
def get_arch_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_arch_catalog(family=family, query=q)


@router.post("/arch/generate")
def generate_arch_building_route(body: GenerateArchRequest) -> dict[str, Any]:
    bt = body.building_type.lower()
    if bt == "residential":
        return generate_residential_building(ResidentialBuildingSpec.model_validate(body.spec))
    if bt == "commercial":
        return generate_commercial_office(CommercialOfficeSpec.model_validate(body.spec))
    raise HTTPException(status_code=400, detail=f"Unsupported architectural building_type: {body.building_type}")


@router.post("/arch/update-floor-height")
def update_arch_floor_height_route(body: UpdateFloorHeightRequest) -> dict[str, Any]:
    try:
        return update_floor_heights_and_envelope(
            body.document,
            new_floor_height_m=body.new_floor_height_m,
            old_floor_height_m=body.old_floor_height_m,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/arch/schedules")
def get_arch_schedules_route(body: ArchSchedulesRequest) -> dict[str, Any]:
    return generate_architectural_schedules(body.components)


class GenerateMepRequest(BaseModel):
    spec: dict[str, Any] = Field(default_factory=dict)


class RerouteMepRequest(BaseModel):
    document: dict[str, Any]
    component_id: str
    new_waypoints: list[tuple[float, float, float]] | None = None
    dz_offset_m: float = 0.0
    dy_offset_m: float = 0.0


class MepSizingRequest(BaseModel):
    calc_type: str = "hvac_duct"  # hvac_duct | plumbing | electrical | fire_sprinkler
    payload: dict[str, Any] = Field(default_factory=dict)


class MepAuditRequest(BaseModel):
    components: list[dict[str, Any]]


@router.get("/mep")
def get_mep_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_mep_catalog(family=family, query=q)


@router.post("/mep/generate")
def generate_mepf_network_route(body: GenerateMepRequest) -> dict[str, Any]:
    return generate_coordinated_building_mepf(BuildingMepfSpec.model_validate(body.spec))


@router.post("/mep/reroute")
def reroute_mep_route(body: RerouteMepRequest) -> dict[str, Any]:
    try:
        return reroute_mep_segment(
            body.document,
            component_id=body.component_id,
            new_waypoints=body.new_waypoints,
            dz_offset_m=body.dz_offset_m,
            dy_offset_m=body.dy_offset_m,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/mep/size")
def run_mep_sizing_route(body: MepSizingRequest) -> dict[str, Any]:
    ct = body.calc_type.lower()
    if ct == "hvac_duct":
        return size_hvac_duct_equal_friction(HvacDuctSizingRequest.model_validate(body.payload))
    if ct == "plumbing":
        return size_plumbing_hazen_williams_and_manning(PlumbingSizingRequest.model_validate(body.payload))
    if ct == "electrical":
        return size_electrical_feeder_voltage_drop(ElectricalFeederRequest.model_validate(body.payload))
    if ct == "fire_sprinkler":
        return size_fire_sprinkler_nfpa13(FireSprinklerRequest.model_validate(body.payload))
    raise HTTPException(status_code=400, detail=f"Unsupported MEP sizing calc_type: {body.calc_type}")


@router.post("/mep/audit")
def audit_mep_coordination_route(body: MepAuditRequest) -> dict[str, Any]:
    return audit_mepf_coordination(body.components)


class GenerateTransportRequest(BaseModel):
    system: str = "bridge"  # bridge | road | railway | tunnel | aviation
    spec: dict[str, Any] = Field(default_factory=dict)


class UpdateTransportAlignmentRequest(BaseModel):
    document: dict[str, Any]
    alignment_patch: dict[str, Any] = Field(default_factory=dict)


class TransportCalcRequest(BaseModel):
    calc_type: str = "highway_geometry"  # highway_geometry | railway_cant | earthwork_cut_fill | tunnel_lining
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/transport")
def get_transport_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_transport_catalog(family=family, query=q)


@router.post("/transport/generate")
def generate_transport_route(body: GenerateTransportRequest) -> dict[str, Any]:
    sys_kind = body.system.lower()
    if sys_kind == "bridge":
        return generate_bridge_assembly(BridgeSpec.model_validate(body.spec))
    if sys_kind == "road":
        return generate_road_corridor(RoadCorridorSpec.model_validate(body.spec))
    if sys_kind == "railway":
        return generate_railway_corridor(RailwayCorridorSpec.model_validate(body.spec))
    if sys_kind == "tunnel":
        return generate_tunnel_assembly(TunnelSpec.model_validate(body.spec))
    if sys_kind == "aviation":
        return generate_aviation_facility(AviationSpec.model_validate(body.spec))
    raise HTTPException(status_code=400, detail=f"Unsupported transport system: {body.system}")


@router.post("/transport/update-alignment")
def update_transport_alignment_route(body: UpdateTransportAlignmentRequest) -> dict[str, Any]:
    try:
        return update_transport_alignment(body.document, body.alignment_patch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/transport/calculate")
def run_transport_calculation_route(body: TransportCalcRequest) -> dict[str, Any]:
    ct = body.calc_type.lower()
    if ct == "highway_geometry":
        return calculate_highway_geometry(HighwayGeometryRequest.model_validate(body.payload))
    if ct == "railway_cant":
        return calculate_railway_cant(RailwayCantRequest.model_validate(body.payload))
    if ct == "earthwork_cut_fill":
        return calculate_earthwork_cut_fill(EarthworkRequest.model_validate(body.payload))
    if ct == "tunnel_lining":
        return calculate_tunnel_lining(TunnelLiningRequest.model_validate(body.payload))
    raise HTTPException(status_code=400, detail=f"Unsupported transport calculation: {body.calc_type}")


class GenerateSpecialInfraRequest(BaseModel):
    system: str = "dams_hydraulic"  # dams_hydraulic | water_env | marine | industrial | energy_telecom
    spec: dict[str, Any] = Field(default_factory=dict)


class SpecialInfraCalcRequest(BaseModel):
    calc_type: str = "gravity_dam"  # gravity_dam | hydraulic_flow | breakwater_armor | tank_hoop | tower_wind
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/special-infra")
def get_special_infra_catalog(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_special_infra_catalog(family=family, query=q)


@router.post("/special-infra/generate")
def generate_special_infra_route(body: GenerateSpecialInfraRequest) -> dict[str, Any]:
    sys_kind = body.system.lower()
    if sys_kind == "dams_hydraulic":
        return generate_dam_hydraulic_project(DamHydraulicSpec.model_validate(body.spec))
    if sys_kind == "water_env":
        return generate_water_treatment_project(WaterTreatmentSpec.model_validate(body.spec))
    if sys_kind == "marine":
        return generate_marine_project(MarineProjectSpec.model_validate(body.spec))
    if sys_kind == "industrial":
        return generate_industrial_project(IndustrialProjectSpec.model_validate(body.spec))
    if sys_kind == "energy_telecom":
        return generate_energy_telecom_project(EnergyTelecomSpec.model_validate(body.spec))
    raise HTTPException(status_code=400, detail=f"Unsupported special_infra system: {body.system}")


@router.post("/special-infra/calculate")
def run_special_infra_calc_route(body: SpecialInfraCalcRequest) -> dict[str, Any]:
    ct = body.calc_type.lower()
    if ct == "gravity_dam":
        return calculate_gravity_dam_stability(GravityDamStabilityRequest.model_validate(body.payload))
    if ct == "hydraulic_flow":
        return calculate_hydraulic_flow(HydraulicFlowRequest.model_validate(body.payload))
    if ct == "breakwater_armor":
        return calculate_breakwater_armor(BreakwaterArmorRequest.model_validate(body.payload))
    if ct == "tank_hoop":
        return calculate_tank_silo_hoop(TankSiloHoopRequest.model_validate(body.payload))
    if ct == "tower_wind":
        return calculate_tower_wind_overturning(TowerWindRequest.model_validate(body.payload))
    raise HTTPException(status_code=400, detail=f"Unsupported special_infra calc_type: {body.calc_type}")


class BimComponentsPayload(BaseModel):
    components: list[dict[str, Any]]


class SetResolutionPayload(BaseModel):
    components: list[dict[str, Any]]
    resolution: str = "detailed"  # simplified | standard | detailed


class RecordTbdPayload(BaseModel):
    components: list[dict[str, Any]]
    component_id: str
    requirement: str
    source: str = "Project BIM Execution Plan"


class Schedule4dPayload(BaseModel):
    components: list[dict[str, Any]]
    simulation_day: int | None = None


@router.get("/temp-works")
def get_temp_works_catalog_route(
    family: str | None = Query(default=None),
    q: str = Query(default=""),
) -> dict[str, Any]:
    return list_temp_works_catalog(family=family, query=q)


@router.post("/bim/lod-audit")
def audit_bim_lod_route(body: BimComponentsPayload) -> dict[str, Any]:
    return evaluate_lod_status(body.components)


@router.post("/bim/set-resolution")
def set_viewport_resolution_route(body: SetResolutionPayload) -> dict[str, Any]:
    res_l = body.resolution.lower()
    if res_l not in ("simplified", "standard", "detailed"):
        raise HTTPException(status_code=400, detail=f"Unsupported render resolution: {body.resolution}")
    return set_viewport_resolution(body.components, res_l)  # type: ignore[arg-type]


@router.post("/bim/record-tbd")
def record_lod_tbd_route(body: RecordTbdPayload) -> dict[str, Any]:
    try:
        comps = record_lod_tbd(body.components, body.component_id, body.requirement, body.source)
        return {"components": comps, "lod_summary": evaluate_lod_status(comps)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bim/coordinate-extended")
def coordinate_extended_bim_route(body: BimComponentsPayload) -> dict[str, Any]:
    return audit_extended_bim_coordination(body.components)


@router.post("/bim/4d-schedule")
def build_4d_schedule_route(body: Schedule4dPayload) -> dict[str, Any]:
    return build_4d_construction_schedule(body.components, simulation_day=body.simulation_day)


@router.post("/bim/reality-capture")
def reality_capture_deviation_route(body: RealityCaptureRequest) -> dict[str, Any]:
    return analyze_reality_capture_deviation(body)


class GenerateMasterStructurePayload(BaseModel):
    registry_id: str
    params: dict[str, Any] = Field(default_factory=dict)


class DeliverablesPackagePayload(BaseModel):
    document: dict[str, Any]
    brief: dict[str, Any] = Field(default_factory=dict)
    include_binary_exports: bool = True


class ReviseAssistantPayload(BaseModel):
    previous_request: dict[str, Any]
    revision_patch: dict[str, Any] = Field(default_factory=dict)


@router.get("/master-structures")
def list_master_structures_route(
    category_number: int | None = Query(default=None),
    q: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    from dataclasses import asdict
    from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS

    catalog = list_master_structures(category_number=category_number, query=q, limit=limit)
    catalog["items"] = [{**item, "generation_contract": asdict(REGISTRY_GENERATION_CONTRACTS[item["registry_id"]])}
                        for item in catalog["items"]]
    return catalog


@router.post("/master-structures/generate")
def generate_master_structure_route(body: GenerateMasterStructurePayload) -> dict[str, Any]:
    from app.domain.structure_intent import StructureGenerationIntent
    from app.services.design.unified_router import UnifiedStructureRouter

    resolved_intent, _cap = UnifiedStructureRouter().resolve_intent(
        StructureGenerationIntent(master_registry_id=body.registry_id)
    )
    canonical_id = resolved_intent.master_registry_id or body.registry_id
    return generate_master_structure(canonical_id, body.params)


@router.post("/assistant/orchestrate")
def orchestrate_design_route(body: AssistantDesignRequest) -> dict[str, Any]:
    return orchestrate_structure_from_brief(body)


@router.post("/assistant/revise")
def revise_orchestrated_design_route(body: ReviseAssistantPayload) -> dict[str, Any]:
    return revise_orchestrated_project(
        AssistantDesignRequest.model_validate(body.previous_request),
        body.revision_patch,
    )


@router.post("/engineering/deliverables-package")
def deliverables_package_route(body: DeliverablesPackagePayload) -> dict[str, Any]:
    return build_synchronized_deliverables_package(
        body.document,
        ProjectEngineeringBrief.model_validate(body.brief),
        include_binary_exports=body.include_binary_exports,
    )
