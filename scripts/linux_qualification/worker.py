"""Owned subprocess protocol; never usable against an arbitrary external store."""
import argparse,json,os,signal,stat,sys,time
from pathlib import Path

def marker(path,value):
    path.write_text(json.dumps({**value,'pid':os.getpid()}));path.chmod(0o600)
    with path.open('rb') as f:os.fsync(f.fileno())
    signal.pause() # Parent waits for durable marker, then SIGKILLs THIS child only.

def main():
    p=argparse.ArgumentParser();p.add_argument('--context',type=Path,required=True)
    p.add_argument('--action',choices=['migrate','native-write','stage','verify'],required=True)
    p.add_argument('--phase',choices=['accounting-uncommitted','accounting-committed','file-uncommitted','file-pending','file-partial','file-complete'])
    p.add_argument('--case');p.add_argument('--limit-file',action='store_true');a=p.parse_args()
    if sys.platform!='linux' or os.geteuid()==0:raise RuntimeError('Non-root Linux only')
    context=a.context
    if context.is_symlink() or context.stat().st_uid!=os.geteuid() or stat.S_IMODE(context.stat().st_mode)!=0o600:raise RuntimeError('Private owned context required')
    packet=json.loads(context.read_text())
    sys.path.insert(0,str(Path(__file__).parent))
    from fixtures import Trial,trusted
    t=object.__new__(Trial)
    t.root=Path(packet['root']);t.work=Path(packet['work']);t.app_root=Path(packet['app_root'])
    trusted(t.work,True);trusted(t.app_root,True)
    if context!=t.work/'context.json' or t.root!=Path(__file__).resolve().parents[2]:raise RuntimeError('Context/source mismatch')
    for k in ('tag','db','roles','passwords','bootstrap','identities'):setattr(t,k,packet[k])
    t.sockets=Path(packet['pgsocket']);t.data=Path(packet['pgdata']);t.pg_port=5547;t.engines=[];t.extra_dbs=[]
    env=packet['env']
    if a.action=='migrate':
        # Only the parent's fresh migration selector is admitted, not ambient URL.
        from urllib.parse import urlsplit
        current={k:os.environ[k] for k in ('DATABASE_URL','LOCAL_SYNTHETIC_DATA_ROOT','LOCAL_STORAGE_DIR','ASSISTANT_HISTORY_DB','LOCAL_POSTGRES_MIGRATION')}
        db=urlsplit(current['DATABASE_URL']);root=Path(current['LOCAL_SYNTHETIC_DATA_ROOT'])
        import re
        if root.parent!=t.root/'.local-development' or not re.fullmatch('synthetic_[a-f0-9]{16}',root.name) or db.hostname!='127.0.0.1' or db.port!=5547 or db.path!='/struvocivil_'+root.name[10:] or db.username!='struvocivil_migrate_'+root.name[10:] or db.query:
            raise RuntimeError('Unsafe migration selector')
        env={**env,**current}
    os.environ.clear();os.environ.update(env);sys.dont_write_bytecode=True
    sys.path[:0]=[str(t.root/'backend'),str(t.root/'scripts')]
    def audit(event,args):
        if event=='sqlite3.connect':raise PermissionError('SQLite forbidden')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            q=Path(os.fsdecode(args[0])).resolve();write=bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
            if q.name.startswith('.env') or q.name=='dev.db' or q.is_relative_to(t.root/'backend/storage'):raise PermissionError('Protected input')
            if write and not(q.is_relative_to(t.work) or q.is_relative_to(t.app_root)):raise PermissionError('Outside write')
        if event in {'socket.connect','socket.bind'}:
            address=args[1]
            if isinstance(address,tuple) and address[0] not in {'127.0.0.1','::1'}:raise PermissionError('Outbound network')
        if event=='socket.getaddrinfo' and args[0] not in {'127.0.0.1','::1','localhost'}:raise PermissionError('Outbound DNS')
    sys.addaudithook(audit)
    if a.action=='migrate':
        from alembic.config import Config
        from alembic import command
        config=Config(str(t.root/'backend/alembic.ini'));config.set_main_option('script_location',str(t.root/'backend/alembic'))
        command.upgrade(config,'head');print(json.dumps(dict(status='PASS',head='013')));return
    if a.action=='native-write':
        from app.services.private_local import PrivateLocal,PrivateFileError
        root=t.work/'native-worker';root.mkdir(mode=0o700,exist_ok=True)
        store=PrivateLocal(str(root),'struvocivil_native_worker',lambda *args:None)
        if a.limit_file:
            import resource
            signal.signal(signal.SIGXFSZ,signal.SIG_IGN);resource.setrlimit(resource.RLIMIT_FSIZE,(1,1))
        try:
            receipt=store.write(None,1,1,'projects/1/result',b'SYNTHETIC native syscall payload')
            print(json.dumps(dict(status='PUBLISHED',sha256=receipt['sha256'])))
        except PrivateFileError:
            print(json.dumps(dict(status='REFUSED')));return
        return
    import re
    if not a.case or not re.fullmatch('[a-f0-9]{16}',a.case) or not a.phase:raise RuntimeError('Synthetic case required')
    from database import make_store
    from app.db.session import SessionLocal
    from app.services import private_publication as pub
    from app.services.private_local import PrivateLocal
    from app.api.routes.projects import get_owned_project
    from app.db.models import User,Project,DesignScenario,ModelRevision,GeneratedFile
    from fastapi import HTTPException
    owner,project=t.identities[0];ns='struvocivil_process_'+a.case
    ready=t.work/('ready-'+a.case+'.json')
    store=make_store(t,ns,require_admission=False)
    if a.phase.startswith('accounting'):
        quote=dict(state='RESERVED',model='zai-org/GLM-5.3-Flash',reserved_usd=.1,tokens=1000,input_token_bound=500,output_token_cap=500)
        payload=dict(status='RUNNING',request={'message':'SYNTHETIC process recovery'},requests=[quote],reserved_usd=.1)
        if a.action=='stage':
            if a.phase=='accounting-uncommitted':
                with store.transaction() as db:
                    store.owned(db,owner,project)
                    db.execute(store.tasks.insert().values(namespace=ns,id=a.case,owner=owner,scope=project,started=time.time(),status='RUNNING',model=quote['model'],reserved=.1,tokens=1000,payload=payload))
                    marker(ready,dict(phase=a.phase,case=a.case))
            else:
                store.reserve(owner,project,a.case,quote['model'],.1,1000,payload)
                marker(ready,dict(phase=a.phase,case=a.case))
        else:
            if a.phase=='accounting-uncommitted':assert store.history(owner)==[] and store.snapshot(owner)['accounted_usd']==0
            else:
                assert store.snapshot(owner)['accounted_usd']==.1
                assert store.reconcile_interrupted()==1
                assert store.snapshot(owner)['accounting_blocked']
                assert store.history(owner)[0]['status']=='INTERRUPTED'
                try:store.reserve(owner,project,a.case+'next',quote['model'],.1,1000,payload)
                except HTTPException as e:assert e.status_code==503
                else:raise AssertionError('Unreviewed hold allowed spending')
            print(json.dumps(dict(status='PASS',phase=a.phase,pid=os.getpid())));return
    native=PrivateLocal(str(t.app_root/'private-files'),'struvocivil_private',get_owned_project)
    if a.action=='stage':
        with SessionLocal() as db:
            scenario=DesignScenario(project_id=project,name='SYNTHETIC crash '+a.case,status='completed');db.add(scenario);db.commit()
            from app.api.routes import model_revisions,files
            from app.core.config import settings
            settings.PRIVATE_GENERATED_FILES_ENABLED=True
            files.private_store=lambda:native # Actual Linux adapter; not a byte fixture.
            doc=dict(schema_version=1,project_id=project,scenario_id=scenario.id,project_type='unclassified',units='metric',components=[
                dict(id='synthetic-box',name='Synthetic crash box',category='columns',geometry=dict(kind='box',size=[.3,.3,3]),transform=dict(position=[0,0,1.5],rotation_deg=[0,0,0],scale=[1,1,1]))])
            coordinator=pub.post_commit_coordinator(db,owner,project)
            saved=model_revisions.persist_revision(project,scenario.id,model_revisions.RevisionCreate(base_revision_id=None,document=doc),db,db.get(User,owner),commit=False,publication=coordinator)
            fid=coordinator.prepare();key,data=coordinator.prepared
            receipt=dict(phase=a.phase,case=a.case,file_id=fid,revision_id=saved['id'],key=key,project=project,owner=owner)
            if a.phase=='file-uncommitted':marker(ready,receipt)
            db.commit()
            if a.phase=='file-partial':
                parts=native._owned(db,owner,project,key);parent=native._parent(parts,True)
                try:
                    fd=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
                    try:os.write(fd,data[:1]);os.fsync(fd)
                    finally:os.close(fd)
                    os.fsync(parent)
                finally:os.close(parent)
            elif a.phase=='file-complete':native.write(db,owner,project,key,data)
            marker(ready,receipt)
    else:
        receipt=json.loads(ready.read_text())
        assert receipt['pid']!=os.getpid()
        with SessionLocal() as db:
            row=db.get(GeneratedFile,receipt['file_id'])
            if a.phase=='file-uncommitted':assert row is None and db.get(ModelRevision,receipt['revision_id']) is None
            else:
                assert row.metadata_json['publication_state']=='PENDING'
                try:pub.download(db,owner,project,receipt['key'],native)
                except HTTPException as e:assert e.status_code==404
                else:raise AssertionError('PENDING downloadable')
                if a.phase=='file-complete':
                    row,data=pub.reconcile(db,owner,project,receipt['key'],native)
                    assert row.model_revision_id==receipt['revision_id'] and row.metadata_json['publication_state']=='PUBLISHED'
                    import hashlib
                    assert hashlib.sha256(data).hexdigest()==row.metadata_json['sha256']
                else:
                    try:pub.reconcile(db,owner,project,receipt['key'],native)
                    except HTTPException as e:assert e.status_code==503
                    else:raise AssertionError('Incomplete bytes published')
        print(json.dumps(dict(status='PASS',phase=a.phase,pid=os.getpid())))

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps(dict(status='FAIL',error_type=type(exc).__name__,sqlstate=getattr(getattr(exc,'orig',exc),'pgcode',None))))
        raise SystemExit(1)
