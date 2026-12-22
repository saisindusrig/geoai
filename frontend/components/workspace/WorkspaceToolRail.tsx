"use client";

import {
  createLucideIcon, Activity, Building2, CopyPlus, Focus, Layers, MousePointer2, Move, Orbit, Pentagon, PenTool, Redo2,
  RotateCw, Route, Ruler, Scaling, Scan, Spline, Trash2, Undo2, Wind, X, type LucideIcon,
} from "lucide-react";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useEffect, useId, useState } from "react";
import { cn } from "@/lib/utils";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore, type MapTool } from "@/stores/projectStore";
import { useWorkspaceHistory } from "@/hooks/useWorkspaceHistory";
import { deleteWorkspaceSelection, selectWorkspaceDrawingTool, selectWorkspaceTool, workspaceEditActions } from "@/lib/workspace-edit-actions";
import { componentDisplayName } from "@/lib/component-presentation";
import WorkspaceControlHint from "./WorkspaceControlHint";

type RailItem = {
  id: string;
  label: string;
  hint: string;
  icon: LucideIcon;
  mapTool?: MapTool;
  editorTool?: "select" | "translate" | "rotate" | "scale";
};

const DrawRectangle = createLucideIcon("DrawRectangle", [
  ["path", { d: "M11 5H3v14h18v-7", key: "outline" }],
  ["path", { d: "M14 5h8m-4-4v8", key: "add" }],
]);

const DrawPolygon = createLucideIcon("DrawPolygon", [
  ["path", { d: "m12 4-9 7 3.5 9h11l3-7", key: "outline" }],
  ["path", { d: "M15 6h7m-3.5-3.5v7", key: "add" }],
]);

const EditBoundary = createLucideIcon("EditBoundary", [
  ["path", { d: "m10.4 5.2-5.8 4.6m-.8 3.1L6.5 20h11l2.7-7.1m-.8-3.1-5.8-4.6", key: "outline" }],
  ["circle", { cx: "12", cy: "4", r: "2", key: "top-anchor" }],
  ["circle", { cx: "3.4", cy: "11.4", r: "1.8", key: "left-anchor" }],
  ["circle", { cx: "20.6", cy: "11.4", r: "1.8", key: "right-anchor" }],
]);

const editTools: RailItem[] = [
  { id: "select", label: "Select object", hint: "Click to select · Drag to orbit · Shift-drag to box select · V", icon: MousePointer2, editorTool: "select" },
  { id: "move", label: "Move selection", hint: "Drag a colored arrow to reposition · G", icon: Move, editorTool: "translate" },
  { id: "rotate", label: "Rotate selection", hint: "Drag a colored ring to turn · R", icon: RotateCw, editorTool: "rotate" },
  { id: "scale", label: "Scale selection", hint: "Drag a colored handle to resize · S", icon: Scaling, editorTool: "scale" },
];

const surveyTools: RailItem[] = [
  { id: "rectangle", label: "Draw rectangular boundary", hint: "Click two opposite corners", icon: DrawRectangle, mapTool: "draw-rectangle" },
  { id: "boundary", label: "Draw site boundary", hint: "Place corners and click the first one to close", icon: DrawPolygon, mapTool: "draw-polygon" },
  { id: "edit-boundary", label: "Edit site boundary", hint: "Drag the boundary's corner handles", icon: EditBoundary, mapTool: "edit-boundary" },
  { id: "alignment", label: "Draw alignment", hint: "Click for a corner · Drag to curve · Enter to finish", icon: PenTool, mapTool: "draw-line" },
  { id: "edit-alignment", label: "Edit alignment", hint: "Drag the alignment's point handles", icon: Spline, mapTool: "edit-alignment" },
];

const measurements = [
  ["distance", "Distance", "Pick two points"],
  ["height", "Elevation", "Pick one surface point"],
  ["slope", "Slope", "Pick start and end"],
  ["area", "Area", "Pick polygon vertices"],
  ["clearance", "Vertical separation", "Pick two points to compare heights"],
] as const;

