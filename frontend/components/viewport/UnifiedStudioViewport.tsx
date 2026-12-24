"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Columns2 } from "lucide-react";
import type { MapViewerAreaProps } from "@/components/map/MapViewerArea";
import AmbientRepairPopover from "@/components/viewport/AmbientRepairPopover";
import CompareWipeOverlay from "@/components/viewport/CompareWipeOverlay";
import type { ModelDiffResponse, WorkflowStage } from "@/components/viewport/PrecisionCadViewport";
import Studio2DCanvasPane from "@/components/viewport/Studio2DCanvasPane";
import ViewportLodHud from "@/components/viewport/ViewportLodHud";
import ViewportSelectionHud from "@/components/viewport/ViewportSelectionHud";
import type { CadCommandOp } from "@/lib/arch-cad-kernel";
import { cad2dApi, type RepairPreview } from "@/lib/cad2d-api";
import type { AmbientFindingContract } from "@/lib/generated/stage1";
import type { ResolvedModelUrls } from "@/lib/model-url-resolution";
import { getMapEngine } from "@/lib/map/providers";
import type { StudioId } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { EditableModelComponent } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

export const MIN_SPLIT_RATIO = 0.25;
export const MAX_SPLIT_RATIO = 0.75;

export function clampSplitRatio(ratio: number): number {
  if (!Number.isFinite(ratio)) return 0.5;
  return Math.min(MAX_SPLIT_RATIO, Math.max(MIN_SPLIT_RATIO, Number(ratio.toFixed(4))));
}

const MapViewerWorkspace = dynamic(() => import("@/components/map/MapViewerArea"), {
  ssr: false,
});

const LiveGenerationPreview = dynamic(
  () => import("@/components/workspace/LiveGenerationPreview"),
  { ssr: false },
);

const PrecisionCadViewport = dynamic(
  () => import("@/components/viewport/PrecisionCadViewport"),
  { ssr: false },
);

const Studio2DWorkbench = dynamic(
  () => import("@/components/viewport/Studio2DWorkbench"),
  { ssr: false },
);

export interface UnifiedStudioViewportProps
  extends Omit<MapViewerAreaProps, "defaultView" | "showToolbar" | "showSuggestionsPanel"> {
  resolvedModels?: ResolvedModelUrls | null;
  onGenerationCompleted?: () => void;
  onDraftSynced?: () => void;
  onCancelJob?: () => void;
  cancellingJob?: boolean;
  activeWorkflowStage?: WorkflowStage;
  activeStudio?: StudioId;
  federatedUnderlayOpacity?: number;
  activeModelDiff?: ModelDiffResponse | null;
  onTransformSyncTo2D?: (changes: Array<{ id: string; transform: EditableModelComponent["transform"] }>) => void;
}

