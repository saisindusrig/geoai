"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import type { ProposalView, ApplicationApproval, DesignObject } from "@/lib/generated/stage1";
import type {EditableModelEditor} from '@/hooks/useEditableModelEditor';

function objectSummary(object: DesignObject) {
  const p = object.parameters;
  const role = object.role.replaceAll("_", " ");
  switch (p.primitiveType) {
    case "BOX": return `${role}: ${p.size.join(" × ")} m`;
    case "CYLINDER": return `${role}: radius ${p.radiusM} m`;
    case "EXTRUDE": case "SURFACE": return `${role}: height ${p.heightM} m`;
    case "SWEEP": return `${role}: width ${p.widthM} m, thickness ${p.thicknessM} m`;
    case "PIPE": return `${role}: radius ${p.radiusM} m`;
    case "CHANNEL": return `${role}: width ${p.widthM} m, depth ${p.depthM} m`;
    case "ARRAY_ALONG_PATH": return `${p.count} ${role}: spacing ${p.spacingM} m`;
    case "ARRAY_ON_GRID": return `${p.rows * p.columns} ${role}: grid ${p.spacingXM} × ${p.spacingYM} m`;
    default: return role;
  }
}

export default function ProposalReview({ projectId, versionId, dirty = false,editor }: { projectId: number; versionId: string; dirty?: boolean;editor?:EditableModelEditor }) {
  return <ScopedProposalReview key={`${projectId}:${versionId}`} projectId={projectId} versionId={versionId} dirty={dirty} editor={editor} />;
}
function ScopedProposalReview({ projectId, versionId, dirty,editor }: { projectId:number;versionId:string;dirty:boolean;editor?:EditableModelEditor }) {
  const base = `/api/projects/${projectId}`;
  const [proposal, setProposal] = useState<ProposalView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);
  const [alternative, setAlternative] = useState<string | null>(null);
  const [builtRevision, setBuiltRevision] = useState<string | null>(null);
  const alive=useRef(true),actionLock=useRef(false),loadSequence=useRef(0);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  const load = useCallback(async () => {
    const sequence=++loadSequence.current;
    const p=await api.get<ProposalView>(`${base}/proposals/versions/${versionId}`);
    if(!alive.current||sequence!==loadSequence.current)return;
    if(p?.id!==versionId||!p.content?.request||!Array.isArray(p.content.request.assets)||!Array.isArray(p.alternatives))throw Error('Proposal identity or content is unavailable. Nothing approved.');
    setProposal(p);
  },[base,versionId]);
  useEffect(() => {
    let live = true;
    void load().catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [load]);
  const act = async (action: "approve" | "reject") => {
    if (!proposal || actionLock.current || !reviewed || (action === "approve" && (!acknowledged || dirty || proposal.status!=="READY_FOR_REVIEW" || !!proposal.alternatives.length&&!alternative)) || (action === "reject" && !["READY_FOR_REVIEW","HAS_ISSUES"].includes(proposal.status))) return;
    // Ref closes the same-tick double-click window before React rerenders.
    actionLock.current=true;
    setBusy(true); setError(null);
    try {
      if (action === "approve") {
        const body: ApplicationApproval = { clientRequestId: `approve-${versionId}`, proposalVersionId: versionId,
          proposalHash: proposal.contentHash, dependencyHash: proposal.dependencyHash, validationHash: proposal.validationHash,
          alternativeId: alternative, acknowledgedAssumptionVersionIds: proposal.content.contract.assumptionVersionIds,
          expectedModelRevisionId: proposal.content.context.modelRevisionId ?? null };
        await api.post(`${base}/proposals/approve`, body);
      } else await api.post(`${base}/proposals/versions/${versionId}/reject`);
      if(alive.current){setAcknowledged(false);await load();}
    } catch (e) { if(alive.current)setError(e instanceof Error ? e.message : "Proposal action failed."); }
    finally { actionLock.current=false;if(alive.current)setBusy(false); }
  };
  const canGenerate = !!proposal?.content.assetProposals?.length && proposal.content.assetProposals.every(a => a.generationEligible);
  const patch = proposal?.content.request.assets.find(asset => asset.buildingPatch)?.buildingPatch;
  const generic = proposal?.content.request.assets.find(asset => asset.ai3dDesign)?.ai3dDesign;
  const preview = proposal?.content.patchPreview as { hostWallId?: string; previousOpening?: { width: number; offset: number }; proposedOpening?: { width: number; offset: number }; affectedComponentIds?: string[] } | null | undefined;
  const generate = async () => {
    if (!proposal || proposal.status !== "APPROVED" || !canGenerate || dirty || actionLock.current) return;
    actionLock.current=true;
    setBusy(true); setError(null);
    try {
      const result = await api.post<{ modelRevisionId: string; scenarioId?: number }>(`${base}/proposals/versions/${versionId}/build`, {});
      if(!alive.current)return;
      if(typeof result.modelRevisionId!=="string"||!/^\d+$/.test(result.modelRevisionId)||Number(result.modelRevisionId)<=0)throw Error('Generation did not confirm a saved revision. Inspect server state before retrying.');
      setBuiltRevision(result.modelRevisionId);
      window.dispatchEvent(new CustomEvent("geoai:concept-built", { detail: { projectId, scenarioId: result.scenarioId } }));
      await load();
    } catch (e) { if(alive.current)setError(e instanceof Error ? e.message : "Concept generation failed."); }
    finally { actionLock.current=false;if(alive.current)setBusy(false); }
  };
  const previewDraft=async()=>{
    if(!editor||!proposal||busy||actionLock.current||dirty||!reviewed)return;
    actionLock.current=true;setBusy(true);setError(null);
    try{await editor.previewSpecialist(versionId,{proposal_hash:proposal.contentHash,dependency_hash:proposal.dependencyHash,validation_hash:proposal.validationHash});}
    catch(e){if(alive.current)setError(e instanceof Error?e.message:'Preview unavailable. No build was invoked.');}
    finally{actionLock.current=false;if(alive.current)setBusy(false);}
  };
  return <section aria-label="Proposal review" className="space-y-2 rounded border border-border p-2">
    {error && <p role="alert">{error}</p>}
    {!proposal ? <Button size="sm" onClick={() => void load().catch(e => setError(e.message))}>Load proposal</Button> : <>
      <p className="font-semibold">{proposal.content.request.title} · v{proposal.version}</p>
      <p>{proposal.status} · Concept only</p>{editor&&<p className="text-xs text-muted-foreground">Proposal record at last read. Current candidate, draft and Save status are shown in the editor review.</p>}
      <Button size="sm" variant="secondary" onClick={() => setReviewed(!reviewed)}>{reviewed ? "Close review" : "Review proposal"}</Button>
      {reviewed && <>
        <p>{proposal.content.request.rationale}</p>
        {patch && <div className="rounded border border-border p-2">
          <p>Proposed change: {patch.operations[0].parameters.operationType.replaceAll("_", " ").toLowerCase()} · {patch.operations[0].targetComponentId}</p>
          {patch.operations[0].parameters.operationType === "MOVE_COMPONENT" && <p>LOCAL ENU movement: {patch.operations[0].parameters.delta.join(" / ")} {patch.operations[0].parameters.unit}</p>}
          {patch.operations[0].parameters.operationType === "ROTATE_COMPONENT" && <p>Rotate: {patch.operations[0].parameters.angleDeg}°</p>}
          {preview?.previousOpening && preview?.proposedOpening && <p>Width: {preview.previousOpening.width} m → {preview.proposedOpening.width} m · Offset: {preview.previousOpening.offset} m → {preview.proposedOpening.offset} m</p>}
          {preview?.hostWallId && <p>Host wall: {preview.hostWallId}</p>}
          <p>Affected components: {preview?.affectedComponentIds?.join(", ")}</p>
          <p>No geometry has been changed yet. Source revision: {patch.sourceModelRevisionId}.</p>
        </div>}
        {generic && <div aria-label="Generic 3D design summary" className="rounded border border-border p-2">
          <p>StruvoCivil understood · preliminary 3D layout</p>
          {!!proposal.content.aiChosenPreviewParameters?.length && <details aria-label="AI-chosen preview parameters" className="my-2">
            <summary className="cursor-pointer text-xs">Component dimensions · preview assumptions</summary>
            <p>PREVIEW_ASSUMPTION · Conceptual values for review. Local visual Z is not survey elevation.</p>
            {proposal.content.aiChosenPreviewParameters.map((entry, i) => <p key={i}>{String(entry.objectId)} · {String(entry.parameter)}: {Array.isArray(entry.value) ? entry.value.join(" × ") : String(entry.value)} {String(entry.unit ?? "")}</p>)}
          </details>}
          {generic.systems.map(system => <div key={system.id}><p>{system.role.replaceAll("_", " ")}</p><p>{generic.objects.filter(object => object.systemId === system.id && !object.templateOnly && !["POINT", "PATH", "POLYGON", "OFFSET"].includes(object.parameters.primitiveType)).map(objectSummary).join("; ")}</p></div>)}
          <p>Site: saved selection · local engineering frame</p>
          <p>Elevation and terrain placement are unvalidated. Local Z is a visual reference.</p>
          {generic.assumptions?.map((assumption, index) => <p key={index}>Preview assumption: {assumption.field} = {assumption.value}. {assumption.reason}</p>)}
          <p>Unknown: {generic.unknowns?.join(", ")}</p>
          <p>No geometry has been changed yet.</p>
        </div>}
        {proposal.content.request.assets.map((a, i) => <p key={i}>{a.name} · {a.assetType}: {a.requirements?.join("; ") || "Concept requirements to be confirmed"}</p>)}
        {proposal.content.assetProposals?.map(a => <div key={a.assetRequestId} className="rounded border border-border p-2">
          <p>{a.displayName} · {a.assetFamily} · {a.proposalState}</p>
          <p>Generation: {a.generationEligible ? "Eligible for specialist review" : "Unavailable"}</p>
          {a.blockers.map((b, i) => <p key={i}>{b}</p>)}
        </div>)}
        {proposal.status !== "REJECTED" && proposal.content.preview && <div aria-label="Temporary proposal preview" className="border border-dashed border-amber-500 p-2 text-amber-300">
          <p>PREVIEW ONLY · saved model unchanged</p>
          <p>Translate {proposal.content.preview.objectIds.join(", ")} · Local XYZ {proposal.content.preview.deltaM.join(", ")} m</p>
          <p>Affected connections require specialist review; they have not been inferred.</p>
        </div>}
        {proposal.content.request.warnings?.map((w, i) => <p key={`w-${i}`}>Warning: {w}</p>)}
        {proposal.validation?.issues.map((issue, i) => <p key={`v-${i}`}>{issue.severity}: {issue.message}</p>)}
        {proposal.content.request.assumptions?.map((a, i) => <p key={`a-${i}`}>Assumption: {a}</p>)}
        {!!proposal.alternatives.length && <label>Alternative<select aria-label="Proposal alternative" value={alternative ?? ""} onChange={e => setAlternative(e.target.value || null)} className="w-full bg-background p-2"><option value="">Select an alternative</option>{proposal.alternatives.map(a => <option key={a.id} value={a.id}>{a.name}: {a.payload.rationale}</option>)}</select></label>}
        {!editor&&<label className="flex gap-2"><input type="checkbox" checked={acknowledged} onChange={e => setAcknowledged(e.target.checked)} />I reviewed the assumptions, warnings and conceptual scope.</label>}
        <div className="flex gap-2">
          {!editor&&<Button size="sm" disabled={busy || dirty || !acknowledged || proposal.status !== "READY_FOR_REVIEW" || !!proposal.alternatives.length && !alternative} onClick={() => void act("approve")}>Approve proposal</Button>}
          <Button size="sm" variant="secondary" disabled={busy || !["READY_FOR_REVIEW", "HAS_ISSUES"].includes(proposal.status)} onClick={() => void act("reject")}>Reject proposal</Button>
          {editor?<Button size="sm" disabled={busy||dirty||!['READY_FOR_REVIEW','APPROVED'].includes(proposal.status)||editor.loading||!editor.baseRevision||editor.saving||editor.inspectorPending||editor.saveUnconfirmed||!!editor.platformPreview||!!editor.aiPreview||!!editor.comparison} onClick={()=>void previewDraft()}>Generate draft preview</Button>:canGenerate && proposal.status === "APPROVED" && <Button size="sm" disabled={busy || dirty} onClick={() => void generate()}>{patch ? "Apply approved building patch" : generic ? "Approve & Generate 3D" : "Generate building concept"}</Button>}
        </div>
        {dirty && patch && <p>Save or reconcile manual edits before applying this patch.</p>}
        {dirty && generic && <p>Save or reconcile manual edits before generating this design.</p>}
        {editor&&<p>Editor previews support only independent conceptual boxes on a current saved model. Unsupported specialist operations fail without invoking the legacy build. Review and Apply in the candidate panel; Save remains separate.</p>}
        {builtRevision && <p role="status">{patch ? "Building patch" : generic ? "Generic 3D concept" : "Building concept"} saved as revision {builtRevision}. Reload the saved model to inspect it. Previous revisions remain available.</p>}
        <p className="text-muted-foreground">{patch ? "Approval permits only this exact saved-revision patch. Structural adequacy and code compliance remain unvalidated." : generic ? "Approval permits only this preliminary primitive composition. Engineering adequacy remains unvalidated." : canGenerate ? "Approval permits this typed building concept to generate. Structural adequacy and code compliance remain unvalidated." : "Approval records concept review. Generation requires a supported typed specialist specification."}</p>
      </>}
    </>}
  </section>;
}
