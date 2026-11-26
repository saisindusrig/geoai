"""Receipt publication on existing GeneratedFile rows; no runtime admission.

PENDING is committed before immutable file creation. Only verified readback can
be committed as PUBLISHED. Uncertain writes/commits retain a non-downloadable
record; reconciliation never deletes files or manufactures a receipt.
"""
import hashlib
import re
import uuid
from fastapi import HTTPException
from app.db.models import GeneratedFile,ModelRevision
from app.api.routes.projects import get_owned_project
from app.services.private_local import PrivateFileError,MAX_BYTES

def context(db,user,project,scenario,revision):
    get_owned_project(project,db,user)
    r=db.query(ModelRevision).filter_by(id=revision,project_id=project,design_scenario_id=scenario).one_or_none()
    if not r:raise HTTPException(404,'Saved file context unavailable')

def receipt_row(db,user,project,key):
    get_owned_project(project,db,user)
    row=db.query(GeneratedFile).filter_by(project_id=project,file_url='/files/'+key).one_or_none()
    if not row or not isinstance(row.metadata_json,dict) or row.metadata_json.get('private_file_version')!=1:
        raise HTTPException(404,'Private file unavailable')
    context(db,user,project,row.design_scenario_id,row.model_revision_id)
    validate_receipt(row,project,key)
    return row

def validate_receipt(row,project,key):
    m=row.metadata_json
    valid=(isinstance(key,str) and re.fullmatch(r'projects/'+str(project)+r'/private/[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',key)
        and isinstance(m,dict) and m.get('private_file_version')==1
        and m.get('key')==key and row.file_url=='/files/'+key and row.file_type=='private'
        and isinstance(m.get('sha256'),str) and re.fullmatch(r'[a-f0-9]{64}',m['sha256'])
        and m.get('generation')=='local-sha256:'+m['sha256']
        and type(m.get('size_bytes')) is int and 0<m['size_bytes']<=MAX_BYTES
        and m.get('publication_state') in ('PENDING','PUBLISHED'))
    if not valid:raise HTTPException(503,'Private file receipt is invalid')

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
    context(db,user,project,scenario,revision)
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
    row=receipt_row(db,user,project,key)
    if row.metadata_json.get('publication_state')!='PUBLISHED':raise HTTPException(404,'Private file unavailable')
    return reconcile(db,user,project,key,store)
