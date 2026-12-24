"""Authenticated file serving with path traversal protection."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.project_access import require_project_access
from app.core.startup_security import is_secure_environment, staging_cloud_run_admitted
from app.core.security import get_current_user, get_current_user_id
from app.db.models import User
from app.db.session import SessionLocal, get_db
from app.services.audit import log_audit_event
from app.services.rate_limit import enforce_rate_limit
from app.services.usage import enforce_usage_limit, record_usage_event

router = APIRouter(tags=["files"])

def _authorize_project_viewer(project_id: int, db: Session, user_id: int):
    return require_project_access(db, project_id, user_id, min_role="viewer")[0]


def private_store():
    # Deliberately unavailable until protected runtime qualification. Tests may
    # inject an explicit storage fixture; identities/ownership are never replaced.
    from app.core.startup_security import enforce_qualified_dependencies
    from app.services.private_local import PrivateLocal,PrivateFileError
    if is_secure_environment(settings.ENVIRONMENT):enforce_qualified_dependencies(settings)
    if not settings.LOCAL_SYNTHETIC_DATA_ROOT or not settings.AUTH_REQUIRE_JWT:
        raise HTTPException(503,'Private storage runtime is not qualified')
    import os
    if os.name!='posix':raise HTTPException(503,'Linux private storage is not qualified on this runtime')
    try:return PrivateLocal(settings.LOCAL_STORAGE_DIR,'struvocivil_private',_authorize_project_viewer)
    except PrivateFileError:raise HTTPException(503,'Private storage unavailable') from None

@router.post('/api/projects/{project_id}/files/private',status_code=201)
async def upload_private(project_id:int,scenario_id:int,revision_id:int,name:str,request:Request,
                         db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.services.private_publication import context,publish
    from app.services.private_local import MAX_BYTES
    if not settings.AUTH_REQUIRE_JWT:raise HTTPException(503,'Enforced identity required')
    context(db,user.id,project_id,scenario_id,revision_id,min_role='editor')
    store=private_store()
    enforce_rate_limit('file.download',user_id=user.id,request=request)
    if request.headers.get('content-type','').split(';')[0]!='application/octet-stream':raise HTTPException(415,'Opaque attachments only')
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>MAX_BYTES:raise HTTPException(413,'Attachment size rejected')
        data.extend(chunk)
    row=publish(db,user.id,project_id,scenario_id,revision_id,name,bytes(data),store)
    return {'id':row.id,'project_id':project_id,'scenario_id':scenario_id,'model_revision_id':revision_id,
            'url':row.file_url,'receipt':row.metadata_json}

@router.post('/api/projects/{project_id}/files/private/{file_id}/reconcile')
def reconcile_private(project_id:int,file_id:int,request:Request,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    from app.db.models import GeneratedFile
    from app.services.private_publication import reconcile
    from app.core.project_access import require_project_access
    if not settings.AUTH_REQUIRE_JWT:raise HTTPException(503,'Enforced identity required')
    require_project_access(db,project_id,user.id,min_role='viewer')
    enforce_rate_limit('file.download',user_id=user.id,request=request)
    row=db.query(GeneratedFile).filter_by(id=file_id,project_id=project_id).one_or_none()
    if not row or not isinstance(row.metadata_json,dict) or row.metadata_json.get('private_file_version')!=1:raise HTTPException(404,'Private file unavailable')
    from app.services.private_publication import validate_receipt
    validate_receipt(row,project_id,row.metadata_json.get('key'))
    confirmed,_=reconcile(db,user.id,project_id,row.metadata_json['key'],private_store())
    return {'id':confirmed.id,'receipt':confirmed.metadata_json}

_PROJECT_PREFIX = re.compile(r"^projects/(\d+)/")


def _safe_local_path(file_path: str) -> Path:
    if not file_path or file_path.startswith("/") or ".." in file_path.replace("\\", "/"):
        raise HTTPException(400, "Invalid file path")
    root = Path(settings.LOCAL_STORAGE_DIR).resolve()
    target = (root / file_path).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(400, "Invalid file path")
    if not target.is_file():
        raise HTTPException(404, "File not found")
    return target


def _enforce_file_access(file_path: str, user_id: int, db: Session) -> None:
    if not settings.AUTH_REQUIRE_JWT:
        return
    match = _PROJECT_PREFIX.match(file_path.replace("\\", "/"))
    if not match:
        raise HTTPException(403, "File access denied")
    from app.core.project_access import require_project_access
    require_project_access(db, int(match.group(1)), user_id, min_role="viewer")


@router.get("/files/{file_path:path}")
def serve_local_file(
    file_path: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Serve local storage files. Public in dev; JWT + project ownership in production."""
    _enforce_file_access(file_path, user.id, db)
    norm_path = file_path.replace("\\", "/")
    path_match = _PROJECT_PREFIX.match(norm_path)
    if path_match:
        from app.services.assistant.artifact_outbox import assert_artifacts_published_or_409
        assert_artifacts_published_or_409(db, int(path_match.group(1)), key=norm_path)
    if re.match(r'^projects/[0-9]+/private(?:/|$)',norm_path):
        from app.services.private_publication import download
        if not settings.AUTH_REQUIRE_JWT:raise HTTPException(503,'Enforced identity required')
        if '\\' in file_path or '%' in file_path or '..' in file_path:raise HTTPException(400,'Invalid private object identity')
        project_id=int(file_path.split('/')[1])
        enforce_rate_limit('file.download',user_id=user.id,request=request)
        enforce_usage_limit(db,user,'file.download',request=request)
        row,data=download(db,user.id,project_id,file_path,private_store())
        # Receipt URLs must not become a second, quota-free PDF download API.
        if row.metadata_json.get('generated_kind')=='pdf':
            enforce_usage_limit(db,user,'export.pdf',project_id=project_id,request=request)
            record_usage_event(db,user_id=user.id,event_type='export.pdf',project_id=project_id,
                               metadata={'file_id':row.id,'model_revision_id':row.model_revision_id})
        if settings.USAGE_LIMITS_ENABLED:
            record_usage_event(db,user_id=user.id,event_type='file.download',project_id=project_id,metadata={'file_id':row.id})
        log_audit_event(db,user_id=user.id,action='file.download',entity_type='file',entity_id=str(row.id),
                        project_id=project_id,metadata={'sha256':row.metadata_json['sha256']},request=request)
        return Response(data,media_type='application/octet-stream',headers={
            'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
            'Content-Security-Policy':"sandbox; default-src 'none'",'Content-Disposition':'attachment',
            'X-Struvo-File-Sha256':row.metadata_json['sha256']})
    if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
        raise HTTPException(503, 'Qualified private downloads with exact saved object identity are required')
    if settings.AUTH_REQUIRE_JWT or settings.USAGE_LIMITS_ENABLED:
        enforce_rate_limit("file.download", user_id=user.id, request=request)
        enforce_usage_limit(db, user, "file.download", request=request)
    target = _safe_local_path(file_path)
    match = _PROJECT_PREFIX.match(file_path.replace("\\", "/"))
    project_id = int(match.group(1)) if match else None
    if settings.AUTH_REQUIRE_JWT:
        audit_db = SessionLocal()
        try:
            log_audit_event(
                audit_db,
                user_id=user.id,
                action="file.download",
                entity_type="file",
                entity_id=file_path,
                project_id=project_id,
                metadata={"file_name": target.name},
                request=request,
            )
        finally:
            audit_db.close()
    if settings.USAGE_LIMITS_ENABLED:
        record_usage_event(
            db,
            user_id=user.id,
            event_type="file.download",
            project_id=project_id,
            metadata={"file_name": target.name},
        )
    if staging_cloud_run_admitted(settings):
        from app.services.storage import read_staging_gcs_file
        found = read_staging_gcs_file(file_path.replace("\\", "/"))
        if found is None:
            raise HTTPException(404, "File not found")
        data, media_type = found
        return Response(data, media_type=media_type, headers={"Cache-Control": "private, no-store"})
    return FileResponse(target)
