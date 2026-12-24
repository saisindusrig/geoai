"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NumberField } from "./NumberField";
import ComponentIdentity from "./ComponentIdentity";
import { BarShapeDiagramSvg } from "./rebar-shape-diagrams";
import { componentDisplayName } from "@/lib/component-presentation";
import { componentEditPatch } from "@/lib/component-edit";
import { evaluatedComponent, loadNativeGeometry, nativeKey } from "@/lib/native-catalog";
import { DIM_KEYS, getHardwareCatalogItem, syncUniversalComponentEdits } from "@/lib/hardware-catalog";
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

const FEATURE_DIMENSIONS = [
  ...DIM_KEYS, "thread_length_mm", "bend_radius_mm", "spacing_mm", "top_width_mm", "top_height_mm",
  "stem_thickness_mm", "start_depth_mm", "end_depth_mm", "flange_width_mm", "web_thickness_mm",
  "flange_thickness_mm", "root_radius_mm", "lip_mm", "wall_thickness_mm", "stiffener_spacing_mm",
  "opening_pitch_mm", "web_hole_dia_mm", "elbow_radius_mm", "duct_width_mm", "duct_height_mm", "nominal_dia_mm",
] as const;

function ComponentEditForm({component, editor}: {component: EditableModelComponent; editor: EditableModelEditor}) {
  const [draft, setDraft] = useState(() => structuredClone(component));
  const [previewing, setPreviewing] = useState(false);
  const [showEngineeringSpecs, setShowEngineeringSpecs] = useState(false);
  const [resetVersion,setResetVersion]=useState(0);
  const [formError,setFormError]=useState<string|null>(null);
  const [numericPending,setNumericPending]=useState<Set<string>>(()=>new Set());
  const numericPendingRef=useRef<Set<string>>(new Set());
  const [liveValues,setLiveValues]=useState<Record<string,number>>({});
  const liveValuesRef=useRef<Record<string,number>>({});
  const hasPendingNumbers=numericPending.size>0;
  const assistantProposal=useRef<ToolResult|null>(null);
  const applied=useRef(false);
  const effectiveDraft=useMemo(()=>{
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
  }, [draft, liveValues]);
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
  const updateUniversalField = (mutator: (u: NonNullable<EditableModelComponent["universal"]>) => void) => {
    setInspectorPending?.(true);
    applied.current = false;
    assistantProposal.current = null;
    setDraft((current) => {
      if (!current.universal) return current;
      const cloned = structuredClone(current);
      if (cloned.universal) {
        mutator(cloned.universal);
      }
      return syncUniversalComponentEdits(cloned);
    });
    setPreviewing(false);
    window.dispatchEvent(new CustomEvent("geoai:component-preview", { detail: null }));
  };
  const [check, setCheck] = useState<{ key: string; error?: string } | null>(null);
  const checkKey = nativeKey(effectiveDraft, "detailed");
  useEffect(() => {
    if (!checkKey) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void loadNativeGeometry([effectiveDraft]).then(() => {
        if (active) setCheck({ key: checkKey });
      }).catch(error => {
        if (active) setCheck({ key: checkKey, error: error instanceof Error ? error.message : "CAD validation failed" });
      });
    }, 180);
    return () => { active = false; window.clearTimeout(timer); };
  }, [checkKey, effectiveDraft]);
  const checking = !!checkKey && check?.key !== checkKey;
  const cadError = !checking && check?.error;
  const univ = evaluatedComponent(effectiveDraft, "detailed").universal;
  const hwCatalogItem = univ?.identity?.catalog_id ? getHardwareCatalogItem(univ.identity.catalog_id) : undefined;
  const updateTransform = (key: "position" | "rotation_deg" | "scale", value: [number,number,number]) => update({transform:{...draft.transform,[key]:value}});
  const box = draft.geometry.kind === "box" || draft.geometry.kind === "extrusion" ? draft.geometry : null;
  const clearPreview = () => {assistantProposal.current=null;setPreviewing(false);window.dispatchEvent(new CustomEvent("geoai:component-preview", {detail:null}));};
  return <div key={resetVersion} tabIndex={-1} className="space-y-4 p-3" aria-label="Component edit form" data-component-id={component.id}>
    <h3 className="text-sm font-semibold">Edit component</h3>{editor.selectedIds?.length > 1 && <p className="text-xs text-muted-foreground">Fields edit {componentDisplayName(component)} only. Viewport transform tools move the selected group.</p>}
    <p className="text-xs text-muted-foreground">Local position uses east, north and up in metres. Apply updates the draft. Save model creates a revision.</p>
    {disabled && <p role="status" className="text-xs text-amber-200">Editing unavailable while locked or reviewing a preview.</p>}
    {cad && <p className="text-xs text-muted-foreground">CAD source geometry is read-only. Position and rotation retain the existing authorization gates.</p>}
    <label className="block text-xs">Component name<Input aria-label="Component name" value={draft.name} disabled={disabled} onChange={e=>update({name:e.target.value})} /></label>
    {box && (!univ || univ.geometry?.profile === "generic_box") && <VectorEditor disabled={disabled || cad} positive label="Dimensions · metres" values={box.size} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={size=>update({geometry:{...box,size}})} />}
    <VectorEditor disabled={disabled} names={["East","North","Up"]} label="Position · metres" values={draft.transform.position} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("position",v)} />
    <VectorEditor disabled={disabled} label="Rotation · degrees" values={draft.transform.rotation_deg} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("rotation_deg",v)} />
    <details><summary className="text-xs">Scale and appearance</summary><div className="mt-3 space-y-3">
      <VectorEditor disabled={disabled || cad} positive label="Scale" values={draft.transform.scale} onPendingChange={numericPendingChanged} onLiveChange={liveValueChanged} onChange={v=>updateTransform("scale",v)} />
      <label className="block text-xs">Appearance name<Input aria-label="Appearance name" disabled={disabled || cad} value={draft.material.name} onChange={e=>update({material:{...draft.material,name:e.target.value}})} /></label>
      <label className="flex items-center gap-2 text-xs">Appearance color<input aria-label="Appearance color" disabled={disabled || cad} type="color" value={draft.material.color} onChange={e=>update({material:{...draft.material,color:e.target.value}})} /></label>
      <p className="text-xs text-muted-foreground">Illustrative finish only. These fields do not declare strength or solver properties.</p>
    </div></details>
    {univ && (
      <section className="space-y-2.5 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5 text-xs" aria-label="Universal hardware parameters">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold">Component geometry &amp; BIM</span>
          <span className="rounded bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary">
            {univ.geometry?.dimension_source === "custom" ? "Custom Modified" : "Standard Catalog"} · r{univ.identity?.revision ?? 1}
          </span>
        </div>
        <dl className="grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
          <div><dt className="text-[10px] text-muted-foreground">Catalog SKU</dt><dd className="font-mono text-[10px]">{univ.identity?.catalog_id ?? (component.metadata?.catalog_id as string | undefined) ?? "—"}</dd></div>
          <div><dt className="text-[10px] text-muted-foreground">IFC / LOD</dt><dd>{univ.bim?.ifc_entity ?? "—"} · LOD {univ.bim?.requested_lod ?? 350}</dd></div>
          <div><dt className="text-[10px] text-muted-foreground">Mass (Count {univ.quantities?.count ?? 1})</dt><dd className="tabular-nums font-medium">{(univ.quantities?.mass_kg ?? 0).toFixed(4)} kg</dd></div>
          <div><dt className="text-[10px] text-muted-foreground">Volume</dt><dd className="tabular-nums">{((univ.quantities?.volume_m3 ?? 0) * 1e6).toFixed(2)} cm³</dd></div>
        </dl>
        {checking ? <p role="status">Checking solid geometry. Quantities are estimates.</p>
          : cadError ? <p role="alert" className="text-destructive">{cadError}</p>
          : univ.cad && <div className="space-y-1 text-[11px] text-muted-foreground">
            <p>Native CAD · {univ.cad.method ?? "—"} · {(univ.cad.source ?? "").replaceAll("_", " ")}</p>
            <p>Surface area {univ.quantities?.surface_area_m2?.toPrecision(5) ?? "—"} m²</p>
            {(univ.cad.assumptions ?? []).map((note, i) => <p key={i}>{note}</p>)}
          </div>}
        {hwCatalogItem && (
          <label className="block space-y-1 text-[11px]">
            <span className="text-muted-foreground">Catalog Variant</span>
            <select
              aria-label="Universal variant selector"
              className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
              disabled={disabled}
              value={univ.identity.variant}
              onChange={(e) => {
                const chosen = hwCatalogItem.variants.find((v) => v.variant_id === e.target.value);
                if (!chosen) return;
                updateUniversalField((u) => {
                  u.identity.variant = chosen.variant_id;
                  u.identity.revision += 1;
                  u.geometry.dimension_source = "standard_catalog";
                  u.geometry.modified_from_variant = null;
                  for (const key of DIM_KEYS) u.geometry[key] = chosen[key] ?? null;
                  u.geometry.custom_note = null;
                  u.engineering.source_type = "standard_catalog";
                  u.engineering.evidence = hwCatalogItem.standards.join(", ");
                  u.engineering.engineering_status = "catalog_standard_unverified_project";
                  for (const key of ["yield_strength_mpa", "tensile_strength_mpa", "proof_load_kn", "shear_capacity_kn"] as const) {
                    u.engineering[key] = chosen[key] ?? null;
                  }
                  if (chosen.grade) u.material.grade = chosen.grade;
                });
              }}
            >
              {hwCatalogItem.variants.map((v) => (
                <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
              ))}
            </select>
          </label>
        )}
        <div className="grid grid-cols-2 gap-2">
          {univ.geometry.profile !== "generic_box" && FEATURE_DIMENSIONS.map(key => {
            const value = univ.geometry[key];
            if (value == null || (key === "length_mm" && (univ.geometry.centerline_m?.length || univ.geometry.opening_width_m))) return null;
            const name = key.replace(/_mm$/, "").replaceAll("_", " ");
            const caption = name.charAt(0).toUpperCase() + name.slice(1) + (key.endsWith("_mm") ? " (mm)" : "");
            return <NumberField key={key} label={"Hardware " + key.replaceAll("_", " ")} caption={caption}
              disabled={disabled} positive min={0} preservePrecision value={value}
              onPendingChange={pending => numericPendingChanged(key, pending)}
              onChange={v => updateUniversalField(u => {
                u.geometry[key] = v;
                if (!hwCatalogItem) u.geometry.dimension_source = "custom";
                if (key === "width_mm" && u.geometry.opening_width_m != null) {
                  u.geometry.opening_width_m = v / 1000;
                  u.geometry.length_mm = v;
                }
                if (key === "height_mm" && u.geometry.opening_height_m != null) u.geometry.opening_height_m = v / 1000;
              })} />;
          })}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-[11px]">
            Material Grade
            <Input aria-label="Hardware material grade" disabled={disabled} value={univ.material.grade} onChange={(e) => updateUniversalField((u) => { u.material.grade = e.target.value; })} />
          </label>
          <label className="text-[11px]">
            Requested LOD
            <select
              aria-label="Requested LOD"
              className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
              disabled={disabled}
              value={univ.bim.requested_lod}
              onChange={(e) => updateUniversalField((u) => { u.bim.requested_lod = Number(e.target.value); })}
            >
              {[100, 200, 300, 350, 400, 500].map((lod) => (
                <option key={lod} value={lod}>LOD {lod}</option>
              ))}
            </select>
          </label>
        </div>
        {(univ.geometry.bar_mark || univ.geometry.shape_code || univ.material.family === "rebar" || univ.connections.host_component_id) && (
          <div className="space-y-2 rounded border border-border/70 bg-black/20 p-2 text-[11px]">
            <div className="flex items-start justify-between gap-2">
              <div className="grid flex-1 grid-cols-2 gap-1.5">
                {univ.geometry.bar_mark && (
                  <div><span className="text-[10px] text-muted-foreground">Bar Mark / Shape:</span> <span className="font-mono font-medium">{univ.geometry.bar_mark} ({univ.geometry.shape_code ?? "00"})</span></div>
                )}
                <div><span className="text-[10px] text-muted-foreground">Cut Length:</span> <span className="tabular-nums font-medium">{univ.quantities.length_m.toFixed(3)} m</span></div>
                {univ.geometry.cover_m != null && (
                  <div><span className="text-[10px] text-muted-foreground">Clear Cover:</span> <span className="tabular-nums font-medium">{Math.round(univ.geometry.cover_m * 1000)} mm ({univ.geometry.cover_reference_surface === "outer_bar_surface" ? "bar" : "outer link"})</span></div>
                )}
                {univ.geometry.code_profile_id && (
                  <div><span className="text-[10px] text-muted-foreground">Code Profile:</span> <span className="font-mono text-[10px]">{univ.geometry.code_profile_id}</span></div>
                )}
                {univ.geometry.mandrel_factor != null && (
                  <div><span className="text-[10px] text-muted-foreground">Mandrel / R:</span> <span className="tabular-nums">{univ.geometry.mandrel_factor}d / {univ.geometry.bend_radius_mm ?? "-"} mm</span></div>
                )}
                {univ.geometry.zone_tag && (
                  <div><span className="text-[10px] text-muted-foreground">Zone:</span> <span className="font-mono text-[10px]">{univ.geometry.zone_tag}</span></div>
                )}
                {(univ.geometry.development_length_mm != null || univ.geometry.lap_length_mm != null) && (
                  <div className="col-span-2"><span className="text-[10px] text-muted-foreground">Ld / Lap:</span> <span className="tabular-nums">{univ.geometry.development_length_mm ?? "-"} / {univ.geometry.lap_length_mm ?? "-"} mm</span></div>
                )}
                {(univ.geometry.fabrication_tolerance_mm != null || univ.geometry.placement_tolerance_mm != null) && (
                  <div className="col-span-2"><span className="text-[10px] text-muted-foreground">Tolerances (Fab / Place):</span> <span className="tabular-nums">±{univ.geometry.fabrication_tolerance_mm ?? 25} / ±{univ.geometry.placement_tolerance_mm ?? 10} mm</span></div>
                )}
              </div>
              <BarShapeDiagramSvg
                shapeCode={univ.geometry.shape_code ?? "00"}
                scheduleDimsMm={(univ.geometry.schedule_dimensions_mm as Record<string, number>) ?? { A: Math.round(univ.quantities.length_m * 1000) }}
                diameterMm={univ.geometry.diameter_mm ?? 16}
                mandrelDiaMm={univ.geometry.mandrel_factor ? univ.geometry.mandrel_factor * (univ.geometry.diameter_mm ?? 16) : undefined}
                hookAngleDeg={univ.geometry.hook_angle_deg}
                className="h-11 w-24 shrink-0"
              />
            </div>
            <label className="flex items-center gap-1.5 text-[11px]">
              <input
                type="checkbox"
                aria-label="Approve manual override"
                disabled={disabled}
                checked={Boolean(univ.geometry.override_approved || univ.engineering.override_approved)}
                onChange={(e) => {
                  const checked = e.target.checked;
                  updateUniversalField((u) => {
                    u.geometry.override_approved = checked;
                    u.engineering.override_approved = checked;
                    u.engineering.engineering_status = checked ? "override_approved" : "custom_dimension_unverified";
                  });
                }}
              />
              Approve manual override (preserve on host resize)
            </label>
            {univ.engineering.engineering_status === "host_edit_conflict" && (
              <p role="alert" className="rounded bg-destructive/15 px-2 py-1 text-[10px] text-destructive">
                Host Edit Conflict: {univ.engineering.conflict_reason ?? "Reinforcement violates updated host concrete geometry."}
              </p>
            )}
          </div>
        )}
        {(univ.geometry.crs || univ.geometry.embedment_m != null || univ.geometry.cut_volume_m3 != null || (univ.engineering.missing_evidence?.length ?? 0) > 0) && (
          <div className="space-y-2 rounded border border-border/70 bg-black/20 p-2 text-[11px]">
            <div className="grid grid-cols-2 gap-2">
              {univ.geometry.crs && (
                <div><span className="text-[10px] text-muted-foreground">CRS / Datum:</span> <span className="font-mono font-medium">{univ.geometry.crs} ({univ.geometry.vertical_datum ?? "MSL"})</span></div>
              )}
              {univ.geometry.embedment_m != null && (
                <div><span className="text-[10px] text-muted-foreground">Embedment:</span> <span className="tabular-nums font-medium">{univ.geometry.embedment_m.toFixed(2)} m</span></div>
              )}
              {univ.geometry.cut_volume_m3 != null && (
                <div><span className="text-[10px] text-muted-foreground">Cut Volume:</span> <span className="tabular-nums font-medium">{univ.geometry.cut_volume_m3.toFixed(2)} m³</span></div>
              )}
              {univ.geometry.fill_volume_m3 != null && (
                <div><span className="text-[10px] text-muted-foreground">Fill Volume:</span> <span className="tabular-nums font-medium">{univ.geometry.fill_volume_m3.toFixed(2)} m³</span></div>
              )}
            </div>
            {(univ.engineering.missing_evidence?.length ?? 0) > 0 && (
              <div role="status" className="rounded bg-amber-500/15 px-2 py-1 text-[10px] text-amber-300">
                <strong>Preliminary (Unvalidated):</strong> {univ.engineering.missing_evidence!.join(" · ")}
              </div>
            )}
          </div>
        )}
        {(univ.geometry.section_shape || univ.geometry.analytical_node_i != null || univ.bim.properties.CodeUtilizationRatio != null) && (
          <div className="space-y-1.5 rounded border border-border/70 bg-black/20 p-2 text-[11px]">
            <div className="grid grid-cols-2 gap-1.5">
              {univ.geometry.section_shape && (
                <div><span className="text-[10px] text-muted-foreground">Section:</span> <span className="font-mono font-medium">{univ.geometry.section_shape}</span></div>
              )}
              {univ.geometry.analytical_node_i != null && (
                <div><span className="text-[10px] text-muted-foreground">Nodes:</span> <span className="font-mono font-medium">{univ.geometry.analytical_node_i} → {univ.geometry.analytical_node_j ?? "?"}</span></div>
              )}
              {univ.geometry.support_restraint && univ.geometry.support_restraint !== "none" && (
                <div><span className="text-[10px] text-muted-foreground">Support:</span> <span className="font-medium capitalize">{univ.geometry.support_restraint}</span></div>
              )}
              {(univ.geometry.end_release_i || univ.geometry.end_release_j) && (
                <div><span className="text-[10px] text-muted-foreground">Releases:</span> <span className="font-medium">{univ.geometry.end_release_i ?? "fixed"} / {univ.geometry.end_release_j ?? "fixed"}</span></div>
              )}
              {univ.bim.properties.AnalyticalMaxMomentKNm != null && (
                <div><span className="text-[10px] text-muted-foreground">Max Moment:</span> <span className="tabular-nums font-medium">{String(univ.bim.properties.AnalyticalMaxMomentKNm)} kN·m</span></div>
              )}
              {univ.bim.properties.CodeUtilizationRatio != null && (
                <div><span className="text-[10px] text-muted-foreground">Code Util:</span> <span className="tabular-nums font-semibold">{(Number(univ.bim.properties.CodeUtilizationRatio) * 100).toFixed(1)}%</span></div>
              )}
            </div>
          </div>
        )}
        {(univ.geometry.room_name || univ.geometry.net_area_m2 != null || univ.geometry.pit_depth_m != null) && (
          <div className="space-y-1.5 rounded border border-border/70 bg-black/20 p-2 text-[11px]">
            <div className="grid grid-cols-2 gap-1.5">
              {univ.geometry.floor_index != null && (
                <div><span className="text-[10px] text-muted-foreground">Floor Level:</span> <span className="font-medium">L{univ.geometry.floor_index + 1}</span></div>
              )}
              {univ.geometry.room_name && (
                <div><span className="text-[10px] text-muted-foreground">Room / Zone:</span> <span className="font-medium">{univ.geometry.room_name}</span></div>
              )}
              {univ.geometry.net_area_m2 != null && (
                <div><span className="text-[10px] text-muted-foreground">Net Area:</span> <span className="tabular-nums font-medium">{univ.geometry.net_area_m2.toFixed(2)} m²</span></div>
              )}
              {univ.geometry.headroom_m != null && (
                <div><span className="text-[10px] text-muted-foreground">Lift Clearances:</span> <span className="tabular-nums font-medium">Pit {univ.geometry.pit_depth_m ?? 0}m / Head {univ.geometry.headroom_m}m</span></div>
              )}
            </div>
          </div>
        )}
        {(univ.geometry.system_id || univ.geometry.service_discipline || univ.geometry.maintenance_clearance_m) && (
          <div className="space-y-1.5 rounded border border-border/70 bg-black/20 p-2 text-[11px]">
            <div className="grid grid-cols-2 gap-1.5">
              {univ.geometry.system_id && (
                <div><span className="text-[10px] text-muted-foreground">System ID:</span> <span className="font-mono font-medium">{univ.geometry.system_id}</span></div>
              )}
              {univ.geometry.service_discipline && (
                <div><span className="text-[10px] text-muted-foreground">Service:</span> <span className="font-medium">{univ.geometry.service_discipline}</span></div>
              )}
              {univ.geometry.flow_rate != null && (
                <div><span className="text-[10px] text-muted-foreground">Flow Capacity:</span> <span className="tabular-nums font-medium">{univ.geometry.flow_rate} {univ.geometry.flow_rate_unit ?? "L/s"}</span></div>
              )}
              {univ.geometry.voltage_v != null && (
                <div><span className="text-[10px] text-muted-foreground">Rating:</span> <span className="tabular-nums font-medium">{univ.geometry.voltage_v}V / {univ.geometry.current_a ?? 0}A</span></div>
              )}
              {univ.geometry.route_slope_pct != null && (
                <div><span className="text-[10px] text-muted-foreground">Slope:</span> <span className="tabular-nums font-medium">{univ.geometry.route_slope_pct}%</span></div>
              )}
              {univ.geometry.maintenance_clearance_m && (
                <div><span className="text-[10px] text-muted-foreground">Clearance Envelope:</span> <span className="tabular-nums font-medium">{univ.geometry.maintenance_clearance_m.join("×")} m</span></div>
              )}
            </div>
          </div>
        )}
        <div className="flex flex-wrap gap-1.5 pt-1">
          <Button
            size="sm"
            variant="secondary"
            className="h-7 text-xs"
            onClick={() => window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: component.id }))}
          >
            Zoom to Connection
          </Button>
          {univ.construction.assembly_id && !component.metadata?.detailing_spec && !component.metadata?.geotech_spec && (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 text-xs"
              disabled={disabled}
              onClick={() => editor.regenerateHardwareAssembly(univ.construction.assembly_id ?? undefined)}
            >
              Regenerate Assembly
            </Button>
          )}
          {(component.metadata?.detailing_spec || univ.connections.host_component_id) && (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 text-xs"
              disabled={disabled}
              onClick={() => { void editor.syncDetailingHost(component.metadata?.detailing_spec ? component.id : (univ.connections.host_component_id ?? undefined)); }}
            >
              Sync Reinforcement to Host
            </Button>
          )}
          {univ.geometry.terrain_anchored && (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 text-xs"
              disabled={disabled}
              onClick={() => { void editor.recalculateTerrainFoundations(); }}
            >
              Recalculate to Terrain
            </Button>
          )}
          {(univ.geometry.centerline_m?.length ?? 0) >= 2 && univ.geometry.profile.startsWith("mep_") && (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 text-xs"
              disabled={disabled}
              onClick={() => { void editor.rerouteMepSegment(component.id, { dzOffsetM: -0.25 }); }}
            >
              Reroute -0.25m Z
            </Button>
          )}
        </div>
      </section>
    )}
    {formError && <p role="alert" className="text-xs text-destructive">{formError}</p>}
    <p role="status" className="text-xs">{previewing ? "Edit preview · not applied" : hasPendingNumbers ? "Unconfirmed numeric fields · not applied" : changed ? "Pending changes · not applied" : "No pending changes"}</p>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="secondary" disabled={disabled || !changed} onClick={event=>{if(!fieldsValid(event.currentTarget))return;setDraft(effectiveDraft);liveValuesRef.current={};setLiveValues({});numericPendingRef.current=new Set();setNumericPending(numericPendingRef.current);window.dispatchEvent(new CustomEvent("geoai:component-preview",{detail:effectiveDraft}));setPreviewing(true);}}>Preview</Button>
      <Button size="sm" disabled={disabled || !changed || checking || !!cadError} onClick={event=>{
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
    <div className="space-y-2 border-t border-border pt-2">
      <button
        type="button"
        aria-expanded={showEngineeringSpecs}
        onClick={() => setShowEngineeringSpecs((v) => !v)}
        className="flex w-full cursor-pointer items-center justify-between rounded-md border border-border bg-secondary px-2.5 py-1.5 text-left text-xs font-medium text-foreground transition hover:bg-surface-hover"
      >
        <span>Engineering Specs</span>
        <span className="text-[11px] text-muted-foreground">
          {showEngineeringSpecs ? "Hide" : "Show"}
        </span>
      </button>
      {showEngineeringSpecs && <EngineeringFabricationSpecCard component={component} />}
    </div>
    <details><summary className="text-xs">Identity and source references</summary><ComponentIdentity component={component} document={editor.document} /></details>
  </div>;
}

