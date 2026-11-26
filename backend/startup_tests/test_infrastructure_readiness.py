"""Gate 2R synthetic storage/limiter/schema integration; no real services."""
import hashlib
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Request
import sqlalchemy as sa
from app.core.config import settings
from app.core.startup_security import StartupSecurityError, enforce_qualified_dependencies
from app.services.private_gcs import PrivateGCS, runtime_store, MAX_BYTES
from app.services.shared_limiter import SharedLimiter, runtime_limiter, SCRIPT
from app.db import readiness
from test_private_beta_security import secured  # noqa: F401
from conftest import db_session  # noqa: F401


@pytest.fixture
def objects(db_session):
    from app.api.routes.projects import get_owned_project
    from app.db.models import User, Project
    db_session.add_all([User(id=1,name='A',email='a@synthetic.invalid'),User(id=2,name='B',email='b@synthetic.invalid')])
    db_session.flush()
    db_session.add_all([Project(id=1,user_id=1,name='A',project_type='building'),Project(id=2,user_id=2,name='B',project_type='building')]);db_session.commit()
    blob=Mock(generation=7,size=3);blob.download_as_bytes.return_value=b'abc'
    bucket=Mock(location='ASIA-SOUTH1',iam_configuration=SimpleNamespace(uniform_bucket_level_access_enabled=True,public_access_prevention='enforced'))
    bucket.name='struvocivil-synthetic-private';bucket.blob.return_value=blob
    client=Mock(project='struvocivil-918c9');client.bucket.return_value=bucket
    return SimpleNamespace(store=PrivateGCS(client,bucket.name,'struvocivil_synthetic',get_owned_project),client=client,bucket=bucket,blob=blob,db=db_session)


def test_owned_object_write_and_exact_download(objects):
    o=objects
    result=o.store.write(o.db,1,1,'projects/1/new.dxf',b'abc','text/html')
    assert result==dict(key='projects/1/new.dxf',generation='7',sha256=hashlib.sha256(b'abc').hexdigest(),url='/files/projects/1/new.dxf')
    assert o.blob.upload_from_string.call_args.kwargs['if_generation_match']==0
    assert o.blob.upload_from_string.call_args.kwargs['content_type']=='application/octet-stream'
    assert o.blob.upload_from_string.call_args.kwargs['retry'] is None
    assert o.store.read(o.db,1,1,result['key'],result['generation'],result['sha256'])==b'abc'
    assert o.blob.download_as_bytes.call_args.kwargs['if_generation_match']==7
    o.client.list_blobs.assert_not_called()
    o.blob.generate_signed_url.assert_not_called()


@pytest.mark.parametrize('operation',['write','read'])
def test_cross_owner_denied_before_bucket_or_object_io(objects,operation):
    o=objects
    with pytest.raises(HTTPException) as failure:
        if operation=='write':o.store.write(o.db,2,1,'projects/1/new.dxf',b'abc')
        else:o.store.read(o.db,2,1,'projects/1/new.dxf','7',hashlib.sha256(b'abc').hexdigest())
    assert failure.value.status_code==404
    o.client.bucket.assert_not_called()


@pytest.mark.parametrize('key',['projects/2/file','projects/1/../escape','projects/1/%2e%2e/x','projects/1/a\\b','projects/1/a?x','projects/1//x','/projects/1/x','projects/1/x:ads'])
def test_invalid_object_namespace_denied(objects,key):
    with pytest.raises(HTTPException):objects.store.write(objects.db,1,1,key,b'abc')
    objects.client.bucket.assert_not_called()


@pytest.mark.parametrize('field,value',[('uniform_bucket_level_access_enabled',False),('public_access_prevention','inherited')])
def test_insecure_bucket_refused(objects,field,value):
    setattr(objects.bucket.iam_configuration,field,value)
    with pytest.raises(HTTPException) as failure:objects.store.write(objects.db,1,1,'projects/1/a',b'abc')
    assert failure.value.status_code==503
    objects.bucket.blob.assert_not_called()


