"use client";

import UnifiedStudioViewport, {
  type UnifiedStudioViewportProps,
} from "@/components/viewport/UnifiedStudioViewport";

export type WorkspaceMapEngineProps = UnifiedStudioViewportProps;

export default function WorkspaceMapEngine(props: WorkspaceMapEngineProps) {
  return <UnifiedStudioViewport {...props} />;
}
