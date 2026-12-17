"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { publishAssistantContext } from "@/lib/site-assistant";
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import ProposalReview from './ProposalReview';
import SpecialistProposalAuthor from './SpecialistProposalAuthor';

type Props = { projectId: number; selectedIds: string[]; revisionId: number | null; dirty: boolean; editor?:EditableModelEditor;siteGeometry?: import("@/lib/types").GeoJSONGeometry | null };

/** All previous entry points open the one root-mounted StruvoCivil Gemini assistant. */
export default function PersistentAssistant({ projectId, selectedIds, revisionId, dirty,editor }: Props) {
  const [input,setInput]=useState(''),[version,setVersion]=useState<{scope:string;id:string}|null>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const scope=`${projectId}:${editor?.document?.scenario_id}:${revisionId}`;
  const selection = selectedIds.join("\u0000");
  useEffect(() => { publishAssistantContext({ project_id: projectId, selected_ids: selection ? selection.split("\u0000") : [], revision_id: revisionId, dirty }); }, [projectId, selection, revisionId, dirty]);
  useEffect(() => {
    if (version?.scope !== scope) return;
    reviewHeading.current?.scrollIntoView?.({ block: "start" });
    reviewHeading.current?.focus({ preventScroll: true });
  }, [scope, version]);

  return <div className="space-y-3 p-3 text-sm">
    {editor && <>
      <p className="text-xs text-muted-foreground">Propose a conceptual change, then review its 3D preview before applying it to the draft.</p>
      <details key={scope} className="workspace-inspector-disclosure">
        <summary>Create a box proposal</summary>
        <div className="pb-2">
          <SpecialistProposalAuthor editor={editor} projectId={projectId} onCreated={id => { setInput(id); setVersion({ scope, id }); }} />
        </div>
      </details>
      <details className="workspace-inspector-disclosure">
        <summary>Review an existing specialist proposal</summary>
        <form className="space-y-2 pb-3" onSubmit={event => {
          event.preventDefault();
          if (/^[A-Za-z0-9_.:-]{1,128}$/.test(input.trim()) && !dirty && !editor.saving) setVersion({ scope, id: input.trim() });
        }}>
          <p className="text-xs text-muted-foreground">Enter the version ID from your proposal or Assistant conversation.</p>
          <label className="block text-xs font-medium">Proposal version ID<input className="mt-1 w-full rounded border border-border bg-background px-2 py-1.5" value={input} onChange={event => setInput(event.target.value)} maxLength={128} /></label>
          {dirty && <p className="text-xs text-muted-foreground">Finish pending edits and save the draft before reviewing a proposal.</p>}
          <Button type="submit" size="sm" disabled={!/^[A-Za-z0-9_.:-]{1,128}$/.test(input.trim()) || dirty || editor.saving}>Review saved proposal</Button>
        </form>
      </details>
    </>}
    {editor && version?.scope === scope && <section className="space-y-2">
      <h3 ref={reviewHeading} tabIndex={-1} className="text-sm font-semibold">Proposal review</h3>
      <ProposalReview projectId={projectId} versionId={version.id} dirty={dirty} editor={editor} />
    </section>}
    <div className="space-y-1.5 border-t border-border pt-2">
      <p className="text-xs text-muted-foreground">For questions and past conversations, open the project Assistant.</p>
      <Button type="button" size="sm" variant="secondary" onClick={() => window.dispatchEvent(new Event("geoai:open-site-assistant"))}>Open StruvoCivil Assistant</Button>
    </div>
  </div>;
}
