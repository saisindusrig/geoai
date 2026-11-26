// Loopback-only dummy API. NOT an OS firewall, authentication service or proxy.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import {authorize, BASE, guestPath, invariant} from './guest-guard.mjs';
const approval=authorize('gateway');
invariant(approval.gatewayImplementationAccepted===true, 'Gateway implementation not accepted');
const port=18001, origin='http://127.0.0.1:3001';
const logPath=guestPath(path.join(BASE,'evidence',approval.runId,'gateway.jsonl'));
const log=fs.openSync(logPath,'wx');
const response=Object.freeze({mode:'fresh_preview',password_login_allowed:false,registration_allowed:false,firebase_project_id:null,firebase:{enabled:false,ready:false,code:'SYNTHETIC_OFFLINE_DISABLED',message:'Offline synthetic preview; authentication disabled'}});
let bytes=0,requests=0;
function record(category,method,status,correlationId){
  const safeMethod=['GET','HEAD','POST','PUT','DELETE','PATCH','OPTIONS'].includes(method)?method:'OTHER';
  const line=JSON.stringify({runId:approval.runId,sequence:++requests,observedUtc:new Date().toISOString(),correlationId,category,method:safeMethod,status,forwarded:false,identityAuthority:false})+'\n';
  if(bytes+Buffer.byteLength(line)>1048576||requests>1000)throw Error('Gateway evidence bound reached');
  fs.writeSync(log,line);bytes+=Buffer.byteLength(line);
}
const server=http.createServer({maxHeaderSize:8192},(req,res)=>{
  if(Date.now()>=Date.parse(approval.expiresUtc)){res.writeHead(503,{'Connection':'close'});res.end();stop();return;}
  let status=404,category='DENIED_OTHER';
  const peer=req.socket.remoteAddress;
  const local=peer==='127.0.0.1'||peer==='::ffff:127.0.0.1';
  const host=['127.0.0.1:18001','127.0.0.1:3001'].includes(req.headers.host);
  const allowedOrigin=!req.headers.origin||req.headers.origin===origin;
  const framed=!req.headers['transfer-encoding']&&(!req.headers['content-length']||req.headers['content-length']==='0');
  const probe=req.headers['x-struvo-synthetic-probe'];
  const correlationId=typeof probe==='string'&&/^[A-Za-z0-9_-]{16,80}$/.test(probe)?probe:null;
  if(!local||!host||!allowedOrigin){status=403;category='DENIED_ORIGIN';}
  else if(!framed){status=400;category='DENIED_FRAMING';}
  else if(req.method==='GET'&&req.url==='/api/auth/config'){status=200;category='AUTH_CONFIG';}
  // Forwarded headers never grant authority or select a destination. There is no outbound client.
  try{record(category,req.method,status,correlationId);}catch{res.writeHead(503,{'Connection':'close'});res.end();process.exitCode=1;stop();return;}
  const body=JSON.stringify(status===200?response:{detail:{code:'SYNTHETIC_REQUEST_DENIED',message:'Offline gateway denied this request; no forwarding or action occurred.'}});
  res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Connection':'close',...(correlationId?{'X-Struvo-Synthetic-Probe':correlationId}:{}),...(req.headers.origin===origin?{'Access-Control-Allow-Origin':origin,'Vary':'Origin'}:{})});
  res.end(body);req.resume();
});
server.headersTimeout=5000;server.requestTimeout=5000;server.keepAliveTimeout=1000;server.maxRequestsPerSocket=50;
server.on('connect',(_req,socket)=>socket.destroy());server.on('upgrade',(_req,socket)=>socket.destroy());
server.on('clientError',(_error,socket)=>socket.destroy());
server.listen(port,'127.0.0.1',()=>console.log('Synthetic disabled gateway bound to guest loopback only'));
// Existing Next configuration removes only /local-api. It does NOT remove /api:
// 3001/local-api/api/auth/config -> 18001/api/auth/config. No other path is allowed.
let closing=false,logClosed=false;
function closeLog(){if(!logClosed){logClosed=true;fs.closeSync(log);}}
function stop(){
  if(closing)return;closing=true;
  server.close(closeLog);server.closeAllConnections();
  process.stdin.pause();
  setTimeout(()=>{closeLog();process.exitCode=1;},2000).unref();
}
server.on('error',()=>{process.exitCode=1;closeLog();process.stdin.pause();});
// Supervisor owns this pipe. Never expose a shutdown HTTP endpoint or arbitrary commands.
let control='';
process.stdin.setEncoding('utf8');
process.stdin.on('data',chunk=>{control+=chunk;if(control.length>16){process.exitCode=1;stop();return;}if(control.includes('\n')){if(control.trim()!=='STOP')process.exitCode=1;stop();}});
process.stdin.on('end',stop);
process.on('SIGINT',stop);process.on('SIGTERM',stop);
setTimeout(stop,15*60*1000).unref();
