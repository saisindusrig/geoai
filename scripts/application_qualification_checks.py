"""Synthetic checks loaded only by the guarded qualification runner.

SQLite transaction substitution below tests accounting logic only. It cannot
prove PostgreSQL advisory locking, role restrictions or durable commits.
"""
import copy
import hashlib
from contextlib import contextmanager
from unittest.mock import Mock, patch
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException

from app.services.sql_recovery import SQLRecoveryStore
from app.services.redis_recovery_gate import RecoveryUnavailable
from app.services import private_publication as publication
from app.services.private_local import PrivateLocal, PrivateFileError

@pytest.fixture
def qualification_db():
    from app.db.models import Base
    from sqlalchemy.pool import StaticPool
    engine=sa.create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:yield db
    engine.dispose()

@pytest.fixture
def accounting():
    engine=sa.create_engine('sqlite://')
    sessions=sessionmaker(bind=engine)
    clock=[10000.]
    def authorize(db,owner,scope):
        if (owner,scope) not in {(1,0),(1,11),(2,0),(2,22)}:raise HTTPException(404,'Synthetic ownership denied')
    class LogicStore(SQLRecoveryStore):
        @contextmanager
        def transaction(self,operator=False):
            # Deliberate test substitution; production POSTGRES_REQUIRED untouched.
            with sessions.begin() as db:yield db
    store=LogicStore(sessions,'struvocivil_application_trial',dict(budget_usd=1,daily_requests=10,daily_tokens=100000),
        authorize=authorize,clock=lambda:clock[0],require_admission=False)
    store.tasks.metadata.create_all(engine)
    yield store,clock
    engine.dispose()

def payload():
    return dict(status='RUNNING',request={'scope':11,'message':'SYNTHETIC'},requests=[dict(state='RESERVED',
        model='gemini-2.5-flash',reserved_usd=.1,tokens=1000,input_token_bound=500,output_token_cap=500)])
def reserve(s,key='one',owner=1,scope=11):
    return s.reserve(owner,scope,key,'gemini-2.5-flash',.1,1000,payload())
def denied(call,status):
    with pytest.raises(HTTPException) as exc:call()
    assert exc.value.status_code==status

def test_accounting_retry_ownership_and_request_binding(accounting):
    s,_=accounting;reserve(s);reserve(s)
    assert s.snapshot(1)['accounted_usd']==.1
    denied(lambda:reserve(s,owner=2,scope=22),404)
    denied(lambda:reserve(s,'foreign',2,11),404)
    denied(lambda:s.finish(2,'one',{'status':'FAILED'}),404)
    changed=payload();changed['request']['message']='changed'
    denied(lambda:s.reserve(1,11,'one','gemini-2.5-flash',.1,1000,changed),409)
    assert s.history(2,22)==[]

@pytest.mark.parametrize('usage,state,blocked',[(None,'USAGE_UNKNOWN',True),
    ({'prompt_tokens':10,'completion_tokens':5,'total_tokens':15},'REPORTED_ESTIMATE',False),
    ({'prompt_tokens':10000000,'completion_tokens':1},'BOUND_EXCEEDED',True)])
def test_settlement_holds_exactly_once_and_stale_finish(accounting,usage,state,blocked):
    s,_=accounting;reserve(s);task=payload();s.settle(1,'one',0,usage,task)
    before=s.snapshot(1);s.settle(1,'one',0,None,task)
    assert s.snapshot(1)==before
    s.finish(1,'one',{**payload(),'status':'FAILED'})
    assert s.history(1,11)[0]['requests'][0]['state']==state
    assert s.snapshot(1)['accounting_blocked'] is blocked
    if blocked:
        assert before['accounted_usd']>=.1
        denied(lambda:reserve(s,'next',2,22),503)
    else:assert 0<before['accounted_usd']<.1

def test_interrupted_work_retains_hold_and_not_sent_cannot_refund(accounting):
    s,clock=accounting;reserve(s)
    denied(lambda:s.settle(1,'one',0,None,payload(),not_sent=True),503)
    assert s.snapshot(1)['accounted_usd']==.1
    clock[0]+=301
    assert s.reconcile_interrupted()==1
    assert s.reconcile_interrupted()==0
    assert s.snapshot(1)['accounting_blocked']
    assert s.snapshot(1)['accounted_usd']==.1
    denied(lambda:reserve(s,'next'),503)

def test_production_transaction_rejects_sqlite(accounting):
    s,_=accounting
    real=SQLRecoveryStore(s.sessions,s.namespace,s.limits,authorize=s.authorize)
    with pytest.raises(RecoveryUnavailable,match='POSTGRES_REQUIRED'):real.snapshot(1)