def test_wrong_region_and_missing_bucket_fail_closed(objects):
    objects.bucket.location='US'
    with pytest.raises(HTTPException):objects.store.write(objects.db,1,1,'projects/1/a',b'abc')
    objects.bucket.reload.side_effect=OSError('SYNTHETIC_CREDENTIAL_DO_NOT_ECHO')
    with pytest.raises(HTTPException) as failure:objects.store.write(objects.db,1,1,'projects/1/a',b'abc')
    assert 'SYNTHETIC' not in failure.value.detail
    objects.client.create_bucket.assert_not_called()


@pytest.mark.parametrize('data',[b'',b'x'*(MAX_BYTES+1),'not-bytes'],ids=['empty','oversize','not-bytes'])
def test_object_size_before_storage(objects,data):
    with pytest.raises(HTTPException) as failure:objects.store.write(objects.db,1,1,'projects/1/a',data)
    assert failure.value.status_code==413
    objects.client.bucket.assert_not_called()


@pytest.mark.parametrize('generation,digest',[('0','a'*64),('7','wrong'),('7','a'*64)])
def test_exact_object_identity_and_integrity_required(objects,generation,digest):
    with pytest.raises(HTTPException):objects.store.read(objects.db,1,1,'projects/1/a',generation,digest)


def test_uncertain_publication_no_retry_overwrite_or_fallback(objects):
    objects.blob.upload_from_string.side_effect=TimeoutError('SYNTHETIC_PRIVATE_ERROR')
    with pytest.raises(HTTPException) as failure:objects.store.write(objects.db,1,1,'projects/1/a',b'abc')
    assert failure.value.status_code==503 and 'SYNTHETIC' not in failure.value.detail
    assert objects.blob.upload_from_string.call_count==1
    objects.blob.delete.assert_not_called()


def test_existing_protected_unscoped_file_paths_refused(monkeypatch):
    from app.services import storage
    from app.api.routes import files
    monkeypatch.setattr(settings,'ENVIRONMENT','staging')
    monkeypatch.setattr(files,'get_owned_project',lambda *args:SimpleNamespace(id=1,user_id=1))
    with pytest.raises(RuntimeError):storage.save_file('projects/1/file',b'abc','text/plain')
    with pytest.raises(HTTPException) as failure:files.serve_local_file('projects/1/file',Request({'type':'http'}),Mock(),SimpleNamespace(id=1))
    assert failure.value.status_code==503
    for action in (runtime_store,runtime_limiter,lambda:enforce_qualified_dependencies(settings)):
        with pytest.raises(StartupSecurityError):action()


def test_official_storage_sdk_shape_without_credentials_or_network():
    from google.cloud.storage import Client
    from google.auth.credentials import AnonymousCredentials
    # Explicit synthetic credential disables all ambient discovery.
    client=Client(project='struvocivil-918c9',credentials=AnonymousCredentials())
    try:
        bucket=client.bucket('struvocivil-synthetic-private')
        bucket._properties={'name':bucket.name,'location':'ASIA-SOUTH1','iamConfiguration':{'uniformBucketLevelAccess':{'enabled':True},'publicAccessPrevention':'enforced'}}
        assert bucket.iam_configuration.uniform_bucket_level_access_enabled is True
        assert bucket.iam_configuration.public_access_prevention=='enforced'
        assert bucket.blob('synthetic',generation=7).generation==7
    finally:client.close()


def limiter(result=(1,60),state=None):
    state=state or {'admitted':True,'epoch':'a'*64}
    client=Mock();client.eval.return_value=list(result)
    return SharedLimiter(client,'struvocivil_synthetic',lambda:dict(state)),client,state


def test_shared_limiter_script_keys_scope_and_fixed_expiry():
    adapter,client,state=limiter()
    assert adapter.increment('login:synthetic-account',60)==1
    args=client.eval.call_args.args
    assert args[0]==SCRIPT and args[1]==2
    assert args[2]=='{struvocivil_synthetic}:recovery-epoch'
    assert args[3].startswith('{struvocivil_synthetic}:rl:') and 'account' not in args[3]
    assert args[-2:]==('a'*64,60)
    assert "if count == 1 then" in SCRIPT and "redis.call('TTL'" in SCRIPT
    assert "redis.call('SET'" not in SCRIPT


