// Reuse the already exercised Emulator HTTP/Chrome drivers, with fresh output
// and an exact PostgreSQL process-instance gate. No historical results reused.
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const repo=path.resolve(__dirname,'..'),out=path.join(repo,'.local-development/synthetic_20261027b0000001');
(async()=>{
 const entries=JSON.parse(fs.readFileSync(path.join(out,'owned-processes.json'),'utf8'));
 const r=await fetch('http://127.0.0.1:8047/api/auth/config',{signal:AbortSignal.timeout(10000)});
 const health=await fetch('http://127.0.0.1:8047/api/health',{signal:AbortSignal.timeout(10000)});
 const config=await r.json();
 if(entries.length!==3||entries.some(e=>!e.log.startsWith(out+path.sep)||e.instance!==entries[0].instance)||health.headers.get('x-struvocivil-local-instance')!==entries[0].instance||!config.local_auth_emulator||!config.firebase.ready||config.firebase_project_id!=='demo-struvocivil-local')throw Error('Exact PostgreSQL emulator trial process required');
 const name=process.argv.includes('--browser')?'browser-emulator.cjs':'emulator-http.cjs';
 const original=path.join(repo,'.local-development/synthetic_2026102700010001/postgres-auth',name);
 const source=fs.readFileSync(original,'utf8').replaceAll("path.resolve(__dirname,'../../..')",JSON.stringify(repo))
  .replace('SQLite only, not PostgreSQL or live Firebase signature qualification','PostgreSQL/PostGIS disposable storage; not live Firebase signature qualification');
 const filename=path.join(out,name),execution=new Module(filename,module);
 execution.filename=filename;execution.paths=Module._nodeModulePaths(out);
 execution._compile(source,filename);
})().catch(error=>{console.error(error.message);process.exitCode=1});
