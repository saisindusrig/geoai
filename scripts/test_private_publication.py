"""Bounded original-router HTTP + disposable PostgreSQL publication checks.

Windows file fixture ONLY: not qualification of PrivateLocal's Linux syscall
boundary. No identity, authorization, session or publication-service mocks.
Run with backend/.venv/Scripts/python.exe -I -S -B.
"""
import os,sys,json,re,hashlib,uuid,socket,threading,time,stat
from pathlib import Path
REPO=Path(__file__).resolve().parents[1]
ROOT=REPO/'.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47'
config=json.loads((ROOT/'postgres-runtime.json').read_text())
url=config['database_url']
if not re.fullmatch(r'postgresql\+psycopg2://struvocivil_app_20261027b0000001:[a-f0-9]{64}@127\.0\.0\.1:5547/struvocivil_20261027b0000001_restore_20261027203523_749b47',url):
    raise RuntimeError('Exact disposable PostgreSQL selector required')
system=os.environ['SystemRoot']
os.environ.clear()
os.environ.update(SystemRoot=system,WINDIR=system,ENVIRONMENT='development',DATABASE_URL=url,
 LOCAL_SYNTHETIC_DATA_ROOT=str(ROOT),LOCAL_STORAGE_DIR=str(ROOT/'private-files'),ASSISTANT_HISTORY_DB=str(ROOT/'assistant.sqlite'),
 AUTH_REQUIRE_JWT='true',FIREBASE_AUTH_ENABLED='false',APP_SECRET=uuid.uuid4().hex+uuid.uuid4().hex,
 USE_ARQ_WORKER='false',GEOAI_OFFLINE_PLATFORM_DEMO='false',ASSISTANT_INFERENCE_APPROVED='false',ENGINEERING_AI_BUDGET_APPROVED='false',
 USAGE_LIMITS_ENABLED='false',RATE_LIMITING_ENABLED='false',PYTHONDONTWRITEBYTECODE='1')
SITE=REPO/'backend/.venv/Lib/site-packages'
sys.path[:0]=[str(REPO/'backend'),str(SITE)]
sys.dont_write_bytecode=True
ipc=threading.local();pair=socket.socketpair
def socketpair(*a,**k):
    ipc.owned=True
    try:return pair(*a,**k)
    finally:ipc.owned=False
socket.socketpair=socketpair
def audit(event,args):
    if event=='sqlite3.connect' or event in {'subprocess.Popen','os.system','os.posix_spawn'}:raise PermissionError('No SQLite or child execution')
    if event=='open' and not isinstance(args[0],int):
        p=Path(args[0]).absolute()
        allowed=(p.is_relative_to(ROOT) or p.is_relative_to(SITE) or p.is_relative_to(Path(sys.base_prefix)) or
                 p.is_relative_to(REPO/'backend/app') and p.suffix in {'.py','.pyc'} or
                 p==REPO/'backend/app/core/asset-types.json' or
                 p==REPO/'scripts/private_generated_checks.py' or
                 p==REPO/'scripts/postcommit_checks.py' or
                 p==REPO/'scripts/check_sql_recovery.py' or
                 p==REPO/'backend/alembic/versions/013_durable_recovery.py' or
                 p==REPO/'.local-development/synthetic_20261027b0000001/postgres-admin.json' or
                 p.is_relative_to(Path(system)/'Fonts') and p.suffix.lower() in {'.ttf','.ttc','.otf'})
        write=bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        if p.name.startswith('.env') or not allowed or write and not p.is_relative_to(ROOT):raise PermissionError('Outside admitted test scope')
    if event in {'socket.bind','socket.connect'}:
        addr=args[1]
        if addr==('127.0.0.1',8059):return
        if getattr(ipc,'owned',False) and addr[0] in {'127.0.0.1','::1'} and (event=='socket.connect' or addr[1]==0):return
        raise PermissionError('Only test HTTP loopback admitted')
sys.addaudithook(audit)
from app.api.routes import files
from app.db.session import SessionLocal,engine
from app.db.models import User,ModelRevision,GeneratedFile
from app.core.security import create_access_token
from app.services.private_local import PrivateFileError
from app.services import private_publication as publication
from fastapi import FastAPI
import uvicorn,httpx
from sqlalchemy import text

