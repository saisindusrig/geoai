"use client";
import {useWorkspaceAssistant} from "@/hooks/useWorkspaceAssistant";
import WorkspaceControlHint from "@/components/workspace/WorkspaceControlHint";
import BimCoordinationPanel from "@/components/workspace/BimCoordinationPanel";
import EngineeringDossierDrawer from "@/components/workspace/EngineeringDossierDrawer";
import EditorSaveStatus from "./EditorSaveStatus";
import AiEditReview from "./AiEditReview";
import {useAssistantPositionPreview} from "@/hooks/useAssistantPositionPreview";
import { PropertiesPanel } from "./PropertiesPanel";
export { PropertiesPanel } from "./PropertiesPanel";
export { NumberField } from "./NumberField";
import { DownloadButton } from "@/components/ui/download-button";
import RCFlexurePanel from "./RCFlexurePanel";
import FoundationSystemPanel from "./FoundationSystemPanel";
import SecondaryAnalysisTools from "./SecondaryAnalysisTools";
import StructuralVisualPanel from "./StructuralVisualPanel";
import SpatialVisualPanel from "./SpatialVisualPanel";
import CoupledFloorPanel from "./CoupledFloorPanel";
import GuidedAnalysisWorkflow from "./GuidedAnalysisWorkflow";
import FootingFlexurePanel from "./FootingFlexurePanel";
import RectangularBearingPanel from "./RectangularBearingPanel";
import AnalysisOverview from "./AnalysisOverview";
import BearingCapacityPanel from "@/components/model-editor/BearingCapacityPanel";
import SoilProfilePanel from "@/components/model-editor/SoilProfilePanel";
import SoilContactPanel from "@/components/model-editor/SoilContactPanel";
import FootingTransportPanel from "@/components/model-editor/FootingTransportPanel";
import CadSoilPanel from "@/components/model-editor/CadSoilPanel";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Activity, Bot, ClipboardList, Download, History,
  Layers3, MousePointer2, Move3D, Package, Redo2, RotateCw, Save,
  Scale3D, Sliders, Sparkles, Undo2, X, ShieldCheck, TriangleAlert,
} from "lucide-react";
import StudioInspectorDeck from "@/components/workspace/StudioInspectorDeck";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import SceneLayersPanel from "@/components/model-editor/SceneLayersPanel";
import PlatformAttachmentsPanel from "@/components/model-editor/PlatformAttachmentsPanel";
import OpenSeesBenchmarkPanel from "@/components/model-editor/OpenSeesBenchmarkPanel";
import PhysicalColumnAnalysisPanel from "@/components/model-editor/PhysicalColumnAnalysisPanel";
import CadFrameAuditPanel from '@/components/model-editor/CadFrameAuditPanel';
import DrawingCadPanel from '@/components/model-editor/DrawingCadPanel';
import EngineeringStudyPanel from "@/components/model-editor/EngineeringStudyPanel";
import ConnectionInputsPanel from "@/components/model-editor/ConnectionInputsPanel";
import AnchorContact3DPanel from "@/components/model-editor/AnchorContact3DPanel";
import AnchorContactPanel from "@/components/model-editor/AnchorContactPanel";
import FoundationInterfacePanel from "@/components/model-editor/FoundationInterfacePanel";
import SlabTransferPanel from "@/components/model-editor/SlabTransferPanel";
import PhysicalFramePanel from "@/components/model-editor/PhysicalFramePanel";
import ElasticFramePanel from "@/components/model-editor/ElasticFramePanel";
import { componentDisplayName, componentRole } from "@/lib/component-presentation";
import { displayMaterial } from "@/lib/display-material";
import { attachmentOf } from "@/lib/platform-attachments";
import PlatformParametersPanel from "@/components/model-editor/PlatformParametersPanel";
import ComponentIdentity from "@/components/model-editor/ComponentIdentity";
import ExperimentalCadReview from "@/components/model-editor/ExperimentalCadReview";
import PersistentAssistant from "@/components/workspace/PersistentAssistant";
import { publishAssistantContext } from "@/lib/site-assistant";
import EmptyProjectStarter from "@/components/workspace/EmptyProjectStarter";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";

import RevisionsPanel from "./RevisionsPanel";
import ComponentBrowserPanel from "./ComponentBrowserPanel";
import EditorEmptyState from "./EditorEmptyState";
import { toast, toastPromise } from "@/lib/toast";
import { cn, formatCurrency, formatQty } from "@/lib/utils";

const TABS = [
  { id: "studio", label: "Studio", title: "Studio Solver & Codes", hint: "Configure jurisdiction and run studio deterministic solvers", icon: Sliders },
  { id: "layers", label: "Layers", title: "Layers", hint: "Browse and show model components", icon: Layers3 },
  { id: "catalog", label: "Catalog", title: "Component & Hardware Catalog", hint: "Browse, search and insert hardware & assemblies", icon: Package },
  { id: "properties", label: "Inspect", title: "Component properties", hint: "Inspect and edit the selected component", icon: MousePointer2 },
  { id: "revisions", label: "History", title: "Revision history", hint: "Compare or restore saved versions", icon: History },
  { id: "analysis", label: "Analysis", title: "Engineering analysis", hint: "Set up checks and view saved results", icon: Activity },
  { id: "layout", label: "Review", title: "Geometry review", hint: "Check geometry and exchange analysis files", icon: ShieldCheck },
  { id: "copilot", label: "Proposals", title: "Design proposals", hint: "Create or review a proposed model change", icon: ClipboardList },
];

