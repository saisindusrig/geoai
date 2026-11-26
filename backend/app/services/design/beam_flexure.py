"""Limited IS rectangular beam-section review. No solver, persistence or approval."""
import hashlib
import json
import math
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from app.services.design.frame_loads import Strict
from app.services.design import foundation_system as shared, rc_flexure, frame_loads, beam_demand

METHOD = 'IS456_2000_RECTANGULAR_BEAM_FLEXURE_LIMITED_V1'
MINIMUM_REFERENCE = 'https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m6l16.pdf'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def manifest():
    files = {m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
             for m in (shared, rc_flexure, frame_loads, beam_demand)}
    files[__name__] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return dict(method=METHOD, files=files, sha256=digest(files))


class Section(shared.ISFlexureSection):
    classification: Literal['SYNTHETIC_VERIFICATION', 'ENGINEER_DECLARED_UNVERIFIED']
    profile: Literal['IS456_2000_LIMITED_BEAM_PROVISIONS']
    section_shape: Literal['RECTANGULAR_SINGLY_REINFORCED']
    tension_face: Literal['BOTTOM_POSITIVE_BENDING']
    axial_force_kn: Literal[0]
    torsion_knm: Literal[0]
    material_source: str = Field(min_length=20, max_length=1500)
    reinforcement_source: str = Field(min_length=20, max_length=1500)
    effective_depth_source: str = Field(min_length=20, max_length=1500)
    factored_demand_source: str = Field(min_length=20, max_length=1500)
    load_case: str = Field(min_length=1, max_length=120)
    reviewed_section_assumptions: Literal[True]

    @model_validator(mode='after')
    def bounded_beam(self):
        if self.thickness_mm > 750:
            raise ValueError('Beam review limited to D<=750 mm; deeper-member side-face/detailing provisions unqualified')
        return self


class Review(Strict):
    model_revision_id: int = Field(gt=0, strict=True)
    model_document_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    method_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    component_id: str = Field(min_length=1, max_length=200)
    section: Section
    source_result_id: int | None = Field(default=None, gt=0, strict=True)
    source_result_sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    source_load_case: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode='after')
    def exact_optional_reference(self):
        if any(v is not None for v in (self.source_result_id, self.source_result_sha256, self.source_load_case)) and not all(v is not None for v in (self.source_result_id, self.source_result_sha256, self.source_load_case)):
            raise ValueError('Saved reference requires exact result ID, digest and load case together')
        return self


def geometry(document, component_id):
    if document.get('units') != 'metric' or document.get('metadata', {}).get('frame') != 'local_enu_meters':
        raise ValueError('Saved metric local ENU geometry required')
    matches = [c for c in document.get('components', []) if c.get('id') == component_id]
    if len(matches) != 1:
        raise ValueError('Exactly one saved beam identity required')
    c = matches[0]
    if c.get('category') != 'beam' or c.get('geometry', {}).get('kind') != 'box' or c.get('parent_id') is not None:
        raise ValueError('Only an independent rectangular box beam is supported')
    t = c.get('transform', {})
    vectors = [c['geometry'].get('size'), t.get('scale'), t.get('rotation_deg'), t.get('position')]
    if any(not isinstance(v, list) or len(v) != 3 or any(type(x) not in (float, int) or not math.isfinite(x) for x in v) for v in vectors):
        raise ValueError('Finite saved dimensions and transforms required')
    size, scale, rotation, _ = vectors
    if any(x <= 0 for x in size) or any(abs(x-1) > 1e-9 for x in scale) or any(abs(x) > 1e-9 for x in rotation[:2]):
        raise ValueError('Only horizontal unscaled local-X beams; tilted or rolled sections unsupported')
    return dict(component_id=component_id, component_sha256=digest(c), length_m=size[0], width_mm=size[1]*1000, thickness_mm=size[2]*1000,
                interpretation='Local X length, Y width, Z depth; bottom tension under positive bending; no support span inferred')


def saved_reference(result, component_id, case_name, document):
    # A saved frame result is a reference, never silently promoted to factored action.
    return beam_demand.reference(result,component_id,case_name,document)


