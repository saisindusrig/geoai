"""Synthetic policy tests. Never launches a native process or reads application data."""
import contextvars
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock
import ast,json,hashlib,sys
from types import SimpleNamespace
Policy=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/member_benchmark_policy.py'))['MemberBenchmarkPolicy']
class Boundary(unittest.TestCase):
 def setUp(self):
  self.p=Policy.__new__(Policy);self.p.project=9;self.p.revision=10;self.p.exe=Path('C:/synthetic/OpenSees.exe');self.p.enabled=contextvars.ContextVar('test_permission',default=False)
 def test_disabled_native(self):
  with self.assertRaises(PermissionError):self.p.admit_child((None,['anything'],None,None))
 def test_wrong_executable(self):
  self.p.enabled.set(True)
  with self.assertRaises(PermissionError):self.p.admit_child(('cmd.exe',['cmd.exe'],None,None))
 def test_unreviewed_script(self):
  self.p.enabled.set(True)
  with self.assertRaises(PermissionError):self.p.admit_child((str(self.p.exe),[str(self.p.exe),'arbitrary.tcl'],None,None))
 def test_original_project_never_permitted(self):self.assertFalse(self.p.permits_request('POST','/api/projects/1/engineering/assembly/authorize-run',{'authorize_solver':True}))
 def test_no_solver_get(self):self.assertFalse(self.p.permits_request('GET','/api/projects/9/engineering/assembly/authorize-run',{'authorize_solver':True}))
 def test_no_implicit_authorization(self):self.assertFalse(self.p.permits_request('POST','/api/projects/9/engineering/assembly/authorize-run',{}))
 def test_real_provider_denied(self):self.assertFalse(self.p.permits_request('POST','/api/projects/9/engineering/assembly/proposals',{'provider':'nebius','model_revision_id':10}))
 def test_wrong_revision(self):self.assertFalse(self.p.permits_request('POST','/api/projects/9/engineering/assembly/inputs',{'model_revision_id':11,'units':'SI'}))
 def test_bad_units(self):self.assertFalse(self.p.permits_request('POST','/api/projects/9/engineering/assembly/inputs',{'model_revision_id':10,'units':'kN-mm'}))
 def test_exact_mock_review(self):self.assertTrue(self.p.permits_request('POST','/api/projects/9/engineering/assembly/proposals',{'model_revision_id':10,'provider':'mock'}))
 def test_exact_inputs(self):self.assertTrue(self.p.permits_request('POST','/api/projects/9/engineering/assembly/inputs',{'model_revision_id':10,'units':'SI'}))
 def test_authorize_gate_requires_true(self):
  self.assertFalse(self.p.permits_request('POST','/api/projects/9/engineering/assembly/authorize-run',{'authorize_solver':False}))
  self.assertTrue(self.p.permits_request('POST','/api/projects/9/engineering/assembly/authorize-run',{'authorize_solver':True}))
class SavedReportContract(unittest.TestCase):
 def setUp(self):
  source=Path(__file__).resolve().parents[1]/'backend/app/api/routes/physical_frames.py'
  node=next(n for n in ast.parse(source.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name=='report')
  node.decorator_list=[]
  node.body=[n for n in node.body if not isinstance(n,ast.ImportFrom)]
  for arg in node.args.args:arg.annotation=None
  node.args.defaults=[ast.Constant(None) for _ in node.args.defaults]
  class Denied(Exception):
   def __init__(self,status,detail):self.status_code=status
  self.denied=Denied;self.row=SimpleNamespace(id=5,model_revision_id=10,algorithm_version='synthetic-test',result_json={'model_document_sha256':'a'*64,'scenario_id':6,'value':1.0})
  self.owned=Mock(return_value=self.row);self.output=Mock(return_value={'status':'VERIFIED'})
  digest=lambda x:hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
  repo=Path(__file__).resolve().parents[1];sys.path.insert(0,str(repo/'backend/.venv/Lib/site-packages'))
  helper=runpy.run_path(str(repo/'backend/app/services/design/saved_result_view.py'))['saved_result_report_response']
  from fastapi import HTTPException
  self.denied=HTTPException
  scope=dict(owned=self.owned,out=self.output,RUN='OPENSEES_PHYSICAL_FRAME',common=SimpleNamespace(digest=digest),solver=SimpleNamespace(LIMITS=['No approval']),json=json,HTTPException=HTTPException,saved_result_report_response=helper)
  exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),str(source),'exec'),scope);self.report=scope['report'];self.digest=digest
 def test_authoritative_digest(self):
  r=self.report(6,5,None,1);body=json.loads(r.body);self.assertEqual(body['result_sha256'],self.digest(self.row.result_json));self.assertEqual(r.headers['X-Struvo-Result-Sha256'],body['result_sha256'])
 def test_model_binding_and_no_approval(self):
  r=self.report(6,5,None,1);self.assertEqual(r.headers['X-Struvo-Revision-Id'],'10');self.assertEqual(r.headers['X-Struvo-Document-Sha256'],'a'*64);self.assertEqual(json.loads(r.body)['engineering_approval'],'DISABLED')
 def test_stale_denied(self):
  self.output.return_value={'status':'STALE'}
  with self.assertRaises(self.denied) as caught:self.report(6,5,None,1)
  self.assertEqual(caught.exception.status_code,409)
 def test_ownership_first(self):
  self.owned.side_effect=self.denied(404,'Hidden')
  with self.assertRaises(self.denied):self.report(6,5,None,9)
  self.output.assert_not_called()
 def test_private_no_cache(self):self.assertEqual(self.report(6,5,None,1).headers['Cache-Control'],'private, no-store')
class FormulaPreservation(unittest.TestCase):
 def test_production_solver_unchanged_except_opt_in_child_environment(self):
  repo=Path(__file__).resolve().parents[1];relative='backend/app/services/design/elastic_frame.py'
  before=ast.parse((repo/'.local-development/synthetic_20261027b0000001/member-benchmark/source-before'/relative).read_text(encoding='utf-8'))
  after=ast.parse((repo/relative).read_text(encoding='utf-8'))
  class RemoveEnvironmentOnly(ast.NodeTransformer):
   def visit_Assign(self,node):
    if len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='child_env':return None
    return self.generic_visit(node)
   def visit_If(self,node):
    if isinstance(node.test,ast.Call) and isinstance(node.test.func,ast.Attribute) and node.test.func.attr=='get' and node.test.args and isinstance(node.test.args[0],ast.Constant) and node.test.args[0].value=='STRUVOCIVIL_MEMBER_BENCHMARK':return None
    return self.generic_visit(node)
   def visit_Call(self,node):
    if isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='subprocess' and node.func.attr=='run':node.keywords=[k for k in node.keywords if not(k.arg=='env' and isinstance(k.value,ast.Name) and k.value.id=='child_env')]
    return self.generic_visit(node)
  self.assertEqual(ast.dump(before,include_attributes=False),ast.dump(RemoveEnvironmentOnly().visit(after),include_attributes=False))
if __name__=='__main__':unittest.main()
