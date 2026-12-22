"use client";

import dynamic from "next/dynamic";
import type { MapViewerAreaProps } from "@/components/map/MapViewerArea";
import type { ModelDiffResponse, WorkflowStage } from "@/components/viewport/PrecisionCadViewport";
import Studio2DCanvasPane from "@/components/viewport/Studio2DCanvasPane";
import type { ResolvedModelUrls } from "@/lib/model-url-resolution";
import { getMapEngine } from "@/lib/map/providers";
import type { StudioId } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { EditableModelComponent } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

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
  const configuredEngine = getMapEngine();
  const studioDefault3d = STUDIO_REGISTRY[effectiveStudio].defaultViewportEngine;

  const renderCesium = () => (
    <div className="relative h-full w-full">
      <MapViewerWorkspace
        {...props}
        showToolbar={false}
        showSuggestionsPanel={false}
        defaultView="3d"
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
      </div>
    );
  }

  if (viewportMode === "split_2d_3d") {
    return (
      <div
        data-testid="unified-studio-viewport"
        data-viewport-mode="split_2d_3d"
        data-workflow-stage={activeWorkflowStage}
        data-studio-id={effectiveStudio}
        className="absolute inset-0 grid grid-cols-1 lg:grid-cols-2"
      >
        <div className="relative min-h-0 min-w-0 border-b border-slate-200 lg:border-b-0 lg:border-r dark:border-[#383C44]">
          {studioDefault3d === "cesium" ? renderCesium() : renderCad3d()}
        </div>
        <div className="relative min-h-0 min-w-0">
          {render2dPane()}
        </div>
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
    </div>
  );
}
