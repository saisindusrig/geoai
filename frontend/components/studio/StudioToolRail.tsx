"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  Box,
  Building2,
  CopyPlus,
  Focus,
  Layers,
  MousePointer2,
  Move,
  Orbit,
  Pentagon,
  PenTool,
  Redo2,
  RotateCw,
  Route,
  Ruler,
  Scaling,
  Scan,
  ShieldCheck,
  Sliders,
  Trash2,
  Undo2,
  Wind,
  type LucideIcon,
} from "lucide-react";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useUnifiedStudioHistory } from "@/hooks/useUnifiedStudioHistory";
import type { StudioId } from "@/lib/site-assistant";
import { STUDIO_REGISTRY, type StudioWorkflowStage } from "@/lib/studio-registry";
import { cn } from "@/lib/utils";
import { selectWorkspaceDrawingTool, selectWorkspaceTool, workspaceEditActions } from "@/lib/workspace-edit-actions";
import { useProjectStore } from "@/stores/projectStore";

interface RailActionItem {
  id: string;
  label: string;
  icon: LucideIcon;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
}

const STUDIO_BADGE_ICONS: Record<StudioId, LucideIcon> = {
  architecture: Building2,
  structural: Activity,
  mepf: Wind,
  civil: Route,
};

export interface StudioToolRailProps {
  projectId: number;
  editor: EditableModelEditor;
  onOpenAdvanced: () => void;
  onRunCheck?: () => void;
}

