// Trusted local development guard; not OS isolation. No normal launcher uses it.
const fs=require('node:fs'),path=require('node:path');
const repo=path.resolve(__dirname,'..'),root=process.env.LOCAL_SYNTHETIC_DATA_ROOT;
if(!root||path.dirname(root)!==path.join(repo,'.local-development')||process.version!=='v24.22.1')throw Error('Explicit synthetic namespace/runtime required');
const restored=/synthetic_[a-f0-9]{16}_restore_[0-9]{14}_[a-f0-9]{6}$/.test(root);
const front=path.join(repo,'frontend'),out=path.join(front,restored?'.next-local-restored':process.env.STRUVOCIVIL_LOCAL_PRODUCTION_BUILD==='true'?'.next-local-production':'.next-local-synthetic');
if(/[\\/]next[\\/]dist[\\/]bin[\\/]next$/.test(process.argv[1]||''))process.env.STRUVO_SYNTHETIC_PARENT=String(process.pid);
const nativeReal=fs.realpathSync.native,exists=fs.existsSync;
const within=(p,b)=>p.toLowerCase()===b.toLowerCase()||p.toLowerCase().startsWith(b.toLowerCase()+path.sep);
function canonical(p){let q=path.resolve(String(p)),tail=[];while(!exists(q)){tail.unshift(path.basename(q));q=path.dirname(q)}return path.join(nativeReal(q),...tail)}
function read(p){if(typeof p==='number')return;const q=canonical(p);if(path.basename(q).startsWith('.env')||/\.(db|sqlite|sqlite3)(-|$)/i.test(q)||!within(q,front)&&!within(q,root)&&!within(q,path.dirname(process.execPath))&&q!==__filename){const e=Error('Read outside synthetic frontend/runtime denied');e.code='ENOENT';throw e;}}
function write(p){if(typeof p==='number')return p;const q=path.resolve(String(p));if(q===path.join(front,'next-env.d.ts'))return path.join(out,'next-env.generated.d.ts');if(q===path.join(front,'AGENTS.md')||q===path.join(front,'CLAUDE.md'))return path.join(out,path.basename(q));if(!within(canonical(p),out)&&!within(canonical(p),root))throw Error('Write outside synthetic output denied');return p;}
for(const name of ['readFileSync','readFile','createReadStream']){const fn=fs[name];fs[name]=function(p,...args){read(p);return fn.call(this,p,...args)}}
const pr=fs.promises.readFile.bind(fs.promises);fs.promises.readFile=async(p,...args)=>{read(p);return pr(p,...args)};
for(const name of ['writeFileSync','writeFile','appendFileSync','appendFile','mkdirSync','mkdir','unlinkSync','unlink','rmSync','rm','rmdirSync','rmdir','createWriteStream']){const fn=fs[name];fs[name]=function(p,...args){return fn.call(this,write(p),...args)};}
for(const name of ['writeFile','appendFile','mkdir','unlink','rm','rmdir']){const fn=fs.promises[name].bind(fs.promises);fs.promises[name]=async(p,...args)=>fn(write(p),...args);}
const net=require('node:net'),connect=net.Socket.prototype.connect;
net.Socket.prototype.connect=function(...args){const params=Array.isArray(args[0])?args[0]:args,a=params[0];if(a&&typeof a==='object'&&a.path||typeof a==='string'&&a.includes('pipe'))return connect.apply(this,args);const port=Number(typeof a==='object'?a.port:a),host=typeof a==='object'?a.host:params[1];const worker=process.ppid===Number(process.env.STRUVO_SYNTHETIC_PARENT)&&Number(process.argv[2])===port&&within(canonical(process.argv[1]||''),out)&&/pool_entry-[^\\/]+\.js$/.test(process.argv[1]||'');if(['127.0.0.1','localhost','::1'].includes(host)&&((restored?[3048,8048]:[3047,8047]).includes(port)||worker))return connect.apply(this,args);throw Error('Synthetic frontend outbound connection denied');};

