"use client";
import {useEffect, useRef, useState} from 'react';
import {api, formatApiErrorMessage} from '@/lib/api';

const METHOD='IS456_2000_RECTANGULAR_BEAM_FLEXURE_LIMITED_V1';
type Context={model_revision_id:number;model_document_sha256:string;geometry:{component_id:string;width_mm:number;thickness_mm:number};method_manifest:{sha256:string}};
type DemandReference={result_id:number;result_sha256:string;status:string;action_basis:string;freshness:string;case_name:string;load_identity:{kind:string;name:string;factors?:{case_name:string;factor:number}[]};signed_min_knm:number;signed_max_knm:number;sample_count:number;design_moment_knm:null;verified_saved_design_demand:false};
export type BeamFlexureResult={method:string;status:string;minimum_steel_mm2:number;maximum_steel_mm2:number;provided_steel_mm2:number;required_steel_mm2:number|null;provided_moment_knm:number|null;limiting_moment_knm:number;trial_neutral_axis_mm:number;neutral_axis_limit_mm:number;minimum_check:string;maximum_check:string;inverse_moment_residual_knm:number|null;demand_provenance?:{status:string;factored_status:string;verified_saved_design_demand:boolean};binding:{project_id:number;model_revision_id:number;model_document_sha256:string;component:{component_id:string};method_manifest:{sha256:string};saved_reference?:DemandReference|null}};
type Props={projectId:number;revisionId:number;componentId:string;blocked:boolean};
const fields=[['effective_depth_mm','Effective depth mm'],['cube_strength_mpa','Cube strength MPa (20, 25, 30, 35, 40)'],['steel_yield_mpa','Steel yield MPa (415 or 500)'],['steel_modulus_mpa','Steel modulus MPa (200000 only)'],['provided_area_mm2','Provided bottom tension steel mm²'],['moment_knm','Independent factored positive moment kN·m'],['axial_force_kn','Section axial force kN (0 only)'],['torsion_knm','Section torsion kN·m (0 only)']] as const;
const sources=[['material_source','Material source'],['reinforcement_source','Reinforcement source'],['effective_depth_source','Effective depth source'],['factored_demand_source','Factored demand source']] as const;

