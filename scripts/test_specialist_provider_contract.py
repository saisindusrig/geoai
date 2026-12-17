"""Mocked source-contract checks: no settings/app import, SQL or provider I/O."""
import ast
import asyncio
import copy
import json
import math
import runpy
import sys
import unittest
import uuid
import socket
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
ipc=threading.local()
socketpair=socket.socketpair
def stdlib_self_pipe(*args,**kwargs):
 ipc.active=True
 try:return socketpair(*args,**kwargs)
 finally:ipc.active=False
socket.socketpair=stdlib_self_pipe
def no_runtime_io(event,args):
 if event=='socket.connect' and getattr(ipc,'active',False) and args[1][0] in {'127.0.0.1','::1'}:return
 if event in {'sqlite3.connect','socket.connect','subprocess.Popen'}:
  raise PermissionError('Mock source contract tests forbid databases, outbound connections and child processes')
 if event=='open' and not isinstance(args[0],int):
  p=Path(args[0])
  if p.name.startswith('.env') or p.suffix.lower() in {'.db','.sqlite','.sqlite3','.dwg','.dxf','.ifc'}:
   raise PermissionError('Protected/configuration data is outside this source test')
sys.addaudithook(no_runtime_io)
sys.path.insert(0,str(ROOT/'backend/.venv/Lib/site-packages'))
# Domain models have no app/config/database imports.
domain=runpy.run_path(str(ROOT/'backend/app/domain/specialist_preview.py'))
from fastapi import HTTPException
source=ast.parse((ROOT/'backend/app/services/assistant/specialist_suggestions.py').read_text())
nodes=[n for n in source.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) or isinstance(n,ast.Assign)]
MODEL='gemini-2.5-flash'
raw={'client_request_id':'synthetic-request','scenario_id':2,'source_revision_id':3,
     'site_selection_version_id':'selection','site_profile_version_id':'profile','title':'Synthetic boxes','units':'mm',
     'boxes':[{'id':'column','role':'BOX','dimensions':[350,450,3000],'center':[5000,0,1500],'heading_deg':20}]}


def environment():
 settings=SimpleNamespace(SPECIALIST_AI_ENABLED=True,AI_PROVIDER='gemini',ASSISTANT_INFERENCE_APPROVED=True,
   ASSISTANT_BUDGET_USD=.01,ASSISTANT_DAILY_REQUESTS=1,ASSISTANT_DAILY_TOKENS=30000)
 config=SimpleNamespace(api_key='SYNTHETIC NOT A CREDENTIAL',base_url='https://generativelanguage.googleapis.com/v1beta')
 store=SimpleNamespace(reserve=Mock(return_value=None),settle=Mock(),finish=Mock())
 answer={'title':'Reviewed conceptual column','boxes':copy.deepcopy(raw['boxes'])};answer['boxes'][0]['role']='COLUMN'
 async def stream(*_):
  yield {'type':'completion','returned_model':MODEL,'message':{'content':json.dumps(answer)},'usage':{'prompt_tokens':100,'completion_tokens':100}}
 provider=SimpleNamespace(reservation=Mock(return_value={'tokens':30000,'reserved_usd':.005}),stream=stream,_model_matches=lambda req,ret:req==ret)
 scope=dict(asyncio=asyncio,json=json,math=math,uuid=uuid,HTTPException=HTTPException,settings=settings,
   DEFAULT_BASE_URL='https://generativelanguage.googleapis.com/v1beta',
   SpecialistAuthoringRequest=domain['SpecialistAuthoringRequest'],resolve=lambda **_:config,
   site_provider=provider,site_store=store,reject_secrets=Mock(),validate_authoring=Mock(return_value={'persisted':False}))
 exec(compile(ast.Module(body=nodes,type_ignores=[]),'<specialist provider source>','exec'),scope)
 return scope,settings,store,provider,answer


