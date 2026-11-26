"""Actual route bodies and PDF service, synthetic rows; no app startup or DB."""
import ast
import types
import unittest
from pathlib import Path
from datetime import datetime, timezone
from copy import deepcopy
from typing import Annotated, Literal
from unittest.mock import Mock
from fastapi import Depends, HTTPException, Query, Request, Response

ROOT=Path(__file__).resolve().parents[3]

def service():
    tree=ast.parse((ROOT/'backend/app/services/exports/pdf_report.py').read_text(encoding='utf-8'))
    tree.body=[node for node in tree.body if not(isinstance(node,ast.ImportFrom) and node.module=='app.core.disclaimer')]
    env={'__file__':str(ROOT/'backend/app/services/exports/pdf_report.py'),'DISCLAIMER':'SYNTHETIC TEST: NOT FOR ENGINEERING USE'}
    exec(compile(tree,'actual_pdf_service','exec'),env)
    return types.SimpleNamespace(**env)

class Field:
    def __init__(self,name):self.name=name
    def __eq__(self,value):return (self.name,value)

def model(*fields):return type('SyntheticModel',(),{f:Field(f) for f in fields})
Scenario=model('id','project_id')
Revision=model('id','project_id','design_scenario_id')

class QueryRows:
    def __init__(self,rows):self.rows=rows
    def filter(self,*filters):
        return QueryRows([r for r in self.rows if all(getattr(r,key)==value for key,value in filters)])
    def first(self):return self.rows[0] if self.rows else None