if '--sql-recovery' in sys.argv:
    import runpy
    runpy.run_path(str(REPO/'scripts/check_sql_recovery.py'))['run'](REPO,ROOT,engine,SessionLocal)
    engine.dispose();raise SystemExit(0)

if '--pdf-records-only' in sys.argv:
    # Exactly two already-generated synthetic PDFs, no export/quota request.
    review_root=ROOT/'private-publication-1d7c9336c83b46adb6caae1e31c45963'
    keys=[f'projects/16/private/{x}/model.pdf' for x in ('b48bdb069f50456d83994a9d63e05900','e46578fd5a46498daf23b3601c47805a')]
    expected=[]
    with SessionLocal() as db:
        from app.db.models import Project
        project=db.get(Project,16)
        if not project or not project.name.startswith('SYNTHETIC generated files '):raise RuntimeError('Synthetic PDF ownership scope mismatch')
        for key in keys:
            row=db.query(GeneratedFile).filter_by(project_id=16,file_url='/files/'+key).one()
            publication.validate_receipt(row,16,key)
            revision=publication.generated_binding(db,row.metadata_json['owner_user_id'],16,row.design_scenario_id,row.model_revision_id,row.metadata_json['document_sha256'])
            raw=(review_root/key).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=row.metadata_json['sha256']:raise RuntimeError('Synthetic PDF bytes mismatch')
            expected.append(dict(path=str(review_root/key),sha256=row.metadata_json['sha256'],document_sha256=row.metadata_json['document_sha256'],project_id=16,scenario_id=row.design_scenario_id,revision_id=row.model_revision_id))
    out=review_root/'pdf-review';out.mkdir(exist_ok=True)
    (out/'expected.json').write_text(json.dumps(expected,indent=2));engine.dispose()
    print(json.dumps({'read_only_pdf_binding_checks':len(expected),'expected':str(out/'expected.json')}));raise SystemExit(0)

run=ROOT/('private-publication-'+uuid.uuid4().hex);run.mkdir()
os.environ.update(USERPROFILE=str(run),HOME=str(run),XDG_CONFIG_HOME=str(run),TEMP=str(run),TMP=str(run))
class WindowsFixture:
    """Real disposable byte I/O, exclusive writes. Not Linux boundary evidence."""
    fault=None
    def path(self,key):
        if not re.fullmatch(r'projects/[1-9][0-9]*/private/[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',key):raise PrivateFileError('KEY')
        return getattr(self,'base_root',run)/key
    def write(self,db,user,project,key,data):
        files.get_owned_project(project,db,user)
        p=self.path(key);p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:
            f.write(data[:1] if self.fault=='partial' else data);f.flush();os.fsync(f.fileno())
        if self.fault in {'partial','after_write'}:raise OSError('synthetic interruption')
        sha=hashlib.sha256(data).hexdigest()
        return dict(key=key,generation='local-sha256:'+sha,sha256='0'*64 if self.fault=='receipt' else sha,url='/files/'+key)
    def read(self,db,user,project,key,generation,sha):
        files.get_owned_project(project,db,user)
        p=self.path(key)
        if p.is_symlink() or p.stat().st_nlink!=1:raise PrivateFileError('LINK')
        data=p.read_bytes()
        if generation!='local-sha256:'+sha or hashlib.sha256(data).hexdigest()!=sha:raise PrivateFileError('HASH')
        return data
store=WindowsFixture()
with SessionLocal() as db:
    assert tuple(db.execute(text('SELECT current_database(), host(inet_server_addr()), inet_server_port()')).one())==('struvocivil_20261027b0000001_restore_20261027203523_749b47','127.0.0.1',5547)
    owner=db.query(User).filter_by(email='synthetic-pg-owner@example.invalid').one()
    foreign=db.query(User).filter_by(email='synthetic-pg-foreign@example.invalid').one()
    revision=db.query(ModelRevision).filter_by(project_id=1).order_by(ModelRevision.id.desc()).first()
    owner_id,foreign_id=owner.id,foreign.id
    project,scenario,revision_id=revision.project_id,revision.design_scenario_id,revision.id
    tokens=[create_access_token(x) for x in (owner_id,foreign_id)]
