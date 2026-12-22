"use client";

import { useMemo, useState, useEffect, useCallback, useRef } from "react";
import { Box, ChevronDown, ChevronsDownUp, ChevronsUpDown, Eye, EyeOff, Folder, FolderOpen, Layers3, Lock, RotateCcw, ScanEye, Search, Unlock, X } from "lucide-react";

import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelComponent } from "@/lib/types";
import {
  classifyComponentTier,
  componentDisplayName,
  ENGINEERING_TIER_LABELS,
  ENGINEERING_TIER_ORDER,
} from "@/lib/component-presentation";
import { cn } from "@/lib/utils";
import { isComponentDisplayVisible, useProjectStore } from "@/stores/projectStore";
import type { RenderResolution } from "@/lib/bim-lod-4d";

export default function SceneLayersPanel({ editor, onClose }: { editor: EditableModelEditor; onClose?: () => void }) {
  const [query, setQuery] = useState("");
  const [filter,setFilter]=useState("all");
  const scope=`${editor.document?.project_id}:${editor.document?.scenario_id}`;
  const [isolation, setIsolation] = useState<{scope:string;values:Record<string,boolean>}|null>(null);
  const visibilityBeforeIsolation=isolation?.scope===scope?isolation.values:null;
  const setVisibilityBeforeIsolation=useCallback((values:Record<string,boolean>|null)=>setIsolation(values?{scope,values}:null),[scope]);
  const editsBlocked=!!(editor.inspectorPending||editor.loading||editor.saving||editor.platformPreview||editor.aiPreview||editor.comparison);
  const [rangeAnchor, setRangeAnchor] = useState<string | null>(null);
  const actionsRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      const options = actionsRef.current;
      if (options?.open && event.target instanceof Node && !options.contains(event.target)) {
        options.open = false;
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const options = actionsRef.current;
      if (event.key !== "Escape" || !options?.open) return;
      const focusedInside = options.contains(document.activeElement);
      options.open = false;
      if (focusedInside) options.querySelector("summary")?.focus();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => { document.removeEventListener("pointerdown", onPointerDown); document.removeEventListener("keydown", onKeyDown); };
  }, []);

  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [expandedFolders, setExpandedFolders] = useState<Record<string, boolean>>({});
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);
  const renderResolution = useProjectStore((s) => s.renderResolution);
  const setRenderResolution = useProjectStore((s) => s.setRenderResolution);
  const componentVisibilityOverrides = useProjectStore((s) => s.componentVisibilityOverrides);
  const setComponentVisibilityOverrides = useProjectStore((s) => s.setComponentVisibilityOverrides);
  const replaceComponentVisibilityOverrides = useProjectStore((s) => s.replaceComponentVisibilityOverrides);
  const components = editor.document?.components;
  const isVisible = useCallback(
    (component: Pick<EditableModelComponent, "id" | "visible">) =>
      isComponentDisplayVisible(component, componentVisibilityOverrides),
    [componentVisibilityOverrides],
  );
  const selectedId = editor.selectedIds.at(-1) ?? null;
  const [lastExpandedSelection, setLastExpandedSelection] = useState<string | null>(null);
  if (selectedId !== lastExpandedSelection) {
    setLastExpandedSelection(selectedId);
    const selected = components?.find(component => component.id === selectedId);
    if (selected) {
      const selectedTier = ENGINEERING_TIER_LABELS[classifyComponentTier(selected)];
      setExpanded(previous => ({ ...previous, [selected.category]: true }));
      setExpandedFolders(previous => ({ ...previous, [selectedTier]: true }));
    }
  }
  useEffect(() => {
    if (selectedId) document.getElementById(`layer-row-${selectedId}`)?.scrollIntoView?.({ block: "nearest" });
  }, [selectedId]);
  const groups = useMemo(() => {
    const result = new Map<string, EditableModelComponent[]>();
    for (const component of components ?? []) {
      if(filter==='selected'&&!editor.selectedIds.includes(component.id)||filter==='hidden'&&isVisible(component)||filter==='visible'&&!isVisible(component)||filter==='locked'&&!component.locked)continue;
      if (!`${componentDisplayName(component)} ${component.id} ${component.category} ${JSON.stringify(component.metadata?.drawing_cad??{})}`.toLowerCase().includes(query.trim().toLowerCase())) continue;

      const group = result.get(component.category) ?? [];
      group.push(component);
      result.set(component.category, group);
    }
    return [...result.entries()].map(([category, items]) => [category, items.sort((a, b) => componentDisplayName(a).localeCompare(componentDisplayName(b), undefined, { numeric: true }))] as const);
  }, [components, query, filter, editor.selectedIds, isVisible]);
  const folders = useMemo(() => {
    const byTier = new Map<string, (typeof groups)[number][]>();
    for (const tier of ENGINEERING_TIER_ORDER) byTier.set(ENGINEERING_TIER_LABELS[tier], []);
    for (const group of groups) {
      const tier = classifyComponentTier(group[1][0] ?? group[0]);
      const label = ENGINEERING_TIER_LABELS[tier];
      byTier.set(label, [...(byTier.get(label) ?? []), group]);
    }
    return [...byTier.entries()].filter(([, list]) => list.length > 0);
  }, [groups]);
  useEffect(()=>{const listener=(event:Event)=>{const action=(event as CustomEvent<string>).detail;const doc=editor.document;if(!doc||editsBlocked)return;
    if(action==='restore'&&visibilityBeforeIsolation){replaceComponentVisibilityOverrides(visibilityBeforeIsolation);setVisibilityBeforeIsolation(null);}
    if(action==='hide'){if(!visibilityBeforeIsolation)setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c=>[c.id,isVisible(c)])));setComponentVisibilityOverrides(Object.fromEntries(editor.selectedIds.map(id=>[id,false])));}
    if(action==='isolate'){if(!visibilityBeforeIsolation)setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c=>[c.id,isVisible(c)])));replaceComponentVisibilityOverrides(Object.fromEntries(doc.components.map(c=>[c.id,editor.selectedIds.includes(c.id)])));}
  };window.addEventListener('geoai:layer-action',listener);return()=>window.removeEventListener('geoai:layer-action',listener);},[editor,visibilityBeforeIsolation,editsBlocked,setVisibilityBeforeIsolation,isVisible,setComponentVisibilityOverrides,replaceComponentVisibilityOverrides]);
  if (!editor.document) return null;
  const doc = editor.document;
  const visibleCount = doc.components.filter(component => isVisible(component)).length;
  const changeGroup = (ids: Set<string>, changes: Partial<EditableModelComponent>) => {
    if(editsBlocked)return;
    const { visible, ...docChanges } = changes;
    if (visible !== undefined) {
      const hasVisibilityDelta = doc.components.some(component => ids.has(component.id) && isVisible(component) !== visible);
      if (hasVisibilityDelta) {
        if (!visibilityBeforeIsolation) setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c => [c.id, isVisible(c)])));
        const patch: Record<string, boolean> = {};
        for (const id of ids) patch[id] = visible;
        setComponentVisibilityOverrides(patch);
      }
    }
    if (Object.keys(docChanges).length > 0) {
      if (!doc.components.some(component => ids.has(component.id) && Object.entries(docChanges).some(([key, value]) => component[key as keyof EditableModelComponent] !== value))) return;
      editor.commit({ ...doc, components: doc.components.map(component => ids.has(component.id) ? { ...component, ...docChanges } : component) });
    }
  };
  const showAll = () => changeGroup(new Set(doc.components.map(component => component.id)), { visible: true });
  const isolate = (ids: Set<string>) => {
    if(editsBlocked)return;
    if (!visibilityBeforeIsolation) setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(component => [component.id, isVisible(component)])));
    replaceComponentVisibilityOverrides(Object.fromEntries(doc.components.map(component => [component.id, ids.has(component.id)])));
  };
  const restoreVisibility = () => {
    if(editsBlocked)return;
    if (!visibilityBeforeIsolation) return;
    replaceComponentVisibilityOverrides(visibilityBeforeIsolation);
    setVisibilityBeforeIsolation(null);
  };
  const selectRow = (id: string, shift: boolean, additive: boolean) => {
    const ordered = groups.flatMap(([, items]) => items.map(item => item.id));
    if (shift && rangeAnchor && ordered.includes(rangeAnchor)) {
      const start = ordered.indexOf(rangeAnchor), end = ordered.indexOf(id);
      editor.selectMany([...editor.selectedIds, ...ordered.slice(Math.min(start, end), Math.max(start, end) + 1)]);
    } else { editor.select(id, additive); setRangeAnchor(id); }
  };

  const hideEnvelope = () => {
    const ids = new Set(doc.components.filter(c => classifyComponentTier(c) === "outer_envelope_finishes").map(c => c.id));
    if (ids.size) changeGroup(ids, { visible: false });
  };
  const isolateCore = () => {
    const ids = new Set(doc.components.filter(c => {
      const t = classifyComponentTier(c);
      return t === "primary_structural_core" || t === "decks_slabs";
    }).map(c => c.id));
    if (ids.size) isolate(ids);
  };
  const isolateFoundationRebar = () => {
    const ids = new Set(doc.components.filter(c => {
      const t = classifyComponentTier(c);
      return t === "subsurface_foundation" || t === "internal_structural_detail";
    }).map(c => c.id));
    if (ids.size) isolate(ids);
  };
  const isolateTier = (tier: typeof ENGINEERING_TIER_ORDER[number]) => {
    const ids = new Set(doc.components.filter(c => classifyComponentTier(c) === tier).map(c => c.id));
    if (ids.size) isolate(ids);
  };

  const expandAll = () => {
    setExpanded(Object.fromEntries(groups.map(([category]) => [category, true])));
    setExpandedFolders(Object.fromEntries(folders.map(([folder]) => [folder, true])));
  };
  const collapseAll = () => {
    setExpanded({});
    setExpandedFolders(Object.fromEntries(folders.map(([folder]) => [folder, false])));
  };
  const closeOptions = () => {
    const options = actionsRef.current;
    if (!options) return;
    options.open = false;
    options.querySelector("summary")?.focus();
  };
  const presets = [
    ["Hide Envelope", hideEnvelope],
    ["Isolate Structural Core", isolateCore],
    ["Foundation + Rebar", isolateFoundationRebar],
  ] as const;
  const selectionActions = [
    { label: "Select matching", run: () => editor.selectMany(groups.flatMap(([, items]) => items.map(item => item.id))) },
    { label: "Clear selection", run: () => editor.selectMany([]), requiresSelection: true },
    { label: "Show selected", run: () => changeGroup(new Set(editor.selectedIds), { visible: true }), requiresSelection: true, mutates: true },
    { label: "Inspect selected", run: () => window.dispatchEvent(new Event("geoai:selection-inspect")), requiresSelection: true },
    { label: "Focus selected", run: () => window.dispatchEvent(new Event("geoai:fit-selection")), requiresSelection: true },
    { label: "Hide selected", run: () => changeGroup(new Set(editor.selectedIds), { visible: false }), requiresSelection: true, mutates: true },
    { label: "Lock selected", run: () => changeGroup(new Set(editor.selectedIds), { locked: true }), requiresSelection: true, mutates: true },
    { label: "Unlock selected", run: () => changeGroup(new Set(editor.selectedIds), { locked: false }), requiresSelection: true, mutates: true },
    { label: "Isolate selected", run: () => isolate(new Set(editor.selectedIds)), requiresSelection: true, mutates: true },
  ];
  const visibilityTools = [
    { label: "Show all", icon: Eye, run: showAll, disabled: editsBlocked || visibleCount === doc.components.length },
    { label: "Expand all layers", icon: ChevronsUpDown, run: expandAll },
    { label: "Collapse all layers", icon: ChevronsDownUp, run: collapseAll },
    ...(visibilityBeforeIsolation ? [{ label: "Restore previous visibility", icon: RotateCcw, run: restoreVisibility, disabled: editsBlocked }] : []),
  ];

  const allVisible = visibleCount === doc.components.length;

  return <div className="workspace-layer-explorer flex min-h-full flex-col" aria-label="Scene layer explorer">
    <div className="sticky top-0 z-10 shrink-0 border-b border-border bg-card">
      <header className="workspace-panel-heading flex items-center justify-between gap-2 px-2.5 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden">
          <h2 className="shrink-0 text-sm font-semibold tracking-tight">Layers</h2>
          <span
            title={allVisible ? "All components visible" : `${doc.components.length - visibleCount} hidden`}
            className={cn(
              "min-w-0 truncate rounded-full px-1.5 py-0.5 text-[10px] font-medium tabular-nums",
              allVisible ? "bg-muted text-muted-foreground" : "bg-amber-50 text-amber-700 ring-1 ring-amber-200 dark:bg-[#332714] dark:text-[#FCD581] dark:ring-[#F5B94A]/35",
            )}
          >
            {visibleCount}/{doc.components.length}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <div className="workspace-layer-segment relative flex h-7 items-center rounded-md border border-border bg-background">
            <select
              aria-label="Viewport render resolution"
              title="Display-only mesh detail (preserves BIM LOD & saved model)"
              value={renderResolution}
              onChange={(event) => setRenderResolution(event.target.value as RenderResolution)}
              className="h-full shrink-0 cursor-pointer rounded-md bg-transparent pl-2 pr-1 text-[11px] font-medium capitalize text-foreground hover:bg-muted/60"
            >
              <option value="simplified">Simplified</option>
              <option value="standard">Standard</option>
              <option value="detailed">Detailed</option>
            </select>
          </div>
          {onClose && <button type="button" aria-label="Close inspector" title="Close" onClick={onClose} className="grid size-7 cursor-pointer place-items-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"><X className="size-4" /></button>}
        </div>
      </header>
      <div className="workspace-layer-options grid gap-1.5 px-2.5 pb-2">
        {editsBlocked && <p role="status" className="rounded-md bg-amber-50 px-2 py-1 text-[11px] text-amber-700 dark:bg-[#332714] dark:text-[#FCD581]">Finish pending edits before changing layers.</p>}
        <div className="workspace-layer-field flex h-8 min-w-0 items-center rounded-lg border border-border bg-background transition-shadow focus-within:border-primary focus-within:ring-1 focus-within:ring-primary/15">
          <Search className="ml-2.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          <input aria-label="Search scene components" placeholder="Search layers…" value={query} onChange={event => setQuery(event.target.value)} className="h-full min-w-0 flex-1 bg-transparent px-2 text-xs text-foreground outline-none placeholder:text-muted-foreground" />
          {query && (
            <button type="button" aria-label="Clear layer search" onClick={() => setQuery("")} className="mr-1 grid size-6 shrink-0 cursor-pointer place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground">
              <X className="size-3" aria-hidden="true" />
            </button>
          )}
          <span className="h-4 w-px shrink-0 bg-border" aria-hidden="true" />
          <div className="shrink-0">
            <select aria-label="Component filter" value={filter} onChange={event => setFilter(event.target.value)} className={cn("h-full cursor-pointer whitespace-nowrap rounded-r-lg bg-transparent py-1.5 pl-2 pr-1 text-[11px] font-medium outline-none hover:bg-muted/60", filter !== "all" ? "text-primary" : "text-foreground")}>
              <option value="all">All layers</option>
              <option value="selected">Selected</option>
              <option value="visible">Visible</option>
              <option value="hidden">Hidden</option>
              <option value="locked">Locked</option>
            </select>
          </div>
        </div>

        <div className="workspace-layer-actions flex items-center justify-between gap-1.5">
          <div className="flex min-w-0 items-center gap-0.5" role="group" aria-label="Layer visibility and tree controls">
            <button
              type="button"
              aria-pressed={xrayMode === "concrete"}
              title="Toggle X-Ray Concrete without editing saved geometry"
              onClick={() => setXrayMode(xrayMode === "concrete" ? "off" : "concrete")}
              className={cn(
                "workspace-layer-tool flex h-7 shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-md border px-2 text-[11px] font-medium transition-colors",
                xrayMode === "concrete"
                  ? "border-primary bg-primary text-primary-foreground shadow-sm"
                  : "border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <ScanEye className="size-3.5" aria-hidden="true" />
              <span>X-Ray</span>
            </button>
            <span className="mx-1 h-4 w-px shrink-0 bg-border" aria-hidden="true" />
            {visibilityTools.map(({ label, icon: Icon, run, disabled }) => (
              <button key={label} type="button" aria-label={label} title={label} disabled={disabled} onClick={run} className="workspace-layer-tool grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-40">
                <Icon className="size-3.5" aria-hidden="true" />
              </button>
            ))}
          </div>

          <details ref={actionsRef} className="relative">
            <summary className="workspace-layer-tool flex h-7 cursor-pointer list-none items-center gap-1 rounded-md border border-border bg-background px-2 text-xs font-medium text-foreground hover:bg-muted [&::-webkit-details-marker]:hidden">
              Options
              <ChevronDown className="size-3 text-muted-foreground" aria-hidden="true" />
            </summary>
            <div className="workspace-layer-menu absolute right-0 top-full z-20 mt-1 max-h-[min(50dvh,20rem)] w-52 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-lg border border-border bg-card p-1 shadow-lg">
              <div role="group" aria-label="Engineering layer presets">
                <div className="px-2 py-1 text-[11px] font-medium text-muted-foreground">Presets</div>
                {presets.map(([label, run]) => (
                  <button type="button" key={label} disabled={editsBlocked} onClick={() => { run(); closeOptions(); }}>{label}</button>
                ))}
              </div>
              <div role="group" aria-label="5-Layer BIM quick isolate" className="mt-1 border-t border-border pt-1">
                <div className="px-2 py-1 text-[11px] font-medium text-muted-foreground">Isolate layer</div>
                {ENGINEERING_TIER_ORDER.map(tier => {
                  const items = doc.components.filter(component => classifyComponentTier(component) === tier);
                  const active = items.length > 0 && items.every(component => isVisible(component)) && visibleCount === items.length;
                  return (
                    <button key={tier} type="button" disabled={!items.length || editsBlocked} aria-pressed={active} onClick={() => {
                      if (active) showAll();
                      else isolateTier(tier);
                      closeOptions();
                    }}>
                      {ENGINEERING_TIER_LABELS[tier]}
                    </button>
                  );
                })}
              </div>
              <div role="group" aria-label="Selection actions" className="mt-1 border-t border-border pt-1">
                <div className="px-2 py-1 text-[11px] font-medium text-muted-foreground">Selection</div>
                {selectionActions.map(({ label, run, requiresSelection, mutates }) => (
                  <button key={label} type="button" disabled={(requiresSelection && !editor.selectedIds.length) || (mutates && editsBlocked)} onClick={() => { run(); closeOptions(); }}>{label}</button>
                ))}
              </div>
            </div>
          </details>
        </div>

        {editor.selectedIds.some(id => !groups.some(([, items]) => items.some(component => component.id === id))) && (
          <button type="button" className="justify-self-start text-[11px] text-primary" onClick={() => { setQuery(""); setFilter("selected"); }}>Reveal selection</button>
        )}
        {!!editor.selectedIds.length && <div className="flex items-center justify-between border-t border-border pt-1.5 text-[11px] text-muted-foreground"><span>{editor.selectedIds.length} selected</span><button type="button" className="font-medium text-primary hover:underline" onClick={() => window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: editor.selectedIds[0] }))}>Locate</button></div>}
      </div>
    </div>
    <div className="workspace-layer-list flex-1 space-y-2 p-2.5">
      {groups.length === 0 && <div className="flex flex-col items-center gap-2 py-8 text-center"><Search className="size-6 text-muted-foreground" /><p className="text-xs text-muted-foreground">No matching components.</p><button className="text-xs text-primary" onClick={() => setQuery("")}>Clear search</button></div>}
      {folders.map(([folder, folderGroups]) => {
        const isOpen = query.trim().length > 0 || (expandedFolders[folder] ?? true);
        const folderIds = new Set(folderGroups.flatMap(([, items]) => items.map(item => item.id)));
        const folderHidden = folderGroups.flatMap(([, items]) => items).every(item => !isVisible(item));
        return <section key={folder} aria-label={`${folder} folder`} className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="flex items-center gap-1 border-b border-border bg-muted/40 px-2 py-1.5">
            <button className="flex min-w-0 flex-1 items-center gap-1.5 text-left" aria-label={`${isOpen ? "Collapse" : "Expand"} ${folder} folder`} aria-expanded={isOpen} onClick={() => setExpandedFolders(previous => ({ ...previous, [folder]: !isOpen }))}>
              <ChevronDown className={cn("size-3.5 shrink-0 text-muted-foreground transition-transform", !isOpen && "-rotate-90")} />
              {isOpen ? <FolderOpen className="size-3.5 shrink-0 text-primary" /> : <Folder className="size-3.5 shrink-0 text-primary" />}
              <span className="truncate text-xs font-semibold">{folder}</span>
              <span className="ml-auto rounded-full bg-background px-1.5 py-0.5 text-[10px] text-muted-foreground">{folderIds.size}</span>
            </button>
            <button aria-label={`${folderHidden ? "Show" : "Hide"} ${folder}`} title={`${folderHidden ? "Show" : "Hide"} folder`} className="rounded p-1 text-muted-foreground hover:bg-background hover:text-primary" onClick={() => changeGroup(folderIds, { visible: folderHidden })}>{folderHidden ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}</button>
          </div>
          {isOpen && <div className="space-y-1 p-1.5">{folderGroups.map(([category, items]) => {
            const categoryOpen = query.trim().length > 0 || (expanded[category] ?? (groups.length <= 3 || items.some(item => editor.selectedIds.includes(item.id))));
            const ids = new Set(items.map(component => component.id));
            const allHidden = items.every(component => !isVisible(component));
            const allLocked = items.every(component => component.locked);
            return <section key={category} className="overflow-hidden rounded-lg border border-border bg-background" aria-label={`${category} layer`}>
              <div className="flex items-center gap-1 px-1.5 py-1">
                <button className="flex min-w-0 flex-1 items-center gap-1.5 text-left" aria-label={`${categoryOpen ? "Collapse" : "Expand"} ${category}`} aria-expanded={categoryOpen} onClick={() => setExpanded(previous => ({ ...previous, [category]: !categoryOpen }))}><ChevronDown className={cn("size-3 shrink-0 text-muted-foreground transition-transform", !categoryOpen && "-rotate-90")} /><span className="grid size-5 shrink-0 place-items-center rounded bg-muted/60"><Layers3 className="size-3" style={{ color: items[0]?.material?.color ?? "#64748B" }} /></span><span className="truncate text-xs font-medium capitalize">{category.replaceAll("_", " ")}</span><span className="ml-auto rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">{items.length}</span></button>
                <button aria-label={`${allHidden ? "Show" : "Hide"} ${category} layer`} title={`${allHidden ? "Show" : "Hide"} layer`} className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => changeGroup(ids, { visible: allHidden })}>{allHidden ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}</button>
                <button aria-label={`${allLocked ? "Unlock" : "Lock"} ${category} layer`} title={`${allLocked ? "Unlock" : "Lock"} layer`} className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => changeGroup(ids, { locked: !allLocked })}>{allLocked ? <Lock className="size-3.5 text-amber-500" /> : <Unlock className="size-3.5" />}</button>
                <button aria-label={`Isolate ${category} layer`} title="Isolate this layer" className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => isolate(ids)}><ScanEye className="size-3.5" /></button>
              </div>
              {categoryOpen && <div className="space-y-0.5 border-t border-border p-1">{items.map(component => { const visible = isVisible(component); return <div id={`layer-row-${component.id}`} key={component.id} className={cn("flex items-center gap-1 rounded-md px-1.5 py-0.5", editor.selectedIds.includes(component.id) ? "bg-primary/10 text-primary ring-1 ring-inset ring-primary/30" : "hover:bg-muted/50", !visible && "opacity-50")}>
                <button className="flex min-w-0 flex-1 items-center gap-1.5 py-1 text-left text-xs" aria-pressed={editor.selectedIds.includes(component.id)} onDoubleClick={() => window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: component.id }))} onClick={event => selectRow(component.id, event.shiftKey, event.ctrlKey || event.metaKey)} title={`${componentDisplayName(component)} · double-click to locate`}><Box className="size-3 shrink-0 text-muted-foreground" /><span className="truncate">{componentDisplayName(component)}</span></button>
                <button aria-label={`${visible ? "Hide" : "Show"} ${componentDisplayName(component)}`} title={visible ? "Hide object" : "Show object"} className="rounded p-1 text-muted-foreground hover:text-primary" onClick={() => changeGroup(new Set([component.id]), { visible: !visible })}>{visible ? <Eye className="size-3.5" /> : <EyeOff className="size-3.5" />}</button>
                <button aria-label={`${component.locked ? "Unlock" : "Lock"} ${componentDisplayName(component)}`} title={component.locked ? "Unlock object" : "Lock object"} className="rounded p-1 text-muted-foreground hover:text-primary" onClick={() => editor.updateComponent(component.id, { locked: !component.locked })}>{component.locked ? <Lock className="size-3.5 text-amber-500" /> : <Unlock className="size-3.5" />}</button>
              </div>; })}</div>}
            </section>;
          })}</div>}
        </section>;
      })}
    </div>
  </div>;
}



