"""Native acceptance tests. No fake Redis, SQL driver or Linux storage adapter."""
import hashlib,json,os,runpy,signal,ssl,stat,subprocess,sys,time,uuid
from pathlib import Path

def denied(call,exception):
    try:call()
    except exception:return
    raise AssertionError('Expected refusal')

def wait_until(deadline,t,label):
    # Real wall-clock cooldown/lease aging; never change clocks or SQL timestamps.
    while time.time()<deadline:
        t.write_json('progress.json',dict(phase=label,remaining_seconds=max(0,int(deadline-time.time())),timestamp=time.time()))
        time.sleep(min(30,max(.01,deadline-time.time())))

def worker_args(t,action,*extra):
    return [sys.executable,'-I','-B',str(Path(__file__).with_name('worker.py')),'--context',str(t.context),'--action',action,*extra]

def native_files(t):
    from app.services.private_local import PrivateLocal,PrivateFileError
    root=t.work/'native';root.mkdir(mode=0o700)
    calls=[]
    def authorize(project,db,user):
        calls.append((project,user))
        if (project,user)!=(1,1):raise PermissionError('Synthetic owner only')
    s=PrivateLocal(str(root),'struvocivil_native_trial',authorize)
    denied(lambda:s.write(None,2,1,'projects/1/denied',b'SYNTHETIC'),PermissionError)
    assert not list(root.iterdir())
    key='projects/1/model';data=b'SYNTHETIC native Linux payload'
    receipt=s.write(None,1,1,key,data);path=root/s.namespace/key
    assert path.stat().st_uid==os.geteuid() and stat.S_IMODE(path.stat().st_mode)==0o600
    for parent in [path.parent,*list(path.parents)[:4]]:
        assert stat.S_IMODE(parent.stat().st_mode)==0o700
    assert s.read(None,1,1,key,receipt['generation'],receipt['sha256'])==data
    denied(lambda:s.write(None,1,1,key,b'overwrite'),PrivateFileError)
    path.chmod(0o644);denied(lambda:s.read(None,1,1,key,receipt['generation'],receipt['sha256']),PrivateFileError);path.chmod(0o600)
    link=path.with_name('hardlink');os.link(path,link)
    denied(lambda:s.read(None,1,1,key,receipt['generation'],receipt['sha256']),PrivateFileError);link.unlink()
    path.unlink();path.symlink_to(root/'outside')
    denied(lambda:s.read(None,1,1,key,receipt['generation'],receipt['sha256']),PrivateFileError);path.unlink()
    path.parent.rename(path.parent.with_name('original'))
    path.parent.symlink_to(path.parent.with_name('original'),target_is_directory=True)
    denied(lambda:s.write(None,1,1,key,data),PrivateFileError)
    path.parent.unlink();path.parent.with_name('original').rename(path.parent)
    os.mkfifo(path,0o600)
    denied(lambda:s.read(None,1,1,key,receipt['generation'],receipt['sha256']),PrivateFileError);path.unlink()
    root.chmod(0o755);denied(lambda:s.write(None,1,1,key,data),PrivateFileError);root.chmod(0o700)
    # Trace successful native file and directory fsync; inject real syscall
    # errors into separate children, not Python os/PrivateLocal mocks.
    traces=[]
    parent=t.work/'native-worker/struvocivil_native_worker/projects/1'
    parent.mkdir(mode=0o700,parents=True)
    for p in [parent,parent.parent,parent.parent.parent,parent.parent.parent.parent]:p.chmod(0o700)
    for case,inject,limit in [('success',None,False),('short-write',None,True),('fsync-error','fsync:error=EIO:when=1',False),('disk-full','write:error=ENOSPC:when=1',False)]:
        path=parent/'result'
        if path.exists():path.unlink()
        trace=t.work/('strace-'+case+'.log')
        argv=['/usr/bin/strace','-f','-yy','-e','trace=openat,write,fsync','-o',str(trace)]
        if inject:argv+=['-e','inject='+inject]
        argv+=worker_args(t,'native-write')+(['--limit-file'] if limit else [])
        result=t.command(argv)
        message=json.loads(result.stdout.splitlines()[-1])
        assert message['status']==('PUBLISHED' if case=='success' else 'REFUSED')
        if case=='success':
            lines=[line for line in trace.read_text().splitlines() if 'fsync(' in line and str(parent) in line and '= 0' in line]
            assert len(lines)>=2 and any('/result>' in line for line in lines)
        if case=='short-write':assert path.stat().st_size==1
        if inject:assert 'INJECTED' in trace.read_text()
        traces.append(dict(case=case,status=message['status'],trace=trace.name,worker=True))
    return dict(native_permissions='0700/0600',dir_fd_nofollow=True,symlink_hardlink_fifo_refused=True,traces=traces)

