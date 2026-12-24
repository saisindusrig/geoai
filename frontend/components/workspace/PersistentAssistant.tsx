"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { publishAssistantContext } from "@/lib/site-assistant";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";

type Props = {
  projectId: number;
  selectedIds: string[];
  revisionId: number | null;
  dirty: boolean;
  editor?: EditableModelEditor;
  siteGeometry?: import("@/lib/types").GeoJSONGeometry | null;
};

/** All previous entry points open the one root-mounted StruvoCivil Gemini assistant. */
export default function PersistentAssistant({ projectId, selectedIds, revisionId, dirty }: Props) {
  const selection = selectedIds.join("\u0000");

  useEffect(() => {
    publishAssistantContext({
      project_id: projectId,
      selected_ids: selection ? selection.split("\u0000") : [],
      revision_id: revisionId,
      dirty,
    });
  }, [projectId, selection, revisionId, dirty]);

  return (
    <div className="space-y-3 p-3 text-sm">
      <div className="space-y-1.5">
        <p className="text-xs text-muted-foreground">
          Open the project Assistant to propose design changes, run engineering checks, and review past conversations.
        </p>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          onClick={() => window.dispatchEvent(new Event("geoai:open-site-assistant"))}
        >
          Open StruvoCivil Assistant
        </Button>
      </div>
    </div>
  );
}
