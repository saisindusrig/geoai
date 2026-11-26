"""Explicit disposable-only backup/restore. Never imports the application."""
import sys, os, json, hashlib, subprocess, datetime, uuid
from pathlib import Path
REPO=Path(__file__).resolve().parents[1]
ROOT=REPO/'.local-development/synthetic_20261027b0000001'
TOOL=REPO/'.local-tooling/postgresql-17.11-local/pgsql/bin'
SOURCE='struvocivil_20261027b0000001'
for p in (ROOT,TOOL):
    if p.resolve()!=p or any(a.is_symlink() or a.is_junction() for a in (p,*p.parents)): raise RuntimeError('Linked path denied')
if any(k.upper().startswith('PG') for k in os.environ): raise RuntimeError('Ambient PG settings denied')
sys.path.insert(0,str(REPO/'backend/.venv/Lib/site-packages'))
import psycopg2
from psycopg2 import sql
cfg=json.loads((ROOT/'postgres-admin.json').read_text())
assert cfg['bootstrap']['user']=='struvocivil_trial_bootstrap'
def connect(db):
    if db!=SOURCE and not db.startswith(SOURCE+'_restore_'): raise RuntimeError('Database not admitted')
    c=psycopg2.connect(host='127.0.0.1',port=5547,dbname=db,user=cfg['bootstrap']['user'],password=cfg['bootstrap']['password'],connect_timeout=5)
    with c.cursor() as q:
        q.execute('SELECT current_database(),host(inet_server_addr()),inet_server_port(),current_setting(%s)',('data_directory',))
        d,h,p,folder=q.fetchone()
        if (d,h,p)!=(db,'127.0.0.1',5547) or Path(folder).resolve()!=ROOT/'pgdata': raise RuntimeError('Wrong database/cluster')
    c.commit();return c
def inventory(c):
    result={}
    with c.cursor() as q:
        q.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
        for (name,) in q.fetchall():
            q.execute(sql.SQL('SELECT to_jsonb(t)::text FROM public.{} t').format(sql.Identifier(name)))
            rows=sorted(x[0] for x in q.fetchall())
            result[name]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(rows).encode()).hexdigest()}
        q.execute('SELECT sequencename,last_value FROM pg_sequences WHERE schemaname=%s ORDER BY sequencename',('public',))
        result['__sequences__']=q.fetchall()
    return result
