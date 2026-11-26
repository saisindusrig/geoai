// PREPARATION SOURCE ONLY. Never run on the host. This is not an OS sandbox.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

export const BASE = 'C:\\StruvoOffline';
export const DISCLAIMER = 'SYNTHETIC DISPLAY/TEST DATA. Manufactured values; no solver, engineering verification, design adequacy or approval.';
export function invariant(ok, message) { if (!ok) throw new Error(message); }
export function digest(value) { return crypto.createHash('sha256').update(value).digest('hex'); }
export function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(k => JSON.stringify(k)+':'+canonical(value[k])).join(',') + '}';
  invariant(typeof value !== 'number' || Number.isFinite(value), 'Non-finite fixture value');
  return JSON.stringify(value);
}
export function guestPath(value) {
  invariant(process.platform === 'win32', 'Windows guest only');
  const p = path.win32.resolve(value);
  invariant(p.toLowerCase().startsWith((BASE+'\\').toLowerCase()), 'Outside approved guest namespace');
  invariant(!/[\x00-\x1f]/.test(value) && !value.startsWith('\\\\') && !p.slice(2).includes(':'), 'Unsafe namespace');
  const rel = path.win32.relative(BASE, p);
  for (const part of rel.split('\\')) invariant(part && !/[. ]$/.test(part) && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(part), 'Unsafe Windows name');
  let current = BASE;
  for (const part of ['', ...rel.split('\\')]) {
    if (part) current = path.win32.join(current, part);
    if (!fs.existsSync(current)) break;
    const stat = fs.lstatSync(current);
    invariant(!stat.isSymbolicLink(), 'Linked guest ancestor');
    if (stat.isFile()) invariant(stat.nlink === 1, 'Hard-linked guest input');
    invariant(fs.realpathSync(current).toLowerCase() === current.toLowerCase(), 'Redirected guest path');
  }
  return p;
}
export function authorize(operation) {
  invariant(process.version === 'v24.22.1', 'Exact admitted Node 24.22.1 required');
  invariant(path.win32.resolve(process.execPath).toLowerCase() === (BASE+'\\tools\\node-v24.22.1-win-x64\\node.exe').toLowerCase(), 'Wrong Node executable');
  for (const name of ['NODE_OPTIONS','NODE_PATH','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','GOOGLE_APPLICATION_CREDENTIALS','FIREBASE_AUTH_EMULATOR_HOST']) invariant(!process.env[name], 'Forbidden inherited selector: '+name);
  const index = process.argv.indexOf('--approval');
  invariant(index >= 0 && process.argv[index+1], 'Explicit independent approval file required');
  const approvedPath = guestPath(process.argv[index+1]);
  invariant(approvedPath.toLowerCase() === (BASE+'\\control\\approval.json').toLowerCase(), 'Wrong approval location');
  const approval = JSON.parse(fs.readFileSync(approvedPath, 'utf8'));
  invariant(approval.schemaVersion === 1 && approval.vmName === 'StruvoCivil-TestVM', 'Wrong approval binding');
  invariant(approval.independentReviewAccepted === true && approval.isolationAccepted === true && approval.guestWritesApproved === true, 'Missing independent acceptance');
  invariant(typeof approval.reviewer === 'string' && approval.reviewer.trim().length >= 3 && /^[a-zA-Z0-9_-]{16,80}$/.test(approval.runId), 'Missing reviewer/run binding');
  invariant(Number.isFinite(Date.parse(approval.expiresUtc)) && Date.now() < Date.parse(approval.expiresUtc), 'Expired approval');
  invariant(approval.operations?.[operation] === true, 'Operation not approved');
  invariant(approval.osNetworkConfinementAccepted === true, 'HTTP controls cannot replace OS confinement');
  invariant(approval.nodeArchiveSha256 === 'd2046d28c2c3dcd211ac5145c0bf30e2047ef9dfb306693c8c6e2eccd8b95fa5', 'Wrong admitted archive');
  invariant(/^[a-f0-9]{64}$/.test(approval.nodeExeSha256||'') && digest(fs.readFileSync(process.execPath))===approval.nodeExeSha256, 'Wrong admitted Node file hash');
  // This digest list must be approved independently. A self-signed checklist is not trust.
  const required=['guest-guard.mjs','fixture-models.mjs','fixture-assertions.mjs','generate-fixtures.mjs','synthetic-gateway.mjs','Invoke-Guest.ps1','verify-denials.mjs','passive-homepage.mjs'];
  invariant(Array.isArray(approval.supportSources) && approval.supportSources.length === required.length, 'Exact eight executable source bindings required');
  const names=new Set();
  for (const entry of approval.supportSources) {
    invariant(required.includes(entry.name) && !names.has(entry.name.toLowerCase()) && /^[a-f0-9]{64}$/.test(entry.sha256), 'Invalid/duplicate support identity');
    names.add(entry.name.toLowerCase());
    const p = guestPath(BASE+'\\prep\\'+entry.name);
    invariant(digest(fs.readFileSync(p)) === entry.sha256, 'Support source hash changed');
  }
  invariant(['guest-guard.mjs','fixture-models.mjs','fixture-assertions.mjs','generate-fixtures.mjs','synthetic-gateway.mjs','Invoke-Guest.ps1','verify-denials.mjs','passive-homepage.mjs'].every(name => approval.supportSources.some(s=>s.name===name)), 'Incomplete support binding');
  return approval;
}
export function exclusiveJson(p, value) {
  const destination = guestPath(p);
  fs.writeFileSync(destination, canonical(value)+'\n', {encoding:'utf8',flag:'wx'});
}
