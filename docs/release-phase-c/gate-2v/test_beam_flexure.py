import ast
from copy import deepcopy
from decimal import Decimal as D, localcontext
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from pydantic import ValidationError
from app.services.design import beam_flexure as b

ROOT=Path(__file__).resolve().parents[3]

def section(**changes):
    q=dict(units='MM_MPA_KNM',width_mm=300.,thickness_mm=500.,effective_depth_mm=450.,cube_strength_mpa=25,
        steel_yield_mpa=415,steel_modulus_mpa=200000,provided_area_mm2=1000.,moment_knm=100.,
        classification='SYNTHETIC_VERIFICATION',profile='IS456_2000_LIMITED_BEAM_PROVISIONS',
        section_shape='RECTANGULAR_SINGLY_REINFORCED',tension_face='BOTTOM_POSITIVE_BENDING',axial_force_kn=0,torsion_knm=0,
        material_source='Explicit synthetic M25 and Fe415 test materials, not site evidence',
        reinforcement_source='Explicit synthetic tension area 1000 square millimetres',
        effective_depth_source='Explicit synthetic effective depth 450 millimetres',
        factored_demand_source='Independent synthetic factored moment 100 kNm; no solver or code combination',
        load_case='Synthetic factored case A',reviewed_section_assumptions=True)
    return b.Section(**{**q,**changes})

def document():
    return dict(project_id=90001,units='metric',metadata=dict(frame='local_enu_meters'),components=[dict(id='synthetic-beam',category='beam',parent_id=None,geometry=dict(kind='box',size=[4.,.3,.5]),transform=dict(scale=[1.,1.,1.],rotation_deg=[0.,0.,30.],position=[2.,3.,4.]))])

def request(**changes):
    q=dict(model_revision_id=70001,model_document_sha256=b.digest(document()),method_sha256=b.manifest()['sha256'],component_id='synthetic-beam',section=section())
    return b.Review(**{**q,**changes})