export default function StudioToolRail({
  projectId,
  editor,
  onOpenAdvanced,
  onRunCheck,
}: StudioToolRailProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const activeWorkflowStage = useProjectStore((s) => s.activeWorkflowStage);
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const activeTool = useProjectStore((s) => s.activeTool);
  const activateTool = useProjectStore((s) => s.activateTool);
  const scene3dMeasureTool = useProjectStore((s) => s.scene3dMeasureTool);
  const setScene3dMeasureTool = useProjectStore((s) => s.setScene3dMeasureTool);
  const setActiveWorkflowStage = useProjectStore((s) => s.setActiveWorkflowStage);
  const bottomDrawerOpen = useProjectStore((s) => s.bottomDrawerOpen);
  const setBottomDrawerOpen = useProjectStore((s) => s.setBottomDrawerOpen);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const eligibility = workspaceEditActions(editor);
  const [cad2dHistoryState, setCad2dHistoryState] = useState<{
    studioId?: StudioId;
    undoAvailable: boolean;
    redoAvailable: boolean;
    etag: string | null;
  }>({ undoAvailable: false, redoAvailable: false, etag: null });

  useEffect(() => {
    const onCad2DHistoryState = (ev: Event) => {
      const detail = (
        ev as CustomEvent<{
          studioId?: StudioId;
          undoAvailable?: boolean;
          redoAvailable?: boolean;
          etag?: string | null;
        }>
      ).detail;
      if (!detail) return;
      if (detail.studioId && detail.studioId !== activeStudio) return;
      setCad2dHistoryState({
        studioId: detail.studioId,
        undoAvailable: Boolean(detail.undoAvailable),
        redoAvailable: Boolean(detail.redoAvailable),
        etag: detail.etag ?? null,
      });
    };
    window.addEventListener("geoai:cad2d-history-state", onCad2DHistoryState);
    return () => {
      window.removeEventListener("geoai:cad2d-history-state", onCad2DHistoryState);
    };
  }, [activeStudio]);

  const activeCad2dHistory =
    cad2dHistoryState.studioId && cad2dHistoryState.studioId !== activeStudio
      ? { undoAvailable: false, redoAvailable: false, etag: null }
      : cad2dHistoryState;

  const history = useUnifiedStudioHistory({
    projectId,
    studioId: activeStudio,
    editor,
    cad2dUndoAvailable: activeCad2dHistory.undoAvailable,
    cad2dRedoAvailable: activeCad2dHistory.redoAvailable,
    cad2dEtag: activeCad2dHistory.etag,
  });

  const StudioIcon = STUDIO_BADGE_ICONS[activeStudio] ?? Layers;

  const selectEditorTool = (mode: "select" | "translate" | "rotate" | "scale") => {
    selectWorkspaceTool(editor, mode, mode === "select" ? "orbit" : "select");
  };

  const toggleMeasure = () => {
    if (scene3dMeasureTool !== "none") {
      setScene3dMeasureTool("none");
      return;
    }
    activateTool("select");
    editor.setTool("select");
    setScene3dMeasureTool("distance");
  };

  const frameProject = () => {
    window.dispatchEvent(
      new Event(editor.selectedIds.length > 0 ? "geoai:fit-selection" : "geoai:fit-project"),
    );
  };

  const stageItems: RailActionItem[] = [];

  if (activeWorkflowStage === "plan" || viewportMode === "cesium") {
    stageItems.push(
      {
        id: "site-rect",
        label: "Draw Site Area",
        icon: Box,
        active: activeTool === "draw-rectangle",
        onClick: () => selectWorkspaceDrawingTool(editor, "draw-rectangle"),
      },
      {
        id: "site-poly",
        label: "Draw Custom Boundary",
        icon: Pentagon,
        active: activeTool === "draw-polygon",
        onClick: () => selectWorkspaceDrawingTool(editor, "draw-polygon"),
      },
      {
        id: "site-line",
        label: "Draw Road / Path",
        icon: PenTool,
        active: activeTool === "draw-line",
        onClick: () => selectWorkspaceDrawingTool(editor, "draw-line"),
      },
    );
  }

  if (activeWorkflowStage === "design" || activeWorkflowStage === "review") {
    stageItems.push(
      {
        id: "select",
        label: "Select",
        icon: MousePointer2,
        active: activeTool === "select" && editor.tool === "select" && scene3dMeasureTool === "none",
        onClick: () => selectEditorTool("select"),
      },
      {
        id: "move",
        label: "Move",
        icon: Move,
        active: editor.tool === "translate",
        disabled: Boolean(eligibility.transform),
        onClick: () => selectEditorTool("translate"),
      },
      {
        id: "rotate",
        label: "Rotate",
        icon: RotateCw,
        active: editor.tool === "rotate",
        disabled: Boolean(eligibility.transform),
        onClick: () => selectEditorTool("rotate"),
      },
      {
        id: "scale",
        label: "Resize",
        icon: Scaling,
        active: editor.tool === "scale",
        disabled: Boolean(eligibility.scale),
        onClick: () => selectEditorTool("scale"),
      },
      {
        id: "duplicate",
        label: "Copy Selection",
        icon: CopyPlus,
        disabled: Boolean(eligibility.duplicate),
        onClick: () => editor.duplicateSelected(),
      },
      {
        id: "delete",
        label: "Remove Selection",
        icon: Trash2,
        disabled: Boolean(eligibility.delete),
        onClick: () => editor.deleteSelected(),
      },
    );
  }

  if (activeWorkflowStage === "analyze") {
    stageItems.push({
      id: "run-check",
      label: studioDef.workflowConfig.analyze.ctaLabel,
      icon: ShieldCheck,
      onClick: () => onRunCheck?.(),
    });
  }

  const studioSpecificActions: RailActionItem[] = studioDef.toolRailActions
    .slice(0, 2)
    .map((act) => ({
      id: act.id,
      label: act.label,
      icon: StudioIcon,
      onClick: () => {
        if (act.id === "arch-sheets" || act.id === "struct-bmd") {
          setViewportMode(viewportMode === "canvas_2d" ? "split_2d_3d" : "canvas_2d");
          return;
        }
        if (onRunCheck && activeWorkflowStage === "analyze") {
          onRunCheck();
          return;
        }
        const nextStage: StudioWorkflowStage =
          activeWorkflowStage === "plan" ? "design" : "analyze";
        setActiveWorkflowStage(nextStage);
      },
    }));

  const commonViewItems: RailActionItem[] = [
    {
      id: "orbit",
      label: "Orbit View",
      icon: Orbit,
      active: scene3dMeasureTool === "none" && activeTool === "select",
      onClick: () => selectEditorTool("select"),
    },
    {
      id: "frame",
      label: editor.selectedIds.length > 0 ? "Focus Selection" : "Fit Project",
      icon: editor.selectedIds.length > 0 ? Focus : Scan,
      onClick: frameProject,
    },
    {
      id: "measure",
      label: "Measure Distance",
      icon: Ruler,
      active: scene3dMeasureTool !== "none",
      onClick: toggleMeasure,
    },
  ];

  const historyItems: RailActionItem[] = [
    {
      id: "undo",
      label: history.undoLabel,
      icon: Undo2,
      disabled: !history.canUndo,
      onClick: () => void history.undo(),
    },
    {
      id: "redo",
      label: history.redoLabel,
      icon: Redo2,
      disabled: !history.canRedo,
      onClick: () => void history.redo(),
    },
  ];

  const renderBtn = (item: RailActionItem) => {
    const Icon = item.icon;
    return (
      <button
        key={item.id}
        type="button"
        title={item.label}
        aria-label={item.label}
        aria-pressed={item.active}
        disabled={item.disabled}
        data-testid={`studio-rail-${item.id}`}
        onClick={item.onClick}
        className={cn(
          "grid size-9 cursor-pointer place-items-center rounded-lg border transition-colors duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 disabled:cursor-not-allowed disabled:opacity-35 dark:focus-visible:outline-white/50",
          item.active
            ? "border-[#0F766E] bg-[#0F766E]/10 text-[#0F766E] dark:border-white dark:bg-white/12 dark:text-white"
            : "border-transparent bg-transparent text-[#475569] hover:border-[#E2E8F0] hover:bg-[#F8FAFC] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]",
        )}
      >
        <Icon className="size-4" aria-hidden="true" />
      </button>
    );
  };

  return (
    <aside
      data-testid="studio-tool-rail"
      aria-label={`${studioDef.label} Studio Tools`}
      data-studio-id={activeStudio}
      data-workflow-stage={activeWorkflowStage}
      data-viewport-mode={viewportMode}
      className="flex w-[56px] shrink-0 flex-col items-center justify-between overflow-y-auto border-r border-[#E2E8F0] bg-white py-2 text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4]"
    >
      <div className="flex flex-col items-center gap-1">
        <span className="pb-0.5 text-[9px] font-semibold uppercase tracking-wider text-[#475569] dark:text-[#B8C0CC]">
          {studioDef.shortLabel}
        </span>

        {stageItems.map(renderBtn)}

        {stageItems.length > 0 && <span aria-hidden="true" className="my-1 h-px w-7 bg-[#E2E8F0] dark:bg-[#2E3137]" />}

        {studioSpecificActions.map(renderBtn)}

        <span aria-hidden="true" className="my-1 h-px w-7 bg-[#E2E8F0] dark:bg-[#2E3137]" />

        {commonViewItems.map(renderBtn)}

        <span aria-hidden="true" className="my-1 h-px w-7 bg-[#E2E8F0] dark:bg-[#2E3137]" />

        {historyItems.map(renderBtn)}
      </div>

      <div className="flex flex-col items-center gap-1 pt-2">
        <button
          type="button"
          title="Schedules & Activity"
          aria-label="Schedules & Activity"
          aria-pressed={bottomDrawerOpen}
          data-testid="studio-rail-schedules"
          onClick={() => setBottomDrawerOpen(!bottomDrawerOpen)}
          className={cn(
            "grid size-9 cursor-pointer place-items-center rounded-lg border transition-colors duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:focus-visible:outline-white/50",
            bottomDrawerOpen
              ? "border-[#0F766E] bg-[#0F766E]/10 text-[#0F766E] dark:border-white dark:bg-white/12 dark:text-white"
              : "border-transparent text-[#475569] hover:border-[#E2E8F0] hover:bg-[#F8FAFC] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]",
          )}
        >
          <Layers className="size-4" aria-hidden="true" />
        </button>

        <button
          type="button"
          title="Advanced Engineering"
          aria-label="Open Advanced Engineering"
          data-testid="studio-rail-advanced"
          onClick={onOpenAdvanced}
          className="grid size-9 cursor-pointer place-items-center rounded-lg border border-transparent text-[#475569] transition-colors duration-150 hover:border-[#E2E8F0] hover:bg-[#F8FAFC] hover:text-[#0F766E] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-white dark:focus-visible:outline-white/50"
        >
          <Sliders className="size-4" aria-hidden="true" />
        </button>
      </div>
    </aside>
  );
}
