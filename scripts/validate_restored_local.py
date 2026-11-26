"""Pre-import restore admission; denies active DB/path selection."""
import json,re,hashlib,os
from pathlib import Path
def validate(root,repo):
    if root.parent!=repo/'.local-development' or not re.fullmatch(r'synthetic_[a-f0-9]{16}_restore_[0-9]{14}_[a-f0-9]{6}',root.name):raise RuntimeError('Exact restored namespace required')
    for a in (root,*root.parents):
        if a.is_symlink() or a.is_junction():raise RuntimeError('Linked restore namespace')
    a=json.loads((root/'restore-admission.json').read_text())
    db='struvocivil_'+root.name.removeprefix('synthetic_')
    if a['database']!=db:raise RuntimeError('Database mismatch')
    for row in a['manifest']:
        rel=Path(row['path'])
        if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('Unsafe restored file')
        p=root/rel
        for x in (p,*p.parents):
            if x.is_symlink() or x.is_junction():raise RuntimeError('Linked restored file')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:raise RuntimeError('Missing/changed restored artifact')
    cfg=json.loads((root/'postgres-runtime.json').read_text())
    suffix=root.name.removeprefix('synthetic_').split('_restore_',1)[0]
    if not re.fullmatch(r'postgresql\+psycopg2://struvocivil_app_'+suffix+r':[a-f0-9]{64}@127\.0\.0\.1:5547/'+db,cfg['database_url']):raise RuntimeError('Active/default database forbidden')
    return cfg['database_url']
if __name__=='__main__':
    root=Path(os.environ['LOCAL_SYNTHETIC_DATA_ROOT']);validate(root,Path(__file__).resolve().parents[1]);print('PASS restored resource admission')
