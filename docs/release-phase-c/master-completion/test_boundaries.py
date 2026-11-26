"""Execute existing boundary code with explicit synthetic dependencies only."""
import ast
import sys
import time
import types
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from fastapi import HTTPException

ROOT=Path(__file__).resolve().parents[3]

def source_module(name, relative, dependencies):
    # Keep all implementation bodies; replace only app.core/app.db imports with
    # explicit fixture dependencies. Never import settings/session/startup.
    tree=ast.parse((ROOT/relative).read_text(encoding='utf-8'))
    tree.body=[n for n in tree.body if not (isinstance(n,ast.ImportFrom) and n.module and
               n.module.startswith(('app.core','app.db')))]
    module=types.ModuleType(name);module.__dict__.update(dependencies)
    sys.modules[name]=module
    exec(compile(tree,str(ROOT/relative),'exec'),module.__dict__)
    return module

class FirebaseTests(unittest.TestCase):
    def setUp(self):
        self.settings=NS(FIREBASE_AUTH_ENABLED=False,FIREBASE_AUTH_CREDENTIAL_MODE='certificate',
            FIREBASE_PROJECT_ID='struvocivil-918c9',ENVIRONMENT='development',AUTH_REQUIRE_JWT=True,
            FIREBASE_AUTH_CREDENTIALS_FILE='')
        self.module=source_module('firebase_under_test','backend/app/core/firebase_auth.py',dict(
            settings=self.settings,APPROVED_FIREBASE_PROJECT='struvocivil-918c9',
            is_secure_environment=lambda e:e in ('staging','production')))
        now=time.time()
        self.claims=dict(sub='synthetic-uid',uid='synthetic-uid',aud='struvocivil-918c9',
            iss='https://securetoken.google.com/struvocivil-918c9',exp=now+300,iat=now-10,auth_time=now-20)
    def verify(self,claims):
        with patch.object(self.module,'readiness',return_value=dict(enabled=True,ready=True)),patch.object(self.module,'_sdk_verify',return_value=claims):
            return self.module.verify_identity('SYNTHETIC-NOT-A-REAL-TOKEN')
    def test_disabled_no_sdk_or_credential_lookup(self):
        with patch.object(self.module,'_sdk_verify',side_effect=AssertionError('SDK forbidden')):
            self.assertEqual(self.module.readiness()['code'],'DISABLED')
            with self.assertRaises(HTTPException) as e:self.module.verify_identity('synthetic')
            self.assertEqual(e.exception.status_code,503)
    def test_missing_credentials_and_generic_adc_remain_blocked(self):
        self.settings.FIREBASE_AUTH_ENABLED=True
        with patch.object(self.module.importlib.util,'find_spec',return_value=object()):
            self.assertEqual(self.module.readiness()['code'],'CREDENTIALS_MISSING')
            self.settings.FIREBASE_AUTH_CREDENTIAL_MODE='adc'
            self.assertEqual(self.module.readiness()['code'],'ADC_IDENTITY_NOT_QUALIFIED')
    def test_protected_startup_is_independent_of_offline_success(self):
        self.settings.FIREBASE_AUTH_ENABLED=True;self.settings.ENVIRONMENT='staging'
        self.assertFalse(self.module.readiness()['ready'])
        self.assertEqual(self.module.readiness()['code'],'FIREBASE_VERIFIER_NOT_QUALIFIED')
    def test_valid_sdk_output_requires_exact_claims(self):
        identity=self.verify(self.claims)
        self.assertEqual(identity.uid,'synthetic-uid')
        for key,value in [('aud','other-project'),('iss','https://attacker.invalid'),('sub','other-uid'),
                          ('exp',0),('exp',True),('iat',time.time()+500),('auth_time',-1),
                          ('firebase',{'tenant':'unexpected'}),('exp',float('nan'))]:
            with self.subTest(key=key),self.assertRaises(HTTPException) as e:
                self.verify({**self.claims,key:value})
            self.assertEqual(e.exception.status_code,401)
    def test_official_exception_contract_and_outage(self):
        fake=types.ModuleType('firebase_admin')
        classes={name:type(name,(Exception,),{}) for name in ('InvalidIdTokenError','ExpiredIdTokenError','RevokedIdTokenError','UserDisabledError')}
        fake.auth=NS(**classes)
        with patch.dict(sys.modules,{'firebase_admin':fake}),patch.object(self.module,'readiness',return_value=dict(enabled=True,ready=True)):
            for exception in [*(c() for c in classes.values()),RuntimeError('Synthetic outage')]:
                with patch.object(self.module,'_sdk_verify',side_effect=exception),self.assertRaises(HTTPException) as e:
                    self.module.verify_identity('synthetic')
                self.assertEqual(e.exception.status_code,503 if type(exception) is RuntimeError else 401)

