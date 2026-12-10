"use client";

import { useMemo, useState, useEffect, useCallback, useRef } from "react";
import { Box, ChevronDown, Eye, EyeOff, Folder, FolderOpen, Layers3, Lock, ScanEye, Search, Unlock, X } from "lucide-react";

import { Input } from "@/components/ui/input";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelComponent } from "@/lib/types";
import {
  classifyComponentTier,
  componentDisplayName,
  ENGINEERING_TIER_LABELS,
  ENGINEERING_TIER_ORDER,
} from "@/lib/component-presentation";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export default function SceneLayersPanel({ editor, onClose }: { editor: EditableModelEditor; onClose?: () => void }) {
  const [query, setQuery] = useState("");
  const [filter,setFilter]=useState("all");
  const scope=`${editor.document?.project_id}:${editor.document?.scenario_id}`;
  const [isolation, setIsolation] = useState<{scope:string;values:Record<string,boolean>}|null>(null);
  const visibilityBeforeIsolation=isolation?.scope===scope?isolation.values:null;
  const setVisibilityBeforeIsolation=useCallback((values:Record<string,boolean>|null)=>setIsolation(values?{scope,values}:null),[scope]);
  const editsBlocked=!!(editor.inspectorPending||editor.loading||editor.saving||editor.platformPreview||editor.aiPreview||editor.comparison);
  const [rangeAnchor, setRangeAnchor] = useState<string | null>(null);
  const filterRef = useRef<HTMLDetailsElement>(null);
  const actionsRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const closeMenus = (target: EventTarget | null) => {
      if (filterRef.current?.open && (!target || !filterRef.current.contains(target as Node))) filterRef.current.open = false;
      if (actionsRef.current?.open && (!target || !actionsRef.current.contains(target as Node))) actionsRef.current.open = false;
    };
    const onPointerDown = (e: PointerEvent) => closeMenus(e.target);
    const onKeyDown = (e: KeyboardEvent) => { if (e.key === "Escape") closeMenus(null); };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => { document.removeEventListener("pointerdown", onPointerDown); document.removeEventListener("keydown", onKeyDown); };
  }, []);

  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [expandedFolders, setExpandedFolders] = useState<Record<string, boolean>>({});
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);
  const components = editor.document?.components;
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
      if(filter==='selected'&&!editor.selectedIds.includes(component.id)||filter==='hidden'&&component.visible||filter==='visible'&&!component.visible||filter==='locked'&&!component.locked)continue;
      if (!`${componentDisplayName(component)} ${component.id} ${component.category} ${JSON.stringify(component.metadata?.drawing_cad??{})}`.toLowerCase().includes(query.trim().toLowerCase())) continue;

      const group = result.get(component.category) ?? [];
      group.push(component);
      result.set(component.category, group);
    }
    return [...result.entries()].map(([category, items]) => [category, items.sort((a, b) => componentDisplayName(a).localeCompare(componentDisplayName(b), undefined, { numeric: true }))] as const);
  }, [components, query,filter,editor.selectedIds]);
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
    if(action==='restore'&&visibilityBeforeIsolation){editor.commit({...doc,components:doc.components.map(c=>({...c,visible:visibilityBeforeIsolation[c.id]??c.visible}))});setVisibilityBeforeIsolation(null);}
    if(action==='hide'){if(!visibilityBeforeIsolation)setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c=>[c.id,c.visible])));editor.commit({...doc,components:doc.components.map(c=>editor.selectedIds.includes(c.id)?{...c,visible:false}:c)});}
    if(action==='isolate'){if(!visibilityBeforeIsolation)setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c=>[c.id,c.visible])));editor.commit({...doc,components:doc.components.map(c=>({...c,visible:editor.selectedIds.includes(c.id)}))});}
  };window.addEventListener('geoai:layer-action',listener);return()=>window.removeEventListener('geoai:layer-action',listener);},[editor,visibilityBeforeIsolation,editsBlocked,setVisibilityBeforeIsolation]);
  if (!editor.document) return null;
  const doc = editor.document;
  const visibleCount = doc.components.filter(component => component.visible).length;
  const changeGroup = (ids: Set<string>, changes: Partial<EditableModelComponent>) => {
    if(editsBlocked)return;
    if (!doc.components.some(component => ids.has(component.id) && Object.entries(changes).some(([key, value]) => component[key as keyof EditableModelComponent] !== value))) return;
    if(changes.visible!==undefined&&!visibilityBeforeIsolation)setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(c=>[c.id,c.visible])));
    editor.commit({ ...doc, components: doc.components.map(component => ids.has(component.id) ? { ...component, ...changes } : component) });
  };
  const showAll = () => changeGroup(new Set(doc.components.map(component => component.id)), { visible: true });
  const isolate = (ids: Set<string>) => {
    if(editsBlocked)return;
    if (!visibilityBeforeIsolation) setVisibilityBeforeIsolation(Object.fromEntries(doc.components.map(component => [component.id, component.visible])));
    editor.commit({ ...doc, components: doc.components.map(component => ({ ...component, visible: ids.has(component.id) })) });
  };
  const restoreVisibility = () => {
    if(editsBlocked)return;
    if (!visibilityBeforeIsolation) return;
    editor.commit({ ...doc, components: doc.components.map(component => ({ ...component, visible: visibilityBeforeIsolation[component.id] ?? component.visible })) });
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
  const TIER_SHORT_LABELS: Record<typeof ENGINEERING_TIER_ORDER[number], string> = {
    subsurface_foundation: "01 Subsurface",
    primary_structural_core: "02 Core",
    internal_structural_detail: "03 Rebar & PT",
    decks_slabs: "04 Decks",
    outer_envelope_finishes: "05 Envelope",
  };
  const isolateTier = (tier: typeof ENGINEERING_TIER_ORDER[number]) => {
    const ids = new Set(doc.components.filter(c => classifyComponentTier(c) === tier).map(c => c.id));
    if (ids.size) isolate(ids);
  };

  return <div className="workspace-layer-explorer flex min-h-full flex-col" aria-label="Scene layer explorer">
    <div className="sticky top-0 z-10 shrink-0 border-b border-border bg-card">
      <header className="workspace-panel-heading flex items-center justify-between gap-2 px-2.5 py-2">
        <div className="flex items-center gap-2 min-w-0">
          <h2 className="text-sm font-semibold">Layers</h2>
          <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground">{visibleCount}/{doc.components.length}</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-pressed={xrayMode === "concrete"}
            title="Toggle X-Ray Concrete without editing saved geometry"
            onClick={() => setXrayMode(xrayMode === "concrete" ? "off" : "concrete")}
            className={cn(
              "flex min-h-7 items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors",
              xrayMode === "concrete"
                ? "border-primary bg-primary/15 text-primary"
                : "border-border bg-background text-muted-foreground hover:text-foreground",
            )}
          >
            <ScanEye className="size-3" aria-hidden="true" />
            <span>X-Ray</span>
          </button>
          {onClose && <button type="button" aria-label="Close inspector" onClick={onClose} className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-muted/60 hover:text-foreground"><X className="size-4" /></button>}
        </div>
      </header>
      <div className="workspace-layer-options space-y-2 px-2.5 py-2">
      {editsBlocked&&<p role="status" className="text-xs text-amber-600">Finish pending edits before changing layers.</p>}
      <div className="flex items-center gap-1.5">
        <div className="relative min-w-0 flex-1"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><Input aria-label="Search scene components" placeholder="Search layers…" value={query} onChange={event => setQuery(event.target.value)} className="h-7 border-border bg-background pl-8 pr-7 text-xs" />{query && <button aria-label="Clear layer search" onClick={() => setQuery("")} className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 text-muted-foreground"><X className="size-3" /></button>}</div>
        <details ref={filterRef} className="relative">
          <summary aria-label="Component filter" className="flex h-9 cursor-pointer list-none items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-2.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-muted/70">
            <span className="capitalize">{filter}</span>
            <ChevronDown className="size-3.5 text-muted-foreground" aria-hidden="true" />
          </summary>
          <div className="absolute right-0 top-full z-30 mt-1 w-32 rounded-lg border border-border bg-card p-1 shadow-xl">
            {(['all', 'selected', 'visible', 'hidden', 'locked'] as const).map(v => (
              <button
                key={v}
                type="button"
                aria-pressed={filter === v}
                onClick={event => { setFilter(v); event.currentTarget.closest("details")?.removeAttribute("open"); }}
                className={cn("flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-xs capitalize transition-colors", filter === v ? "bg-primary/10 font-semibold text-primary" : "text-foreground hover:bg-muted/60")}
              >
                <span>{v}</span>
                {filter === v && <span className="text-[10px]">✓</span>}
              </button>
            ))}
          </div>
        </details>
      </div>
      <div className="workspace-layer-actions flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px]"><button className="flex items-center gap-1 text-muted-foreground hover:text-primary" onClick={showAll}><Eye className="size-3" />Show all</button><button className="text-muted-foreground hover:text-primary" onClick={() => { setExpanded(Object.fromEntries(groups.map(([category]) => [category, true]))); setExpandedFolders(Object.fromEntries(folders.map(([folder]) => [folder, true]))); }}>Expand</button><button className="text-muted-foreground hover:text-primary" onClick={() => { setExpanded({}); setExpandedFolders({}); }}>Collapse</button><details ref={actionsRef} className="relative ml-auto"><summary className="cursor-pointer font-medium text-primary">Actions</summary><div className="absolute right-0 top-full z-20 mt-1.5 w-44 rounded-lg border border-border bg-card p-1 shadow-xl">{([
        ["Select matching", () => editor.selectMany(groups.flatMap(([, items]) => items.map(item => item.id)))],
        ["Clear selection", () => editor.selectMany([])],
        ["Show selected", () => changeGroup(new Set(editor.selectedIds), { visible: true })],
        ["Inspect selected", () => window.dispatchEvent(new Event("geoai:selection-inspect"))],
        ["Focus selected", () => window.dispatchEvent(new Event("geoai:fit-selection"))],
        ["Hide selected", () => changeGroup(new Set(editor.selectedIds), { visible: false })],
        ["Lock selected", () => changeGroup(new Set(editor.selectedIds), { locked: true })],
        ["Unlock selected", () => changeGroup(new Set(editor.selectedIds), { locked: false })],
        ["Isolate selected", () => isolate(new Set(editor.selectedIds))],
      ] as const).map(([label, action]) => <button key={label} disabled={label.endsWith("selected") && !editor.selectedIds.length} className="block w-full rounded px-2 py-1.5 text-left text-xs hover:bg-muted/60 disabled:opacity-35" onClick={event => { action(); event.currentTarget.closest("details")?.removeAttribute("open"); }}>{label}</button>)}</div></details></div>
      {visibilityBeforeIsolation && <button className="text-[11px] font-medium text-primary" onClick={restoreVisibility}>Restore previous visibility</button>}
      <div className="flex flex-wrap gap-1.5 text-[10px]" aria-label="Engineering layer presets">
        <button type="button" className="rounded-md border border-border bg-muted/40 px-1.5 py-0.5 text-muted-foreground hover:border-primary/40 hover:text-primary" onClick={hideEnvelope}>Hide Envelope</button>
        <button type="button" className="rounded-md border border-border bg-muted/40 px-1.5 py-0.5 text-muted-foreground hover:border-primary/40 hover:text-primary" onClick={isolateCore}>Isolate Structural Core</button>
        <button type="button" className="rounded-md border border-border bg-muted/40 px-1.5 py-0.5 text-muted-foreground hover:border-primary/40 hover:text-primary" onClick={isolateFoundationRebar}>Foundation + Rebar</button>
      </div>
      <div className="grid grid-cols-5 gap-1 text-[9.5px]" aria-label="5-Layer BIM quick isolate">
        {ENGINEERING_TIER_ORDER.map((tier) => {
          const tierItems = doc.components.filter(c => classifyComponentTier(c) === tier);
          const active = tierItems.length > 0 && tierItems.every(c => c.visible) && visibleCount === tierItems.length;
          return (
            <button
              key={tier}
              type="button"
              disabled={tierItems.length === 0 || editsBlocked}
              aria-pressed={active}
              title={`Isolate ${ENGINEERING_TIER_LABELS[tier]} (${tierItems.length})`}
              onClick={() => active ? showAll() : isolateTier(tier)}
              className={cn(
                "truncate rounded-md border px-1 py-1 text-center font-medium transition-colors disabled:opacity-35",
                active
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-border bg-background text-muted-foreground hover:border-primary/40 hover:text-foreground",
              )}
            >
              {TIER_SHORT_LABELS[tier]}
            </button>
          );
        })}
      </div>
      {editor.selectedIds.some(id=>!groups.some(([,items])=>items.some(c=>c.id===id)))&&<button className="text-[11px] text-primary" onClick={()=>{setQuery('');setFilter('selected');}}>Reveal selection · outside current filter</button>}
      {!!editor.selectedIds.length && <div className="flex items-center justify-between text-[11px] font-medium text-primary"><span>{editor.selectedIds.length} selected</span><button className="hover:underline" onClick={() => window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: editor.selectedIds[0] }))}>Locate</button></div>}
      </div>
    </div>
    <div className="workspace-layer-list flex-1 space-y-2 p-2.5">
      {groups.length === 0 && <div className="flex flex-col items-center gap-2 py-8 text-center"><Search className="size-6 text-muted-foreground" /><p className="text-xs text-muted-foreground">No matching components.</p><button className="text-xs text-primary" onClick={() => setQuery("")}>Clear search</button></div>}
      {folders.map(([folder, folderGroups]) => {
        const isOpen = query.trim().length > 0 || (expandedFolders[folder] ?? true);
        const folderIds = new Set(folderGroups.flatMap(([, items]) => items.map(item => item.id)));
        const folderHidden = folderGroups.flatMap(([, items]) => items).every(item => !item.visible);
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
            const allHidden = items.every(component => !component.visible);
            const allLocked = items.every(component => component.locked);
            return <section key={category} className="overflow-hidden rounded-lg border border-border bg-background" aria-label={`${category} layer`}>
              <div className="flex items-center gap-1 px-1.5 py-1">
                <button className="flex min-w-0 flex-1 items-center gap-1.5 text-left" aria-label={`${categoryOpen ? "Collapse" : "Expand"} ${category}`} aria-expanded={categoryOpen} onClick={() => setExpanded(previous => ({ ...previous, [category]: !categoryOpen }))}><ChevronDown className={cn("size-3 shrink-0 text-muted-foreground transition-transform", !categoryOpen && "-rotate-90")} /><span className="grid size-5 shrink-0 place-items-center rounded bg-muted/60"><Layers3 className="size-3" style={{ color: items[0]?.material.color }} /></span><span className="truncate text-xs font-medium capitalize">{category.replaceAll("_", " ")}</span><span className="ml-auto rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">{items.length}</span></button>
                <button aria-label={`${allHidden ? "Show" : "Hide"} ${category} layer`} title={`${allHidden ? "Show" : "Hide"} layer`} className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => changeGroup(ids, { visible: allHidden })}>{allHidden ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}</button>
                <button aria-label={`${allLocked ? "Unlock" : "Lock"} ${category} layer`} title={`${allLocked ? "Unlock" : "Lock"} layer`} className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => changeGroup(ids, { locked: !allLocked })}>{allLocked ? <Lock className="size-3.5 text-amber-500" /> : <Unlock className="size-3.5" />}</button>
                <button aria-label={`Isolate ${category} layer`} title="Isolate this layer" className="rounded p-1 text-muted-foreground hover:bg-muted/60 hover:text-primary" onClick={() => isolate(ids)}><ScanEye className="size-3.5" /></button>
              </div>
              {categoryOpen && <div className="space-y-0.5 border-t border-border p-1">{items.map(component => <div id={`layer-row-${component.id}`} key={component.id} className={cn("flex items-center gap-1 rounded-md px-1.5 py-0.5", editor.selectedIds.includes(component.id) ? "bg-primary/10 text-primary ring-1 ring-inset ring-primary/30" : "hover:bg-muted/50", !component.visible && "opacity-50")}>
                <button className="flex min-w-0 flex-1 items-center gap-1.5 py-1 text-left text-xs" aria-pressed={editor.selectedIds.includes(component.id)} onDoubleClick={() => window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: component.id }))} onClick={event => selectRow(component.id, event.shiftKey, event.ctrlKey || event.metaKey)} title={`${componentDisplayName(component)} · double-click to locate`}><Box className="size-3 shrink-0 text-muted-foreground" /><span className="truncate">{componentDisplayName(component)}</span></button>
                <button aria-label={`${component.visible ? "Hide" : "Show"} ${componentDisplayName(component)}`} title={component.visible ? "Hide object" : "Show object"} className="rounded p-1 text-muted-foreground hover:text-primary" onClick={() => changeGroup(new Set([component.id]), { visible: !component.visible })}>{component.visible ? <Eye className="size-3.5" /> : <EyeOff className="size-3.5" />}</button>
                <button aria-label={`${component.locked ? "Unlock" : "Lock"} ${componentDisplayName(component)}`} title={component.locked ? "Unlock object" : "Lock object"} className="rounded p-1 text-muted-foreground hover:text-primary" onClick={() => editor.updateComponent(component.id, { locked: !component.locked })}>{component.locked ? <Lock className="size-3.5 text-amber-500" /> : <Unlock className="size-3.5" />}</button>
              </div>)}</div>}
            </section>;
          })}</div>}
        </section>;
      })}
    </div>
  </div>;
}



