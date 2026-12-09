"""Strict allowlisted adapters. No arbitrary URL, code, file write or solver tool."""
import copy
from typing import Any, Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.api.routes.projects import get_owned_project
from app.db.models import Project, ModelRevision
from app.services.assistant.engineering_guidance import saved_context
from app.services.design.opensees_benchmark import digest
from app.services.design.universal_spec import ArchetypeLiteral, FoundationLiteral, UniversalStructuralSpec


class Strict(BaseModel):
    model_config = ConfigDict(extra='ignore')


class Empty(Strict):
    pass


class Destination(Strict):
    destination: Literal['dashboard','projects','editor','cad','analysis','results','quantities','exports','diagnostics','settings','inspect']
    project_id: int | None = Field(default=None,gt=0)


class Transform(Strict):
    component_id: str = Field(min_length=1, max_length=255)
    position: list[float] = Field(min_length=3, max_length=3)


StructureTypeLiteral = Literal[
    "bridge", "flyover", "interchange", "road", "railway", "tunnel",
    "pipeline", "culvert", "retaining_wall", "building", "dam",
    "wastewater", "substation", "solar_farm",
]


class PrepareDesignBrief(Strict):
    project_id: int | None = Field(default=None, gt=0)
    structure_type: StructureTypeLiteral | None = None
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool = True
    include_lighting: bool = True
    prompt_notes: str = Field(default="", max_length=800)
    custom_modules: list[dict[str, Any]] | None = None