class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.User=object();self.Audit=object()
        self.module=source_module('links_under_test','backend/app/services/identity_links.py',dict(
            User=self.User,AuditLog=self.Audit,FirebaseIdentity=object))
        self.identity=NS(uid='synthetic-uid',issuer='https://securetoken.google.com/struvocivil-918c9')
        self.row=dict(id='synthetic-link',issuer=self.identity.issuer,subject=self.identity.uid,
            user_id=11,approved_by=22,audit_id=33,state='ACTIVE')
        import hashlib
        self.approval=NS(action='auth.firebase.link_approved',entity_type='identity_link',entity_id='synthetic-link',user_id=22,
            metadata_json=dict(issuer=self.identity.issuer,subject_sha256=hashlib.sha256(self.identity.uid.encode()).hexdigest(),internal_user_id=11,approved_by=22))
        self.objects={(self.User,11):NS(id=11),(self.User,22):NS(id=22,role='admin'),(self.Audit,33):self.approval}
        self.db=Mock();self.db.execute.return_value.mappings.return_value.one_or_none.side_effect=lambda:self.row
        self.db.get.side_effect=lambda model,key:self.objects.get((model,key))
    def test_linked_uid_requires_matching_audit(self):
        self.assertEqual(self.module.resolve_link(self.db,self.identity),11)
        statement=self.db.execute.call_args.args[0]
        self.assertEqual(set(statement.compile().params.values()),{self.identity.issuer,self.identity.uid})
        self.approval.metadata_json['internal_user_id']=99
        with self.assertRaises(HTTPException) as e:self.module.resolve_link(self.db,self.identity)
        self.assertEqual(e.exception.status_code,403)
        self.db.add.assert_not_called();self.db.commit.assert_not_called()
    def test_unknown_revoked_or_nonadmin_approval_cannot_provision(self):
        for kind in ('unknown','revoked','nonadmin','missing_user'):
            row=deepcopy(self.row);objects=dict(self.objects)
            if kind=='unknown':self.row=None
            if kind=='revoked':self.row['state']='REVOKED'
            if kind=='nonadmin':self.objects[(self.User,22)]=NS(id=22,role='user')
            if kind=='missing_user':self.objects.pop((self.User,11))
            with self.subTest(kind=kind),self.assertRaises(HTTPException):self.module.resolve_link(self.db,self.identity)
            self.row=row;self.objects=objects
        self.db.add.assert_not_called();self.db.commit.assert_not_called()

class StorageLimiterTests(unittest.TestCase):
    def setUp(self):
        def refuse(settings):raise RuntimeError('UNQUALIFIED_INFRASTRUCTURE')
        deps=dict(settings=NS(),enforce_qualified_dependencies=refuse)
        self.store=source_module('storage_under_test','backend/app/services/private_gcs.py',deps)
        self.limiter=source_module('limiter_under_test','backend/app/services/shared_limiter.py',deps)
    def test_runtime_factories_stay_blocked(self):
        for factory in (self.store.runtime_store,self.limiter.runtime_limiter):
            with self.assertRaisesRegex(RuntimeError,'UNQUALIFIED_INFRASTRUCTURE'):factory()
    def test_ownership_rejection_precedes_object_network(self):
        client=Mock(project='struvocivil-918c9')
        def owner(project,db,user):
            if user!=11:raise HTTPException(403,'Synthetic other owner')
        store=self.store.PrivateGCS(client,'struvocivil-synthetic','struvocivil_synthetic',owner)
        for operation in (lambda:store.write(None,12,7,'projects/7/test.bin',b'synthetic'),
                          lambda:store.read(None,12,7,'projects/7/test.bin','1','a'*64)):
            with self.assertRaises(HTTPException) as e:operation()
            self.assertEqual(e.exception.status_code,403)
        client.bucket.assert_not_called()
        with self.assertRaises(HTTPException):store.read(None,11,7,'projects/8/test.bin','1','a'*64)
        client.bucket.assert_not_called()
    def test_limiter_epoch_reply_and_outage(self):
        client=Mock();epoch={'admitted':True,'epoch':'a'*64}
        limit=self.limiter.SharedLimiter(client,'struvocivil_synthetic',lambda:dict(epoch))
        client.eval.return_value=[1,60]
        self.assertEqual(limit.increment('synthetic-account',60),1)
        self.assertNotIn('synthetic-account',str(client.eval.call_args))
        for reply in ([True,60],[1,-1],[-1,-1],[1,61],None):
            client.eval.return_value=reply
            with self.assertRaises(HTTPException):limit.increment('synthetic-account',60)
        client.eval.side_effect=RuntimeError('offline outage')
        with self.assertRaises(HTTPException):limit.increment('synthetic-account',60)
        epoch['admitted']=False;client.reset_mock()
        with self.assertRaises(HTTPException):limit.increment('synthetic-account',60)
        client.eval.assert_not_called()
