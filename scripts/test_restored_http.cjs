// Focused local recovery recheck; exactly one fresh PDF request, no solver calls.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47'),f=JSON.parse(fs.readFileSync(path.join(root,'pilot-http-fixture.json'))),checks=[];let pdfStatus='NOT ATTEMPTED';
const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
const hash=v=>crypto.createHash('sha256').update(JSON.stringify(canonical(v))).digest('hex');
function check(v,name){checks.push({name,pass:!!v});if(!v)throw Error(name);}
async function req(p,t,body){if(!p.startsWith('/')||p.startsWith('//'))throw Error('Local routes only');const r=await fetch('http://127.0.0.1:8048/api'+p,{method:body?'POST':'GET',headers:{...(t?{Authorization:'Bearer '+t}:{}),...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(20000)});return{r,b:Buffer.from(await r.arrayBuffer())};}
async function login(email,password){const v=await req('/auth/login',null,{email,password});if(v.r.status!==200)throw Error('Disposable login failed');return JSON.parse(v.b).access_token;}
(async()=>{try{
 const owned=JSON.parse(fs.readFileSync(path.join(root,'owned-processes.json'))),health=await req('/health');check(health.r.ok&&health.r.headers.get('x-struvocivil-local-instance')===owned[0].instance&&!health.r.headers.get('x-struvocivil-member-benchmark'),'Exact disposable instance; solver permission off');
 const a=await login('synthetic-pg-owner@example.invalid','Synthetic-postgres-only-20261027!'),b=await login('synthetic-pg-foreign@example.invalid','Synthetic-postgres-only-20261027!');
 const saved=await req(f.revs+'/latest',a),doc=JSON.parse(saved.b);check(saved.r.ok&&doc.id===f.savedRevision&&doc.document.components[0].geometry.size[0]===f.width,'Owner reopens saved pilot revision and geometry');
 check((await req(f.revs+'/latest',b)).r.status===404,'Second user cannot read first user saved model');
 check((await req(f.revs,b,{base_revision_id:f.savedRevision,document:doc.document,source:'manual_edit'})).r.status===404,'Second user cannot change first user saved model');
 const projects=await req('/projects',b),bp=JSON.parse(projects.b).find(p=>p.name==='SYNTHETIC private pilot B');check(!!bp&&!JSON.parse(projects.b).some(p=>p.id===f.projectId),'Second user project listing excludes first user records');
 check((await req('/projects/'+bp.id,a)).r.status===404,'First user cannot read second user private project');
 check((await req('/projects/'+bp.id+'/scenarios',a,{name:'Denied recovery probe'})).r.status===404,'First user cannot change second user scenarios');
 for(const [folder,email,password] of [['member-benchmark','synthetic-member-benchmark-20261027@example.invalid','Synthetic-member-only-20261027!'],['cantilever-benchmark','synthetic-cantilever-20261028@example.invalid','Synthetic-cantilever-only-20261028!']]){
  const x=JSON.parse(fs.readFileSync(path.join(root,folder,'fixture.json'))),t=await login(email,password),p=`/projects/${x.projectId}/engineering/assembly/${x.analysisId}`;
  const report=await req(p+'/report',t);check(report.r.ok&&report.b.equals(fs.readFileSync(path.join(root,folder,'saved-frame-report-raw.json'))),folder+' report remains byte-identical');
  const artifact=await req(p+'/artifacts/model.tcl',t),av=JSON.parse(artifact.b),run=JSON.parse(report.b).evidence.run_id;check(artifact.r.ok&&crypto.createHash('sha256').update(av.contents).digest('hex')===av.sha256&&av.contents===fs.readFileSync(path.join(root,'member-benchmark/artifacts/opensees-benchmark',run,'model.tcl'),'utf8'),folder+' native HTTP artifact matches restored-only file bytes');check((await req(p+'/report',b)).r.status===404,folder+' report ownership enforced');
  check((await req(p+'/artifacts/model.tcl',b)).r.status===404,folder+' native artifact ownership enforced');
 }
 const state=JSON.parse(fs.readFileSync(path.join(root,'restored-state.json')));
 const versions=await req(f.revs,a);check(versions.r.ok&&JSON.parse(versions.b).revisions.length>=2,'Restored revision history remains available');
 const proposal=await req(`/projects/${f.projectId}/proposals/versions/${state.proposal.id}`,a),pv=JSON.parse(proposal.b);
 check(proposal.r.ok&&(pv.contentHash??pv.content_hash)===state.proposal.content_hash,'Restored approved specialist content hash remains exact');
 check((await req(`/projects/${f.projectId}/proposals/versions/${state.proposal.id}`,b)).r.status===404,'Restored specialist proposal ownership enforced');
 const file=state.generated_files.find(x=>x.project_id===f.projectId&&x.revision_id===f.savedRevision);
 check(!!file,'Saved restored edit has its own generated file reference');
 const fr=await fetch('http://127.0.0.1:8048'+file.path,{headers:{Authorization:'Bearer '+a},signal:AbortSignal.timeout(20000)}),fb=Buffer.from(await fr.arrayBuffer());
 check(fr.ok&&crypto.createHash('sha256').update(fb).digest('hex')===file.sha256,'Authenticated restored model download matches restored-only disk bytes');
 check((await fetch('http://127.0.0.1:8048'+file.path,{headers:{Authorization:'Bearer '+b}})).status===404,'Foreign user cannot download restored model bytes');
 const originalRoot=path.resolve(root,'../synthetic_20261027b0000001'),om=JSON.parse(fs.readFileSync(path.join(originalRoot,'owned-processes.json'))),oh=await fetch('http://127.0.0.1:8047/api/health');
 check(oh.ok&&oh.headers.get('x-struvocivil-local-instance')===om[0].instance,'Original 3047 backend instance remains unchanged');
 if(process.argv.includes('--after-restart')){pdfStatus='Not repeated: one PDF attempt retained in first-run evidence';return;}
 const pdf=await req(f.pdf,a);
 if(pdf.r.status===429){const e=JSON.parse(pdf.b);check(e.detail?.code==='usage_limit_exceeded','Normal PDF quota enforced without bypass');pdfStatus='PENDING: normal daily quota has not reset';}
 else{check(pdf.r.ok&&pdf.b.subarray(0,4).toString()==='%PDF'&&pdf.r.headers.get('x-struvo-revision-id')===String(f.savedRevision)&&pdf.r.headers.get('x-struvo-document-sha256')===hash(doc.document),'One fresh exact-revision PDF matches saved document identity');
 const out=path.join(root,'pilot-recovery','fresh-exact-revision-'+Date.now()+'.pdf');fs.writeFileSync(out,pdf.b,{flag:'wx'});pdfStatus={status:'PASS',file:out,document_sha256:hash(doc.document),pdf_sha256:crypto.createHash('sha256').update(pdf.b).digest('hex')};}
 }catch(e){checks.push({name:e.message,pass:false});process.exitCode=1;}finally{const v={at:new Date().toISOString(),checks,pdfStatus};fs.writeFileSync(path.join(root,process.argv.includes('--after-restart')?'restored-http-after-restart.json':'restored-http-results.json'),JSON.stringify(v,null,2));console.log(JSON.stringify(v,null,2));}})();



