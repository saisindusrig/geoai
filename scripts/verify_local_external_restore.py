"""Restore only referenced synthetic trial files; no application or solver imports."""
import sys,json,hashlib,uuid,re,datetime
from pathlib import Path
from urllib.parse import urlsplit,unquote
sys.path.insert(0,str(Path(__file__).resolve().parent))
import verify_local_pilot_restore as pg
ROOT=pg.ROOT
def safe(p):
    if not p.is_relative_to(ROOT):raise RuntimeError('Outside synthetic namespace')
    for a in (p,*p.parents):
        if a.is_symlink() or a.is_junction():raise RuntimeError('Linked path rejected')
    return p
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(p):return hashlib.sha256(safe(p).read_bytes()).hexdigest()
def main():
    latest=json.loads(safe(ROOT/'pilot-recovery/latest.json').read_text())
    db=latest['database']
    if not re.fullmatch(pg.SOURCE+r'_restore_[0-9]{14}_[a-f0-9]{6}',db):raise RuntimeError('Wrong restore DB')
    out=safe(ROOT/'pilot-recovery'/('external_'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')+'_'+uuid.uuid4().hex[:6]));out.mkdir(exist_ok=False)
    backup=out/'backup';restored=out/'restored';backup.mkdir();restored.mkdir()
    inputs={};bindings=[];runs=set();main_results={}
    def add(p,kind):
        safe(p)
        if not p.is_file():raise RuntimeError('Missing referenced disposable artifact: '+str(p.relative_to(ROOT)))
        inputs[p.relative_to(ROOT).as_posix()]={'kind':kind}
    def visit(v):
        if isinstance(v,dict):
            if 'run_id' in v:runs.add(str(uuid.UUID(v['run_id'])))
            for x in v.values():visit(x)
        elif isinstance(v,list):
            for x in v:visit(x)
    with pg.connect(db) as c:
        c.set_session(readonly=True)
        with c.cursor() as q:
            q.execute('SELECT g.id,g.project_id,g.design_scenario_id,g.model_revision_id,g.file_url,p.user_id FROM generated_files g JOIN projects p ON p.id=g.project_id ORDER BY g.id')
            for fid,pid,sid,rid,url,owner in q.fetchall():
                u=urlsplit(url)
                if u.scheme not in ('','http') or u.netloc not in ('','127.0.0.1:8047') or u.query or u.fragment:raise RuntimeError('Nonlocal file dependency')
                key=unquote(u.path)
                if not re.fullmatch(r'/files/projects/[0-9]+/scenario_[0-9]+/revision_[0-9]+/model\.glb',key):raise RuntimeError('Unapproved stored-file contract')
                q.execute('SELECT project_id,design_scenario_id FROM model_revisions WHERE id=%s',(rid,))
                if q.fetchone()!=(pid,sid):raise RuntimeError('File/revision ownership mismatch')
                p=ROOT/'private-files'/key.removeprefix('/files/');add(p,'generated-model')
                bindings.append({'file_id':fid,'project_id':pid,'scenario_id':sid,'revision_id':rid,'owner_id':owner,'relative_path':p.relative_to(ROOT).as_posix()})
            for folder in ('member-benchmark','cantilever-benchmark'):
                f=json.loads(safe(ROOT/folder/'fixture.json').read_text(encoding='utf-8-sig'))
                q.execute('SELECT a.result_json,p.user_id FROM engineering_analyses a JOIN projects p ON a.project_id=p.id WHERE a.id=%s AND a.project_id=%s AND a.model_revision_id=%s',(f['analysisId'],f['projectId'],f['revisionId']))
                body,owner=q.fetchone();visit(body);main_results[body['run_id']]=digest(body)
                q.execute('SELECT document_json FROM model_revisions WHERE id=%s AND design_scenario_id=%s',(f['revisionId'],f['scenarioId']))
                if digest(q.fetchone()[0])!=f['documentSha256']:raise RuntimeError('Document digest mismatch')
                report=json.loads(safe(ROOT/folder/'saved-frame-report-raw.json').read_text())
                if report['evidence']!=body or report['result_sha256']!=digest(body):raise RuntimeError('Report digest mismatch')
                for name in ('saved-frame-report-raw.json','exact-saved-model.pdf'):add(ROOT/folder/name,'retained-report')
                bindings.append({'analysis_id':f['analysisId'],'project_id':f['projectId'],'scenario_id':f['scenarioId'],'revision_id':f['revisionId'],'owner_id':owner,'run_id':body['run_id'],'result_sha256':digest(body),'document_sha256':f['documentSha256']})
    names=('model.tcl','nodes.tsv','forces.tsv','reactions.tsv','summary.tsv','stdout.txt','stderr.txt','manifest.json')
    for run in sorted(runs):
        folder=ROOT/'member-benchmark/artifacts/opensees-benchmark'/run
        m=json.loads(safe(folder/'manifest.json').read_text())
        if m['run_id']!=run:raise RuntimeError('Native run mismatch')
        for name in names:
            add(folder/name,'native-evidence')
            if name in m.get('artifact_sha256',{}) and sha(folder/name)!=m['artifact_sha256'][name]:raise RuntimeError('Native artifact digest mismatch')
    manifest=[]
    for relative,metadata in sorted(inputs.items()):
        p=ROOT/relative;data=safe(p).read_bytes();h=hashlib.sha256(data).hexdigest()
        for dest in (backup/relative,restored/relative):
            safe(dest);dest.parent.mkdir(parents=True,exist_ok=True)
            # Restoration reads the backup, never overwrites source or an existing target.
            with dest.open('xb') as f:f.write(data if dest.is_relative_to(backup) else (backup/relative).read_bytes())
            if sha(dest)!=h:raise RuntimeError('Restored bytes mismatch')
        if sha(p)!=h:raise RuntimeError('Source changed during backup')
        manifest.append({'path':relative,'size':len(data),'sha256':h,**metadata})
    # Validate the restored native manifests themselves against restored bytes.
    for run in runs:
        folder=restored/'member-benchmark/artifacts/opensees-benchmark'/run
        m=json.loads((folder/'manifest.json').read_text())
        if run in main_results and digest(m)!=main_results[run]:raise RuntimeError('Restored native manifest differs from persisted numerical result')
        for name,h in m.get('artifact_sha256',{}).items():
            if name not in names or sha(folder/name)!=h:raise RuntimeError('Restored native dependency mismatch')
    evidence={'status':'PASS','database':db,'files':len(manifest),'native_runs':len(runs),'generated_file_references':len([b for b in bindings if 'file_id'in b]),'manifest':manifest,'bindings':bindings,'restored_location':str(restored),'scope':'Offline relocation/readback verified; no automatic application storage switch or restored-server execution; no runtime binaries or credentials copied'}
    (out/'verification.json').write_text(json.dumps(evidence,indent=2))
    (ROOT/'pilot-recovery/external-latest.json').write_text(json.dumps({'evidence':str(out/'verification.json')},indent=2))
    print(json.dumps({k:v for k,v in evidence.items() if k not in ('manifest','bindings')}))
if __name__=='__main__':main()
