"""Read-only saved beam demand provenance. No combination factors or solver."""
import hashlib
import json
import math
from app.services.design import frame_loads

VERSION='BEAM_DEMAND_PROVENANCE_V2'
LOAD_UNITS='N, N/m, m, kg/m³, m/s²; +X East, +Y Up'
COORDINATES='Analytical X = saved East - origin.E; Y = saved Up - origin.U; rotation about -North; physical North constant'
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def finite(value):
    return type(value) in (int,float) and math.isfinite(value)

def reference(result,component_id,case_name,document):
    """Incomplete legacy payloads are rejected, never promoted or repaired.

    Saved JSON may contain null/scalar values where current serializers emit
    objects and lists. Normalize these schema failures to the route's explicit
    unsupported-input response instead of an unhandled AttributeError/500.
    """
    try:
        return _reference(result,component_id,case_name,document)
    except (AttributeError,KeyError,IndexError,TypeError) as error:
        raise ValueError('Malformed saved beam evidence; structured load, graph and sample metadata required') from error


def _reference(result,component_id,case_name,document):
    if result.get('status')!='VERIFIED' or result.get('verified') is not True:
        raise ValueError('Saved source must have verified numerical status; this is not design qualification')
    if result.get('model_document_sha256')!=digest(document):
        raise ValueError('Saved result document digest conflicts with current revision')
    inputs=result.get('inputs',{})
    if inputs.get('units') not in ('SI','N-mm'):
        raise ValueError('Missing or unsupported saved solver input units')
    if result.get('inputs_sha256')!=digest(inputs):
        raise ValueError('Saved load input digest missing or conflicting')
    root=result
    candidates=[c for c in [root,*result.get('load_case_results',[])] if c.get('case_name')==case_name]
    if not candidates:raise ValueError('Exact saved load-case identifier required; no default substitution')
    # Existing result duplicates its primary case inside load_case_results.
    keys=('case_name','case_kind','applied_loads','elements','physical_to_analytical_graph','superposition_verification')
    if len({digest({k:c.get(k) for k in keys}) for c in candidates})!=1:
        raise ValueError('Conflicting duplicate saved load-case metadata')
    for candidate in candidates:
        if candidate.get('model_document_sha256') not in (None,digest(document)) or candidate.get('model_revision_id') not in (None,result.get('model_revision_id')):
            raise ValueError('Saved load-case document/revision conflicts with source result')
    case=candidates[0];applied=case.get('applied_loads',{})
    if applied.get('name')!=case_name or applied.get('units')!=LOAD_UNITS:
        raise ValueError('Missing/conflicting applied-load identifier or canonical SI output contract')
    declared=[c for c in inputs.get('load_cases',[]) if c.get('name')==case_name]
    combination=inputs.get('combination')
    combo=combination if combination and combination.get('name')==case_name else None
    if (len(declared)==1)==bool(combo) or len(declared)>1:
        raise ValueError('Saved case must resolve uniquely to one explicit input case or combination')
    if declared:
        validated=frame_loads.LoadCase.model_validate(declared[0]).model_dump()
        if case.get('case_kind')!='INDEPENDENT_LINEAR_LOAD_CASE' or applied.get('factors') is not None or applied.get('source')!=validated['source']:
            raise ValueError('Independent case conflicts with saved load or combination metadata')
        load_identity=dict(kind='INDEPENDENT_LINEAR_LOAD_CASE',name=case_name,source=validated['source'],input_sha256=digest(validated))
    else:
        validated=frame_loads.Combination.model_validate(combo).model_dump()
        names=[c.get('name') for c in inputs.get('load_cases',[])];refs=[f['case_name'] for f in validated['factors']]
        if len(set(names))!=len(names) or len(set(refs))!=len(refs) or any(n not in names for n in refs) or case_name in names:
            raise ValueError('Combination references must be unique existing cases')
        if (case.get('case_kind')!='LINEAR_SUPERPOSITION_VERIFIED_AGAINST_COMBINED_SOLVE' or
            applied.get('factors')!=validated['factors'] or applied.get('source')!=validated['source'] or
            case.get('superposition_verification',{}).get('passed') is not True or
            case.get('superposition_verification',{}).get('factors')!=validated['factors']):
            raise ValueError('Combination metadata/factors/superposition evidence conflicts')
        load_identity=dict(kind='USER_DECLARED_LINEAR_COMBINATION_NOT_CODE_QUALIFIED',name=case_name,source=validated['source'],factors=validated['factors'],input_sha256=digest(validated))
    graph=case.get('physical_to_analytical_graph',{})
    if graph.get('coordinate_mapping')!=COORDINATES:
        raise ValueError('Missing or unsupported saved coordinate/sign convention')
    if graph!=result.get('physical_to_analytical_graph'):
        raise ValueError('Saved load-case graph conflicts with result graph')
    # Reuse the existing pure load normalization, never its structural solver.
    declared_cases=[frame_loads.LoadCase.model_validate(c).model_dump() for c in inputs.get('load_cases',[])]
    try:
        normalized=frame_loads.normalize(dict(load_cases=declared_cases,combination=combination),graph)
        expected=frame_loads.combine(normalized,validated) if combo else next(c for c in normalized if c['name']==case_name)
    except (KeyError,IndexError,TypeError,StopIteration) as error:
        raise ValueError('Incomplete saved input/member metadata; load provenance cannot be reconstructed') from error
    if digest(applied)!=digest(expected):
        raise ValueError('Saved applied loads conflict with exact input cases/combination factors')
    if case.get('model_document_sha256') not in (None,digest(document)) or case.get('model_revision_id') not in (None,result.get('model_revision_id')):
        raise ValueError('Saved load-case document/revision conflicts with source result')
    members=[m for m in graph.get('members',[]) if m.get('component_id')==component_id]
    components=[c for c in document.get('components',[]) if c.get('id')==component_id]
    if len(members)!=1 or len(components)!=1 or members[0].get('axis')!='East':
        raise ValueError('Exact saved beam member and local East axis required')
    component=components[0];transform=component.get('transform',{})
    if component.get('category')!='beam' or transform.get('rotation_deg')!=[0,0,0] or transform.get('scale')!=[1,1,1]:
        raise ValueError('Saved result mapping supports only unrotated unscaled East beams')
    if members[0].get('size_m')!=component.get('geometry',{}).get('size'):
        raise ValueError('Saved member section conflicts with current component geometry')
    elements=[e for e in case.get('elements',[]) if e.get('component_id')==component_id]
    samples=[]
    for e in elements:
        group=e.get('samples',[])
        if len(group)<2:raise ValueError('Missing beam sample positions/local force evidence')
        first,last=group[0].get('position_m'),group[-1].get('position_m')
        if not all(isinstance(p,list) and len(p)==2 and all(finite(v) for v in p) for p in (first,last)) or last[0]<=first[0] or abs(last[1]-first[1])>1e-8:
            raise ValueError('Unsupported local element axis or reversed/sloping beam samples')
        for s in group:
            p=s.get('position_m')
            if not isinstance(p,list) or len(p)!=2 or not all(finite(v) for v in p) or not finite(s.get('moment_nm')) or not finite(s.get('axial_n')):
                raise ValueError('Finite signed Nm, N and planar metre positions required')
            if abs(p[1]-first[1])>1e-8 or not first[0]-1e-8<=p[0]<=last[0]+1e-8:
                raise ValueError('Sample position conflicts with horizontal element domain')
            samples.append(dict(position_planar_m=p,moment_nm=s['moment_nm'],moment_knm=s['moment_nm']/1000,axial_n=s['axial_n']))
    if not samples:raise ValueError('Exact component has no saved samples')
    signed=[s['moment_knm'] for s in samples]
    return dict(version=VERSION,status='REFERENCE_ONLY',action_basis='UNQUALIFIED_FACTORED_STATUS_NOT_IDENTIFIED',
        source_metadata_status='CONSISTENT_WITH_SUPPORTED_SAVED_FORMAT',freshness='CURRENT_AT_REQUEST',component_id=component_id,case_name=case_name,
        load_identity=load_identity,units=dict(solver_input=inputs['units'],saved_moment='N m',display_moment='kN m',position='planar metres; X East, Y Up'),
        axes=dict(member='East',element='i to j increasing East',moment='Saved signed internal diagram: -Mi + Vi*x + qlocal_y*x^2/2',bottom_tension_mapping='UNQUALIFIED_DO_NOT_ABSOLUTE_PEAK_TO_POSITIVE_DESIGN'),
        signed_min_knm=min(signed),signed_max_knm=max(signed),absolute_sample_peak_knm=max(abs(v) for v in signed),sample_count=len(samples),samples=samples,
        sample_sha256=digest(samples),verified_saved_design_demand=False,design_moment_knm=None,
        combination_qualification='BLOCKED_NO_AUTHENTICATED_INDIAN_COMBINATION_PROFILE_OR_LOAD_TYPES',
        warnings=['Numerical VERIFIED is not factored/design verification','Sample extrema are not a whole-member design envelope','No DL/IL category or qualified combination factors exist in current input schema','Axial/torsional/bending-face applicability cannot be established as pure positive flexure from a sample peak','Manual demand is independent and never promoted by linking this reference'],engineering_approval='DISABLED')
