"use client";

import {
  Copy, Focus, RectangleHorizontal, MousePointer2, Move3D, Pentagon, Pencil, Redo2,
  RotateCw, Route, Ruler, Scale3D, Trash2, Undo2, Waypoints,
} from "lucide-react";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useEffect, useId, useState } from "react";
import { cn } from "@/lib/utils";
import { useProjectStore, type MapTool } from "@/stores/projectStore";

type RailItem = {
  id: string;
  label: string;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
  mapTool?: MapTool;
  editorTool?: "select" | "translate" | "rotate" | "scale";
};

const editTools: RailItem[] = [
  { id: "select", label: "Select object", hint: "Click to select and inspect · Ctrl to add · V", icon: MousePointer2, mapTool: "select", editorTool: "select" },
  { id: "move", label: "Move selection", hint: "Move selected objects · G · changes geometry; undo with Ctrl+Z", icon: Move3D, editorTool: "translate" },
  { id: "rotate", label: "Rotate selection", hint: "Rotate selected objects · R · review local/global axes", icon: RotateCw, editorTool: "rotate" },
  { id: "scale", label: "Scale selection", hint: "Scale selected objects · S · changes dimensions; engineering results may become stale", icon: Scale3D, editorTool: "scale" },
];

const surveyTools: RailItem[] = [
  { id: "rectangle", label: "Draw rectangular boundary", hint: "Draw a rectangular site boundary", icon: RectangleHorizontal, mapTool: "draw-rectangle" },
  { id: "boundary", label: "Draw site boundary", hint: "Draw a closed site boundary", icon: Pentagon, mapTool: "draw-polygon" },
  { id: "edit-boundary", label: "Edit site boundary", hint: "Drag existing boundary vertices", icon: Pencil, mapTool: "edit-boundary" },
  { id: "alignment", label: "Draw alignment", hint: "Draw a road or infrastructure centerline", icon: Route, mapTool: "draw-line" },
  { id: "edit-alignment", label: "Edit alignment", hint: "Drag existing alignment vertices", icon: Waypoints, mapTool: "edit-alignment" },
];

const measurements = [
  ["distance", "Distance", "Pick two points"],
  ["height", "Elevation", "Pick one surface point"],
  ["slope", "Slope", "Pick start and end"],
  ["area", "Area", "Pick polygon vertices"],
  ["clearance", "Clearance", "Pick two facing surfaces"],
] as const;

function RailButton({ item, active, onClick, disabled, disabledReason }: {
  item: RailItem; active?: boolean; onClick: () => void; disabled?: boolean; disabledReason?: string;
}) {
  const Icon = item.icon;
  const hintId = useId();
  const description = disabled && disabledReason ? `${item.label} · ${disabledReason}` : item.hint;
  return (
    <span title={description} className="block shrink-0">
      <button type="button" title={description} aria-label={item.label} aria-describedby={hintId} aria-pressed={active}
        disabled={disabled} onClick={onClick}
        className={cn("grid size-8 place-items-center rounded-lg border border-transparent bg-[#f8fafc] text-[#475569] transition-colors hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e] disabled:cursor-not-allowed disabled:opacity-35", active && "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e] shadow-[inset_2px_0_0_#0f766e]")}>
        <Icon className="size-4" />
      </button>
      <span id={hintId} className="sr-only">{description}</span>
    </span>
  );
}

export type WorkflowRailPhase = "site" | "model" | "edit" | "analysis" | "review" | "all";

