// Retain existing restrictions. Normalize cross-realm file URLs from Vitest
// before the existing path policy; never admit a path denied by that policy.
require('../docs/release-phase-c/master-completion/frontend-guard.cjs');
const fs=require('node:fs');
const normalize=p=>p&&typeof p==='object'&&Object.prototype.toString.call(p)==='[object URL]'?require('node:url').fileURLToPath(new URL(String(p))):p;
for(const name of ['readFileSync','openSync']){
 const original=fs[name];fs[name]=function(p,...args){return original.call(this,normalize(p),...args);};
}
