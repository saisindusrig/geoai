"use client";
import {outcome,type WorkspaceCommand} from "@/lib/workspace-assistant";
import {useEffect,useLayoutEffect,useRef,useState,type ReactNode} from 'react';
import {api,formatApiErrorMessage} from '@/lib/api';
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import {availability,endpoint,FAMILY_LABELS,isCurrentResult,loadViewState,methodFor,resultLabel,WORKFLOW_STEPS,type AnalysisFamily,type AnalysisMethod,type AnalysisRow,type WorkflowStep,type CapabilityResponse} from '@/lib/analysis-workflow';
import GuidedFrameInputs, { frameInputProgress } from './GuidedFrameInputs';
import type {FrameInputs,FrameGraph} from './PhysicalFramePanel';
import type {FoundationInputs,ReactionLink} from './FoundationSystemPanel';
import GuidedAnalysisResults,{clearAnalysisView} from './GuidedAnalysisResults';
type History={records:AnalysisRow[];fixture?:FoundationInputs;source_service_column_kn?:number};
type FoundationBody={inputs:{inputs:FoundationInputs;reaction_link?:ReactionLink|null}};
const emptyRows:Record<AnalysisMethod,AnalysisRow[]>={frame:[],slab:[],spatial:[],coupled:[],foundation:[]};
const fields=[['factored_column_kn','Factored column action · kN'],['concrete_cube_mpa','Concrete cube strength · MPa'],['concrete_cylinder_mpa','Concrete cylinder strength · MPa'],['steel_yield_mpa','Reinforcement yield strength · MPa'],['steel_modulus_mpa','Reinforcement elastic modulus · MPa'],['cover_mm','Concrete cover · mm'],['aggregate_mm','Maximum aggregate size · mm'],['stiffness_kn_m3','Winkler stiffness · kN/m³'],['undrained_strength_kpa','Undrained soil strength · kPa'],['soil_global_factor','Soil reference strength factor'],['concrete_unit_weight_kn_m3','Concrete unit weight · kN/m³'],['steel_density_kg_m3','Steel density · kg/m³']] as const;
export default function GuidedAnalysisWorkflow({editor,projectId,children}:{editor:EditableModelEditor;projectId:number;children:ReactNode}){
 const rid=editor.baseRevision?.id,doc=editor.document,storageKey=`geoai:analysis-guided:${projectId}`,defaultFamily:AnalysisFamily=doc?.metadata?.foundation_system?'foundation':doc?.metadata?.cad_slab_path_review?'floors':'structure';
 const [assistantCommand,setAssistantCommand]=useState<WorkspaceCommand|null>(null);
 const [family,setFamily]=useState<AnalysisFamily>(defaultFamily),[step,setStep]=useState<WorkflowStep>('select'),[advanced,setAdvanced]=useState(false),[rows,setRows]=useState(emptyRows),[foundationHistory,setFoundationHistory]=useState<History>(),[loading,setLoading]=useState(true),[error,setError]=useState(''),[phase,setPhase]=useState(''),[refresh,setRefresh]=useState(0),[readyStorage,setReadyStorage]=useState(false),[mode,setMode]=useState('loads'),[caseName,setCase]=useState('');
 const [frame,setFrame]=useState<Partial<FrameInputs>>(),[graph,setGraph]=useState<FrameGraph>(),[foundation,setFoundation]=useState<FoundationInputs>(),[link,setLink]=useState<ReactionLink|null>(null),[slab,setSlab]=useState<Record<string,unknown>>(),[inputDirty,setInputDirty]=useState(false),[consent,setConsent]=useState(false),[reviewed,setReviewed]=useState(false),[loadedInput,setLoadedInput]=useState<number>();
 const [capabilities,setCapabilities]=useState<CapabilityResponse>(),[selectedResult,setSelectedResult]=useState<number>();
 const [picks, setPicks] = useState<string[] | null>(null);
 const memberPicker = useRef<HTMLDetailsElement>(null);
 const hydrated=useRef(''),heading=useRef<HTMLHeadingElement>(null),method=methodFor(family,doc),base=`/api/projects/${projectId}/engineering/${endpoint(method)}`,list=rows[method],eligible=list.filter(r=>isCurrentResult(r,rid,capabilities?.methods[method].current_results.find(i=>i.id===r.id),projectId,method)),result=selectedResult===undefined?eligible[0]:eligible.find(r=>r.id===selectedResult),proposal=list.find(r=>method==='frame'?!!r.result.proposal:method==='slab'?!r.result.frames:method==='foundation'?r.type==='FOUNDATION_SYSTEM_PROPOSAL':!!r.result.proposal_sha256&&!r.result.cases),input=method==='frame'?list.find(r=>!!r.result.inputs&&!r.result.nodes):method==='slab'?list.find(r=>!r.result.frames):undefined;
 const blocked=loading||!!phase||!rid||editor.dirty||!!editor.platformPreview||!!editor.aiPreview||!!editor.comparison,available=availability(family,doc,capabilities),savedCurrent=!input||(input.model_revision_id===rid&&input.status!=='STALE'),inputsChanged=!!input&&loadedInput!==undefined&&input.id!==loadedInput;
 const members = doc?.components ?? [];
 const frameColumns = members.filter(component => component.category?.replace(/s$/i, "").toLowerCase() === "column");
 const frameBeams = members.filter(component => component.category?.replace(/s$/i, "").toLowerCase() === "beam");
 const hasFrameMembers = frameColumns.length >= 2 && frameBeams.length > 0;
 const selectedMembers = editor.selectedIds.map(id => members.find(component => component.id === id));
 const columns = selectedMembers.filter(member => member?.category === "column");
 const beam = selectedMembers.find(member => member?.category === "beam");
 const viewportPicks = selectedMembers.length === 3 && columns.length === 2 && beam
   ? [columns[0]!.id, beam.id, columns[1]!.id]
   : ["", "", ""];
 const selectionKey = viewportPicks[0] ? viewportPicks.join(",") : "";
 const frameSetupUnavailable = method === "frame" && !graph && !hasFrameMembers;
 const historyCache=useRef<{key:string;values:readonly (readonly [AnalysisMethod,History])[]}|null>(null);
 const historyKey=`${projectId}:${rid}:${refresh}:${!!doc?.metadata?.foundation_system}:${!!doc?.metadata?.coupled_floor_review}:${!!doc?.metadata?.spatial_frame_review}`;
 const metaKind=doc?.metadata?.coupled_floor_review?'coupled':doc?.metadata?.spatial_frame_review?'spatial':'other',foundationStudy=!!doc?.metadata?.foundation_system;
 useEffect(()=>{queueMicrotask(()=>{const saved=loadViewState(storageKey);if(saved){setFamily(saved.family);setStep(saved.step);setMode(saved.mode??'loads');setCase(saved.caseName??'');if(Number.isSafeInteger(saved.resultId))setSelectedResult(saved.resultId);}setReadyStorage(true);});},[storageKey]);
 useEffect(()=>{if(readyStorage)try{localStorage.setItem(storageKey,JSON.stringify({family,step,mode,caseName,resultId:selectedResult}));}catch{/* Browser preferences may be unavailable; never write project data. */}},[storageKey,readyStorage,family,step,mode,caseName,selectedResult]);
 useEffect(()=>{let live=true;if(!rid){queueMicrotask(()=>{if(live){setLoading(false);setCapabilities(undefined);}});return()=>{live=false;};}const controller=new AbortController();queueMicrotask(()=>{if(live){setLoading(true);setCapabilities(undefined);}});const kinds:AnalysisMethod[]=metaKind==='other'?['frame','slab']: [metaKind];if(foundationStudy)kinds.push('foundation');void api.get<CapabilityResponse>(`/api/projects/${projectId}/engineering/capabilities?model_revision_id=${rid}&selected_ids=${encodeURIComponent(selectionKey)}&saved_only=true`,controller.signal).then(async capability=>{if(capability.project_id!==projectId||capability.model_revision_id!==rid)throw Error('Capability response does not match the saved project/revision.');const values=historyCache.current?.key===historyKey?historyCache.current.values:await Promise.all(kinds.map(async key=>{const url=`/api/projects/${projectId}/engineering/${endpoint(key)}${key==='frame'?'?compact=true':key==='foundation'?`?model_revision_id=${rid}`:''}`;return [key,await api.get<History>(url,controller.signal)] as const;}));if(!live)return;historyCache.current={key:historyKey,values};setCapabilities(capability);const next={...emptyRows};for(const [key,h] of values){if(!Array.isArray(h.records))throw Error('Saved analysis response is incomplete. Retry reading evidence.');next[key]=h.records;if(key==='foundation')setFoundationHistory(h);}setRows(next);setError('');}).catch(e=>{if(live&&!controller.signal.aborted&&!(e instanceof DOMException&&e.name==='AbortError')&&!(e instanceof Error&&e.name==='AbortError')){setRows({...emptyRows});setError(formatApiErrorMessage(e));}}).finally(()=>{if(live)setLoading(false);});return()=>{live=false;controller.abort();};},[projectId,rid,metaKind,foundationStudy,refresh,selectionKey,historyKey,step,selectedResult]);
 useEffect(()=>{let live=true;queueMicrotask(()=>{if(!live||loading)return;const key=`${method}:${rid}`;if(hydrated.current===key)return;hydrated.current=key;setInputDirty(false);setConsent(false);setReviewed(false);setLoadedInput(input?.id);
  if(method==='frame'){setFrame(input?.result.inputs as FrameInputs|undefined);setGraph(input?.result.physical_to_analytical_graph as FrameGraph|undefined);}
  if(method==='slab')setSlab(input?.result.inputs as Record<string,unknown>|undefined);
  if(method==='foundation'){const b=(list.find(r=>r.status!=='STALE')?.result as FoundationBody|undefined)?.inputs;setFoundation(b?.inputs);setLink(b?.reaction_link??null);}
 });return()=>{live=false;};},[method,rid,input,list,loading]);
 useEffect(()=>{queueMicrotask(()=>setConsent(false));},[proposal?.id,proposal?.status,method,rid]);
 useEffect(()=>{if(step!=='results'||blocked||advanced)clearAnalysisView();return()=>clearAnalysisView();},[step,blocked,advanced]);
 useEffect(()=>{const navigate=(event:Event)=>{const d=(event as CustomEvent<{step?:WorkflowStep;advanced?:boolean}>).detail;if(d?.advanced)setAdvanced(true);else if(d?.step&&WORKFLOW_STEPS.includes(d.step)){setAdvanced(false);setStep(d.step);}};window.addEventListener('geoai:guided-navigation',navigate);return()=>window.removeEventListener('geoai:guided-navigation',navigate);},[]);
 useLayoutEffect(()=>{
  if(!readyStorage)return;
  const receive=(event:Event)=>{const c=(event as CustomEvent<WorkspaceCommand>).detail;if(c.projectId!==projectId)return;const requested=c.resultIdentity?.method;const nextFamily=requested==='foundation'?'foundation':requested==='slab'?'floors':'structure';
   if((c.expiresAt&&Date.now()>c.expiresAt)||c.revisionId!==rid||editor.dirty||methodFor(nextFamily,doc)!==requested){clearAnalysisView();outcome(c,false,'Result does not match this saved workspace or supported method.');return;}
   setAssistantCommand(c);setFamily(nextFamily);setAdvanced(false);setSelectedResult(c.resultIdentity!.id);setMode(c.mode!);setCase(c.loadCase!);setStep('results');
  };
  window.addEventListener('geoai:workspace-result',receive);return()=>window.removeEventListener('geoai:workspace-result',receive);
 },[projectId,rid,doc,editor.dirty,readyStorage]);
 useEffect(()=>{
  const c=assistantCommand;if(!c||loading)return;
  const identity=capabilities?.methods[c.resultIdentity!.method].current_results.find(r=>r.id===c.resultIdentity!.id);
  if((c.expiresAt&&Date.now()>c.expiresAt)||blocked||inputDirty||!identity||identity.model_document_sha256!==c.documentHash||!identity.load_cases.includes(c.loadCase!)||result?.id!==identity.id){
   clearAnalysisView();queueMicrotask(()=>{setAssistantCommand(null);setSelectedResult(-1);setStep('select');});outcome(c,false,'Exact result is stale, unavailable, or editor inputs changed. No result was substituted.');
  }
 },[assistantCommand,loading,capabilities,blocked,inputDirty,result]);
 const go=(next:WorkflowStep)=>{setStep(next);setConsent(false);queueMicrotask(()=>heading.current?.focus());};
 const change=()=>{setInputDirty(true);setConsent(false);setReviewed(false);};
 const action=async(label:string,fn:()=>Promise<void>)=>{setPhase(label);setError('');setConsent(false);try{await fn();setRefresh(v=>v+1);}catch(e){setError(formatApiErrorMessage(e));}finally{setPhase('');}};
 const selectFamily=(next:AnalysisFamily)=>{setFamily(next);setConsent(false);setReviewed(false);setMode('loads');setCase('');setSelectedResult(undefined);clearAnalysisView();};
 const framePicks = picks ?? viewportPicks;
 const memberCategories = ["column", "beam", "column"] as const;
 const validPicks = new Set(framePicks).size === 3 && framePicks.every((id, index) =>
   doc?.components.some(component => component.id === id && component.category?.replace(/s$/i, "").toLowerCase() === memberCategories[index])
 );
 const inspect = () => void action("Checking selected geometry", async () => {
   if (!validPicks || blocked) return;
   const checked = await api.post<FrameGraph>(base + "/preview", {
     model_revision_id: rid, component_ids: framePicks, allow_rigid_offsets: true,
   });
   editor.selectMany(checked.component_ids);
   setGraph(checked);
   setFrame({
     component_ids: checked.component_ids,
     sections: checked.members.map(member => ({
       component_id: member.component_id, shape: "solid_rectangle", elastic_modulus_pa: 0,
       area_m2: 0, inertia_m4: 0, material_name: "", material_source: "", section_source: "",
     })),
     connections: [], purpose: "VERIFICATION_ONLY", units: "SI", elements_per_member: 2,
   });
   setLoadedInput(input?.id);
   if (memberPicker.current) memberPicker.current.open = false;
   change();
 });
 const missing:string[]=[];
 if(!available.available)missing.push(available.reason);
 if(blocked)missing.push(editor.dirty||editor.platformPreview||editor.aiPreview||editor.comparison?'Save or discard model edits/preview before analysis.':'Wait for the saved model or current operation.');
 if(inputsChanged)missing.push('Saved engineering inputs changed elsewhere. Reload inputs before continuing.');
 if (method === "frame") {
   if (!graph || !frame) missing.push("Choose two columns and their beam, then check the geometry.");
   else {
     const progress = frameInputProgress(frame, graph);
     if (!progress.materials) missing.push("Complete the materials and sections for all three members.");
     if (!progress.supports) missing.push("Set base restraints and declare both analytical joints with sources.");
     if (!progress.loads) missing.push("Enter a positive horizontal load and its source.");
   }
 }
 if(method==='slab'&&!slab)missing.push('No reviewed slab/support mapping is saved. Use Advanced mode to declare the slab, supporting frames and exclusions first.');
 if(method==='foundation'&&!foundation)missing.push('Enter independently sourced foundation inputs or explicitly load the documented synthetic example.');
 if(method==='foundation'&&foundation&&fields.some(([key])=>!Number.isFinite(foundation[key])||foundation[key]<=0))missing.push('Complete the required positive action, material, soil and detailing values.');
 if(method==='slab'&&slab&&(!(Number(slab.intensity_kn_m2)>0)||String(slab.source??'').length<5))missing.push('Declare positive slab pressure and its source.');
 if(!savedCurrent&&!inputDirty)missing.push('Saved inputs are stale for this revision. Reinspect and save current inputs.');
 const prepare=()=>void action('Preparing exact review',async()=>{
  if(!available.available||!capabilities)throw Error('Read backend capability status before preparing a review.');
  if(method==='frame'){if(!frame||!graph)throw Error('Inspect geometry first');if(inputDirty||!input){const saved=await api.post<AnalysisRow>(base+'/inputs',{...frame,component_ids:graph.component_ids,model_revision_id:rid,base_input_id:input?.id??null});setLoadedInput(saved.id);setInputDirty(false);}editor.selectMany(graph.component_ids);await api.post(base+'/proposals',{model_revision_id:rid,component_ids:graph.component_ids,provider:'mock',model:'gemini-2.5-flash',allow_rigid_offsets:!!graph.beam_offsets_m});}
  if(method==='slab'){if(!slab)throw Error('Reviewed slab inputs required');const saved=await api.post<AnalysisRow>(base+'/inputs',{...slab,model_revision_id:rid,base_input_id:input?.id??null});setLoadedInput(saved.id);setInputDirty(false);}
  if(method==='foundation'){if(!foundation)throw Error('Independent inputs required');await api.post(base+'/preview',{model_revision_id:rid,inputs:foundation,reaction_link:link});setInputDirty(false);}
  if(method==='spatial')await api.post(base+'/review',{model_revision_id:rid,inputs:(doc?.metadata?.spatial_frame_review as {input:unknown}).input});
  if(method==='coupled')await api.post(base+'/review',{model_revision_id:rid,review_parametric_geometry:true});
  go('analyze');
 });
 const proposalReady=proposal&&(method==='slab'?proposal.status==='AWAITING_AUTHORIZATION':method==='foundation'?proposal.status==='AWAITING_EXPLICIT_REVIEW':proposal.status==='AWAITING_AUTHORIZATION')&&!inputDirty&&!inputsChanged&&!!capabilities?.methods[method].can_review;
 const authorize=()=>void action('Running authorized local calculation — waiting for solver',async()=>{if(!capabilities?.methods[method].can_review||!proposal||!proposalReady||!consent)throw Error('Review and authorize the exact current proposal first');
  await api.post(base+(method==='foundation'?'/authorize':'/authorize-run'),method==='slab'?{input_id:proposal.id,input_sha256:proposal.result.input_sha256,authorize_solver:true}:method==='foundation'?{proposal_id:proposal.id,proposal_sha256:proposal.result.proposal_sha256,authorize_calculation:true}:{proposal_id:proposal.id,proposal_sha256:proposal.result.proposal_sha256,authorize_solver:true});go('results');
 });
 const download=()=>{const text=JSON.stringify({project_id:projectId,model_revision_id:rid,method,saved_result:result},null,2),url=URL.createObjectURL(new Blob([text],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=`analysis-${projectId}-${result?.id}.json`;a.click();URL.revokeObjectURL(url);};
 const renderMemberPicker = () => <>
   <div className="grid gap-2">
     {["Column 1", "Beam", "Column 2"].map((label, index) => <label key={label} className="text-xs font-medium">
       {label}
       <select
         aria-label={`Analysis ${label}`}
         value={framePicks[index]}
         disabled={blocked}
         onChange={event => {
           const id = event.target.value;
           setPicks(framePicks.map((previous, position) => position === index ? id : previous));
         }}
       >
         <option value="">Choose a member</option>
         {(index === 1 ? frameBeams : frameColumns).map(component =>
           <option key={component.id} value={component.id} disabled={framePicks.some((id, position) => id === component.id && position !== index)}>{component.name}</option>
         )}
       </select>
     </label>)}
   </div>
   <div className="flex flex-wrap gap-2">
     <button type="button" className="bg-primary text-primary-foreground" disabled={blocked || !validPicks} onClick={inspect}>Check frame geometry</button>
     {picks && <button type="button" disabled={blocked} onClick={() => setPicks(null)}>Use viewport selection</button>}
   </div>
 </>;
 const names=editor.selectedIds.map(id=>doc?.components.find(c=>c.id===id)?.name??id);
 return <section data-guided-workspace-ready={readyStorage?"true":undefined} aria-label="Guided Analysis" className="space-y-4 p-3 text-sm [&_button]:rounded-lg [&_button]:border [&_button]:border-border [&_button]:px-3 [&_button]:py-2 [&_button:disabled]:opacity-40 [&_button:focus-visible]:outline-2 [&_button:focus-visible]:outline-primary [&_input:not([type=checkbox])]:w-full [&_input]:bg-background [&_input]:border [&_input]:border-border [&_input]:p-1 [&_select]:w-full [&_select]:bg-background [&_select]:border [&_select]:border-border [&_label]:block [&_label]:space-y-1">
  <div className="sticky -top-3 z-20 space-y-2 border-b border-border bg-background pb-2 pt-2">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-sm font-semibold">{advanced ? "Advanced analysis" : "Guided analysis"}</h2>
      <button aria-pressed={advanced} onClick={() => { setAdvanced(value => !value); clearAnalysisView(); }}>
        {advanced ? "Return to guided workflow" : "Advanced mode"}
      </button>
    </div>
    {!advanced && <nav aria-label="Analysis steps" className="grid grid-cols-4 gap-1">
      {WORKFLOW_STEPS.map((stage, index) => <button key={stage} aria-current={step === stage ? "step" : undefined} disabled={!!phase} onClick={() => go(stage)} aria-label={`${index + 1} ${stage.toUpperCase()}`} className={`px-1! text-xs ${step === stage ? "border-primary! bg-primary/10 font-semibold text-primary" : "text-muted-foreground"}`}>
        {index + 1} {stage[0].toUpperCase()}{stage.slice(1)}
      </button>)}
    </nav>}
  </div>
  <div aria-label="Current analysis context" className="space-y-2 rounded-lg bg-muted/40 p-2.5 text-xs">
    {step !== "select" && <p className="font-semibold">{FAMILY_LABELS[family]}</p>}
    <p>Saved result: {result ? `#${result.id} · ${resultLabel(result)}` : "None current"}{caseName ? ` · ${caseName}` : ""}</p>
    {step === "results" && <button onClick={() => { clearAnalysisView(); window.dispatchEvent(new CustomEvent("geoai:guided-restore-model")); }}>Restore model</button>}
    <details>
      <summary className="cursor-pointer font-medium text-muted-foreground">Model details and diagnostics</summary>
      <div className="space-y-2 pt-2">
        <p>Revision {rid ?? "not saved"} · {doc?.components.length ?? 0} CAD components</p>
        <p className="break-words">Selected: {names.length ? names.join(", ") : "No components selected"}</p>
        <p>Method: {{frame:"Linear planar frame",slab:"One-way floor loads",spatial:"Linear spatial frame",coupled:"Synthetic shell–frame",foundation:"Bounded foundation study"}[method]}</p>
        <a className="block text-primary underline" href={`/diagnostics?project_id=${projectId}&model_revision_id=${rid ?? ""}`}>Diagnostics for this saved model</a>
        <div className="flex flex-wrap gap-2">
          <button disabled={loading || !!phase} onClick={() => setRefresh(value => value + 1)}>Refresh saved analysis</button>
          {step !== "results" && <button onClick={() => { clearAnalysisView(); window.dispatchEvent(new CustomEvent("geoai:guided-restore-model")); }}>Restore model</button>}
        </div>
      </div>
    </details>
  </div>
  {advanced?<div aria-label="Advanced engineering tools">{children}</div>:<>

  <h3 ref={heading} tabIndex={-1} className="text-base font-semibold outline-none">{{select:'Choose what to analyze',inputs:'Review engineering inputs',analyze:'Review and authorize',results:'Explore saved results'}[step]}</h3>
  {loading&&<p role="status">Reading saved analysis — no calculation is running.</p>}{phase&&<p role="status" aria-live="polite">{phase}. No further action is needed while this request runs.</p>}{error&&<div role="alert"><p>{error}</p><button disabled={!!phase} onClick={()=>setRefresh(v=>v+1)}>Retry reading saved analysis</button><p>Failed/stale proposals require a new review; calculations are never retried automatically.</p></div>}
  {!loading && !advanced && frameSetupUnavailable && (step === "select" || step === "inputs") &&
    <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3 text-xs">
      <p className="font-semibold">This revision has no selectable frame for this check</p>
      <p>The planar frame check needs two components classified as columns and one classified as a beam. This revision has {frameColumns.length} columns and {frameBeams.length} beams with those classifications.</p>
      <button type="button" onClick={() => window.dispatchEvent(new Event("geoai:show-review"))}>Open geometry review</button>
    </div>}
  {step==='select'&&<>{!result&&list.some(r=>r.status==='STALE')&&<p className="text-amber-200">Saved results are stale for this revision or latest review. A new exact authorization is required; no solver was rerun.</p>}<div className="space-y-2">{(Object.keys(FAMILY_LABELS) as AnalysisFamily[]).map(key=>{const a=availability(key,doc,capabilities);return <button key={key} className="block w-full text-left hover:bg-muted/50 aria-pressed:border-primary! aria-pressed:bg-primary/5" aria-pressed={family===key} onClick={()=>selectFamily(key)}><b>{FAMILY_LABELS[key]}</b><span className="mt-1 block text-xs">{loading && !capabilities ? 'Checking availability…' : <><strong className="font-medium">{{SUPPORTED:'Available',MISSING_INPUTS:'Inputs needed',UNSUPPORTED:'Unavailable for this model',STALE:'Review required'}[a.status]}</strong><span className="mt-0.5 block text-muted-foreground">{a.reason}</span></>}</span></button>;})}</div><button className="w-full bg-primary text-primary-foreground" disabled={blocked||!available.available||frameSetupUnavailable} onClick={()=>go('inputs')}>Continue to inputs</button>{result&&<button className="w-full" disabled={blocked} onClick={()=>go('results')}>Open saved results — no rerun</button>}</>}
  {step==='inputs'&&<>
   {!loading && !frameSetupUnavailable && <p role="status" className="rounded-lg bg-muted/50 px-3 py-2 text-xs">
     {missing.length ? <><strong>Next required:</strong> {missing[0]}</> : "Inputs ready for calculation review."}
   </p>}
   {method === "slab" && !slab && <button type="button" onClick={() => setAdvanced(true)}>Set up slab and supports in Advanced mode</button>}
   {method === "frame" && !frameSetupUnavailable && <>
     {graph && frame ? <>
       <details ref={memberPicker} className="workspace-inspector-disclosure">
         <summary>Change frame members</summary>
         <p className="pb-2 text-xs text-muted-foreground">Checking a different selection starts a new set of frame inputs.</p>
         <div className="space-y-2 pb-3">
           <button type="button" disabled={blocked} onClick={() => { setPicks(null); editor.selectMany(graph.component_ids); }}>Highlight checked members</button>
           {renderMemberPicker()}
         </div>
       </details>
       <GuidedFrameInputs key={graph.component_ids.join(",")} value={frame} graph={graph} change={updated => { setFrame(updated); change(); }} />
     </> : <section className="space-y-3 rounded-lg border border-border p-3" aria-label="Frame members">
       <h4 className="font-semibold">Choose frame members</h4>
       <p className="text-xs text-muted-foreground">Pick two columns and their connecting beam in 3D, or choose them below.</p>
       {renderMemberPicker()}
     </section>}
   </>}
   {method==='slab'&&<>{slab?<><p>Saved slab/support mapping, source identities and declarations are retained. This is LOAD-ONLY one-way allocation, not plate analysis.</p><label>Uniform pressure · kN/m²<input aria-label="Guided slab pressure" type="number" value={Number(slab.intensity_kn_m2)} onChange={e=>{setSlab({...slab,intensity_kn_m2:Number(e.target.value)});change();}}/></label><label>Pressure source<input value={String(slab.source??'')} onChange={e=>{setSlab({...slab,source:e.target.value});change();}}/></label><details><summary>Support mapping, assumptions and sources</summary><p>{String(slab.support_assumption??'')}</p><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(slab,null,2)}</pre></details></>:<p>No saved slab/support mapping. Advanced mode retains the complete explicit mapping tools.</p>}</>}
   {(method==='spatial'||method==='coupled')&&<><p>{method==='coupled'?'Prescribed one-storey 4 × 4 m shell–frame example: 160 mm slab, E 30 GPa, ν 0.2, −5 kPa gravity, zero offsets.':'Saved parametric spatial-frame inputs: declared sections, material moduli, explicit nodes, fixed bases and load cases.'}</p><p>These are reviewed synthetic inputs, not site defaults. No material or load value is invented. Geometry and specialized input edits remain in Advanced mode and require a new review.</p><details><summary>Exact saved inputs and analytical assumptions</summary><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(method==='coupled'?doc?.metadata?.coupled_floor_review:doc?.metadata?.spatial_frame_review,null,2)}</pre></details></>}
   {method==='foundation'&&available.available&&<>{!foundation&&foundationHistory?.fixture&&<button onClick={()=>{setFoundation(foundationHistory.fixture);change();}}>Load documented synthetic inputs — not site properties</button>}{foundation&&<><p>Saved service column action {foundationHistory?.source_service_column_kn} kN. Factored action, soil properties and material strengths are independent declarations; no automatic code combinations.</p><label>Code and edition<select aria-label="Guided foundation edition" value={foundation.profile} onChange={e=>{setFoundation({...foundation,profile:e.target.value});change();}}>{['IS456-2000-A1A2','ACI318-14','ACI318-19','ACI318-25'].map(v=><option key={v}>{v}</option>)}</select></label><p>Unsupported editions/checks remain disabled; selecting an edition never substitutes another method.</p>{fields.map(([key,label])=><label key={key}>{label}<input type="number" value={Number.isFinite(foundation[key])?foundation[key]:''} onChange={e=>{setFoundation({...foundation,[key]:e.target.value===''?NaN:Number(e.target.value)});change();}}/></label>)}{(['east_west','north_south'] as const).map(key=><fieldset key={key}><legend>{key==='east_west'?'East–west':'North–south'} reinforcement</legend>{(['diameter_mm','count'] as const).map(prop=><label key={prop}>{prop==='diameter_mm'?'Bar diameter · mm':'Number of bars'}<input type="number" value={foundation[key][prop]} onChange={e=>{setFoundation({...foundation,[key]:{...foundation[key],[prop]:Number(e.target.value)}});change();}}/></label>)}</fieldset>)}<details><summary>Sources, jurisdiction and analytical assumptions</summary>{(['jurisdiction','factored_action_source','material_source','soil_source','detailing_source'] as const).map(key=><label key={key}>{key.replaceAll('_',' ')}<input value={foundation[key]} onChange={e=>{setFoundation({...foundation,[key]:e.target.value});change();}}/></label>)}<p>Saved reaction mapping is retained unchanged; use Advanced mode for explicit mapping and geometry alternatives.</p></details></>}</>}
   {!frameSetupUnavailable && <button className="w-full bg-primary text-primary-foreground" disabled={missing.length > 0} onClick={()=>go('analyze')}>Continue to review</button>}
  </>}
  {step==='analyze'&&<><ul aria-label="Analysis readiness" className="space-y-2"><li>{rid?'✓ Saved revision selected':'Missing saved revision'}</li><li>{available.available?'✓ Method available for review':'Method not available'}</li><li>{result?'✓ Saved result available; rerunning is optional':'No current saved result'}</li>{missing.map(m=><li key={m} className="rounded-lg border border-border bg-muted/40 p-2 text-foreground">Required: {m}</li>)}</ul><p className="rounded-lg bg-muted/50 p-2.5 text-xs text-muted-foreground">Results apply to the declared analytical model. Structural safety, connection capacity, and code compliance require separate checks.</p><label><input aria-label="Review analytical assumptions" type="checkbox" checked={reviewed} disabled={blocked} onChange={e=>setReviewed(e.target.checked)}/>I reviewed the declared inputs, analytical assumptions and exclusions.</label>
   {proposalReady?<><p>Exact review #{proposal.id} is ready. Authorizing this proposal does not approve structural safety or change CAD geometry.</p><details><summary>Exact proposal identity and complete evidence</summary><p className="break-all">{String(proposal.result.proposal_sha256??proposal.result.input_sha256)}</p><pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(proposal.result,null,2)}</pre></details><label><input aria-label="Authorize exact reviewed analysis" type="checkbox" checked={consent} disabled={blocked||!reviewed||missing.length>0} onChange={e=>setConsent(e.target.checked)}/>Authorize this exact reviewed calculation</label><button className="w-full bg-primary text-primary-foreground" disabled={blocked||!reviewed||!consent||missing.length>0} onClick={authorize}>Authorize and analyze</button><button disabled={blocked||missing.length>0||!reviewed} onClick={prepare}>Replace with a new exact review</button></>:<button className="w-full bg-primary text-primary-foreground" disabled={blocked||missing.length>0||!reviewed} onClick={prepare}>Prepare calculation review</button>}
   {result&&<button disabled={blocked} onClick={()=>go('results')}>Use saved results instead — no rerun</button>}<button disabled={!!phase} onClick={()=>go('inputs')}>Edit inputs</button>
  </>}
  {step==='results'&&<><label>Saved result<select aria-label="Current saved analysis result" value={result?.id??''} onChange={e=>{setSelectedResult(Number(e.target.value));setCase('');}}><option value="">Select a current saved result</option>{eligible.map(r=><option key={r.id} value={r.id}>#{r.id} · {resultLabel(r)}</option>)}</select></label>{!!capabilities?.methods[method].history.length&&<details><summary>Historical and failed evidence — not current results</summary>{capabilities.methods[method].history.map(r=><p key={r.id}>#{r.id} · revision {r.model_revision_id} · {r.status} · {r.current?'Current eligible evidence':'Historical / unavailable for current visualization'}</p>)}<p>Full immutable records remain available in Advanced mode.</p></details>}</>}
  {step==='results'&&(result&&!inputDirty&&!blocked?<GuidedAnalysisResults assistantCommand={assistantCommand??undefined} editor={editor} method={method} row={result} frameRows={rows.frame} slabRows={rows.slab} mode={mode} setMode={setMode} caseName={caseName} setCase={setCase} download={download}/>:<><p>{inputDirty?'Input draft changed. Saved overlays are hidden until the draft is resolved.':'No current result for this method and revision. Stale and failed results are not displayed as verified.'}</p><button onClick={()=>go('inputs')}>Review inputs</button></>)}
  <details className="border-t border-border pt-2 text-xs"><summary className="cursor-pointer text-muted-foreground">Saved data options</summary><button disabled={!!phase} onClick={()=>{hydrated.current='';setRefresh(v=>v+1);}}>Reload saved inputs and results</button><p>Reopening restores browser view preferences and saved evidence only. It never authorizes or reruns a solver.</p></details>
  </>}
 </section>;
}