def test_failed_reservation_rolls_back_and_budget_cannot_be_bypassed(accounting):
    s,_=accounting
    with patch.object(s,'_enforce',side_effect=RuntimeError('synthetic transaction interruption')):
        with pytest.raises(RuntimeError):reserve(s)
    assert s.snapshot(1)['accounted_usd']==0 and s.history(1)==[]
    s.limits['budget_usd']=.09
    denied(lambda:reserve(s),429)
    assert s.snapshot(1)['accounted_usd']==0

def test_unapproved_operator_cannot_mutate_or_refund(accounting):
    s,_=accounting;reserve(s)
    with pytest.raises(RecoveryUnavailable,match='OPERATOR_APPROVAL_REQUIRED'):
        s.review_hold(1,'one','SYNTHETIC unauthorized','a'*64)
    assert s.snapshot(1)['accounted_usd']==.1

@pytest.mark.parametrize('result',[[1,-1],[-1,-1],[True,10],[1,3601]])
def test_limiter_rejects_bad_atomic_counter_results(result):
    from app.services.shared_limiter import SharedLimiter
    client=Mock();client.eval.return_value=result
    gate=lambda:dict(admitted=True,epoch='a'*64)
    denied(lambda:SharedLimiter(client,'struvocivil_application_trial',gate).increment('synthetic-user',60),503)

def test_limiter_rechecks_admission_after_increment():
    from app.services.shared_limiter import SharedLimiter
    client=Mock();client.eval.return_value=[1,60]
    gate=Mock(side_effect=[dict(admitted=True,epoch='a'*64),dict(admitted=True,epoch='b'*64)])
    denied(lambda:SharedLimiter(client,'struvocivil_application_trial',gate).increment('synthetic-user',60),503)
    assert gate.call_count==2 and client.eval.call_count==1

@pytest.fixture
def publication_context(qualification_db):
    from app.db.models import User,Project,DesignScenario,ModelRevision
    db=qualification_db
    db.add_all([User(id=901,name='Synthetic A',email='qual-a@example.invalid'),User(id=902,name='Synthetic B',email='qual-b@example.invalid')]);db.flush()
    db.add(Project(id=901,user_id=901,name='SYNTHETIC only',project_type='unclassified'));db.flush()
    db.add(DesignScenario(id=901,project_id=901,name='SYNTHETIC'));db.flush()
    doc=dict(schema_version=1,project_id=901,scenario_id=901,units='metric',components=[])
    revision=ModelRevision(id=901,project_id=901,design_scenario_id=901,revision_number=1,document_json=doc,source='manual_edit',user_id=901)
    db.add(revision);db.commit()
    return db,revision

class WindowsBytes:
    """Synthetic byte fixture, never Linux permission evidence."""
    def __init__(self,root):self.root=root;self.fault=None
    def path(self,key):return self.root/key
    def write(self,db,user,project,key,data):
        publication.context(db,user,project,901,901)
        path=self.path(key);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(data[:1] if self.fault=='partial' else data)
        if self.fault:raise OSError('SYNTHETIC interrupted write')
        sha=hashlib.sha256(data).hexdigest()
        return dict(key=key,sha256=sha,generation='local-sha256:'+sha,url='/files/'+key)
    def read(self,db,user,project,key,generation,sha):
        data=self.path(key).read_bytes()
        if generation!='local-sha256:'+sha or hashlib.sha256(data).hexdigest()!=sha:raise PrivateFileError('HASH')
        return data

def test_attachment_publication_ownership_hash_and_failures(publication_context,tmp_path):
    db,_=publication_context;store=WindowsBytes(tmp_path)
    denied(lambda:publication.publish(db,902,901,901,901,'test.bin',b'SYNTHETIC',store),404)
    row=publication.publish(db,901,901,901,901,'test.bin',b'SYNTHETIC',store);key=row.metadata_json['key']
    assert row.metadata_json['publication_state']=='PUBLISHED'
    assert publication.download(db,901,901,key,store)[1]==b'SYNTHETIC'
    denied(lambda:publication.download(db,902,901,key,store),404)
    store.path(key).write_bytes(b'TAMPERED')
    denied(lambda:publication.download(db,901,901,key,store),503)
    from app.db.models import GeneratedFile
    for fault in ('partial','after_write'):
        store.fault=fault
        denied(lambda:publication.publish(db,901,901,901,901,'failure.bin',b'SYNTHETIC',store),503)
        pending=db.query(GeneratedFile).order_by(GeneratedFile.id.desc()).first()
        assert pending.metadata_json['publication_state']=='PENDING'
        denied(lambda:publication.download(db,901,901,pending.metadata_json['key'],store),404)
        store.fault=None
        if fault=='partial':denied(lambda:publication.reconcile(db,901,901,pending.metadata_json['key'],store),503)
        else:assert publication.reconcile(db,901,901,pending.metadata_json['key'],store)[0].metadata_json['publication_state']=='PUBLISHED'