function CopilotPanel({ editor }: { editor: EditableModelEditor }) {
  const [prompt, setPrompt] = useState("");
  const [working, setWorking] = useState(false);
  const run = async () => {
    if (!prompt.trim()) return;
    setWorking(true);
    try { await editor.previewAiEdit(prompt); } catch (error) { toast("AI edit preview failed", { variant: "error", description: String(error) }); } finally { setWorking(false); }
  };
  return <div className="flex h-full flex-col"><div className="flex-1 space-y-3 overflow-y-auto p-3"><div className="rounded-none border border-primary/25 bg-primary/5 p-3"><div className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-primary" /><p className="text-xs font-semibold">Engineering Assistant</p></div><p className="mt-2 text-[11px] leading-relaxed text-muted-foreground">Review project evidence and checks, or prepare a semantic design proposal. Only Apply changes geometry.</p><div className="mt-3 flex flex-wrap gap-2"><button className="text-[10px] text-primary" onClick={()=>{void editor.validateDraft().catch(error=>toast("Checks failed",{variant:"error",description:String(error)}));}}>Check maximum supplied grade</button><button className="text-[10px] text-primary" onClick={()=>window.dispatchEvent(new CustomEvent("geoai:open-dock",{detail:"PROFILE"}))}>Create terrain profile</button><button className="text-[10px] text-primary" onClick={()=>window.dispatchEvent(new CustomEvent("geoai:open-dock",{detail:"VALIDATION"}))}>Check bridge clearances</button><button className="text-[10px] text-primary" onClick={()=>window.dispatchEvent(new CustomEvent("geoai:open-site-data"))}>Inspect survey readiness</button><button className="text-[10px] text-primary" onClick={()=>setPrompt("Reduce pier count while keeping span below 45 m")}>Reduce pier count</button></div>{editor.layoutValidation?.violations.map((issue,index)=><p key={index} className="mt-2 text-[10px] text-amber-200">{issue.message} · {issue.action}</p>)}</div>{editor.impact && <div className="grid grid-cols-2 gap-2"><div className="rounded-sm border border-border p-2"><p className="text-[9px] uppercase text-muted-foreground">Estimated cost</p><p className="mt-1 font-data text-xs">{formatCurrency(editor.impact.total_cost_estimate, editor.impact.currency)}</p></div><div className="rounded-sm border border-border p-2"><p className="text-[9px] uppercase text-muted-foreground">Concrete</p><p className="mt-1 font-data text-xs">{formatQty(editor.impact.quantities.concrete_m3, "m³")}</p></div></div>}</div><div className="border-t border-border p-3"><textarea className="min-h-20 w-full resize-none rounded-none border border-border bg-background p-3 text-xs outline-none focus:border-primary" value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Describe an engineering edit to review…" /><Button className="mt-2 w-full" size="sm" onClick={run} disabled={working || !editor.baseRevision || editor.dirty}><Bot className="h-3.5 w-3.5" />{working ? "Preparing preview…" : "Prepare proposal"}</Button></div></div>;
}

