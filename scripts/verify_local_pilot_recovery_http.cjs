// Focused local recovery recheck; exactly one fresh PDF request, no solver calls.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../.local-development/synthetic_20261027b0000001'),f=JSON.parse(fs.readFileSync(path.join(root,'pilot-http-fixture.json'))),checks=[];let pdfStatus='NOT ATTEMPTED';
const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
const hash=v=>crypto.createHash('sha256').update(JSON.stringify(canonical(v))).digest('hex');
function check(v,name){checks.push({name,pass:!!v});if(!v)throw Error(name);}
async function req(p,t,body){if(!p.startsWith('/')||p.startsWith('//'))throw Error('Local routes only');const r=await fetch('http://127.0.0.1:8047/api'+p,{method:body?'POST':'GET',headers:{...(t?{Authorization:'Bearer '+t}:{}),...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(20000)});return{r,b:Buffer.from(await r.arrayBuffer())};}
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
  check((await req(p+'/report',b)).r.status===404,folder+' report ownership enforced');
  check((await req(p+'/artifacts/model.tcl',b)).r.status===404,folder+' native artifact ownership enforced');
 }
 const pdf=await req(f.pdf,a);
 if(pdf.r.status===429){const e=JSON.parse(pdf.b);check(e.detail?.code==='usage_limit_exceeded','Normal PDF quota enforced without bypass');pdfStatus='PENDING: normal daily quota has not reset';}
 else{check(pdf.r.ok&&pdf.b.subarray(0,4).toString()==='%PDF'&&pdf.r.headers.get('x-struvo-revision-id')===String(f.savedRevision)&&pdf.r.headers.get('x-struvo-document-sha256')===hash(doc.document),'One fresh exact-revision PDF matches saved document identity');
 const out=path.join(root,'pilot-recovery','fresh-exact-revision-'+Date.now()+'.pdf');fs.writeFileSync(out,pdf.b,{flag:'wx'});pdfStatus={status:'PASS',file:out,document_sha256:hash(doc.document),pdf_sha256:crypto.createHash('sha256').update(pdf.b).digest('hex')};}
 }catch(e){checks.push({name:e.message,pass:false});process.exitCode=1;}finally{const v={at:new Date().toISOString(),checks,pdfStatus};fs.writeFileSync(path.join(root,'pilot-recovery/external-http-results.json'),JSON.stringify(v,null,2));console.log(JSON.stringify(v,null,2));}})();
