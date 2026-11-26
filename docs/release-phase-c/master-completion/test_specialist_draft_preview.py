"""Actual source bodies/pure geometry; synthetic read-only rows, no ORM engine."""
import ast
import hashlib
import json
import math
import re
from uuid import uuid4
import types
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Literal, Any
from unittest.mock import Mock
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic.alias_generators import to_camel
from fastapi import Depends, HTTPException
from shapely import affinity
from shapely.geometry import Polygon, LineString, Point, shape, box as rectangle

ROOT=Path(__file__).resolve().parents[3]


def load(path,env,names=None):
    tree=ast.parse((ROOT/path).read_text(encoding='utf-8'))
    tree.body=[n for n in tree.body if not isinstance(n,(ast.Import,ast.ImportFrom)) and (names is None or getattr(n,'name',None) in names or isinstance(n,(ast.Assign,ast.AnnAssign)) and any(getattr(t,'id',None) in names for t in (n.targets if isinstance(n,ast.Assign) else [n.target])))]
    env.setdefault('__name__','synthetic_contract')
    exec(compile(tree,str(path),'exec'),env)
    return env


base=dict(Annotated=Annotated,Literal=Literal,Any=Any,BaseModel=BaseModel,ConfigDict=ConfigDict,Field=Field,to_camel=to_camel,model_validator=model_validator,ValidationError=ValidationError)
load('backend/app/domain/stage1.py',base,{'Contract','Id','Digest','Finite','Ref'})
load('backend/app/domain/building_specialist.py',base,{'PreviewAssumption'})
load('backend/app/domain/ai3d.py',base)
load('backend/app/domain/specialist_preview.py',base)
pure=dict(base,deepcopy=deepcopy,math=math,re=re,uuid4=uuid4,prod=math.prod,cos=math.cos,sin=math.sin,radians=math.radians,isfinite=math.isfinite,hashlib=hashlib,affinity=affinity,Polygon=Polygon,LineString=LineString,Point=Point,rectangle=rectangle,shape=shape)
load('backend/app/services/design/geometry_utils.py',pure,{'box'})
load('backend/app/services/assistant/ai3d_geometry.py',pure)
pure['asset_definition']=lambda _:{'family':'CUSTOM'}  # Catalogue metadata only; not a geometry substitute.
load('backend/app/services/assistant/ai3d_validation.py',pure,{'AI3DDesignValidator'})
load('backend/app/services/design/editable_model.py',pure)
layout=dict(Any=Any,hypot=math.hypot,isfinite=math.isfinite)
load('backend/app/services/design/structural_layout.py',layout)
pure['AdapterMetadata']=lambda *a,**k:None
pure['identity']=lambda *parts:':'.join(map(str,parts))
load('backend/app/services/assistant/ai3d_executor.py',pure,{'Generic3DExecutor','candidate_components'})


def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def error(status,code,message):raise HTTPException(status,{'code':code,'message':message})

class Col:
    def desc(self):return self
class Revision:revision_number=Col()
class Project:pass
class Scenario:pass

class ReadOnlyDB:
    def __init__(self,project,scenario,revision):self.project=project;self.scenario=scenario;self.revisions=[revision];self.no_autoflush=nullcontext();self.writes=[]
    def get(self,model,key):
        rows={Project:[self.project],Scenario:[self.scenario],Revision:self.revisions}.get(model,[])
        return next((r for r in rows if r.id==key),None)
    def query(self,model):
        if model is not Revision:raise AssertionError('Unexpected query')
        class Query:
            def __init__(self,items):self.items=items
            def filter_by(self,**values):return Query([r for r in self.items if all(getattr(r,k)==v for k,v in values.items())])
            def order_by(self,*_):self.items=sorted(self.items,key=lambda r:r.revision_number,reverse=True);return self
            def first(self):return self.items[0] if self.items else None
        return Query(self.revisions)
    def __getattr__(self,name):
        if name in {'add','flush','commit','rollback','execute','delete','begin'}:
            def denied(*a,**k):self.writes.append(name);raise AssertionError('Writes/SQL execution forbidden in synthetic preview')
            return denied
        raise AttributeError(name)