export default function WorkspaceToolRail({ editor }: { editor: EditableModelEditor; workflowPhase?: WorkflowRailPhase }) {
  const [measureOpen, setMeasureOpen] = useState(false);
  const [surveyOpen, setSurveyOpen] = useState(false);
  const [coordInput, setCoordInput] = useState("");
  const [distInput, setDistInput] = useState("");
  const [bearingInput, setBearingInput] = useState("0");
  const [coordError, setCoordError] = useState<string | null>(null);
  const [navMode, setNavMode] = useState<"select" | "orbit">("orbit");
  const [presentationView, setPresentationView] = useState<"site" | "model">("site");
  useEffect(() => {
    const onNavMode = (event: Event) => {
      const next = (event as CustomEvent<"select" | "orbit" | "pan">).detail;
      if (next === "select" || next === "orbit") setNavMode(next);
    };
    const onPresentation = (event: Event) => {
      const next = (event as CustomEvent<string>).detail === "model" ? "model" : "site";
      setPresentationView(next);
      if (next === "model") setSurveyOpen(false);
    };
    window.addEventListener("geoai:navigation-mode", onNavMode);
    window.addEventListener("geoai:presentation-view", onPresentation);
    return () => {
      window.removeEventListener("geoai:navigation-mode", onNavMode);
      window.removeEventListener("geoai:presentation-view", onPresentation);
    };
  }, []);
  const phase = "all";
  const activeTool = useProjectStore(state => state.activeTool);
  const activateTool = useProjectStore(state => state.activateTool);
  const measureMode = useProjectStore(state => state.scene3dMeasureTool);
  const vertices = useProjectStore(state => state.drawVertices);
  const smoothAlignment = useProjectStore(state => state.smoothAlignment);
  const drawOrthoSnap = useProjectStore(state => state.drawOrthoSnap);
  const toggleDrawOrthoSnap = useProjectStore(state => state.toggleDrawOrthoSnap);
  const unit = useProjectStore(state => state.measureUnit);
  const boundary = useProjectStore(state => state.drawnBoundary ?? state.project?.boundary_geojson);
  const alignment = useProjectStore(state => state.drawnAlignment ?? state.project?.alignment_geojson);
  const hasEditableSelection = !editor.comparison && Boolean(editor.document?.components.some(component => editor.selectedIds.includes(component.id) && component.visible !== false && !component.locked && component.geometry?.kind !== "asset_instance"));
  const selectionHint = editor.comparison ? "Close revision comparison before editing" : editor.selectedIds.length ? "Select visible editable geometry; unlock locked objects first" : "Select an editable object first";
  const cadScaleBlocked = Boolean(editor.document?.components.some(c => editor.selectedIds.includes(c.id) && c.geometry?.kind === "cad_mesh"));
  const drawing = activeTool.startsWith("draw-") || activeTool.startsWith("edit-");
  const pendingSave = useProjectStore(state => state.pendingSave);
  const stepMeters = editor.snapMeters || 0.1;
  const siteHistoryUndo = useProjectStore(state => state.siteHistoryUndo);
  const siteHistoryRedo = useProjectStore(state => state.siteHistoryRedo);
  const undoSiteGeometry = useProjectStore(state => state.undoSiteGeometry);
  const redoSiteGeometry = useProjectStore(state => state.redoSiteGeometry);
  const canUndoAction = drawing ? (activeTool.startsWith("draw-") && vertices.length > 0) : (editor.canUndo || siteHistoryUndo.length > 0);
  const canRedoAction = !drawing && (editor.canRedo || siteHistoryRedo.length > 0);
  const handleUndo = () => {
    if (drawing) { if (activeTool.startsWith("draw-") && vertices.length > 0) useProjectStore.getState().popDrawVertex(); return; }
    if (editor.canUndo) editor.undo();
    else if (siteHistoryUndo.length > 0) undoSiteGeometry();
  };
  const handleRedo = () => {
    if (drawing) return;
    if (editor.canRedo) editor.redo();
    else if (siteHistoryRedo.length > 0) redoSiteGeometry();
  };

  const resetTools = () => {
    setMeasureOpen(false);
    setSurveyOpen(false);
    useProjectStore.getState().setScene3dMeasureTool("none");
    activateTool("select");
    editor.setTool("select");
  };
  const startMeasurement = () => {
    resetTools();
    useProjectStore.getState().setScene3dMeasureTool("distance");
    setMeasureOpen(true);
  };
  const frameView = () => {
    window.dispatchEvent(new CustomEvent(editor.selectedIds.length ? "geoai:locate-component" : "geoai:fit-project", { detail: editor.selectedIds[0] }));
  };

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const key = event.key.toLowerCase();
      if (key === "escape" && (document.activeElement instanceof HTMLCanvasElement || drawing && event.target instanceof HTMLElement && event.target.closest('[aria-label="Drawing tool options"]'))) { if (!useProjectStore.getState().geometrySaving) useProjectStore.getState().cancelDrawing(); resetTools(); return; }
      if (!(document.activeElement instanceof HTMLCanvasElement)) return;
      if (event.target instanceof HTMLElement && event.target.closest("input, textarea, select, [contenteditable]:not([contenteditable=false]), [role=dialog]")) return;
      if (event.ctrlKey || event.metaKey) {
        if (key === "z") {
          event.preventDefault();
          if (drawing) {
            if (!event.shiftKey && activeTool.startsWith("draw-")) useProjectStore.getState().popDrawVertex();
          } else if (event.shiftKey) editor.redo();
          else editor.undo();
        }
        return;
      }
      if (event.altKey || event.repeat) return;
      const mode = ({ v: "select", g: "translate", r: "rotate", s: "scale" } as const)[key as "v" | "g" | "r" | "s"];
      if (mode) {
        if (mode !== "select" && !hasEditableSelection || mode === "scale" && cadScaleBlocked) return;
        event.preventDefault(); resetTools(); editor.setTool(mode);
      }
      if (key === "delete" && hasEditableSelection && !drawing && measureMode === "none") { event.preventDefault(); editor.deleteSelected(); }
      if (key === "f") { event.preventDefault(); frameView(); }
      if (key === "m") { event.preventDefault(); startMeasurement(); }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  });

  const activate = (item: RailItem) => {
    if (item.id === "select") {
      const selectActive = measureMode === "none" && activeTool === "select" && editor.tool === "select" && navMode === "select";
      resetTools();
      const nextMode = selectActive ? "orbit" : "select";
      setNavMode(nextMode);
      window.dispatchEvent(new CustomEvent("geoai:navigation-mode", { detail: nextMode }));
      return;
    }
    resetTools();
    if (item.mapTool) { if (item.mapTool !== "select") window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "site" })); activateTool(item.mapTool); setSurveyOpen(item.mapTool !== "select"); }
    else if (item.editorTool) {
      setNavMode("select");
      window.dispatchEvent(new CustomEvent("geoai:navigation-mode", { detail: "select" }));
      editor.setTool(item.editorTool);
    }
  };

  useEffect(() => {
    const startDrawing = () => {
      setMeasureOpen(false);
      setSurveyOpen(true);
      useProjectStore.getState().setScene3dMeasureTool("none");
      activateTool("draw-polygon");
      editor.setTool("select");
    };
    window.addEventListener("geoai:open-drawing", startDrawing);
    return () => window.removeEventListener("geoai:open-drawing", startDrawing);
  }, [activateTool, editor]);

  const showEditTransforms = phase === "all" || phase === "model" || phase === "edit";
  const showSiteGroup = (phase === "all" || phase === "site") && presentationView !== "model";
  const showActionsGroup = phase === "all" || phase === "model" || phase === "edit";
  const showHistoryGroup = phase === "all" || phase === "site" || phase === "model" || phase === "edit" || phase === "review";
  const visibleEditTools = showEditTransforms ? editTools : [editTools[0]];

  return (
    <>
      <aside className="workspace-toolrail grid max-h-[calc(100%-68px)] w-[78px] grid-cols-2 content-start justify-items-center gap-1 overflow-y-auto rounded-xl border border-border bg-card/95 p-1.5 shadow-sm backdrop-blur-md" aria-label="Workspace tools" data-workflow-phase={phase}>
        <div role="group" aria-label="Object editing" className="col-span-2 grid grid-cols-2 gap-1"><span className="col-span-2 py-1 text-center text-[8px] uppercase tracking-wider text-muted-foreground">{showEditTransforms ? "Edit" : "Mode"}</span>
          {visibleEditTools.map(item => <RailButton key={item.id} item={item} onClick={() => activate(item)}
            active={measureMode === "none" && activeTool === "select" && item.editorTool === editor.tool && (item.id !== "select" || navMode === "select")}
            disabled={item.id !== "select" && !hasEditableSelection || item.id === "scale" && cadScaleBlocked} disabledReason={item.id === "scale" && cadScaleBlocked ? "CAD scaling requires reviewed parametric regeneration" : selectionHint} />)}
        </div>
        {showSiteGroup && <>
          <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
          <div role="group" aria-label="Site geometry" className="col-span-2 grid grid-cols-2 gap-1"><span className="col-span-2 py-1 text-center text-[8px] uppercase tracking-wider text-muted-foreground">Site</span>
            {surveyTools.map(item => <RailButton key={item.id} item={item} onClick={() => activate(item)} active={item.mapTool === activeTool}
              disabled={item.id === "edit-boundary" ? !boundary : item.id === "edit-alignment" ? !alignment : false}
              disabledReason={item.id === "edit-boundary" ? "Draw a site boundary first" : "Draw an alignment first"} />)}
          </div>
        </>}
        <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
        <span className="col-span-2 text-[8px] uppercase tracking-wider text-muted-foreground">View</span><RailButton item={{ id: "measure", label: "Measure", hint: "Measure distance, elevation, slope, area or clearance · M", icon: Ruler }} active={measureMode !== "none"}
          onClick={() => measureMode !== "none" ? resetTools() : startMeasurement()} />
        <RailButton item={{ id: "frame", label: editor.selectedIds.length ? "Frame selection" : "Fit project", hint: editor.selectedIds.length ? "Focus the selected object · F" : "Fit the project in view · F", icon: Focus }} onClick={frameView} />
        {showActionsGroup && <>
          <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
          <span className="col-span-2 text-[8px] uppercase tracking-wider text-muted-foreground">Actions</span><RailButton item={{ id: "duplicate", label: "Duplicate selection", hint: "Duplicate selected objects", icon: Copy }} onClick={editor.duplicateSelected} disabled={!hasEditableSelection} disabledReason={selectionHint} />
          <RailButton item={{ id: "delete", label: "Delete selection", hint: "Delete selected objects · Del", icon: Trash2 }} onClick={editor.deleteSelected} disabled={!hasEditableSelection} disabledReason={selectionHint} />
        </>}
        {showHistoryGroup && <>
          <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
          <RailButton item={{ id: "undo", label: "Undo", hint: "Undo edit · Ctrl / Cmd + Z", icon: Undo2 }} onClick={handleUndo} disabled={!canUndoAction} disabledReason={drawing ? "Place a vertex first" : "No edits to undo"} />
          <RailButton item={{ id: "redo", label: "Redo", hint: "Redo edit · Ctrl / Cmd + Shift + Z", icon: Redo2 }} onClick={handleRedo} disabled={!canRedoAction} disabledReason={drawing ? "Finish drawing before redoing edits" : "No edits to redo"} />
        </>}
      </aside>
      {surveyOpen && drawing && <div aria-label="Drawing tool options" className="absolute left-[88px] top-0 z-40 w-56 space-y-2 rounded-xl border border-border bg-card/95 p-3 shadow-lg backdrop-blur-md">
        <p className="text-xs font-semibold text-foreground">{surveyTools.find(item => item.mapTool === activeTool)?.label}</p>
        <p className="text-[11px] leading-snug text-foreground-secondary">{activeTool.startsWith("edit-") ? "Drag the white handles. Pan/zoom elsewhere. Enter finishes; Save boundary confirms." : activeTool === "draw-polygon" ? "Click corners, then click the blue first point to close. Enter also finishes; Save boundary confirms. Esc cancels." : activeTool === "draw-rectangle" ? "Click two opposite corners to complete the rectangle; then confirm Save boundary. Esc cancels." : "Click path points. Enter or Finish drawing completes the path. Esc cancels."}</p>
        <p className="text-[10px] text-muted-foreground">Approximate map positions · ground elevation unknown.</p>
        {activeTool === "draw-line" && <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-border bg-background-secondary px-2.5 py-1.5 text-[11px] text-foreground-secondary"><input type="checkbox" checked={smoothAlignment} onChange={event => useProjectStore.getState().setSmoothAlignment(event.target.checked)} />Smooth curve through points</label>}
        {!activeTool.startsWith("edit-") && activeTool !== "draw-rectangle" && <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-border bg-background-secondary px-2.5 py-1.5 text-[11px] text-foreground-secondary"><input type="checkbox" checked={drawOrthoSnap} onChange={toggleDrawOrthoSnap} />Snap 45° / 90° &amp; vertices</label>}
        {!activeTool.startsWith("edit-") && <div className="flex items-center justify-between text-[11px]"><span className="text-foreground-secondary">{vertices.length} vertices</span><button type="button" disabled={!vertices.length} className="font-medium text-primary disabled:opacity-35" onClick={() => useProjectStore.getState().popDrawVertex()}>Undo vertex</button></div>}
        {!activeTool.startsWith("edit-") && activeTool !== "draw-rectangle" && (
          <div className="space-y-1.5 rounded-lg border border-border bg-background-secondary/70 p-2">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">Exact vertex input</p>
            <form
              className="flex gap-1"
              onSubmit={(e) => {
                e.preventDefault();
                const parts = coordInput.split(/[,\s]+/).map((s) => Number(s.trim()));
                if (parts.length < 2 || !Number.isFinite(parts[0]) || !Number.isFinite(parts[1]) || Math.abs(parts[0]) > 90 || Math.abs(parts[1]) > 180) {
                  setCoordError("Enter lat, lng");
                  return;
                }
                setCoordError(null);
                useProjectStore.getState().pushDrawVertex([parts[1], parts[0]]);
                setCoordInput("");
              }}
            >
              <input
                type="text"
                aria-label="Exact latitude and longitude"
                placeholder="lat, lng"
                value={coordInput}
                onChange={(e) => { setCoordInput(e.target.value); setCoordError(null); }}
                className="min-w-0 flex-1 rounded border border-border bg-background px-1.5 py-1 text-[11px] text-foreground"
              />
              <button type="submit" className="rounded border border-border bg-card px-2 py-1 text-[11px] font-medium text-primary hover:bg-primary/10">Add</button>
            </form>
            {vertices.length > 0 && (
              <form
                className="flex items-center gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  const distanceM = Number(distInput);
                  const bearingDeg = Number(bearingInput);
                  if (!Number.isFinite(distanceM) || distanceM <= 0 || !Number.isFinite(bearingDeg)) {
                    setCoordError("Enter distance > 0 m");
                    return;
                  }
                  const last = vertices[vertices.length - 1];
                  const R = 6_378_137;
                  const lat1 = (last[1] * Math.PI) / 180;
                  const lng1 = (last[0] * Math.PI) / 180;
                  const brng = (bearingDeg * Math.PI) / 180;
                  const d = distanceM / R;
                  const lat2 = Math.asin(Math.sin(lat1) * Math.cos(d) + Math.cos(lat1) * Math.sin(d) * Math.cos(brng));
                  const lng2 = lng1 + Math.atan2(Math.sin(brng) * Math.sin(d) * Math.cos(lat1), Math.cos(d) - Math.sin(lat1) * Math.sin(lat2));
                  setCoordError(null);
                  useProjectStore.getState().pushDrawVertex([(lng2 * 180) / Math.PI, (lat2 * 180) / Math.PI]);
                  setDistInput("");
                }}
              >
                <input
                  type="number"
                  step="any"
                  aria-label="Distance in meters"
                  placeholder="Dist (m)"
                  value={distInput}
                  onChange={(e) => { setDistInput(e.target.value); setCoordError(null); }}
                  className="min-w-0 flex-1 rounded border border-border bg-background px-1.5 py-1 text-[11px] text-foreground"
                />
                <input
                  type="number"
                  step="any"
                  aria-label="Bearing in degrees"
                  placeholder="Brg°"
                  value={bearingInput}
                  onChange={(e) => { setBearingInput(e.target.value); setCoordError(null); }}
                  className="w-12 rounded border border-border bg-background px-1.5 py-1 text-[11px] text-foreground"
                />
                <button type="submit" className="rounded border border-border bg-card px-2 py-1 text-[11px] font-medium text-primary hover:bg-primary/10">+Seg</button>
              </form>
            )}
            {coordError && <p className="text-[10px] text-destructive">{coordError}</p>}
          </div>
        )}
        <button type="button" disabled={vertices.length < (activeTool === "draw-polygon" || activeTool === "edit-boundary" ? 3 : 2)} className="block w-full rounded-lg border border-primary/30 bg-info-muted px-2.5 py-1.5 text-xs font-semibold text-primary transition-colors hover:bg-primary/15 disabled:opacity-35" onClick={() => window.dispatchEvent(new CustomEvent("geoai:finish-drawing"))}>Finish drawing</button>
        <button type="button" className="text-[11px] text-muted-foreground hover:text-foreground" onClick={() => { useProjectStore.getState().cancelDrawing(); resetTools(); }}>Cancel drawing · Esc</button>
      </div>}
      {!drawing && !pendingSave && measureMode === "none" && editor.selectedIds.length > 0 && <div role="status" className="absolute left-20 top-3 z-40 w-64 space-y-1 rounded-lg border border-primary/25 bg-background-secondary px-3 py-2 text-xs">
        <p>{editor.selectedIds.length} selected · {editor.tool === "translate" ? "Move" : editor.tool}</p>
        <button className="text-primary" onClick={() => window.dispatchEvent(new Event("geoai:inspect-component"))}>Inspect selection</button>
        {hasEditableSelection ? <><p className="text-[10px]">Step {stepMeters} m · Esc cancels · Ctrl+Z undoes</p><div className="flex gap-2"><button onClick={() => editor.nudgeSelected(0, -stepMeters)} aria-label="Move west one step">E−</button><button onClick={() => editor.nudgeSelected(0, stepMeters)} aria-label="Move east one step">E+</button><button onClick={() => editor.nudgeSelected(1, stepMeters)} aria-label="Move north one step">N+</button></div></> : <p>Transforms unavailable: {selectionHint}.</p>}
        <button onClick={() => editor.select(null)}>Clear selection</button>
      </div>}
      {measureOpen && measureMode !== "none" && <div aria-label="Measurement tools" className="absolute left-20 top-44 z-40 w-52 space-y-1 rounded-sm border border-border bg-background-secondary p-2 shadow-xl">
        <div className="flex items-center justify-between px-2 py-1 text-xs"><strong>Measure</strong><button type="button" aria-label="Toggle measurement units" className="text-primary" onClick={() => useProjectStore.getState().toggleMeasureUnit()}>{unit}</button></div>
        {measurements.map(([mode, label, hint]) => <button type="button" key={mode} aria-pressed={measureMode === mode} className={cn("block w-full px-2 py-1.5 text-left text-xs hover:bg-primary/10", measureMode === mode && "bg-primary/10 text-primary")} onClick={() => { editor.setTool("select"); activateTool("select"); useProjectStore.getState().setScene3dMeasureTool(mode); }}>{label}<span className="mt-0.5 block text-[9px] text-muted-foreground">{hint}</span></button>)}
        <button type="button" className="block w-full px-2 py-2 text-left text-xs text-muted-foreground" onClick={resetTools}>Stop measuring · Esc</button>
      </div>}
    </>
  );
}