function LayoutIntelligencePanel({ editor }: { editor: EditableModelEditor }) {
  const [reviewed,setReviewed]=useState<string[]>([]);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadIntelligence = editor.loadLayoutIntelligence;
  useEffect(() => {
    let cancelled = false;
    void loadIntelligence().catch((reason) => { if (!cancelled) setError(String(reason)); });
    return () => { cancelled = true; };
  }, [loadIntelligence]);
  const validation = editor.layoutValidation;
  const approve = async () => {
    setWorking(true);
    try { await editor.approveLayout(); toast("Geometry review recorded", { variant: "success" }); }
    catch (error) { toast("Approval blocked", { variant: "error", description: String(error) }); }
    finally { setWorking(false); }
  };
  const checkDraft = async () => {
    setWorking(true);
    setError(null);
    try { await editor.validateDraft(); }
    catch (reason) { setError(String(reason)); }
    finally { setWorking(false); }
  };
  if (!editor.document) return <div className="p-4 text-xs text-muted-foreground">Generate or open a layout to configure project rules.</div>;
  return <div className="space-y-3 p-3">
    {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
    <section className="space-y-2.5" aria-label="Check draft geometry">
      <h3 className="text-sm font-semibold">Check draft geometry</h3>
      <p className="text-xs text-muted-foreground">Check component sizes, support spacing and recorded slopes. Use Analysis for loads, stresses, and other engineering checks.</p>
      <Button size="sm" disabled={working} onClick={checkDraft}>{working ? "Checking…" : "Check current draft"}</Button>
    </section>
    <details className="workspace-inspector-disclosure" aria-label="Project rule values">
      <summary>Rule limits</summary>
      <div className="space-y-2 pb-3">
      {([
        ["min_member_spacing_m", "Support spacing · m", 1],
        ["max_slope_percent", "Maximum supplied slope · %", 12],
        ["max_dimension_m", "Maximum component dimension · m", 500],
      ] as const).map(([key, label, fallback]) => <label key={key} className="block text-[10px] text-muted-foreground">{label}
        <Input type="number" min={0} step={0.1} className="mt-1 h-8" value={editor.document?.structural_layout?.rule_preset?.[key] ?? fallback} onChange={(event) => editor.updateRulePreset(key, event.target.valueAsNumber)} />
      </label>)}
        <p className="text-xs text-muted-foreground">Changing limits updates the draft. Save the model to record them in a revision.</p>
      </div>
    </details>
    <section className={cn("rounded-lg border p-2.5", validation?.passed ? "border-success/40 bg-success/5" : validation ? "border-warning/40 bg-warning/5" : "border-border bg-muted/40")}>
      <div className="flex items-center gap-2"><ShieldCheck className="size-4 text-primary" /><p className="text-xs font-semibold">Geometry check results</p></div>
      <p role="status" className="mt-1 text-xs text-muted-foreground">{validation ? (validation.passed ? "Spacing, recorded slopes and dimensions meet the current limits." : `${validation.violations.length} blocking issue${validation.violations.length === 1 ? "" : "s"} found.`) : "Run a check to see results."}</p>
      {validation?.violations.map((item) => {const key=`${JSON.stringify(editor.document)}:${item.rule}:${item.component_id}`;return <div key={key} className="mt-2 flex gap-2 text-[10px] text-warning"><TriangleAlert className="mt-0.5 size-3.5 shrink-0" /><span><strong>WARNING · {item.message}</strong><br />{item.action}<span className="mt-1 flex gap-3"><button onClick={()=>{editor.select(item.component_id ?? null);window.dispatchEvent(new CustomEvent("geoai:locate-component",{detail:item.component_id}));}}>Locate</button><button onClick={()=>{editor.select(item.component_id ?? null);window.dispatchEvent(new CustomEvent("geoai:inspect-component"));}}>Inspect</button><button onClick={()=>setReviewed(previous=>[...previous,key])} disabled={reviewed.includes(key)}>{reviewed.includes(key)?"Reviewed in session":"Mark reviewed"}</button></span></span></div>;})}
      <Button className="mt-3 w-full" size="sm" onClick={approve} disabled={working || !editor.baseRevision || editor.dirty || !validation?.passed}><ShieldCheck className="size-3.5" />Record geometry review</Button>
      {validation?.passed && editor.dirty && <p className="mt-2 text-xs text-muted-foreground">Save the checked draft before recording the review.</p>}
    </section>
    <section className="space-y-2 border-t border-border pt-3">
      <h3 className="text-sm font-semibold">Export for external analysis</h3>
      {editor.alternatives.map((option) => <div key={option.id} className="mt-2 rounded-md border border-border bg-muted/40 p-2">
        <p className="text-xs font-medium">{option.name}</p>
        <p className="mt-1 text-[10px] text-muted-foreground">{editor.impact && option.estimated_cost != null ? `Estimated cost: ${formatCurrency(option.estimated_cost, editor.impact.currency)}` : "Cost not evaluated for this concept."}</p>
        <p className="mt-1 text-[10px] text-muted-foreground">Constructability and alternative ranking have not been evaluated.</p>
      </div>)}
      <Button className="mt-3 w-full" size="sm" variant="secondary" disabled={!editor.baseRevision || editor.dirty} onClick={() => {
        void editor.exportAnalysisPackage().catch((error) => toast("Analysis export blocked", { variant: "error", description: String(error) }));
      }}><Download className="size-3.5" />Export analysis package</Button>
      <p className="mt-2 text-[10px] text-muted-foreground">Recording a geometry review documents these checks. Engineering approval requires separate verification.</p>
    </section>
    <section className="space-y-2 border-t border-border pt-3" aria-label="External analysis review">
      <h3 className="text-sm font-semibold">Import external findings</h3>
      <label className="block text-[10px] text-muted-foreground">Import analysis result JSON
        <input className="mt-2 block w-full text-xs" type="file" accept=".json,application/json" disabled={!editor.baseRevision || editor.dirty || working} onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          setWorking(true);
          setError(null);
          void editor.importAnalysisResults(file).catch((reason) => setError(String(reason))).finally(() => setWorking(false));
        }} />
      </label>
      <p className="text-[10px] text-muted-foreground">Results must identify this revision and its exported document hash. Imported findings are read-only.</p>
      {editor.analysisResults.map((result) => <article key={result.id} className="space-y-2 border-t border-border pt-2">
        <p className="text-xs font-semibold">{result.solver}</p><p className="text-[11px]">{result.summary}</p>
        {result.findings.map((finding, index) => <button key={index} type="button" className="block w-full text-left text-[11px] hover:text-primary" onClick={() => editor.select(finding.component_id)}>
          {finding.status.toUpperCase()} · {finding.message}
        </button>)}
      </article>)}
    </section>
  </div>;
}

