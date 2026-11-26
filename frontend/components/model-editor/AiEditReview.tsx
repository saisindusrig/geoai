"use client";
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import {useState} from 'react';
export default function AiEditReview({editor}:{editor:EditableModelEditor}){
 const c=editor.platformPreview?.specialist;
 const p=editor.aiPreview;
 if(!p&&!editor.aiStatus&&!c)return null;
 if(c)return <SpecialistReview key={c.candidate_id} editor={editor} c={c}/>;
 const blocked=!!(editor.dirty||editor.inspectorPending||editor.saving||editor.loading||editor.loadError||editor.platformPreview||editor.comparison||p?.validation_errors.length);
 return <section aria-label="AI draft proposal review" className="space-y-2 border border-primary/25 bg-primary/5 p-3 text-xs">
  <p role="status" aria-live="polite">{editor.aiStatus}</p>
  {p&&<>
   <p>Project {editor.document?.project_id} · scenario {editor.document?.scenario_id} · saved revision {p.base_revision_id}</p>
   <p>Preview only · current model unchanged. Apply accepts these changes into the draft; Save is a separate action.</p>
   {p.patch.map(change=><div key={change.component_id} className="border border-border p-2"><strong>{editor.document?.components.find(c=>c.id===change.component_id)?.name??change.component_id}</strong>{Object.entries(change.changes).map(([field,value])=><p key={field}>{field}: {JSON.stringify(editor.document?.components.find(c=>c.id===change.component_id)?.[field as keyof typeof change.changes])} → {JSON.stringify(value)}</p>)}</div>)}
   <p>Positions and dimensions: metres in local ENU. Rotations: degrees. Illustrative materials do not establish strength. No engineering approval is granted.</p>
   {p.warnings.map((w,i)=><p key={i}>{w}</p>)}
   {!!p.validation_errors.length&&<p role="alert">{p.validation_errors.join(' · ')}</p>}
   <div className="flex gap-2"><button className="rounded bg-primary px-3 py-2 text-primary-foreground" disabled={blocked} onClick={()=>editor.acceptAiPreview()}>Apply proposal to draft</button><button onClick={editor.rejectAiPreview}>Cancel proposal</button></div>
   {editor.editError&&<p role="alert">{editor.editError}</p>}
  </>}
  {!p&&editor.aiStatus?.startsWith('Requesting')&&<button onClick={editor.rejectAiPreview}>Cancel proposal request</button>}
  {!p&&editor.aiStatus?.startsWith('Generating specialist')&&<button onClick={editor.rejectSpecialist}>Cancel specialist request</button>}
 </section>;
}

function SpecialistReview({editor,c}:{editor:EditableModelEditor;c:import("@/lib/specialist-preview").SpecialistCandidate}){
 const [reviewed,setReviewed]=useState(''); const [failure,setFailure]=useState('');
 return <section aria-label="Specialist candidate review" className="space-y-2 border border-primary/25 bg-primary/5 p-3 text-xs">
  <p role="status" aria-live="polite">{editor.aiStatus}</p><p>Project {c.project_id} · scenario {c.scenario_id} · saved source revision {c.source_revision_id}</p>
  <p>Temporary 3D preview · not applied or saved. Existing components remain unchanged. Candidate {c.candidate_id.slice(0,12)}.</p>
  {c.candidate_document.components.filter(v=>c.added_component_ids.includes(v.id)).map(v=><p key={v.id}>Add {v.name}: {v.geometry.kind==='box'?v.geometry.size.join(' × '):'unsupported'} m · centre ENU [{v.transform.position.join(', ')}] m · rotation [{v.transform.rotation_deg.join(', ')}]°</p>)}
  {c.warnings.map((w,i)=><p key={i}>{w}</p>)}
  <label className="flex gap-2"><input type="checkbox" checked={reviewed===c.candidate_id} onChange={e=>setReviewed(e.target.checked?c.candidate_id:'')}/>I reviewed this candidate, its dimensions and conceptual limitations.</label>
  {!editor.specialistPreviewReady&&<p role="status">Waiting for this candidate to finish rendering in 3D. Apply is unavailable.</p>}
  <div className="flex gap-2"><button className="rounded bg-primary px-3 py-2 text-primary-foreground" disabled={!editor.specialistPreviewReady||reviewed!==c.candidate_id||editor.dirty||editor.inspectorPending||editor.saving||editor.saveUnconfirmed||editor.aiStatus?.startsWith('Recording')} onClick={()=>{setFailure('');void editor.applySpecialist().catch(e=>setFailure(e instanceof Error?e.message:'Apply was not confirmed.'));}}>Approve concept and Apply to draft</button><button onClick={()=>{setFailure('');editor.rejectSpecialist();}}>Reject preview</button></div>
  <p>Concept review is recorded separately. It grants no engineering approval. Apply does not save a revision. Save this exact candidate before further edits.</p>
  {failure&&<p role="alert">{failure}</p>}
 </section>;

}
