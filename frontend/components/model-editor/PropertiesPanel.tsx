"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NumberField } from "./NumberField";
import ComponentIdentity from "./ComponentIdentity";
import { componentDisplayName } from "@/lib/component-presentation";
import { componentEditPatch } from "@/lib/component-edit";
import { attachmentOf } from "@/lib/platform-attachments";
import type { EditableModelComponent } from "@/lib/types";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { ToolResult } from "@/lib/site-assistant";
function VectorEditor({ label, values, onChange, onPendingChange, onLiveChange, disabled, positive, names = ["X", "Y", "Z"] }: { label: string; values: [number, number, number]; onChange: (values: [number, number, number]) => void; onPendingChange: (field: string, pending: boolean) => void; onLiveChange?: (field: string, value: number | null) => void; disabled?: boolean; positive?: boolean; names?: string[] }) {
  return <div className="space-y-1.5"><p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">{label}</p><div className="grid grid-cols-3 gap-1.5">{names.map((axis,index) => <NumberField key={axis} label={`${label} ${axis}`} caption={axis} value={values[index]} disabled={disabled} positive={positive} onPendingChange={pending=>onPendingChange(`${label} ${axis}`,pending)} onLiveChange={val=>onLiveChange?.(`${label} ${axis}`,val)} onChange={value => { const next = [...values] as [number,number,number]; next[index] = value; onChange(next); }} />)}</div></div>;
}
export function PropertiesPanel({ editor }: { editor: EditableModelEditor }) {
  const component = editor.selected;
  if (!component) return <div className="space-y-3 p-4">
    <h3 className="text-sm font-semibold">Select a component</h3>
    <p className="text-xs text-muted-foreground">Pick a component in the viewport or find it in Layers to see its properties.</p>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" onClick={() => window.dispatchEvent(new Event("geoai:show-layers"))}>Browse layers</Button>
      <Button size="sm" variant="secondary" onClick={() => window.dispatchEvent(new CustomEvent("geoai:layer-action", { detail: "restore" }))}>Restore visibility</Button>
    </div>
  </div>;
  if (attachmentOf(component)) return <div className="space-y-3 p-3"><p className="text-xs">{componentDisplayName(component)}</p><p className="text-xs text-muted-foreground">Generated parts move with their assembly. Use Edit selected attachment in Assembly tools and parameters.</p><details><summary>Identity and source references</summary><ComponentIdentity component={component} document={editor.document} /></details></div>;
  return <ComponentEditForm key={JSON.stringify(component)} component={component} editor={editor} />;
}