function ObjectSummary({ editor }: { editor: EditableModelEditor }) {
  const component = editor.selected;
  if (!component) return null;

  const { geometry, transform, metadata } = component;
  const declaration = (metadata?.drawing_cad as { input?: { material_name?: string; material_source?: string } } | undefined)?.input;
  const dimensions = geometry.kind === "box" || geometry.kind === "extrusion"
    ? geometry.size.map((value, index) => (value * transform.scale[index]).toFixed(3)).join(" × ") + " m"
    : geometry.kind === "cylinder" || geometry.kind === "sweep" ? `Radius ${geometry.radius_m} m` : "See the source drawing";
  const source = metadata?.drawing_cad
    ? `Reviewed CAD entity ${(metadata.drawing_cad as { source_entity_id?: string }).source_entity_id ?? "with no recorded ID"}`
    : metadata?.parametric_attachment ? "Generated attachment from an assembly"
      : metadata?.sourceObjectId ? `Generated source: ${String(metadata.sourceObjectId)}` : "Saved geometry with no recorded source evidence";
  const visibilityLocked = Boolean(editor.comparison || editor.platformPreview);
  const attachment = attachmentOf(component);
  const edit = (event: React.MouseEvent<HTMLButtonElement>) => {
    const panel = event.currentTarget.closest('[role="tabpanel"]');
    const assembly = panel?.querySelector<HTMLDetailsElement>("[data-assembly-tools]");
    const target = attachment ? assembly?.querySelector("summary") : panel?.querySelector<HTMLElement>('[aria-label="Component edit form"]');
    if (attachment && assembly) assembly.open = true;
    target?.scrollIntoView({ block: "start" });
    target?.focus({ preventScroll: true });
  };

  return <section aria-label="Object summary" className="space-y-3 border-b border-border px-3 py-4">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <h3 className="break-words text-base font-semibold">{componentDisplayName(component)}</h3>
        <p className="text-xs capitalize text-muted-foreground">{componentRole(component)} · {component.locked ? "Locked" : "Editable"}{editor.selectedIds.length > 1 && ` · ${editor.selectedIds.length} selected`}</p>
      </div>
      <span className="rounded-md bg-muted px-2 py-1 text-[11px] font-medium text-foreground-secondary">
        {editor.dirty ? "Unsaved draft" : editor.baseRevision ? `Saved v${editor.baseRevision.revision_number}` : "Unsaved model"}
      </span>
    </div>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" disabled={component.locked || visibilityLocked || !!editor.aiPreview} onClick={edit}>{attachment ? "Edit assembly" : "Edit component"}</Button>
      <Button size="sm" variant="secondary" onClick={() => window.dispatchEvent(new Event("geoai:fit-selection"))}>Fit selection</Button>
    </div>
    <dl className="space-y-1.5 rounded-lg bg-muted/50 px-2.5 py-2 text-xs">
      <div className="flex flex-wrap justify-between gap-x-2"><dt className="text-muted-foreground">Dimensions</dt><dd className="tabular-nums">{dimensions}</dd></div>
      <div className="flex flex-wrap justify-between gap-x-2"><dt className="text-muted-foreground">Position (E / N / Up)</dt><dd className="tabular-nums">{transform.position.map(value => value.toFixed(3)).join(" / ")} m</dd></div>
      <div className="flex flex-wrap justify-between gap-x-2"><dt className="text-muted-foreground">Rotation (X / Y / Z)</dt><dd className="tabular-nums">{transform.rotation_deg.map(value => `${value.toFixed(1)}°`).join(" / ")}</dd></div>
    </dl>
    <details className="workspace-inspector-disclosure">
      <summary>Visibility and analysis</summary>
      <div className="flex flex-wrap gap-2 py-2">
        {([["Isolate", "isolate"], ["Hide", "hide"], ["Restore visibility", "restore"]] as const).map(([label, action]) =>
          <Button key={action} size="sm" variant="secondary" disabled={visibilityLocked} onClick={() => window.dispatchEvent(new CustomEvent("geoai:layer-action", { detail: action }))}>{label}</Button>
        )}
        <Button size="sm" variant="secondary" onClick={() => window.dispatchEvent(new Event("geoai:show-analysis"))}>Open analysis</Button>
      </div>
    </details>
    <details className="workspace-inspector-disclosure">
      <summary>Source and material evidence</summary>
      <dl className="space-y-2 py-2 text-xs">
        <div><dt className="text-muted-foreground">Geometry source</dt><dd>{source}</dd></div>
        <div><dt className="text-muted-foreground">Component ID</dt><dd className="break-all">{component.id}</dd></div>
        <div><dt className="text-muted-foreground">Visual finish</dt><dd>{displayMaterial(component).finish}</dd></div>
        <div><dt className="text-muted-foreground">Declared engineering material</dt><dd>{declaration?.material_name || "No engineering material declared. Open Analysis to review inputs."}</dd></div>
        {declaration?.material_source && <div><dt className="text-muted-foreground">Material declaration source</dt><dd>{declaration.material_source}</dd></div>}
      </dl>
      <p className="pb-2 text-xs text-muted-foreground">Engineering properties are unverified. The visual finish is illustrative.</p>
      {!!metadata?.references && <details>
        <summary>Connections and references</summary>
        <p className="my-2 text-xs text-muted-foreground">These links describe the assembly. Connection capacity requires engineering verification.</p>
        <ComponentIdentity component={component} document={editor.document} />
      </details>}
    </details>
  </section>;
}

