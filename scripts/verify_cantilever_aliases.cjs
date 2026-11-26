// Read-only retained synthetic calculation acceptance. Never starts a solver.
const fs=require('node:fs'),crypto=require('node:crypto'),path=require('node:path');
const root=path.resolve(__dirname,'../.local-development/synthetic_20261027b0000001'),out=path.join(root,'cantilever-benchmark');
const f=JSON.parse(fs.readFileSync(path.join(out,'fixture.json'))),checks=[];
function check(v,name){checks.push({name,pass:!!v});if(!v)throw Error(name);}
async function req(p,t,body){const r=await fetch('http://127.0.0.1:8047/api'+p,{method:body?'POST':'GET',headers:{...(t?{Authorization:'Bearer '+t}:{}),...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(20000)});return {r,b:Buffer.from(await r.arrayBuffer())};}
async function login(email,password){const {r,b}=await req('/auth/login',null,{email,password});if(r.status!==200)throw Error('Synthetic login failed');return JSON.parse(b).access_token;}
(async()=>{try{const t=await login('synthetic-cantilever-20261028@example.invalid','Synthetic-cantilever-only-20261028!'),foreign=await login('synthetic-pg-foreign@example.invalid','Synthetic-postgres-only-20261027!');
const base=`/projects/${f.projectId}/engineering/`,a=await req(base+`elastic/${f.analysisId}/report`,t),b=await req(base+`assembly/${f.analysisId}/report`,t);
check(a.r.status===200&&b.r.status===200&&a.b.equals(b.b),'Generic and elastic report routes return byte-identical exact evidence');
check((await req(base+`assembly/${f.analysisId}/report`,foreign)).r.status===404,'Generic report alias preserves ownership denial');
check((await req(base+`assembly/${f.analysisId}/artifacts/model.tcl`,t)).r.status===200,'Generic artifact route serves bound cantilever input');
check((await req(base+`assembly/${f.analysisId}/artifacts/model.tcl`,foreign)).r.status===404,'Generic artifact alias preserves ownership denial');
const pt=await login('synthetic-member-benchmark-20261027@example.invalid','Synthetic-member-only-20261027!'),p=await req('/projects/6/engineering/assembly/5/report',pt);
check(p.r.status===200&&p.b.equals(fs.readFileSync(path.join(root,'member-benchmark/saved-frame-report-raw.json'))),'Previous portal report remains byte-identical');
const h=await req('/health');check(h.r.status===200&&!h.r.headers.get('x-struvocivil-member-benchmark'),'Temporary solver permission remains off');
}catch(e){process.exitCode=1;checks.push({name:e.message,pass:false});}finally{fs.writeFileSync(path.join(out,'report-alias-acceptance.json'),JSON.stringify({at:new Date().toISOString(),checks},null,2));console.log(JSON.stringify(checks));}})();
