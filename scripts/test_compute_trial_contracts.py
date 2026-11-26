"""Offline synthetic contract checks only; no app, SQL, Redis, SDK or native calls."""
import runpy,unittest,copy,hashlib,stat,os,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
local=runpy.run_path(str(ROOT/'backend/app/services/private_local.py'))
recovery=runpy.run_path(str(ROOT/'backend/app/services/redis_recovery_gate.py'))
identity=runpy.run_path(str(ROOT/'backend/app/core/compute_identity_contract.py'))
class Files(unittest.TestCase):
 def setUp(self):
  # Explicit fake POSIX flags for mocked I/O only. No Linux runtime claim.
  self.flags=patch.multiple(os,O_NOFOLLOW=1<<28,O_NONBLOCK=1<<27,create=True);self.flags.start();self.addCleanup(self.flags.stop)
 def store(self,authorize=lambda *a:None):return local['PrivateLocal']('/var/lib/struvocivil-private','struvocivil_trial',authorize)
 def test_authorization_precedes_io(self):
  s=self.store(Mock(side_effect=PermissionError('denied')))
  with patch.object(s,'_parent') as p,self.assertRaises(PermissionError):s.write(None,2,1,'projects/1/revision/model.glb',b'synthetic')
  p.assert_not_called()
 def test_key_rejections(self):
  for k in ('projects/2/model','projects/1/../model','projects/1/a%2fb','projects/1/a\\b','projects/1//model'):
   with self.subTest(key=k),self.assertRaises(local['PrivateFileError']):self.store().write(None,1,1,k,b'x')
 def test_payload_bound(self):
  for data in (b'', 'not-bytes', b'x'*(local['MAX_BYTES']+1)):
   with self.assertRaises(local['PrivateFileError']):self.store().write(None,1,1,'projects/1/model',data)
 def test_write_contract(self):
  s=self.store();data=b'SYNTHETIC display only';sha=hashlib.sha256(data).hexdigest()
  with patch.object(s,'_parent',return_value=7),patch.object(os,'open',return_value=11) as op,patch.object(os,'write',side_effect=lambda fd,v:len(v)),patch.object(os,'fsync') as sync,patch.object(os,'close'):
   r=s.write(None,1,1,'projects/1/model',data)
   self.assertEqual(r['generation'],'local-sha256:'+sha);self.assertEqual(r['sha256'],sha)
   self.assertTrue(op.call_args.args[1]&os.O_EXCL);self.assertEqual(sync.call_count,2)
 def test_no_overwrite_or_fallback(self):
  s=self.store()
  with patch.object(s,'_parent',return_value=7),patch.object(os,'open',side_effect=FileExistsError),patch.object(os,'close'),self.assertRaises(local['PrivateFileError']):s.write(None,1,1,'projects/1/model',b'x')
 def read_fixture(self,data,mode=0o600,nlink=1,hash_data=None):
  s=self.store();sha=hashlib.sha256(hash_data or data).hexdigest()
  info=SimpleNamespace(st_mode=stat.S_IFREG|mode,st_nlink=nlink,st_uid=123,st_size=len(data))
  with patch.object(s,'_parent',return_value=7),patch.object(os,'open',return_value=11),patch.object(os,'fstat',return_value=info),patch.object(os,'geteuid',return_value=123,create=True),patch.object(os,'read',side_effect=[data,b'']),patch.object(os,'close'):
   return s.read(None,1,1,'projects/1/model','local-sha256:'+sha,sha)
 def test_read_verified(self):self.assertEqual(self.read_fixture(b'synthetic'),b'synthetic')
 def test_integrity_rejected(self):
  with self.assertRaises(local['PrivateFileError']):self.read_fixture(b'changed',hash_data=b'original')
 def test_hardlinks_and_permissions_rejected(self):
  for args in ({'nlink':2},{'mode':0o644}):
   with self.assertRaises(local['PrivateFileError']):self.read_fixture(b'x',**args)
 def test_wrong_receipt(self):
  with self.assertRaises(local['PrivateFileError']):self.store().read(None,1,1,'projects/1/model','cloud-generation','a'*64)
