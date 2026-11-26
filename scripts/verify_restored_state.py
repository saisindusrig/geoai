"""Read-only SQL/file binding evidence for the restored original application."""
import sys,json,hashlib,re
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
import verify_local_pilot_restore as pg
pointer=json.loads((pg.ROOT/'pilot-recovery/restored-runtime.json').read_text());root=Path(pointer['root'])
if root.parent!=pg.REPO/'.local-development' or root.name!='synthetic_'+pointer['database'].removeprefix('struvocivil_'):raise RuntimeError('Wrong restore')
digest=lambda v:hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
checks=[];files=[]
with pg.connect(pointer['database']) as c:
 c.set_session(readonly=True)
 with c.cursor() as q:
  for folder in ('member-benchmark','cantilever-benchmark'):
   f=json.loads((root/folder/'fixture.json').read_text(encoding='utf-8-sig'))
   q.execute('SELECT result_json FROM engineering_analyses WHERE id=%s AND project_id=%s AND model_revision_id=%s',(f['analysisId'],f['projectId'],f['revisionId']));body=q.fetchone()[0]
   m=json.loads((root/'member-benchmark/artifacts/opensees-benchmark'/body['run_id']/'manifest.json').read_text())
   r=json.loads((root/folder/'saved-frame-report-raw.json').read_text())
   if body!=m or digest(body)!=r['result_sha256']:raise RuntimeError('Restored result mismatch')
   checks.append({'benchmark':folder,'result_sha256':digest(body),'pass':True})
  q.execute('SELECT file_url,project_id,model_revision_id FROM generated_files ORDER BY id')
  for url,pid,rid in q.fetchall():
   u=urlsplit(url)
   if u.netloc not in ('127.0.0.1:8047','127.0.0.1:8048') or not re.fullmatch(r'/files/projects/[0-9]+/scenario_[0-9]+/revision_[0-9]+/model.glb',u.path):raise RuntimeError('Unexpected stored file')
   p=root/'private-files'/u.path.removeprefix('/files/')
   if p.resolve()!=p or not p.is_file():raise RuntimeError('Missing restored file')
   files.append({'path':u.path,'project_id':pid,'revision_id':rid,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
  q.execute('''SELECT v.id,v.source_model_revision_id,v.site_profile_version_id,v.content_hash,a.proposal_hash,p.user_id,a.approved_by
   FROM design_proposal_versions v JOIN proposal_approvals a ON a.proposal_version_id=v.id AND a.project_id=v.project_id
   JOIN projects p ON p.id=v.project_id JOIN model_revisions r ON r.id=v.source_model_revision_id
   WHERE v.project_id=1 AND r.design_scenario_id=12 ORDER BY v.created_at DESC LIMIT 1''')
  row=q.fetchone()
  if not row or row[3]!=row[4] or row[5]!=row[6]:raise RuntimeError('Proposal approval provenance mismatch')
  proposal={'id':row[0],'source_revision_id':row[1],'profile_id':row[2],'content_hash':row[3],'owner_approved':True}
receipt={'status':'PASS','benchmarks':checks,'generated_files':files,'proposal':proposal}
(root/'restored-state.json').write_text(json.dumps(receipt,indent=2));print(json.dumps({'status':'PASS','files':len(files),'benchmarks':len(checks),'proposal_binding':True}))