class PreviewContracts(unittest.TestCase):
    def setUp(self):
        self.project=types.SimpleNamespace(id=91001,project_type='building',origin_lng=None,origin_lat=None,center_lng=0,center_lat=0,offset_h_m=0)
        self.scenario=types.SimpleNamespace(id=92001,project_id=91001,input_parameters_json={})
        self.source=pure['geometry_spec_to_document'](self.project,self.scenario,{'objects':[{'kind':'box','name':'Synthetic existing','layer':'column','center':[0,0,1.5],'size':[.3,.4,3]}]})
        self.revision=types.SimpleNamespace(id=93001,project_id=91001,design_scenario_id=92001,revision_number=1,document_json=self.source)
        self.db=ReadOnlyDB(self.project,self.scenario,self.revision)
        self.request=base['SpecialistPreviewRequest'](scenario_id=92001,source_revision_id=93001,proposal_hash='1'*64,dependency_hash='2'*64,validation_hash='3'*64)
        self.view={'id':'synthetic-proposal','current':True,'status':'READY_FOR_REVIEW','contentHash':'1'*64,'dependencyHash':'2'*64,'validationHash':'3'*64,'validation':{'status':'PASSED'},'alternatives':[],
            'content':{'context':{'modelRevisionId':'93001','scenarioId':'92001','editorDirty':False},'contract':{'sourceModelRevisionId':'93001','sourceScenarioId':'92001','assetSpecificationVersionIds':['synthetic-spec'],'assumptionVersionIds':[]}}}
        self.spec={'designId':'synthetic-design','sourceModelRevisionId':'93001','siteSelection':{'id':'synthetic-selection','version':1,'contentHash':'4'*64},'systems':[{'id':'system','assetType':'AI3D_DESIGN','semanticType':'BUILDING','role':'CONCEPT'}],
            'objects':[{'objectId':'column','systemId':'system','semanticType':'COLUMN','role':'COLUMN','parameters':{'primitiveType':'BOX','center':[5,0,1.5],'size':[.3,.4,3]}}],'inputSource':'USER_PROVIDED'}
        self.row={'id':'synthetic-spec','asset_id':'synthetic-asset','version':1,'content_hash':'5'*64,'payload':{'assetType':'AI3D_DESIGN','ai3dDesign':self.spec,'provenance':{'sourceModelRevisionId':'93001'}}}
        self.summary={'selectionReference':self.spec['siteSelection'],'sourceModelRevisionId':'93001','selectionKind':'AREA','localGeometry':{'type':'Polygon','coordinates':[[[-20,-20],[20,-20],[20,20],[-20,20],[-20,-20]]]},'origin':deepcopy(self.source['origin'])}
        self.service=types.SimpleNamespace(read=Mock(side_effect=lambda *_:deepcopy(self.view)),assert_build_current=Mock(side_effect=self.approved))
        self.env=dict(ModelRevision=Revision,Project=Project,DesignScenario=Scenario,deepcopy=deepcopy,AI3DDesign=base['AI3DDesign'],owned_row=self.owned,error=error,digest=digest,ProposalService=lambda:self.service,
            validate_saved_design=self.validate_saved,candidate_components=pure['candidate_components'],validate_document=pure['validate_document'],validate_layout=layout['validate_layout'])
        load('backend/app/services/assistant/draft_preview.py',self.env)
    def owned(self,db,table,project,row):
        if project!=91001 or row!='synthetic-spec':error(404,'NOT_FOUND','Referenced resource not found')
        return self.row
    def approved(self,*args):
        if self.view['status']!='APPROVED':error(409,'APPROVAL_REQUIRED','Exact approval required')
        return self.view
    def validate_saved(self,db,project,context,spec):
        result=pure['AI3DDesignValidator']().validate(spec,self.summary)
        if result['issues']:error(422,'INVALID_AI3D_DESIGN','Synthetic geometry invalid')
        return deepcopy(self.summary),result
    def preview(self,request=None,project=91001):return self.env['preview_candidate'](self.db,project,'synthetic-proposal',request or self.request)
    def assert_error(self,code,call):
        with self.assertRaises(HTTPException) as caught:call()
        self.assertEqual(caught.exception.status_code,code);self.assertEqual(self.db.writes,[])
    def test_actual_generator_candidate_is_nonpersisting_and_deterministic(self):
        original=deepcopy(self.source);a=self.preview();b=self.preview()
        self.assertEqual(a,b);self.assertEqual(self.source,original);self.assertEqual(self.db.writes,[]);self.assertFalse(a['persisted']);self.assertEqual(a['candidate_hash'],digest(a['candidate_document']))
        added=a['candidate_document']['components'][-1];self.assertEqual(added['geometry']['size'],[.3,.4,3.0]);self.assertEqual(added['transform']['position'],[5.0,0,1.5]);self.assertFalse(added['quantity']['included']);self.assertNotIn('approvalId',added['metadata']);self.assertEqual(added['metadata']['engineeringStatus'],'UNVALIDATED')
    def test_exact_approval_required_only_at_apply_save(self):
        self.preview();self.service.assert_build_current.assert_not_called();self.assert_error(409,lambda:self.preview(self.request.model_copy(update={'require_approved':True})))
        self.view['status']='APPROVED';self.preview(self.request.model_copy(update={'require_approved':True}));self.assertEqual(self.db.writes,[])
    def test_cross_project_rejection(self):self.assert_error(404,lambda:self.preview(project=999))
    def test_cross_scenario_rejection(self):self.scenario.project_id=999;self.assert_error(404,self.preview)
    def test_revision_absent(self):self.db.revisions=[];self.assert_error(404,self.preview)
    def test_stale_revision(self):self.db.revisions.append(types.SimpleNamespace(id=93002,revision_number=2,project_id=91001,design_scenario_id=92001));self.assert_error(409,self.preview)
    def test_wrong_revision_context(self):self.view['content']['context']['modelRevisionId']='other';self.assert_error(409,self.preview)
    def test_conflicting_hashes(self):self.assert_error(409,lambda:self.preview(self.request.model_copy(update={'proposal_hash':'f'*64})))
    def test_rejected_proposal(self):self.view['status']='REJECTED';self.assert_error(409,self.preview)
    def test_invalid_proposal(self):self.view['validation']['status']='FAILED';self.assert_error(409,self.preview)
    def test_unsupported_specialist(self):self.row['payload']['assetType']='OFFICE_BUILDING';self.assert_error(422,self.preview)
    def test_unsupported_primitive(self):self.spec['objects'][0]['parameters']={'primitiveType':'POINT','position':[0,0,0]};self.assert_error(422,self.preview)
    def test_invalid_dimensions(self):self.spec['objects'][0]['parameters']['size']=[0,.4,3];self.assert_error(422,self.preview)
    def test_protected_model(self):self.source['components'][0]['metadata']={'cad_source':'synthetic'};self.assert_error(422,self.preview)
    def test_frame_mismatch(self):self.summary['origin']['lng']=1;self.assert_error(409,self.preview)
    def test_id_collision(self):self.source['components'][0]['id']='synthetic-design:column';self.assert_error(422,self.preview)
    def test_existing_layout_screening_failure(self):self.source['structural_layout']['rule_preset']['max_dimension_m']=1;self.assert_error(422,self.preview)
    def test_race_after_generation(self):
        original=self.env['candidate_components']
        def race(*a,**kw):
            result=original(*a,**kw);self.view['current']=False;return result
        self.env['candidate_components']=race;self.assert_error(409,self.preview)
    def test_verified_save_reuses_preview_and_does_not_write(self):
        candidate=self.preview();self.view['status']='APPROVED';binding=base['SpecialistSaveBinding'](**candidate['binding'])
        result=self.env['verify_candidate_save'](self.db,91001,92001,binding,candidate['candidate_document'],93001)
        self.assertEqual(result['candidate_id'],candidate['candidate_id']);self.assertEqual(self.db.writes,[])
    def test_forged_save_document(self):
        candidate=self.preview();self.view['status']='APPROVED';binding=base['SpecialistSaveBinding'](**candidate['binding']);other=deepcopy(candidate['candidate_document']);other['components'][0]['name']='Tampered'
        self.assert_error(409,lambda:self.env['verify_candidate_save'](self.db,91001,92001,binding,other,93001))
    def test_save_binding_cannot_disable_approval(self):
        candidate=self.preview();binding=base['SpecialistSaveBinding'](**{**candidate['binding'],'require_approved':False})
        self.assert_error(409,lambda:self.env['verify_candidate_save'](self.db,91001,92001,binding,candidate['candidate_document'],93001))
    def test_request_rejects_extra_fields_boolean_ids_and_bad_hash(self):
        raw=self.request.model_dump()
        for change in ({'source_revision_id':True},{'scenario_id':0},{'proposal_hash':'bad'},{'allow_write':True}):
            with self.subTest(change=change):self.assertRaises(ValidationError,base['SpecialistPreviewRequest'].model_validate,{**raw,**change})
    def test_scope_owner_gate_before_preview_route(self):
        env={'Session':object,'Depends':lambda *_:None,'get_db':lambda:None,'get_current_user_id':lambda:None,'get_owned_project':Mock(side_effect=HTTPException(404,'Not found'))}
        load('backend/app/api/routes/site_workspace.py',env,{'scope'})
        with self.assertRaises(HTTPException):env['scope'](999,self.db,94001)
        env['get_owned_project'].assert_called_once_with(999,self.db,94001)
    def test_preview_route_uses_same_owned_scope(self):
        tree=ast.parse((ROOT/'backend/app/api/routes/site_workspace.py').read_text(encoding='utf-8'));node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='draft_preview')
        self.assertIn('Depends(scope)',ast.unparse(node.args));self.assertIn('preview_candidate(access[0], project_id, version_id, body)',ast.unparse(node))
    def test_save_verification_precedes_model_and_file_writes(self):
        tree=ast.parse((ROOT/'backend/app/api/routes/model_revisions.py').read_text(encoding='utf-8'));node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='persist_revision');code=ast.unparse(node)
        self.assertLess(code.index('verify_candidate_save('),code.index('db.add(revision)'));self.assertLess(code.index('verify_candidate_save('),code.index('generate_glb('));self.assertIn('verified_specialist',code)
    def test_legacy_generator_metadata_and_approval_still_available(self):
        spec=base['AI3DDesign'].model_validate(self.spec);objects=pure['candidate_components'](self.project,self.scenario,spec,self.summary,self.row,'synthetic-proposal')
        self.assertEqual(objects[0]['metadata']['approvalId'],'synthetic-proposal:approval');self.assertFalse(objects[0]['quantity']['included'])
    def test_legacy_build_route_remains_unchanged(self):
        tree=ast.parse((ROOT/'backend/app/api/routes/site_workspace.py').read_text(encoding='utf-8'));node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='build_proposal');self.assertIn('ProposalService().build(access[0], project_id, version_id)',ast.unparse(node))
    def test_ordinary_save_schema_remains_compatible(self):
        env=dict(BaseModel=BaseModel,Field=Field,Any=Any,SpecialistSaveBinding=base['SpecialistSaveBinding'])
        load('backend/app/api/routes/model_revisions.py',env,{'RevisionCreate'})
        payload=env['RevisionCreate'](base_revision_id=93001,document=deepcopy(self.source),source='manual_edit')
        self.assertIsNone(payload.specialist_preview);self.assertEqual(payload.document,self.source)
    def test_alternatives_and_regeneration_stay_unsupported(self):
        self.view['alternatives']=[{'id':'synthetic-alt'}];self.assert_error(422,self.preview)
        self.view['alternatives']=[];self.view['content']['contract']['parentVersionId']='prior';self.assert_error(422,self.preview)
    def test_bound_save_schema_and_lineage_are_server_verified(self):
        env=dict(BaseModel=BaseModel,Field=Field,Any=Any,SpecialistSaveBinding=base['SpecialistSaveBinding'])
        load('backend/app/api/routes/model_revisions.py',env,{'RevisionCreate'})
        candidate=self.preview();payload=env['RevisionCreate'](base_revision_id=93001,document=candidate['candidate_document'],source='ai_edit',specialist_preview=candidate['binding'])
        self.assertEqual(payload.specialist_preview.candidate_id,candidate['candidate_id'])
        tree=ast.parse((ROOT/'backend/app/api/routes/model_revisions.py').read_text(encoding='utf-8'));code=ast.unparse(next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='persist_revision'))
        self.assertIn("verified_specialist['candidate_document']['components']",code);self.assertNotIn("payload.document['components']:\n            meta=",code)
    def test_actual_persist_body_rejects_forged_candidate_before_writes(self):
        candidate=self.preview();self.view['status']='APPROVED'
        payload=types.SimpleNamespace(base_revision_id=93001,document=deepcopy(candidate['candidate_document']),specialist_preview=base['SpecialistSaveBinding'](**candidate['binding']))
        payload.document['components'][0]['name']='Unapproved substitution'
        tree=ast.parse((ROOT/'backend/app/api/routes/model_revisions.py').read_text(encoding='utf-8'));node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='persist_revision')
        class NoImports(ast.NodeTransformer):
            def visit_Import(self,node):return None
            def visit_ImportFrom(self,node):return None
        node=NoImports().visit(node)
        env={'lock_project':Mock(),'get_owned_project':Mock(return_value=self.project),'_scenario':Mock(return_value=self.scenario),'_latest':Mock(return_value=self.revision),
            'verify_candidate_save':self.env['verify_candidate_save'],'HTTPException':HTTPException,'validate_document':Mock(side_effect=AssertionError('Validation should not be reached')),'generate_glb':Mock(),'save_file':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'actual_persist_revision','exec'),env)
        self.assert_error(409,lambda:env['persist_revision'](91001,92001,payload,self.db,types.SimpleNamespace(id=94001)))
        env['validate_document'].assert_not_called();env['generate_glb'].assert_not_called();env['save_file'].assert_not_called()
    def test_legacy_cylinder_still_generates_but_new_preview_rejects_it(self):
        self.spec['objects'][0]['parameters']={'primitiveType':'CYLINDER','start':[5,0,0],'end':[5,0,3],'radiusM':.2}
        spec=base['AI3DDesign'].model_validate(self.spec);objects=pure['candidate_components'](self.project,self.scenario,spec,self.summary,self.row,'synthetic-proposal')
        self.assertEqual(objects[0]['geometry'],{'kind':'cylinder','start':[5.,0.,0.],'end':[5.,0.,3.],'radius_m':.2});self.assert_error(422,self.preview)