def postgres_domain(t):
    import sqlalchemy as sa
    from app.services.geospatial.crs import wgs84_to_project,project_to_wgs84,estimate_utm_epsg
    from app.services.calculations.cost import build_line_items,cost_summary
    from app.services.calculations.timeline import estimate_months
    from app.db.models import RateItem,Project
    owner,project=t.identities[0]
    lng,lat=77.5946,12.9716;epsg=estimate_utm_epsg(lng,lat)
    east,north=wgs84_to_project(lng,lat,epsg)
    with t.sessions() as db:
        coords=db.execute(sa.text('SELECT ST_X(p),ST_Y(p) FROM (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(:x,:y),4326),:srid) p) s'),dict(x=lng,y=lat,srid=epsg)).one()
        assert abs(coords[0]-east)<.01 and abs(coords[1]-north)<.01
        restored=project_to_wgs84(east,north,epsg);assert abs(restored[0]-lng)<1e-8 and abs(restored[1]-lat)<1e-8
        db.add(RateItem(item_code='SYNTHETIC-CONC',item_name='Synthetic concrete',unit='m3',rate=5000,currency='INR',region='synthetic'))
        db.commit();rate=db.query(RateItem).filter_by(item_code='SYNTHETIC-CONC').one()
        items=build_line_items([dict(item_code=rate.item_code,item_name=rate.item_name,category='structure',quantity=100,unit='m3',assumption='SYNTHETIC')],{rate.item_code:rate})
        assert items[0]['amount']==500000 if 'amount' in items[0] else items[0]['quantity']*items[0]['rate']==500000
        totals=cost_summary(items);assert totals['total_low']<totals['total_medium']<totals['total_high']
        assert db.get(Project,project).user_id==owner
    duration=estimate_months('flyover',500);assert duration['estimated_months_low']<duration['estimated_months_medium']<duration['estimated_months_high']
    # libpq must actually negotiate TLS; bad CA and hostname must be rejected.
    with t.sessions() as db:
        assert db.execute(sa.text('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()')).scalar_one() is True
    import psycopg2
    from sqlalchemy.engine import make_url
    url=make_url(t.url('app'));parameters=dict(host='127.0.0.1',port=t.pg_port,dbname=t.db,user=url.username,password=url.password,connect_timeout=3)
    denied(lambda:psycopg2.connect(**parameters,sslmode='disable'),psycopg2.OperationalError)
    denied(lambda:psycopg2.connect(**parameters,sslmode='verify-full',sslrootcert=str(t.work/'wrong-ca.crt')),psycopg2.OperationalError)
    denied(lambda:psycopg2.connect(**{**parameters,'host':'wrong.invalid','hostaddr':'127.0.0.1'},sslmode='verify-full',sslrootcert=str(t.work/'ca.crt')),psycopg2.OperationalError)
    return dict(postgis_version=t.versions['postgis'],utm_epsg=epsg,sql_vs_pyproj_tolerance_m=.01,synthetic_cost_and_timeline=True,
        accounting=postgres_accounting(t),libpq_tls_negative_checks=True,solver_calls=0)

