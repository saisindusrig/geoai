"use client";

import { useState } from "react";
import { ScanLine } from "lucide-react";
import { useProjectStore } from "@/stores/projectStore";
import { api, ApiError } from "@/lib/api";
import { GenerationEvaluationSummary, GenerationIssueCard, routingIssue, type GenerationEvaluation, type RoutingIssue } from "@/components/workspace/GenerationFeedback";
import type { AssistantContext, ToolResult } from "@/lib/site-assistant";
import { VerificationSummaryCard } from "./UniversalEngineeringCards";

type Item = {
  id: string; name: string; error?: string; stepPreflight: boolean; ifcPreflight: boolean;
  missingBim: string[]; missingReferences: string[];
  ifc4?: {entity: string};
  cad?: {source: string; assumptions: string[]; profile: string; solids: number};
  quantity?: {measured: {mass_kg?: number}; mismatches: string[]};
  display?: {unit: string; centroid: number[]; surfaceArea: number; volume: number;
    section?: {area: number; iy: number; iz: number}};
};
type Report = {
  revisionId: number; notice: string; items: Item[]; inspected: number; total: number;
  nextOffset: number | null; isolatedInSelection: string[];
  engineeringEvaluation?: GenerationEvaluation;
  contacts: {ids: string[]; kind: string; gap_mm?: number; overlap_m3?: number}[];
  changes?: {previousRevisionId: number; added: {count: number}; removed: {count: number}; changed: {count: number}};
};
const number = (v: number) => Number(v.toPrecision(7)).toString();

function Part({ item }: { item: Item }) {
  const d = item.display, mass = item.quantity?.measured.mass_kg;
  return <details className="border-t border-border py-1.5">
    <summary className="cursor-pointer break-words font-medium">{item.name} · {item.ifc4?.entity || "Check geometry"}</summary>
    {item.error && <p>Native measurements unavailable for this component.</p>}
    {d && <div className="space-y-1 py-1 tabular-nums">
      <p>{item.cad?.profile} · {item.cad?.solids} solids · {item.cad?.source}</p>
      <p>Per instance · {number(d.volume)} {d.unit}³ · {number(d.surfaceArea)} {d.unit}²</p>
      {mass != null && <p>Line mass · {number(mass)} kg</p>}
      <p>World centroid ({d.unit}) · {d.centroid.map(number).join(", ")}</p>
      {d.section && <p>Section · {number(d.section.area)} {d.unit}²<br/>Iy {number(d.section.iy)} · Iz {number(d.section.iz)} {d.unit}⁴</p>}
      <p>STEP {item.stepPreflight ? "preflight passed" : "needs review"} · IFC4 {item.ifcPreflight ? "preflight passed" : "needs review"}</p>
      {item.cad?.assumptions.map((note, i) => <p key={i}>{note}</p>)}
      {!!item.quantity?.mismatches.length && <p>Saved quantity differences · {item.quantity.mismatches.join(", ")}</p>}
    </div>}
    {!!item.missingBim.length && <p>Missing BIM data · {item.missingBim.join(", ")}</p>}
    {!!item.missingReferences.length && <p>Missing parts · {item.missingReferences.join(", ")}</p>}
    <details><summary className="cursor-pointer">Dimensions, properties and evidence</summary>
      <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all text-[11px]">{JSON.stringify(item, null, 2)}</pre>
    </details>
  </details>;
}

