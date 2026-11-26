// Gate 2U process-only test guard. No normal launcher imports this.
const fs = require('node:fs'), path = require('node:path');
const root = path.resolve(__dirname, '../../..');
function readCheck(p) {
  if (typeof p === 'number') return;
  const q = path.resolve(String(p)).toLowerCase();
  if (path.basename(q).startsWith('.env') || /\.(db|sqlite|sqlite3)(-|$)/i.test(q) ||
      [path.join(root,'backend'),path.join(root,'.fresh-local'),path.join(root,'.cleanup-backups')].some(base=>q===base.toLowerCase()||q.startsWith(base.toLowerCase()+path.sep))) {
    const e = Error('Gate2U private data/environment read denied'); e.code='ENOENT'; throw e;
  }
}
for (const name of ['readFileSync','readFile','createReadStream','openSync','open']) {
  const fn=fs[name]; fs[name]=function(p,...a){readCheck(p);return fn.call(this,p,...a);};
}
for (const name of ['readFile','open']) {
  const fn=fs.promises[name].bind(fs.promises);fs.promises[name]=async(p,...a)=>{readCheck(p);return fn(p,...a);};
}
const net=require('node:net'),tls=require('node:tls'),dns=require('node:dns');
for (const name of ['connect','createConnection']) net[name]=()=>{throw Error('Gate2U network denied');};
tls.connect=()=>{throw Error('Gate2U TLS denied');};
dns.lookup=()=>{throw Error('Gate2U DNS denied');};
globalThis.fetch=()=>Promise.reject(Error('Gate2U fetch denied'));
