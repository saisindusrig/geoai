"""Receipt publication on existing GeneratedFile rows; no runtime admission.

PENDING is committed before immutable file creation. Only verified readback can
be committed as PUBLISHED. Uncertain writes/commits retain a non-downloadable
record; reconciliation never deletes files or manufactures a receipt.
"""
import hashlib
import os
from pathlib import Path
import re
import tempfile
import uuid
import json
from fastapi import HTTPException
from app.core.project_access import require_project_access
from app.db.models import GeneratedFile,ModelRevision
from app.services.private_local import PrivateFileError,MAX_BYTES

SUPPORTED_GENERATED_KINDS=('glb','pdf','excavation_glb','ifc','nc1','landxml','step','dxf','zip')

def context(db,user,project,scenario,revision,*,min_role='viewer'):
    require_project_access(db,project,user,min_role=min_role)
    r=db.query(ModelRevision).filter_by(id=revision,project_id=project,design_scenario_id=scenario).one_or_none()
    if not r:raise HTTPException(404,'Saved file context unavailable')
    return r

def generated_enabled():
    from app.core.config import settings
    from app.core.startup_security import is_secure_environment
    return is_secure_environment(settings.ENVIRONMENT) or settings.PRIVATE_GENERATED_FILES_ENABLED

class PostCommitPublication:
    """Explicit single-revision coordinator; no hooks, implicit commit or retry.

    stage -> final document/lineage changes -> prepare -> caller commits -> finish.
    prepare builds bytes from the FINAL flushed document. A rollback, missing
    prepare or changed document can never be promoted into successful output.
    """
    def __init__(self,db,user,project,store):
        require_project_access(db,project,user,min_role='editor')
        self.db,self.user,self.project,self.store=db,user,project,store
        self.staged=None;self.prepared=None

    def validate(self,db,user,project):
        if db is not self.db or user!=self.user or project!=self.project or self.staged is not None:
            raise HTTPException(503,'Publication coordinator context mismatch')

    def stage(self,revision,result):
        if self.staged is not None or revision.project_id!=self.project:
            raise HTTPException(503,'Publication coordinator already staged or mismatched')
        self.staged=(revision.id,revision.design_scenario_id,result)

    def prepare(self):
        if self.staged is None or self.prepared is not None:
            raise HTTPException(503,'Publication coordinator preparation order rejected')
        revision_id,scenario,result=self.staged
        self.db.flush()
        revision=context(self.db,self.user,self.project,scenario,revision_id)
        from app.services.design.editable_model import document_to_geometry_spec
        from app.services.exports.gltf_export import generate_glb
        data=generate_glb(document_to_geometry_spec(revision.document_json),quality='final')
        row=reserve_generated(self.db,self.user,self.project,scenario,revision_id,'glb',document_digest(revision),data)
        self.prepared=(row.metadata_json['key'],data)
        return row.id

    def finish(self):
        if self.prepared is None:raise HTTPException(503,'Publication coordinator was not prepared')
        key,data=self.prepared
        row,_=finish_generated(self.db,self.user,self.project,key,data,self.store)
        result=self.staged[2]
        result.update(model_url=row.file_url,publication_state='PUBLISHED')
        return row

def post_commit_coordinator(db,user,project):
    if not generated_enabled():return None
    from app.api.routes.files import private_store
    return PostCommitPublication(db,user,project,private_store())

def require_generated_ready(db,user,project,scenario,revision,store=None):
    """Idempotent business retries must not mistake BUILT SQL state for files."""
    if not generated_enabled():return
    context(db,user,project,scenario,revision)
    row=find_generated(db,project,scenario,revision,'glb')
    if not row or row.metadata_json.get('publication_state')!='PUBLISHED':
        raise HTTPException(409,'Saved build requires generated-file reconciliation before success')
    if store is None:
        from app.api.routes.files import private_store
        store=private_store()
    download(db,user,project,row.metadata_json['key'],store)

