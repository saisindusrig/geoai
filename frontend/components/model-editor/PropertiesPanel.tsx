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
import { useProjectStore } from "@/stores/projectStore";

const DENSITY_BY_FAMILY: Record<string, number> = {
  steel: 7850,
  rebar: 7850,
  concrete: 2400,
  asphalt: 2300,
  earth: 1800,
  glass: 2500,
};

function EngineeringFabricationSpecCard({ component }: { component: EditableModelComponent }) {
  const utilEntry = useProjectStore(
    (s) => s.componentUtilizations[component.id] ?? s.componentUtilizations[component.name],
  );
  const meta = (component.metadata ?? {}) as Record<string, unknown>;
  const cat = (component.category || "").toLowerCase();
  const matFamily = (
    component.material_family ||
    (cat.includes("rebar")
      ? "rebar"
      : cat.includes("girder") ||
          cat.includes("steel") ||
          cat.includes("truss") ||
          cat.includes("gusset") ||
          cat.includes("stiffener") ||
          cat.includes("bolt") ||
          cat.includes("stud") ||
          cat.includes("base_plate")
        ? "steel"
        : "concrete")
  ).toLowerCase();

  const sectionLabel = typeof meta.section_label === "string" ? meta.section_label : null;
  const steelProfile = typeof meta.steel_profile === "string" ? meta.steel_profile : null;
  const steelAreaM2 = typeof meta.steel_area_m2 === "number" ? meta.steel_area_m2 : null;
  const depthM = typeof meta.depth_m === "number" ? meta.depth_m : null;
  const flangeWM = typeof meta.flange_w_m === "number" ? meta.flange_w_m : null;
  const webThkM = typeof meta.web_thk_m === "number" ? meta.web_thk_m : null;
  const flangeThkM = typeof meta.flange_thk_m === "number" ? meta.flange_thk_m : null;
  const lengthM =
    typeof meta.length_m === "number"
      ? meta.length_m
      : component.geometry.kind === "box" || component.geometry.kind === "extrusion"
        ? (component.geometry.height_m ?? component.geometry.size[2])
        : component.geometry.kind === "cylinder" || component.geometry.kind === "sweep"
          ? Math.hypot(
              component.geometry.end[0] - component.geometry.start[0],
              component.geometry.end[1] - component.geometry.start[1],
              component.geometry.end[2] - component.geometry.start[2],
            )
          : null;

  const batchedSegs = Array.isArray(meta.batched_segments) ? meta.batched_segments : null;
  const boltCount = typeof meta.bolt_count === "number" ? meta.bolt_count : null;
  const boltDiaMm = typeof meta.bolt_dia_mm === "number" ? meta.bolt_dia_mm : null;
  const boltGrade = typeof meta.bolt_grade === "string" ? meta.bolt_grade : null;
  const fastenerSpec = typeof meta.fastener_spec === "string" ? meta.fastener_spec : null;
  const fastenerRole = typeof meta.fastener_role === "string" ? meta.fastener_role : null;
  const pretensionKn = typeof meta.pretension_kn === "number" ? meta.pretension_kn : null;
  const nutWasherSets = typeof meta.nut_washer_sets === "number" ? meta.nut_washer_sets : null;
  const auxScrews =
    typeof meta.clamp_screw_count === "number"
      ? meta.clamp_screw_count
      : typeof meta.cap_screw_count === "number"
        ? meta.cap_screw_count
        : null;
  const strandCount =
    typeof meta.strand_count === "number"
      ? meta.strand_count
      : typeof meta.cable_strands === "number"
        ? meta.cable_strands
        : null;
  const studCount = typeof meta.stud_count === "number" ? meta.stud_count : null;

  let estMassKg: number | null = null;
  if (typeof meta.steel_plate_kg === "number") {
    estMassKg = meta.steel_plate_kg;
  } else if (steelAreaM2 && lengthM) {
    estMassKg = steelAreaM2 * lengthM * 7850;
  } else if (batchedSegs && batchedSegs.length > 0) {
    let vSum = 0;
    for (const seg of batchedSegs) {
      if (seg && typeof seg === "object") {
        const sRec = seg as Record<string, unknown>;
        if (Array.isArray(sRec.start) && Array.isArray(sRec.end)) {
          const r = typeof sRec.radius_m === "number" ? sRec.radius_m : 0.012;
          const len = Math.hypot(
            Number(sRec.end[0]) - Number(sRec.start[0]),
            Number(sRec.end[1]) - Number(sRec.start[1]),
            Number(sRec.end[2]) - Number(sRec.start[2]),
          );
          vSum += Math.PI * r * r * len;
        }
      }
    }
    if (vSum > 0) estMassKg = vSum * (DENSITY_BY_FAMILY[matFamily] ?? 7850);
  } else if (component.geometry.kind === "box" || component.geometry.kind === "extrusion") {
    const [sx, sy, sz] = component.geometry.size;
    const sc = component.transform.scale;
    const vol = sx * sc[0] * sy * sc[1] * sz * sc[2];
    estMassKg = vol * (DENSITY_BY_FAMILY[matFamily] ?? 2400);
  }

  const weldSpec =
    matFamily === "steel"
      ? cat.includes("girder") || cat.includes("base_plate") || cat.includes("stiffener")
        ? "8mm E70XX Shop Fillet (5.6mm throat)"
        : "6mm E70XX Fillet + Gr.10.9 HSFG"
      : null;

  return (
    <div
      aria-label="Engineering and fabrication specifications"
      className="space-y-1.5 rounded-md border border-border/80 bg-muted/35 p-2.5 text-[11px]"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold uppercase tracking-wider text-[10px] text-muted-foreground">
          Engineering & Fabrication Spec
        </span>
        {utilEntry && (
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
              utilEntry.status === "PASS"
                ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                : utilEntry.status === "WARNING"
                  ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                  : "bg-red-500/15 text-red-600 dark:text-red-400"
            }`}
          >
            {Math.round(utilEntry.utilization * 100)}% {utilEntry.status}
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
        <div>
          <span className="text-muted-foreground">Designation: </span>
          <span className="font-medium">{sectionLabel ?? (steelProfile || component.category)}</span>
        </div>
        <div>
          <span className="text-muted-foreground">Material: </span>
          <span className="font-medium capitalize">{matFamily}</span>
        </div>
        {depthM !== null && flangeWM !== null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Profile: </span>
            <span className="font-mono text-[10px]">
              {Math.round(depthM * 1000)}×{Math.round(flangeWM * 1000)}mm
              {webThkM !== null && flangeThkM !== null
                ? ` (tw=${(webThkM * 1000).toFixed(1)}, tf=${(flangeThkM * 1000).toFixed(1)}mm)`
                : ""}
              {steelAreaM2 ? ` · ${(steelAreaM2 * 1e4).toFixed(1)} cm²` : ""}
            </span>
          </div>
        )}
        {estMassKg !== null && Number.isFinite(estMassKg) && (
          <div>
            <span className="text-muted-foreground">Est. Mass: </span>
            <span className="font-medium">
              {estMassKg >= 1000 ? `${(estMassKg / 1000).toFixed(2)} t` : `${estMassKg.toFixed(1)} kg`}
            </span>
          </div>
        )}
        {lengthM !== null && Number.isFinite(lengthM) && (
          <div>
            <span className="text-muted-foreground">Span/Len: </span>
            <span className="font-medium">{lengthM.toFixed(2)} m</span>
          </div>
        )}
        {boltCount !== null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Fasteners: </span>
            <span className="font-medium">
              {boltCount} × {fastenerSpec ?? `M${boltDiaMm ?? 24} ${boltGrade ?? "HSFG Gr.10.9"} Bolts`}
            </span>
          </div>
        )}
        {nutWasherSets !== null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Hardware &amp; Preload: </span>
            <span className="font-medium">
              +{nutWasherSets} Hex Nuts/Washers
              {auxScrews !== null ? ` · +${auxScrews} Clamp/Cap Screws` : ""}
              {pretensionKn !== null ? ` · ${pretensionKn} kN Preload` : ""}
            </span>
          </div>
        )}
        {fastenerRole && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Joint Role: </span>
            <span className="font-medium">{fastenerRole}</span>
          </div>
        )}
        {strandCount !== null && boltCount === null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Stay-Cable Tendon: </span>
            <span className="font-medium">{strandCount} × Ø15.7mm 7-Wire Strands (1860 MPa HDPE Sheathed)</span>
          </div>
        )}
        {studCount !== null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Shear / Anchor Studs: </span>
            <span className="font-medium">{studCount} × {fastenerSpec ?? "Ø19×140mm Headed Nelson Studs"}</span>
          </div>
        )}
        {batchedSegs && boltCount === null && studCount === null && (
          <div className="col-span-2">
            <span className="text-muted-foreground">3D Detailed Elements: </span>
            <span className="font-medium">{batchedSegs.length} individual solid bars/connectors</span>
          </div>
        )}
        {weldSpec && (
          <div className="col-span-2">
            <span className="text-muted-foreground">Weld / Joint: </span>
            <span className="font-medium">{weldSpec}</span>
          </div>
        )}
      </div>

      {utilEntry && (
        <div className="border-t border-border/60 pt-1 text-[10px] text-muted-foreground">
          {utilEntry.codeClause && <span>{utilEntry.codeClause}</span>}
          {utilEntry.governingCombo && <span> · {utilEntry.governingCombo}</span>}
          {typeof utilEntry.M_knm === "number" && (
            <span>
              {" "}
              · M={utilEntry.M_knm} kN·m, V={utilEntry.V_kn ?? 0} kN
            </span>
          )}
        </div>
      )}
    </div>
  );
}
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
    <EngineeringFabricationSpecCard component={component} />
    <details><summary className="text-xs">Identity and source references</summary><ComponentIdentity component={component} document={editor.document} /></details>
  </div>;
}

