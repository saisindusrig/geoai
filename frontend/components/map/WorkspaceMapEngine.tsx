"use client";
import dynamic from "next/dynamic";
import type { MapViewerAreaProps } from "@/components/map/MapViewerArea";
import { type ResolvedModelUrls } from "@/lib/model-url-resolution";
import { getMapEngine } from "@/lib/map/providers";

const MapViewerWorkspace = dynamic(() => import("@/components/map/MapViewerArea"), {
  ssr: false,
});

const LiveGenerationPreview = dynamic(
  () => import("@/components/workspace/LiveGenerationPreview"),
  { ssr: false },
);

interface WorkspaceMapEngineProps extends Omit<MapViewerAreaProps, "defaultView" | "showToolbar" | "showSuggestionsPanel"> {
  resolvedModels?: ResolvedModelUrls | null;
  onGenerationCompleted?: () => void;
  onCancelJob?: () => void;
  cancellingJob?: boolean;
}

export default function WorkspaceMapEngine(props: WorkspaceMapEngineProps) {
  const configuredEngine = getMapEngine();
  const useCesium = true;

  if (useCesium) {
    return (
      <div className="absolute inset-0">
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
  }

  return (
    <div className="absolute inset-0">
      <MapViewerWorkspace
        {...props}
        showToolbar={false}
        showSuggestionsPanel
        defaultView="3d"
      />
      <LiveGenerationPreview
        map={null}
        project={props.project}
        onCancel={props.onCancelJob}
        cancelling={props.cancellingJob}
      />
    </div>
  );
}

