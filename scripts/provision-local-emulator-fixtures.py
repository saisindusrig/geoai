"""Explicit one-time synthetic identity fixture. NOT a login/provisioning API."""
import os,sys,runpy,json,uuid,hashlib
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
root=Path(os.environ['LOCAL_SYNTHETIC_DATA_ROOT'])
if root.name not in {'synthetic_20261027a0000001','synthetic_20261027b0000001'} or os.environ.get('LOCAL_FIREBASE_EMULATOR')!='true':
    raise RuntimeError('Only the new explicitly named emulator fixture store is admitted')
runpy.run_path(str(repo/'scripts/serve_synthetic_local.py'),run_name='guarded_fixture_import')
from app.db.init_db import init_db
from app.db.session import engine,SessionLocal
from app.db.models import User,AuditLog
from app.services.identity_links import identity_metadata,identity_links
init_db()
postgres_trial=root.name=='synthetic_20261027b0000001'
if postgres_trial:
    from sqlalchemy import inspect
    if engine.dialect.name!='postgresql' or not inspect(engine).has_table('auth_identity_links'):
        raise RuntimeError('Exact migrated PostgreSQL identity-link table required; no runtime schema creation')
else:
    if engine.dialect.name!='sqlite':raise RuntimeError('Fixture provisioning requires the exact new local SQLite store')
    identity_metadata.create_all(bind=engine)
with SessionLocal() as db:
    if not postgres_trial and db.query(User).count():raise RuntimeError('Fixture database is not empty; no records overwritten')
    if postgres_trial and (db.execute(identity_links.select()).first() is not None or db.query(User).filter(User.email.in_(['synthetic-admin@example.invalid','synthetic-engineer-a@example.invalid','synthetic-engineer-b@example.invalid'])).first() is not None):
        raise RuntimeError('Synthetic identity fixture already exists; no accounts or links overwritten')
    admin=User(name='SYNTHETIC fixture approver',email='synthetic-admin@example.invalid',role='admin',password_hash=None)
    db.add(admin);db.flush()
    result=[]
    for suffix in ('a','b'):
        user=User(name='SYNTHETIC engineer '+suffix,email=f'synthetic-engineer-{suffix}@example.invalid',role='user',password_hash=None)
        db.add(user);db.flush()
        uid='synthetic-engineer-'+suffix
        issuer='https://securetoken.google.com/demo-struvocivil-local'
        link_id=str(uuid.uuid5(uuid.NAMESPACE_URL,issuer+':'+uid))
        metadata=dict(issuer=issuer,subject_sha256=hashlib.sha256(uid.encode()).hexdigest(),internal_user_id=user.id,approved_by=admin.id)
        audit=AuditLog(user_id=admin.id,action='auth.firebase.link_approved',entity_type='identity_link',entity_id=link_id,metadata_json=metadata)
        db.add(audit);db.flush()
        db.execute(identity_links.insert().values(id=link_id,issuer=issuer,subject=uid,user_id=user.id,approved_by=admin.id,audit_id=audit.id,state='ACTIVE'))
        result.append({'uid':uid,'internalUserId':user.id,'linkId':link_id,'auditId':audit.id})
    db.commit()
(root/'synthetic-identity-links.json').write_text(json.dumps({'project':'demo-struvocivil-local','scope':'Explicit synthetic fixture only; no production provisioning authority','identities':result},indent=2))
print('PASS: new synthetic users and audited UID links only; no project or engineering records imported.')
