import type { EditableModelEditor } from "./useEditableModelEditor";
import { useProjectStore } from "@/stores/projectStore";

export function useWorkspaceHistory(editor: EditableModelEditor) {
  const activeTool = useProjectStore(state => state.activeTool);
  const vertexCount = useProjectStore(state => state.drawVertices.length);
  const siteUndo = useProjectStore(state => state.siteHistoryUndo.at(-1)?.order);
  const siteRedo = useProjectStore(state => state.siteHistoryRedo.at(-1)?.order);
  const geometrySaving = useProjectStore(state => state.geometrySaving);
  const drawing = activeTool.startsWith("draw-");
  const sketching = drawing || activeTool.startsWith("edit-");
  const changeBlocked = geometrySaving || editor.saving || Boolean(editor.comparison);
  const undoTarget = changeBlocked ? null : sketching ? drawing && vertexCount ? "vertex" : null
    : siteUndo != null && (!editor.canUndo || siteUndo > (editor.undoOrder ?? -1)) ? "site"
      : editor.canUndo ? "model" : null;
  const redoTarget = changeBlocked || sketching ? null
    : siteRedo != null && (!editor.canRedo || siteRedo < (editor.redoOrder ?? Infinity)) ? "site"
      : editor.canRedo ? "model" : null;

  return {
    undoTarget,
    redoTarget,
    undo: () => {
      if (undoTarget === "vertex") useProjectStore.getState().popDrawVertex();
      if (undoTarget === "site") useProjectStore.getState().undoSiteGeometry();
      if (undoTarget === "model") editor.undo();
    },
    redo: () => {
      if (redoTarget === "site") useProjectStore.getState().redoSiteGeometry();
      if (redoTarget === "model") editor.redo();
    },
  };
}
