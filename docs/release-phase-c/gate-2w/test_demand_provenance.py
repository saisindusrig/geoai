"""Pure synthetic records, never original saved data or a structural solve."""
import ast
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
from app.services.design import beam_demand as p, beam_flexure as b
from test_beam_flexure import section,document,request,HTTPError

ROOT=Path(__file__).resolve().parents[3]
def doc():
    d=document();d['components'][0]['transform']['rotation_deg']=[0,0,0];return d

def source(combo=False):
    inputs=dict(units='N-mm',load_cases=[dict(name='D',source='Synthetic dead action declaration only',horizontal_n=0.,vertical_nodal_loads=[],beam_uniform_n_per_m=-1000.,self_weight=None),dict(name='L',source='Synthetic imposed action declaration only',horizontal_n=0.,vertical_nodal_loads=[],beam_uniform_n_per_m=-500.,self_weight=None)],combination=None)
    graph=dict(coordinate_mapping=p.COORDINATES,members=[dict(component_id='column-left',node_ids=[1,2]),dict(component_id='synthetic-beam',axis='East',size_m=[4.,.3,.5],node_ids=[2,3]),dict(component_id='column-right',node_ids=[4,3])])
    def applied_case(name,load):
        return dict(name=name,source=inputs['load_cases'][0 if name=='D' else 1]['source'],units=p.LOAD_UNITS,scope='Selected members only; no automatic slab distribution',nodal_loads_si={2:[0.,0.,0.],3:[0.,0.,0.]},uniform_global_by_component_n_per_m={'column-left':[0.,0.],'synthetic-beam':[0.,load],'column-right':[0.,0.]},self_weight_evidence=[])
    def case(name,moments):
        return dict(case_name=name,case_kind='INDEPENDENT_LINEAR_LOAD_CASE',applied_loads=applied_case(name,-1000. if name=='D' else -500.),physical_to_analytical_graph=deepcopy(graph),elements=[dict(component_id='synthetic-beam',samples=[dict(position_m=[float(i*2),3.],moment_nm=m,axial_n=0.) for i,m in enumerate(moments)])])
    cases=[case('D',[-40000.,80000.,-20000.]),case('L',[-10000.,20000.,-5000.])]
    r=deepcopy(cases[0])
    if combo:
        factors=[dict(case_name='D',factor=1.2),dict(case_name='L',factor=1.3)] # arbitrary synthetic, NOT IS factors
        inputs['combination']=dict(name='UserCombo',source='Explicit arbitrary synthetic superposition, not code qualified',factors=factors)
        r=deepcopy(cases[0]);r.update(case_name='UserCombo',case_kind='LINEAR_SUPERPOSITION_VERIFIED_AGAINST_COMBINED_SOLVE',superposition_verification=dict(passed=True,factors=factors))
        r['applied_loads']={**applied_case('D',-1850.),'name':'UserCombo','source':inputs['combination']['source'],'factors':factors}
        for i,s in enumerate(r['elements'][0]['samples']):s['moment_nm']=1.2*cases[0]['elements'][0]['samples'][i]['moment_nm']+1.3*cases[1]['elements'][0]['samples'][i]['moment_nm']
    r.update(status='VERIFIED',verified=True,inputs=inputs,inputs_sha256=b.digest(inputs),model_document_sha256=b.digest(doc()),model_revision_id=70001,load_case_results=cases)
    return r