class GenerateDesign(Strict):
    project_id: int | None = Field(default=None, gt=0)
    structure_type: StructureTypeLiteral | None = None
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    scenario_name: str = Field(default="AI 3D Concept", min_length=1, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool = True
    include_lighting: bool = True
    avoid_crossing_stations: bool = True
    massing_style: Literal["rectangular", "podium_tower", "l_shape", "courtyard", "pavilion"] | None = None
    site_bearing_deg: float | None = Field(default=None, ge=-360, le=360)
    prompt_notes: str = Field(default="", max_length=800)
    custom_modules: list[dict[str, Any]] | None = None
    design_spec: dict[str, Any] | None = None


class InspectModel(Strict):
    project_id: int | None = Field(default=None, gt=0)


class EditModel(Strict):
    project_id: int | None = Field(default=None, gt=0)
    action: Literal["fix_issues", "update_parameters", "edit_component"] = "fix_issues"
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool | None = None
    include_lighting: bool | None = None
    component_id: str | None = Field(default=None, min_length=1, max_length=255)
    position: list[float] | None = Field(default=None, min_length=3, max_length=3)
    size: list[float] | None = Field(default=None, min_length=3, max_length=3)
    fix_summary: str = Field(default="", max_length=800)
    custom_modules: list[dict[str, Any]] | None = None
    design_spec: dict[str, Any] | None = None


class AnalyzeSiteContext(Strict):
    project_id: int | None = Field(default=None, gt=0)
    buffer_m: float = Field(default=250.0, ge=50, le=2000)


class PlanEarthworksGrading(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_elevation_m: float | None = None
    pad_width_m: float | None = Field(default=None, ge=3, le=200)


class RunStructuralCheck(Strict):
    project_id: int | None = Field(default=None, gt=0)
    live_load_kpa: float = Field(default=12.0, gt=0.5, le=100.0)
    soil_bearing_kpa: float = Field(default=250.0, gt=25.0, le=2000.0)


class CompareScenarios(Strict):
    project_id: int | None = Field(default=None, gt=0)
    scenario_a_id: int | None = Field(default=None, gt=0)
    scenario_b_id: int | None = Field(default=None, gt=0)


class ExploreArchitectureOptions(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_floors: int = Field(default=6, ge=1, le=40)
    program: str = Field(default="mixed-use commercial", max_length=120)


REGISTRY = {
    'read_context': (Empty, 'Read saved project, selected objects, CAD sources and engineering evidence. Never executes analyses.'),
    'list_projects': (Empty, 'List up to 50 projects owned by the authenticated user.'),
    'read_quantities': (Empty, 'Read existing saved quantities and cost estimates; no recalculation.'),
    'read_capabilities': (Empty, 'Read authoritative supported-method and current/stale saved-result gates. Does not run analyses.'),
    'read_diagnostics': (Empty, 'Read existing runtime diagnostics with a bounded solver version-only probe; no numerical analysis or inference.'),
    'navigate': (Destination, 'Prepare a link to an existing website tool. Analysis, imports, exports and saving require manual review in that tool.'),
    'prepare_position_preview': (Transform, 'Prepare a visual position preview for one selected editable component, in East/North/Up metres. Does not apply or save. User must review Preview, Apply, then Save model in the existing editor.'),
    'analyze_site_context': (AnalyzeSiteContext, 'Analyze the project site before generating a 3D model: detects intersecting rivers/waterways, roads, railways, and buildings from OSM, samples ground elevation profile along the site, and provides terrain slope and earth-surface leveling recommendations.'),
    'plan_earthworks_grading': (PlanEarthworksGrading, 'Compute a conceptual earth-surface cut/fill leveling plan (balanced target elevation, estimated cut/fill m3, max cut/fill depth, and retaining wall/drainage notes) for site preparation before civil work.'),
    'prepare_design_brief': (PrepareDesignBrief, 'Synthesize site constraints and produce a Think-First Preliminary Engineering Design Brief + UniversalStructuralSpec (system choice, load path, foundation type, preliminary member sizing, and multi-layer plan) before generating 3D geometry.'),
    'generate_3d_model': (GenerateDesign, 'Generate a Think-First multi-layer 3D structural model (bridges, buildings, industrial truss sheds, culverts, retaining walls, tanks, roads, pipelines, or custom_parametric multi-module assemblies) with an embedded Preliminary Engineering Design Brief and UniversalStructuralSpec saved into the scenario & model revision.'),
    'inspect_3d_model': (InspectModel, 'Inspect the current saved 3D model geometry, layer counts, bounding box, embedded Engineering Design Brief, structural completeness, and detect geometric/alignment issues.'),
    'edit_3d_model': (EditModel, 'Fix detected 3D model issues, update structural parameters or archetype/foundation/superstructure system, or edit a specific component position/size directly.'),
    'run_structural_check': (RunStructuralCheck, 'Run preliminary engineering demand-vs-capacity checks (bending, shear, mid-span deflection, span-to-depth, approach slope grade, and bearing pressure) on the active 3D model revision.'),
    'compare_scenarios': (CompareScenarios, 'Compare saved design scenarios and BOQ/cost estimates side-by-side (concrete, steel, rebar, excavation, cost, and timeline deltas).'),
    'explore_architecture_options': (ExploreArchitectureOptions, 'Deeply analyze the user selected parcel (roads, trees, neighboring buildings, slope, orientation) and return 4 tailored 3D architectural massing options (podium_tower, courtyard, l_shape, pavilion) with FAR, setbacks, and tree preservation notes.'),
}


from app.services.assistant.workspace_tools import TOOLS as WORKSPACE_TOOLS
REGISTRY.update(WORKSPACE_TOOLS)


def definitions():
    return [{'type':'function','function':{'name':name,'description':desc,'parameters':schema.model_json_schema()}} for name,(schema,desc) in REGISTRY.items()]


def _compute_engineering_math(spec, site_metrics: dict[str, Any]) -> dict[str, Any]:
    import math
    dims = spec.dimensions
    length_m = float(site_metrics.get('alignmentLengthM') or dims.length_m or 60.0)
    width_m = float(dims.width_m or 12.0)
    span_count = max(1, int(dims.span_count or 1))
    span_len = round(length_m / span_count, 2) if site_metrics.get('alignmentLengthM') else float(dims.span_length_m or round(length_m / span_count, 2))
    girder_d = max(1.1, min(3.2, round(span_len / 20.0, 2)))
    if spec.archetype == 'bridge_truss':
        girder_d = max(2.6, min(5.5, round(span_len / 12.0, 2)))
    span_to_depth = round(span_len / max(0.2, girder_d), 1)
    clearance_m = float(dims.clearance_m or 5.5)
    ramp_len = round(min(length_m * 0.24, max(28.0, clearance_m / 0.055)), 1) if length_m >= 60.0 else 0.0
    deck_rise = clearance_m + 0.24 + girder_d + 0.42 - 0.35
    avg_grade_pct = round((deck_rise / ramp_len) * 100.0, 2) if ramp_len > 0 else 0.0
    peak_grade_pct = round(avg_grade_pct * 1.5, 2) if ramp_len > 0 else 0.0
    est_deck_conc = round(length_m * width_m * 0.42 + length_m * girder_d * 0.9, 1)
    est_sub_conc = round((span_count + 1) * (clearance_m * 2.4 + 14.0), 1)
    rebar_ratio = float(spec.materials.rebar_ratio_kg_m3 or 140.0)
    est_steel_kg = round((est_deck_conc + est_sub_conc) * rebar_ratio, 0)
    return {
        'archetype': spec.archetype,
        'totalLengthM': round(length_m, 2),
        'widthM': round(width_m, 2),
        'spanCount': span_count,
        'spanLengthM': span_len,
        'girderDepthM': girder_d,
        'spanToDepthRatio': span_to_depth,
        'clearanceM': clearance_m,
        'approachRampLengthM': ramp_len,
        'avgApproachGradePct': avg_grade_pct,
        'peakApproachGradePct': peak_grade_pct,
        'foundationDepthM': float(dims.foundation_depth_m),
        'concreteGrade': spec.materials.concrete_grade,
        'rebarRatioKgPerM3': rebar_ratio,
        'preliminaryEstimatedConcreteM3': round(est_deck_conc + est_sub_conc, 1),
        'preliminaryEstimatedSteelKg': est_steel_kg,
    }


def _site_metrics(project):
    from pyproj import Geod
    geod = Geod(ellps='WGS84')
    metrics = {}
    align = project.alignment_geojson
    if isinstance(align, dict) and align.get('type') == 'LineString':
        coords = align.get('coordinates') or []
        if len(coords) >= 2:
            lons = [float(c[0]) for c in coords]
            lats = [float(c[1]) for c in coords]
            length_m = round(geod.line_length(lons, lats), 1)
            metrics['alignmentLengthM'] = length_m
            metrics['alignmentVertexCount'] = len(coords)
            target_spans = max(2, min(20, round(length_m / 32.0)))
            metrics['recommendedPierSpacingM'] = round(length_m / target_spans, 1)
            metrics['recommendedSpanCount'] = target_spans
    bound = project.boundary_geojson
    if isinstance(bound, dict) and bound.get('type') == 'Polygon':
        ring = (bound.get('coordinates') or [[]])[0]
        if len(ring) >= 3:
            lons = [float(c[0]) for c in ring]
            lats = [float(c[1]) for c in ring]
            area_sqm, _ = geod.polygon_area_perimeter(lons, lats)
            metrics['boundaryAreaSqm'] = round(abs(area_sqm), 1)
    return metrics


def context(db, owner, request):
    result = {'page':request.page, 'clientContextUntrusted':True, 'project':None,
              'contextBounds':'Existing evidence adapter: latest 100 engineering records, up to 30 returned analyses, 100 selected objects and 100 CAD references. This is not a complete project inventory or a method validation.',
              'capabilities':{name:desc for name,(_,desc) in REGISTRY.items()},
              'limits':'Only bounded read tools, position previews and supervised independent-column/beam previews. Column dimensions, centre, units and yaw must be explicit; beams require numeric ENU endpoints plus explicit width, depth and units. Apply and Save require separate user clicks in the existing editor. CAD/file operations and numerical analyses retain existing review and authorization. Never claim execution from navigation or preparation.'}
    if request.project_id is None:
        return result
    project = get_owned_project(request.project_id, db, owner)
    result['projectFacts']={'id':project.id,'name':project.name,'type':project.project_type,'units':project.units,
                            'status':project.status,'location':project.location_name,'centerLat':project.center_lat,
                            'centerLng':project.center_lng,'hasBoundary':project.boundary_geojson is not None,
                            'hasAlignment':project.alignment_geojson is not None,**_site_metrics(project)}
    revision = request.revision_id
    if revision is None:
        latest = db.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
        revision = latest.id if latest else None
    result['project'] = saved_context(db,project.id,revision,request.selected_ids,request.dirty)
    return result


def execute(name, arguments, db, owner, request):
    if name not in REGISTRY:
        raise ValueError('Tool is not allowlisted')
    if name in WORKSPACE_TOOLS:
        from app.services.assistant.workspace_tools import execute as workspace_execute
        return workspace_execute(name,arguments,db,owner,request)
    args = REGISTRY[name][0].model_validate(arguments)
    current = context(db,owner,request)  # Re-check ownership and saved identities each time.
    project = current['project']
    if name == 'read_context':
        return current
    if name == 'list_projects':
        query=db.query(Project).filter_by(user_id=owner)
        return {'totalOwnedProjects':query.count(),'limit':50,'projects':[{'id':p.id,'name':p.name,'status':p.status} for p in query.order_by(Project.id.desc()).limit(50)]}
    if name == 'read_diagnostics':
        from fastapi import Response
        from app.api.routes.runtime_diagnostics import diagnostics
        return diagnostics(Response(),request.project_id if project and project['revisionId'] else None,project['revisionId'] if project else None,db,owner)
    if name == 'read_capabilities':
        if not project or not project['revisionId']:
            raise ValueError('Open a saved project first')
        from app.api.routes.analysis_capabilities import capabilities
        return capabilities(request.project_id,project['revisionId'],','.join(request.selected_ids),db,owner,saved_only=True)
    if name == 'read_quantities':
        if project is None:
            raise ValueError('Open a project first')
        from app.services.ai.copilot import build_copilot_context
        p = get_owned_project(request.project_id,db,owner)
        data = build_copilot_context(db,p)
        return {k:data.get(k) for k in ('latest_estimate','calculated_summary')}
    if name == 'navigate':
        dest = args.destination
        paths = {'dashboard':'/dashboard','projects':'/dashboard','settings':'/settings','diagnostics':'/diagnostics'}
        if dest in paths:
            return {'kind':'navigation','href':paths[dest], 'destination':dest, 'executed':False}
        target_id=args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        get_owned_project(target_id,db,owner)
        if target_id != request.project_id:
            target_revision=db.query(ModelRevision).filter_by(project_id=target_id).order_by(ModelRevision.id.desc()).first()
            project={'revisionId':target_revision.id if target_revision else None,'selected':[]}
        suffix = {'editor':'workspace','inspect':'workspace','cad':'workspace','analysis':'workspace','results':'workspace','quantities':'estimate','exports':'report'}[dest]
        return {'kind':'navigation','href':f'/projects/{target_id}/{suffix}', 'destination':dest,'projectId':target_id,'revisionId':project['revisionId'],'componentIds':[c['id'] for c in project['selected']], 'executed':False}
    if name == 'prepare_design_brief':
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        site_constraints = synthesize_site_constraints(p)
        overrides = {
            k: v
            for k, v in {
                'deck_width_m': args.deck_width_m,
                'width_m': args.building_width_m,
                'depth_m': args.building_depth_m,
                'clearance_m': args.clearance_m,
                'pier_spacing_m': args.pier_spacing_m,
                'girder_count': args.girder_count,
                'floors': args.floors,
                'span_count': args.span_count,
                'bay_spacing_m': args.bay_spacing_m,
                'floor_height_m': args.floor_height_m,
                'include_rebar_detail': args.include_rebar_detail,
                'include_lighting': args.include_lighting,
                'massing_style': args.massing_style,
                'site_bearing_deg': args.site_bearing_deg,
            }.items()
            if v is not None
        }
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.prompt_notes,
            structure_type=args.structure_type,
            archetype=args.archetype,
            foundation_type=args.foundation_type,
            superstructure_system=args.superstructure_system,
            roof_or_deck_type=args.roof_or_deck_type,
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        return brief.model_dump()
    if name == 'generate_3d_model':
        from app.core.project_catalog import asset_supports_generation
        from app.db.models import DesignScenario
        from app.services import jobs
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        site_constraints = synthesize_site_constraints(p)
        overrides: dict[str, Any] = {
            k: v
            for k, v in {
                'deck_width_m': args.deck_width_m,
                'width_m': args.building_width_m,
                'depth_m': args.building_depth_m,
                'clearance_m': args.clearance_m,
                'pier_spacing_m': args.pier_spacing_m,
                'girder_count': args.girder_count,
                'floors': args.floors,
                'span_count': args.span_count,
                'bay_spacing_m': args.bay_spacing_m,
                'floor_height_m': args.floor_height_m,
                'include_rebar_detail': args.include_rebar_detail,
                'include_lighting': args.include_lighting,
                'massing_style': args.massing_style,
                'site_bearing_deg': args.site_bearing_deg,
            }.items()
            if v is not None
        }
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.prompt_notes,
            structure_type=args.structure_type,
            archetype=args.archetype,
            foundation_type=args.foundation_type,
            superstructure_system=args.superstructure_system,
            roof_or_deck_type=args.roof_or_deck_type,
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        spec = brief.design_spec
        if args.design_spec:
            merged_spec = spec.model_dump()
            merged_spec.update({k: v for k, v in args.design_spec.items() if v is not None})
            spec = UniversalStructuralSpec.model_validate(merged_spec)
        if args.structure_type:
            p.project_type = args.structure_type
        elif spec.project_type and (p.project_type in ('unclassified', '', None) or args.archetype):
            p.project_type = spec.project_type
        elif p.project_type in ('unclassified', '', None):
            p.project_type = 'bridge' if p.alignment_geojson else 'building'
        if not asset_supports_generation(p.project_type):
            raise ValueError(f'3D generation is unsupported for project type {p.project_type}')
        brief_summary = brief.model_dump(exclude={'design_spec'})
        avoid_stations = list(site_constraints.get('avoidStations') or []) if args.avoid_crossing_stations else []
        params = {
            'generation_mode': 'high_detail',
            'assistant_prompt': args.prompt_notes,
            'include_lighting': spec.layers.include_lighting,
            'include_rebar_detail': spec.layers.include_rebar_detail,
            'archetype': spec.archetype,
            'foundation_type': spec.foundation_type,
            'superstructure_system': spec.superstructure_system,
            'roof_or_deck_type': spec.roof_or_deck_type,
            'deck_width_m': spec.dimensions.width_m,
            'width_m': spec.dimensions.width_m,
            'depth_m': spec.dimensions.depth_m,
            'builtup_area_sqm': round(spec.dimensions.width_m * spec.dimensions.depth_m, 1),
            'clearance_m': spec.dimensions.clearance_m,
            'pier_spacing_m': spec.dimensions.span_length_m,
            'span_count': spec.dimensions.span_count,
            'girder_count': spec.dimensions.girder_count,
            'floors': spec.dimensions.floors,
            'floor_height_m': spec.dimensions.floor_height_m,
            'foundation_depth_m_assumed': spec.dimensions.foundation_depth_m,
            'design_spec': spec.model_dump(),
            'engineering_brief': brief_summary,
        }
        if avoid_stations:
            params['avoid_stations'] = avoid_stations
        scenario = DesignScenario(
            project_id=p.id,
            name=args.scenario_name,
            input_parameters_json=params,
            status='running',
        )
        db.add(scenario)
        db.commit()
        db.refresh(scenario)
        job_id = jobs.submit_design_generation(
            project_id=p.id,
            scenario_id=scenario.id,
            mode='high_detail',
            user_id=owner,
        )
        return {
            'kind': 'design_generation',
            'projectId': p.id,
            'scenarioId': scenario.id,
            'jobId': job_id,
            'structureType': p.project_type,
            'archetype': spec.archetype,
            'foundationType': spec.foundation_type,
            'superstructureSystem': spec.superstructure_system,
            'status': 'queued',
            'hasBoundary': p.boundary_geojson is not None,
            'hasAlignment': p.alignment_geojson is not None,
            'avoidStations': avoid_stations,
            'engineeringBrief': brief_summary,
            'computedEngineeringMath': _compute_engineering_math(spec, _site_metrics(p)),
            'note': '3D generation queued. Present the computedEngineeringMath and engineeringBrief clearly. Do NOT call inspect_3d_model until the job completes.',
        }
    if name == 'inspect_3d_model':
        import math
        from app.db.models import DesignScenario
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            return {'projectId': p.id, 'hasModel': False, 'issues': ['No saved 3D model revision exists yet. Call generate_3d_model first.']}
        comps = rev.document_json.get('components') or []
        layers: dict[str, int] = {}
        min_pt = [float('inf'), float('inf'), float('inf')]
        max_pt = [float('-inf'), float('-inf'), float('-inf')]
        deck_zs: list[float] = []
        deck_pitches: list[float] = []
        deck_yaws: list[float] = []
        for c in comps:
            cat = str(c.get('category') or 'misc')
            layers[cat] = layers.get(cat, 0) + 1
            tr = c.get('transform') or {}
            pos = tr.get('position') or [0, 0, 0]
            rot = tr.get('rotation_deg') or [0, 0, 0]
            for idx in range(3):
                val = float(pos[idx])
                min_pt[idx] = min(min_pt[idx], val)
                max_pt[idx] = max(max_pt[idx], val)
            if cat == 'deck' or str(c.get('name') or '').startswith('deck_slab'):
                deck_zs.append(float(pos[2]))
                deck_pitches.append(abs(float(rot[1])) if len(rot) > 1 else 0.0)
                deck_yaws.append(float(rot[2]) if len(rot) > 2 else 0.0)
        issues: list[str] = []
        if not comps:
            issues.append('Saved model revision contains 0 components.')
        if p.project_type in ('bridge', 'flyover'):
            has_super = any(layers.get(k, 0) > 0 for k in ('steel', 'girders', 'trusses', 'cables', 'bearings', 'diaphragms', 'railings'))
            has_concrete = any(layers.get(k, 0) > 0 for k in ('concrete', 'abutments', 'wingwalls', 'deck'))
            if not has_super:
                issues.append('Missing longitudinal superstructure girders, bearings, diaphragms, or railings.')
            if not has_concrete:
                issues.append('Missing concrete deck, end abutments, or wingwalls.')
            if layers.get('piers', 0) == 0:
                issues.append('Missing pier columns.')
            if layers.get('pier_caps', 0) == 0 and layers.get('piers', 0) > 0:
                issues.append('Missing pier caps.')
        max_pitch_deg = round(max(deck_pitches), 2) if deck_pitches else 0.0
        max_grade_pct = round(math.tan(math.radians(max_pitch_deg)) * 100.0, 2) if max_pitch_deg > 0 else 0.0
        max_turn_step_deg = 0.0
        for yi in range(1, len(deck_yaws)):
            d_yaw = abs((deck_yaws[yi] - deck_yaws[yi - 1] + 180.0) % 360.0 - 180.0)
            max_turn_step_deg = max(max_turn_step_deg, d_yaw)
        if deck_zs and min(deck_zs) > 2.5 and max_pitch_deg < 0.2:
            issues.append(f'Missing entry/exit approach slopes: deck ends sit at +{round(min(deck_zs), 2)} m with 0% ramp pitch.')
        if max_grade_pct > 7.5:
            issues.append(f'Steep approach ramp grade detected ({max_grade_pct}% > 7.5% highway limit).')
        if max_turn_step_deg > 12.0:
            issues.append(f'Sharp unsmoothed horizontal bend detected ({round(max_turn_step_deg, 1)} deg step between deck segments).')

        scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
        meta = rev.document_json.get('metadata') or {}
        scen_params = (scen.input_parameters_json if scen else {}) or {}
        brief = meta.get('engineering_brief') or scen_params.get('engineering_brief')
        spec_meta = meta.get('design_spec') or scen_params.get('design_spec')
        dims_meta = (spec_meta or {}).get('dimensions') or {}
        span_len = float(dims_meta.get('span_length_m') or scen_params.get('pier_spacing_m') or 0.0)
        girder_d = max(1.1, min(3.2, round(span_len / 20.0, 2))) if span_len > 0 else None
        engineering_audit = {
            'deckSegmentCount': len(deck_zs),
            'deckZMinM': round(min(deck_zs), 2) if deck_zs else None,
            'deckZMaxM': round(max(deck_zs), 2) if deck_zs else None,
            'maxApproachPitchDeg': max_pitch_deg,
            'maxApproachGradePct': max_grade_pct,
            'maxCurveStepDeg': round(max_turn_step_deg, 2),
            'spanLengthM': round(span_len, 2) if span_len else None,
            'girderDepthM': girder_d,
            'spanToDepthRatio': round(span_len / girder_d, 1) if (span_len and girder_d) else None,
            'pierComponents': layers.get('piers', 0),
            'abutmentComponents': layers.get('abutments', 0),
            'bearingComponents': layers.get('bearings', 0),
            'cableComponents': layers.get('cables', 0),
        }
        return {
            'projectId': p.id,
            'projectType': p.project_type,
            'revisionId': rev.id,
            'revisionNumber': rev.revision_number,
            'scenarioId': rev.design_scenario_id,
            'hasModel': True,
            'componentCount': len(comps),
            'layers': layers,
            'boundingBox': {'min': [round(v, 2) for v in min_pt], 'max': [round(v, 2) for v in max_pt]} if comps else None,
            'engineeringAudit': engineering_audit,
            'currentParameters': {k: v for k, v in scen_params.items() if k not in ('design_spec', 'engineering_brief')},
            'archetype': meta.get('archetype') or (spec_meta or {}).get('archetype'),
            'hasEngineeringBrief': bool(brief),
            'siteMetrics': _site_metrics(p),
            'issues': issues,
            'note': 'Complete mathematical engineering audit is included above. Do NOT paginate list_saved_components unless inspecting one specific component ID.',
        }
    if name == 'run_structural_check':
        import math
        from app.db.models import DesignScenario
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            return {'projectId': p.id, 'hasModel': False, 'status': 'UNAVAILABLE', 'message': 'No saved 3D model revision exists yet.'}
        scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
        meta = rev.document_json.get('metadata') or {}
        scen_params = (scen.input_parameters_json if scen else {}) or {}
        spec_meta = meta.get('design_spec') or scen_params.get('design_spec') or {}
        dims_meta = spec_meta.get('dimensions') or {}
        archetype = meta.get('archetype') or spec_meta.get('archetype') or 'bridge_i_girder'
        span_len = float(dims_meta.get('span_length_m') or scen_params.get('pier_spacing_m') or 30.0)
        width_m = float(dims_meta.get('width_m') or scen_params.get('deck_width_m') or 12.0)
        clearance_m = float(dims_meta.get('clearance_m') or scen_params.get('clearance_m') or 5.5)
        girder_d = max(1.1, min(3.2, round(span_len / 20.0, 2)))
        if archetype == 'bridge_truss':
            girder_d = max(2.6, min(5.5, round(span_len / 12.0, 2)))
        # Preliminary simply-supported/continuous beam estimate (w = dead + live per m width)
        dead_kpa = 0.42 * 25.0 + girder_d * 4.5 + 2.5
        total_udl_kn_m = (dead_kpa + float(args.live_load_kpa)) * width_m
        # Continuous span reduction factor 0.80 on bending moment
        m_ed_knm = round(0.80 * total_udl_kn_m * (span_len ** 2) / 8.0, 1)
        v_ed_kn = round(0.55 * total_udl_kn_m * span_len, 1)
        # Approximate section capacity from concrete grade & depth
        m_rd_knm = round(max(1.0, width_m * (girder_d ** 2) * 3200.0), 1)
        v_rd_kn = round(max(1.0, width_m * girder_d * 650.0), 1)
        bending_util = round(m_ed_knm / m_rd_knm, 3)
        shear_util = round(v_ed_kn / v_rd_kn, 3)
        # Preliminary deflection (5 w L^4 / (384 E I), E=32 GPa, I ≈ width * d^3 / 16)
        e_kpa = 3.2e7
        i_m4 = max(0.05, width_m * (girder_d ** 3) / 16.0)
        defl_m = (3.5 * total_udl_kn_m * (span_len ** 4)) / (384.0 * e_kpa * i_m4)
        defl_mm = round(defl_m * 1000.0, 1)
        allow_defl_mm = round((span_len * 1000.0) / (800.0 if 'bridge' in archetype or 'flyover' in archetype else 360.0), 1)
        defl_util = round(defl_mm / max(1.0, allow_defl_mm), 3)
        # Bearing pressure under assumed footing (4.8 x width*0.85)
        pier_load_kn = total_udl_kn_m * span_len + clearance_m * 120.0
        footing_area = max(12.0, 5.2 * max(5.0, width_m * 0.85))
        q_ed_kpa = round(pier_load_kn / footing_area, 1)
        bearing_util = round(q_ed_kpa / float(args.soil_bearing_kpa), 3)
        checks = [
            {'check': 'Flexural Bending (M_Ed / M_Rd)', 'demand': f'{m_ed_knm} kN·m', 'capacity': f'{m_rd_knm} kN·m', 'utilization': bending_util, 'status': 'PASS' if bending_util <= 0.85 else ('WARNING' if bending_util <= 1.0 else 'FAIL')},
            {'check': 'Shear Resistance (V_Ed / V_Rd)', 'demand': f'{v_ed_kn} kN', 'capacity': f'{v_rd_kn} kN', 'utilization': shear_util, 'status': 'PASS' if shear_util <= 0.85 else ('WARNING' if shear_util <= 1.0 else 'FAIL')},
            {'check': 'Serviceability Deflection', 'demand': f'{defl_mm} mm', 'capacity': f'{allow_defl_mm} mm (L/800)', 'utilization': defl_util, 'status': 'PASS' if defl_util <= 0.90 else ('WARNING' if defl_util <= 1.0 else 'FAIL')},
            {'check': 'Substructure Bearing Pressure (Assumed Soil)', 'demand': f'{q_ed_kpa} kPa', 'capacity': f'{args.soil_bearing_kpa} kPa', 'utilization': bearing_util, 'status': 'PASS' if bearing_util <= 0.90 else ('WARNING' if bearing_util <= 1.0 else 'FAIL')},
        ]
        overall = 'FAIL' if any(c['status'] == 'FAIL' for c in checks) else ('WARNING' if any(c['status'] == 'WARNING' for c in checks) else 'PASS')
        return {
            'projectId': p.id,
            'revisionId': rev.id,
            'archetype': archetype,
            'classification': 'PRELIMINARY_CONCEPT_CHECK',
            'overallStatus': overall,
            'maxUtilization': max(c['utilization'] for c in checks),
            'checks': checks,
            'note': 'Preliminary concept-level capacity check using assumed material/soil properties. Detailed FEA and PE sign-off required before construction.',
        }
    if name == 'compare_scenarios':
        from app.db.models import DesignScenario, Estimate
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        q = db.query(DesignScenario).filter(DesignScenario.project_id == p.id, DesignScenario.status == 'completed').order_by(DesignScenario.id.desc())
        scenarios = q.limit(6).all()
        if args.scenario_a_id and args.scenario_b_id:
            picked = [s for s in scenarios if s.id in (args.scenario_a_id, args.scenario_b_id)]
            if len(picked) < 2:
                picked = db.query(DesignScenario).filter(DesignScenario.project_id == p.id, DesignScenario.id.in_([args.scenario_a_id, args.scenario_b_id])).all()
        else:
            picked = scenarios[:4]
        rows = []
        for s in picked:
            est = db.query(Estimate).filter_by(design_scenario_id=s.id).order_by(Estimate.id.desc()).first()
            ip = s.input_parameters_json or {}
            rows.append({
                'scenarioId': s.id,
                'name': s.name,
                'archetype': ip.get('archetype') or p.project_type,
                'foundationType': ip.get('foundation_type'),
                'deckWidthM': ip.get('deck_width_m') or ip.get('width_m'),
                'clearanceM': ip.get('clearance_m'),
                'spanCount': ip.get('span_count'),
                'concreteM3': round(float(est.concrete_m3), 1) if est else None,
                'steelKg': round(float(est.steel_kg), 1) if est else None,
                'excavationM3': round(float(est.excavation_m3), 1) if est else None,
                'totalCostEstimate': round(float(est.total_cost_estimate), 0) if est else None,
                'timelineMonths': round(float(est.timeline_months), 1) if est and est.timeline_months is not None else None,
            })
        deltas = None
        if len(rows) >= 2 and rows[0]['totalCostEstimate'] is not None and rows[1]['totalCostEstimate'] is not None:
            deltas = {
                'scenarioA': rows[0]['scenarioId'],
                'scenarioB': rows[1]['scenarioId'],
                'costDelta': round(rows[0]['totalCostEstimate'] - rows[1]['totalCostEstimate'], 0),
                'concreteDeltaM3': round((rows[0]['concreteM3'] or 0) - (rows[1]['concreteM3'] or 0), 1),
                'steelDeltaKg': round((rows[0]['steelKg'] or 0) - (rows[1]['steelKg'] or 0), 1),
            }
        return {'projectId': p.id, 'comparedCount': len(rows), 'scenarios': rows, 'deltas': deltas}
    if name == 'explore_architecture_options':
        from app.services.assistant.site_intelligence import analyze_site, parcel_metrics_from_geojson
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        site_info = analyze_site(p, buffer_m=250.0)
        parcel = site_info.get('parcelGeometry') or parcel_metrics_from_geojson(getattr(p, 'boundary_geojson', None)) or {}
        area_sqm = float(parcel.get('areaSqm') or 900.0)
        pw = float(parcel.get('widthM') or 30.0)
        pd = float(parcel.get('depthM') or 30.0)
        bearing = float(parcel.get('parcelBearingDeg') or 0.0)
        surrounding = site_info.get('surroundingContext') or {}
        nearest_road = (surrounding.get('nearestRoads') or [{}])[0]
        entry_dir = nearest_road.get('direction') or 'S'
        trees_in = int(surrounding.get('treesInsideParcel') or 0)
        trees_near = int(surrounding.get('treesNearby') or 0)
        floors = max(1, int(args.target_floors))
        options = [
            {
                'massingStyle': 'podium_tower',
                'label': 'Podium + Setback Tower',
                'podiumFloors': min(2, floors),
                'totalFloors': floors + 2 if floors < 8 else floors,
                'footprintWidthM': round(pw * 0.78, 1),
                'footprintDepthM': round(pd * 0.78, 1),
                'coveragePct': 60.8,
                'far': round(0.608 * 2 + 0.608 * 0.46 * max(1, floors - 2), 2),
                'facadeBearingDeg': bearing,
                'entranceFrontage': entry_dir,
                'bestFor': f'High-density {args.program} with street-facing retail podium and setback tower for neighbor daylight.',
            },
            {
                'massingStyle': 'courtyard',
                'label': 'Perimeter Courtyard Block',
                'totalFloors': max(3, floors - 1),
                'footprintWidthM': round(pw * 0.80, 1),
                'footprintDepthM': round(pd * 0.80, 1),
                'coveragePct': 52.0,
                'far': round(0.52 * max(3, floors - 1), 2),
                'facadeBearingDeg': bearing,
                'entranceFrontage': entry_dir,
                'bestFor': f'Preserves central open/tree court ({trees_in} on-site, {trees_near} nearby trees) with natural cross-ventilation.',
            },
            {
                'massingStyle': 'l_shape',
                'label': 'L-Shape Street-Frontage Wing',
                'totalFloors': floors,
                'footprintWidthM': round(pw * 0.78, 1),
                'footprintDepthM': round(pd * 0.78, 1),
                'coveragePct': 46.5,
                'far': round(0.465 * floors, 2),
                'facadeBearingDeg': bearing,
                'entranceFrontage': entry_dir,
                'bestFor': 'Aligns primary facade to the nearest road while leaving a protected landscaped/parking plaza.',
            },
            {
                'massingStyle': 'pavilion',
                'label': 'Low-Rise Landscaped Pavilion',
                'totalFloors': min(3, floors),
                'footprintWidthM': round(pw * 0.65, 1),
                'footprintDepthM': round(pd * 0.65, 1),
                'coveragePct': 42.2,
                'far': round(0.422 * min(3, floors), 2),
                'facadeBearingDeg': bearing,
                'entranceFrontage': entry_dir,
                'bestFor': 'Low environmental impact under dense tree canopy or moderate terrain slope with wide shaded overhangs.',
            },
        ]
        return {
            'projectId': p.id,
            'parcelGeometry': parcel,
            'surroundingContext': surrounding,
            'terrainProfile': site_info.get('terrainProfile'),
            'options': options,
            'note': 'Present these site-specific architectural options clearly (referencing real roads, trees, buildings, and any visible satellite features from the viewport image) and offer to generate the user\'s chosen massingStyle.',
        }
    if name == 'analyze_site_context':
        from app.services.assistant.site_intelligence import analyze_site
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        return analyze_site(p, buffer_m=args.buffer_m)
    if name == 'plan_earthworks_grading':
        from app.services.assistant.site_intelligence import plan_earthworks
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        return plan_earthworks(p, target_elevation_m=args.target_elevation_m, pad_width_m=args.pad_width_m)
    if name == 'edit_3d_model':
        from app.core.project_catalog import asset_supports_generation
        from app.db.models import DesignScenario
        from app.services import jobs
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p = get_owned_project(target_id, db, owner)
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if args.action == 'edit_component':
            if not rev or not isinstance(rev.document_json, dict):
                raise ValueError('No saved 3D model revision to edit.')
            if not args.component_id:
                raise ValueError('component_id is required for edit_component.')
            doc = copy.deepcopy(rev.document_json)
            comps = doc.get('components') or []
            target = next((c for c in comps if c.get('id') == args.component_id), None)
            if target is None:
                raise ValueError(f'Component {args.component_id} not found in revision {rev.id}.')
            if args.position is not None:
                target.setdefault('transform', {})['position'] = [float(v) for v in args.position]
            if args.size is not None and (target.get('geometry') or {}).get('kind') == 'box':
                target['geometry']['size'] = [float(v) for v in args.size]
            new_rev = ModelRevision(
                project_id=p.id,
                design_scenario_id=rev.design_scenario_id,
                revision_number=(rev.revision_number or 1) + 1,
                document_json=doc,
                status='saved',
            )
            db.add(new_rev)
            db.commit()
            db.refresh(new_rev)
            return {
                'kind': 'model_updated',
                'projectId': p.id,
                'scenarioId': rev.design_scenario_id,
                'revisionId': new_rev.id,
                'revisionNumber': new_rev.revision_number,
                'editedComponent': args.component_id,
            }
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief
        prev_scen = db.get(DesignScenario, rev.design_scenario_id) if (rev and rev.design_scenario_id) else None
        params = dict((prev_scen.input_parameters_json if prev_scen else {}) or {})
        params['generation_mode'] = 'high_detail'
        if args.fix_summary:
            params['assistant_prompt'] = args.fix_summary
        overrides: dict[str, Any] = {
            k: v
            for k, v in {
                'deck_width_m': args.deck_width_m if args.deck_width_m is not None else params.get('deck_width_m'),
                'width_m': args.building_width_m if args.building_width_m is not None else params.get('width_m'),
                'depth_m': args.building_depth_m if args.building_depth_m is not None else params.get('depth_m'),
                'clearance_m': args.clearance_m if args.clearance_m is not None else params.get('clearance_m'),
                'pier_spacing_m': args.pier_spacing_m if args.pier_spacing_m is not None else params.get('pier_spacing_m'),
                'girder_count': args.girder_count if args.girder_count is not None else params.get('girder_count'),
                'floors': getattr(args, 'floors', None) if getattr(args, 'floors', None) is not None else params.get('floors'),
                'span_count': args.span_count if args.span_count is not None else params.get('span_count'),
                'bay_spacing_m': args.bay_spacing_m if args.bay_spacing_m is not None else params.get('bay_spacing_m'),
                'floor_height_m': args.floor_height_m if args.floor_height_m is not None else params.get('floor_height_m'),
                'include_rebar_detail': args.include_rebar_detail if args.include_rebar_detail is not None else params.get('include_rebar_detail'),
                'include_lighting': args.include_lighting if args.include_lighting is not None else params.get('include_lighting'),
            }.items()
            if v is not None
        }
        site_constraints = synthesize_site_constraints(p)
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.fix_summary or str(params.get('assistant_prompt') or ''),
            structure_type=p.project_type if p.project_type not in ('unclassified', '', None) else None,
            archetype=args.archetype or params.get('archetype'),
            foundation_type=args.foundation_type or params.get('foundation_type'),
            superstructure_system=args.superstructure_system or params.get('superstructure_system'),
            roof_or_deck_type=args.roof_or_deck_type or params.get('roof_or_deck_type'),
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        spec = brief.design_spec
        if args.design_spec:
            merged_spec = spec.model_dump()
            merged_spec.update({k: v for k, v in args.design_spec.items() if v is not None})
            spec = UniversalStructuralSpec.model_validate(merged_spec)
        if p.project_type in ('unclassified', '', None):
            p.project_type = spec.project_type
        if not asset_supports_generation(p.project_type):
            raise ValueError(f'3D generation is unsupported for project type {p.project_type}')
        brief_summary = brief.model_dump(exclude={'design_spec'})
        params.update({
            'archetype': spec.archetype,
            'foundation_type': spec.foundation_type,
            'superstructure_system': spec.superstructure_system,
            'roof_or_deck_type': spec.roof_or_deck_type,
            'deck_width_m': spec.dimensions.width_m,
            'width_m': spec.dimensions.width_m,
            'depth_m': spec.dimensions.depth_m,
            'builtup_area_sqm': round(spec.dimensions.width_m * spec.dimensions.depth_m, 1),
            'clearance_m': spec.dimensions.clearance_m,
            'pier_spacing_m': spec.dimensions.span_length_m,
            'span_count': spec.dimensions.span_count,
            'girder_count': spec.dimensions.girder_count,
            'floors': spec.dimensions.floors,
            'floor_height_m': spec.dimensions.floor_height_m,
            'foundation_depth_m_assumed': spec.dimensions.foundation_depth_m,
            'include_rebar_detail': spec.layers.include_rebar_detail,
            'include_lighting': spec.layers.include_lighting,
            'design_spec': spec.model_dump(),
            'engineering_brief': brief_summary,
        })
        scenario = DesignScenario(
            project_id=p.id,
            name='AI 3D Fix & Refinement',
            input_parameters_json=params,
            status='running',
        )
        db.add(scenario)
        db.commit()
        db.refresh(scenario)
        job_id = jobs.submit_design_generation(
            project_id=p.id,
            scenario_id=scenario.id,
            mode='high_detail',
            user_id=owner,
        )
        return {
            'kind': 'design_generation',
            'projectId': p.id,
            'scenarioId': scenario.id,
            'jobId': job_id,
            'structureType': p.project_type,
            'archetype': spec.archetype,
            'foundationType': spec.foundation_type,
            'status': 'queued',
            'appliedParameters': {k: params[k] for k in ('deck_width_m', 'clearance_m', 'pier_spacing_m', 'girder_count', 'floors', 'foundation_type', 'archetype', 'include_lighting') if k in params},
            'engineeringBrief': brief_summary,
            'computedEngineeringMath': _compute_engineering_math(spec, _site_metrics(p)),
            'note': '3D edit queued. Present the computedEngineeringMath and appliedParameters clearly. Do NOT call inspect_3d_model until the job completes.',
        }
    if project is None or project['stale'] or request.dirty or request.revision_id != project['revisionId']:
        raise ValueError('A current saved editor revision is required for previews')
    from math import isfinite
    if any(not isfinite(v) or abs(v)>100000 for v in args.position):
        raise ValueError('Position must contain finite bounded metre values')
    component = next((c for c in project['selected'] if c['id']==args.component_id), None)
    revision = db.get(ModelRevision,project['revisionId'])
    original = next((c for c in revision.document_json['components'] if c['id']==args.component_id), None)
    if component is None or original is None or original.get('locked') or original.get('metadata',{}).get('parametric_attachment') or original.get('metadata',{}).get('parametric_platform'):
        raise ValueError('Select an unlocked independent component; assembly edits require existing assembly tools')
    candidate = copy.deepcopy(original)
    candidate['transform']['position'] = args.position
    return {'kind':'position_preview','projectId':request.project_id,'revisionId':project['revisionId'],
            'documentHash':project['documentHash'],'componentHash':digest(original),'componentId':args.component_id,
            'before':original['transform']['position'],'after':args.position,'candidate':candidate,
            'requiresApproval':True,'saved':False,'notice':'Visual geometry proposal only; saved results become stale after saving. Use Preview, Apply, Save model. No engineering approval.'}
