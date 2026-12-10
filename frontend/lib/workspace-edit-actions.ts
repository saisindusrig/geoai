import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { attachmentOf } from "./platform-attachments";
import { useProjectStore, type MapTool } from "@/stores/projectStore";

export function workspaceEditActions(editor: EditableModelEditor) {
  const selected = editor.document?.components.filter(component => editor.selectedIds.includes(component.id)) ?? [];
  const unavailable = editor.comparison ? "Close revision comparison before editing"
    : editor.saving ? "Wait for the model to finish saving"
    : !selected.length ? "Select an editable object first"
    : selected.some(component => component.locked || component.visible === false || component.geometry?.kind === "asset_instance")
      ? "Select only visible, unlocked, editable objects" : null;
  const hasCad = selected.some(component => component.geometry?.kind === "cad_mesh");
  const attached = selected.filter(component => attachmentOf(component));
  const transform = unavailable ?? (attached.length ? "Move or resize attachments with the assembly controls" : null);
  return {
    transform,
    scale: transform ?? (hasCad ? "CAD scaling requires reviewed parametric regeneration" : null),
    duplicate: unavailable ?? (hasCad ? "CAD duplication requires a reviewed BIM assembly proposal" :
      attached.length ? "Duplicate attachments using the assembly controls" : null),
    delete: unavailable ?? (attached.length && attached.length !== selected.length ? "Select attached assemblies separately" :
      !attached.length && hasCad ? "Use a reviewed BIM assembly proposal to delete CAD geometry" : null),
  };
}

export function selectWorkspaceTool(editor: EditableModelEditor, tool: EditableModelEditor["tool"], navigation: "select" | "orbit" = "select") {
  const store = useProjectStore.getState();
  if (!store.activateTool("select")) return;
  store.setScene3dMeasureTool("none");
  editor.setTool(tool);
  window.dispatchEvent(new CustomEvent("geoai:navigation-mode", { detail: navigation }));
}

export function selectWorkspaceDrawingTool(editor: EditableModelEditor, tool: MapTool) {
  if (!useProjectStore.getState().activateTool(tool)) return;
  editor.setTool("select");
  requestWorkspacePresentation("site");
}

export function requestWorkspacePresentation(view: "site" | "model") {
  const store = useProjectStore.getState();
  if (view === "model" && /^(draw|edit)-/.test(store.activeTool) && !store.activateTool("select")) return;
  window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: view }));
}

export function deleteWorkspaceSelection(editor: EditableModelEditor) {
  if (workspaceEditActions(editor).delete) return;
  const selected = editor.document?.components.filter(component => editor.selectedIds.includes(component.id)) ?? [];
  if (selected.length > 1 && !selected.every(component => attachmentOf(component))) {
    const names = selected.slice(0, 4).map(component => component.name).join(", ");
    const remaining = selected.length > 4 ? ` and ${selected.length - 4} more` : "";
    if (!window.confirm(`Delete ${selected.length} objects from the model draft?\n${names}${remaining}\n\nUndo restores the deleted objects.`)) return;
  }
  editor.deleteSelected();
}