export function ProfessionalModelPanel({ editor, projectId, scenarioId, siteGeometry, showStarter = true, separateAssistant = false, onInspectorOpenChange }: { editor: EditableModelEditor; projectId?: number; scenarioId?: number | null; siteGeometry?: import("@/lib/types").GeoJSONGeometry | null; showStarter?: boolean; separateAssistant?: boolean; onInspectorOpenChange?: (open: boolean) => void }) {
  const [tab, setTabState] = useState<string | null>(separateAssistant ? null : "layers");
  const openInspectorTab = useCallback((next: string) => {
    if (separateAssistant) window.dispatchEvent(new Event("geoai:show-inspector-panel"));
    setTabState(next);
  }, [separateAssistant]);
  const [componentPreviewActive, setComponentPreviewActive] = useState(false);
  useWorkspaceAssistant(editor,projectId,componentPreviewActive);
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("geoai:inspector-view", { detail: separateAssistant ? tab : tab ?? "layers" }));
  }, [tab, separateAssistant]);
  useEffect(() => {
    const close = () => { if (separateAssistant) setTabState(null); };
    window.addEventListener("geoai:presentation", close);
    return () => window.removeEventListener("geoai:presentation", close);
  }, [separateAssistant]);
  useEffect(() => {
    const track = (event: Event) => setComponentPreviewActive(!!(event as CustomEvent).detail);
    window.addEventListener("geoai:component-preview", track);
    return () => { window.removeEventListener("geoai:component-preview", track); publishAssistantContext({ project_id: null, revision_id: null, selected_ids: [], dirty: false }); };
  }, []);
  const pendingNavigation=useRef<string|{action:string;projectId:number;revisionId:number;recordId:number;path:string}|null>(null);
  useEffect(() => {
    publishAssistantContext({ project_id: projectId ?? null, revision_id: editor.baseRevision?.id ?? null, selected_ids: editor.selectedIds, dirty: editor.dirty || editor.inspectorPending || componentPreviewActive || !!editor.aiPreview || !!editor.platformPreview || !!editor.comparison });
  }, [projectId, editor.baseRevision?.id, editor.selectedIds, editor.dirty, editor.inspectorPending, componentPreviewActive, editor.aiPreview, editor.platformPreview, editor.comparison]);
  useAssistantPositionPreview(editor,projectId,()=>openInspectorTab("properties"));
  useEffect(()=>{const selected=()=>openInspectorTab("properties");window.addEventListener("geoai:selection-inspect",selected);return()=>window.removeEventListener("geoai:selection-inspect",selected);},[openInspectorTab]);
  useEffect(()=>{const inspect=(event:Event)=>{
    const target=(event as CustomEvent<{projectId:number;revisionId:number;componentIds:string[]}>).detail;
    if(target){if(target.projectId!==projectId || target.revisionId!==editor.baseRevision?.id || editor.dirty || !target.componentIds.every(id=>editor.document?.components.some(c=>c.id===id)))return;editor.selectMany(target.componentIds);}
    openInspectorTab("properties");};window.addEventListener("geoai:inspect-component",inspect);return()=>window.removeEventListener("geoai:inspect-component",inspect);},[editor,projectId,openInspectorTab]);
  useEffect(() => { const assistant = () => setTabState(separateAssistant ? null : "copilot"); window.addEventListener("geoai:open-copilot", assistant); return () => window.removeEventListener("geoai:open-copilot", assistant); }, [separateAssistant]);
  useEffect(() => {
    const layers = () => openInspectorTab("layers"), catalog = () => openInspectorTab("catalog"), analysis = () => openInspectorTab("analysis"), review = () => openInspectorTab("layout"), studio = () => openInspectorTab("studio");
    window.addEventListener("geoai:show-layers", layers); window.addEventListener("geoai:open-catalog", catalog); window.addEventListener("geoai:show-analysis", analysis); window.addEventListener("geoai:show-review", review); window.addEventListener("geoai:open-studio-inspector", studio);
    return () => { window.removeEventListener("geoai:show-layers", layers); window.removeEventListener("geoai:open-catalog", catalog); window.removeEventListener("geoai:show-analysis", analysis); window.removeEventListener("geoai:show-review", review); window.removeEventListener("geoai:open-studio-inspector", studio); };
  }, [openInspectorTab]);
  const setTab = (next: string) => {
    if (separateAssistant && window.matchMedia("(max-width: 1599px)").matches && document.getElementById("site-assistant-panel")) {
      openInspectorTab(next);
      return;
    }
    setTabState(current => separateAssistant && current === next ? null : next);
  };
  const closeInspector = () => {
    setTabState(null);
    document.getElementById(`inspector-tab-${tab}`)?.focus({ preventScroll: true });
  };
  useEffect(() => { onInspectorOpenChange?.(separateAssistant && tab !== null); }, [tab, separateAssistant, onInspectorOpenChange]);
  useEffect(()=>{
    let stopPending=()=>{};
    const navigate=(event:Event)=>{
      stopPending();
      const target=(event as CustomEvent<NonNullable<typeof pendingNavigation.current>>).detail;
      if(typeof target!=="string" && (target.projectId!==projectId || target.revisionId!==editor.baseRevision?.id || editor.dirty))return;
      const action=typeof target==="string" ? target : target.action;
      pendingNavigation.current=target;
      const panel=document.getElementById("inspector-panel-analysis");
      if(!panel)return;
      pendingNavigation.current=null;
      if(panel.querySelector('[aria-label="Guided Analysis"]')){
        if(typeof target==="string" && action==="inputs"){window.dispatchEvent(new CustomEvent("geoai:guided-navigation",{detail:{step:"inputs"}}));return;}
        window.dispatchEvent(new CustomEvent("geoai:guided-navigation",{detail:{advanced:true}}));
      }
      const openDestination=()=>{
        const drawing=panel.querySelector('[aria-label="Reviewed drawing to parametric 3D"]');
        if(action==="drawing" && drawing){
          for(let ancestor=drawing.parentElement;ancestor && ancestor!==panel;ancestor=ancestor.parentElement)if(ancestor instanceof HTMLDetailsElement)ancestor.open=true;
          drawing.scrollIntoView({block:"start"});return true;
        }
        const connection=panel.querySelector('[aria-label="Real connection engineering inputs"]');
        if(action==="inputs" && connection){
          if(typeof target!=="string" && !connection.querySelector("input"))return false;
          for(let ancestor=connection.parentElement;ancestor && ancestor!==panel;ancestor=ancestor.parentElement)if(ancestor instanceof HTMLDetailsElement)ancestor.open=true;
          if(typeof target!=="string")window.dispatchEvent(new CustomEvent("geoai:connection-input",{detail:target}));
          connection.scrollIntoView({block:"start"});return true;}
        const details=Array.from(panel.querySelectorAll("details"));
        const slab=details.find(d=>d.querySelector("summary")?.textContent==="Saved slab, supports and explicit engineering inputs");
        const frame=details.find(d=>d.querySelector("summary")?.textContent?.includes("Physical frame engineering inputs"));
        const frameScope=!!panel.querySelector('[aria-label="CAD frame geometry and source audit"]');
        const detail=action==="inputs" ? (frameScope?frame:slab??frame) : action==="drawing" ? details.find(d=>d.querySelector("summary")?.textContent==="Reviewed CAD geometry and source drawing") : undefined;
        if(!detail)return false;
        detail.open=true;
        for(let ancestor=detail.parentElement;ancestor && ancestor!==panel;ancestor=ancestor.parentElement)if(ancestor instanceof HTMLDetailsElement)ancestor.open=true;
        detail.scrollIntoView({block:"start"});
        return true;
      };
      // Saved forms arrive asynchronously; keep navigation until the target mounts.
      if(openDestination() || !["inputs","drawing"].includes(action))return;
      const observer=new MutationObserver(()=>{if(openDestination())stopPending();});
      const timer=window.setTimeout(()=>stopPending(),15000);
      stopPending=()=>{observer.disconnect();window.clearTimeout(timer);};
      observer.observe(panel,{childList:true,subtree:true});
    };
    window.addEventListener("geoai:copilot-inputs",navigate);
    return()=>{stopPending();window.removeEventListener("geoai:copilot-inputs",navigate);};
  },[editor.baseRevision?.id,editor.dirty,projectId]);
  const activeTab = tab ?? "layers";
  useEffect(()=>{
    if(activeTab==="analysis" && pendingNavigation.current)window.dispatchEvent(new CustomEvent("geoai:copilot-inputs",{detail:pendingNavigation.current}));
  },[activeTab]);
  useLayoutEffect(() => {
    document.getElementById(`inspector-panel-${activeTab}`)?.scrollTo?.({ top: 0 });
  }, [activeTab]);
  useEffect(() => {
    document.getElementById("inspector-panel-properties")?.scrollTo?.({ top: 0 });
  }, [editor.selected?.id]);
  useEffect(() => {window.dispatchEvent(new CustomEvent("geoai:analysis-workspace",{detail:{active:activeTab === "analysis" && tab !== null}}));return()=>{window.dispatchEvent(new CustomEvent("geoai:analysis-workspace",{detail:{active:false}}));};},[activeTab,tab]);
  useEffect(() => { if (activeTab === "copilot") window.dispatchEvent(new Event("geoai:assistant-opened")); }, [activeTab]);
  return <div className={separateAssistant ? "workspace-inspector absolute inset-y-0 right-0 z-40 flex w-full bg-background-secondary" : "flex h-full min-h-0 flex-col bg-background-secondary"}>
    <div className={separateAssistant ? cn("workspace-inspector-content min-w-0 flex-1 min-h-0 flex-col", tab ? "flex" : "hidden") : "contents"}>
    {!(separateAssistant && activeTab === "layers" && editor.document) && <div className={cn("shrink-0", !separateAssistant && "border-b border-border p-3")}>
      {separateAssistant && <header className="workspace-panel-heading flex items-center justify-between gap-2"><h2 className="text-sm font-semibold">{TABS.find(item => item.id === activeTab)?.title}</h2><button type="button" aria-label="Close inspector" className="p-1 text-muted-foreground" onClick={closeInspector}><X className="size-4" /></button></header>}
      <div className={cn(separateAssistant && "workspace-inspector-status")}>
      {editor.editError && <p role="alert" className="mb-2 text-xs text-destructive">{editor.editError}</p>}
      {!separateAssistant && <Button size="sm" className="mb-2 w-full" disabled={!editor.dirty || editor.saving || !editor.canPersist || !!editor.platformPreview || !!editor.aiPreview || editor.loading || !!editor.loadError || editor.saveConflict || editor.saveUnconfirmed || editor.inspectorPending} onClick={() => { void editor.save().catch(() => undefined); }}>{editor.saving ? "Saving…" : "Save 3D model revision"}</Button>}
      <EditorSaveStatus editor={editor} />
      <ExperimentalCadReview editor={editor} projectId={projectId} />{!separateAssistant && (<div role="tablist" aria-label="Inspector views" className="grid grid-cols-8 gap-1">{TABS.map(({ id, label, icon: Icon }) => <button key={id} role="tab" id={`inspector-tab-${id}`} aria-controls={`inspector-panel-${id}`} aria-selected={activeTab === id} onClick={() => setTab(id)} className={cn("flex min-w-0 flex-col items-center gap-1 border-b-2 border-transparent px-1 py-2 text-[10px] transition", activeTab === id ? "border-primary font-semibold text-primary" : "text-muted-foreground hover:text-foreground")}><Icon className="size-3.5" />{label}</button>)}</div>)}
      </div>
    </div>}
    <AiEditReview editor={editor} />
    <div role="tabpanel" id={`inspector-panel-${activeTab}`} aria-labelledby={`inspector-tab-${activeTab}`} tabIndex={0} className="min-h-0 flex-1 overflow-y-auto">{activeTab === "studio" && <StudioInspectorDeck projectId={projectId} scenarioId={scenarioId ?? editor.baseRevision?.scenario_id ?? editor.document?.scenario_id ?? null} />}<div className={activeTab === "layers" ? "" : "hidden"}>{editor.document ? <SceneLayersPanel editor={editor} onClose={separateAssistant ? closeInspector : undefined} /> : <EmptyProjectStarter projectId={projectId} active={showStarter && activeTab === "layers"} hasSite={!!siteGeometry}><EditorEmptyState editor={editor} /></EmptyProjectStarter>}</div>{activeTab === "catalog" && <ComponentBrowserPanel editor={editor} />}{activeTab === "properties" && <ObjectSummary editor={editor} />}<div hidden={activeTab !== "properties"}><PropertiesPanel editor={editor} /></div>{activeTab === "properties" && <details data-assembly-tools className="workspace-inspector-disclosure mx-3 mb-3"><summary>Assembly tools and parameters</summary><PlatformAttachmentsPanel editor={editor} /><PlatformParametersPanel editor={editor} /></details>}{activeTab === "revisions" && <RevisionsPanel key={`${editor.document?.project_id}:${editor.document?.scenario_id}`} editor={editor} />}{activeTab === "analysis" && projectId && <GuidedAnalysisWorkflow key={`${projectId}:${editor.baseRevision?.id}`} editor={editor} projectId={projectId}>{editor.document?.metadata?.foundation_system?<details><summary>Whole-structure evidence and unsupported transfers</summary><StructuralVisualPanel editor={editor} projectId={projectId}/></details>:editor.document?.metadata?.coupled_floor_review?<CoupledFloorPanel editor={editor} projectId={projectId}/>:editor.document?.metadata?.spatial_frame_review?<SpatialVisualPanel editor={editor} projectId={projectId}/>:<StructuralVisualPanel editor={editor} projectId={projectId}/>}{!editor.document?.metadata?.foundation_system&&<details><summary>Analysis overview and input guidance</summary><AnalysisOverview editor={editor} projectId={projectId}/></details>}{!!editor.document?.metadata?.foundation_system&&<FoundationSystemPanel editor={editor} projectId={projectId}/>}<SecondaryAnalysisTools lazy foundation={!!editor.document?.metadata?.foundation_system}>{!!editor.baseRevision && !editor.document?.metadata?.drawing_review && <details><summary>Import and review a drawing reference</summary><EngineeringStudyPanel editor={editor} projectId={projectId} track="drawing" /></details>}{!!editor.document?.metadata?.rc_flexure_review&&!editor.document?.metadata?.foundation_system&&<RCFlexurePanel editor={editor} projectId={projectId}/>} {!!editor.document?.metadata?.footing_flexure_review&&<FootingFlexurePanel editor={editor} projectId={projectId}/>} {editor.document?.metadata?.finite_bearing_review?<><RectangularBearingPanel editor={editor} projectId={projectId}/><details><summary>Existing infinite-strip benchmark</summary><BearingCapacityPanel editor={editor} projectId={projectId}/></details></>:!!editor.document?.metadata?.bearing_capacity_review&&<BearingCapacityPanel editor={editor} projectId={projectId} />}{!!editor.document?.metadata?.soil_profile_review&&<SoilProfilePanel editor={editor} projectId={projectId} />}{!!editor.document?.metadata?.soil_contact_review&&<SoilContactPanel editor={editor} projectId={projectId} />}{!!editor.document?.metadata?.footing_transport_review&&<FootingTransportPanel editor={editor} projectId={projectId} />}{!!editor.document?.metadata?.cad_soil_path_review&&<CadSoilPanel editor={editor} projectId={projectId} />}<p className="mb-3 text-xs text-muted-foreground">Open saved results below to inspect diagrams. Numerical verification covers only the stated model; material grades, connection capacity and design approval require their own evidence.</p><div className="mb-3 flex flex-wrap gap-2">{[["Slab transfer and saved results",!editor.document?.metadata?.cad_slab_path_review],["Frame analysis and saved results",!editor.document?.metadata?.cad_frame_review]].filter(([,available])=>available).map(([label])=><button key={String(label)} className="rounded border border-border px-2 py-1 text-xs text-primary" onClick={event=>{const panel=event.currentTarget.closest('[role="tabpanel"]');for(const detail of panel?.querySelectorAll("details")??[]){if(["Analysis tasks and saved results",label].includes(detail.querySelector("summary")?.textContent??""))detail.open=true;}Array.from(panel?.querySelectorAll("summary")??[]).find(s=>s.textContent===label)?.scrollIntoView({block:"start"});}}>{String(label).replace(" and saved results"," results")}</button>)}</div>{!!editor.document?.metadata?.drawing_review&&<><>{editor.document?.metadata?.cad_frame_review?<>{!!editor.document?.metadata?.cad_slab_path_review&&<SlabTransferPanel editor={editor} projectId={projectId} />}<CadFrameAuditPanel editor={editor} projectId={projectId} /><PhysicalFramePanel editor={editor} projectId={projectId} /><details><summary>Reviewed CAD geometry and source drawing</summary><DrawingCadPanel editor={editor} projectId={projectId} /></details></>:<DrawingCadPanel editor={editor} projectId={projectId} />}</><details className="mt-4"><summary>Original drawing import and engineer corrections</summary><EngineeringStudyPanel editor={editor} projectId={projectId} track="drawing" /></details></>}{!!editor.document?.metadata?.engineering_method_review&&<EngineeringStudyPanel editor={editor} projectId={projectId} track="strength" />}{!!editor.document?.metadata?.real_engineering_input_review&&<ConnectionInputsPanel editor={editor} projectId={projectId} />}<details><summary className="mb-3 cursor-pointer text-sm">Analysis tasks and saved results</summary>{!!editor.document?.metadata?.anchor_contact_3d_review&&<AnchorContact3DPanel editor={editor} projectId={projectId} />}{!!editor.document?.metadata?.anchor_contact_review&&<AnchorContactPanel editor={editor} projectId={projectId} />}<details><summary>Foundation inputs and contact evidence</summary><FoundationInterfacePanel editor={editor} projectId={projectId} /></details>{!editor.document?.metadata?.cad_slab_path_review&&<details><summary>Slab transfer and saved results</summary><SlabTransferPanel editor={editor} projectId={projectId} /></details>}{!editor.document?.metadata?.cad_frame_review&&<details><summary>Frame analysis and saved results</summary><PhysicalFramePanel editor={editor} projectId={projectId} /></details>}</details></SecondaryAnalysisTools></GuidedAnalysisWorkflow>}{activeTab === "analysis" && projectId && <div className="px-3 pb-4"><EngineeringDossierDrawer projectId={projectId} /></div>}{activeTab === "layout" && <>{projectId && <BimCoordinationPanel projectId={projectId} editor={editor} />}<LayoutIntelligencePanel editor={editor} /><details className="workspace-inspector-disclosure mx-3 mb-3"><summary>Advanced numerical verification tools</summary>{projectId && <><button className="mb-3 text-primary" onClick={()=>setTab("analysis")}>Open Engineering Analysis</button><ElasticFramePanel editor={editor} projectId={projectId} /><PhysicalColumnAnalysisPanel editor={editor} projectId={projectId} /><div className="mt-3"><OpenSeesBenchmarkPanel editor={editor} projectId={projectId} /></div></>}</details></>}{activeTab === "copilot" && (projectId ? <PersistentAssistant key={projectId} editor={editor} projectId={projectId} siteGeometry={siteGeometry} selectedIds={editor.selectedIds} revisionId={editor.baseRevision?.id ?? null} dirty={editor.dirty || editor.inspectorPending || !!editor.platformPreview || !!editor.aiPreview || !!editor.comparison} /> : <CopilotPanel editor={editor} />)}</div>
    </div>
    {separateAssistant && <div className="workspace-right-rail"><div role="tablist" aria-label="Inspector views" aria-orientation="vertical" onKeyDown={event => {
      const items = TABS;
      const index = items.findIndex(item => `inspector-tab-${item.id}` === (event.target as HTMLElement).id);
      if (index < 0 || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      openInspectorTab(items[next].id);
      document.getElementById(`inspector-tab-${items[next].id}`)?.focus();
    }} className="flex flex-col items-center gap-1">
      {TABS.map(({ id, label, hint, icon: Icon }) => <WorkspaceControlHint key={id} label={hint} side="left">
        <button type="button" role="tab" id={`inspector-tab-${id}`} aria-controls={`inspector-panel-${id}`} aria-selected={tab === id} aria-label={label} tabIndex={tab === id || (!tab && id === "layers") ? 0 : -1} onClick={() => setTab(id)} className="workspace-right-control">
          <Icon className="size-[17px]" aria-hidden="true" />
          <span>{label}</span>
        </button>
      </WorkspaceControlHint>)}
    </div><div id="workspace-assistant-trigger-slot" className="workspace-assistant-trigger-slot" /></div>}

  </div>;
}