def document_digest(revision):
    try:
        raw=json.dumps(revision.document_json,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    except (ValueError,TypeError):raise HTTPException(409,'Unsupported saved document') from None
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()

def generated_binding(db,user,project,scenario,revision,digest):
    saved=context(db,user,project,scenario,revision)
    # Re-read persisted/transactional state rather than trust an expired caller
    # snapshot. No latest-revision substitution for an exact requested record.
    db.refresh(saved)
    if document_digest(saved)!=digest:raise HTTPException(409,'Saved document binding changed')
    return saved

def receipt_row(db,user,project,key):
    proj,_,_=require_project_access(db,project,user,min_role='viewer')
    row=db.query(GeneratedFile).filter_by(project_id=project,file_url='/files/'+key).populate_existing().one_or_none()
    if not row or not isinstance(row.metadata_json,dict) or row.metadata_json.get('private_file_version')!=1:
        raise HTTPException(404,'Private file unavailable')
    context(db,user,project,row.design_scenario_id,row.model_revision_id,min_role='viewer')
    validate_receipt(row,project,key)
    if row.metadata_json.get('generated_kind'):
        m=row.metadata_json
        if m.get('owner_user_id') not in (user,proj.user_id):
            from app.db.models import ProjectMember,User
            from app.core.project_access import SERVICE_ACTOR_ROLE
            is_member=db.query(ProjectMember.id).filter_by(project_id=project,user_id=m.get('owner_user_id')).first() is not None
            is_service=db.query(User.id).filter_by(id=m.get('owner_user_id'),role=SERVICE_ACTOR_ROLE).first() is not None
            if not (is_member or is_service):raise HTTPException(404,'Private file unavailable')
        generated_binding(db,user,project,row.design_scenario_id,row.model_revision_id,m['document_sha256'])
    return row

def validate_receipt(row,project,key):
    m=row.metadata_json
    valid=(isinstance(key,str) and re.fullmatch(r'projects/'+str(project)+r'/private/[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',key)
        and isinstance(m,dict) and m.get('private_file_version')==1
        and m.get('key')==key and row.file_url=='/files/'+key
        and (row.file_type=='private' or row.file_type in SUPPORTED_GENERATED_KINDS and m.get('generated_kind')==row.file_type)
        and isinstance(m.get('sha256'),str) and re.fullmatch(r'[a-f0-9]{64}',m['sha256'])
        and m.get('generation')=='local-sha256:'+m['sha256']
        and type(m.get('size_bytes')) is int and 0<m['size_bytes']<=MAX_BYTES
        and m.get('publication_state') in ('PENDING','PUBLISHED'))
    if not valid:raise HTTPException(503,'Private file receipt is invalid')
    if m.get('generated_kind'):
        if (m['generated_kind'] not in SUPPORTED_GENERATED_KINDS or type(m.get('owner_user_id')) is not int
                or not isinstance(m.get('document_sha256'),str) or not re.fullmatch('[a-f0-9]{64}',m['document_sha256'])
                or m.get('project_id')!=row.project_id or m.get('scenario_id')!=row.design_scenario_id
                or m.get('model_revision_id')!=row.model_revision_id
                or m.get('digest_format')!='sorted-json-utf8-v1'):
            raise HTTPException(503,'Generated file binding is invalid')

def reserve_generated(db,user,project,scenario,revision,kind,digest,data,*,filename_override=None,media_type=None):
    """Flush into caller's SQL transaction, NEVER commit a model save here.

    Caller holds the existing project write lock. The revision and reservation
    must commit together before any filesystem write. No implicit retry/regeneration.
    """
    saved=generated_binding(db,user,project,scenario,revision,digest)
    from app.services.assistant.storage import lock_project
    lock_project(db,project)
    if kind not in SUPPORTED_GENERATED_KINDS or not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:
        raise HTTPException(413,'Generated file rejected')
    existing=find_generated(db,project,scenario,revision,kind)
    if existing:raise HTTPException(409,'Generated publication already reserved; reconcile existing receipt')
    default_filename={
        'excavation_glb':'model_excavation.glb',
        'landxml':'alignment_landxml.xml',
        'zip':'deliverables.zip',
    }.get(kind,f'model.{kind}')
    filename=filename_override if (filename_override and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',filename_override)) else default_filename
    key=f'projects/{project}/private/{uuid.uuid4().hex}/{filename}'
    sha=hashlib.sha256(data).hexdigest()
    meta=dict(private_file_version=1,publication_state='PENDING',key=key,sha256=sha,
        generation='local-sha256:'+sha,size_bytes=len(data),generated_kind=kind,owner_user_id=user,
        project_id=project,scenario_id=scenario,model_revision_id=revision,revision_number=saved.revision_number,
        document_sha256=digest,digest_format='sorted-json-utf8-v1')
    if filename_override:meta['filename']=filename
    if media_type:meta['media_type']=media_type
    if kind in ('glb','excavation_glb'):meta['frame']='local_meters'
    row=GeneratedFile(project_id=project,design_scenario_id=scenario,model_revision_id=revision,file_type=kind,file_url='/files/'+key,
        metadata_json=meta)
    db.add(row);db.flush()
    return row

def find_generated(db,project,scenario,revision,kind):
    rows=db.query(GeneratedFile).filter_by(project_id=project,design_scenario_id=scenario,model_revision_id=revision).filter(GeneratedFile.file_type.in_(['private',kind])).all()
    found=[r for r in rows if isinstance(r.metadata_json,dict) and r.metadata_json.get('generated_kind')==kind]
    if len(found)>1:raise HTTPException(409,'Duplicate generated receipts require operator review')
    return found[0] if found else None

def finish_generated(db,user,project,key,data,store,*,allow_non_pg:bool=False):
    # Only committed reservations are eligible. Caller must have committed and
    # callers must not use this helper inside an outer model-save transaction.
    from app.core.config import settings
    from app.core.startup_security import is_secure_environment
    from app.services.assistant.storage import lock_project
    lock_project(db,project)
    row=receipt_row(db,user,project,key);m=row.metadata_json
    if len(data)!=m['size_bytes'] or hashlib.sha256(data).hexdigest()!=m['sha256']:
        raise HTTPException(409,'Generated bytes do not match the immutable reservation')
    file_id,revision_id=row.id,row.model_revision_id
    from sqlalchemy.orm import Session
    from sqlalchemy.engine import Engine
    bind=db.get_bind()
    if isinstance(bind,Engine) and bind.dialect.name=='postgresql':
        with Session(bind=bind) as committed:
            saved=committed.get(GeneratedFile,file_id)
            if saved is None or saved.metadata_json!=m:
                raise HTTPException(503,'Generated reservation is not independently visible as committed')
    else:
        if not allow_non_pg or is_secure_environment(settings.ENVIRONMENT):
            raise HTTPException(503,'Independent PostgreSQL reservation visibility is required')
        saved=db.get(GeneratedFile,file_id)
        if saved is None or saved.metadata_json!=m:
            raise HTTPException(503,'Generated reservation is not visible as committed')
    if m['publication_state']=='PUBLISHED':return download(db,user,project,key,store)
    try:
        if len(data)!=m['size_bytes'] or hashlib.sha256(data).hexdigest()!=m['sha256']:raise PrivateFileError('GENERATED_BYTES_CHANGED')
        if store is not None:
            returned=store.write(db,user,project,key,data)
            if any(returned.get(k)!=m[k] for k in ('key','generation','sha256')) or returned.get('url')!=row.file_url:raise PrivateFileError('RECEIPT_MISMATCH')
            return reconcile(db,user,project,key,store)
        storage_root=Path(settings.LOCAL_STORAGE_DIR).resolve()
        target=(storage_root/key).resolve()
        if not target.is_relative_to(storage_root):raise PrivateFileError('INVALID_PATH')
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp_name=None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as tf:
                tmp_name=tf.name
                tf.write(data)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_name,target)
            tmp_name=None
        finally:
            if tmp_name:
                Path(tmp_name).unlink(missing_ok=True)
        read_back=target.read_bytes()
        if len(read_back)!=m['size_bytes'] or hashlib.sha256(read_back).hexdigest()!=m['sha256']:
            raise PrivateFileError('INTEGRITY')
        mark(db,row,'PUBLISHED')
        return row,read_back
    except Exception:
        db.rollback()
        raise HTTPException(503,detail={'message':'Generated file unconfirmed; saved reservation requires reconciliation','file_id':file_id,'model_revision_id':revision_id}) from None

def generated_export(db,user,project,scenario,revision,kind,digest,build,store,*,filename_override=None,media_type=None):
    from app.services.assistant.storage import lock_project
    lock_project(db,project)
    generated_binding(db,user,project,scenario,revision,digest)
    row=find_generated(db,project,scenario,revision,kind)
    if row:
        # A failed earlier request never silently becomes a new generation.
        # Existing immutable bytes are reused only after exact readback.
        if row.metadata_json.get('publication_state')!='PUBLISHED':raise HTTPException(409,'Generated publication pending; reconcile existing receipt')
        return download(db,user,project,row.metadata_json['key'],store)
    data=build()
    row=reserve_generated(db,user,project,scenario,revision,kind,digest,data,filename_override=filename_override,media_type=media_type)
    key=row.metadata_json['key']
    try:db.commit()
    except Exception:
        db.rollback();raise HTTPException(503,'Generated reservation commit unconfirmed') from None
    return finish_generated(db,user,project,key,data,store)


def record_local_export_receipt(
    db,
    *,
    project_id: int,
    scenario_id: int,
    revision_id: int,
    revision_number: int,
    kind: str,
    digest: str,
    data: bytes,
    media_type: str,
    filename: str,
) -> GeneratedFile:
    """Persist verified export bytes and upsert a PUBLISHED GeneratedFile receipt when generated_enabled() is False."""
    from app.services.storage import save_file
    safe_name = filename if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,120}', filename) else f'model.{kind}'
    storage_key = f'projects/{project_id}/scenario_{scenario_id}/revision_{revision_number}/{safe_name}'
    file_url = save_file(storage_key, data, media_type)
    sha = hashlib.sha256(data).hexdigest()
    meta = {
        'generated_kind': kind,
        'publication_state': 'PUBLISHED',
        'sha256': sha,
        'document_sha256': digest,
        'size_bytes': len(data),
        'media_type': media_type,
        'filename': safe_name,
        'project_id': project_id,
        'scenario_id': scenario_id,
        'model_revision_id': revision_id,
        'revision_number': revision_number,
        'digest_format': 'sorted-json-utf8-v1',
        'storage_key': storage_key,
    }
    if kind in ('glb', 'excavation_glb'):
        meta['frame'] = 'local_meters'
    existing = (
        db.query(GeneratedFile)
        .filter_by(project_id=project_id, design_scenario_id=scenario_id, model_revision_id=revision_id, file_type=kind)
        .first()
    )
    if existing is None:
        existing = GeneratedFile(
            project_id=project_id,
            design_scenario_id=scenario_id,
            model_revision_id=revision_id,
            file_type=kind,
            file_url=file_url,
            metadata_json=meta,
        )
        db.add(existing)
    else:
        existing.file_url = file_url
        existing.metadata_json = meta
    db.commit()
    db.refresh(existing)
    return existing

