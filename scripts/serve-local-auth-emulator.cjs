// Official installed Firebase Auth Emulator, synthetic demo only. No CLI login,
// discovery, downloads, telemetry transport, exports or host credentials.
const fs=require('node:fs'),path=require('node:path'),net=require('node:net');
const root=process.env.LOCAL_SYNTHETIC_DATA_ROOT;
const repo=path.resolve(__dirname,'..'),vendor=process.env.STRUVOCIVIL_FIREBASE_TOOLS;
if(!root||path.dirname(root)!==path.join(repo,'.local-development')||!/^synthetic_[a-f0-9]{16}$/.test(path.basename(root))||process.env.LOCAL_FIREBASE_EMULATOR!=='true'||process.env.FIREBASE_PROJECT_ID!=='demo-struvocivil-local'||!vendor)throw Error('Explicit disposable demo required');
const real=fs.realpathSync.native;
if(real(root)!==root||real(vendor)!==vendor)throw Error('Linked namespace/tool root rejected');
const within=(p,b)=>p===b||p.startsWith(b+path.sep);
const admitted=[vendor,path.dirname(process.execPath),root];
function read(p){if(typeof p==='number')return;let absolute=path.resolve(String(p));if(!admitted.some(b=>within(absolute,b))||path.basename(absolute).startsWith('.env'))throw Error('Emulator read outside admitted tools/disposable files');if(fs.existsSync(absolute)&&!admitted.some(b=>within(real(absolute),b)))throw Error('Linked read rejected');}
function write(p){if(typeof p==='number')return;const absolute=path.resolve(String(p));if(!within(absolute,root))throw Error('Emulator write outside disposable store');let ancestor=absolute;while(!fs.existsSync(ancestor))ancestor=path.dirname(ancestor);if(!within(real(ancestor),root))throw Error('Linked write rejected');}
for(const name of ['readFileSync','readFile','createReadStream']){const fn=fs[name];fs[name]=function(p,...args){read(p);return fn.call(this,p,...args)}}
for(const name of ['writeFileSync','writeFile','appendFileSync','appendFile','mkdirSync','mkdir','renameSync','rename','unlinkSync','unlink','createWriteStream']){const fn=fs[name];fs[name]=function(p,...args){write(p);if(name.startsWith('rename'))write(args[0]);return fn.call(this,p,...args)}}
for(const name of ['readFile','writeFile','appendFile','mkdir','rename','unlink']){const fn=fs.promises[name].bind(fs.promises);fs.promises[name]=async(p,...args)=>{if(name==='readFile')read(p);else write(p);if(name==='rename')write(args[0]);return fn(p,...args)}}
net.Socket.prototype.connect=function(){throw Error('Auth Emulator outbound network denied')};
const listen=net.Server.prototype.listen;net.Server.prototype.listen=function(...args){const options=args[0];const port=typeof options==='object'?options.port:options,host=typeof options==='object'?options.host:args[1];if(port!==9099||host!=='127.0.0.1')throw Error('Only auth loopback listener admitted');return listen.apply(this,args)};
const child=require('node:child_process');for(const k of ['spawn','spawnSync','exec','execSync','execFile','execFileSync','fork'])child[k]=()=>{throw Error('Emulator child execution denied')};
process.chdir(root);
(async()=>{
 const {AuthEmulator,SingleProjectMode}=require(path.join(vendor,'lib/emulator/auth'));
 const emulator=new AuthEmulator({projectId:'demo-struvocivil-local',host:'127.0.0.1',port:9099,singleProjectMode:SingleProjectMode.ERROR});
 await emulator.start();console.log('Official Firebase Auth Emulator ready on loopback; demo-struvocivil-local; no live service.');
 let stopping=false;for(const signal of ['SIGINT','SIGTERM'])process.on(signal,async()=>{if(stopping)return;stopping=true;await emulator.stop();process.exit(0)});
})().catch(()=>{console.error('Local Auth Emulator startup failed under its tool/data/network guard.');process.exitCode=1});