def postgres_accounting(t):
    from database import make_store
    from fastapi import HTTPException
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session,sessionmaker
    from app.db.session import engine
    a,pa=t.identities[0];b,pb=t.identities[1];checks=[]
    def fresh():return make_store(t,'struvocivil_account_'+uuid.uuid4().hex[:16],require_admission=False)
    quote=dict(state='RESERVED',model='zai-org/GLM-5.3-Flash',reserved_usd=.1,tokens=1000,input_token_bound=500,output_token_cap=500)
    def payload():return dict(status='RUNNING',request={'message':'SYNTHETIC'},requests=[dict(quote)],reserved_usd=.1)
    def reserve(s,owner=a,scope=pa,key='one'):return s.reserve(owner,scope,key,quote['model'],.1,1000,payload())
    def http_refused(call,code):
        try:call()
        except HTTPException as exc:assert exc.status_code==code;return
        raise AssertionError('Expected HTTP refusal')
    for usage,state in [(None,'USAGE_UNKNOWN'),({'prompt_tokens':10,'completion_tokens':5},'REPORTED_ESTIMATE'),({'prompt_tokens':10000000,'completion_tokens':1},'BOUND_EXCEEDED')]:
        s=fresh();reserve(s);reserve(s);assert s.snapshot(a)['accounted_usd']==.1
        http_refused(lambda:reserve(s,b,pa,'foreign'),404);http_refused(lambda:s.finish(b,'one',{'status':'FAILED'}),404)
        changed=payload();changed['request']['message']='changed'
        http_refused(lambda:s.reserve(a,pa,'one',quote['model'],.1,1000,changed),409)
        value=payload();s.settle(a,'one',0,usage,value);snapshot=s.snapshot(a);s.settle(a,'one',0,None,value)
        assert snapshot==s.snapshot(a) and s.history(b,pb)==[]
        s.finish(a,'one',{**payload(),'status':'FAILED'})
        assert s.history(a,pa)[0]['requests'][0]['state']==state
        if state!='REPORTED_ESTIMATE':
            assert snapshot['accounted_usd']>=.1 and snapshot['accounting_blocked']
            http_refused(lambda:reserve(s,b,pb,'blocked'),503)
        else:assert 0<snapshot['accounted_usd']<.1
        checks.append(state+' idempotency/ownership/request binding/conservative settlement')
    s=fresh();s.limits['budget_usd']=.15
    def compete(pair):
        owner,scope,key=pair
        try:reserve(s,owner,scope,key);return 200
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(compete,[(a,pa,'one'),(b,pb,'two')]))
    assert sorted(codes)==[200,429] and s.snapshot(a)['accounted_usd']==.1
    checks.append('real concurrent global budget lock')
    s=fresh()
    with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(compete,[(a,pa,'same-one'),(a,pa,'same-two')]))
    assert sorted(codes)==[200,429] and s.snapshot(a)['active_user']==1
    checks.append('real concurrent per-user reservation lock')
    s=fresh();original=s.sessions
    class InterruptedCommit(Session):
        def commit(self):raise RuntimeError('SYNTHETIC commit interruption')
    s.sessions=sessionmaker(bind=engine,class_=InterruptedCommit)
    denied(lambda:reserve(s),RuntimeError);s.sessions=original
    assert s.history(a)==[] and s.snapshot(a)['accounted_usd']==0
    checks.append('genuine SQL transaction rollback on injected commit failure')
    return checks