export function SavedCadInspection({ context, inHeader = false }: { context: AssistantContext; inHeader?: boolean }) {
  const [unit, setUnit] = useState("m");
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const count = context.selected_ids.length;
  async function inspect(offset: number) {
    setPending(true);
    setError("");
    try {
      const data = await api.post<Report>("/api/assistant/inspect-cad", {
        project_id: context.project_id, revision_id: context.revision_id,
        component_ids: context.selected_ids, display_unit: unit, offset,
      });
      setReport(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check the saved revision and try a smaller selection.");
    } finally { setPending(false); }
  }
  if (!context.revision_id) return null;
  const changes = report?.changes;
  return <details className={inHeader ? "assistant-cad-menu" : "max-h-[45%] shrink-0 overflow-auto border-b border-border bg-muted/30 px-3 py-2 text-xs"}
    onKeyDown={event => {
      const details = event.currentTarget;
      if (!inHeader || !details.open || event.key !== "Escape") return;
      event.preventDefault();
      details.open = false;
      details.querySelector("summary")?.focus();
    }}
    onBlur={event => {
      if (inHeader && event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
    }}>
    {inHeader ? <summary aria-label="Inspect CAD & BIM" title="Inspect CAD & BIM"><ScanLine size={16} aria-hidden="true" /><span>Inspect CAD &amp; BIM</span></summary> :
      <summary className="cursor-pointer font-medium">Inspect CAD &amp; BIM · {count ? count + " selected" : "saved model"}</summary>}
    <div className={inHeader ? "assistant-cad-content" : undefined}>
    <p className="my-2 text-muted-foreground">Revision {context.revision_id} · Read-only inspection without AI inference</p>
    {context.dirty ? <p>Save or discard changes to inspect the saved model.</p> : count > 16 ?
      <p>Select up to 16 parts for a contact check, or clear the selection to browse the model.</p> :
      <div className="flex items-center gap-2 pb-2">
        <select className="rounded border border-border bg-background p-1" aria-label="Measurement unit" value={unit} disabled={pending}
          onChange={e => { setUnit(e.target.value); setReport(undefined); }}>
          {["m", "mm", "cm", "ft", "in"].map(u => <option key={u}>{u}</option>)}
        </select>
        <button type="button" className="assistant-secondary" disabled={pending} onClick={() => void inspect(0)}>
          {pending ? "Inspecting…" : count ? "Inspect selection" : "Inspect first 16 parts"}
        </button>
      </div>}
    {error && <p role="alert">{error}</p>}
    {report && !context.dirty && <div className="space-y-1.5 break-words">
      <p role="status">{report.inspected} of {report.total} parts · {report.contacts.length} contact pairs</p>
      {report.engineeringEvaluation && <GenerationEvaluationSummary evaluation={report.engineeringEvaluation} />}
      {changes && <p>Since revision {changes.previousRevisionId} · {changes.added.count} added, {changes.changed.count} changed, {changes.removed.count} removed</p>}
      {report.contacts.map((pair,i) => <p key={i}>{pair.ids.join(" / ")} · {pair.kind}
        {pair.overlap_m3 ? " · " + number(pair.overlap_m3) + " m³" : pair.gap_mm != null && " · " + number(pair.gap_mm) + " mm"}</p>)}
      {!!report.isolatedInSelection.length && <p>Isolated in selection · {report.isolatedInSelection.join(", ")}</p>}
      {report.items.map(item => <Part key={item.id} item={item}/>)}
      <p className="text-muted-foreground">{report.notice}</p>
      {report.nextOffset !== null && <button type="button" className="assistant-link" disabled={pending}
        onClick={() => void inspect(report.nextOffset!)}>Inspect next page</button>}
    </div>}
    </div>
  </details>;
}

export function ProposalReview({ result, context, busy }: {result: ToolResult; context: AssistantContext; busy: boolean}) {
  const [pending, setPending] = useState(false);
  const [outcome, setOutcome] = useState<ToolResult>();
  const [error, setError] = useState("");
  const [issue, setIssue] = useState<RoutingIssue>();
  const allowInitialDirty =
    result.requestRevisionId == null &&
    context.revision_id == null &&
    (result.name === "build_master_structure" ||
      result.name === "generate_3d_model" ||
      result.name === "synthesize_universal_structure");
  const changed = (!allowInitialDirty && context.dirty) || result.projectId !== context.project_id ||
    result.requestRevisionId !== context.revision_id || JSON.stringify(context.selected_ids) !== JSON.stringify(result.selectedIds);
  async function approve() {
    setPending(true);
    setIssue(undefined);
    try {
      const accepted = await api.post<ToolResult>("/api/assistant/approve-proposal", {
        ...context, task_id: result.taskId, proposal_id: result.proposalId, approve: true,
      });
      setOutcome(accepted);
      if (accepted.jobId) window.dispatchEvent(new CustomEvent("geoai:design-job-started", {detail: accepted}));
      if (
        accepted.kind === "model_updated" ||
        accepted.kind === "master_build_0_to_100" ||
        accepted.kind === "universal_structure_synthesized"
      ) {
        window.dispatchEvent(new CustomEvent("geoai:model-updated", {detail: accepted}));
      }
      if (accepted.kind === "master_build_0_to_100") {
        window.dispatchEvent(new CustomEvent("geoai:concept-built", {detail: accepted}));
        if (accepted.progressiveReveal !== false) useProjectStore.getState().startProgressiveLayerBuild(accepted.buildStages, accepted.structureLabel);
      }
    } catch (e) {
      const routing = e instanceof ApiError ? routingIssue(e.detail) : undefined;
      if (routing) setIssue(routing);
      else setError(e instanceof Error ? e.message : "Recheck this proposal against the current saved revision.");
    } finally { setPending(false); }
  }
  const check = result.name === "run_structural_check" || result.name === "verify_and_repair_3d_model";
  const isUniversalSynthesis = result.name === "synthesize_universal_structure";
  return <details open={isUniversalSynthesis || undefined} className="assistant-proposal-review my-2 rounded-md border border-border p-2 text-xs">
    <summary className="cursor-pointer font-medium">
      {isUniversalSynthesis
        ? "Review verified 3D structure proposal"
        : result.name === "generate_3d_model" || result.name === "build_master_structure"
          ? "Review 3D model proposal"
          : `Review · ${result.name?.replaceAll("_", " ")}`}
    </summary>
    <p className="mt-2">Project {result.projectId} · {result.revisionId ? "Revision " + result.revisionId : "New model"}</p>
    <p>{check ? "Run a preliminary check only." : "This action can save a new revision or start a generation job."}</p>
    {result.verificationReport && (
      <VerificationSummaryCard report={result.verificationReport} />
    )}
    {isUniversalSynthesis ? (
      <details className="my-2">
        <summary className="cursor-pointer text-[11px] text-muted-foreground">Proposal digest &amp; blueprint payload</summary>
        <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify({verificationDigest: result.verificationDigest, selection: result.selectedIds, inputs: result.arguments}, null, 2)}</pre>
      </details>
    ) : (
      <pre className="my-2 max-h-56 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify({selection: result.selectedIds, inputs: result.arguments}, null, 2)}</pre>
    )}
    {outcome ? <><p role="status">Request accepted. Review the result in the project.</p>
      <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(outcome,null,2)}</pre></> :
      changed ? <p>The saved context changed. Request a new proposal.</p> :
      <button type="button" className="assistant-secondary" disabled={pending || busy || !!error}
        onClick={() => void approve()}>{pending ? "Submitting…" : check ? "Run reviewed check" : "Approve and apply change"}</button>}
    {error && <p role="alert">{error}</p>}
    {issue && <GenerationIssueCard issue={issue} />}
  </details>;
}