def test_generated_binding_pending_and_sqlite_fail_closed(publication_context):
    db,revision=publication_context;digest=publication.document_digest(revision)
    row=publication.reserve_generated(db,901,901,901,901,'glb',digest,b'SYNTHETIC');db.commit()
    meta=copy.deepcopy(row.metadata_json);key=meta['key'];store=Mock()
    assert (meta['owner_user_id'],meta['model_revision_id'],meta['document_sha256'],meta['frame'])==(901,901,digest,'local_meters')
    denied(lambda:publication.download(db,901,901,key,store),404)
    denied(lambda:publication.finish_generated(db,901,901,key,b'changed',store),409)
    denied(lambda:publication.finish_generated(db,901,901,key,b'SYNTHETIC',store),503)
    store.write.assert_not_called()
    denied(lambda:publication.generated_binding(db,902,901,901,901,digest),404)
    denied(lambda:publication.generated_binding(db,901,901,902,901,digest),404)
    revision.document_json={**revision.document_json,'source':'changed synthetic source'};db.commit()
    denied(lambda:publication.receipt_row(db,901,901,key),409)

def test_attachment_commit_failure_never_writes_and_reconcile_recovers(publication_context,tmp_path):
    db,_=publication_context;store=WindowsBytes(tmp_path)
    with patch.object(db,'commit',side_effect=RuntimeError('SYNTHETIC reservation interruption')):
        denied(lambda:publication.publish(db,901,901,901,901,'commit.bin',b'SYNTHETIC',store),503)
    assert list(tmp_path.iterdir())==[]
    real_commit=db.commit;calls=[0]
    def interrupted():
        calls[0]+=1
        if calls[0]==2:raise RuntimeError('SYNTHETIC final publication interruption')
        return real_commit()
    with patch.object(db,'commit',side_effect=interrupted):
        denied(lambda:publication.publish(db,901,901,901,901,'commit.bin',b'SYNTHETIC',store),503)
    from app.db.models import GeneratedFile
    row=db.query(GeneratedFile).one()
    assert row.metadata_json['publication_state']=='PENDING'
    assert publication.reconcile(db,901,901,row.metadata_json['key'],store)[0].metadata_json['publication_state']=='PUBLISHED'

def test_direct_revision_save_source_ownership_and_stale_binding(publication_context):
    from app.api.routes.model_revisions import persist_revision, RevisionCreate
    from app.db.models import User,ModelRevision
    db,_=publication_context
    doc=dict(schema_version=1,project_id=901,scenario_id=901,project_type='unclassified',units='metric',components=[
        dict(id='synthetic-box',name='Synthetic box',category='columns',catalog_id='str_rcc_column',
            identity=dict(component_id='synthetic-box',catalog_id='str_rcc_column',family='rcc_structural',variant='RCC-COL-400X400',domain='structural'),
            metadata=dict(catalog_id='str_rcc_column',variant_id='RCC-COL-400X400'),
            geometry=dict(kind='box',size=[.4,.4,3]),
            transform=dict(position=[0,0,1.5],rotation_deg=[0,0,0],scale=[1,1,1]),material=dict(color='#888888'))])
    payload=RevisionCreate(base_revision_id=901,document=doc,source='manual_edit')
    denied(lambda:persist_revision(901,901,payload,db,db.get(User,902)),404)
    saved=persist_revision(901,901,payload,db,db.get(User,901))
    assert saved['revision_number']==2
    row=db.get(ModelRevision,saved['id'])
    assert row.source=='manual_edit' and row.user_id==901 and row.document_json==doc
    digest=publication.document_digest(row)
    assert publication.generated_binding(db,901,901,901,row.id,digest).id==row.id
    denied(lambda:persist_revision(901,901,payload,db,db.get(User,901)),409)
    assert db.get(ModelRevision,901).revision_number==1

def test_windows_private_adapter_rejects_before_file_io():
    import os
    if os.name!='nt':pytest.skip('Windows refusal check only')
    store=PrivateLocal('/var/lib/struvocivil','struvocivil_trial',lambda *a:None)
    with pytest.raises(PrivateFileError,match='LINUX_FILESYSTEM_NOT_QUALIFIED'):
        store.write(None,1,1,'projects/1/model',b'SYNTHETIC')
