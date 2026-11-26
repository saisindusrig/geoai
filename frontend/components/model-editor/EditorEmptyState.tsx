"use client";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { Button } from "@/components/ui/button";
export default function EditorEmptyState({editor}:{editor:Pick<EditableModelEditor,"loading"|"loadError"|"retryModelLoad">}){
  return <div className="space-y-3 p-4">
    {editor.loading?<p role="status">Loading saved model revision…</p>:editor.loadError?<><p role="alert" className="text-xs text-destructive">Saved model could not be opened: {editor.loadError}</p><Button size="sm" variant="secondary" onClick={editor.retryModelLoad}>Retry saved model</Button></>:<><p>No editable model document</p><p className="text-xs text-muted-foreground">Use the existing model creation or reviewed import workflow. A visible reference model alone does not establish editable geometry or engineering adequacy.</p></>}
  </div>;
}