def application_http(t):
    from app.services.private_local import PrivateLocal
    from app.api.routes import files,model_revisions,exports
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    native=PrivateLocal(str(t.app_root/'private-files'),'struvocivil_private',files.get_owned_project)
    class FailureBoundary:
        # Only faults are injected. All successful I/O and integrity checks go
        # through the unmodified native production adapter.
        fault=None
        def path(self,key):return t.app_root/'private-files'/native.namespace/key
        def write(self,db,user,project,key,data):
            returned=native.write(db,user,project,key,data[:1] if self.fault=='partial' else data)
            if self.fault in {'partial','after_write'}:raise OSError('SYNTHETIC boundary interruption')
            if self.fault=='receipt':returned['sha256']='0'*64
            return returned
        def read(self,*args):return native.read(*args)
    boundary=FailureBoundary();checks=[]
    def check(value,name):
        checks.append(dict(name=name,passed=bool(value)))
        if not value:raise AssertionError(name)
    app=FastAPI();app.include_router(files.router);app.include_router(model_revisions.router);app.include_router(exports.router)
    try:
        with TestClient(app) as client:
            runpy.run_path(str(t.root/'scripts/private_generated_checks.py'))['run'](client,boundary,check)
            runpy.run_path(str(t.root/'scripts/postcommit_checks.py'))['run'](client,boundary,check,t.work)
    finally:t.write_json('application-http-checks.json',checks)
    return dict(assertions=len(checks),native_storage=True,identity='Synthetic JWT; original database ownership enforcement',faults='Explicit interruption only; no Redis/SQL/native adapter replacement')

def process_recovery(t):
    cases=[];stale=[]
    for phase in ('accounting-uncommitted','accounting-committed','file-uncommitted','file-pending','file-partial','file-complete'):
        case=uuid.uuid4().hex[:16]
        child=t.spawn(worker_args(t,'stage','--phase',phase,'--case',case),'worker-'+case)
        ready=t.work/('ready-'+case+'.json')
        deadline=time.monotonic()+90
        while not ready.exists():
            if child.poll() is not None or time.monotonic()>deadline:raise RuntimeError('Worker did not reach durable phase marker')
            time.sleep(.05)
        receipt=json.loads(ready.read_text());assert receipt['pid']==child.pid
        t.owner.kill(child);child.wait(timeout=15);assert child.returncode==-signal.SIGKILL; t.owner.release(child)
        row=dict(case=case,phase=phase,terminated_pid=child.pid,signal='SIGKILL',marker=ready.name)
        if phase=='accounting-committed':stale.append((row,time.time()+301));continue
        result=t.command(worker_args(t,'verify','--phase',phase,'--case',case))
        answer=json.loads(result.stdout.splitlines()[-1]);assert answer['status']=='PASS' and answer['pid']!=child.pid
        cases.append({**row,'verifier_pid':answer['pid'],'result':'PASS'})
    for row,deadline in stale:
        wait_until(deadline,t,'real accounting stale lease')
        result=t.command(worker_args(t,'verify','--phase',row['phase'],'--case',row['case']))
        answer=json.loads(result.stdout.splitlines()[-1]);assert answer['status']=='PASS' and answer['pid']!=row['terminated_pid']
        cases.append({**row,'verifier_pid':answer['pid'],'result':'PASS'})
    t.write_json('process-recovery-checks.json',cases);return cases

