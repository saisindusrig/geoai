// This test process only. No normal runtime/launcher references this guard.
require('../gate-2u/frontend-guard.cjs');
const fs = require('node:fs'), path = require('node:path');
const root = path.resolve(__dirname,'../../..');
const disposable = path.join(__dirname,'disposable').toLowerCase();
const source = path.join(root,'frontend').toLowerCase();
// Existing tests' static JSON imports are known synthetic numerical evidence,
// not saved user results. TSC resolves these imports without executing them.
const syntheticEvidence = ['gate-2v/disposable/numerical-evidence.json','gate-2w/demand-disposable/evidence.json']
  .map(relative=>path.join(root,'docs/release-phase-c',relative).toLowerCase());
function canonical(p) {
  if (typeof p === 'number') throw Error('Preopened descriptors are forbidden');
  if(p instanceof URL)p=require('node:url').fileURLToPath(p);
  const q = path.resolve(String(p));
  // Resolve existing ancestors so junctions cannot alias a private data tree.
  let ancestor=q, tail=[];
  while (!fs.existsSync(ancestor)) { tail.unshift(path.basename(ancestor));const next=path.dirname(ancestor);if(next===ancestor)break;ancestor=next; }
  try{return path.join(fs.realpathSync.native(ancestor),...tail).toLowerCase();}
  catch{const error=Error('Unresolvable path denied');error.code='ENOENT';throw error;}
}
function allowedRead(p) {
  const q=canonical(p);
  if(syntheticEvidence.includes(q))return;
  if (q===source || q.startsWith(source+path.sep)) {
    const relative=path.relative(source,q);
    if (relative.split(path.sep).some(part=>part.startsWith('.env')) || /\.(db|sqlite|sqlite3|dwg|dxf|ifc)(-|$)/i.test(q)) throw Error('Private data read denied');
    return;
  }
  if (q===disposable || q.startsWith(disposable+path.sep) || q===__filename.toLowerCase() ||
      ['vitest.config.mjs','tsconfig.scoped.json'].some(file=>q===path.join(__dirname,file).toLowerCase())) return;
  // Node runtime package resources may be read, never credential/user directories.
  const runtime=path.dirname(process.execPath).toLowerCase();
  if(q===runtime || q.startsWith(runtime+path.sep))return;
  const error=Error('Read outside frontend sources/runtime and disposable workspace denied');error.code='ENOENT';throw error;
}
function allowedWrite(p) {
  const q=canonical(p);
  if(!q.startsWith(disposable+path.sep))throw Error('Write outside disposable workspace denied');
}
for(const name of ['readFileSync','readFile','createReadStream','openSync','open']){
  const original=fs[name];fs[name]=function(p,...args){allowedRead(p);if(name.startsWith('open') && (typeof args[0]==='number' ? (args[0] & (fs.constants.O_WRONLY|fs.constants.O_RDWR|fs.constants.O_CREAT|fs.constants.O_TRUNC)) : /[wa+]/.test(args[0]||'r')))allowedWrite(p);return original.call(this,p,...args);};
}
for(const name of ['readFile','open']){
  const original=fs.promises[name].bind(fs.promises);fs.promises[name]=async(p,...args)=>{allowedRead(p);if(name==='open' && /[wa+]/.test(args[0]||'r'))allowedWrite(p);return original(p,...args);};
}
for(const name of ['writeFileSync','writeFile','appendFileSync','appendFile','createWriteStream','mkdirSync','mkdir','unlinkSync','unlink','rmSync','rm','rmdirSync','rmdir']){
  const original=fs[name];fs[name]=function(p,...args){allowedWrite(p);return original.call(this,p,...args);};
  if(fs.promises[name]){const asyncOriginal=fs.promises[name].bind(fs.promises);fs.promises[name]=async(p,...args)=>{allowedWrite(p);return asyncOriginal(p,...args);};}
}
for(const name of ['renameSync','rename','copyFileSync','copyFile','linkSync','link','symlinkSync','symlink']){
  const original=fs[name];fs[name]=function(a,b,...args){allowedWrite(a);allowedWrite(b);return original.call(this,a,b,...args);};
}
const cp=require('node:child_process');
for(const name of ['spawn','spawnSync','exec','execSync','execFile','execFileSync','fork'])cp[name]=()=>{throw Error('Child process forbidden');};
// Vite probes mapped network drives with `net use`. Simulate OS denial instead
// of launching it; no command, network drive enumeration or child is permitted.
cp.exec=(command,...args)=>{if(command!=='net use')throw Error('Child process forbidden');const callback=args.at(-1);if(typeof callback==='function')queueMicrotask(()=>callback(Error('Offline probe denied'),'',''));return new(require('node:events').EventEmitter)();};
require('node:module').syncBuiltinESMExports();
