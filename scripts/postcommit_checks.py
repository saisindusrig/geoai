"""Explicit coordinator checks using real PostgreSQL plus the Windows fixture.
No proposal approval/native CAD execution is simulated as runtime acceptance.
"""
def run(client,store,check,run_root):
    import uuid,hashlib,json
    from copy import deepcopy
    from concurrent.futures import ThreadPoolExecutor
    from fastapi import HTTPException
    from app.core.config import settings
    from app.core.security import create_access_token
    from app.db.session import SessionLocal
    from app.db.models import User,Project,DesignScenario,ModelRevision,GeneratedFile
    from app.api.routes import model_revisions as m,files
    from app.services import private_publication as p
    with SessionLocal() as db:
        u=User(name='SYNTHETIC postcommit',email=uuid.uuid4().hex+'@example.invalid',role='user',plan='free');db.add(u);db.flush()
        project=Project(user_id=u.id,name='SYNTHETIC postcommit',project_type='unclassified',units='metric');db.add(project);db.flush()
        scenario=DesignScenario(project_id=project.id,name='SYNTHETIC postcommit',status='completed');db.add(scenario);db.commit()
        uid,pid,sid=u.id,project.id,scenario.id
        headers={'Authorization':'Bearer '+create_access_token(uid)}
    doc=dict(schema_version=1,project_id=pid,scenario_id=sid,project_type='unclassified',units='metric',components=[
        dict(id='synthetic-postcommit',category='columns',catalog_id='str_rcc_column',
             identity=dict(component_id='synthetic-postcommit',catalog_id='str_rcc_column',family='rcc_structural',variant='RCC-COL-400X400',domain='structural'),
             metadata=dict(catalog_id='str_rcc_column',variant_id='RCC-COL-400X400'),
             geometry=dict(kind='box',size=[.4,.4,3]),
             transform=dict(position=[0,0,1.5],rotation_deg=[0,0,0],scale=[1,1,1]))])
    old=settings.PRIVATE_GENERATED_FILES_ENABLED;factory=files.private_store
    settings.PRIVATE_GENERATED_FILES_ENABLED=True;files.private_store=lambda:store
    def stage(db,base=None):
        coordinator=p.post_commit_coordinator(db,uid,pid)
        result=m.persist_revision(pid,sid,m.RevisionCreate(base_revision_id=base,document=deepcopy(doc)),db,db.get(User,uid),commit=False,publication=coordinator)
        return coordinator,result
    try:
        with SessionLocal() as db:
            c,result=stage(db)
            check(result['model_url'] is None and result['publication_state']=='UNCOMMITTED','Outer revision never advertises an uncommitted model URL')
            try:c.finish();denied=False
            except HTTPException as e:denied=e.status_code==503
            check(denied,'Missing coordinator preparation cannot publish')
            revision=db.get(ModelRevision,result['id']);revision.document_json={**revision.document_json,'metadata':{'final_lineage':'SYNTHETIC final metadata'}}
            fid=c.prepare();key,data=c.prepared;rid=revision.id
            check(client.get('/files/'+key,headers=headers).status_code==404,'Uncommitted reservation invisible through real HTTP')
            try:c.finish();denied=False
            except HTTPException as e:denied=e.status_code==503
            check(denied and not store.path(key).exists(),'Coordinator rejects pre-commit file write')
            db.rollback()
            try:c.finish();denied=False
            except HTTPException as e:denied=e.status_code==404
            check(denied and not store.path(key).exists(),'Rolled-back coordinator cannot publish')
        with SessionLocal() as db:check(db.get(ModelRevision,rid) is None and db.get(GeneratedFile,fid) is None,'Rollback removes revision and reservation together')
        with SessionLocal() as db:
            c,result=stage(db)
            revision=db.get(ModelRevision,result['id']);rid=revision.id
            revision.document_json={**revision.document_json,'metadata':{'final_lineage':'SYNTHETIC final metadata'}}
            fid=c.prepare();key,data=c.prepared
            check(db.get(GeneratedFile,fid).metadata_json['document_sha256']==p.document_digest(revision),'Coordinator binds bytes to final post-lineage document')
            db.commit()
            check(client.get('/files/'+key,headers=headers).status_code==404,'Committed PENDING file still not downloadable')
            try:p.require_generated_ready(db,uid,pid,sid,rid,store);denied=False
            except HTTPException as e:denied=e.status_code==409
            check(denied,'BUILT retry cannot acknowledge pending generated publication')
            def finish(_):
                with SessionLocal() as worker:
                    row,output=p.finish_generated(worker,uid,pid,key,data,store)
                    return row.id,hashlib.sha256(output).hexdigest()
            with ThreadPoolExecutor(max_workers=2) as pool:out=list(pool.map(finish,range(2)))
            check(out[0]==out[1] and out[0][0]==fid,'Concurrent publication serializes and reuses one immutable verified object')
            c.finish()
            check(result['publication_state']=='PUBLISHED' and result['model_url']=='/files/'+key,'Explicit post-commit finish supplies the verified URL')
            r=client.get(result['model_url'],headers=headers)
            check(r.status_code==200 and r.content==data,'HTTP serves only completed coordinator output')
            p.require_generated_ready(db,uid,pid,sid,rid,store)
            check(True,'BUILT retry succeeds only after verified published-file readback')
            try:p.finish_generated(db,uid,pid,key,b'WRONG SYNTHETIC BYTES',store);denied=False
            except HTTPException as e:denied=e.status_code==409
            check(denied,'Repeat finish cannot substitute different bytes')
            db.rollback()
        with SessionLocal() as db:
            c,result=stage(db,rid);fid=c.prepare();key,data=c.prepared
            revision=db.get(ModelRevision,result['id']);revision.document_json={**revision.document_json,'metadata':{'after_prepare':'SYNTHETIC invalid mutation'}}
            mutated_id=revision.id;db.commit()
            try:c.finish();denied=False
            except HTTPException as e:denied=e.status_code==409
            check(denied and not store.path(key).exists(),'Document mutation after prepare fails digest binding before file write')
            db.rollback()
        # Deliberately leave complete bytes + committed PENDING reservation for
        # a separately invoked FRESH Python process to recover, not this session.
        with SessionLocal() as db:
            c,result=stage(db,mutated_id);fid=c.prepare();key,data=c.prepared;restart_rid=result['id'];db.commit()
            store.write(db,uid,pid,key,data)
            check(client.get('/files/'+key,headers=headers).status_code==404,'Simulated post-write process interruption leaves file unavailable')
            receipt=dict(root=str(run_root),user_id=uid,project_id=pid,scenario_id=sid,revision_id=restart_rid,file_id=fid,key=key,sha256=hashlib.sha256(data).hexdigest())
            (run_root/'restart-input.json').write_text(json.dumps(receipt,indent=2))
    finally:
        settings.PRIVATE_GENERATED_FILES_ENABLED=old;files.private_store=factory

def recover(client,store,check,receipt):
    import hashlib
    from app.core.security import create_access_token
    from app.db.session import SessionLocal
    from app.db.models import GeneratedFile
    from app.api.routes import files
    original=files.private_store;files.private_store=lambda:store
    try:
        headers={'Authorization':'Bearer '+create_access_token(receipt['user_id'])}
        path='/files/'+receipt['key']
        check(client.get(path,headers=headers).status_code==404,'Fresh process sees retained PENDING file as unavailable')
        endpoint=f"/api/projects/{receipt['project_id']}/files/private/{receipt['file_id']}/reconcile"
        check(client.post(endpoint,headers=headers).status_code==200,'Fresh-process HTTP reconciliation recovers complete exact bytes')
        response=client.get(path,headers=headers)
        check(response.status_code==200 and hashlib.sha256(response.content).hexdigest()==receipt['sha256'],'Fresh-process recovered download matches original receipt')
        with SessionLocal() as db:
            row=db.get(GeneratedFile,receipt['file_id'])
            check(row.model_revision_id==receipt['revision_id'] and row.metadata_json['publication_state']=='PUBLISHED','Restart recovery preserves exact SQL revision identity')
    finally:files.private_store=original