export function ProfessionalAssistantPanel({ editor, projectId, siteGeometry }: { editor: EditableModelEditor; projectId: number; siteGeometry?: import("@/lib/types").GeoJSONGeometry | null }) {
  useEffect(() => { window.dispatchEvent(new Event("geoai:assistant-opened")); }, []);
  return <div className="relative flex h-full min-h-0 flex-col"><button type="button" aria-label="Close Assistant" title="Close Assistant" className="absolute right-3 top-2 z-10 rounded p-1 text-muted-foreground hover:text-foreground" onClick={() => window.dispatchEvent(new Event("geoai:toggle-copilot"))}><X className="size-4" /></button><div role="tablist" aria-label="AI conversation" className="shrink-0 px-3 pt-2"><button type="button" role="tab" aria-selected="true" className="flex items-center gap-2 text-xs text-muted-foreground" onClick={() => window.dispatchEvent(new Event("geoai:assistant-opened"))}><Bot className="size-3.5" />Assistant</button></div><div className="min-h-0 flex-1"><PersistentAssistant editor={editor} projectId={projectId} siteGeometry={siteGeometry} selectedIds={editor.selectedIds} revisionId={editor.baseRevision?.id ?? null} dirty={editor.dirty || editor.inspectorPending || !!editor.platformPreview || !!editor.aiPreview || !!editor.comparison} /></div></div>;
}