def mark(db,row,state):
    row.metadata_json={**row.metadata_json,'publication_state':state}
    db.commit()

def reconcile(db,user,project,key,store):
    row=receipt_row(db,user,project,key);m=row.metadata_json
    if m.get('publication_state') not in ('PENDING','PUBLISHED'):raise HTTPException(409,'Private file requires operator review')
    try:
        data=store.read(db,user,project,key,m['generation'],m['sha256'])
        if len(data)!=m['size_bytes'] or hashlib.sha256(data).hexdigest()!=m['sha256']:raise PrivateFileError('INTEGRITY')
        if m['publication_state']=='PENDING':mark(db,row,'PUBLISHED')
        return row,data
    except Exception as e:
        db.rollback()
        if isinstance(e,HTTPException):raise
        # Do not trust a failed commit's in-memory state. PENDING remains safe.
        raise HTTPException(503,'Private file publication/integrity is unavailable') from None

def publish(db,user,project,scenario,revision,name,data,store):
    context(db,user,project,scenario,revision,min_role='editor')
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',name):raise HTTPException(400,'Invalid attachment name')
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:raise HTTPException(413,'Attachment size rejected')
    key=f'projects/{project}/private/{uuid.uuid4().hex}/{name}'
    sha=hashlib.sha256(data).hexdigest();generation='local-sha256:'+sha
    row=GeneratedFile(project_id=project,design_scenario_id=scenario,model_revision_id=revision,
        file_type='private',file_url='/files/'+key,metadata_json={'private_file_version':1,'publication_state':'PENDING',
        'key':key,'sha256':sha,'generation':generation,'size_bytes':len(data)})
    try:db.add(row);db.commit();db.refresh(row)
    except Exception:
        db.rollback();raise HTTPException(503,'Private file reservation unavailable') from None
    try:
        returned=store.write(db,user,project,key,data)
        if any(returned.get(k)!=v for k,v in {'key':key,'generation':generation,'sha256':sha,'url':'/files/'+key}.items()):raise PrivateFileError('RECEIPT_MISMATCH')
        confirmed,_=reconcile(db,user,project,key,store)
        return confirmed
    except Exception as e:
        db.rollback()
        if isinstance(e,HTTPException):raise
        raise HTTPException(503,'Private file write unconfirmed; retained for reconciliation') from None

def download(db,user,project,key,store):
    from app.services.assistant.artifact_outbox import assert_artifacts_published_or_409
    row=receipt_row(db,user,project,key)
    assert_artifacts_published_or_409(db,project,revision_id=row.model_revision_id,kind=row.metadata_json.get('generated_kind'),key=key)
    if row.metadata_json.get('publication_state')!='PUBLISHED':
        raise HTTPException(409,detail={'code':'ARTIFACT_PUBLISHING','message':'Artifact publication is still in progress.'})
    return reconcile(db,user,project,key,store)