function ComponentEditForm({component, editor}: {component: EditableModelComponent; editor: EditableModelEditor}) {
  const [draft, setDraft] = useState(() => structuredClone(component));
  const [previewing, setPreviewing] = useState(false);
  const [resetVersion,setResetVersion]=useState(0);
  const [formError,setFormError]=useState<string|null>(null);
  const [numericPending,setNumericPending]=useState<Set<string>>(()=>new Set());
  const numericPendingRef=useRef<Set<string>>(new Set());
  const [liveValues,setLiveValues]=useState<Record<string,number>>({});
  const liveValuesRef=useRef<Record<string,number>>({});
  const hasPendingNumbers=numericPending.size>0;
  const assistantProposal=useRef<ToolResult|null>(null);
  const applied=useRef(false);
  const effectiveDraft=(()=>{
    const entries=Object.entries(liveValues);
    if(!entries.length)return draft;
    const next=structuredClone(draft);
    const axisIndex=(axis:string)=>axis==='X'||axis==='East'?0:axis==='Y'||axis==='North'?1:2;
    for(const [field,val] of entries){
      if(field.startsWith('Dimensions · metres ') && (next.geometry.kind==='box'||next.geometry.kind==='extrusion')){
        next.geometry.size[axisIndex(field.slice('Dimensions · metres '.length))]=val;
      }else if(field.startsWith('Position · metres ')){
        next.transform.position[axisIndex(field.slice('Position · metres '.length))]=val;
      }else if(field.startsWith('Rotation · degrees ')){
        next.transform.rotation_deg[axisIndex(field.slice('Rotation · degrees '.length))]=val;
      }else if(field.startsWith('Scale ')){
        next.transform.scale[axisIndex(field.slice('Scale '.length))]=val;
      }
    }
    return next;
  })();
  const fieldsValid=(button:HTMLButtonElement)=>{
    const invalid=button.closest('[aria-label="Component edit form"]')?.querySelector('[aria-invalid="true"]');
    const unresolved=[...numericPendingRef.current].some(f=>!Number.isFinite(liveValuesRef.current[f]));
    setFormError(invalid ? "Correct the invalid fields before Preview or Apply, or Cancel to discard pending values." : unresolved ? "Confirm or cancel the pending numeric fields before Preview or Apply." : null);
    return !invalid&&!unresolved;
  };
  const patch = componentEditPatch(component, effectiveDraft);
  const changed = Object.keys(patch).length > 0;
  const setInspectorPending = editor.setInspectorPending;
  useEffect(() => {
    setInspectorPending?.(changed || previewing || hasPendingNumbers);
    return () => setInspectorPending?.(false);
  }, [changed, previewing, hasPendingNumbers, setInspectorPending]);
  const liveValueChanged=(field:string,val:number|null)=>{
    const current=liveValuesRef.current;
    if(val===null){if(!(field in current))return;const rest={...current};delete rest[field];liveValuesRef.current=rest;setLiveValues(rest);return;}
    if(current[field]===val)return;
    const next={...current,[field]:val};liveValuesRef.current=next;setLiveValues(next);
  };
  const numericPendingChanged=(field:string,pending:boolean)=>{
    if(pending){
      setInspectorPending?.(true);
      // Raw text has not yet reached draft. Withdraw the old geometry preview
      // immediately rather than suggesting it represents these new values.
      if(previewing){setPreviewing(false);window.dispatchEvent(new CustomEvent("geoai:component-preview",{detail:null}));}
    }
    const current=numericPendingRef.current;
    if(current.has(field)===pending)return;
    const next=new Set(current);if(pending)next.add(field);else next.delete(field);
    numericPendingRef.current=next;setNumericPending(next);
  };
  const disabled = component.locked || !!editor.comparison || !!editor.platformPreview || !!editor.aiPreview || editor.saving || editor.loading || !!editor.loadError;
  const cad = component.geometry.kind === "cad_mesh";
  useEffect(() => () => { window.dispatchEvent(new CustomEvent("geoai:component-preview", {detail:null})); }, []);
  useEffect(() => {
    const receive = (event: Event) => {
      const proposal = (event as CustomEvent<ToolResult>).detail;
      if (!proposal || !proposal.projectId || proposal.projectId !== editor.document?.project_id || proposal.revisionId !== editor.baseRevision?.id || proposal.componentId !== component.id || editor.dirty || changed || previewing || editor.inspectorPending || disabled || JSON.stringify(component.transform.position) !== JSON.stringify(proposal.before) || !Array.isArray(proposal.after) || proposal.after.length !== 3 || !proposal.after.every(v => Number.isFinite(v) && Math.abs(v) <= 100000)) return;
      const candidate = structuredClone(component);
      candidate.transform.position = proposal.after as [number, number, number];
      assistantProposal.current=proposal;
      setDraft(candidate); setPreviewing(true);
      window.dispatchEvent(new CustomEvent("geoai:component-preview", { detail: candidate }));
      window.dispatchEvent(new CustomEvent("geoai:assistant-preview-status", { detail: "Visual preview shown. Review in 3D, then explicitly Apply and Save model in the editor. No model has been saved." }));
    };
    window.addEventListener("geoai:assistant-preview-ready", receive);
    return () => window.removeEventListener("geoai:assistant-preview-ready", receive);
  }, [component, editor, disabled,changed,previewing]);
  useEffect(() => {
    const cancel = (event: Event) => {
      const target=(event as CustomEvent<ToolResult>).detail, active=assistantProposal.current;
      if (!previewing || !active || target?.componentId !== component.id || target.projectId!==active.projectId || target.revisionId!==active.revisionId || JSON.stringify(target.after)!==JSON.stringify(active.after) || target.documentHash!==active.documentHash) return;
      assistantProposal.current=null;
      setDraft(structuredClone(component)); setPreviewing(false); setFormError(null);
      window.dispatchEvent(new CustomEvent("geoai:component-preview", {detail:null}));
    };
    window.addEventListener("geoai:assistant-preview-cancel", cancel);
    return () => window.removeEventListener("geoai:assistant-preview-cancel", cancel);
  }, [component, previewing]);
  const update = (value: Partial<EditableModelComponent>) => {
    // Read the field's value first, then mark pending in its change handler.
    // Updating the parent during input capture can restore a controlled input
    // before React's bubbling onChange reads it in the document-root renderer.
    setInspectorPending?.(true);
    applied.current=false;
    assistantProposal.current=null;
    setDraft(current => ({...current, ...value}));
    setPreviewing(false);
    window.dispatchEvent(new CustomEvent("geoai:component-preview", {detail:null}));
  };
  const updateTransform = (key: "position" | "rotation_deg" | "scale", value: [number,number,number]) => update({transform:{...draft.transform,[key]:value}});
  const box = draft.geometry.kind === "box" || draft.geometry.kind === "extrusion" ? draft.geometry : null;
  const clearPreview = () => {assistantProposal.current=null;setPreviewing(false);window.dispatchEvent(new CustomEvent("geoai:component-preview", {detail:null}));};
  return <div key={resetVersion} tabIndex={-1} className="space-y-4 p-3" aria-label="Component edit form" data-component-id={component.id}>
    <h3 className="text-sm font-semibold">Edit component</h3>{editor.selectedIds?.length > 1 && <p className="text-xs text-muted-foreground">Fields edit {componentDisplayName(component)} only. Viewport transform tools move the selected group.</p>}
    <p className="text-xs text-muted-foreground">Local position uses east, north and up in metres. Apply updates the draft. Save model creates a revision.</p>
    {disabled && <p role="status" className="text-xs text-amber-200">Editing unavailable while locked or reviewing a preview.</p>}
    {cad && <p className="text-xs text-muted-foreground">CAD source geometry is read-only. Position and rotation retain the existing authorization gates.</p>}
    <label className="block text-xs">Component name<Input aria-label="Component name" value={draft.name} disabled={disabled} onChange={e=>update({name:e.target.value})} /></label>
    {box && <VectorEditor disabled={disabled || cad} positive label="Dimensions · metres" values={box.size} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={size=>update({geometry:{...box,size}})} />}
    <VectorEditor disabled={disabled} names={["East","North","Up"]} label="Position · metres" values={draft.transform.position} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("position",v)} />
    <VectorEditor disabled={disabled} label="Rotation · degrees" values={draft.transform.rotation_deg} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("rotation_deg",v)} />
    <details><summary className="text-xs">Scale and appearance</summary><div className="mt-3 space-y-3">
      <VectorEditor disabled={disabled || cad} positive label="Scale" values={draft.transform.scale} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("scale",v)} />
      <label className="block text-xs">Appearance name<Input aria-label="Appearance name" disabled={disabled || cad} value={draft.material.name} onChange={e=>update({material:{...draft.material,name:e.target.value}})} /></label>
      <label className="flex items-center gap-2 text-xs">Appearance color<input aria-label="Appearance color" disabled={disabled || cad} type="color" value={draft.material.color} onChange={e=>update({material:{...draft.material,color:e.target.value}})} /></label>
      <p className="text-xs text-muted-foreground">Illustrative finish only. These fields do not declare strength or solver properties.</p>
    </div></details>
    {formError && <p role="alert" className="text-xs text-destructive">{formError}</p>}
    <p role="status" className="text-xs">{previewing ? "Edit preview · not applied" : hasPendingNumbers ? "Unconfirmed numeric fields · not applied" : changed ? "Pending changes · not applied" : "No pending changes"}</p>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="secondary" disabled={disabled || !changed} onClick={event=>{if(!fieldsValid(event.currentTarget))return;setDraft(effectiveDraft);liveValuesRef.current={};setLiveValues({});numericPendingRef.current=new Set();setNumericPending(numericPendingRef.current);window.dispatchEvent(new CustomEvent("geoai:component-preview",{detail:effectiveDraft}));setPreviewing(true);}}>Preview</Button>
      <Button size="sm" disabled={disabled || !changed} onClick={event=>{
        if(applied.current||!fieldsValid(event.currentTarget))return;
        applied.current=true;
        const ai=!!assistantProposal.current;
        const accepted=editor.updateComponent(component.id,patch,ai?'ai_edit':'manual_edit');
        if(accepted!==true){applied.current=false;setFormError('Editor did not confirm Apply. Pending values retained; review the editor error.');return;}
        liveValuesRef.current={};setLiveValues({});numericPendingRef.current=new Set();setNumericPending(numericPendingRef.current);
        clearPreview();setInspectorPending?.(false);
        if(ai)window.dispatchEvent(new CustomEvent('geoai:assistant-preview-status',{detail:'Position proposal applied to draft · not saved. Use Save model revision explicitly.'}));
      }}>Apply</Button>
      <Button size="sm" variant="secondary" disabled={disabled} onClick={()=>{clearPreview();liveValuesRef.current={};setLiveValues({});numericPendingRef.current=new Set();setNumericPending(numericPendingRef.current);setInspectorPending?.(false);setFormError(null);setResetVersion(v=>v+1);setDraft(structuredClone(component));}}>Cancel</Button>
    </div>
    <details><summary className="text-xs">Identity and source references</summary><ComponentIdentity component={component} document={editor.document} /></details>
  </div>;
}

