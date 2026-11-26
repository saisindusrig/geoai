// Opt-in process-tree guard only. Normal launchers never load this file.
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'),front=path.join(root,'frontend'),output=path.join(front,'.next-fresh-preview'),docs=path.join(root,'docs/release-phase-c/gate-2m');
if(process.env.STRUVOCIVIL_FRESH_PREVIEW!=='true'||process.version!=='v24.22.1')throw Error('Explicit fresh-preview flag and exact Node 24.22.1 required');
const read=fs.readFileSync.bind(fs),append=fs.appendFileSync.bind(fs),exists=fs.existsSync.bind(fs),real=fs.realpathSync.native;
function canonical(p){let q=path.resolve(String(p)),tail=[];while(!exists(q)){tail.unshift(path.basename(q));q=path.dirname(q)}return path.join(real(q),...tail).toLowerCase()}
const within=(p,base)=>p===base.toLowerCase()||p.startsWith(base.toLowerCase()+path.sep);
function checkRead(p){if(typeof p==='number')return;const q=canonical(p);
 if(path.basename(q).startsWith('.env')||/\.(?:db|sqlite|sqlite3)(?:-|$)/i.test(q)||['backend','.cache','.cleanup-backups','.fresh-local'].some(x=>within(q,path.join(root,x)))||within(q,path.join(root,'docs'))&&!within(q,docs)){
  const e=Error('Fresh preview cannot read original private data or environment files');e.code='ENOENT';throw e;
 }}
function writePath(p){if(typeof p==='number')return p;
 if(path.resolve(String(p))===path.join(front,'next-env.d.ts'))return path.join(output,'next-env.generated.d.ts');
 const q=canonical(p);if(!within(q,output)&&!within(q,docs)&&q!==path.join(front,'tsconfig.fresh-preview.json').toLowerCase())throw Error('Write outside fresh preview output denied');return p;
}
fs.readFileSync=function(p,...a){checkRead(p);return read(p,...a)};
for(const api of ['readFile','createReadStream']){const fn=fs[api];fs[api]=function(p,...a){checkRead(p);return fn.call(this,p,...a)}}
const pr=fs.promises.readFile.bind(fs.promises);fs.promises.readFile=async(p,...a)=>{checkRead(p);return pr(p,...a)};
for(const api of ['writeFileSync','appendFileSync','mkdirSync','unlinkSync','rmSync','rmdirSync','truncateSync','createWriteStream']){const fn=fs[api];fs[api]=function(p,...a){return fn.call(this,writePath(p),...a)}}
for(const api of ['writeFile','appendFile','mkdir','unlink','rm','rmdir','truncate']){const fn=fs[api];fs[api]=function(p,...a){return fn.call(this,writePath(p),...a)}}
for(const api of ['writeFile','appendFile','mkdir','unlink','rm','rmdir','truncate']){const fn=fs.promises[api];fs.promises[api]=async function(p,...a){return fn.call(this,writePath(p),...a)}}
for(const api of ['renameSync','copyFileSync']){const fn=fs[api];fs[api]=function(a,b,...rest){return fn.call(this,api==='renameSync'?writePath(a):a,writePath(b),...rest)}}
for(const api of ['rename','copyFile']){const fn=fs.promises[api];fs.promises[api]=async function(a,b,...rest){return fn.call(this,api==='rename'?writePath(a):a,writePath(b),...rest)}}
const writes=flags=>typeof flags==='string'?/[wa+]/.test(flags):!!(flags&(fs.constants.O_WRONLY|fs.constants.O_RDWR|fs.constants.O_CREAT|fs.constants.O_TRUNC));
for(const api of ['open','openSync']){const fn=fs[api];fs[api]=function(p,flags,...a){if(writes(flags))p=writePath(p);else checkRead(p);return fn.call(this,p,flags,...a)}}
const po=fs.promises.open.bind(fs.promises);fs.promises.open=async(p,flags,...a)=>{if(writes(flags))p=writePath(p);else checkRead(p);return po(p,flags,...a)};
// Permit only this owned Next process tree's compiler IPC and the preview API.
if(/[\\/]next[\\/]dist[\\/](?:bin[\\/]next|server[\\/]lib[\\/]start-server\.js)$/.test(process.argv[1]||''))process.env.STRUVO_FRESH_IPC_PARENT=String(process.pid);
const net=require('node:net');for(const api of ['connect','createConnection']){const fn=net[api];net[api]=function(...a){const o=a[0];if((typeof o==='string'&&o.includes('pipe'))||(o&&typeof o==='object'&&o.path))return fn.apply(this,a);
 const port=Number(typeof o==='object'?o.port:o),host=typeof o==='object'?o.host:a[1];
 const owned=process.ppid===Number(process.env.STRUVO_FRESH_IPC_PARENT)&&Number(process.argv[2])===port&&within(canonical(process.argv[1]||''),output)&&/pool_entry-[^\\/]+\.js$/.test(process.argv[1]||'');
 if(['127.0.0.1','localhost','::1'].includes(host)&&([3027,8027].includes(port)||owned))return fn.apply(this,a);throw Error('Fresh preview external connection denied');}}
const dns=require('node:dns'),lookup=dns.lookup;dns.lookup=function(host,...a){if(['localhost','127.0.0.1','::1'].includes(host))return lookup.call(this,host,...a);throw Error('External DNS denied')};
