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
    model_config = ConfigDict(extra='forbid', strict=True)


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
}


from app.services.assistant.workspace_tools import TOOLS as WORKSPACE_TOOLS
REGISTRY.update(WORKSPACE_TOOLS)


def definitions():
    return [{'type':'function','function':{'name':name,'description':desc,'parameters':schema.model_json_schema()}} for name,(schema,desc) in REGISTRY.items()]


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
        }
    if name == 'inspect_3d_model':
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
        for c in comps:
            cat = str(c.get('category') or 'misc')
            layers[cat] = layers.get(cat, 0) + 1
            pos = (c.get('transform') or {}).get('position') or [0, 0, 0]
            for idx in range(3):
                val = float(pos[idx])
                min_pt[idx] = min(min_pt[idx], val)
                max_pt[idx] = max(max_pt[idx], val)
        issues: list[str] = []
        if not comps:
            issues.append('Saved model revision contains 0 components.')
        if p.project_type in ('bridge', 'flyover'):
            if layers.get('steel', 0) == 0:
                issues.append('Missing longitudinal steel girders, bearings, diaphragms, or railings.')
            if layers.get('concrete', 0) == 0:
                issues.append('Missing end abutments and wingwalls.')
            if layers.get('piers', 0) == 0:
                issues.append('Missing pier columns.')
            if layers.get('pier_caps', 0) == 0 and layers.get('piers', 0) > 0:
                issues.append('Missing pier caps.')
        scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
        meta = rev.document_json.get('metadata') or {}
        scen_params = (scen.input_parameters_json if scen else {}) or {}
        brief = meta.get('engineering_brief') or scen_params.get('engineering_brief')
        spec_meta = meta.get('design_spec') or scen_params.get('design_spec')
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
            'currentParameters': scen_params,
            'archetype': meta.get('archetype') or (spec_meta or {}).get('archetype'),
            'hasEngineeringBrief': bool(brief),
            'engineeringBrief': brief,
            'siteMetrics': _site_metrics(p),
            'issues': issues,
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
