"""Additional original-router HTTP assertions. Only the guarded driver runs it."""
def run(client,store,check):
    import uuid,hashlib,json
    from copy import deepcopy
    from unittest.mock import patch
    from app.core.config import settings
    from app.core.security import create_access_token
    from app.db.session import SessionLocal
    from app.db.models import User,Project,DesignScenario,ModelRevision,GeneratedFile
    from app.api.routes import files,model_revisions
    from app.services import private_publication as p
    from fastapi import HTTPException
    suffix=uuid.uuid4().hex
    with SessionLocal() as db:
        a=User(name='SYNTHETIC generated publication',email=suffix+'@example.invalid',role='user',plan='free')
        b=User(name='SYNTHETIC foreign publication',email='foreign-'+suffix+'@example.invalid',role='user',plan='free')
        db.add_all([a,b]);db.flush()
        project=Project(user_id=a.id,name='SYNTHETIC generated files '+suffix,project_type='unclassified',units='metric')
        db.add(project);db.flush()
        scenario=DesignScenario(project_id=project.id,name='SYNTHETIC publication',status='completed')
        db.add(scenario);db.commit()
        pid,sid,aid=project.id,scenario.id,a.id
        headers={'Authorization':'Bearer '+create_access_token(a.id)}
        foreign={'Authorization':'Bearer '+create_access_token(b.id)}
    doc=dict(schema_version=1,project_id=pid,scenario_id=sid,project_type='unclassified',units='metric',
        components=[dict(id='synthetic-box',name='Synthetic conceptual box',category='columns',catalog_id='str_rcc_column',
                        identity=dict(component_id='synthetic-box',catalog_id='str_rcc_column',family='rcc_structural',variant='RCC-COL-400X400',domain='structural'),
                        metadata=dict(catalog_id='str_rcc_column',variant_id='RCC-COL-400X400'),
                        geometry=dict(kind='box',size=[.4,.4,3]),
                        transform=dict(position=[0,0,1.5],rotation_deg=[0,0,0],scale=[1,1,1]),material=dict(color='#888888'))])
    revs=f'/api/projects/{pid}/scenarios/{sid}/model-revisions'
    export=f'/api/projects/{pid}/exports'
    factory=files.private_store;old_enabled=settings.PRIVATE_GENERATED_FILES_ENABLED;old_usage=settings.USAGE_LIMITS_ENABLED
    files.private_store=lambda:store
    settings.PRIVATE_GENERATED_FILES_ENABLED=True;settings.USAGE_LIMITS_ENABLED=True
    try:
        def save(base,document=doc):return client.post(revs,headers=headers,json=dict(base_revision_id=base,document=document,source='manual_edit'))
        response=save(None);check(response.status_code==200,'Protected GLB Save succeeds through original revision route')
        saved=response.json();rid=saved['id'];url=saved['model_url']
        digest=hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        with SessionLocal() as db:
            row=p.find_generated(db,pid,sid,rid,'glb');meta=deepcopy(row.metadata_json)
        check(meta['publication_state']=='PUBLISHED' and meta['owner_user_id']==aid and meta['document_sha256']==digest
              and meta['project_id']==pid and meta['scenario_id']==sid and meta['model_revision_id']==rid and meta['frame']=='local_meters',
              'Saved GLB binds owner, scenario, exact revision, metre frame and document digest')
        r=client.get(url,headers=headers);glb=r.content
        check(r.status_code==200 and glb[:4]==b'glTF' and hashlib.sha256(glb).hexdigest()==meta['sha256'],'Real generated GLB bytes match saved receipt')
        check(client.get(url,headers=foreign).status_code==404,'Foreign generated GLB denied')
        check(save(None).status_code==409,'Stale Save cannot reserve another GLB')
        reopened=client.get(revs+f'/{rid}',headers=headers)
        check(reopened.status_code==200 and reopened.json()['document']==doc,'Fresh HTTP/database session reopens exact saved model')
        for _ in range(2):
            r=client.get(export+'/model.glb',params={'revision_id':rid},headers=headers)
            check(r.status_code==200 and r.content==glb and r.headers['x-struvo-document-sha256']==digest,'GLB export reuses verified immutable saved bytes')
        params=dict(mode='exact_revision',scenario_id=sid,revision_id=rid)
        check(client.get(export+'/pdf',headers=headers).status_code==409,'Unbound planning PDF excluded from protected snapshot publication')
        r=client.get(export+'/pdf',params=params,headers=headers)
        check(r.status_code==200 and r.content.startswith(b'%PDF'),'Real exact-revision PDF generated and published')
        pdf=r.content
        check(r.headers['x-struvo-document-sha256']==digest and r.headers['x-struvo-file-sha256']==hashlib.sha256(pdf).hexdigest(),'PDF identity and byte digest agree')
        second=client.get(export+'/pdf',params=params,headers=headers)
        check(second.status_code==200 and second.content==pdf,'Repeat PDF exports reuse identical saved bytes')
        with SessionLocal() as db:
            row=p.find_generated(db,pid,sid,rid,'pdf');pdf_url=row.file_url;pdf_id=row.id
            check(row.metadata_json['document_sha256']==digest,'PDF database receipt binds the saved document')
        check(client.get(pdf_url,headers=headers).content==pdf,'Receipt URL serves the same PDF bytes under normal quota')
        check(client.get(pdf_url,headers=foreign).status_code==404,'Foreign PDF receipt access denied')
        check(client.get(export+'/pdf',params={**params,'scenario_id':sid+214748000},headers=headers).status_code==404,'Mismatched PDF scenario denied without latest substitution')
        check(client.get(export+'/pdf',params=params,headers=foreign).status_code==404,'Foreign exact PDF denied')
        # New revision failure: SQL save survives; incomplete file is not success.
        changed=deepcopy(doc);changed['components'][0]['geometry']['size'][0]=.45
        store.fault='after_write'
        failed=save(rid,changed)
        check(failed.status_code==503,'Interrupted generated GLB cannot acknowledge successful Save/publication')
        store.fault=None
        with SessionLocal() as db:
            revision=db.query(ModelRevision).filter_by(project_id=pid).order_by(ModelRevision.id.desc()).first()
            new_id=revision.id;row=p.find_generated(db,pid,sid,new_id,'glb');pending_id=row.id;pending_url=row.file_url
            check(row.metadata_json['publication_state']=='PENDING' and revision.document_json==changed,'Revision and pending GLB reservation committed together before file write')
        check(client.get(pending_url,headers=headers).status_code==404,'Pending generated GLB not downloadable')
        listing=client.get(export+'/files',headers=headers)
        check(listing.status_code==200 and not any(x['id']==pending_id for x in listing.json()),'Pending GLB excluded from available-file listing')
        check(client.get(export+'/model.glb',params={'revision_id':new_id},headers=headers).status_code==409,'Pending export cannot create a duplicate publication')
        rec=client.post(f'/api/projects/{pid}/files/private/{pending_id}/reconcile',headers=headers)
        check(rec.status_code==200 and client.get(pending_url,headers=headers).status_code==200,'Verified full GLB recovers through existing reconciliation route')
        # Old exact PDF stays tied to old document even after a newer save.
        r=client.get(export+'/pdf',params=params,headers=headers)
        check(r.status_code==200 and r.content==pdf and r.headers['x-struvo-revision-id']==str(rid),'New revision never changes an old exact-revision PDF')
        store.fault='after_write'
        new_params={**params,'revision_id':new_id}
        check(client.get(export+'/pdf',params=new_params,headers=headers).status_code==503,'Interrupted PDF publication never returns successful report bytes')
        store.fault=None
        check(client.get(export+'/pdf',params=new_params,headers=headers).status_code==409,'Interrupted PDF cannot silently regenerate a duplicate')
        with SessionLocal() as db:
            interrupted_pdf=p.find_generated(db,pid,sid,new_id,'pdf');interrupted_pdf_id=interrupted_pdf.id
        check(client.post(f'/api/projects/{pid}/files/private/{interrupted_pdf_id}/reconcile',headers=headers).status_code==200,'Exact PDF readback reconciles a complete interrupted write')
        with SessionLocal() as db:
            revision=db.get(ModelRevision,rid)
            try:p.generated_binding(db,aid,pid,sid,rid,'0'*64);denied=False
            except HTTPException as e:denied=e.status_code==409
            check(denied,'Conflicting document digest rejected')
            try:p.reserve_generated(db,aid,pid,sid,rid,'pdf',digest,b'fake');denied=False
            except HTTPException as e:denied=e.status_code==409
            check(denied,'Duplicate reservation rejected')
        # Verify a SQL rollback leaves no reservation/file side effect.
        with SessionLocal() as db:
            # Separate fresh scenario/revision for an uncommitted reservation;
            # never reuse an existing PDF identity to manufacture test success.
            other=DesignScenario(project_id=pid,name='SYNTHETIC rollback only',status='completed');db.add(other);db.flush()
            uncommitted_doc={**doc,'scenario_id':other.id}
            revision=ModelRevision(project_id=pid,design_scenario_id=other.id,revision_number=1,document_json=uncommitted_doc,source='manual_edit',user_id=aid)
            db.add(revision);db.flush()
            reserved=p.reserve_generated(db,aid,pid,other.id,revision.id,'pdf',p.document_digest(revision),b'SYNTHETIC uncommitted bytes')
            key=reserved.metadata_json['key'];uncommitted_id=reserved.id
            try:p.finish_generated(db,aid,pid,key,b'SYNTHETIC uncommitted bytes',store);denied=False
            except HTTPException as e:denied=e.status_code==503
            check(denied and not store.path(key).exists(),'Uncommitted SQL reservation cannot write file bytes')
            db.rollback()
        with SessionLocal() as db:check(db.get(GeneratedFile,uncommitted_id) is None,'Rolled-back reservation absent in fresh database session')
        # Exhaust this NEW disposable free account only by ordinary requests.
        # No quota rows, plan limits, clock or historical accounts are modified.
        for _ in range(12):
            r=client.get(export+'/pdf',params=params,headers=headers)
            if r.status_code==429:break
            check(r.status_code==200,'Allowed PDF remains valid before ordinary quota exhaustion')
        check(r.status_code==429 and r.json()['detail']['code']=='usage_limit_exceeded','Normal daily PDF quota remains enforced')
        check(client.get(pdf_url,headers=headers).status_code==429,'Receipt URL cannot bypass exhausted PDF quota')
        # Post-quota file integrity tests use GLB, not a quota bypass.
        with SessionLocal() as db:row=p.find_generated(db,pid,sid,new_id,'glb');key=row.metadata_json['key']
        store.path(key).write_bytes(b'SYNTHETIC corruption')
        check(client.get(pending_url,headers=headers).status_code==503,'Corrupt generated GLB fails SHA readback')
        store.path(key).unlink()
        check(client.get(pending_url,headers=headers).status_code==503,'Missing generated GLB fails closed')
        # Inject only the final SQL publication commit failure. Model revision
        # and reservation commit normally through the actual HTTP save route.
        real_mark=p.mark
        def fail_publication_commit(db,row,state):
            with patch.object(db,'commit',side_effect=RuntimeError('synthetic final SQL interruption')):
                real_mark(db,row,state)
        with patch.object(p,'mark',side_effect=fail_publication_commit):
            failed=save(new_id,changed)
        check(failed.status_code==503,'Generated publication SQL commit failure returns no successful Save acknowledgement')
        with SessionLocal() as db:
            newest=db.query(ModelRevision).filter_by(project_id=pid,design_scenario_id=sid).order_by(ModelRevision.id.desc()).first()
            new_id=newest.id;row=p.find_generated(db,pid,sid,new_id,'glb');failed_id=row.id
            check(row.metadata_json['publication_state']=='PENDING','Failed final commit leaves real SQL pending receipt with retained saved revision')
        check(client.post(f'/api/projects/{pid}/files/private/{failed_id}/reconcile',headers=headers).status_code==200,
              'Generated receipt recovers after final publication SQL failure')
        with SessionLocal() as db:
            user=db.get(User,aid)
            try:model_revisions.persist_revision(pid,sid,model_revisions.RevisionCreate(base_revision_id=new_id,document=changed),db,user,commit=False);denied=False
            except HTTPException as e:denied=e.status_code==503
            check(denied,'Uncoordinated outer transaction rejected without implicit commit')
            db.rollback()
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:save(new_id,changed),range(2)))
        check(sorted(r.status_code for r in results)==[200,409],'Concurrent saves serialize to one accepted revision and one stale conflict')
        accepted=next(r.json() for r in results if r.status_code==200)
        with SessionLocal() as db:
            found=p.find_generated(db,pid,sid,accepted['id'],'glb')
            check(found is not None and found.metadata_json['publication_state']=='PUBLISHED','Concurrent Save leaves one verified GLB receipt for the accepted revision')
    finally:
        store.fault=None;files.private_store=factory
        settings.PRIVATE_GENERATED_FILES_ENABLED=old_enabled;settings.USAGE_LIMITS_ENABLED=old_usage
