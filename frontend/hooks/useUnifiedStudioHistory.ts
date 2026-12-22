"use client";

import { useCallback } from "react";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useWorkspaceHistory } from "@/hooks/useWorkspaceHistory";
import { cad2dApi } from "@/lib/cad2d-api";
import type { StudioId } from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

export type UnifiedHistoryTarget = "vertex" | "site" | "model" | "cad2d" | null;

export interface UseUnifiedStudioHistoryOptions {
  projectId?: number;
  studioId?: StudioId;
  editor: EditableModelEditor;
  cad2dUndoAvailable?: boolean;
  cad2dRedoAvailable?: boolean;
  cad2dEtag?: string | null;
  onCad2DUpdated?: () => void;
}

export function useUnifiedStudioHistory({
  projectId,
  studioId,
  editor,
  cad2dUndoAvailable = false,
  cad2dRedoAvailable = false,
  cad2dEtag = null,
  onCad2DUpdated,
}: UseUnifiedStudioHistoryOptions) {
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const workspaceHistory = useWorkspaceHistory(editor);

  const effectiveStudio = studioId ?? activeStudio;
  const prefer2D = viewportMode === "canvas_2d";

  const baseUndo = (workspaceHistory.undoTarget ?? null) as UnifiedHistoryTarget;
  const baseRedo = (workspaceHistory.redoTarget ?? null) as UnifiedHistoryTarget;

  const undoTarget: UnifiedHistoryTarget =
    prefer2D && cad2dUndoAvailable
      ? "cad2d"
      : baseUndo ?? (cad2dUndoAvailable ? "cad2d" : null);

  const redoTarget: UnifiedHistoryTarget =
    prefer2D && cad2dRedoAvailable
      ? "cad2d"
      : baseRedo ?? (cad2dRedoAvailable ? "cad2d" : null);

  const undo = useCallback(async () => {
    if (undoTarget === "cad2d") {
      if (projectId && cad2dEtag && onCad2DUpdated) {
        await cad2dApi.undo(projectId, cad2dEtag, undefined, effectiveStudio);
        onCad2DUpdated();
      } else {
        window.dispatchEvent(
          new CustomEvent("geoai:cad2d-history", {
            detail: { action: "undo", studioId: effectiveStudio },
          }),
        );
      }
      return;
    }
    workspaceHistory.undo();
  }, [undoTarget, projectId, cad2dEtag, effectiveStudio, onCad2DUpdated, workspaceHistory]);

  const redo = useCallback(async () => {
    if (redoTarget === "cad2d") {
      if (projectId && cad2dEtag && onCad2DUpdated) {
        await cad2dApi.redo(projectId, cad2dEtag, undefined, effectiveStudio);
        onCad2DUpdated();
      } else {
        window.dispatchEvent(
          new CustomEvent("geoai:cad2d-history", {
            detail: { action: "redo", studioId: effectiveStudio },
          }),
        );
      }
      return;
    }
    workspaceHistory.redo();
  }, [redoTarget, projectId, cad2dEtag, effectiveStudio, onCad2DUpdated, workspaceHistory]);

  const describeTarget = (t: UnifiedHistoryTarget): string => {
    if (t === "vertex") return "drawing point";
    if (t === "site") return "site boundary edit";
    if (t === "cad2d") return "2D drawing edit";
    if (t === "model") return "3D model edit";
    return "no changes";
  };

  return {
    undoTarget,
    redoTarget,
    canUndo: undoTarget !== null,
    canRedo: redoTarget !== null,
    undoLabel: undoTarget ? `Undo ${describeTarget(undoTarget)}` : "Nothing to undo",
    redoLabel: redoTarget ? `Redo ${describeTarget(redoTarget)}` : "Nothing to redo",
    undo,
    redo,
  };
}