class BeamTests(unittest.TestCase):
    def test_decimal_quadratic_and_beam_not_footing_minimum(self):
        r=b.calculate(section())
        with localcontext() as ctx:
            ctx.prec=50
            K=D('.36')*D(25)*D(300);T=D('.87')*D(415)*D(1000)
            x=T/K;moment=T*(D(450)-D('.42')*x)/D(1000000)
            x_req=(D(450)-(D(450)**2-D('1.68')*D(100000000)/K).sqrt())/D('.84')
            area=K*x_req/(D('.87')*D(415))
            minimum=D('.85')*D(300)*D(450)/D(415)
        self.assertAlmostEqual(r['provided_moment_knm'],float(moment),places=10)
        self.assertAlmostEqual(r['required_steel_mm2'],float(area),places=9)
        self.assertAlmostEqual(r['minimum_steel_mm2'],float(minimum),places=10)
        self.assertNotEqual(r['minimum_steel_mm2'],.0012*300*500)
        self.assertEqual(r['maximum_steel_mm2'],6000.)
        self.assertEqual(r['engineering_approval'],'DISABLED')
        self.assertFalse(r['saved'])

    def test_nptel_beam_minimum_maximum_example(self):
        # IIT Kharagpur m4l9: b250, d500, D575, Fe500 -> min212.5, max5750.
        r=b.calculate(section(width_mm=250.,effective_depth_mm=500.,thickness_mm=575.,steel_yield_mpa=500))
        self.assertEqual(r['minimum_steel_mm2'],212.5)
        self.assertEqual(r['maximum_steel_mm2'],5750.)

    def test_zero_small_moment_and_minimum_boundary(self):
        m=.85*300*450/415
        for supplied,status in [(m,'WITHIN_LIMITED_CHECKS'),(m*(1-1e-8),'EXCEEDS_LIMITED_CHECKS')]:
            r=b.calculate(section(moment_knm=0.,provided_area_mm2=supplied))
            self.assertEqual(r['status'],status)
            self.assertEqual(r['required_steel_mm2'],m)
        self.assertGreater(b.calculate(section(moment_knm=1e-9))['flexural_steel_mm2'],0)

    def test_material_grid_and_exact_limiting_demand(self):
        for fck in (20,25,30,35,40):
            for fy,ratio in ((415,.48),(500,.46)):
                with self.subTest(fck=fck,fy=fy):
                    r=b.calculate(section(cube_strength_mpa=fck,steel_yield_mpa=fy))
                    self.assertAlmostEqual(r['limiting_moment_knm'],.36*fck*300*ratio*450*(450-.42*ratio*450)/1e6,places=10)
                    at=b.calculate(section(cube_strength_mpa=fck,steel_yield_mpa=fy,moment_knm=r['limiting_moment_knm']))
                    self.assertNotEqual(at['status'],'REJECTED_UNSUPPORTED_DOMAIN')
                    over=b.calculate(section(cube_strength_mpa=fck,steel_yield_mpa=fy,moment_knm=r['limiting_moment_knm']*(1+1e-8)))
                    self.assertEqual(over['status'],'REJECTED_UNSUPPORTED_DOMAIN')
                    self.assertIsNone(over['required_steel_mm2'])
                    self.assertIsNone(over['provided_moment_knm'])

    def test_over_reinforced_and_above_gross_maximum_no_capacity(self):
        limit=b.calculate(section())['limiting_steel_mm2']
        for area in (limit*(1+1e-8),6000.,6000.0001):
            r=b.calculate(section(provided_area_mm2=area))
            self.assertEqual(r['status'],'REJECTED_UNSUPPORTED_DOMAIN')
            self.assertIsNone(r['provided_moment_knm'])
            self.assertIsNone(r['required_steel_mm2'])
        self.assertEqual(b.calculate(section(provided_area_mm2=6000.0001))['maximum_check'],'ABOVE_MAXIMUM')

    def test_si_force_units_and_inverse_residual(self):
        r=b.calculate(section())
        T=.87*415e6*.001;x=T/(.36*25e6*.3)
        self.assertAlmostEqual(T*(.45-.42*x)/1000,r['provided_moment_knm'],places=10)
        self.assertLess(abs(r['inverse_moment_residual_knm']),1e-10)
        self.assertLess(abs(r['force_residual_n']),1e-7)
        raw=b.shared.is_rectangular_flexure_core(section())
        self.assertNotIn('minimum_mm2',raw['required_steel'])

    def test_invalid_missing_and_unsupported_section(self):
        invalid=[dict(moment_knm=-1.),dict(moment_knm=math.nan),dict(width_mm=math.inf),dict(width_mm=True),dict(moment_knm='100'),dict(effective_depth_mm=500.),dict(thickness_mm=751.),dict(provided_area_mm2=0.),dict(cube_strength_mpa=50),dict(steel_yield_mpa=600),dict(steel_modulus_mpa=180000),dict(units='M_PA_NM'),dict(section_shape='T_BEAM'),dict(tension_face='TOP'),dict(axial_force_kn=1),dict(torsion_knm=1),dict(material_source=' '),dict(reviewed_section_assumptions=False),dict(profile='IS456_CURRENT_FULL_COMPLIANCE')]
        for change in invalid:
            with self.subTest(change=change),self.assertRaises(ValidationError):section(**change)
        values=section().model_dump()
        for key in values:
            with self.subTest(missing=key),self.assertRaises(ValidationError):b.Section(**{k:v for k,v in values.items() if k!=key})

    def test_geometry_revision_method_and_source_binding_nonmutation(self):
        d=document();before=deepcopy(d);q=request();r=b.review(d,q,90001)
        self.assertEqual(d,before)
        self.assertEqual(r['binding']['source_demand']['moment_knm'],100.)
        self.assertEqual(r['binding']['source_demand']['load_case'],'Synthetic factored case A')
        self.assertEqual(r['binding']['method_manifest']['sha256'],q.method_sha256)
        self.assertEqual(r['result_sha256'],b.digest({k:v for k,v in r.items() if k!='result_sha256'}))
        for change in (dict(model_document_sha256='0'*64),dict(method_sha256='0'*64),dict(component_id='unknown'),dict(section=section(width_mm=301.))):
            with self.subTest(change=change),self.assertRaises(ValueError):b.review(d,request(**change),90001)
        with self.assertRaises(ValueError):b.review(d,q,90002)
        changed=b.review(d,request(section=section(moment_knm=90.)),90001)
        self.assertNotEqual(changed['binding']['source_demand']['sha256'],r['binding']['source_demand']['sha256'])

    def test_geometry_rejections(self):
        for kind in ('tilt','scale','parent','category','shape','nonfinite','duplicate','units'):
            d=document();c=d['components'][0]
            if kind=='tilt':c['transform']['rotation_deg'][1]=90
            if kind=='scale':c['transform']['scale'][0]=2
            if kind=='parent':c['parent_id']='nested'
            if kind=='category':c['category']='column'
            if kind=='shape':c['geometry']['kind']='cad_mesh'
            if kind=='nonfinite':c['geometry']['size'][0]=math.nan
            if kind=='duplicate':d['components'].append(deepcopy(c))
            if kind=='units':d['units']='feet'
            with self.subTest(kind=kind),self.assertRaises(ValueError):b.geometry(d,'synthetic-beam')

    def test_exact_optional_saved_result_contract(self):
        for change in (dict(source_result_id=1),dict(source_result_sha256='a'*64),dict(source_load_case='A')):
            with self.assertRaises(ValidationError):request(**change)
        r=dict(case_name='A',elements=[dict(component_id='synthetic-beam',samples=[dict(moment_nm=100000),dict(moment_nm=-50000)])])
        ref=b.saved_reference(r,'synthetic-beam','A')
        self.assertEqual(ref['absolute_sample_peak_knm'],100)
        for cid,case in [('unknown','A'),('synthetic-beam','B')]:
            with self.assertRaises(ValueError):b.saved_reference(r,cid,case)
        with self.assertRaises(ValueError):b.saved_reference({**r,'load_case_results':[r]},'synthetic-beam','A')
        self.assertIn('NOT_FACTORED_DEMAND',ref['use'])


