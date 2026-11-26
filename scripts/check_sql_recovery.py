"""Real disposable PostgreSQL migration/accounting + MOCKED Redis contracts.
Invoked only by test_private_publication.py's curated, audited environment.
No inference, SQLite, normal launchers, live Redis or protected original data.
"""
def run(repo,root,engine,sessions):
    import json,uuid,runpy,time,threading,asyncio
    from copy import deepcopy
    from decimal import Decimal
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    import sqlalchemy as sa
    import psycopg2
    from psycopg2 import sql
    from fastapi import HTTPException,FastAPI
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.db.models import User,Project
    from app.api.routes.projects import get_owned_project
    from app.services.sql_recovery import SQLRecoveryStore
    from app.services.redis_recovery_gate import RedisRecoveryGate,RecoveryUnavailable
    from app.services.shared_limiter import SharedLimiter,SQLBackedLimiter,client_options
    from app.services.assistant import site_provider,site_store
    checks=[]
    def check(v,name):
        checks.append(dict(name=name,pass_=bool(v)))
        if not v:raise AssertionError(name)
    def denied(fn,status=None):
        try:fn();return False
        except HTTPException as e:return status is None or e.status_code==status
        except RecoveryUnavailable:return status is None
    schema='recovery_'+uuid.uuid4().hex
    cfg=json.loads((repo/'.local-development/synthetic_20261027b0000001/postgres-admin.json').read_text())
    if cfg['bootstrap']['user']!='struvocivil_trial_bootstrap':raise RuntimeError('Wrong synthetic bootstrap identity')
    with psycopg2.connect(host='127.0.0.1',port=5547,dbname='struvocivil_20261027b0000001_restore_20261027203523_749b47',user=cfg['bootstrap']['user'],password=cfg['bootstrap']['password'],connect_timeout=5) as conn:
        with conn.cursor() as c:
            c.execute('SELECT current_database(),host(inet_server_addr()),inet_server_port()')
            if tuple(c.fetchone())!=('struvocivil_20261027b0000001_restore_20261027203523_749b47','127.0.0.1',5547):raise RuntimeError('Wrong disposable PostgreSQL identity')
            c.execute(sql.SQL('CREATE SCHEMA {} AUTHORIZATION {}').format(sql.Identifier(schema),sql.Identifier('struvocivil_app_20261027b0000001')))
    with engine.begin() as conn:
        translated=conn.execution_options(schema_translate_map={None:schema})
        with Operations.context(MigrationContext.configure(translated)):
            runpy.run_path(str(repo/'backend/alembic/versions/013_durable_recovery.py'))['upgrade']()
        check(len(conn.execute(sa.text('SELECT tablename FROM pg_tables WHERE schemaname=:s'),{'s':schema}).all())==4,'Real migration 013 creates four tables in new disposable schema; public version unchanged')
    with sessions() as db:
        a=User(name='SYNTHETIC SQL recovery A',email=uuid.uuid4().hex+'@example.invalid',role='user',plan='free')
        b=User(name='SYNTHETIC SQL recovery B',email=uuid.uuid4().hex+'@example.invalid',role='user',plan='free');db.add_all([a,b]);db.flush()
        pa=Project(user_id=a.id,name='SYNTHETIC recovery A',project_type='unclassified');pb=Project(user_id=b.id,name='SYNTHETIC recovery B',project_type='unclassified');db.add_all([pa,pb]);db.commit()
        aid,bid,apid,bpid=a.id,b.id,pa.id,pb.id
    clock=[10000.]
    def authorize(db,user,scope):
        if db.get(User,user) is None:raise HTTPException(404,'No synthetic account')
        if scope:get_owned_project(scope,db,user)
    def store(*,budget=1000,admission=False):
        return SQLRecoveryStore(sessions,'struvocivil_recovery_'+uuid.uuid4().hex[:10],dict(budget_usd=budget,daily_requests=100,daily_tokens=10000000),schema=schema,
            authorize=authorize,clock=lambda:clock[0],operator=lambda actor:actor=='synthetic-reviewed-operator',operator_sessions=sessions,require_admission=admission)
    model='zai-org/GLM-5.3-Flash';q=site_provider.reservation([{'role':'user','content':'SYNTHETIC no provider call'}],model,[])
    def payload(scope):return dict(status='RUNNING',request={'message':'SYNTHETIC','project_id':scope},requests=[deepcopy(q)],reserved_usd=q['reserved_usd'],budget_accounted_usd=q['reserved_usd'])
    def reserve(s,user,scope,key):return s.reserve(user,scope,key,model,q['reserved_usd'],q['tokens'],payload(scope))
    class FakeRedis:
        _single_connection_client=True
        def __init__(self):self.run='b'*40;self.values={};self.counts={};self.ack=[1,0];self.aof='yes';self.down=False
        def config_get(self,*args):
            if self.down:raise TimeoutError('MOCK outage')
            return dict(appendonly=self.aof,appendfsync='always',**{'maxmemory-policy':'noeviction'})
        def info(self,kind):return {'run_id':self.run} if kind=='server' else dict(aof_enabled=1,aof_last_write_status='ok',aof_last_bgrewrite_status='ok')
        def execute_command(self,*args):return self.ack
        def set(self,key,value,nx=False):
            if not nx or key not in self.values:self.values[key]=value
        def get(self,key):return self.values.get(key)
        def eval(self,script,n,epoch_key,bucket,epoch,window):
            if self.values.get(epoch_key)!=epoch:return [-1,-1]
            self.counts[bucket]=self.counts.get(bucket,0)+1
            return [self.counts[bucket],window]
        def close(self):self.closed=True
    out=root/('redis-recovery-'+uuid.uuid4().hex);out.mkdir()
    try:
        s=store();reserve(s,aid,apid,'one')
        before=s.snapshot(aid)['accounted_usd']
        check(s.reserve(aid,apid,'one',model,q['reserved_usd'],q['tokens'],payload(apid)) is not None,'Identical reservation retry reuses committed task')
        check(s.snapshot(aid)['accounted_usd']==before,'Duplicate retry does not charge twice')
        check(denied(lambda:reserve(s,bid,bpid,'one'),404),'Other user cannot reuse private task identity')
        check(denied(lambda:reserve(s,bid,apid,'foreign'),404),'Real project ownership rejects foreign reservation')
        p=payload(apid);p['request']['message']='different'
        check(denied(lambda:s.reserve(aid,apid,'one',model,q['reserved_usd'],q['tokens'],p),409),'Changed request identity rejected')
        s.settle(aid,'one',0,dict(prompt_tokens=10,completion_tokens=5,total_tokens=15),p)
        settled=s.snapshot(aid)['accounted_usd'];s.settle(aid,'one',0,None,p)
        check(settled==s.snapshot(aid)['accounted_usd'] and settled<before,'Exactly-once reported estimate settlement survives duplicate unknown callback')
        s.finish(aid,'one',{**payload(apid),'status':'SUCCEEDED'})
        check(s.history(aid,apid)[0]['requests'][0]['state']=='REPORTED_ESTIMATE','Stale finish cannot overwrite settled request accounting')
        check(s.history(bid)==[],'Other user history excludes private tasks')
        p=payload(bpid);reserve(s,bid,bpid,'unknown');s.settle(bid,'unknown',0,None,p)
        held=s.snapshot(bid)['accounted_usd']
        check(s.snapshot(bid)['accounting_blocked'] and denied(lambda:reserve(s,aid,apid,'blocked'),503),'Unknown provider usage retains hold and blocks new spending')
        row=s.begin_recovery('b'*40,'synthetic-reviewed-operator','a'*64)
        check(s.read_record()['unresolved_reservations']==1,'Committed recovery reads actual unresolved SQL operations')
        check(denied(lambda:s.review_hold(bid,'unknown','unapproved','a'*64)),'Unapproved reconciliation rejected')
        s.review_hold(bid,'unknown','synthetic-reviewed-operator','a'*64)
        check(s.snapshot(bid)['accounted_usd']==held and not s.snapshot(bid)['accounting_blocked'],'Audited conservative-hold review never refunds or clears charges')
        reserve(s,aid,apid,'interrupted');clock[0]+=301
        total=s.snapshot(aid)['accounted_usd']
        check(s.snapshot(aid)['accounting_blocked'],'Expired task blocks spending before reconciliation')
        check(s.reconcile_interrupted(1)==1 and s.reconcile_interrupted(1)==0,'Bounded interruption reconciliation is idempotent')
        check(s.snapshot(aid)['accounted_usd']==total,'Interruption never clears financial/token reservation')
        s.review_hold(aid,'interrupted','synthetic-reviewed-operator','a'*64)
        redis=FakeRedis()
        check(denied(lambda:s.admit(redis,'synthetic-reviewed-operator','a'*64)),'Recovery cannot bypass maximum-window cooldown')
        clock[0]=row['not_before']+1
        admitted=s.admit(redis,'synthetic-reviewed-operator','a'*64)
        gate=RedisRecoveryGate(redis,s.read_record,lambda:clock[0]);limiter=SharedLimiter(redis,s.namespace,gate)
        check(admitted['status']=='ADMITTED' and gate()['admitted'],'MOCK Redis durability binds to independently committed SQL admission')
        check(limiter.increment('owner-A',60)==1 and limiter.increment('owner-B',60)==1 and limiter.increment('owner-A',60)==2,'MOCK Redis limits isolate users and retain counters')
        redis.run='c'*40
        check(denied(gate) and denied(lambda:limiter.increment('owner-A',60),503),'MOCK Redis restart rejects old SQL identity')
        redis.run='b'*40;redis.down=True
        check(denied(gate),'MOCK Redis outage fails closed');redis.down=False;redis.aof='no'
        check(denied(gate),'MOCK missing AOF rejected');redis.aof='yes';redis.ack=[0,0]
        check(denied(gate),'MOCK missing durable write acknowledgement rejected');redis.ack=[1,0]
        clock[0]=admitted['expires_at']
        check(denied(gate),'Expired SQL admission rejected')
        clock[0]+=1
        old_epoch=admitted['epoch'];s.begin_recovery('b'*40,'synthetic-reviewed-operator','a'*64)
        clock[0]+=3601;s.admit(redis,'synthetic-reviewed-operator','a'*64)
        check(s.read_record()['epoch']==old_epoch and limiter.increment('owner-A',60)==3,'Readmission preserves epoch and does not reset existing counters')
        reopened=SQLRecoveryStore(sessions,s.namespace,s.limits,schema=schema,authorize=authorize,clock=lambda:clock[0])
        check(reopened.read_record()['epoch']==old_epoch and reopened.snapshot(aid)['accounted_usd']==s.snapshot(aid)['accounted_usd'],
              'Reconstructed SQL backend reads committed epochs and retained financial holds in fresh sessions')
        reserve(reopened,aid,apid,'admitted-reservation')
        check(reopened.history(aid,apid)[-1]['status']=='RUNNING','Committed unexpired recovery admission permits an authorized SQL reservation')
        redis.closed=False
        wrapped=SQLBackedLimiter(s,'rediss://synthetic-redis.invalid:6379/0',client_factory=lambda **options:redis)
        with patch('time.time',side_effect=lambda:clock[0]):
            check(wrapped.increment('runtime-wrapper',60)==1 and redis.closed,'Runtime composition reads committed SQL and closes its dedicated MOCK Redis connection')
        check(denied(lambda:client_options('rediss://synthetic.invalid/0?ssl_cert_reqs=none'),503),'TLS URL query cannot disable certificate checks')
        check(denied(lambda:client_options('redis://127.0.0.1/0'),503),'Protected runtime rejects plaintext Redis')
        with patch.object(gate,'read_record',side_effect=OSError('MOCK SQL outage')):
            check(denied(gate),'MOCK SQL outage fails closed')
        r=store(budget=q['reserved_usd'])
        def compete(args):
            user,scope,key=args
            try:reserve(r,user,scope,key);return 200
            except HTTPException as e:return e.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(compete,[(aid,apid,'race-a'),(bid,bpid,'race-b')]))
        check(sorted(statuses)==[200,429],'Real PostgreSQL concurrent reservations cannot overspend shared allowance')
        check(r.snapshot(aid)['accounted_usd']==q['reserved_usd'],'Concurrent reservation charges exactly once')
        continuation=store();reserve(continuation,aid,apid,'continue')
        task=payload(apid);continuation.settle(aid,'continue',0,dict(prompt_tokens=10,completion_tokens=5),task)
        continuation.finish(aid,'continue',{**task,'status':'RUNNING','reply':'SYNTHETIC progress'})
        check(continuation.history(aid,apid)[0]['status']=='RUNNING','Existing RUNNING tool-progress checkpoints remain supported')
        def next_request(_):
            try:continuation.reserve_next(aid,'continue',deepcopy(q),deepcopy(task));return 200
            except HTTPException as e:return e.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(next_request,range(2)))
        check(sorted(statuses)==[200,409] and len(continuation.history(aid,apid)[0]['requests'])==2,'Concurrent continuation retries reserve exactly one second request')
        stale_task=deepcopy(task)
        continuation.settle(aid,'continue',1,dict(prompt_tokens=10,completion_tokens=5),task)
        settled_total=continuation.snapshot(aid)['accounted_usd']
        continuation.settle(aid,'continue',1,None,stale_task)
        check(continuation.snapshot(aid)['accounted_usd']==settled_total,'Duplicate continuation settlement does not charge/refund twice')
        failed=store()
        from contextlib import contextmanager
        @contextmanager
        def failing_sessions():
            with sessions() as db:
                with patch.object(db,'commit',side_effect=OSError('MOCK commit failure')):yield db
        original=failed.sessions;failed.sessions=failing_sessions
        try:
            try:reserve(failed,aid,apid,'uncommitted');failed_safely=False
            except OSError:failed_safely=True
        finally:failed.sessions=original
        check(failed_safely and failed.history(aid)==[] and failed.snapshot(aid)['accounted_usd']==0,'Real SQL reservation rolls back on injected commit failure with no acknowledged charge')
        required=store(admission=True)
        check(denied(lambda:reserve(required,aid,apid,'not-admitted'),503),'Missing committed SQL admission rejects spending')
        ns=store();reserve(ns,aid,apid,'not-sent')
        check(denied(lambda:ns.settle(aid,'not-sent',0,None,payload(apid),not_sent=True),503),'Caller not-sent boolean cannot refund protected spending')
        # Original HTTP history endpoint; only the storage composition is
        # replaced. Identity/JWT/ownership remain real; inference stays OFF.
        import uvicorn,httpx
        from app.api.routes import site_assistant
        from app.core.security import create_access_token
        app=FastAPI();app.include_router(site_assistant.router)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8059,proxy_headers=False,access_log=False,log_level='error'))
        def serve():asyncio.run(server.serve(),loop_factory=asyncio.SelectorEventLoop)
        thread=threading.Thread(target=serve,daemon=True)
        with patch.object(site_store,'history',side_effect=s.history):
            thread.start()
            try:
                for _ in range(100):
                    if server.started:break
                    time.sleep(.02)
                with httpx.Client(base_url='http://127.0.0.1:8059',trust_env=False,timeout=5) as client:
                    headers={'Authorization':'Bearer '+create_access_token(aid)}
                    response=client.get('/api/assistant/history',params={'project_id':apid},headers=headers)
                    check(response.status_code==200 and len(response.json()['tasks'])>=1,'Real HTTP original assistant history reads durable SQL state')
                    foreign={'Authorization':'Bearer '+create_access_token(bid)}
                    check(client.get('/api/assistant/history',params={'project_id':apid},headers=foreign).status_code==404,'Real HTTP cross-user history/project denied')
                    check(client.get('/api/assistant/history').status_code==401,'Real HTTP history requires existing JWT identity')
            finally:server.should_exit=True;thread.join(10)
        check(not thread.is_alive(),'Temporary HTTP listener stopped; normal sites unchanged')
    except BaseException as e:
        checks.append(dict(name='Unexpected failure '+type(e).__name__,pass_=False));raise
    finally:
        result=dict(scope='Real disposable PostgreSQL migration + SQL accounting + original HTTP history; Redis MOCKED ONLY',schema=schema,checks=checks,passed=sum(x['pass_'] for x in checks),failed=sum(not x['pass_'] for x in checks),genuine_redis_qualified=False)
        (out/'results.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='checks'}))