checks=[]
def check(value,name):
    checks.append({'name':name,'pass':bool(value)})
    if not value:raise AssertionError(name)
app=FastAPI();app.include_router(files.router)
if '--generated' in sys.argv:
    from app.api.routes import model_revisions,exports
    app.include_router(model_revisions.router);app.include_router(exports.router)
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8059,access_log=False,log_level='error',proxy_headers=False))
def serve():
    import asyncio
    asyncio.run(server.serve(),loop_factory=asyncio.SelectorEventLoop)
t=threading.Thread(target=serve,daemon=True)
original_factory=files.private_store
files.private_store=lambda:store
t.start()
try:
    for _ in range(100):
        if server.started:break
        time.sleep(.05)
    check(server.started,'Original file router listening only on 127.0.0.1:8059')
    with httpx.Client(base_url='http://127.0.0.1:8059',trust_env=False,timeout=15) as client:
        endpoint=f'/api/projects/{project}/files/private'
        headers={'Authorization':'Bearer '+tokens[0],'Content-Type':'application/octet-stream'}
        foreign_headers={**headers,'Authorization':'Bearer '+tokens[1]}
        params={'scenario_id':scenario,'revision_id':revision_id,'name':'synthetic.txt'}
        def upload(data=b'SYNTHETIC private attachment',**kw):return client.post(endpoint,params=kw.get('params',params),headers=kw.get('headers',headers),content=data)
        check(client.post(endpoint,params=params,content=b'x').status_code==401,'Missing identity denied')
        check(upload(headers=foreign_headers).status_code==404,'Foreign upload denied by real project ownership')
        check(upload(params={**params,'revision_id':2147483647}).status_code==404,'Missing exact revision denied')
        check(upload(params={**params,'scenario_id':2147483647}).status_code==404,'Mismatched scenario denied')
        check(upload(params={**params,'name':'../bad'}).status_code==400,'Traversal name denied')
        check(upload(b'').status_code==413,'Empty payload denied')
        check(upload(b'x'*(16*1024*1024+1)).status_code==413,'Oversize stream denied')
        r=upload();check(r.status_code==201,'Real PostgreSQL receipt publication succeeds')
        v=r.json();key=v['receipt']['key'];path=v['url']
        check(v['receipt']['publication_state']=='PUBLISHED','Acknowledgement only after PUBLISHED commit')
        got=client.get(path,headers=headers)
        check(got.status_code==200 and got.content==b'SYNTHETIC private attachment' and got.headers['x-struvo-file-sha256']==hashlib.sha256(got.content).hexdigest(),'HTTP bytes match persisted SHA-256')
        check('no-store' in got.headers['cache-control'] and got.headers['content-disposition']=='attachment','Private download response protections')
        check(client.get(path,headers=foreign_headers).status_code==404,'Cross-user download denied')
        check(client.get(path).status_code==401,'Anonymous download denied')
        check(client.get('/static/'+key).status_code==404,'No public/static route exposes private fixture')
        try:
            with SessionLocal() as db:store.write(db,owner_id,project,key,b'overwrite')
            overwritten=True
        except FileExistsError:overwritten=False
        check(not overwritten,'Exclusive object identity rejects overwrite')
        store.path(key).write_bytes(b'TAMPERED SYNTHETIC')
        check(client.get(path,headers=headers).status_code==503,'Digest mismatch returns no file')
        for fault in ('partial','after_write','receipt'):
            store.fault=fault;r=upload();check(r.status_code==503,fault+' write never acknowledged')
            with SessionLocal() as db:
                row=db.query(GeneratedFile).filter_by(project_id=project,file_type='private').order_by(GeneratedFile.id.desc()).first()
                pending_id,pending_path=row.id,row.file_url
                check(row.metadata_json['publication_state']=='PENDING',fault+' retains pending SQL evidence')
            store.fault=None
            check(client.get(pending_path,headers=headers).status_code==404,fault+' pending download denied')
            rec=client.post(endpoint+f'/{pending_id}/reconcile',headers=headers)
            check(rec.status_code==(503 if fault=='partial' else 200),fault+' reconciliation requires complete exact readback')
            check(client.post(endpoint+f'/{pending_id}/reconcile',headers=foreign_headers).status_code==404,'Foreign reconciliation denied '+fault)
        r=upload();v=r.json();store.path(v['receipt']['key']).unlink()
        check(client.get(v['url'],headers=headers).status_code==503,'Missing immutable file fails closed')
        r=upload();v=r.json()
        with SessionLocal() as db:
            row=db.get(GeneratedFile,v['id']);row.metadata_json={**row.metadata_json,'generation':'wrong'};db.commit()
        check(client.get(v['url'],headers=headers).status_code==503,'Invalid stored receipt denied')
        # Real SQL reservations, injected commit interruptions only; no mocked
        # authorization, records, driver, filesystem or database engine.
        from unittest.mock import patch
        from fastapi import HTTPException
        with SessionLocal() as db:
            with patch.object(db,'commit',side_effect=RuntimeError('synthetic SQL interruption')):
                try:publication.publish(db,owner_id,project,scenario,revision_id,'reserve.txt',b'x',store);denied=False
                except HTTPException as e:denied=e.status_code==503
            check(denied,'Reservation commit failure rejects publication before file write')
        with SessionLocal() as db:
            real_commit=db.commit;calls=[0]
            def interrupted_commit():
                calls[0]+=1
                if calls[0]==2:raise RuntimeError('synthetic publish commit interruption')
                return real_commit()
            with patch.object(db,'commit',side_effect=interrupted_commit):
                try:publication.publish(db,owner_id,project,scenario,revision_id,'commit.txt',b'SYNTHETIC COMMIT',store);denied=False
                except HTTPException as e:denied=e.status_code==503
            check(denied,'Publication commit failure never acknowledges success')
        with SessionLocal() as db:
            row=db.query(GeneratedFile).filter_by(project_id=project,file_type='private').order_by(GeneratedFile.id.desc()).first()
            check(row.metadata_json['publication_state']=='PENDING','Failed publication leaves committed pending record')
            commit_id=row.id
        check(client.post(endpoint+f'/{commit_id}/reconcile',headers=headers).status_code==200,'Verified file reconciles after SQL publication failure')
        files.private_store=original_factory
        check(upload().status_code==503,'Windows production adapter remains unqualified; no fixture fallback')
        if '--generated' in sys.argv:
            import runpy
            runpy.run_path(str(REPO/'scripts/private_generated_checks.py'))['run'](client,store,check)
        if '--postcommit' in sys.argv:
            import runpy
            runpy.run_path(str(REPO/'scripts/postcommit_checks.py'))['run'](client,store,check,run)
        if '--recover' in sys.argv:
            import runpy
            target=Path(sys.argv[sys.argv.index('--recover')+1]).absolute()
            if target.name!='restart-input.json' or target.parent.parent!=ROOT or not re.fullmatch('private-publication-[a-f0-9]{32}',target.parent.name):
                raise RuntimeError('Exact disposable restart receipt required')
            receipt=json.loads(target.read_text())
            if Path(receipt['root'])!=target.parent or target.is_symlink() or target.parent.is_symlink():raise RuntimeError('Restart receipt root rejected')
            store.base_root=target.parent
            runpy.run_path(str(REPO/'scripts/postcommit_checks.py'))['recover'](client,store,check,receipt)
except Exception as e:
    checks.append({'name':'Unexpected test failure: '+type(e).__name__,'pass':False})
    raise
finally:
    files.private_store=original_factory;server.should_exit=True;t.join(10)
    result={'scope':'REAL LOOPBACK HTTP + disposable PostgreSQL + Windows file fixture; Linux adapter NOT qualified',
            'checks':checks,'passed':sum(x['pass'] for x in checks),'failed':sum(not x['pass'] for x in checks),'server_stopped':not t.is_alive()}
    (run/'results.json').write_text(json.dumps(result,indent=2))
    engine.dispose()
    print(json.dumps({'evidence':str(run/'results.json'),**{k:v for k,v in result.items() if k!='checks'}}))
