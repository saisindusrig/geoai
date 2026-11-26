"use client";

import { useEffect,useState } from "react";
import { publishAssistantContext } from "@/lib/site-assistant";
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';
import ProposalReview from './ProposalReview';
import SpecialistProposalAuthor from './SpecialistProposalAuthor';

type Props = { projectId: number; selectedIds: string[]; revisionId: number | null; dirty: boolean; editor?:EditableModelEditor;siteGeometry?: import("@/lib/types").GeoJSONGeometry | null };

/** All previous entry points open the one root-mounted Nebius assistant. */
export default function PersistentAssistant({ projectId, selectedIds, revisionId, dirty,editor }: Props) {
  const [input,setInput]=useState(''),[version,setVersion]=useState<{scope:string;id:string}|null>(null);
  const scope=`${projectId}:${editor?.document?.scenario_id}:${revisionId}`;
  const selection = selectedIds.join("\u0000");
  useEffect(() => { publishAssistantContext({ project_id: projectId, selected_ids: selection ? selection.split("\u0000") : [], revision_id: revisionId, dirty }); }, [projectId, selection, revisionId, dirty]);
  return <div className="space-y-3 p-4 text-sm"><p>The site-wide StruvoCivil Assistant uses Nebius with your current page and selection.</p><button className="underline" onClick={() => window.dispatchEvent(new Event("geoai:open-site-assistant"))}>Open StruvoCivil Assistant</button><p className="text-xs text-muted-foreground">Existing saved conversations remain available in Assistant history. Model changes and numerical analyses require review and approval in their existing tools.</p>{editor&&<SpecialistProposalAuthor key={scope} editor={editor} projectId={projectId} onCreated={id=>{setInput(id);setVersion({scope,id});}}/>}{editor&&<details><summary>Review an existing specialist proposal</summary><p>Use a proposal version from the existing conversation. This does not request paid AI inference or create an account.</p><label>Proposal version ID<input className="w-full rounded border border-border bg-background p-2" value={input} onChange={e=>setInput(e.target.value)} maxLength={128}/></label><button disabled={!/^[A-Za-z0-9_.:-]{1,128}$/.test(input.trim())||dirty||editor.saving} onClick={()=>setVersion({scope,id:input.trim()})}>Review saved proposal</button></details>}{editor&&version?.scope===scope&&<ProposalReview projectId={projectId} versionId={version.id} dirty={dirty} editor={editor}/>}</div>;
}
