"use client";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";

type Status = Pick<EditableModelEditor, "saving" | "dirty" | "loading" | "loadError" | "saveError" | "saveConflict" | "saveUnconfirmed" | "savedRevisionId" | "refreshWarning" | "platformPreview" | "aiPreview" | "baseRevision" | "canPersist" | "retryModelLoad" | "localSaveStatus" | "localSaveError" | "inspectorPending">;
export default function EditorSaveStatus({ editor }: { editor: Status }) {
  const text = editor.loading ? "Loading saved revision…"
    : editor.inspectorPending ? "Pending component changes · Apply or Cancel before Save"
    : editor.platformPreview || editor.aiPreview ? "Preview pending · not applied or saved"
    : editor.saving ? "Saving revision…"
    : editor.saveUnconfirmed ? "Save unconfirmed · draft retained"
    : editor.saveConflict ? "Revision conflict · draft retained"
    : editor.saveError ? "Save failed · draft retained"
    : editor.dirty ? "Changes applied · unsaved"
    : editor.savedRevisionId ? `Saved in revision ${editor.savedRevisionId}`
    : editor.baseRevision ? `Opened saved revision ${editor.baseRevision.id}`
    : !editor.canPersist ? `Local sandbox · ${editor.localSaveStatus}` : "No saved revision";
  return <div className="text-[10px] text-muted-foreground">
    <p role="status" aria-live="polite">{text}</p>
    {(editor.dirty||editor.inspectorPending||editor.platformPreview||editor.aiPreview)&&<p>Pending work is held in this workspace only. Save accepted changes before leaving; browser Back/Forward or forced navigation may discard unsaved work.</p>}
    {(editor.saveError || editor.loadError || editor.localSaveError) && <p role="alert" className="text-destructive">{editor.saveError || editor.loadError || editor.localSaveError}</p>}
    {editor.refreshWarning && <p role="alert">{editor.refreshWarning}</p>}
    {editor.saveConflict && <><p>Review your draft before reloading. Reloading discards it only after confirmation.</p><button type="button" className="text-primary underline" disabled={editor.saving} onClick={editor.retryModelLoad}>Review latest revision / reload</button></>}
    {editor.saveUnconfirmed && <><p>The response did not match the submitted model. A server write may have occurred. Further Save requests are blocked. Preserve your draft before reviewing the latest revision; reloading discards it only after confirmation.</p><button type="button" className="text-primary underline" disabled={editor.saving} onClick={editor.retryModelLoad}>Review unconfirmed save / reload</button></>}
  </div>;
}