class Limiter(unittest.TestCase):
 def fixture(self):
  row={'status':'ADMITTED','epoch':'a'*64,'redis_run_id':'b'*40,'not_before':10,'expires_at':100,'unresolved_reservations':0}
  c=Mock();c._single_connection_client=True;c.config_get.return_value={'appendonly':'yes','appendfsync':'always','maxmemory-policy':'noeviction'};c.info.side_effect=lambda kind:{'run_id':'b'*40} if kind=='server' else {'aof_enabled':1,'aof_last_write_status':'ok','aof_last_bgrewrite_status':'ok'};c.execute_command.return_value=[1,0]
  read=Mock(return_value=row);return c,read,recovery['RedisRecoveryGate'](c,read,lambda:20)
 def test_valid(self):self.assertTrue(self.fixture()[2]()['admitted'])
 def test_restart_denied(self):
  c,r,g=self.fixture();r.return_value={**r.return_value,'redis_run_id':'c'*40}
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_pooled_connection_denied(self):
  c,r,g=self.fixture();c._single_connection_client=False
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_outage_denied(self):
  c,r,g=self.fixture();c.info.side_effect=TimeoutError
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_no_aof_ack_denied(self):
  c,r,g=self.fixture();c.execute_command.return_value=[0,0]
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_unknown_sql_and_reservation_denied(self):
  for change in ({'status':'QUARANTINED'},{'unresolved_reservations':1},{'not_before':100}):
   c,r,g=self.fixture();r.return_value={**r.return_value,**change}
   with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_sql_race_denied(self):
  c,r,g=self.fixture();old=r.return_value;r.side_effect=[old,{**old,'epoch':'c'*64}]
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
 def test_expiry_during_redis_ack_denied(self):
  c,r,g=self.fixture();g.clock=Mock(side_effect=[20,100])
  with self.assertRaises(recovery['RecoveryUnavailable']):g()
class Identity(unittest.TestCase):
 def fixture(self):
  a={'project':'struvocivil-918c9','project_number':'811049052914','zone':'asia-south1-a','subject':'1'*21,'instance_id':'1234','instance_name':'struvocivil-stg-api','email':'struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com'}
  aud='https://struvocivil.com/internal/compute-staging/'+'x'*32
  c={'iss':'https://accounts.google.com','aud':aud,'email':a['email'],'email_verified':True,'sub':a['subject'],'iat':10,'exp':100,'google':{'compute_engine':{'project_id':a['project'],'project_number':a['project_number'],'zone':a['zone'],'instance_id':a['instance_id'],'instance_name':a['instance_name']}}}
  return c,a,aud
 def test_valid_verified_claim_contract(self):c,a,aud=self.fixture();self.assertTrue(identity['validate_claims'](c,a,aud,20))
 def test_wrong_account_and_time(self):
  for changes in ({'sub':'2'*21},{'exp':19},{'iat':21},{'email_verified':False},{'aud':'wrong'}):
   c,a,aud=self.fixture();c.update(changes)
   with self.assertRaises(identity['ComputeIdentityRejected']):identity['validate_claims'](c,a,aud,20)
 def test_wrong_instance(self):
  c,a,aud=self.fixture();c['google']['compute_engine']['instance_id']='999'
  with self.assertRaises(identity['ComputeIdentityRejected']):identity['validate_claims'](c,a,aud,20)
class TrialPreparation(unittest.TestCase):
 def packet(self):return json.loads((ROOT/'docs/release-phase-c/budget-pilot/compute-trial-preparation.json').read_text())
 def review(self,p):return runpy.run_path(str(ROOT/'scripts/check_compute_trial_preparation.py'))['review'](p)
 def test_inactive(self):
  r=self.review(self.packet());self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['offline_errors'],[]);self.assertFalse(r['linux_release_built'])
 def test_four_gib_overcommit(self):
  p=self.packet();p['resources']['reservations_mib']['next']=2048;self.assertIn('RESOURCE_OVERCOMMIT',self.review(p)['offline_errors'])
 def test_disk_overcommit(self):
  p=self.packet();p['resources']['reservations_gib']['private_artifacts']=30;self.assertIn('RESOURCE_OVERCOMMIT',self.review(p)['offline_errors'])
 def test_no_activation_or_solver(self):
  p=self.packet();p['safety']['solver']=True;self.assertIn('UNAPPROVED_ACTIVATION',self.review(p)['offline_errors'])
if __name__=='__main__':unittest.main()