export function ProfessionalCadToolbar({ editor, projectId }: { editor: EditableModelEditor; projectId: number }) {
  const save = () => toastPromise(editor.save(), { loading: "Validating and saving model…", success: "Model revision saved", error: "Could not save model revision" });
  const tools = [{ id: "select", icon: MousePointer2, label: "Select" }, { id: "translate", icon: Move3D, label: "Move" }, { id: "rotate", icon: RotateCw, label: "Rotate" }, { id: "scale", icon: Scale3D, label: "Scale" }] as const;
  return <div className="flex w-full items-center gap-1 overflow-x-auto py-0.5"><EditorSaveStatus editor={editor} /><div className="flex items-center gap-1 rounded-none border border-border bg-black/20 p-1">{tools.map(({ id, icon: Icon, label }) => <Button key={id} variant={editor.tool === id ? "accent" : "ghost"} size="sm" className="h-8 px-2" onClick={() => editor.setTool(id)} title={label}><Icon className="h-3.5 w-3.5" /><span className="hidden xl:inline">{label}</span></Button>)}</div><div className="mx-1 h-6 w-px bg-border" /><Button variant="ghost" size="icon" className="h-8 w-8" onClick={editor.undo} disabled={!editor.canUndo} title="Undo"><Undo2 className="h-4 w-4" /></Button><Button variant="ghost" size="icon" className="h-8 w-8" onClick={editor.redo} disabled={!editor.canRedo} title="Redo"><Redo2 className="h-4 w-4" /></Button><div className="mx-1 h-6 w-px bg-border" />{editor.selectedIds.length > 0 && <><div className="flex items-center gap-1 rounded-none border border-border bg-black/20 p-1"><Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.nudgeSelected(0, -editor.snapMeters)}>X−</Button><Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.nudgeSelected(0, editor.snapMeters)}>X+</Button><Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.nudgeSelected(1, -editor.snapMeters)}>Y−</Button><Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.nudgeSelected(1, editor.snapMeters)}>Y+</Button><Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.nudgeSelected(2, editor.snapMeters)}>Z+</Button>{editor.tool === "rotate" && <Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.transformSelected("rotate", 15)}>15°</Button>}{editor.tool === "scale" && <Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => editor.transformSelected("scale", 1.1)}>110%</Button>}</div></>}<label className="ml-auto flex items-center gap-1.5 text-[10px] text-muted-foreground">Snap<Input className="h-8 w-16 px-2 text-xs" type="number" min={0.01} step={0.1} value={editor.snapMeters} onChange={(event) => editor.setSnapMeters(Math.max(0.01, Number(event.target.value)))} />m</label><DownloadButton variant="secondary" size="sm" className="h-8" path={`/api/projects/${projectId}/exports/model.glb${editor.baseRevision ? `?revision_id=${editor.baseRevision.id}` : ""}`} filename={`project-${projectId}-model.glb`} title={`Export saved revision ID ${editor.baseRevision?.id ?? "unavailable"}; previews and unsaved changes are excluded`} disabled={!editor.baseRevision}><Download className="h-3.5 w-3.5" />Export</DownloadButton><DownloadButton variant="secondary" size="sm" className="h-8" path={`/api/projects/${projectId}/exports/model.ifc${editor.baseRevision ? `?revision_id=${editor.baseRevision.id}` : ""}`} filename={`project-${projectId}-model.ifc`} title={`Download BIM (.ifc) for saved revision ID ${editor.baseRevision?.id ?? "unavailable"}`} disabled={!editor.baseRevision}><Download className="h-3.5 w-3.5" />BIM (.ifc)</DownloadButton><DownloadButton variant="secondary" size="sm" className="h-8" path={`/api/projects/${projectId}/exports/model.step?revision_id=${editor.baseRevision?.id}`} filename={`project-${projectId}-model.step`} title="Download native CAD for the saved revision" disabled={!editor.baseRevision}><Download className="h-3.5 w-3.5" />CAD (.step)</DownloadButton><Button size="sm" className="h-8" onClick={save} disabled={!editor.dirty || editor.saving || !editor.canPersist || !!editor.platformPreview || !!editor.aiPreview || editor.loading || !!editor.loadError || editor.saveConflict || editor.saveUnconfirmed || editor.inspectorPending}><Save className="h-3.5 w-3.5" />{editor.saving ? "Saving…" : "Save revision"}</Button></div>;
}