@pytest.mark.parametrize('result',[(-1,-1),(-2,-1),(0,60),(1,-1),(1,61),('1',60),(True,60),[]])
def test_invalid_or_recovered_limiter_reply_denied(result):
    adapter,client,state=limiter();client.eval.return_value=result
    with pytest.raises(HTTPException) as failure:adapter.increment('login',60)
    assert failure.value.status_code==503


def test_missing_recovery_gate_and_outage_deny():
    adapter,client,state=limiter();state['admitted']=False
    with pytest.raises(HTTPException):adapter.increment('login',60)
    client.eval.assert_not_called()
    state['admitted']=True;client.eval.side_effect=TimeoutError('SYNTHETIC_PRIVATE_ERROR')
    with pytest.raises(HTTPException) as failure:adapter.increment('login',60)
    assert 'SYNTHETIC' not in failure.value.detail


def test_epoch_changes_during_increment_deny():
    adapter,client,state=limiter()
    def operation(*a):state['epoch']='b'*64;return [1,60]
    client.eval.side_effect=operation
    with pytest.raises(HTTPException):adapter.increment('login',60)


def test_unknown_protected_scope_never_bypasses_limits(monkeypatch):
    from app.services import rate_limit
    monkeypatch.setattr(settings,'ENVIRONMENT','staging');monkeypatch.setattr(settings,'RATE_LIMITING_ENABLED',True)
    with pytest.raises(HTTPException):rate_limit.check_rate_limit('unreviewed.scope')
    assert rate_limit.rate_limit_backend_available() is False


def test_sqlite_cannot_satisfy_postgres_contract():
    engine=sa.create_engine('sqlite:///:memory:')
    try:
        with engine.connect() as conn:assert readiness.schema_contract_errors(conn,sa.MetaData(),'struvocivil_synthetic',{'011'})==['POSTGRESQL_REQUIRED']
    finally:engine.dispose()


def test_harness_rejects_original_sqlite_at_connect_audit_boundary():
    original=Path(__file__).resolve().parents[1]/'dev.db'
    with pytest.raises(RuntimeError,match='forbids SQLite connections'):
        sqlite3.connect(str(original))  # Audit rejection BEFORE C SQLite opens it.


@pytest.mark.parametrize('case,expected',[
    ('valid',[]),('database',['DATABASE_IDENTITY_MISMATCH']),('postgis',['POSTGIS_MISSING']),
    ('migration_missing',['MIGRATIONS_MISSING']),('migration_old',['MIGRATIONS_OUTDATED']),
    ('table',['APPLICATION_SCHEMA_MISMATCH']),('columns',['APPLICATION_SCHEMA_MISMATCH']),
    ('nullable',['APPLICATION_SCHEMA_MISMATCH']),('type',['APPLICATION_SCHEMA_MISMATCH']),
])
def test_mock_postgres_contract_without_connecting(monkeypatch,case,expected):
    metadata=sa.MetaData();sa.Table('synthetic',metadata,sa.Column('id',sa.Integer,primary_key=True))
    conn=Mock();conn.dialect.name='postgresql'
    def execute(statement):
        sql=str(statement);r=Mock()
        if 'current_database' in sql:r.scalar.return_value='wrong' if case=='database' else 'struvocivil_synthetic'
        elif 'pg_extension' in sql:r.scalar.return_value=case!='postgis'
        else:r.scalars.return_value=['010' if case=='migration_old' else '011']
        return r
    conn.execute.side_effect=execute
    inspector=Mock();inspector.has_table.side_effect=lambda t:not(case=='migration_missing' and t=='alembic_version' or case=='table' and t=='synthetic')
    inspector.get_columns.return_value=[] if case=='columns' else [dict(name='id',type=sa.String() if case=='type' else sa.Integer(),nullable=case=='nullable')]
    inspector.get_pk_constraint.return_value={'constrained_columns':['id']}
    inspector.get_unique_constraints.return_value=[]
    inspector.get_indexes.return_value=[]
    inspector.get_foreign_keys.return_value=[]
    monkeypatch.setattr(readiness.sa,'inspect',lambda _:inspector)
    assert readiness.schema_contract_errors(conn,metadata,'struvocivil_synthetic',{'011'})==expected
    assert all(not str(call.args[0]).upper().startswith(('CREATE','INSERT','UPDATE','DELETE','ALTER')) for call in conn.execute.call_args_list)