function RailButton({ item, active, onClick, disabled, disabledReason }: {
  item: RailItem; active?: boolean; onClick: () => void; disabled?: boolean; disabledReason?: string;
}) {
  const Icon = item.icon;
  const hintId = useId();
  const description = disabled && disabledReason ? disabledReason : item.hint;
  const title = `${item.label} · ${description}`;
  return (
    <WorkspaceControlHint label={title} side="right">
      <button type="button" title={title} aria-label={item.label} aria-describedby={hintId} aria-pressed={active} data-rail-tool={item.id}
        disabled={disabled} onClick={onClick}
        className={cn("grid size-8 place-items-center rounded-lg border border-transparent bg-[#f8fafc] text-[#475569] transition-colors hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 disabled:cursor-not-allowed disabled:opacity-35 dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-white/60 dark:hover:bg-white/10 dark:hover:text-white dark:focus-visible:outline-white/50", active && "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e] shadow-[inset_2px_0_0_#0f766e] dark:border-white/45 dark:bg-white/12 dark:text-white")}>
        <Icon className="size-5" strokeWidth={1.9} aria-hidden="true" />
      </button>
      <span id={hintId} className="sr-only">{description}</span>
    </WorkspaceControlHint>
  );
}

export type WorkflowRailPhase = "site" | "model" | "edit" | "analysis" | "review" | "all";

