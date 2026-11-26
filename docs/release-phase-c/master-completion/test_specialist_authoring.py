"""Actual manual-authoring bodies and schemas with synthetic storage contracts."""
import ast
import re
import types
import unittest
from copy import deepcopy
from unittest.mock import Mock
import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from pydantic import BaseModel, ValidationError
from fastapi import HTTPException
import test_specialist_draft_preview as support

ROOT=support.ROOT
schema=dict(support.base)
support.load('backend/app/domain/stage1.py',schema,{'Ids','ObjectRef'})
support.load('backend/app/domain/site_workspace.py',schema,{'MessageContext'})
schema.update(BuildingSpec=type('UnavailableBuildingSpec',(BaseModel,),{}),BuildingPatch=type('UnavailableBuildingPatch',(BaseModel,),{}))
support.load('backend/app/domain/assistant_runtime.py',schema,{'Text','ConceptAsset','TranslationPreview','ConceptAlternative','ProposalRequest'})
schema['ConceptAsset'].model_rebuild(_types_namespace=schema)
schema['ProposalRequest'].model_rebuild(_types_namespace=schema)


class AuthoringContracts(unittest.TestCase):
    def setUp(self):
        self.fx=support.PreviewContracts();self.fx.setUp();self.db=self.fx.db
        self.body=schema['SpecialistAuthoringRequest'](client_request_id='manual-key',scenario_id=92001,source_revision_id=93001,site_selection_version_id='synthetic-selection',site_profile_version_id='synthetic-profile',title='Synthetic authored boxes',units='mm',boxes=[{'id':'box-1','role':'BOX','dimensions':[300.,400.,3000.],'center':[5000.,0.,1500.],'heading_deg':0.}])
        self.selection={'id':'synthetic-selection','version':1,'content_hash':'4'*64,'project_id':91001}
        self.profile={'id':'synthetic-profile','profile_id':'profile-head','selection_version_id':'synthetic-selection','content_hash':'7'*64,'project_id':91001}
        self.records=[];self.committed=[];self.existing=None;self.commits=0;self.rollbacks=0
        self.t=sa.Table('design_proposal_versions',sa.MetaData(),sa.Column('id',sa.String),sa.Column('project_id',sa.Integer))
        class Result:
            def __init__(self,value):self.value=value
            def mappings(self):return self
            def first(self):return self.value
        self.db.execute=Mock(side_effect=lambda q:Result(self.existing))
        self.db.commit=Mock(side_effect=self.commit);self.db.rollback=Mock(side_effect=self.rollback)
        self.profiles=types.SimpleNamespace(read=Mock(return_value={'current':True,'version':{'id':'synthetic-profile'}}))
        self.memory=types.SimpleNamespace(list=Mock(return_value=[{'versionId':'global-memory','assetId':None},{'versionId':'other-asset-memory','assetId':'other-asset'}]))
        self.proposals=types.SimpleNamespace(create=Mock(side_effect=self.store),read=Mock(side_effect=lambda *_:deepcopy(self.stored_view)))
        secrets={'re':re,'error':support.error};support.load('backend/app/services/assistant/conversations.py',secrets,{'reject_secrets'})
        self.env=dict(sa=sa,SQLAlchemyError=SQLAlchemyError,deepcopy=deepcopy,ModelRevision=support.Revision,DesignScenario=support.Scenario,Project=support.Project,
            AI3DDesign=schema['AI3DDesign'],MessageContext=schema['MessageContext'],ProposalRequest=schema['ProposalRequest'],owned_row=self.owned,table=lambda _:self.t,
            insert=self.insert,identity=support.pure['identity'],digest=support.digest,error=support.error,lock_project=Mock(),reject_secrets=secrets['reject_secrets'],
            MemoryService=lambda:self.memory,ProposalService=lambda:self.proposals,SiteProfileService=lambda:self.profiles,validate_saved_design=self.fx.validate_saved,
            build_candidate_document=self.fx.env['build_candidate_document'])
        support.load('backend/app/services/assistant/specialist_authoring.py',self.env)
    def commit(self):self.commits+=1;self.committed=deepcopy(self.records)
    def rollback(self):self.rollbacks+=1;self.records=deepcopy(self.committed)
    def owned(self,db,table,project,row):
        if project!=91001: support.error(404,'NOT_FOUND','Unavailable')
        if table=='site_profile_versions' and row==self.profile['id']:return deepcopy(self.profile)
        if table=='site_selection_versions' and row==self.selection['id']:return deepcopy(self.selection)
        support.error(404,'NOT_FOUND','Unavailable')
    def insert(self,db,table,**values):
        if table not in {'project_conversations','conversation_messages'}:raise AssertionError('Unexpected direct storage table')
        self.records.append((table,deepcopy(values)))
    def store(self,db,project,actor,request,*,commit):
        self.assertFalse(commit);self.assertEqual(project,91001);self.assertEqual(actor,94001)
        self.stored_view={'id':support.pure['identity']('proposal-version',project,actor,request.client_request_id),'status':'READY_FOR_REVIEW','current':True,'content':{'context':deepcopy(self.records[-1][1]['context']),'request':request.model_dump(mode='json',by_alias=True)}}
        self.existing={'payload':{'request':{'rationale':request.rationale}}}
        return deepcopy(self.stored_view)
    def validate(self):return self.env['validate_authoring'](self.db,91001,94001,self.body)
    def create(self,review_hash=None):
        reviewed=review_hash or self.validate()['review_hash']
        body=schema['SpecialistAuthoringCreate'](**self.body.model_dump(),review_hash=reviewed)
        return self.env['create_authored_proposal'](self.db,91001,94001,body)
    def assert_error(self,status,call):
        with self.assertRaises(HTTPException) as exc:call()
        self.assertEqual(exc.exception.status_code,status)
    def test_validation_reuses_real_box_generation_and_never_writes(self):
        result=self.validate();self.assertFalse(result['persisted']);self.assertEqual(self.records,[]);self.assertEqual(self.commits,0);self.db.execute.assert_not_called()
        new=result['candidate_document']['components'][-1];self.assertEqual(new['geometry']['size'],[.3,.4,3.]);self.assertEqual(new['transform']['position'],[5.,0.,1.5]);self.assertEqual(new['quantity'],{'included':False})
    def test_metric_unit_equivalence(self):
        reference=self.validate()['candidate_document']['components'][-1]
        for units,scale in [('m',.001),('cm',.1)]:
            raw=self.body.model_dump();raw['units']=units;raw['boxes'][0]['dimensions']=[300*scale,400*scale,3000*scale];raw['boxes'][0]['center']=[5000*scale,0,1500*scale]
            body=schema['SpecialistAuthoringRequest'](**raw)
            candidate=self.env['validate_authoring'](self.db,91001,94001,body)['candidate_document']['components'][-1]
            self.assertEqual(candidate['geometry'],reference['geometry']);self.assertEqual(candidate['transform'],reference['transform'])
    def test_twenty_independent_boxes_and_conceptual_roles(self):
        raw=self.body.model_dump();raw['boxes']=[dict(raw['boxes'][0],id=f'box-{i}',role=['BOX','COLUMN','BEAM'][i%3],center=[5000.+2000*(i%5),-6000.+3000*(i//5),1500.],heading_deg=90.) for i in range(20)]
        self.body=schema['SpecialistAuthoringRequest'](**raw);result=self.validate();self.assertEqual(len(result['added_component_ids']),20)
        for component in result['candidate_document']['components'][1:]:self.assertEqual(component['transform']['rotation_deg'][2],90.);self.assertFalse(component['quantity']['included'])
    def test_invalid_coordinates_and_nonfinite_input(self):
        raw=self.body.model_dump();raw['boxes'][0]['center']=[float('nan'),0.,0.]
        self.assertRaises(ValidationError,schema['SpecialistAuthoringRequest'].model_validate,raw)
        raw['boxes'][0]['center']=[2000001.,0.,0.];self.body=schema['SpecialistAuthoringRequest'](**raw);self.assert_error(422,self.validate)
    def test_creation_uses_existing_writer_and_one_transaction_without_models_or_runs(self):
        original=deepcopy(self.fx.source);result=self.create();self.assertFalse(result['model_persisted']);self.assertEqual(result['proposal']['status'],'READY_FOR_REVIEW');self.assertEqual(self.commits,1)
        self.assertEqual([table for table,_ in self.records],['project_conversations','conversation_messages']);self.assertEqual(self.fx.source,original);self.assertEqual(len(self.db.revisions),1)
        context=self.records[-1][1]['context'];self.assertEqual(context['scenarioId'],'92001');self.assertEqual(context['modelRevisionId'],'93001');self.assertEqual(context['memoryVersionIds'],['global-memory'])
        request=self.proposals.create.call_args.args[3];self.assertEqual(request.assets[0].ai3d_design.input_source,'USER_PROVIDED');self.assertEqual(request.assets[0].ai3d_design.relationships,[])
    def test_duplicate_creation_returns_same_version_without_another_writer_call(self):
        first=self.create();second=self.create();self.assertEqual(first['proposal']['id'],second['proposal']['id']);self.assertTrue(second['deduplicated']);self.proposals.create.assert_called_once();self.assertEqual(len(self.records),2)
    def test_reused_key_with_changed_inputs_is_rejected(self):
        self.create();self.body=self.body.model_copy(update={'title':'Changed title'});self.assert_error(409,self.create);self.proposals.create.assert_called_once()
    def test_review_hash_must_match_current_inputs_before_any_insert(self):
        self.assert_error(409,lambda:self.create('f'*64));self.assertEqual(self.records,[]);self.assertEqual(self.commits,0)
    def test_wrong_project(self):self.assert_error(404,lambda:self.env['validate_authoring'](self.db,999,94001,self.body));self.assertEqual(self.records,[])
    def test_wrong_scenario(self):self.body=self.body.model_copy(update={'scenario_id':999});self.assert_error(404,self.validate)
    def test_stale_revision(self):self.db.revisions.append(types.SimpleNamespace(id=93002,project_id=91001,design_scenario_id=92001,revision_number=2));self.assert_error(409,self.validate)
    def test_stale_profile_no_refresh_started(self):self.profiles.read.return_value={'current':False,'version':{'id':'synthetic-profile'}};self.assert_error(409,self.validate);self.assertEqual(self.records,[])
    def test_mismatched_profile_selection(self):self.profile['selection_version_id']='other';self.assert_error(409,self.validate)
    def test_missing_site_context(self):self.body=self.body.model_copy(update={'site_profile_version_id':'missing'});self.assert_error(404,self.validate)
    def test_wrong_frame_rejected(self):self.fx.summary['origin']['lng']=1;self.assert_error(409,self.validate)
    def test_protected_source_rejected(self):self.fx.source['components'][0]['locked']=True;self.assert_error(422,self.validate)
    def test_invalid_converted_dimensions(self):
        raw=self.body.model_dump();raw['units']='m';raw['boxes'][0]['dimensions']=[600.,1.,1.];self.body=schema['SpecialistAuthoringRequest'](**raw);self.assert_error(422,self.validate)
    def test_schema_requires_explicit_geometry_and_rejects_extra_authority(self):
        raw=self.body.model_dump()
        for update in ({'scenario_id':True},{'boxes':[]},{'boxes':raw['boxes']*21},{'boxes':[dict(raw['boxes'][0],heading_deg=None)]},{'boxes':[dict(raw['boxes'][0],material_strength=30)]},{'boxes':raw['boxes']*2},{'auto_save':True},{'actor_id':1}):
            with self.subTest(update=update):self.assertRaises(ValidationError,schema['SpecialistAuthoringRequest'].model_validate,{**raw,**update})
    def test_writer_failure_rolls_back_source_records(self):
        self.proposals.create.side_effect=RuntimeError('Synthetic writer failure')
        self.assertRaises(RuntimeError,self.create);self.assertEqual(self.records,[]);self.assertEqual(self.rollbacks,1);self.assertEqual(self.commits,0)
    def test_storage_failure_is_fail_closed_without_database_details(self):
        self.db.execute.side_effect=SQLAlchemyError('SYNTHETIC schema unavailable')
        self.assert_error(503,self.create);self.assertEqual(self.commits,0);self.assertEqual(self.records,[])
    def test_changed_saved_evidence_between_review_and_creation(self):
        review=self.validate();self.memory.list.return_value=[{'versionId':'new-global-memory','assetId':None}];self.assert_error(409,lambda:self.create(review['review_hash']));self.assertEqual(self.records,[])
    def test_new_routes_keep_existing_owner_scope(self):
        tree=ast.parse((ROOT/'backend/app/api/routes/site_workspace.py').read_text(encoding='utf-8'))
        for name in ('validate_authored_proposal','create_typed_specialist_proposal'):
            node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name);self.assertIn('Depends(scope)',ast.unparse(node.args))
    def test_proposal_writer_default_commit_compatibility_and_no_model_branch_for_bound_scenario(self):
        tree=ast.parse((ROOT/'backend/app/services/assistant/proposals.py').read_text(encoding='utf-8'));cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ProposalService');fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='create')
        self.assertEqual(fn.args.kwonlyargs[0].arg,'commit');self.assertTrue(fn.args.kw_defaults[0].value);self.assertRegex(ast.unparse(fn),r'else:\n\s+db.flush\(\)');self.assertNotIn('persist_revision',ast.unparse(fn));self.assertNotIn('generate_glb',ast.unparse(fn))