class DemandTests(unittest.TestCase):
    def test_signed_conversion_nm_input_does_not_reconvert_canonical_output(self):
        r=source();before=deepcopy(r);ref=p.reference(r,'synthetic-beam','D',doc())
        self.assertEqual(ref['signed_min_knm'],-40.)
        self.assertEqual(ref['signed_max_knm'],80.)
        self.assertEqual(Decimal(str(ref['samples'][1]['moment_knm'])),Decimal('80000')/Decimal(1000))
        self.assertEqual(ref['units']['solver_input'],'N-mm')
        self.assertFalse(ref['verified_saved_design_demand']);self.assertIsNone(ref['design_moment_knm'])
        self.assertEqual(ref['status'],'REFERENCE_ONLY');self.assertEqual(r,before)

    def test_primary_case_duplicate_allowed_only_if_consistent(self):
        r=source();p.reference(r,'synthetic-beam','D',doc())
        r['load_case_results'][0]['elements'][0]['samples'][1]['moment_nm']=1
        with self.assertRaises(ValueError):p.reference(r,'synthetic-beam','D',doc())

    def test_arbitrary_combination_is_reference_not_approved_factors(self):
        ref=p.reference(source(True),'synthetic-beam','UserCombo',doc())
        self.assertEqual(ref['signed_max_knm'],122.)
        self.assertEqual(ref['signed_min_knm'],-61.)
        self.assertEqual(ref['load_identity']['factors'][0]['factor'],1.2)
        self.assertIn('BLOCKED',ref['combination_qualification'])
        self.assertIsNone(ref['design_moment_knm'])

    def test_no_name_or_claim_promotes_factored_status(self):
        r=source();r['action_basis']='FACTORED_VERIFIED';r['load_case_results'][0]['action_basis']='FACTORED_VERIFIED'
        ref=p.reference(r,'synthetic-beam','D',doc())
        self.assertIn('UNQUALIFIED',ref['action_basis'])
        manual=b.calculate(section())
        self.assertEqual(manual['demand_provenance']['status'],'MANUAL_DECLARED_UNVERIFIED')
        self.assertFalse(manual['demand_provenance']['verified_saved_design_demand'])

    def test_missing_legacy_source_metadata_rejected(self):
        for key in ('inputs','inputs_sha256','model_document_sha256','status','verified','case_name','applied_loads','physical_to_analytical_graph'):
            r=source();r.pop(key,None)
            if key in ('case_name','applied_loads','physical_to_analytical_graph'):r['load_case_results']=[]
            with self.subTest(key=key),self.assertRaises(ValueError):p.reference(r,'synthetic-beam','D',doc())

    def test_wrong_units_coordinates_axes_and_positions_rejected(self):
        for kind in ('units','coordinates','axis','direction','position','force','rotation','size','revision'):
            r=source();r['load_case_results']=[];d=doc()
            if kind=='units':r['applied_loads']['units']='kN and mm'
            if kind=='coordinates':r['physical_to_analytical_graph']['coordinate_mapping']='unknown'
            if kind=='axis':r['physical_to_analytical_graph']['members'][1]['axis']='North'
            if kind=='direction':r['elements'][0]['samples'].reverse()
            if kind=='position':r['elements'][0]['samples'][1]['position_m'][1]=4
            if kind=='force':r['elements'][0]['samples'][0]['moment_nm']=float('nan')
            if kind=='rotation':d['components'][0]['transform']['rotation_deg'][2]=30;r['model_document_sha256']=b.digest(d)
            if kind=='size':r['physical_to_analytical_graph']['members'][1]['size_m']=[5,.3,.5]
            if kind=='revision':r['load_case_results']=[deepcopy(r)];r['load_case_results'][0]['model_revision_id']=123
            with self.subTest(kind=kind),self.assertRaises(ValueError):p.reference(r,'synthetic-beam','D',d)

    def test_combination_conflicts_rejected(self):
        for kind in ('factor','source','passed','case','duplicate','input_digest','applied_vector'):
            r=source(True)
            if kind=='factor':r['applied_loads']['factors']=[]
            if kind=='source':r['applied_loads']['source']='Conflicting source'
            if kind=='passed':r['superposition_verification']['passed']=False
            if kind=='case':r['inputs']['combination']['factors'][0]['case_name']='missing';r['inputs_sha256']=b.digest(r['inputs'])
            if kind=='duplicate':r['inputs']['load_cases'].append(deepcopy(r['inputs']['load_cases'][0]));r['inputs_sha256']=b.digest(r['inputs'])
            if kind=='input_digest':r['inputs_sha256']='0'*64
            if kind=='applied_vector':r['applied_loads']['uniform_global_by_component_n_per_m']['synthetic-beam'][1]=-1234.
            with self.subTest(kind=kind),self.assertRaises(ValueError):p.reference(r,'synthetic-beam','UserCombo',doc())

    def test_missing_exact_case_component_or_partial_reference_rejected(self):
        for component,case in [('missing','D'),('synthetic-beam','missing')]:
            with self.assertRaises(ValueError):p.reference(source(),component,case,doc())
        with self.assertRaises(Exception):request(source_result_id=1)

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.r=source();self.current=True
        tree=ast.parse((ROOT/'backend/app/api/routes/physical_frames.py').read_text(encoding='utf-8'))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='validate_beam_flexure')
        node.decorator_list=[];node.args.defaults=[];node.returns=None
        for a in node.args.args:a.annotation=None
        def context(pid,rid,db,user):
            if (pid,rid,user)!=(90001,70001,11):raise HTTPError(409,'Owned current revision required')
            return SimpleNamespace(id=70001,document_json=doc()),None
        def owned(pid,rid,kind,db,user):
            if rid!=80001:raise HTTPError(404,'Exact source required')
            return SimpleNamespace(id=80001,model_revision_id=70001,algorithm_version='synthetic/format-only',result_json=self.r)
        self.env=dict(context=context,owned=owned,out=lambda *a:dict(status='VERIFIED' if self.current else 'STALE'),common=SimpleNamespace(digest=b.digest),beam_flexure=b,HTTPException=HTTPError,RUN='OPENSEES_PHYSICAL_FRAME',hashlib=__import__('hashlib'),__file__=str(ROOT/'backend/app/api/routes/physical_frames.py'))
        exec(compile(ast.Module(body=[node],type_ignores=[]),'isolated-route','exec'),self.env)
    def q(self,**kw):
        return request(model_document_sha256=b.digest(doc()),source_result_id=80001,source_result_sha256=b.digest(self.r),source_load_case='D',**kw)
    def call(self,q=None,pid=90001,user=11):return self.env['validate_beam_flexure'](pid,q or self.q(),None,user)
    def test_binding_and_manual_value_never_replaced_by_reference(self):
        r=self.call();ref=r['binding']['saved_reference']
        self.assertEqual(ref['result_id'],80001);self.assertEqual(ref['absolute_sample_peak_knm'],80)
        self.assertEqual(r['inputs']['moment_knm'],100.)
        self.assertFalse(r['demand_provenance']['verified_saved_design_demand'])
        self.assertEqual(ref['freshness'],'CURRENT_AT_REQUEST')
    def test_user_project_revision_digest_and_freshness_rejection(self):
        for pid,user in [(90002,11),(90001,12)]:
            with self.assertRaises(HTTPError):self.call(pid=pid,user=user)
        for change in (dict(model_revision_id=123),dict(source_result_sha256='0'*64),dict(source_result_id=99)):
            with self.assertRaises(HTTPError):self.call(b.Review(**{**self.q().model_dump(),**change}))
        self.current=False
        with self.assertRaises(HTTPError):self.call()
    def test_unqualified_metadata_is_not_silently_ignored(self):
        self.r['applied_loads']['units']='bad'
        with self.assertRaises(HTTPError):self.call()
