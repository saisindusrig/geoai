"""Pure offline policy regression: no app import, SQL, HTTP or original data."""
import ast
import copy
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
REPO=Path(__file__).resolve().parents[1]
policy=runpy.run_path(str(REPO/'backend/app/core/startup_security.py'))
root=REPO/'.local-development/synthetic_2026102700010001'
values=dict(ENVIRONMENT='development',LOCAL_SYNTHETIC_DATA_ROOT=str(root),
 DATABASE_URL='sqlite:///'+(root/'application.sqlite').as_posix(),LOCAL_STORAGE_DIR=str(root/'private-files'),
 ASSISTANT_HISTORY_DB=str(root/'assistant.sqlite'),AUTH_REQUIRE_JWT=True,FIREBASE_AUTH_ENABLED=False,
 USE_ARQ_WORKER=False,GEOAI_OFFLINE_PLATFORM_DEMO=False,ASSISTANT_INFERENCE_APPROVED=False,
 ENGINEERING_AI_BUDGET_APPROVED=False,APP_SECRET='synthetic-unit-test-secret-'*3,model_fields_set=set())
class Policy(unittest.TestCase):
 def test_local_route_scope(self):
  import re
  source=ast.parse((REPO/'scripts/serve_synthetic_local.py').read_text(encoding='utf-8'))
  fn=next(n for n in source.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='synthetic_scope')
  fn.decorator_list=[]
  scope={'re':re,'JSONResponse':lambda body,status_code:status_code}
  exec(compile(ast.Module(body=[fn],type_ignores=[]),'<local route scope>','exec'),scope)
  async def allowed(_request):return 200
  for path,method,expected in [('/api/projects/3/site-profiles','POST',200),('/api/projects/3/site-profiles/profile-id/refresh','POST',200),('/api/projects/3/site-profiles/profile-id/delete','POST',403),('/api/projects/3/engineering/placements/10','PUT',200),('/api/projects/3/engineering/frames','POST',403),('/api/projects/3/proposals/versions/id/build','POST',403),('/api/assistant/turn','POST',403),('/api/projects/3/specialist-proposals/validate','POST',200)]:
   with self.subTest(path=path):
    coroutine=scope['synthetic_scope'](SimpleNamespace(url=SimpleNamespace(path=path),method=method),allowed)
    with self.assertRaises(StopIteration) as done:coroutine.send(None)
    self.assertEqual(done.exception.value,expected)
 def test_large_report_value_rows(self):
  source=ast.parse((REPO/'backend/app/services/exports/pdf_report.py').read_text(encoding='utf-8'))
  fn=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='_bounded_rows')
  scope={};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<bounded rows>','exec'),scope)
  value='SYNTHETIC <metadata> α & '+('x'*9000)
  rows=scope['_bounded_rows']([('metadata',value),('empty','')])
  self.assertEqual(''.join(v for k,v in rows if k.startswith('metadata')),value)
  self.assertTrue(all(len(v)<=512 for k,v in rows))
  self.assertEqual(rows[-1],('empty',''))
 def test_browser_candidate_numbers(self):
  normalize=runpy.run_path(str(REPO/'backend/app/domain/model_frame.py'))['browser_json_numbers']
  value={'size':[.3,.45,3.0],'position':[6.0,0.0,1.5],'metadata':{'count':1.0,'enabled':True}}
  result=normalize(value)
  self.assertEqual(result,value)
  self.assertIs(type(result['size'][2]),int)
  self.assertIs(type(result['metadata']['enabled']),bool)
  self.assertIs(type(value['size'][2]),float)
  import json
  self.assertNotIn('3.0',json.dumps(result))
  self.assertEqual(result['size'][:2],[.3,.45])
 def test_numeric_frame_representation(self):
  same=runpy.run_path(str(REPO/'backend/app/domain/model_frame.py'))['same_model_frame']
  frame=dict(lng=0,lat=0,elevation_m=0,heading_deg=0)
  self.assertTrue(same(frame,{k:float(v) for k,v in frame.items()}))
  for key,value in [('lng',1e-12),('lat',False),('elevation_m',None),('heading_deg',float('nan')),('heading_deg',float('inf')),('lng','0')]:
   with self.subTest(key=key,value=value):self.assertFalse(same(frame,{**frame,key:value}))
  self.assertFalse(same(frame,{**frame,'extra':0}))
  self.assertFalse(same(frame,{'lng':0}))
  self.assertFalse(same(None,frame))
 def test_assumption_presentations(self):
  fn=runpy.run_path(str(REPO/'backend/app/domain/scenario_assumptions.py'))['summary_assumptions']
  self.assertEqual(fn(['a','b']),['a','b'])
  self.assertEqual(fn({'limitations':['concept only']}),['concept only'])
  self.assertEqual(fn({'source':'synthetic','ignored':{}}),['source: synthetic'])
  self.assertEqual(fn(None),[])
 def test_valid(self):policy['enforce_startup'](SimpleNamespace(**values))
 def test_rejects_unsafe_selectors(self):
  for key,value in [('DATABASE_URL','sqlite:///:memory:'),('AUTH_REQUIRE_JWT',False),('FIREBASE_AUTH_ENABLED',True),('ENVIRONMENT','staging'),('ASSISTANT_INFERENCE_APPROVED',True),('APP_SECRET','dev-secret-change-me'),('LOCAL_STORAGE_DIR',str(root.parent/'other-store')),('GEMINI_API_KEY','synthetic-not-a-real-key')]:
   with self.subTest(key=key):
    changed=copy.deepcopy(values);changed[key]=value
    with self.assertRaises(policy['StartupSecurityError']):policy['enforce_startup'](SimpleNamespace(**changed))
 def test_source_syntax(self):
  for name in ['backend/app/core/config.py','backend/app/core/startup_security.py','backend/app/db/session.py','backend/app/db/init_db.py','backend/app/api/routes/design_generate.py','scripts/serve_synthetic_local.py','backend/app/domain/model_frame.py','backend/app/services/assistant/draft_preview.py','backend/app/services/assistant/specialist_authoring.py','backend/app/services/exports/pdf_report.py']:
   ast.parse((REPO/name).read_text(encoding='utf-8'),filename=name)
if __name__=='__main__':unittest.main()
