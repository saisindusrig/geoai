"""Read-only display admission. Never calculates, persists, or certifies a result."""
import math

def cantilever_binding(document, inputs):
    """Identity/section mapping only, not a response calculation or new solver."""
    components=document.get('components', [])
    if inputs.get('kind')!='cantilever' or len(components)!=1:
        raise ValueError('Only the existing dedicated single cantilever mapping is supported')
    beam=components[0];size=beam['geometry']['size'];L=inputs['length_m']
    if (beam['category']!='beam' or beam['geometry']['kind']!='box'
            or not math.isclose(size[0],L,rel_tol=0,abs_tol=1e-7)
            or not math.isclose(inputs['area_m2'],size[1]*size[2],rel_tol=1e-8,abs_tol=1e-12)
            or not math.isclose(inputs['inertia_m4'],size[1]*size[2]**3/12,rel_tol=1e-8,abs_tol=1e-14)):
        raise ValueError('Explicit cantilever A/Iz must match the saved rectangular beam dimensions')
    return dict(kind='cantilever',origin_enu_m=[0,0,0],node_positions_m=[[0,0],[L,0]],component_ids=[beam['id']],
                coordinate_mapping='Analytical X = saved East; Y = saved Up; positive rotation about -North; member local X runs fixed base to free tip',
                members=[dict(component_id=beam['id'],name=beam['name'],axis='East',length_m=L,size_m=size,node_ids=[1,2])])

def saved_result_report_response(project_id, row, status, limits):
    """Common existing frame-report contract; calculations never enter model PDFs."""
    import json,hashlib
    from fastapi import Response,HTTPException
    if status!='VERIFIED':raise HTTPException(409,'Current numerically verified saved evidence required; refresh stale analysis first')
    digest=hashlib.sha256(json.dumps(row.result_json,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    payload=dict(report_version=1,project_id=project_id,analysis_id=row.id,model_revision_id=row.model_revision_id,
                 result_sha256=digest,algorithm_version=row.algorithm_version,status=status,limitations=limits,
                 engineering_approval='DISABLED',code_checks='DISABLED',evidence=row.result_json)
    return Response(json.dumps(payload,indent=2,allow_nan=False),media_type='application/json',headers={
        'Content-Disposition':f'attachment; filename=project_{project_id}_frame_{row.id}_report.json',
        'Cache-Control':'private, no-store','X-Struvo-Result-Sha256':digest,
        'X-Struvo-Document-Sha256':row.result_json['model_document_sha256'],'X-Struvo-Revision-Id':str(row.model_revision_id)})


def validate_frame(body, component_ids):
    if body.get('status') != 'VERIFIED' or not body.get('solver_version') or not body.get('run_id'):
        raise ValueError('Missing successful saved numerical run identity')
    if body.get('inputs', {}).get('units') not in ('SI', 'N-mm'):
        raise ValueError('Unsupported or missing solver input units')
    comparisons=body.get('comparisons', {})
    if (body.get('verified') is not True or body.get('convergence_code') != 0
            or not comparisons or any(c.get('passed') is not True for c in comparisons.values())):
        raise ValueError('Missing or failed saved independent numerical comparisons/convergence')
    if body.get('engineering_approval') != 'DISABLED' or body.get('code_checks') != 'DISABLED':
        raise ValueError('Missing bounded numerical-only classification')
    graph = body.get('physical_to_analytical_graph', {})
    ids = graph.get('component_ids', [])
    if not ids or not set(ids).issubset(component_ids) or not graph.get('coordinate_mapping'):
        raise ValueError('Missing or mismatched component/local-axis mapping')
    elements = body.get('elements', [])
    if not elements:
        raise ValueError('No saved member samples')
    def numbers(values):
        return all(isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v) for v in values)
    for element in elements:
        if element.get('component_id') not in ids or not element.get('samples'):
            raise ValueError('Samples refer to an unsupported component')
        for sample in element['samples']:
            # elastic_frame normalizes both admitted solver unit systems to these SI fields.
            if (len(sample.get('position_m', [])) != 2 or len(sample.get('displacement_m', [])) != 2
                    or not numbers([*sample['position_m'], *sample['displacement_m'],
                                    sample.get('moment_nm'), sample.get('shear_n'), sample.get('axial_n')])):
                raise ValueError('Missing, nonfinite, or incompatible SI sample values')
    for case in body.get('load_case_results', []):
        validate_frame({**case, 'inputs': body['inputs'], 'physical_to_analytical_graph': graph,
                        'load_case_results': []}, component_ids)


def project_records(records, *, revision_id, scenario_id, document_sha256, component_ids):
    admitted, rejected = [], []
    for row in records:
        body = row.get('result', {})
        # Input/proposal/explanation records are not numerical results.
        if not (body.get('elements') or body.get('frames')):
            continue
        try:
            if (row.get('model_revision_id') != revision_id or row.get('status') != 'VERIFIED'
                    or body.get('scenario_id') != scenario_id
                    or body.get('model_document_sha256') != document_sha256):
                raise ValueError('Stale or mismatched scenario/revision/document evidence')
            frames = [f['result'] for f in body['frames']] if body.get('frames') else [body]
            for frame in frames:
                validate_frame(frame, component_ids)
            admitted.append(row)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as error:
            rejected.append({'id': row.get('id'), 'status': 'UNQUALIFIED_OR_STALE', 'reason': str(error)})
    return admitted, rejected