def main():
    if '--verify-retained' in sys.argv:
        latest=json.loads((ROOT/'pilot-recovery/latest.json').read_text())
        target=latest['database']
        if not __import__('re').fullmatch(SOURCE+r'_restore_[0-9]{14}_[a-f0-9]{6}',target):raise RuntimeError('Unapproved restore database')
        checks=[]
        digest=lambda v:hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        with connect(SOURCE) as a,connect(target) as b:
            a.set_session(readonly=True);b.set_session(readonly=True)
            for folder in ('member-benchmark','cantilever-benchmark'):
                f=json.loads((ROOT/folder/'fixture.json').read_text(encoding='utf-8-sig'))
                rows=[]
                for c in (a,b):
                    with c.cursor() as q:
                        q.execute('SELECT document_json FROM model_revisions WHERE id=%s AND project_id=%s AND design_scenario_id=%s',(f['revisionId'],f['projectId'],f['scenarioId']));doc=q.fetchone()[0]
                        q.execute('SELECT result_json FROM engineering_analyses WHERE id=%s AND project_id=%s AND model_revision_id=%s',(f['analysisId'],f['projectId'],f['revisionId']));body=q.fetchone()[0]
                    rows.append((doc,body))
                report=json.loads((ROOT/folder/'saved-frame-report-raw.json').read_text())
                if rows[0]!=rows[1] or digest(rows[1][0])!=f['documentSha256'] or digest(rows[1][1])!=report['result_sha256']:raise RuntimeError('Restored benchmark provenance mismatch')
                checks.append({'benchmark':folder,'project':f['projectId'],'revision':f['revisionId'],'document_sha256':digest(rows[1][0]),'result_sha256':digest(rows[1][1]),'pass':True})
            f=json.loads((ROOT/'pilot-http-fixture.json').read_text());docs=[]
            for c in (a,b):
                with c.cursor() as q:
                    q.execute('SELECT document_json FROM model_revisions WHERE id=%s AND project_id=%s AND design_scenario_id=%s',(f['savedRevision'],f['projectId'],f['scenarioId']));docs.append(q.fetchone()[0])
            if docs[0]!=docs[1] or docs[1]['components'][0]['geometry']['size'][0]!=f['width']:raise RuntimeError('Pilot geometry changed across recovery')
            checks.append({'pilot_revision':f['savedRevision'],'document_sha256':digest(docs[1]),'source_restored_equal':True,'pass':True})
        output={'status':'PASS','checks':checks,'identity_scope':'Original ownership records retained by complete snapshot row equality; restored HTTP/auth not started'}
        (Path(latest['evidence']).parent/'provenance-readback.json').write_text(json.dumps(output,indent=2));print(json.dumps(output));return
    tag=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')+'_'+uuid.uuid4().hex[:6]
    out=ROOT/'pilot-recovery'/tag;out.mkdir(parents=True,exist_ok=False)
    target=SOURCE+'_restore_'+tag
    env={k:os.environ[k] for k in ('SystemRoot','WINDIR') if k in os.environ}
    env.update(PATH=str(TOOL)+';C:/Windows/System32',TEMP=str(ROOT/'temp'),TMP=str(ROOT/'temp'),PGPASSWORD=cfg['bootstrap']['password'])
    def run(name,*args):
        exe=TOOL/(name+'.exe')
        if exe.is_symlink() or not exe.is_file():raise RuntimeError('Tool missing/linked')
        with (out/(name+'.log')).open('wb') as log:
            subprocess.run([str(exe),'-h','127.0.0.1','-p','5547','-U',cfg['bootstrap']['user'],*map(str,args)],env=env,cwd=out,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    with connect(SOURCE) as source:
        source.set_session(isolation_level='REPEATABLE READ',readonly=True)
        with source.cursor() as q:q.execute('SELECT pg_export_snapshot()');snapshot=q.fetchone()[0]
        before=inventory(source)
        run('pg_dump','--format=custom','--snapshot='+snapshot,'--file',out/'disposable.dump',SOURCE)
    admin=connect(SOURCE)
    try:
        admin.autocommit=True
        with admin.cursor() as q:
            q.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(target),sql.Identifier(cfg['migrate']['user'])))
            q.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(target)))
            q.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(target),sql.Identifier(cfg['runtime']['user'])))
    finally:admin.close()
    run('pg_restore','--exit-on-error','--single-transaction','--dbname',target,out/'disposable.dump')
    with connect(target) as restored:
        restored.set_session(readonly=True)
        after=inventory(restored)
        if before!=after:raise RuntimeError('Restored table/sequence mismatch')
        # Runtime privileges retained; independent role can read the actual restored tables.
        with restored.cursor() as q:
            q.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(cfg['runtime']['user'])))
            for table in ('projects','model_revisions','engineering_analyses'):
                q.execute(sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(table)));q.fetchone()
    evidence={'status':'PASS','source_database':SOURCE,'restored_database':target,'snapshot_consistent':True,'all_public_rows_and_sequences_equal':True,'runtime_role_readback':True,'tables':before,'dump_sha256':hashlib.sha256((out/'disposable.dump').read_bytes()).hexdigest(),'scope':'Disposable PostgreSQL only; no automatic app cutover; external private files not included'}
    (out/'verification.json').write_text(json.dumps(evidence,indent=2))
    (ROOT/'pilot-recovery/latest.json').write_text(json.dumps({'evidence':str(out/'verification.json'),'database':target},indent=2))
    print(json.dumps({k:v for k,v in evidence.items() if k!='tables'}))
if __name__=='__main__':main()
