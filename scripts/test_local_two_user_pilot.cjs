// Actual original HTTP routes, new PostgreSQL trial namespace only.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm');
const repo=path.resolve(__dirname,'..'),out=path.join(repo,'.local-development/synthetic_20261027b0000001');
const api='http://127.0.0.1:8047/api',password='Synthetic-postgres-only-20261027!';
const result={at:new Date().toISOString(),scope:'Original HTTP application and new local PostgreSQL/PostGIS; synthetic local JWT and conceptual geometry only',checks:[]};
function check(ok,name,detail){result.checks.push({name,pass:!!ok,...(!ok?{detail}:{})});if(!ok)throw Error(name+' '+JSON.stringify(detail??''));}
async function call(p,t,m='GET',body){if(!p.startsWith('/')||p.startsWith('//'))throw Error('Exact local API only');const r=await fetch(api+p,{method:m,headers:{...(t?{Authorization:'Bearer '+t}:{}),...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(20000)});const text=await r.text();let data;try{data=JSON.parse(text)}catch{}return{status:r.status,data,text,headers:r.headers};}
async function ok(p,t,m,b,status=200){const r=await call(p,t,m,b);if(r.status!==status)throw Error(p+' '+r.status+' '+r.text.slice(0,600));return r.data;}
const order=v=>Array.isArray(v)?v.map(order):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,order(v[k])])):v;
const hash=v=>crypto.createHash('sha256').update(JSON.stringify(order(v))).digest('hex');
function moduleSource(file){const ts=require(path.join(repo,'frontend/node_modules/typescript'));const js=ts.transpileModule(fs.readFileSync(path.join(repo,'frontend',file),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;const exports={};vm.runInNewContext(js,{exports,require,crypto:global.crypto,structuredClone});return exports;}
async function login(suffix){return(await ok('/auth/login',null,'POST',{email:`synthetic-pg-${suffix}@example.invalid`,password})).access_token;}
(async()=>{try{
 const manifest=JSON.parse(fs.readFileSync(path.join(out,'owned-processes.json'),'utf8'));
 const health=await call('/health');check(health.status===200&&manifest.length===2&&manifest.every(e=>e.instance===manifest[0].instance&&e.log.startsWith(out+path.sep))&&health.headers.get('x-struvocivil-local-instance')===manifest[0].instance,'Exact new disposable process instance verified before test writes');
 if(process.argv.includes('--after-restart')){
  const f=JSON.parse(fs.readFileSync(path.join(out,'pilot-http-fixture.json'),'utf8')),a=await login('owner');
  const saved=await ok(f.revs+'/latest',a);check(saved.id===f.savedRevision&&(f.digest?hash(saved.document)===f.digest:saved.document.components[0].geometry.size[0]===f.width),'Application interruption preserves exact saved revision and expected geometry');
  const pdf=await call(f.pdf,a);if(pdf.status===429){check(pdf.data?.detail?.code==='usage_limit_exceeded','Recovered app preserves daily export quota');result.exportAcceptance='BLOCKED: daily export quota';result.success=true;return;}check(pdf.status===200&&pdf.headers.get('x-struvo-document-sha256')===f.digest&&pdf.headers.get('x-struvo-revision-id')===String(f.savedRevision),'Exact-revision PDF digest survives PostgreSQL restart');result.success=true;return;
 }
 check((await call('/projects')).status===401,'Anonymous API access denied');
 // Reuse the two existing disposable identities; no new authentication implementation.
 const a=await login('owner'),b=await login('foreign');const bp=(await ok('/projects',b)).find(p=>p.name==='SYNTHETIC private pilot B');if(!bp)throw Error('Expected disposable pilot B project missing');check((await call('/projects/'+bp.id,a)).status===404,'User A cannot read user B project');check((await call('/projects/'+bp.id+'/scenarios',a,'POST',{name:'Denied'})).status===404,'User A cannot mutate user B scenarios');check(!!a&&!!b,'Original password login issues separate local JWT identities');
 check((await call('/projects','invalid-token')).status===401,'Malformed JWT denied');
 const original=JSON.parse(fs.readFileSync(path.join(out,'http-fixture.json'),'utf8'));const project=await ok('/projects/'+original.projectId,a);result.projectId=project.id;
 const root=`/projects/${project.id}`,scenario=await ok(root+'/scenarios',a,'POST',{name:'SYNTHETIC PG scenario'},201);result.scenarioId=scenario.id;
 check(!scenario.model_saved&&!scenario.calculation_performed,'New scenario starts without a model or calculation');
 const revs=root+`/scenarios/${scenario.id}/model-revisions`;check((await call(revs+'/latest',a)).status===404,'Scenario has no fabricated initial revision');
 const edit=moduleSource('lib/editable-model.ts');const document=edit.documentFromGeometrySpec(project,scenario.id,{objects:[{kind:'box',name:'SYNTHETIC PG column',layer:'column',size:[.3,.4,3],center:[0,0,1.5]}]});
 const bs=await ok('/projects/'+bp.id+'/scenarios',b,'POST',{name:'SYNTHETIC pilot B isolated model'},201);const bd=structuredClone(document);bd.project_id=bp.id;bd.scenario_id=bs.id;const br='/projects/'+bp.id+'/scenarios/'+bs.id+'/model-revisions';const bv=await ok(br,b,'POST',{base_revision_id:null,document:bd,source:'manual_edit'});check((await ok(br+'/latest',b)).id===bv.id,'User B independently Saves and reopens its own model');check((await call(br+'/latest',a)).status===404,'User A cannot read B model');check((await call(br,a,'POST',{base_revision_id:bv.id,document:bd,source:'manual_edit'})).status===404,'User A cannot Save B model');check((await call(revs,b,'POST',{base_revision_id:null,document,source:'manual_edit'})).status===404,'User B cannot Save A model');const initial=await ok(revs,a,'POST',{base_revision_id:null,document,source:'manual_edit'});check(initial.id>0,'Real PostgreSQL initial model revision Save');result.initialRevision=initial.id;
 const invalid=structuredClone(document);invalid.components[0].geometry.size[0]=-1;check((await call(revs,a,'POST',{base_revision_id:initial.id,document:invalid})).status===422,'Invalid dimensions rejected before persistence');
 const changed=structuredClone(document);changed.components[0].geometry.size[0]=.55;
 const second=await ok(revs,a,'POST',{base_revision_id:initial.id,document:changed,source:'manual_edit'});check(second.id!==initial.id,'Edited geometry saved as a separate revision');
 check((await call(revs,a,'POST',{base_revision_id:initial.id,document:changed})).status===409,'Stale Save rejected');
 const one=structuredClone(changed),two=structuredClone(changed);one.components[0].name='SYNTHETIC concurrent A';two.components[0].name='SYNTHETIC concurrent B';
 const concurrent=await Promise.all([call(revs,a,'POST',{base_revision_id:second.id,document:one}),call(revs,a,'POST',{base_revision_id:second.id,document:two})]);check(concurrent.map(r=>r.status).sort().join(',')==='200,409','Concurrent PostgreSQL Save accepts exactly one writer',concurrent.map(r=>({status:r.status,data:r.data})));
 const latest=await ok(revs+'/latest',a);check(latest.id===concurrent.find(r=>r.status===200).data.id,'Fresh HTTP reopen matches concurrent winner');
 const compare=moduleSource('lib/revision-comparison.ts');const reordered=v=>Array.isArray(v)?v.map(reordered):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).reverse().map(([k,x])=>[k,reordered(x)])):v;
 check(compare.compareDocuments(latest.document,reordered(latest.document)).every(r=>r.status==='UNCHANGED'),'Saved JSON key ordering does not create false changes');
 check(compare.compareDocuments(initial.document,latest.document).some(r=>r.status==='MODIFIED'),'Actual saved dimension change appears in comparison');
 for(const p of [root,revs,root+'/exports/pdf?mode=exact_revision&scenario_id='+scenario.id+'&revision_id='+initial.id,'/assistant/history?project_id='+project.id])check((await call(p,b)).status===404,'Foreign owner denied '+p);
 const origin=latest.document.origin;
 await ok(root+`/engineering/placements/${latest.id}`,a,'PUT',{placement_mode:'ABSOLUTE',longitude:origin.lng,latitude:origin.lat,elevation:origin.elevation_m,heading_deg:origin.heading_deg,vertical_reference:{type:'ELLIPSOIDAL',datumName:'SYNTHETIC test anchor',unit:'METRE'},anchor_locked:true});
 const x=origin.lng,y=origin.lat,selection=await ok(root+'/site-selections',a,'POST',{selection:{kind:'AREA',geometry:{type:'Polygon',coordinates:[[[x-.001,y-.001],[x+.001,y-.001],[x+.001,y+.001],[x-.001,y+.001],[x-.001,y-.001]]]}},originalCrs:{status:'RESOLVED',definition:'EPSG:4326',axisOrder:'XY',unit:'DEGREE',transformId:null}});
 const queued=await ok(root+'/site-profiles',a,'POST',{selectionVersionId:selection.id},202);let profile;
 for(let n=0;n<40;n++){profile=await ok(root+'/site-profiles/'+queued.id,a);if(profile.current&&profile.version)break;if(profile.refreshState==='FAILED')throw Error('Synthetic profile failed');await new Promise(r=>setTimeout(r,250));}
 check(profile.current&&profile.version.projectId===String(project.id),'Site profile derived from this owned PostgreSQL project');
 const input={client_request_id:crypto.randomUUID(),scenario_id:scenario.id,source_revision_id:latest.id,site_selection_version_id:selection.id,site_profile_version_id:profile.version.id,title:'SYNTHETIC PostgreSQL specialist',units:'mm',boxes:[{id:'synthetic-pg-specialist',role:'COLUMN',dimensions:[300,450,3000],center:[6000,0,1500],heading_deg:15}]};
 const review=await ok(root+'/specialist-proposals/validate',a,'POST',input);check(!review.persisted&&(await ok(revs+'/latest',a)).id===latest.id,'Specialist review does not persist model');
 const creation=await ok(root+'/specialist-proposals',a,'POST',{...input,review_hash:review.review_hash}),proposal=creation.proposal;
 check(!creation.model_persisted&&proposal.content.context.siteProfileVersionId===profile.version.id&&proposal.content.context.modelRevisionId===String(latest.id),'Specialist proposal binds exact profile and saved source revision');
 const previewPath=root+`/proposals/versions/${proposal.id}/draft-preview`,binding={scenario_id:scenario.id,source_revision_id:latest.id,proposal_hash:proposal.contentHash,dependency_hash:proposal.dependencyHash,validation_hash:proposal.validationHash};
 check((await call(previewPath,a,'POST',{...binding,require_approved:true})).status===409,'Unapproved candidate cannot enter approved Apply lane');
 const candidate=await ok(previewPath,a,'POST',binding);check(!candidate.persisted&&(await ok(revs+'/latest',a)).id===latest.id,'Draft preview leaves saved revision unchanged');
 check((await call(revs,a,'POST',{base_revision_id:latest.id,document:candidate.candidate_document,source:'ai_edit',specialist_preview:candidate.binding})).status===409,'Save before approval denied');
 await ok(root+'/proposals/approve',a,'POST',candidate.approval);
 const approved=await ok(previewPath,a,'POST',{...binding,require_approved:true});check(approved.candidate_id===candidate.candidate_id,'Approval preserves exact candidate identity');
 const saved=await ok(revs,a,'POST',{base_revision_id:latest.id,document:candidate.candidate_document,source:'ai_edit',specialist_preview:candidate.binding});
 check(hash(saved.document)===candidate.candidate_hash,'Explicit Save persists exactly approved conceptual candidate');
 check((await call(previewPath,a,'POST',binding)).status===409,'Specialist source becomes stale after Save');
 fs.writeFileSync(path.join(out,'pilot-http-fixture.json'),JSON.stringify({projectId:project.id,scenarioId:scenario.id,revs,savedRevision:saved.id,digest:hash(saved.document),pdf:root+'/exports/pdf?mode=exact_revision&scenario_id='+scenario.id+'&revision_id='+saved.id},null,2));const pdfPath=root+`/exports/pdf?mode=exact_revision&scenario_id=${scenario.id}&revision_id=${saved.id}`,pdf=await call(pdfPath,a);
 if(pdf.status===429){check(pdf.data?.detail?.code==='usage_limit_exceeded','Daily PDF quota enforced without bypass');result.exportAcceptance='BLOCKED: existing daily export quota';result.success=true;return;}check(pdf.status===200&&pdf.text.startsWith('%PDF')&&pdf.headers.get('x-struvo-document-sha256')===hash(saved.document)&&pdf.headers.get('x-struvo-revision-id')===String(saved.id),'Exact saved-revision PDF matches PostgreSQL snapshot digest');
 const old=await call(root+`/exports/pdf?mode=exact_revision&scenario_id=${scenario.id}&revision_id=${initial.id}`,a);check(old.status===200&&old.headers.get('x-struvo-document-sha256')===hash(initial.document),'Old exact revision PDF never substitutes newer state');
 fs.writeFileSync(path.join(out,'pilot-http-fixture.json'),JSON.stringify({projectId:project.id,scenarioId:scenario.id,revs,savedRevision:saved.id,digest:hash(saved.document),pdf:pdfPath},null,2));
 result.savedRevision=saved.id;result.success=true;
}catch(e){result.failure=e.message;process.exitCode=1}finally{const file=process.argv.includes('--after-restart')?'pilot-http-after-restart.json':'pilot-http-results.json';fs.writeFileSync(path.join(out,file),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));}})();