function Content({projectId,revisionId,componentId,blocked}:Props){
  const [context,setContext]=useState<Context|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [values,setValues]=useState<Record<string,string>>({}),[reviewed,setReviewed]=useState(false),[result,setResult]=useState<BeamFlexureResult|null>(null);
  const sequence=useRef(0);
  const base=`/api/projects/${projectId}/engineering/assembly`;
  useEffect(()=>{
    let live=true;
    api.get<Context>(`${base}/beam-flexure-context?model_revision_id=${revisionId}&component_id=${encodeURIComponent(componentId)}`).then(c=>{
      if(live){if(c.model_revision_id!==revisionId||c.geometry.component_id!==componentId){setError('Beam identity changed; reload the saved revision.');return;}setContext(c);}
    }).catch(e=>{if(live)setError(formatApiErrorMessage(e));});
    return()=>{live=false;sequence.current=-1;};
  },[base,revisionId,componentId]);
  const edit=(key:string,value:string)=>{sequence.current++;setValues(v=>({...v,[key]:value}));setReviewed(false);setResult(null);};
  const complete=fields.every(([k])=>values[k]?.trim()!==''&&Number.isFinite(Number(values[k])))&&sources.every(([k])=>(values[k]?.trim().length??0)>=20)&&!!values.load_case?.trim();
  const referenceRequested=['source_result_id','source_result_sha256','source_load_case'].some(k=>!!values[k]?.trim());
  const referenceComplete=!referenceRequested||(Number.isSafeInteger(Number(values.source_result_id))&&Number(values.source_result_id)>0&&/^[0-9a-f]{64}$/.test(values.source_result_sha256??'')&&!!values.source_load_case?.trim());
  const run=async()=>{
    if(blocked||busy||!context||!complete||!referenceComplete||!reviewed)return;
    const token=++sequence.current;setBusy(true);setError('');setResult(null);
    const numeric=Object.fromEntries(fields.map(([key])=>[key,Number(values[key])]));
    try{
      const r=await api.post<BeamFlexureResult>(`${base}/beam-flexure-validate`,{
        model_revision_id:revisionId,model_document_sha256:context.model_document_sha256,method_sha256:context.method_manifest.sha256,component_id:componentId,
        ...(referenceRequested?{source_result_id:Number(values.source_result_id),source_result_sha256:values.source_result_sha256.trim(),source_load_case:values.source_load_case.trim()}:{}),
        section:{...numeric,...Object.fromEntries(sources.map(([k])=>[k,values[k].trim()])),load_case:values.load_case.trim(),width_mm:context.geometry.width_mm,thickness_mm:context.geometry.thickness_mm,
          units:'MM_MPA_KNM',classification:'ENGINEER_DECLARED_UNVERIFIED',profile:'IS456_2000_LIMITED_BEAM_PROVISIONS',section_shape:'RECTANGULAR_SINGLY_REINFORCED',tension_face:'BOTTOM_POSITIVE_BENDING',reviewed_section_assumptions:true},
      });
      if(sequence.current!==token)return;
      if(r.method!==METHOD||r.binding.project_id!==projectId||r.binding.model_revision_id!==revisionId||r.binding.component.component_id!==componentId||r.binding.model_document_sha256!==context.model_document_sha256||r.binding.method_manifest.sha256!==context.method_manifest.sha256)throw Error('Returned evidence identity mismatch; no result accepted.');
      if(referenceRequested&&(r.binding.saved_reference?.result_id!==Number(values.source_result_id)||r.binding.saved_reference?.result_sha256!==values.source_result_sha256.trim()||r.binding.saved_reference?.case_name!==values.source_load_case.trim()))throw Error('Saved demand reference identity mismatch; no result accepted.');
      setResult(r);
    }catch(e){if(sequence.current===token)setError(formatApiErrorMessage(e));}
    finally{if(sequence.current===token)setBusy(false);}
  };
  return <details className="space-y-2 rounded border border-border p-3 text-xs">
    <summary>Beam Flexure — Limited Validation</summary>
    <p>Unsaved section review of a horizontal rectangular beam, positive bending and bottom tension only. Historical IS 456:2000 provisions; complete amendments and supersession remain unqualified. No complete beam adequacy or engineering approval.</p>
    <p>Demand source: manually declared factored action — UNVERIFIED. Saved linear-case or user-combination peaks are REFERENCE_ONLY; there is no qualified Indian gravity, wind or seismic combination profile.</p>
    {blocked&&<p role="status">Draft or preview active: beam validation and previous results hidden.</p>}
    {!context&&!error&&<p role="status">Checking the current owned beam revision…</p>}
    {context&&<p>Saved b {context.geometry.width_mm} mm × D {context.geometry.thickness_mm} mm · revision {revisionId}. Canonical units: mm, MPa, mm², kN·m.</p>}
    <fieldset disabled={blocked||busy||!context} className="space-y-2 [&_input]:w-full [&_input]:bg-background [&_textarea]:w-full [&_textarea]:bg-background">
      {fields.map(([key,label])=><label className="block" key={key}>{label}<input aria-label={label} type="number" step="any" value={values[key]??''} onChange={e=>edit(key,e.target.value)}/></label>)}
      <label className="block">Declared factored load case<input aria-label="Declared factored load case" value={values.load_case??''} onChange={e=>edit('load_case',e.target.value)}/></label>
      {sources.map(([key,label])=><label className="block" key={key}>{label}<textarea aria-label={label} value={values[key]??''} onChange={e=>edit(key,e.target.value)}/></label>)}
      <p>Supply the factored moment independently with its source. Saved sample peaks are not automatically factored, combined or substituted. No material, reinforcement or depth is guessed from CAD.</p>
      <details><summary>Optional exact saved demand reference — never a design demand</summary>
        <label className="block">Saved result ID<input aria-label="Saved beam demand result ID" type="number" step="1" value={values.source_result_id??''} onChange={e=>edit('source_result_id',e.target.value)}/></label>
        <label className="block">Saved result SHA-256<input aria-label="Saved beam demand result SHA-256" value={values.source_result_sha256??''} onChange={e=>edit('source_result_sha256',e.target.value)}/></label>
        <label className="block">Exact saved load case or combination<input aria-label="Saved beam demand load case" value={values.source_load_case??''} onChange={e=>edit('source_load_case',e.target.value)}/></label>
        <p>All three values required together. Backend checks current revision, ownership, document, result digest, units and local-axis metadata. Missing or conflicting source evidence is rejected; no fallback to another case.</p>
      </details>
      <label className="block"><input aria-label="Review beam section assumptions" type="checkbox" className="!w-auto" checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/>I reviewed pure bending, bottom tension, sourced inputs and the limited historical provisions.</label>
      <button type="button" disabled={!complete||!referenceComplete||!reviewed} onClick={()=>void run()}>Validate beam section (unsaved)</button>
    </fieldset>
    {busy&&<p role="status">Validating section arithmetic; no structural solver…</p>}
    {result&&!blocked&&<article aria-label="Beam limited flexure result">
      <b>{result.status}</b><p>Unsaved — no Apply, Save or design approval.</p>
      <section aria-label="Beam demand provenance"><b>Demand qualification</b>
        <p>{result.demand_provenance?.status??'UNQUALIFIED_LEGACY_EVIDENCE'} · {result.demand_provenance?.factored_status??'FACTORED_STATUS_NOT_VERIFIED'} · verified saved engineering demand: No.</p>
        <p>Revision {result.binding.model_revision_id} · current at request only; edits invalidate this view. Typed moment uses kN·m, declared positive bottom tension; no code factor applied.</p>
        {result.binding.saved_reference&&<div><p>Reference #{result.binding.saved_reference.result_id} · {result.binding.saved_reference.status} · {result.binding.saved_reference.action_basis} · {result.binding.saved_reference.freshness}</p>
          <p>Saved case/combination: {result.binding.saved_reference.case_name} · {result.binding.saved_reference.load_identity.kind}</p>
          <p>Signed saved sample range {result.binding.saved_reference.signed_min_knm} to {result.binding.saved_reference.signed_max_knm} kN·m; {result.binding.saved_reference.sample_count} samples. Bottom-tension design mapping remains unqualified.</p>
          <p className="break-all">Exact result digest {result.binding.saved_reference.result_sha256}</p>
          <p>Declared factors: {result.binding.saved_reference.load_identity.factors?.map(f=>`${f.case_name} × ${f.factor}`).join(', ')??'No combination; independent case'}. These are not approved Indian-code factors.</p>
        </div>}
      </section>
      {result.status==='REJECTED_UNSUPPORTED_DOMAIN'&&<p role="alert">Rejected: the section or demand is outside the supported singly reinforced domain. No required steel or provided resistance is accepted.</p>}
      {result.status==='EXCEEDS_LIMITED_CHECKS'&&<p role="alert">The provided reinforcement or resistance does not satisfy these limited checks. Engineer review is required.</p>}
      <p>Beam minimum {result.minimum_steel_mm2.toFixed(3)} mm² ({result.minimum_check}); maximum {result.maximum_steel_mm2.toFixed(3)} mm² ({result.maximum_check}).</p>
      <p>Provided {result.provided_steel_mm2.toFixed(3)} mm²; required {result.required_steel_mm2===null?'not calculated — unsupported domain':`${result.required_steel_mm2.toFixed(3)} mm²`}.</p>
      <p>Limiting moment {result.limiting_moment_knm.toFixed(6)} kN·m; provided section moment {result.provided_moment_knm===null?'not evaluated':`${result.provided_moment_knm.toFixed(6)} kN·m`}.</p>
      <p>Trial yielded-steel neutral axis {result.trial_neutral_axis_mm.toFixed(3)} / limit {result.neutral_axis_limit_mm.toFixed(3)} mm. Outside that domain the trial axis is not a valid resistance solution.</p>
      <details><summary>Inputs, assumptions, residuals and exact identity evidence</summary><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(result,null,2)}</pre></details>
    </article>}
    <p>Beam rules: minimum 0.85bd/fy; maximum 0.04bD (D = total depth). No footing minimum. Shear, deflection, cracking, anchorage, bar spacing/fit, ductile/seismic detailing and whole-member design remain unqualified.</p>
    {error&&<p role="alert">{error}</p>}
  </details>;
}

export default function BeamFlexurePanel(props:Props){
  return <Content key={`${props.projectId}:${props.revisionId}:${props.componentId}`} {...props}/>;
}