export default function WorkspaceToolRail({ editor }: { editor: EditableModelEditor; workflowPhase?: WorkflowRailPhase }) {
  const [measureOpen, setMeasureOpen] = useState(false);
  const [coordInput, setCoordInput] = useState("");
  const [vertexToEdit, setVertexToEdit] = useState(0);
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
    };
    window.addEventListener("geoai:navigation-mode", onNavMode);
    window.addEventListener("geoai:presentation-view", onPresentation);
    return () => {
      window.removeEventListener("geoai:navigation-mode", onNavMode);
      window.removeEventListener("geoai:presentation-view", onPresentation);
    };
  }, []);
  const phase = "all";
  const activeStudio = useProjectStore(state => state.activeStudio);
  const studioDef = STUDIO_REGISTRY[activeStudio];
  const activeTool = useProjectStore(state => state.activeTool);
  const activateTool = useProjectStore(state => state.activateTool);
  const measureMode = useProjectStore(state => state.scene3dMeasureTool);
  const vertices = useProjectStore(state => state.drawVertices);
  const drawingReady = useProjectStore(state => state.drawingReadyFor === state.activeTool);
  const drawOrthoSnap = useProjectStore(state => state.drawOrthoSnap);
  const toggleDrawOrthoSnap = useProjectStore(state => state.toggleDrawOrthoSnap);
  const unit = useProjectStore(state => state.measureUnit);
  const boundary = useProjectStore(state => state.drawnBoundary ?? state.project?.boundary_geojson);
  const alignment = useProjectStore(state => state.drawnAlignment ?? state.project?.alignment_geojson);
  const eligibility = workspaceEditActions(editor);
  const hasEditableSelection = !eligibility.transform;
  const drawing = activeTool.startsWith("draw-") || activeTool.startsWith("edit-");
  const drawingItem = surveyTools.find(item => item.mapTool === activeTool);
  const DrawingIcon = drawingItem?.icon ?? Pentagon;
  const editingVertices = activeTool.startsWith("edit-");
  const vertexIndex = Math.min(vertexToEdit, Math.max(0, vertices.length - 1));
  const history = useWorkspaceHistory(editor);

  const exitMeasurement = () => {
    setMeasureOpen(false);
    useProjectStore.getState().setScene3dMeasureTool("none");
  };
  const setEditMode = (mode: NonNullable<RailItem["editorTool"]>, navigation: "select" | "orbit" = "select") => {
    selectWorkspaceTool(editor, mode, navigation);
  };
  const startMeasurement = () => {
    if (!activateTool("select")) return;
    editor.setTool("select");
    useProjectStore.getState().setScene3dMeasureTool("distance");
    setMeasureOpen(true);
  };
  const frameView = () => {
    window.dispatchEvent(new Event(editor.selectedIds.length ? "geoai:fit-selection" : "geoai:fit-project"));
  };

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const key = event.key.toLowerCase();
      const toolOptionsFocused = event.target instanceof HTMLElement && event.target.closest('[aria-label="Drawing tool options"], [aria-label="Measurement tools"]');
      const railFocused = document.activeElement?.closest('[aria-label="Workspace tools"]');
      const canvasFocused = document.activeElement instanceof HTMLCanvasElement;
      if (key === "escape" && (canvasFocused || toolOptionsFocused || railFocused)) {
        if (drawing || measureMode !== "none" || editor.tool !== "select") {
          event.preventDefault();
          if (drawing) useProjectStore.getState().cancelDrawing();
          else if (measureMode !== "none") exitMeasurement();
          else setEditMode("select");
        }
        return;
      }
      if (event.target instanceof HTMLElement && event.target.closest("input, textarea, select, [contenteditable]:not([contenteditable=false]), [role=dialog]")) return;
      if (event.ctrlKey || event.metaKey) {
        if (!canvasFocused && !toolOptionsFocused && !railFocused) return;
        if (key === "z" || key === "y") {
          event.preventDefault();
          if (key === "y" || event.shiftKey) history.redo();
          else history.undo();
        }
        return;
      }
      if (!canvasFocused || event.altKey || event.repeat) return;
      const mode = ({ v: "select", g: "translate", r: "rotate", s: "scale" } as const)[key as "v" | "g" | "r" | "s"];
      if (mode) {
        if (mode !== "select" && eligibility.transform || mode === "scale" && eligibility.scale) return;
        event.preventDefault(); setEditMode(mode);
      }
      if (key === "delete" && !eligibility.delete && !drawing && measureMode === "none") { event.preventDefault(); deleteWorkspaceSelection(editor); }
      if (key === "f") { event.preventDefault(); frameView(); }
      if (key === "m") { event.preventDefault(); startMeasurement(); }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  });

  const activate = (item: RailItem) => {
    if (item.editorTool) setEditMode(item.editorTool);
    else if (item.mapTool) selectWorkspaceDrawingTool(editor, item.mapTool);
  };

  useEffect(() => {
    const startDrawing = () => {
      selectWorkspaceDrawingTool(editor, "draw-polygon");
    };
    window.addEventListener("geoai:open-drawing", startDrawing);
    return () => window.removeEventListener("geoai:open-drawing", startDrawing);
  }, [editor]);

  const showEditTransforms = phase === "all" || phase === "model" || phase === "edit";
  const showSiteGroup = (phase === "all" || phase === "site") && presentationView !== "model";
  const showActionsGroup = phase === "all" || phase === "model" || phase === "edit";
  const showHistoryGroup = phase === "all" || phase === "site" || phase === "model" || phase === "edit" || phase === "review";
  const visibleEditTools = showEditTransforms ? editTools : [editTools[0]];
  const studioIconMap: Record<string, LucideIcon> = {
    architecture: Building2,
    structural: Activity,
    mepf: Wind,
    civil: Route,
  };
  const StudioIcon = studioIconMap[activeStudio] ?? Layers;

  return (
    <>
      <aside className="workspace-toolrail pointer-events-auto grid w-[78px] grid-cols-2 content-start justify-items-center gap-1 overflow-y-auto rounded-xl border border-border bg-card/95 p-1.5 shadow-sm backdrop-blur-md" aria-label="Workspace tools" data-workflow-phase={phase} data-active-studio={activeStudio}>
        <div role="group" aria-label="Object editing" className="col-span-2 grid grid-cols-2 gap-1"><span className="col-span-2 py-1 text-center text-[8px] uppercase tracking-wider text-muted-foreground">{showEditTransforms ? "Edit" : "Mode"}</span>
          {visibleEditTools.map(item => <RailButton key={item.id} item={item} onClick={() => activate(item)}
            active={measureMode === "none" && activeTool === "select" && item.editorTool === editor.tool && (item.id !== "select" || navMode === "select")}
            disabled={item.id !== "select" && Boolean(item.id === "scale" ? eligibility.scale : eligibility.transform)} disabledReason={(item.id === "scale" ? eligibility.scale : eligibility.transform) ?? undefined} />)}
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
        <span className="col-span-2 text-[8px] uppercase tracking-wider text-muted-foreground">View</span>
        <RailButton item={{ id: "orbit", label: "Orbit view", hint: "Drag away from the handles to orbit without leaving the edit tool", icon: Orbit }}
          active={navMode === "orbit" && measureMode === "none" && activeTool === "select"} onClick={() => setEditMode(editor.tool, "orbit")} />
        <RailButton item={{ id: "frame", label: editor.selectedIds.length ? "Frame selection" : "Fit project", hint: editor.selectedIds.length ? "Center the selected objects in view · F" : "Show the entire project · F", icon: editor.selectedIds.length ? Focus : Scan }} onClick={frameView} />
        <RailButton item={{ id: "measure", label: "Measure", hint: "Measure distance, elevation, slope, plan area or vertical separation · M", icon: Ruler }} active={measureMode !== "none"}
          onClick={() => measureMode !== "none" ? exitMeasurement() : startMeasurement()} />
        {showActionsGroup && <>
          <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
          <span className="col-span-2 text-[8px] uppercase tracking-wider text-muted-foreground">Actions</span><RailButton item={{ id: "duplicate", label: "Duplicate selection", hint: "Create a copy beside the selection", icon: CopyPlus }} onClick={editor.duplicateSelected} disabled={Boolean(eligibility.duplicate)} disabledReason={eligibility.duplicate ?? undefined} />
          <RailButton item={{ id: "delete", label: "Delete selection", hint: "Delete selected objects · Del · Undo restores ordinary objects", icon: Trash2 }} onClick={() => deleteWorkspaceSelection(editor)} disabled={Boolean(eligibility.delete)} disabledReason={eligibility.delete ?? undefined} />
        </>}
        {showHistoryGroup && <>
          <span aria-hidden="true" className="col-span-2 my-1 h-px w-full bg-border" />
          <RailButton item={{ id: "undo", label: "Undo", hint: `Undo ${history.undoTarget === "vertex" ? "vertex" : history.undoTarget === "site" ? "site edit" : "model edit"} · Ctrl / Cmd + Z`, icon: Undo2 }} onClick={history.undo} disabled={!history.undoTarget} disabledReason={drawing ? "Finish editing or place a drawing vertex" : "No edits available to undo"} />
          <RailButton item={{ id: "redo", label: "Redo", hint: `Redo ${history.redoTarget === "site" ? "site edit" : "model edit"} · Ctrl / Cmd + Shift + Z`, icon: Redo2 }} onClick={history.redo} disabled={!history.redoTarget} disabledReason={drawing ? "Finish drawing before redoing edits" : "No edits available to redo"} />
        </>}
      </aside>
      <div
        role="region"
        aria-label={`${studioDef.label} studio tools`}
        className="workspace-toolrail pointer-events-auto mt-1.5 grid w-[78px] grid-cols-2 content-start justify-items-center gap-1 rounded-xl border border-border bg-card/95 p-1.5 shadow-sm backdrop-blur-md"
      >
        <span className="col-span-2 py-0.5 text-center text-[8px] font-semibold uppercase tracking-wider text-muted-foreground">
          {studioDef.shortLabel}
        </span>
        {studioDef.toolRailActions.slice(0, 2).map((act) => (
          <RailButton
            key={act.id}
            item={{
              id: act.id,
              label: act.label,
              hint: act.description,
              icon: StudioIcon,
            }}
            onClick={() => {
              if (act.id === "arch-sheets" || act.id === "struct-bmd") {
                const st = useProjectStore.getState();
                st.setViewportMode(st.viewportMode === "canvas_2d" ? "cad3d" : "split_2d_3d");
              } else {
                window.dispatchEvent(new Event("geoai:open-studio-inspector"));
              }
            }}
          />
        ))}
      </div>
      {showSiteGroup && drawing && <div aria-label="Drawing tool options" className="workspace-tool-options workspace-tool-card pointer-events-auto absolute z-40 w-64 space-y-2 overflow-y-auto rounded-xl border border-border bg-card p-3">
        <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <DrawingIcon size={16} className="text-primary" aria-hidden="true" />
          {drawingItem?.label}
        </p>
        <p className="text-xs leading-snug text-foreground-secondary">{activeTool.startsWith("edit-") ? `Drag the white handles, then finish the edit. Save ${activeTool === "edit-alignment" ? "alignment" : "boundary"} applies the draft.` : activeTool === "draw-polygon" ? "Add at least three vertices. Click the first point or Finish drawing to close the boundary." : activeTool === "draw-rectangle" ? `Add ${vertices.length ? "the opposite" : "the first"} corner on the map or enter its coordinates.` : activeTool === "draw-line" ? "Click for corners. Drag from an anchor to shape the curve. Press Enter to finish." : "Add at least two points in alignment order, then finish drawing."}</p>
        <p className="text-xs text-muted-foreground">Plan geometry only</p>
        {!activeTool.startsWith("edit-") && activeTool !== "draw-rectangle" && <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-border bg-background-secondary px-2.5 py-1.5 text-[11px] text-foreground-secondary"><input type="checkbox" checked={drawOrthoSnap} onChange={toggleDrawOrthoSnap} />Snap 45° / 90° &amp; vertices</label>}
        {!activeTool.startsWith("edit-") && <div className="flex items-center justify-between text-[11px]"><span className="text-foreground-secondary">{vertices.length} {vertices.length === 1 ? "vertex" : "vertices"}</span><button type="button" disabled={!vertices.length} className="font-medium text-primary disabled:opacity-35" onClick={() => useProjectStore.getState().popDrawVertex()}>Undo vertex</button></div>}
        {(!editingVertices || vertices.length > 0) && (
          <div className="space-y-1.5 rounded-lg border border-border bg-background-secondary/70 p-2">
            <p className="text-xs font-medium text-muted-foreground">Exact coordinates</p>
            {editingVertices && <div role="group" aria-label="Vertex to edit" className="flex items-center justify-between gap-2 text-xs">
              <button type="button" aria-label="Previous vertex" disabled={vertexIndex === 0} className="min-h-8 min-w-8 rounded border border-border disabled:opacity-40"
                onClick={() => { setVertexToEdit(vertexIndex - 1); setCoordInput(""); setCoordError(null); }}>←</button>
              <span role="status">Vertex {vertexIndex + 1} of {vertices.length}</span>
              <button type="button" aria-label="Next vertex" disabled={vertexIndex + 1 === vertices.length} className="min-h-8 min-w-8 rounded border border-border disabled:opacity-40"
                onClick={() => { setVertexToEdit(vertexIndex + 1); setCoordInput(""); setCoordError(null); }}>→</button>
            </div>}
            <form
              className="flex gap-1"
              onSubmit={(e) => {
                e.preventDefault();
                const fields = coordInput.trim().split(coordInput.includes(",") ? /\s*,\s*/ : /\s+/);
                const parts = fields.map(Number);
                if (fields.length !== 2 || fields.some(field => !field) || !parts.every(Number.isFinite) || Math.abs(parts[0]) > 90 || Math.abs(parts[1]) > 180) {
                  setCoordError("Enter exactly two values: latitude and longitude.");
                  return;
                }
                setCoordError(null);
                const point: [number, number] = [parts[1], parts[0]];
                const store = useProjectStore.getState();
                if (editingVertices) store.setDrawVertices(vertices.map((vertex, index) => index === vertexIndex ? point : vertex));
                else if (activeTool === "draw-rectangle" && vertices.length === 2) store.setDrawVertices([vertices[0], point]);
                else store.pushDrawVertex(point);
                setCoordInput("");
              }}
            >
              <input
                type="text"
                aria-label="Exact latitude and longitude"
                placeholder={editingVertices ? `${vertices[vertexIndex][1].toFixed(6)}, ${vertices[vertexIndex][0].toFixed(6)}` : "lat, lng"}
                value={coordInput}
                onChange={(e) => { setCoordInput(e.target.value); setCoordError(null); }}
                className="min-w-0 flex-1 rounded border border-border bg-background px-1.5 py-1 text-[11px] text-foreground"
              />
              <button type="submit" className="rounded border border-border bg-card px-2 py-1 text-[11px] font-medium text-primary hover:bg-primary/10">{editingVertices ? "Set vertex" : "Add"}</button>
            </form>
            {!editingVertices && vertices.length > 0 && activeTool !== "draw-rectangle" && (
              <form
                className="flex items-center gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  const distanceM = Number(distInput);
                  const bearingDeg = Number(bearingInput);
                  if (!Number.isFinite(distanceM) || distanceM <= 0 || !bearingInput.trim() || !Number.isFinite(bearingDeg)) {
                    setCoordError("Enter a positive distance and a bearing in degrees.");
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
                  useProjectStore.getState().pushDrawVertex([((lng2 * 180) / Math.PI + 540) % 360 - 180, (lat2 * 180) / Math.PI]);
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
            {coordError && <p role="alert" className="text-xs text-destructive">{coordError}</p>}
          </div>
        )}
        {!drawingReady && <p role="status" className="text-xs text-muted-foreground">Loading drawing controls…</p>}
        <button type="button" disabled={!drawingReady || vertices.length < (activeTool === "draw-polygon" || activeTool === "edit-boundary" ? 3 : 2)} className="block w-full rounded-lg border border-primary/30 bg-info-muted px-2.5 py-1.5 text-xs font-semibold text-primary transition-colors hover:bg-primary/15 disabled:opacity-35" onClick={() => window.dispatchEvent(new CustomEvent("geoai:finish-drawing"))}>Finish drawing</button>
        <button type="button" className="min-h-8 text-xs text-muted-foreground hover:text-foreground" onClick={() => { useProjectStore.getState().cancelDrawing(); setCoordError(null); }}>Cancel drawing · Esc</button>
      </div>}
      {!drawing && measureMode === "none" && editor.selectedIds.length > 0 && <section aria-label="Current selection" className="workspace-selection-tools workspace-tool-card pointer-events-auto absolute z-40 w-52 space-y-1 rounded-lg border border-border bg-card p-1.5 text-xs shadow-md">
        <div className="flex items-center gap-1">
          <button type="button" className="min-h-8 min-w-0 flex-1 truncate rounded-md px-1.5 text-left font-semibold text-foreground hover:bg-muted" title="Inspect selection" onClick={() => window.dispatchEvent(new Event("geoai:inspect-component"))}>{editor.selectedIds.length === 1 && editor.selected ? componentDisplayName(editor.selected) : `${editor.selectedIds.length} selected`}</button>
          {hasEditableSelection && editor.tool !== "select" && <select aria-label="Transform axes" title="Transform axes" className="h-8 rounded-md border border-border bg-card px-1 text-xs" value={editor.coordinateMode ?? "local"}
            onChange={event => editor.setCoordinateMode(event.target.value as "local" | "world")}>
            <option value="local">Local</option>
            <option value="world">World</option>
          </select>}
          <button type="button" className="grid size-8 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Clear selection" title="Clear selection" onClick={() => editor.select(null)}><X className="size-4" aria-hidden="true" /></button>
        </div>
        {!hasEditableSelection && <p className="px-1.5 pb-1 text-muted-foreground">{eligibility.transform}.</p>}
      </section>}
      {measureOpen && measureMode !== "none" && <div aria-label="Measurement tools" className="workspace-tool-options workspace-tool-card workspace-measure-options pointer-events-auto absolute z-40 w-52 space-y-1 overflow-y-auto rounded-xl border border-border bg-card p-2">
        <div className="flex items-center justify-between px-2 py-1 text-xs"><strong>Measure</strong><button type="button" aria-label="Toggle measurement units" className="text-primary" onClick={() => useProjectStore.getState().toggleMeasureUnit()}>{unit}</button></div>
        {measurements.map(([mode, label, hint]) => <button type="button" key={mode} aria-pressed={measureMode === mode} className={cn("block w-full rounded-md px-2 py-1.5 text-left text-xs hover:bg-violet-500/10", measureMode === mode && "bg-violet-500/10 font-semibold text-violet-700 dark:text-violet-300")} onClick={() => { editor.setTool("select"); activateTool("select"); useProjectStore.getState().setScene3dMeasureTool(mode); }}>{label}<span className="mt-0.5 block text-[10px] font-normal text-muted-foreground">{hint}</span></button>)}
        <button type="button" className="block w-full px-2 py-2 text-left text-xs text-muted-foreground" onClick={exitMeasurement}>Stop measuring · Esc</button>
      </div>}
    </>
  );
}