def calculate(q: Section):
    # Reuse ONLY section equilibrium and inverse; no footing minimum enters this path.
    raw = shared.is_rectangular_flexure_core(q)
    e = raw['flexure_evidence']
    minimum = .85*q.width_mm*q.effective_depth_mm/q.steel_yield_mpa
    maximum = .04*q.width_mm*q.thickness_mm
    min_ok = q.provided_area_mm2 >= minimum
    max_ok = q.provided_area_mm2 <= maximum
    rejected = (e['provided_domain'] != 'SUPPORTED' or e['demand_domain'] != 'SUPPORTED' or not max_ok)
    required = None if rejected else max(raw['required_steel']['flexural_mm2'], minimum)
    if required is not None and required > min(maximum, e['limiting_area_mm2']):
        rejected = True
        required = None
    provided = None if rejected else raw['flexure']['resistance']
    within = not rejected and min_ok and q.provided_area_mm2 >= required and q.moment_knm <= provided
    return dict(method=METHOD, status='REJECTED_UNSUPPORTED_DOMAIN' if rejected else 'WITHIN_LIMITED_CHECKS' if within else 'EXCEEDS_LIMITED_CHECKS',
                inputs=q.model_dump(), minimum_steel_mm2=minimum, maximum_steel_mm2=maximum,
                minimum_check='WITHIN' if min_ok else 'BELOW_MINIMUM', maximum_check='WITHIN' if max_ok else 'ABOVE_MAXIMUM',
                provided_steel_mm2=q.provided_area_mm2, required_steel_mm2=required,
                flexural_steel_mm2=None if rejected else raw['required_steel']['flexural_mm2'],
                provided_moment_knm=provided, limiting_moment_knm=e['limiting_moment_knm'],
                limiting_steel_mm2=e['limiting_area_mm2'], trial_neutral_axis_mm=e['neutral_axis_mm'], neutral_axis_limit_mm=e['neutral_axis_limit_mm'],
                inverse_moment_residual_knm=None if rejected else raw['required_steel']['moment_residual_knm'],
                force_residual_n=None if rejected else e['force_residual_n'],
                clauses=dict(flexure='IS456:2000 38.1 / Annex G; rounded Fe415 .48 / Fe500 .46 limits', minimum='26.5.1.1(a): 0.85 b d / fy', maximum='26.5.1.1(b): 0.04 b D; D is total depth'),
                standards_status='HISTORICAL_2000_PROVISIONS_CORROBORATED; COMPLETE_AMENDMENT_AND_SUPERSESSION_PACK_UNQUALIFIED',
                references=[MINIMUM_REFERENCE, 'https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m3l5.pdf', 'https://fire.py.gov.in/sites/default/files/nbc-2016-volume-1.pdf'],
                assumptions=['Pure positive bending, bottom tension, rectangular singly reinforced section; no axial force/torsion', 'Factored action, effective depth, steel area and materials are explicit source declarations, not authenticated evidence', 'Rounded published neutral-axis limits with Es=200000 MPa; no extrapolation'],
                limitations=['Flexural section validation only, not complete beam adequacy or current IS compliance', 'Shear, deflection, cracking, anchorage, bar fit/spacing, ductile/seismic detailing, stability and whole-member design unqualified', 'No automatic reinforcement selection, Apply, Save or engineering approval'],
                demand_provenance=dict(status='MANUAL_DECLARED_UNVERIFIED',factored_status='DECLARED_FACTORED_NOT_VERIFIED',verified_saved_design_demand=False,source='EXPLICIT_TYPED_VALUE',load_case=q.load_case,moment_knm=q.moment_knm,units='kN m',supported_direction='DECLARED_POSITIVE_BOTTOM_TENSION_ONLY',combination_qualification='BLOCKED_NO_QUALIFIED_PROFILE',warning='WITHIN_LIMITED_CHECKS describes arithmetic on supplied inputs, never verified saved demand'),
                engineering_approval='DISABLED', saved=False)


def review(document, q: Review, project_id, reference=None):
    current = manifest()
    if document.get('project_id') != project_id or digest(document) != q.model_document_sha256 or current['sha256'] != q.method_sha256:
        raise ValueError('Project/document/method identity changed; reload the current saved revision')
    if q.source_result_id is not None and (not reference or reference.get('result_id')!=q.source_result_id or reference.get('result_sha256')!=q.source_result_sha256 or reference.get('case_name')!=q.source_load_case):
        raise ValueError('Requested saved source reference must be resolved exactly by the owned backend boundary')
    g = geometry(document, q.component_id)
    if not math.isclose(g['width_mm'], q.section.width_mm, abs_tol=1e-7, rel_tol=0) or not math.isclose(g['thickness_mm'], q.section.thickness_mm, abs_tol=1e-7, rel_tol=0):
        raise ValueError('Declared beam b/D must match saved box Y/Z dimensions in metres')
    result = calculate(q.section)
    result['binding'] = dict(project_id=project_id, model_revision_id=q.model_revision_id, model_document_sha256=q.model_document_sha256,
                             component=g, method_manifest=current, section_input_sha256=digest(q.section.model_dump()),
                             source_demand=dict(kind='EXPLICIT_DECLARED_FACTORED_ACTION_NOT_AUTO_DERIVED', load_case=q.section.load_case, source=q.section.factored_demand_source,
                                                moment_knm=q.section.moment_knm, sha256=digest(dict(load_case=q.section.load_case, source=q.section.factored_demand_source, moment_knm=q.section.moment_knm))),
                             saved_reference=reference)
    result['result_sha256'] = digest(result)
    return result
