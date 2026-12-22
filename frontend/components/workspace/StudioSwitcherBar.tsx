"use client";

import { useState } from "react";
import {
  Activity,
  Box,
  Building2,
  Columns2,
  FileSpreadsheet,
  Globe,
  GitBranch,
  RefreshCw,
  Route,
  Table2,
  Wind,
} from "lucide-react";
import {
  propagateStudioMutation,
  type StudioId,
  type ViewportEngineMode,
} from "@/lib/site-assistant";
import { STUDIO_LIST, STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/utils";

const STUDIO_ICONS: Record<StudioId, typeof Building2> = {
  architecture: Building2,
  structural: Activity,
  mepf: Wind,
  civil: Route,
};

const VIEWPORT_OPTIONS: Array<{
  mode: ViewportEngineMode;
  label: string;
  icon: typeof Box;
}> = [
  { mode: "cad3d", label: "3D Studio", icon: Box },
  { mode: "split_2d_3d", label: "2D + 3D Split", icon: Columns2 },
  { mode: "canvas_2d", label: "2D Sheet", icon: FileSpreadsheet },
  { mode: "cesium", label: "Earth/Site", icon: Globe },
];

export interface StudioSwitcherBarProps {
  projectId?: number;
  onPropagate?: (triggerNode: string) => Promise<void> | void;
  className?: string;
}

export default function StudioSwitcherBar({
  projectId,
  onPropagate,
  className,
}: StudioSwitcherBarProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const setActiveStudio = useProjectStore((s) => s.setActiveStudio);
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const dirtyDagNodes = useProjectStore((s) => s.dirtyDagNodes);
  const setLastPropagationRecord = useProjectStore((s) => s.setLastPropagationRecord);
  const setDirtyDagNodes = useProjectStore((s) => s.setDirtyDagNodes);
  const studioDrawerOpen = useProjectStore((s) => s.studioDrawerOpen);
  const setStudioDrawerOpen = useProjectStore((s) => s.setStudioDrawerOpen);
  const setActive2dViewKind = useProjectStore((s) => s.setActive2dViewKind);

  const [propagating, setPropagating] = useState(false);

  const handlePropagate = async () => {
    const triggerNode = STUDIO_REGISTRY[activeStudio].triggerDagNode;
    if (onPropagate) {
      setPropagating(true);
      try {
        await onPropagate(triggerNode);
      } finally {
        setPropagating(false);
      }
      return;
    }
    if (!projectId) return;
    setPropagating(true);
    try {
      const res = await propagateStudioMutation(projectId, {
        trigger_node: triggerNode,
        recalculate: true,
      });
      setLastPropagationRecord(res);
      setDirtyDagNodes(res.recalculated_nodes.length ? [] : res.dirty_nodes);
      toast("Downstream disciplines recalculated", {
        variant: "success",
        description: `${res.affected_studios.join(", ")} (${res.recalculated_nodes.length || res.dirty_nodes.length} nodes)`,
      });
    } catch (err) {
      toast("DAG propagation failed", {
        variant: "error",
        description: err instanceof Error ? err.message : "Could not propagate studio changes.",
      });
    } finally {
      setPropagating(false);
    }
  };

  return (
    <div
      data-testid="studio-switcher-bar"
      className={cn(
        "flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white/95 px-3 py-1.5 text-xs backdrop-blur-md dark:border-[#383C44] dark:bg-[#25272B]/95",
        className,
      )}
    >
      {/* 4-Studio Pill Switcher */}
      <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Engineering Studios">
        {STUDIO_LIST.map((studio) => {
          const Icon = STUDIO_ICONS[studio.id];
          const active = activeStudio === studio.id;
          return (
            <button
              key={studio.id}
              type="button"
              role="tab"
              aria-selected={active}
              data-studio-id={studio.id}
              onClick={() => {
                setActiveStudio(studio.id);
                if (typeof window !== "undefined") {
                  const url = new URL(window.location.href);
                  url.searchParams.set("studio", studio.id);
                  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
                }
              }}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[11.5px] font-semibold transition-all",
                active
                  ? "text-white shadow-xs"
                  : "bg-slate-100/80 text-slate-600 hover:bg-slate-200/70 hover:text-slate-900 dark:bg-[#1E2024]/80 dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
              )}
              style={active ? { backgroundColor: studio.accentColor } : undefined}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              <span>{studio.label}</span>
            </button>
          );
        })}
      </div>

      {/* Viewport Engine Mode Toggle */}
      <div
        className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-0.5 dark:border-[#383C44] dark:bg-[#18191C]"
        role="group"
        aria-label="Viewport Engine Mode"
      >
        {VIEWPORT_OPTIONS.map(({ mode, label, icon: Icon }) => {
          const active = viewportMode === mode;
          return (
            <button
              key={mode}
              type="button"
              aria-pressed={active}
              data-viewport-option={mode}
              onClick={() => setViewportMode(mode)}
              className={cn(
                "inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                active
                  ? "bg-white text-teal-800 shadow-xs ring-1 ring-slate-200 dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                  : "text-slate-600 hover:text-slate-900 dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
              )}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              <span>{label}</span>
            </button>
          );
        })}
      </div>

      {/* Cross-Discipline DAG Sync Badge & Schedules Drawer Toggle */}
      <div className="flex flex-wrap items-center gap-1.5">
        {dirtyDagNodes.length > 0 && (
          <div
            data-testid="dag-dirty-banner"
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-900 dark:border-[#F5B94A]/50 dark:bg-[#332714] dark:text-[#FDE68A]"
          >
            <GitBranch className="size-3.5 text-amber-700 dark:text-[#FCD581]" aria-hidden="true" />
            <span>{dirtyDagNodes.length} stale DAG node{dirtyDagNodes.length === 1 ? "" : "s"}</span>
            <button
              type="button"
              disabled={propagating}
              onClick={() => void handlePropagate()}
              className="inline-flex items-center gap-1 rounded bg-amber-600 px-2 py-0.5 text-[10.5px] font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
            >
              <RefreshCw className={cn("size-3", propagating && "animate-spin")} />
              <span>{propagating ? "Recalculating…" : "Recalculate Downstream"}</span>
            </button>
          </div>
        )}

        <button
          type="button"
          onClick={() => {
            setActive2dViewKind("dag_graph");
            if (viewportMode !== "canvas_2d" && viewportMode !== "split_2d_3d") {
              setViewportMode("split_2d_3d");
            }
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
          title="Inspect 24-node Cross-Discipline Dependency DAG"
        >
          <GitBranch className="size-3.5 text-teal-700 dark:text-white" aria-hidden="true" />
          <span>DAG</span>
        </button>

        <button
          type="button"
          aria-pressed={studioDrawerOpen}
          onClick={() => setStudioDrawerOpen(!studioDrawerOpen)}
          className={cn(
            "inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors",
            studioDrawerOpen
              ? "border-teal-300 bg-teal-50 text-teal-900 dark:border-white/50 dark:bg-white/12 dark:text-white"
              : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]",
          )}
        >
          <Table2 className="size-3.5" aria-hidden="true" />
          <span>Schedules</span>
        </button>
      </div>
    </div>
  );
}
