// Entry point: intentionally requires future, independent guest execution approval.
import fs from 'node:fs';
import path from 'node:path';
import {authorize, BASE, guestPath, exclusiveJson, digest, canonical, DISCLAIMER} from './guest-guard.mjs';
import {makeFixtures, fixtureHash} from './fixture-models.mjs';
import {assertFixtures} from './fixture-assertions.mjs';
const approval=authorize('generateFixtures');
const fixtures=makeFixtures();
const expected=[
 'docs/analysis-workflow/frame-input-fixture.json','docs/structural-visual/project-793.json','docs/structural-visual/project-794.json',
 'docs/foundation-system/api-results.json','docs/spatial-frame/demo.json','docs/floor-system/floor-evidence.json',
 'docs/coupled-floor/validated-result.json','docs/release-phase-c/gate-2v/disposable/numerical-evidence.json','docs/release-phase-c/gate-2w/demand-disposable/evidence.json'
];
if(Object.keys(fixtures).length!==expected.length||expected.some(key=>!Object.hasOwn(fixtures,key)))throw Error('Exact nine synthetic destinations required; RC input is excluded');
const relationships=assertFixtures(fixtures); // All assertions complete before writing any payload.
const root=guestPath(path.join(BASE,'fixtures',approval.runId));
if(fs.existsSync(root))throw Error('Refusing overwrite/replay: output already exists');
// Operator must have independently approved the parent guest-only fixture root.
guestPath(path.dirname(root));fs.mkdirSync(root);
const payload=guestPath(path.join(root,'payload'));fs.mkdirSync(payload);
const entries=[];
for(const [relative,value] of Object.entries(fixtures)){
  if(!expected.includes(relative)||!/^docs\/[a-zA-Z0-9_./-]+\.json$/.test(relative)||relative.split('/').some(s=>s==='.'||s==='..'))throw Error('Unexpected fixture destination');
  const target=guestPath(path.join(payload,...relative.split('/')));fs.mkdirSync(path.dirname(target),{recursive:true});exclusiveJson(target,value);
  entries.push({path:relative,sha256:fixtureHash(value),bytes:Buffer.byteLength(canonical(value)+'\n'),classification:'NEW_SYNTHETIC_DISPLAY_INPUT',engineeringVerified:false});
}
exclusiveJson(path.join(root,'provenance.json'),{schemaVersion:1,producer:'guest-prep-generator-v1',runId:approval.runId,notice:DISCLAIMER,originalInputsRead:false,solverRun:false,assertionOutcome:relationships,files:entries,consumerCompatibility:'NOT_TESTED',historicalIds:'Literal branch identities in isolated fixtures only; never live API destinations',rcApplicationJson:'NOT_GENERATED_BLOCKED'});
exclusiveJson(path.join(root,'generation-complete.json'),{runId:approval.runId,files:entries.length,manifestSha256:digest(canonical(entries)),status:'GENERATED_FOR_REVIEW_NOT_INSTALLED'});
console.log(JSON.stringify({runId:approval.runId,files:entries.length,status:'GENERATED_FOR_REVIEW_NOT_INSTALLED'}));
