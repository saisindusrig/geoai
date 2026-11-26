"""Compose admitted restored data only; no application import or migrations."""
import sys,json,re,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import verify_local_pilot_restore as pg
root=pg.ROOT
db=json.loads((root/'pilot-recovery/latest.json').read_text())['database']
if not re.fullmatch(pg.SOURCE+r'_restore_[0-9]{14}_[a-f0-9]{6}',db):raise RuntimeError('Exact restore database required')
target=pg.REPO/'.local-development'/('synthetic_'+db.removeprefix('struvocivil_'))
if target.exists():raise RuntimeError('Refuse overwrite of existing recovery namespace')
receipt=json.loads((root/'pilot-recovery/external-latest.json').read_text())
evidence=json.loads(Path(receipt['evidence']).read_text())
source=Path(evidence['restored_location'])
if source.resolve()!=source or not source.is_relative_to(root/'pilot-recovery') or evidence['database']!=db:raise RuntimeError('Wrong external restore')
def safe(p):
    for a in (p,*p.parents):
        if a.is_symlink() or a.is_junction():raise RuntimeError('Linked resource')
    return p
with pg.connect(db) as c:
    c.set_session(readonly=True)
    with c.cursor() as q:
        q.execute('SELECT count(*) FROM model_revisions');assert q.fetchone()[0]>0
target.mkdir()
for row in evidence['manifest']:
    rel=Path(row['path'])
    if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('Unsafe manifest')
    p=safe(source/rel);data=p.read_bytes()
    if hashlib.sha256(data).hexdigest()!=row['sha256']:raise RuntimeError('Restored hash mismatch')
    dest=safe(target/rel);dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('xb') as f:f.write(data)
config=json.loads((root/'postgres-runtime.json').read_text())
url=config['database_url']
if not url.endswith('/'+pg.SOURCE):raise RuntimeError('Unexpected synthetic configuration')
(target/'postgres-runtime.json').write_text(json.dumps({'database_url':url.removesuffix(pg.SOURCE)+db,'namespace':target.name}))
(target/'restore-admission.json').write_text(json.dumps({'database':db,'manifest':evidence['manifest'],'source_evidence':receipt['evidence']},indent=2))
(root/'pilot-recovery/restored-runtime.json').write_text(json.dumps({'root':str(target),'database':db,'url':'http://127.0.0.1:3048'},indent=2))
print('Prepared restored-only namespace: '+target.name)