class Contract(unittest.IsolatedAsyncioTestCase):
 async def test_valid_reuses_validation_before_and_after_provider(self):
  s,_,store,provider,_=environment();body=domain['SpecialistSuggestionRequest'](request=raw,instruction='Review conceptual role only')
  result=await s['suggest'](object(),1,7,body)
  self.assertFalse(result['persisted']);self.assertEqual(result['request']['boxes'][0]['dimensions'],[350,450,3000])
  self.assertEqual(result['request']['boxes'][0]['role'],'COLUMN');self.assertEqual(s['validate_authoring'].call_count,2)
  store.reserve.assert_called_once();store.settle.assert_called_once();store.finish.assert_called_once()
  self.assertEqual(store.finish.call_args.args[-1]['status'],'SUCCEEDED')

 async def test_disabled_no_reservation_or_provider(self):
  s,settings,store,provider,_=environment();settings.SPECIALIST_AI_ENABLED=False
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,503);store.reserve.assert_not_called();provider.reservation.assert_not_called()

 async def test_stale_or_unauthorized_preflight_has_no_cost(self):
  s,_,store,provider,_=environment();s['validate_authoring'].side_effect=HTTPException(404,'Unavailable')
  with self.assertRaises(HTTPException):await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  store.reserve.assert_not_called();provider.reservation.assert_not_called()

 async def test_stale_after_inference_retains_accounting(self):
  s,_,store,_,_=environment();s['validate_authoring'].side_effect=[{},HTTPException(409,'Stale')]
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,409);store.settle.assert_called_once();self.assertEqual(store.finish.call_args.args[-1]['status'],'FAILED')

 async def test_timeout_no_retry_unknown_usage_retained(self):
  s,_,store,provider,_=environment();count=[]
  async def stream(*_):
   count.append(1);raise TimeoutError('PRIVATE diagnostic must not reach caller');yield
  provider.stream=stream
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,504);self.assertNotIn('PRIVATE',str(exc.exception.detail));self.assertEqual(len(count),1)
  self.assertIsNone(store.settle.call_args.args[3]);self.assertNotIn('not_sent',store.settle.call_args.kwargs)

 async def test_wrong_model_or_tools_fail_closed(self):
  for completion in [{'returned_model':'other','message':{'content':'{}'}},{'returned_model':MODEL,'message':{'content':'{}','tool_calls':[{}]}}]:
   s,_,store,provider,_=environment()
   async def stream(*_):yield {'type':'completion',**completion}
   provider.stream=stream
   with self.assertRaises(HTTPException):await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
   self.assertTrue(store.finish.call_args.args[-1]['accounting_blocked'])

 async def test_transport_identity_error_blocks_further_accounting(self):
  s,_,store,provider,_=environment()
  class IdentityError(ValueError):code='MODEL_MISMATCH'
  async def stream(*_):raise IdentityError('private provider text');yield
  provider.stream=stream
  with self.assertRaises(HTTPException):await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertTrue(store.finish.call_args.args[-1]['accounting_blocked'])

 async def test_budget_denial_prevents_transport(self):
  s,_,store,provider,_=environment();store.reserve.side_effect=HTTPException(429,'Budget');provider.stream=Mock()
  with self.assertRaises(HTTPException):await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  provider.stream.assert_not_called()

 async def test_malformed_provider_output_settles_failure_without_fallback(self):
  s,_,store,provider,_=environment();calls=[]
  async def stream(*_):
   calls.append(1)
   yield {'type':'completion','returned_model':MODEL,'message':{'content':'{"title":"invented","boxes":[],"load_kn":100}'}}
  provider.stream=stream
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,502);self.assertEqual(calls,[1]);store.settle.assert_called_once()
  self.assertNotIn('result',store.finish.call_args.args[-1])

 async def test_rate_limit_is_explicit_and_never_retried(self):
  s,_,store,provider,_=environment();calls=[]
  class Limited(ValueError):code='PROVIDER_RATE_LIMITED'
  async def stream(*_):calls.append(1);raise Limited('private');yield
  provider.stream=stream
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,429);self.assertEqual(calls,[1]);store.settle.assert_called_once()

 async def test_duplicate_failure_never_sends_again(self):
  s,_,store,provider,_=environment();store.reserve.return_value={'status':'FAILED'};provider.stream=Mock()
  with self.assertRaises(HTTPException) as exc:await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(exc.exception.status_code,409);provider.stream.assert_not_called()

 async def test_success_replay_revalidates_current_source(self):
  s,_,store,provider,_=environment();body=domain['SpecialistSuggestionRequest'](request=raw,instruction='Review')
  store.reserve.return_value={'status':'SUCCEEDED','result':{'request':raw,'persisted':False}};provider.stream=Mock()
  self.assertFalse((await s['suggest'](None,1,7,body))['persisted']);self.assertEqual(s['validate_authoring'].call_count,2);provider.stream.assert_not_called()

 async def test_cancel_settles_without_success(self):
  s,_,store,provider,_=environment()
  async def stream(*_):raise asyncio.CancelledError();yield
  provider.stream=stream
  with self.assertRaises(asyncio.CancelledError):await s['suggest'](None,1,7,domain['SpecialistSuggestionRequest'](request=raw,instruction='Review'))
  self.assertEqual(store.finish.call_args.args[-1]['status'],'CANCELED');store.settle.assert_called_once()

 def test_schema_rejects_hallucination_and_geometry_changes(self):
  s,_,_,_,answer=environment();base=domain['SpecialistAuthoringRequest'](**raw)
  variants=['not JSON','{"title":"x","title":"y","boxes":[]}',json.dumps({**answer,'load_kn':10}),json.dumps({**answer,'boxes':[]})]
  for key,value in [('dimensions',[400,450,3000]),('center',[0,0,0]),('heading_deg',40),('id','different'),('role','LOAD'),('dimensions',[-1,2,3])]:
   altered=copy.deepcopy(answer);altered['boxes'][0][key]=value;variants.append(json.dumps(altered))
  for text in variants:
   with self.subTest(text=text),self.assertRaises(ValueError):s['checked_output'](text,base)

 def test_missing_fields_and_nonfinite_inputs_rejected(self):
  for update in [{'boxes':[]},{'units':'feet'},{'boxes':[{**raw['boxes'][0],'center':[float('nan'),0,0]}]},{'scenario_id':0}]:
   with self.subTest(update=update),self.assertRaises(ValueError):domain['SpecialistAuthoringRequest'](**{**raw,**update})

 def test_configuration_requires_all_gates(self):
  for key,value in [('AI_PROVIDER','ollama'),('ASSISTANT_INFERENCE_APPROVED',False),('ASSISTANT_BUDGET_USD',0),('ASSISTANT_DAILY_REQUESTS',0),('ASSISTANT_DAILY_TOKENS',0)]:
   s,settings,_,_,_=environment();setattr(settings,key,value);self.assertFalse(s['availability']()['available'])

 def test_route_ownership_dependency_and_no_business_persistence(self):
  tree=ast.parse((ROOT/'backend/app/api/routes/site_workspace.py').read_text())
  route=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='suggest_specialist')
  self.assertTrue(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='Depends' and n.args[0].id=='scope' for n in ast.walk(route)))
  for n in ast.walk(source):
   if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute):self.assertNotIn(n.func.attr,{'commit','add','execute','build','save'})

if __name__=='__main__':unittest.main()
