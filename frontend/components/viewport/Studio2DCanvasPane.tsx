"use client";

import { createElement, useMemo, useState, type ReactNode } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Maximize2, RotateCcw, ZoomIn, ZoomOut, Layers } from "lucide-react";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import type { Studio2DViewKind, Studio2DViewPayload } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";
import { cn } from "@/lib/utils";

export interface Studio2DCanvasPaneProps {
  view?: Studio2DViewPayload | null;
  views?: Studio2DViewPayload[];
  onSelectViewKind?: (kind: Studio2DViewKind) => void;
  onSelectComponent?: (componentId: string | null) => void;
  onGenerateSheet?: (kind: Studio2DViewKind) => void;
  className?: string;
}

const ALLOWED_SVG_TAGS = new Set([
  "svg",
  "g",
  "path",
  "rect",
  "circle",
  "ellipse",
  "line",
  "polyline",
  "polygon",
  "text",
  "tspan",
]);

function parseInlineCssStyle(raw: string): Record<string, string> {
  const style: Record<string, string> = {};
  for (const decl of raw.split(";")) {
    const colonIdx = decl.indexOf(":");
    if (colonIdx <= 0) continue;
    const rawProp = decl.slice(0, colonIdx).trim().toLowerCase();
    const rawVal = decl.slice(colonIdx + 1).trim();
    if (!rawProp || !rawVal) continue;
    const valLower = rawVal.toLowerCase();
    if (valLower.includes("url(") || valLower.includes("expression(") || valLower.includes("javascript:")) {
      continue;
    }
    const camelProp = rawProp.replace(/-([a-z])/g, (_, ch: string) => ch.toUpperCase());
    style[camelProp] = rawVal;
  }
  return style;
}

function safeSvgNodeToReact(el: Element, key: string): ReactNode {
  const tag = el.tagName.toLowerCase();
  if (!ALLOWED_SVG_TAGS.has(tag)) return null;
  const props: Record<string, string | number | Record<string, string>> = { key };
  for (const attr of Array.from(el.attributes)) {
    const name = attr.name.toLowerCase();
    if (name.startsWith("on") || name === "href" || name === "xlink:href") continue;
    if (name === "style") {
      const parsed = parseInlineCssStyle(attr.value);
      if (Object.keys(parsed).length > 0) props.style = parsed;
    } else if (name === "class") props.className = attr.value;
    else if (name === "fill-opacity") props.fillOpacity = attr.value;
    else if (name === "stroke-opacity") props.strokeOpacity = attr.value;
    else if (name === "stroke-width") props.strokeWidth = attr.value;
    else if (name === "stroke-dasharray") props.strokeDasharray = attr.value;
    else if (name === "stroke-linecap") props.strokeLinecap = attr.value;
    else if (name === "stroke-linejoin") props.strokeLinejoin = attr.value;
    else if (name === "text-anchor") props.textAnchor = attr.value;
    else if (name === "dominant-baseline") props.dominantBaseline = attr.value;
    else if (name === "font-size") props.fontSize = attr.value;
    else if (name === "font-family") props.fontFamily = attr.value;
    else if (name === "font-weight") props.fontWeight = attr.value;
    else props[attr.name] = attr.value;
  }
  const children: ReactNode[] = [];
  el.childNodes.forEach((child, idx) => {
    if (child.nodeType === 3) {
      const txt = child.textContent;
      if (txt) children.push(txt);
    } else if (child.nodeType === 1) {
      const rendered = safeSvgNodeToReact(child as Element, `${key}-${idx}`);
      if (rendered) children.push(rendered);
    }
  });
  return createElement(tag, props, ...children);
}

function heatColor(t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  const r = Math.round(255 * Math.min(1, Math.max(0, clamped * 1.8)));
  const g = Math.round(255 * (1 - Math.abs(clamped - 0.5) * 1.6));
  const b = Math.round(255 * Math.min(1, Math.max(0, (1 - clamped) * 1.8)));
  return `rgb(${r}, ${Math.max(40, g)}, ${b})`;
}