export default function UnifiedStudioViewport(props: UnifiedStudioViewportProps) {
  const storeActiveStudio = useProjectStore((s) => s.activeStudio);
  const effectiveStudio = props.activeStudio ?? storeActiveStudio;
  const activeWorkflowStage = props.activeWorkflowStage ?? "design";
  const federatedUnderlayOpacity = props.federatedUnderlayOpacity ?? 0.35;
  const activeModelDiff = props.activeModelDiff ?? null;
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const isDraftPreviewActive = useProjectStore((s) => s.isDraftPreviewActive);
  const staged3dDiff = useProjectStore((s) => s.staged3dDiff);
  const activeDraftId = useProjectStore((s) => s.activeDraft?.draftId ?? null);
  const compareActive = useProjectStore((s) => s.compareActive);
  const compareMode = useProjectStore((s) => s.compareMode);
  const compareSplitRatio = useProjectStore((s) => s.compareSplitRatio);
  const setCompareActive = useProjectStore((s) => s.setCompareActive);
  const setCompareMode = useProjectStore((s) => s.setCompareMode);
  const setCompareSplitRatio = useProjectStore((s) => s.setCompareSplitRatio);
  const ambientFindings = useProjectStore((s) => s.ambientFindings);
  const repairPreviewsById = useProjectStore((s) => s.repairPreviewsById);
  const ambientChecksPaused = useProjectStore((s) => s.ambientChecksPaused);
  const ambientPauseReason = useProjectStore((s) => s.ambientPauseReason);
  const ambientBusyFindingId = useProjectStore((s) => s.ambientBusyFindingId);
  const setActiveRepairPreviewId = useProjectStore((s) => s.setActiveRepairPreviewId);
  const markRepairPreviewApplied = useProjectStore((s) => s.markRepairPreviewApplied);
  const dismissAmbientFinding = useProjectStore((s) => s.dismissAmbientFinding);
  const setAmbientBusyFindingId = useProjectStore((s) => s.setAmbientBusyFindingId);
  const setAmbientCheckResult = useProjectStore((s) => s.setAmbientCheckResult);
  const configuredEngine = getMapEngine();
  const studioDefault3d = STUDIO_REGISTRY[effectiveStudio].defaultViewportEngine;
  const apiStudioId = effectiveStudio === "architecture" ? undefined : effectiveStudio;

  const hasCompareSource = Boolean(
    isDraftPreviewActive || activeModelDiff || props.editor?.comparison,
  );

  const handleAmbientCompare = useCallback(
    (finding: AmbientFindingContract, preview: RepairPreview | null) => {
      setActiveRepairPreviewId(preview?.preview_id ?? null);
      setCompareMode("split_wipe");
      window.dispatchEvent(
        new CustomEvent("struvo:ambient-repair-compare", {
          detail: { finding, preview, studioId: effectiveStudio },
        }),
      );
    },
    [effectiveStudio, setActiveRepairPreviewId, setCompareMode],
  );

  const handleAmbientApply = useCallback(
    async (finding: AmbientFindingContract, preview: RepairPreview) => {
      setAmbientBusyFindingId(finding.findingId);
      try {
        const applyDetail = {
          finding,
          preview,
          studioId: effectiveStudio,
          handled: false,
        };
        window.dispatchEvent(
          new CustomEvent("struvo:ambient-repair-apply", { detail: applyDetail }),
        );
        if (applyDetail.handled) return;

        const ops = (preview.after_ops ?? []) as unknown as CadCommandOp[];
        if (ops.length > 0 && Number.isSafeInteger(props.project.id) && props.project.id > 0) {
          const docRes = await cad2dApi.getDocument(props.project.id, apiStudioId);
          await cad2dApi.applyCommands(
            props.project.id,
            { commands: ops, refresh_topology: true },
            docRes.cad_etag,
            apiStudioId,
          );
          const checkRes = await cad2dApi
            .backgroundCheck(props.project.id, { studioId: apiStudioId })
            .catch(() => null);
          if (checkRes) {
            setAmbientCheckResult(checkRes);
          }
        }
        markRepairPreviewApplied(preview.preview_id);
        setCompareActive(false);
        props.onDraftSynced?.();
      } catch {
        setAmbientBusyFindingId(null);
      }
    },
    [
      apiStudioId,
      effectiveStudio,
      markRepairPreviewApplied,
      props,
      setAmbientBusyFindingId,
      setAmbientCheckResult,
      setCompareActive,
    ],
  );

  const handleAmbientDismiss = useCallback(
    async (finding: AmbientFindingContract) => {
      setAmbientBusyFindingId(finding.findingId);
      try {
        const dismissDetail = {
          finding,
          studioId: effectiveStudio,
          handled: false,
        };
        window.dispatchEvent(
          new CustomEvent("struvo:ambient-repair-dismiss", { detail: dismissDetail }),
        );
        if (dismissDetail.handled) return;

        if (Number.isSafeInteger(props.project.id) && props.project.id > 0) {
          await cad2dApi
            .dismissAmbientRepair(
              props.project.id,
              {
                finding_id: finding.findingId,
                code: finding.code,
                affected_entity_ids: finding.affectedEntityIds,
              },
              undefined,
              apiStudioId,
            )
            .catch(() => null);
        }
        dismissAmbientFinding(finding.findingId);
      } finally {
        setAmbientBusyFindingId(null);
      }
    },
    [
      apiStudioId,
      dismissAmbientFinding,
      effectiveStudio,
      props.project.id,
      setAmbientBusyFindingId,
    ],
  );

  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const [splitRatio, setSplitRatio] = useState(0.5);
  const [draggingSplit, setDraggingSplit] = useState(false);

  const updateSplitFromClientX = useCallback((clientX: number) => {
    const el = splitContainerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return;
    const raw = (clientX - rect.left) / rect.width;
    setSplitRatio(clampSplitRatio(raw));
  }, []);

  useEffect(() => {
    if (!draggingSplit) return;
    const onMove = (ev: PointerEvent) => {
      updateSplitFromClientX(ev.clientX);
    };
    const onUp = () => {
      setDraggingSplit(false);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [draggingSplit, updateSplitFromClientX]);

  const handleSeparatorKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      setSplitRatio((r) => clampSplitRatio(r - 0.05));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      setSplitRatio((r) => clampSplitRatio(r + 0.05));
    } else if (e.key === "Home") {
      e.preventDefault();
      setSplitRatio(MIN_SPLIT_RATIO);
    } else if (e.key === "End") {
      e.preventDefault();
      setSplitRatio(MAX_SPLIT_RATIO);
    }
  };

  const renderHuds = (includeLodHud: boolean) => (
    <>
      {compareActive && (
        <CompareWipeOverlay
          mode={compareMode}
          splitRatio={compareSplitRatio}
          onModeChange={setCompareMode}
          onSplitRatioChange={setCompareSplitRatio}
          onClose={() => {
            setCompareActive(false);
            setActiveRepairPreviewId(null);
          }}
        />
      )}

      {!compareActive && hasCompareSource && (
        <div className="pointer-events-auto absolute left-4 top-3 z-30">
          <button
            type="button"
            data-testid="viewport-open-compare-btn"
            onClick={() => setCompareMode("split_wipe")}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-card/95 px-2.5 py-1 text-[11px] font-semibold text-foreground shadow-sm hover:bg-surface-hover"
          >
            <Columns2 className="size-3.5 text-info-text" aria-hidden="true" />
            <span>Compare Wipe</span>
          </button>
        </div>
      )}

      {(ambientFindings.some((f) => !f.dismissed) || ambientChecksPaused) && (
        <div className="pointer-events-none absolute right-4 top-14 z-30">
          <AmbientRepairPopover
            findings={ambientFindings}
            previewsById={repairPreviewsById}
            paused={ambientChecksPaused}
            pauseReason={ambientPauseReason}
            busyFindingId={ambientBusyFindingId}
            onCompare={handleAmbientCompare}
            onApply={(finding, preview) => void handleAmbientApply(finding, preview)}
            onDismiss={(finding) => void handleAmbientDismiss(finding)}
          />
        </div>
      )}

      <div className="pointer-events-none absolute left-4 bottom-12 z-30 max-w-md">
        <ViewportSelectionHud
          projectId={props.project.id}
          revisionId={props.modelRevisionId ?? props.editor?.baseRevision?.id ?? null}
          draftId={activeDraftId}
        />
      </div>
      {includeLodHud && (
        <div className="pointer-events-none absolute right-4 bottom-3 z-30">
          <ViewportLodHud />
        </div>
      )}
    </>
  );

  const renderCesium = () => (
    <div className="relative h-full w-full">
      <MapViewerWorkspace
        {...props}
        showToolbar={false}
        showSuggestionsPanel={false}
        defaultView="3d"
        isDraftPreviewActive={isDraftPreviewActive}
        staged3dDiff={staged3dDiff}
      />
      {configuredEngine !== "cesium" && (
        <LiveGenerationPreview
          map={null}
          project={props.project}
          onCancel={props.onCancelJob}
          cancelling={props.cancellingJob}
        />
      )}
    </div>
  );

  const renderCad3d = () => (
    <PrecisionCadViewport
      projectId={props.project.id}
      editableModel={props.editableModel}
      editor={props.editor}
      selectedComponentIds={props.selectedComponentIds}
      onSelectComponent={props.onSelectComponent}
      activeWorkflowStage={activeWorkflowStage}
      activeStudio={effectiveStudio}
      federatedUnderlayOpacity={federatedUnderlayOpacity}
      activeModelDiff={activeModelDiff}
      isDraftPreviewActive={isDraftPreviewActive}
      staged3dDiff={staged3dDiff}
      onTransformSyncTo2D={props.onTransformSyncTo2D}
    />
  );

  const archCadDisabledByEnv =
    effectiveStudio === "architecture" &&
    process.env.NEXT_PUBLIC_ARCH_CAD_WORKBENCH === "false";

  const render2dPane = () => {
    if (activeWorkflowStage === "analyze" || archCadDisabledByEnv) {
      return (
        <Studio2DCanvasPane
          onSelectComponent={(id) => {
            if (id) props.onSelectComponent?.(id, false);
          }}
        />
      );
    }
    return (
      <Studio2DWorkbench
        studioId={effectiveStudio}
        projectId={props.project.id}
        editableModel={props.editableModel}
        selectedComponentIds={props.selectedComponentIds}
        onSelectComponent={(id) => {
          if (id) props.onSelectComponent?.(id, false);
        }}
        onModelSynced={props.onGenerationCompleted}
        onDraftSynced={props.onDraftSynced}
        federatedUnderlayOpacity={federatedUnderlayOpacity}
      />
    );
  };

  if (viewportMode === "canvas_2d") {
    return (
      <div
        data-testid="unified-studio-viewport"
        data-viewport-mode="canvas_2d"
        data-workflow-stage={activeWorkflowStage}
        data-studio-id={effectiveStudio}
        className="absolute inset-0"
      >
        {render2dPane()}
        {renderHuds(false)}
      </div>
    );
  }

  if (viewportMode === "split_2d_3d") {
    const leftPct = `${(splitRatio * 100).toFixed(2)}%`;
    const rightPct = `${((1 - splitRatio) * 100).toFixed(2)}%`;
    return (
      <div
        ref={splitContainerRef}
        data-testid="unified-studio-viewport"
        data-viewport-mode="split_2d_3d"
        data-workflow-stage={activeWorkflowStage}
        data-studio-id={effectiveStudio}
        data-split-ratio={splitRatio.toFixed(2)}
        style={
          {
            "--split-left": leftPct,
            "--split-right": rightPct,
          } as React.CSSProperties
        }
        className="absolute inset-0 flex flex-col lg:flex-row"
      >
        <div className="relative min-h-0 min-w-0 flex-1 w-full lg:w-[var(--split-left)] lg:flex-none">
          {studioDefault3d === "cesium" ? renderCesium() : renderCad3d()}
          <div className="pointer-events-none absolute right-4 bottom-3 z-30">
            <ViewportLodHud />
          </div>
        </div>
        <div
          role="separator"
          tabIndex={0}
          aria-orientation="vertical"
          aria-label="Resize 3D and 2D panes"
          aria-valuemin={Math.round(MIN_SPLIT_RATIO * 100)}
          aria-valuemax={Math.round(MAX_SPLIT_RATIO * 100)}
          aria-valuenow={Math.round(splitRatio * 100)}
          onPointerDown={(e) => {
            e.preventDefault();
            setDraggingSplit(true);
            updateSplitFromClientX(e.clientX);
          }}
          onKeyDown={handleSeparatorKeyDown}
          className="hidden lg:flex w-1.5 shrink-0 cursor-col-resize items-center justify-center bg-border transition-colors hover:bg-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="h-8 w-0.5 rounded-full bg-muted-foreground/60" aria-hidden="true" />
        </div>
        <div className="relative min-h-0 min-w-0 flex-1 w-full lg:w-[var(--split-right)] lg:flex-none border-t border-border lg:border-t-0">
          {render2dPane()}
        </div>
        {renderHuds(false)}
      </div>
    );
  }

  if (viewportMode === "cesium") {
    return (
      <div
        data-testid="unified-studio-viewport"
        data-viewport-mode="cesium"
        data-workflow-stage={activeWorkflowStage}
        data-studio-id={effectiveStudio}
        className="absolute inset-0"
      >
        {renderCesium()}
        {renderHuds(true)}
      </div>
    );
  }

  return (
    <div
      data-testid="unified-studio-viewport"
      data-viewport-mode="cad3d"
      data-workflow-stage={activeWorkflowStage}
      data-studio-id={effectiveStudio}
      className="absolute inset-0"
    >
      {renderCad3d()}
      {renderHuds(true)}
    </div>
  );
}