class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.pdf=service()
    def setUp(self):
        self.document=dict(schema_version=1,project_id=91001,scenario_id=92001,units='metric',project_type='building',
                           origin=dict(lng=0,lat=0,elevation_m=0,heading_deg=0),generator_parameters={'synthetic':True},metadata={'source':'SYNTHETIC_DISPLAY_ONLY'},components=[])
        self.revision=types.SimpleNamespace(id=93001,project_id=91001,design_scenario_id=92001,revision_number=1,
                                           created_at=datetime(2026,10,26,tzinfo=timezone.utc),source='manual_edit',document_json=self.document)
        self.scenario=types.SimpleNamespace(id=92001,project_id=91001,design_output_json={'calculated':{'NOT_REVISION_BOUND':True}},assumptions_json=['MUTABLE'])
        self.project=types.SimpleNamespace(id=91001,name='SYNTHETIC',project_type='building',units='metric',location_name=None,center_lat=0,center_lng=0,status='draft')
        self.rows={Revision:[self.revision],Scenario:[self.scenario]}
        self.db=types.SimpleNamespace(query=lambda m:QueryRows(self.rows[m]))
        self.owned=Mock(return_value=self.project);self.account=Mock();self.latest=Mock(return_value=self.scenario)
        self.builder=Mock(return_value=b'%PDF-SYNTHETIC')
        self.env=dict(Annotated=Annotated,Literal=Literal,Query=Query,Depends=Depends,Session=object,User=object,Request=Request,Response=Response,HTTPException=HTTPException,
                      get_db=lambda:None,get_current_user=lambda:None,get_owned_project=self.owned,_enforce_export=self.account,
                      DesignScenario=Scenario,ModelRevision=Revision,revision_report_snapshot=self.pdf.revision_report_snapshot,build_revision_pdf=self.builder,
                      _latest_scenario=self.latest,_latest_analysis=Mock(return_value=None),latest_estimate=Mock(return_value=None),validate_project=Mock(return_value={}),
                      deepcopy=deepcopy,SimpleNamespace=types.SimpleNamespace,build_pdf=Mock(return_value=b'%PDF-LATEST'))
        tree=ast.parse((ROOT/'backend/app/api/routes/exports.py').read_text(encoding='utf-8'))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='export_pdf');node.decorator_list=[]
        node.body=[n for n in node.body if not isinstance(n,ast.ImportFrom)]
        exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_export_pdf_body','exec'),self.env)
    def call(self,**kw):return self.env['export_pdf'](91001,None,db=self.db,user=types.SimpleNamespace(id=94001),**kw)
    def exact(self,**kw):return self.call(mode='exact_revision',scenario_id=kw.get('scenario_id',92001),revision_id=kw.get('revision_id',93001))
    def test_exact_identity_headers_and_filename(self):
        response=self.exact();self.assertEqual(response.headers['x-struvo-revision-id'],'93001');self.assertIn('scenario_92001_revision_93001',response.headers['content-disposition'])
        self.assertEqual(response.headers['cache-control'],'private, no-store');self.assertEqual(self.builder.call_args.args[0]['document'],self.document)
    def test_exact_never_reads_latest_analysis_or_estimate(self):
        self.exact();self.latest.assert_not_called();self.env['_latest_analysis'].assert_not_called();self.env['latest_estimate'].assert_not_called();self.env['validate_project'].assert_not_called()
    def test_owner_authorization_is_first(self):
        self.owned.side_effect=HTTPException(404,'Project not found')
        with self.assertRaises(HTTPException):self.exact()
        self.builder.assert_not_called();self.account.assert_not_called()
    def test_wrong_scenario(self):
        with self.assertRaises(HTTPException) as e:self.exact(scenario_id=92002)
        self.assertEqual(e.exception.status_code,404);self.account.assert_not_called()
    def test_wrong_revision(self):
        with self.assertRaises(HTTPException) as e:self.exact(revision_id=93002)
        self.assertEqual(e.exception.detail,'Requested report source is unavailable.');self.latest.assert_not_called()
    def test_other_project_revision(self):
        self.revision.project_id=91002
        with self.assertRaises(HTTPException) as e:self.exact()
        self.assertEqual(e.exception.status_code,404)
    def test_other_scenario_revision(self):
        self.revision.design_scenario_id=92002
        with self.assertRaises(HTTPException):self.exact()
        self.builder.assert_not_called()
    def test_deleted_revision(self):
        self.rows[Revision]=[]
        with self.assertRaises(HTTPException):self.exact()
        self.account.assert_not_called()
    def test_missing_exact_identifiers(self):
        with self.assertRaises(HTTPException) as e:self.call(mode='exact_revision')
        self.assertEqual(e.exception.status_code,422)
    def test_latest_rejects_ignored_identifiers(self):
        with self.assertRaises(HTTPException) as e:self.call(revision_id=93001)
        self.assertEqual(e.exception.status_code,422)
    def test_invalid_mode(self):
        with self.assertRaises(HTTPException):self.call(mode='unknown')
    def test_latest_backward_compatible_but_explicitly_unbound(self):
        response=self.call();self.assertEqual(response.headers['x-struvo-report-mode'],'latest_saved')
        self.assertEqual(self.env['build_pdf'].call_args.kwargs['report_context']['model_revision_id'],'not bound')
    def test_unsupported_document_is_conflict_not_fallback(self):
        self.document['units']='feet'
        with self.assertRaises(HTTPException) as e:self.exact()
        self.assertEqual(e.exception.status_code,409);self.latest.assert_not_called();self.account.assert_not_called()
    def test_mismatched_document_is_conflict(self):
        self.document['scenario_id']=92002
        with self.assertRaises(HTTPException):self.exact()
    def test_snapshot_is_detached_during_concurrent_updates(self):
        snap=self.pdf.revision_report_snapshot(91001,92001,self.revision)
        self.document['generator_parameters']['synthetic']=False;self.revision.id=99999
        self.assertEqual(snap['revision_id'],93001);self.assertTrue(snap['document']['generator_parameters']['synthetic'])
    def test_added_new_revision_does_not_change_selected_snapshot(self):
        other=deepcopy(self.revision);other.id=93002;self.rows[Revision].insert(0,other)
        self.exact();self.assertEqual(self.builder.call_args.args[0]['revision_id'],93001)
    def test_digest_consistency_and_tamper_rejection(self):
        snap=self.pdf.revision_report_snapshot(91001,92001,self.revision);self.assertEqual(len(snap['document_sha256']),64)
        snap['document']['units']='feet'
        with self.assertRaisesRegex(ValueError,'DIGEST'):self.pdf.build_revision_pdf(snap)
    def test_nan_rejected(self):
        self.document['generator_parameters']['invalid']=float('nan')
        with self.assertRaises(ValueError):self.pdf.revision_report_snapshot(91001,92001,self.revision)
    def test_real_in_memory_pdf_generation_no_assets_or_latest_results(self):
        snap=self.pdf.revision_report_snapshot(91001,92001,self.revision)
        data=self.pdf.build_revision_pdf(snap);self.assertTrue(data.startswith(b'%PDF-'));self.assertGreater(len(data),1000)
    def test_untrusted_strings_are_text_not_pdf_markup(self):
        self.document['components']=[dict(id='synthetic',name='<img src="file:///DO_NOT_OPEN"/>',geometry={'kind':'box','size':[1,1,1]},transform={'position':[0,0,0]})]
        data=self.pdf.build_revision_pdf(self.pdf.revision_report_snapshot(91001,92001,self.revision));self.assertTrue(data.startswith(b'%PDF-'))
    def test_invalid_id_schema_is_positive(self):
        from pydantic import TypeAdapter, ValidationError
        adapter=TypeAdapter(self.env['export_pdf'].__annotations__['revision_id'])
        for value in [0,-1,'bad',2147483648]:
            with self.assertRaises(ValidationError):adapter.validate_python(value)
    def test_usage_denial_prevents_generation(self):
        self.account.side_effect=HTTPException(429,'Limit')
        with self.assertRaises(HTTPException):self.exact()
        self.builder.assert_not_called()
    def test_pdf_context_cannot_be_relabelled_to_another_project(self):
        snap=self.pdf.revision_report_snapshot(91001,92001,self.revision);snap['project_id']=91002
        with self.assertRaisesRegex(ValueError,'IDENTITY'):self.pdf.build_revision_pdf(snap)
    def test_malformed_component_record_rejected_before_accounting(self):
        self.document['components']=[None]
        with self.assertRaises(HTTPException) as e:self.exact()
        self.assertEqual(e.exception.status_code,409);self.account.assert_not_called()
    def test_exact_builder_does_not_publish_mutable_calculations_or_notes(self):
        captured=[]
        class Capture:
            def __init__(self,*args,**kw):pass
            def build(self,story):captured.extend(story)
        from unittest.mock import patch
        fn=self.pdf.build_revision_pdf
        with patch.dict(fn.__globals__,{'SimpleDocTemplate':Capture}):fn(self.pdf.revision_report_snapshot(91001,92001,self.revision))
        text=' '.join(str(getattr(item,'text','')) for item in captured)
        self.assertIn('excluded',text);self.assertNotIn('NOT_REVISION_BOUND',text);self.assertNotIn('MUTABLE',text)
    def test_latest_inputs_are_detached_before_rendering(self):
        self.call();captured=self.env['build_pdf'].call_args.args[2]
        self.scenario.design_output_json['calculated']['NEWER_MUTATION']=True
        self.assertNotIn('NEWER_MUTATION',captured.design_output_json['calculated'])
