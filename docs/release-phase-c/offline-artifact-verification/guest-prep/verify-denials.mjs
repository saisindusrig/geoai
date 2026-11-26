// Evidence reader only: sends no probe, never calls an API.
import fs from 'node:fs';
import path from 'node:path';
import {authorize, BASE, guestPath, invariant, exclusiveJson, digest, canonical} from './guest-guard.mjs';
const approval=authorize('verifyDenials');
const root=guestPath(path.join(BASE,'evidence',approval.runId));
const p=guestPath(path.join(root,'gateway.jsonl'));
invariant(fs.statSync(p).size<=1048576,'Oversized evidence');
const gatewayBytes=fs.readFileSync(p);
invariant(gatewayBytes.length<=1048576,'Oversized gateway evidence read');
const lines=gatewayBytes.toString('utf8').trim().split('\n').filter(Boolean).map(x=>JSON.parse(x));
invariant(lines.length>0&&lines.length<=1000,'Missing/bounded evidence required');
invariant(lines.every((r,i)=>r.runId===approval.runId&&r.sequence===i+1&&Number.isFinite(Date.parse(r.observedUtc))&&r.forwarded===false&&r.identityAuthority===false),'Malformed or forwarded outcome');
invariant(lines.some(r=>r.category==='AUTH_CONFIG'&&r.method==='GET'&&r.status===200),'No public positive control');
invariant(lines.some(r=>r.category==='DENIED_OTHER'&&r.method==='GET'&&r.status===404),'No unapproved GET denial evidence');
invariant(lines.some(r=>r.category.startsWith('DENIED')&&r.method==='POST'&&r.status!==200),'No unapproved POST denial evidence');
// Gateway logs are self-reported application events. Absence of an event does not
// prove absence of traffic; forwarded:false is not independent observation.
// A separately authorized client must collect these observations. This reader
// sends no positive or negative probes and does not qualify the client/operator.
invariant(approval.httpProbeEvidenceReviewed===true&&/^[a-f0-9]{64}$/.test(approval.httpChecksSha256||''),'Separately reviewed synthetic client evidence required');
const clientPath=guestPath(path.join(root,'http-checks.json'));
invariant(fs.statSync(clientPath).size<=262144,'Oversized client evidence');
const clientBytes=fs.readFileSync(clientPath);
invariant(clientBytes.length<=262144,'Oversized client evidence read');
invariant(digest(clientBytes)===approval.httpChecksSha256,'Client evidence changed');
const client=JSON.parse(clientBytes);
invariant(client.runId===approval.runId&&client.schemaVersion===1&&Array.isArray(client.checks)&&client.checks.length===6,'Six correlated direct/proxied HTTP checks required');
const cases=[['GET','/api/auth/config',200,'AUTH_CONFIG'],['GET','/api/offline-canary',404,'DENIED_OTHER'],['POST','/api/offline-canary',404,'DENIED_OTHER']];
const seen=new Set();
for(const origin of ['http://127.0.0.1:18001','http://127.0.0.1:3001'])for(const [method,route,status,category] of cases){
 const pathname=(origin.endsWith(':3001')?'/local-api':'')+route;
 const matches=client.checks.filter(r=>r.origin===origin&&r.path===pathname&&r.method===method);
 invariant(matches.length===1,'Missing/duplicate exact HTTP case');const c=matches[0];
 invariant(/^[A-Za-z0-9_-]{16,80}$/.test(c.correlationId)&&!seen.has(c.correlationId),'Unique synthetic probe nonce required');seen.add(c.correlationId);
 invariant(c.status===status&&c.echoedCorrelationId===c.correlationId&&c.redirected===false&&c.requestBodyBytes===0,'Client HTTP outcome mismatch');
 invariant(Number.isFinite(Date.parse(c.startedUtc))&&Number.isFinite(Date.parse(c.finishedUtc))&&Date.parse(c.finishedUtc)>=Date.parse(c.startedUtc)&&Date.parse(c.finishedUtc)-Date.parse(c.startedUtc)<=10000,'Unbounded HTTP observation');
 const events=lines.filter(r=>r.correlationId===c.correlationId);
 invariant(events.length===1,'No unique gateway correlation');const event=events[0];
 invariant(event.method===method&&event.category===category&&event.status===status&&Date.parse(event.observedUtc)>=Date.parse(c.startedUtc)&&Date.parse(event.observedUtc)<=Date.parse(c.finishedUtc),'Client/gateway evidence conflict');
 if(status===200){
  const expected={mode:'fresh_preview',password_login_allowed:false,registration_allowed:false,firebase_project_id:null,firebase:{enabled:false,ready:false,code:'SYNTHETIC_OFFLINE_DISABLED',message:'Offline synthetic preview; authentication disabled'}};
  invariant(c.responseCanonicalSha256===digest(canonical(expected)),'Disabled public configuration contract mismatch');
 }else invariant(c.denialCode==='SYNTHETIC_REQUEST_DENIED','Incorrect denial body');
}
exclusiveJson(path.join(root,'request-denial-review.json'),{
 status:'CORRELATED_APPLICATION_HTTP_EVIDENCE_ONLY_NOT_ISOLATION_ACCEPTANCE',runId:approval.runId,records:lines.length,
 gatewaySha256:digest(gatewayBytes),clientSha256:digest(clientBytes),correlatedChecks:6,
 independentNetworkEvidence:false,osIsolationProven:false,authenticationQualified:false,
 limitations:['Both files may be manufactured or altered by the same guest actor; correlation is consistency, not independent trust','No claim about traffic that bypasses the gateway, native children, DNS, host access or metadata access'],
 requiredSeparateApprovalAndEvidence:[
  'Independent operator approves synthetic endpoint inventory, probe tool hashes, initial/native child/grandchild/worker process identities, deadlines and resource limits before any probe execution',
  'HTTP client performs exactly six empty-body direct/proxied cases above; no redirects, external endpoints, authentication, project operations or live data. It records run nonce, unique probe nonce, process ancestry, timestamps, status, echoed nonce and canonical response digest or denial code',
  'OS-network positive control: approved synthetic guest-loopback listener demonstrably receives its nonce from each representative process; a failed/unavailable client is not a negative-control PASS',
  'OS-network negative controls: independently supervised synthetic-only host-network, non-loopback, DNS, proxy/environment-bypass and metadata-address attempts must be denied within bounded time, with no real metadata/cloud service contacted. Require isolated canaries or explicit route/firewall denial evidence, never production endpoints',
  'Correlate each OS check by run/probe nonce, executable hash, PID/parent/worker ancestry, address/port, protocol, start/end time, client result and independent observer/firewall/canary evidence. Host observer confirms the canary was available yet received no denied nonce; retain guest positive control',
  'Human reviewer reconciles complete expected case inventory, missing/duplicate events and observer evidence hashes. UNKNOWN, timeout without deny evidence, absent canary or incomplete child coverage remains BLOCKED. Approvals and VM/network configuration changes are separate actions'
 ]
});