export default function Studio2DCanvasPane({
  view: propView,
  views: propViews,
  onSelectViewKind,
  onSelectComponent,
  onGenerateSheet,
  className,
}: Studio2DCanvasPaneProps) {
  const deviceDarkMode = useDeviceDarkMode();
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const active2dViewKind = useProjectStore((s) => s.active2dViewKind);
  const setActive2dViewKind = useProjectStore((s) => s.setActive2dViewKind);
  const setActive2dView = useProjectStore((s) => s.setActive2dView);
  const storeActive2dView = useProjectStore((s) => s.active2dView);
  const studioResults = useProjectStore((s) => s.studioResults);
  const studioManifest = useProjectStore((s) => s.studioManifest);
  const dirtyDagNodes = useProjectStore((s) => s.dirtyDagNodes);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = useState<{ x: number; y: number } | null>(null);
  const [hiddenLayers, setHiddenLayers] = useState<Record<string, boolean>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const availableViews = useMemo(
    () => propViews ?? studioResults[activeStudio]?.views_2d ?? [],
    [propViews, studioResults, activeStudio],
  );

  const dagFallbackView = useMemo<Studio2DViewPayload | null>(() => {
    if (active2dViewKind !== "dag_graph" || !studioManifest?.dag_nodes?.length) return null;
    const byStudioOrder: Record<string, number> = {
      civil: 0,
      architecture: 1,
      structural: 2,
      mepf: 3,
    };
    const rowCounters: Record<string, number> = {};
    const nodes = studioManifest.dag_nodes.map((n) => {
      const col = byStudioOrder[n.studio] ?? 0;
      const row = rowCounters[n.studio] ?? 0;
      rowCounters[n.studio] = row + 1;
      return {
        id: n.node_id,
        label: n.node_id.replaceAll("_", " "),
        position: { x: col * 240, y: row * 72 },
        data: { studio: n.studio, dirty: dirtyDagNodes.includes(n.node_id) },
      };
    });
    const edges = studioManifest.dag_edges.map(([source, target], idx) => ({
      id: `dag-${idx}-${source}-${target}`,
      source,
      target,
    }));
    return {
      view_id: "multidiscipline-dag",
      studio_id: activeStudio,
      kind: "dag_graph",
      title: "24-Node Multidiscipline Dependency DAG",
      units: "graph",
      bounds: [0, 0, 1000, 600],
      graph: { nodes, edges },
    };
  }, [active2dViewKind, studioManifest, dirtyDagNodes, activeStudio]);

  const activeView = useMemo<Studio2DViewPayload | null>(() => {
    if (propView !== undefined) return propView;
    if (
      storeActive2dView &&
      storeActive2dView.studio_id === activeStudio &&
      storeActive2dView.kind === active2dViewKind
    ) {
      return storeActive2dView;
    }
    const matched = availableViews.find((v) => v.kind === active2dViewKind);
    if (matched) return matched;
    if (dagFallbackView) return dagFallbackView;
    if (active2dViewKind) return null;
    if (storeActive2dView && storeActive2dView.studio_id === activeStudio) {
      return storeActive2dView;
    }
    return availableViews[0] ?? null;
  }, [propView, availableViews, active2dViewKind, dagFallbackView, storeActive2dView, activeStudio]);

  const effectiveKind = activeView?.kind ?? active2dViewKind;

  const flowData = useMemo<{ nodes: Node[]; edges: Edge[] } | null>(() => {
    if (!activeView?.graph?.nodes?.length) return null;
    const nodes: Node[] = activeView.graph.nodes.map((n) => {
      const isDirty = Boolean(n.data?.dirty) || dirtyDagNodes.includes(n.id);
      const isSel = selectedId === n.id;
      return {
        id: n.id,
        type: n.type === "input" || n.type === "output" ? n.type : undefined,
        position: n.position ?? { x: 0, y: 0 },
        data: { label: n.label, ...n.data },
        style: {
          border: isSel
            ? deviceDarkMode
              ? "2px solid #FFFFFF"
              : "2px solid #0f766e"
            : isDirty
              ? deviceDarkMode
                ? "2px solid #F5B94A"
                : "2px solid #d97706"
              : deviceDarkMode
                ? "1px solid #4A505A"
                : "1px solid #cbd5e1",
          borderRadius: 8,
          padding: "6px 10px",
          fontSize: 11,
          fontWeight: 600,
          background: isDirty
            ? deviceDarkMode
              ? "#332714"
              : "#fffbeb"
            : deviceDarkMode
              ? "#25272B"
              : "#ffffff",
          color: deviceDarkMode ? "#F1F2F4" : "#0f172a",
        },
      };
    });
    const edges: Edge[] = (activeView.graph.edges ?? []).map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label,
      animated: Boolean(e.data?.animated),
      style: { stroke: deviceDarkMode ? "#B8C0CC" : "#475569", strokeWidth: 1.5 },
    }));
    return { nodes, edges };
  }, [activeView, dirtyDagNodes, selectedId, deviceDarkMode]);

  const parsedInlineSvg = useMemo<ReactNode | null>(() => {
    if (!activeView?.svg || activeView.layers?.length || activeView.series?.length || activeView.scalar_grid) {
      return null;
    }
    if (typeof DOMParser === "undefined") return null;
    try {
      const doc = new DOMParser().parseFromString(activeView.svg, "image/svg+xml");
      const root = doc.documentElement;
      if (!root || root.tagName.toLowerCase() !== "svg") return null;
      return safeSvgNodeToReact(root, "parsed-svg");
    } catch {
      return null;
    }
  }, [activeView]);

  const [minX, minY, maxX, maxY] = activeView?.bounds ?? [0, 0, 100, 60];
  const isYUp = activeView?.coord_system === "y_up";
  const spanX = Math.max(1e-3, maxX - minX);
  const spanY = Math.max(1e-3, maxY - minY);
  const padX = spanX * 0.08;
  const padY = spanY * 0.08;
  const vbX = minX - padX;
  const vbY = isYUp ? -(maxY + padY) : minY - padY;
  const vbW = spanX + 2 * padX;
  const vbH = spanY + 2 * padY;

  const handleSelectTab = (tab: { kind: Studio2DViewKind; view: Studio2DViewPayload | null }) => {
    if (onSelectViewKind) {
      onSelectViewKind(tab.kind);
    } else {
      setActive2dView(tab.view);
      setActive2dViewKind(tab.kind);
    }
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const handleSelectElement = (id: string | null) => {
    setSelectedId(id);
    onSelectComponent?.(id);
  };

  const viewTabs = useMemo(() => {
    const supportedLabels = new Map(studioDef.supported2DViews.map((v) => [v.kind, v.label]));
    const kindCounts = new Map<Studio2DViewKind, number>();
    for (const v of availableViews) {
      kindCounts.set(v.kind, (kindCounts.get(v.kind) ?? 0) + 1);
    }
    if (
      storeActive2dView &&
      storeActive2dView.studio_id === activeStudio &&
      !availableViews.some((v) => v.view_id === storeActive2dView.view_id)
    ) {
      kindCounts.set(
        storeActive2dView.kind,
        (kindCounts.get(storeActive2dView.kind) ?? 0) + 1,
      );
    }

    const tabs: Array<{
      key: string;
      kind: Studio2DViewKind;
      label: string;
      view: Studio2DViewPayload | null;
    }> = [];
    const coveredKinds = new Set<Studio2DViewKind>();
    const seenIds = new Set<string>();

    for (const v of availableViews) {
      if (seenIds.has(v.view_id)) continue;
      seenIds.add(v.view_id);
      coveredKinds.add(v.kind);
      const count = kindCounts.get(v.kind) ?? 1;
      const label = count === 1 ? (supportedLabels.get(v.kind) ?? v.title) : v.title;
      tabs.push({ key: v.view_id, kind: v.kind, label, view: v });
    }

    if (
      storeActive2dView &&
      storeActive2dView.studio_id === activeStudio &&
      !seenIds.has(storeActive2dView.view_id)
    ) {
      seenIds.add(storeActive2dView.view_id);
      coveredKinds.add(storeActive2dView.kind);
      tabs.push({
        key: storeActive2dView.view_id,
        kind: storeActive2dView.kind,
        label: storeActive2dView.title,
        view: storeActive2dView,
      });
    }

    for (const item of studioDef.supported2DViews) {
      if (!coveredKinds.has(item.kind)) {
        coveredKinds.add(item.kind);
        tabs.push({
          key: `kind:${item.kind}`,
          kind: item.kind,
          label: item.label,
          view: null,
        });
      }
    }

    if (activeView && !seenIds.has(activeView.view_id) && !tabs.some((t) => t.kind === activeView.kind && !t.view)) {
      tabs.push({
        key: activeView.view_id,
        kind: activeView.kind,
        label: activeView.title,
        view: activeView,
      });
    }

    return tabs;
  }, [studioDef, availableViews, storeActive2dView, activeStudio, activeView]);

  const scalarRange = useMemo(() => {
    const vals = activeView?.scalar_grid?.values ?? [];
    if (!vals.length) return { min: 0, max: 1 };
    let min = Infinity;
    let max = -Infinity;
    for (const v of vals) {
      if (Number.isFinite(v)) {
        if (v < min) min = v;
        if (v > max) max = v;
      }
    }
    if (!Number.isFinite(min) || !Number.isFinite(max) || min === max) {
      return { min: 0, max: 1 };
    }
    return { min, max };
  }, [activeView?.scalar_grid]);

  return (
    <section
      data-testid="studio-2d-canvas-pane"
      data-coord-system={activeView?.coord_system ?? "y_down"}
      aria-label={activeView?.title || "2D Engineering Sheet"}
      className={cn(
        "flex h-full min-h-[300px] w-full flex-col overflow-hidden bg-white text-slate-900 dark:bg-[#25272B] dark:text-[#F1F2F4]",
        className,
      )}
    >
      {/* 2D Sheet Header & Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="2D sheet views">
          {viewTabs.map((tab) => {
            const active = tab.view
              ? activeView?.view_id === tab.view.view_id
              : effectiveKind === tab.kind;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => handleSelectTab(tab)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors",
                  active
                    ? "bg-teal-700 text-white shadow-xs dark:bg-white dark:text-[#18191C]"
                    : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-teal-50 hover:text-teal-800 dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:bg-white/10 dark:hover:text-white",
                )}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {activeView && !flowData && (
          <div className="flex items-center gap-1 text-[11px]">
            <span className="mr-1 rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-[#2E3137]/70 dark:text-[#B8C0CC]">
              {activeView.units}
            </span>
            <button
              type="button"
              aria-label="Zoom in 2D sheet"
              onClick={() => setZoom((z) => Math.min(8, Number((z * 1.25).toFixed(2))))}
              className="rounded border border-slate-200 bg-white p-1 text-slate-600 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
            >
              <ZoomIn className="size-3.5" />
            </button>
            <button
              type="button"
              aria-label="Zoom out 2D sheet"
              onClick={() => setZoom((z) => Math.max(0.25, Number((z / 1.25).toFixed(2))))}
              className="rounded border border-slate-200 bg-white p-1 text-slate-600 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
            >
              <ZoomOut className="size-3.5" />
            </button>
            <button
              type="button"
              aria-label="Reset 2D sheet view"
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              className="rounded border border-slate-200 bg-white p-1 text-slate-600 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
            >
              <RotateCcw className="size-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Main 2D Body */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {!activeView ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-xs text-slate-500 dark:text-[#B8C0CC]">
            <Maximize2 className="size-6 text-slate-400 dark:text-[#94A3B8]" />
            <p className="font-semibold text-slate-700 dark:text-[#D1D5DB]">
              No {studioDef.label} 2D sheet generated yet
            </p>
            <p className="max-w-sm">
              Run the {studioDef.label} Studio solver from the inspector to generate interactive plans,
              diagrams, SLDs, profiles, and geotech meshes.
            </p>
            {onGenerateSheet && (
              <button
                type="button"
                onClick={() => onGenerateSheet(active2dViewKind)}
                className="mt-1 rounded-md bg-teal-700 px-3 py-1.5 text-xs font-medium text-white shadow-xs transition-colors hover:bg-teal-800 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                Generate Sheet
              </button>
            )}
          </div>
        ) : flowData ? (
          <div data-testid="xyflow-canvas" className="h-full min-h-[280px] w-full flex-1 bg-slate-50 dark:bg-[#18191C]">
            <ReactFlow
              className={deviceDarkMode ? "dark" : undefined}
              nodes={flowData.nodes}
              edges={flowData.edges}
              fitView
              onNodeClick={(_event, node) => handleSelectElement(node.id)}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={16} size={1} color={deviceDarkMode ? "#383C44" : "#e2e8f0"} />
              <Controls
                style={
                  deviceDarkMode
                    ? { backgroundColor: "#25272B", borderColor: "#383C44", color: "#F1F2F4" }
                    : undefined
                }
              />
              <MiniMap
                pannable
                zoomable
                bgColor={deviceDarkMode ? "#1E2024" : undefined}
                maskColor={deviceDarkMode ? "rgba(24, 25, 28, 0.72)" : undefined}
                nodeColor={deviceDarkMode ? "#4A505A" : undefined}
              />
            </ReactFlow>
          </div>
        ) : (
          <div className="relative flex flex-1 overflow-hidden bg-white dark:bg-[#25272B]">
            {/* Layer visibility sidebar when multiple layers exist */}
            {activeView.layers && activeView.layers.length > 0 && (
              <div className="z-10 w-44 shrink-0 overflow-y-auto border-r border-slate-200 bg-slate-50/90 p-2 text-[11px] dark:border-[#383C44] dark:bg-[#18191C]/90">
                <div className="mb-1.5 flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
                  <Layers className="size-3.5 text-teal-700 dark:text-white" />
                  <span>Layers</span>
                </div>
                <div className="space-y-1">
                  {activeView.layers.map((layer) => {
                    const hidden = Boolean(hiddenLayers[layer.id]);
                    return (
                      <label
                        key={layer.id}
                        className="flex cursor-pointer items-center gap-1.5 rounded px-1.5 py-1 hover:bg-white dark:hover:bg-[#2E3137]"
                      >
                        <input
                          type="checkbox"
                          checked={!hidden}
                          onChange={() =>
                            setHiddenLayers((prev) => ({
                              ...prev,
                              [layer.id]: !prev[layer.id],
                            }))
                          }
                        />
                        <span
                          className="size-2.5 shrink-0 rounded-xs"
                          style={{ backgroundColor: layer.color || "#334155" }}
                        />
                        <span className="truncate text-slate-700 dark:text-[#D1D5DB]">{layer.label}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Vector SVG Canvas */}
            <div
              className="relative flex-1 cursor-grab overflow-hidden active:cursor-grabbing"
              onWheel={(e) => {
                e.preventDefault();
                const factor = e.deltaY < 0 ? 1.12 : 0.89;
                setZoom((z) => Math.max(0.25, Math.min(8, Number((z * factor).toFixed(3)))));
              }}
              onPointerDown={(e) => {
                setDragging({ x: e.clientX - pan.x, y: e.clientY - pan.y });
              }}
              onPointerMove={(e) => {
                if (!dragging) return;
                setPan({ x: e.clientX - dragging.x, y: e.clientY - dragging.y });
              }}
              onPointerUp={() => setDragging(null)}
              onPointerLeave={() => setDragging(null)}
            >
              <div className="pointer-events-none absolute left-3 top-2 z-10 rounded bg-white/90 px-2 py-0.5 text-[11px] font-semibold text-slate-800 shadow-xs ring-1 ring-slate-200 dark:bg-[#25272B]/90 dark:text-[#F1F2F4] dark:ring-[#383C44]">
                {activeView.title}
              </div>

              {parsedInlineSvg ? (
                <div
                  className="flex h-full w-full items-center justify-center p-4"
                  style={{
                    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                    transformOrigin: "center center",
                  }}
                >
                  {parsedInlineSvg}
                </div>
              ) : (
                <svg
                  role="img"
                  aria-label={activeView.title}
                  viewBox={`${vbX} ${vbY} ${vbW} ${vbH}`}
                  className="h-full w-full select-none"
                  style={{
                    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                    transformOrigin: "center center",
                  }}
                >
                  {/* Scalar grid heatmap (e.g., PLAXIS geotech mesh / CFD temperature) */}
                  {activeView.scalar_grid &&
                    activeView.scalar_grid.nx > 0 &&
                    activeView.scalar_grid.ny > 0 &&
                    (() => {
                      const g = activeView.scalar_grid!;
                      const cellW = (g.x_max - g.x_min) / g.nx;
                      const cellH = (g.y_max - g.y_min) / g.ny;
                      const denom = Math.max(1e-9, scalarRange.max - scalarRange.min);
                      const rects: ReactNode[] = [];
                      for (let r = 0; r < g.ny; r++) {
                        for (let c = 0; c < g.nx; c++) {
                          const val = g.values[r * g.nx + c] ?? scalarRange.min;
                          const norm = (val - scalarRange.min) / denom;
                          rects.push(
                            <rect
                              key={`cell-${r}-${c}`}
                              x={g.x_min + c * cellW}
                              y={g.y_min + r * cellH}
                              width={cellW}
                              height={cellH}
                              fill={heatColor(norm)}
                              fillOpacity={0.78}
                              stroke="#ffffff"
                              strokeWidth={Math.min(cellW, cellH) * 0.04}
                            />,
                          );
                        }
                      }
                      return (
                        <g
                          data-testid="scalar-grid-layer"
                          transform={isYUp ? "scale(1,-1)" : undefined}
                        >
                          {rects}
                        </g>
                      );
                    })()}

                  {/* Vector CAD / Plan / Section / Cross-Section Layers */}
                  {activeView.layers
                    ?.filter((layer) => !hiddenLayers[layer.id])
                    .map((layer) => {
                      const geomNodes: ReactNode[] = [];
                      const labelNodes: ReactNode[] = [];

                      layer.primitives.forEach((prim, idx) => {
                        const kind = String(prim.type ?? prim.kind ?? "rect");
                        const compId =
                          typeof prim.component_id === "string" ? prim.component_id : null;
                        const isSel = Boolean(compId && selectedId === compId);
                        const stroke = isSel
                          ? "#0f766e"
                          : String(prim.color ?? layer.color ?? "#0f172a");
                        const fill = typeof prim.fill === "string" ? prim.fill : "none";
                        const strokeWidth = isSel
                          ? Math.max(spanX, spanY) * 0.008
                          : Math.max(spanX, spanY) * 0.0035;
                        const onClick = compId
                          ? (ev: React.MouseEvent) => {
                              ev.stopPropagation();
                              handleSelectElement(compId);
                            }
                          : undefined;

                        if (kind === "rect") {
                          geomNodes.push(
                            <rect
                              key={`${layer.id}-${idx}`}
                              x={Number(prim.x ?? 0)}
                              y={Number(prim.y ?? 0)}
                              width={Math.max(0.01, Number(prim.w ?? prim.width ?? 1))}
                              height={Math.max(0.01, Number(prim.h ?? prim.height ?? 1))}
                              stroke={stroke}
                              fill={fill}
                              strokeWidth={strokeWidth}
                              className={compId ? "cursor-pointer" : undefined}
                              onClick={onClick}
                            />,
                          );
                          return;
                        }
                        if (kind === "circle") {
                          geomNodes.push(
                            <circle
                              key={`${layer.id}-${idx}`}
                              cx={Number(prim.cx ?? prim.x ?? 0)}
                              cy={Number(prim.cy ?? prim.y ?? 0)}
                              r={Math.max(0.01, Number(prim.r ?? 0.5))}
                              stroke={stroke}
                              fill={fill}
                              strokeWidth={strokeWidth}
                              className={compId ? "cursor-pointer" : undefined}
                              onClick={onClick}
                            />,
                          );
                          return;
                        }
                        if (kind === "polygon" && Array.isArray(prim.points)) {
                          const pts = (prim.points as Array<[number, number]>)
                            .map((p) => `${p[0]},${p[1]}`)
                            .join(" ");
                          geomNodes.push(
                            <polygon
                              key={`${layer.id}-${idx}`}
                              points={pts}
                              stroke={stroke}
                              fill={fill}
                              fillOpacity={fill === "none" ? 0 : 0.25}
                              strokeWidth={strokeWidth}
                              className={compId ? "cursor-pointer" : undefined}
                              onClick={onClick}
                            />,
                          );
                          return;
                        }
                        if (kind === "polyline" && Array.isArray(prim.points)) {
                          const pts = (prim.points as Array<[number, number]>)
                            .map((p) => `${p[0]},${p[1]}`)
                            .join(" ");
                          geomNodes.push(
                            <polyline
                              key={`${layer.id}-${idx}`}
                              points={pts}
                              stroke={stroke}
                              fill="none"
                              strokeWidth={strokeWidth}
                              className={compId ? "cursor-pointer" : undefined}
                              onClick={onClick}
                            />,
                          );
                          return;
                        }
                        if (kind === "line") {
                          geomNodes.push(
                            <line
                              key={`${layer.id}-${idx}`}
                              x1={Number(prim.x1 ?? 0)}
                              y1={Number(prim.y1 ?? 0)}
                              x2={Number(prim.x2 ?? 0)}
                              y2={Number(prim.y2 ?? 0)}
                              stroke={stroke}
                              strokeWidth={strokeWidth}
                            />,
                          );
                          return;
                        }
                        if (kind === "dimension") {
                          const x1 = Number(prim.x1 ?? 0);
                          const y1 = Number(prim.y1 ?? 0);
                          const x2 = Number(prim.x2 ?? 0);
                          const y2 = Number(prim.y2 ?? 0);
                          geomNodes.push(
                            <line
                              key={`${layer.id}-${idx}-line`}
                              x1={x1}
                              y1={y1}
                              x2={x2}
                              y2={y2}
                              stroke={stroke}
                              strokeDasharray="0.4 0.3"
                              strokeWidth={strokeWidth}
                            />,
                          );
                          if (typeof prim.label === "string") {
                            const midX = (x1 + x2) / 2;
                            const midY = (y1 + y2) / 2;
                            const offsetX = Number(prim.text_offset_x ?? 0);
                            const offsetY = Number(prim.text_offset_y ?? prim.text_offset ?? 0);
                            const labelX = midX + offsetX;
                            const rawY = midY + offsetY;
                            const labelY = isYUp ? -rawY : rawY;
                            const rawRot =
                              typeof prim.rotation === "number" && Number.isFinite(prim.rotation)
                                ? prim.rotation
                                : 0;
                            const rotDeg = isYUp ? -rawRot : rawRot;
                            labelNodes.push(
                              <text
                                key={`${layer.id}-${idx}-label`}
                                x={labelX}
                                y={labelY}
                                fill="#334155"
                                stroke="none"
                                fontSize={Math.max(spanX, spanY) * 0.024}
                                textAnchor="middle"
                                transform={rotDeg ? `rotate(${rotDeg} ${labelX} ${labelY})` : undefined}
                              >
                                {prim.label}
                              </text>,
                            );
                          }
                          return;
                        }
                        if (kind === "text") {
                          const rawX = Number(prim.x ?? 0);
                          const rawY = Number(prim.y ?? 0);
                          const labelX = rawX;
                          const labelY = isYUp ? -rawY : rawY;
                          const rawRot =
                            typeof prim.rotation === "number" && Number.isFinite(prim.rotation)
                              ? prim.rotation
                              : 0;
                          const rotDeg = isYUp ? -rawRot : rawRot;
                          const anchor: "start" | "middle" | "end" | "inherit" =
                            prim.anchor === "start" ||
                            prim.anchor === "end" ||
                            prim.anchor === "inherit"
                              ? prim.anchor
                              : "middle";
                          labelNodes.push(
                            <text
                              key={`${layer.id}-${idx}`}
                              x={labelX}
                              y={labelY}
                              fill={stroke}
                              stroke="none"
                              fontSize={Math.max(spanX, spanY) * 0.026}
                              textAnchor={anchor}
                              transform={rotDeg ? `rotate(${rotDeg} ${labelX} ${labelY})` : undefined}
                            >
                              {String(prim.text ?? prim.label ?? "")}
                            </text>,
                          );
                        }
                      });

                      return (
                        <g key={layer.id} stroke={layer.color || "#0f172a"} fill="none">
                          <g transform={isYUp ? "scale(1,-1)" : undefined}>{geomNodes}</g>
                          {labelNodes}
                        </g>
                      );
                    })}

                  {/* Engineering Curve Series (BMD / SFD / Alignment Profile / Mass-Haul) */}
                  {activeView.series && activeView.series.length > 0 && (
                    <g>
                      {minY <= 0 && maxY >= 0 && (
                        <line
                          x1={minX}
                          y1={isYUp ? 0 : minY + maxY}
                          x2={maxX}
                          y2={isYUp ? 0 : minY + maxY}
                          stroke="#94a3b8"
                          strokeDasharray="1 1"
                          strokeWidth={Math.max(spanX, spanY) * 0.003}
                        />
                      )}
                      {activeView.series.map((s) => {
                        const pts = s.points
                          .map(([px, py]) => `${px},${isYUp ? -py : minY + maxY - py}`)
                          .join(" ");
                        return (
                          <g key={s.id}>
                            <polyline
                              points={pts}
                              fill="none"
                              stroke={s.color || "#2563eb"}
                              strokeWidth={Math.max(spanX, spanY) * 0.006}
                            />
                          </g>
                        );
                      })}
                    </g>
                  )}
                </svg>
              )}

              {/* Series Legend */}
              {activeView.series && activeView.series.length > 0 && (
                <div className="pointer-events-none absolute bottom-2 right-2 flex flex-wrap gap-2 rounded-lg border border-slate-200 bg-white/92 px-2.5 py-1 text-[10.5px] shadow-xs dark:border-[#383C44] dark:bg-[#25272B]/92">
                  {activeView.series.map((s) => (
                    <span key={s.id} className="inline-flex items-center gap-1 font-medium text-slate-700 dark:text-[#D1D5DB]">
                      <span
                        className="size-2.5 rounded-full"
                        style={{ backgroundColor: s.color || "#2563eb" }}
                      />
                      {s.label}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