class HTTPError(Exception):
    def __init__(self,status,detail):self.status_code=status;self.detail=detail


class RouteTests(unittest.TestCase):
    def setUp(self):
        # Extract just the two read-only bodies: never import app.api/app.main/DB.
        file=ROOT/'backend/app/api/routes/physical_frames.py'
        tree=ast.parse(file.read_text(encoding='utf-8'))
        selected=[]
        for node in tree.body:
            if isinstance(node,ast.FunctionDef) and node.name in ('beam_flexure_context','validate_beam_flexure'):
                node.decorator_list=[];node.returns=None
                for arg in node.args.args:arg.annotation=None
                node.args.defaults=[]
                selected.append(node)
        self.assertEqual(len(selected),2)
        self.rev=SimpleNamespace(id=70001,document_json=document())
        self.row=SimpleNamespace(id=80001,model_revision_id=70001,algorithm_version='synthetic/reference',result_json=dict(case_name='A',elements=[dict(component_id='synthetic-beam',samples=[dict(moment_nm=90000)])]))
        self.fresh=True
        def context(pid,rid,db,user):
            if pid!=90001 or user!=11:raise HTTPError(404,'Project unavailable')
            if rid!=70001:raise HTTPError(409,'Latest saved revision required')
            return self.rev,None
        def owned(pid,rid,kind,db,user):
            if pid!=90001 or rid!=80001 or user!=11:raise HTTPError(404,'Evidence unavailable')
            return self.row
        self.env=dict(context=context,owned=owned,out=lambda *a:dict(status='VERIFIED' if self.fresh else 'STALE'),common=SimpleNamespace(digest=b.digest),beam_flexure=b,HTTPException=HTTPError,RUN='OPENSEES_PHYSICAL_FRAME',hashlib=__import__('hashlib'),__file__=str(file))
        exec(compile(ast.Module(body=selected,type_ignores=[]),str(file),'exec'),self.env)

    def test_owned_current_context_and_no_writes(self):
        c=self.env['beam_flexure_context'](90001,70001,'synthetic-beam',None,11)
        self.assertEqual(c['geometry']['width_mm'],300.)
        r=self.env['validate_beam_flexure'](90001,request(),None,11)
        self.assertFalse(r['saved']);self.assertIn('adapter_sha256',r['binding'])

    def test_cross_user_cross_project_and_stale_revision(self):
        for pid,user,rid in [(90001,12,70001),(90002,11,70001),(90001,11,70002)]:
            with self.assertRaises(HTTPError):self.env['validate_beam_flexure'](pid,request(model_revision_id=rid),None,user)

    def test_exact_saved_reference_stale_hash_case_and_owner_rejection(self):
        q=request(source_result_id=80001,source_result_sha256=b.digest(self.row.result_json),source_load_case='A')
        r=self.env['validate_beam_flexure'](90001,q,None,11)
        self.assertEqual(r['binding']['saved_reference']['result_id'],80001)
        self.assertEqual(r['inputs']['moment_knm'],100.) # saved90 never silently substitutes
        for change in (dict(source_result_id=80002),dict(source_result_sha256='f'*64),dict(source_load_case='B')):
            with self.assertRaises(HTTPError):self.env['validate_beam_flexure'](90001,b.Review(**{**q.model_dump(),**change}),None,11)
        self.fresh=False
        with self.assertRaises(HTTPError):self.env['validate_beam_flexure'](90001,q,None,11)