def redis_runtime(t):
    from app.services.redis_recovery_gate import RedisRecoveryGate,RecoveryUnavailable
    from app.services.shared_limiter import SharedLimiter,SQLBackedLimiter
    from fastapi import HTTPException
    from redis.exceptions import RedisError
    import sqlalchemy as sa
    from database import make_store
    checks=[]
    def check(value,name):
        checks.append(dict(name=name,passed=bool(value),timestamp=time.time()))
        if not value:raise AssertionError(name)
        t.write_json('redis-runtime-checks.json',checks)
    actor='synthetic-reviewed-operator';evidence=t.review_evidence;s=t.store;r=t.redis()
    assert r.info('server')['redis_version']=='7.4.8'
    denied(lambda:s.admit(r,actor,evidence),RecoveryUnavailable)
    check(s.read_record()['status']=='REVIEW','Real cooldown denies early admission')
    denied(lambda:t.redis(password='synthetic-wrong').ping(),RedisError)
    denied(lambda:t.redis(ssl_ca_certs=str(t.work/'wrong-ca.crt')).ping(),RedisError)
    context=ssl.create_default_context(cafile=str(t.work/'ca.crt'))
    import socket
    def wrong_hostname():
        with socket.create_connection(('127.0.0.1',t.redis_port),timeout=3) as raw:
            with context.wrap_socket(raw,server_hostname='wrong.invalid'):pass
    denied(wrong_hostname,ssl.SSLCertVerificationError)
    denied(lambda:r.execute_command('FLUSHALL'),RedisError)
    denied(lambda:r.execute_command('CONFIG','SET','appendfsync','no'),RedisError)
    denied(lambda:r.set('foreign-namespace','x'),RedisError)
    check(True,'Real Redis password, CA, hostname and scoped ACL refusals')
    wait_until(t.review['not_before']+.1,t,'real initial recovery cooldown')
    admitted=s.admit(r,actor,evidence)
    check(admitted['status']=='ADMITTED','SQLRecoveryStore.admit with genuine Redis WAITAOF and committed SQL')
    noack=t.redis(username='noack')
    try:
        denied(lambda:RedisRecoveryGate(noack,s.read_record,time.time)(),RecoveryUnavailable)
        check(True,'Genuine server denial of WAITAOF fails closed; no fabricated acknowledgement')
    finally:noack.close()
    gate=RedisRecoveryGate(r,s.read_record,time.time);limiter=SharedLimiter(r,s.namespace,gate)
    client_id=r.client_id();assert client_id>0
    check(limiter.increment('synthetic-account-A',3600)==1 and r.client_id()==client_id,'Genuine EVAL and pre/post WAITAOF stay on one dedicated connection')
    check(limiter.increment('synthetic-account-A',3600)==2 and limiter.increment('synthetic-account-B',3600)==1,'Real atomic per-user counter isolation')
    bucket='{'+s.namespace+'}:rl:'+hashlib.sha256(b'synthetic-account-A').hexdigest()
    check(0<=r.ttl(bucket)<=3600,'EVAL establishes bounded TTL')
    epoch_key='{'+s.namespace+'}:recovery-epoch';epoch=admitted['epoch']
    r.set(epoch_key,'b'*64)
    denied(lambda:limiter.increment('synthetic-account-A',60),HTTPException)
    check(r.get(bucket)=='2','Epoch mismatch cannot increment or reset an existing counter')
    r.set(epoch_key,epoch);r.execute_command('WAITAOF',1,0,5000)
    denied(lambda:RedisRecoveryGate(t.redis(single_connection_client=False),s.read_record,time.time)(),RecoveryUnavailable)
    # Production SQLBackedLimiter constructor/client, TLS CA through the
    # dedicated process trust file. No injected client factory or fake Redis.
    bridge=SQLBackedLimiter(s,'rediss://trial:'+t.redis_password+'@127.0.0.1:'+str(t.redis_port)+'/0')
    check(bridge.increment('synthetic-bridge',3600)==1,'SQLBackedLimiter default real TLS client is accepted')
    # A separate real namespace retains unknown accounting and blocks admission.
    held=t.held_store
    owner,project=t.identities[0]
    quote=dict(state='RESERVED',model='zai-org/GLM-5.3-Flash',reserved_usd=.1,tokens=1000,input_token_bound=500,output_token_cap=500)
    payload=dict(status='RUNNING',request={'message':'SYNTHETIC no provider call'},requests=[quote],reserved_usd=.1)
    import copy
    reservation_template=copy.deepcopy(payload)
    admitted_payload=copy.deepcopy(payload)
    s.reserve(owner,project,'admitted-business-task',quote['model'],.1,1000,admitted_payload)
    s.settle(owner,'admitted-business-task',0,{'prompt_tokens':10,'completion_tokens':5},admitted_payload)
    s.finish(owner,'admitted-business-task',{'status':'SUCCEEDED'})
    check(0<s.snapshot(owner)['accounted_usd']<.1 and not s.snapshot(owner)['accounting_blocked'],'Actual admitted Redis/SQL composition permits conservatively settled synthetic reservation')
    held.reserve(owner,project,'synthetic-hold',quote['model'],.1,1000,payload)
    held.settle(owner,'synthetic-hold',0,None,payload)
    assert time.time()>=held.read_record()['not_before']
    denied(lambda:held.admit(r,actor,evidence),RecoveryUnavailable)
    check(held.snapshot(owner)['accounting_blocked'] and held.snapshot(owner)['accounted_usd']==.1,'Genuine SQL unknown hold prevents recovery/spending')
    denied(lambda:held.review_hold(owner,'synthetic-hold','unapproved-synthetic-actor',evidence),RecoveryUnavailable)
    held.review_hold(owner,'synthetic-hold',actor,evidence)
    check(not held.snapshot(owner)['accounting_blocked'] and held.snapshot(owner)['accounted_usd']==.1,'Distinct operator SQL login reviews hold without refund')
    sentinel='{'+s.namespace+'}:survives-sigkill';r.set(sentinel,'synthetic-durable-marker')
    check(r.execute_command('WAITAOF',1,0,5000)==[1,0],'Real same-connection local AOF acknowledgement; no replica claim')
    before_run=r.info('server')['run_id'];r.close()
    child=t.redis_process;t.owner.kill(child);child.wait(timeout=15)
    assert child.returncode==-signal.SIGKILL; t.owner.release(child)
    denied(lambda:bridge.increment('synthetic-bridge',3600),HTTPException)
    check(True,'Actual owned Redis outage returns HTTP 503 without memory fallback')
    t.start_redis();r=t.redis()
    try:
        after_run=r.info('server')['run_id']
        check(after_run!=before_run and r.get(sentinel)=='synthetic-durable-marker' and r.get(bucket)=='2','Actual Redis SIGKILL/restart restores AOF counters and changes run ID')
        denied(lambda:RedisRecoveryGate(r,s.read_record,time.time)(),RecoveryUnavailable)
        denied(lambda:bridge.increment('synthetic-bridge',3600),HTTPException)
        t.write_json('restart-review-evidence.json',dict(old_redis_run_id=before_run,new_redis_run_id=after_run,
            retained_sentinel=r.get(sentinel),namespace=s.namespace,terminated_pid=child.pid,timestamp=time.time()))
        evidence=hashlib.sha256((t.work/'restart-review-evidence.json').read_bytes()).hexdigest()
        review=s.begin_recovery(after_run,actor,evidence)
        check(review['epoch']==epoch and review['status']=='REVIEW','Restart recovery preserves epoch; no flush/reset')
        wait_until(review['not_before']+.1,t,'real restart recovery cooldown')
        check(s.admit(r,actor,evidence)['status']=='ADMITTED' and r.get(sentinel)=='synthetic-durable-marker','Operator re-admission after actual cooldown retains persistent epoch/data')
        check(bridge.increment('synthetic-bridge-after-recovery',60)==1,'Real limiter resumes only after committed reviewed recovery')
        wait_until(s.read_record()['expires_at']+.1,t,'real admitted lease expiry')
        denied(lambda:RedisRecoveryGate(r,s.read_record,time.time)(),RecoveryUnavailable)
        try:s.reserve(owner,project,'after-expiry',quote['model'],.1,1000,copy.deepcopy(reservation_template))
        except HTTPException as exc:check(exc.status_code==503,'Actual admission expiry blocks SQL spending')
        else:raise AssertionError('Expired admission allowed reservation')
        return dict(assertions=len(checks),redis_version='7.4.8',real_clock=True,real_restart_pid=child.pid,
            pending_extended_checks=['replication and power loss; outside single-node acceptance'])
    finally:r.close()

def execute(name,t):
    if name=='native-files':return native_files(t)
    if name=='migration-chain':
        from database import migration_chain
        return migration_chain(t)
    if name=='postgres-domain':return postgres_domain(t)
    if name=='postgres-roles':
        from database import role_checks
        return role_checks(t)
    if name=='application-http':return application_http(t)
    if name=='process-recovery':return process_recovery(t)
    if name=='redis-runtime':return redis_runtime(t)
    raise ValueError(name)
