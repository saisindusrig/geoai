"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  Archive,
  Box,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Crosshair,
  Flame,
  Layers,
  Loader2,
  RotateCcw,
  ScanEye,
  ScanLine,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useProjectStore } from "@/stores/projectStore";
import { api, ApiError } from "@/lib/api";
import {
  GenerationEvaluationSummary,
  GenerationIssueCard,
  routingIssue,
  type GenerationEvaluation,
  type RoutingIssue,
} from "@/components/workspace/GenerationFeedback";
import {
  acceptAssistantDraft,
  dismissAssistantDraft,
  type AssistantContext,
  type ToolResult,
  type UniversalBoqItem,
} from "@/lib/site-assistant";
import { VerificationSummaryCard } from "./UniversalEngineeringCards";

type Item = {
  id: string;
  name: string;
  error?: string;
  stepPreflight: boolean;
  ifcPreflight: boolean;
  missingBim: string[];
  missingReferences: string[];
  ifc4?: { entity: string };
  cad?: { source: string; assumptions: string[]; profile: string; solids: number };
  quantity?: { measured: { mass_kg?: number }; mismatches: string[] };
  display?: {
    unit: string;
    centroid: number[];
    surfaceArea: number;
    volume: number;
    section?: { area: number; iy: number; iz: number };
  };
};

type Report = {
  revisionId: number;
  notice: string;
  items: Item[];
  inspected: number;
  total: number;
  nextOffset: number | null;
  isolatedInSelection: string[];
  engineeringEvaluation?: GenerationEvaluation;
  contacts: { ids: string[]; kind: string; gap_mm?: number; overlap_m3?: number }[];
  changes?: {
    previousRevisionId: number;
    added: { count: number };
    removed: { count: number };
    changed: { count: number };
  };
};

const number = (v: number) => Number(v.toPrecision(7)).toString();

function Part({ item }: { item: Item }) {
  const d = item.display;
  const mass = item.quantity?.measured.mass_kg;
  return (
    <details className="border-t border-border py-1.5">
      <summary className="cursor-pointer break-words font-medium">
        {item.name} · {item.ifc4?.entity || "Check geometry"}
      </summary>
      {item.error && <p>Native measurements unavailable for this component.</p>}
      {d && (
        <div className="space-y-1 py-1 tabular-nums">
          <p>
            {item.cad?.profile} · {item.cad?.solids} solids · {item.cad?.source}
          </p>
          <p>
            Per instance · {number(d.volume)} {d.unit}³ · {number(d.surfaceArea)} {d.unit}²
          </p>
          {mass != null && <p>Line mass · {number(mass)} kg</p>}
          <p>
            World centroid ({d.unit}) · {d.centroid.map(number).join(", ")}
          </p>
          {d.section && (
            <p>
              Section · {number(d.section.area)} {d.unit}²
              <br />
              Iy {number(d.section.iy)} · Iz {number(d.section.iz)} {d.unit}⁴
            </p>
          )}
          <p>
            STEP {item.stepPreflight ? "preflight passed" : "needs review"} · IFC4{" "}
            {item.ifcPreflight ? "preflight passed" : "needs review"}
          </p>
          {item.cad?.assumptions.map((note, i) => (
            <p key={i}>{note}</p>
          ))}
          {!!item.quantity?.mismatches.length && (
            <p>Saved quantity differences · {item.quantity.mismatches.join(", ")}</p>
          )}
        </div>
      )}
      {!!item.missingBim.length && <p>Missing BIM data · {item.missingBim.join(", ")}</p>}
      {!!item.missingReferences.length && (
        <p>Missing parts · {item.missingReferences.join(", ")}</p>
      )}
      <details>
        <summary className="cursor-pointer">Dimensions, properties and evidence</summary>
        <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all text-[11px]">
          {JSON.stringify(item, null, 2)}
        </pre>
      </details>
    </details>
  );
}

export function SavedCadInspection({
  context,
  inHeader = false,
}: {
  context: AssistantContext;
  inHeader?: boolean;
}) {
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
        project_id: context.project_id,
        revision_id: context.revision_id,
        component_ids: context.selected_ids,
        display_unit: unit,
        offset,
      });
      setReport(data);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Check the saved revision and try a smaller selection.",
      );
    } finally {
      setPending(false);
    }
  }

  if (!context.revision_id) return null;
  const changes = report?.changes;

  return (
    <details
      className={
        inHeader
          ? "assistant-cad-menu"
          : "max-h-[45%] shrink-0 overflow-auto border-b border-border bg-muted/30 px-3 py-2 text-xs"
      }
      onKeyDown={(event) => {
        const details = event.currentTarget;
        if (!inHeader || !details.open || event.key !== "Escape") return;
        event.preventDefault();
        details.open = false;
        details.querySelector("summary")?.focus();
      }}
      onBlur={(event) => {
        if (
          inHeader &&
          event.relatedTarget &&
          !event.currentTarget.contains(event.relatedTarget)
        ) {
          event.currentTarget.open = false;
        }
      }}
    >
      {inHeader ? (
        <summary aria-label="Inspect CAD & BIM" title="Inspect CAD & BIM">
          <ScanLine size={15} aria-hidden="true" />
          <span>Inspect CAD &amp; BIM</span>
        </summary>
      ) : (
        <summary className="cursor-pointer font-medium">
          Inspect CAD &amp; BIM · {count ? `${count} selected` : "saved model"}
        </summary>
      )}
      <div className={inHeader ? "assistant-cad-content" : undefined}>
        <p className="my-2 text-muted-foreground">
          Revision {context.revision_id} · Read-only inspection without AI inference
        </p>
        {context.dirty ? (
          <p>Save or discard changes to inspect the saved model.</p>
        ) : count > 16 ? (
          <p>
            Select up to 16 parts for a contact check, or clear the selection to browse the
            model.
          </p>
        ) : (
          <div className="flex items-center gap-2 pb-2">
            <select
              className="rounded border border-border bg-background p-1"
              aria-label="Measurement unit"
              value={unit}
              disabled={pending}
              onChange={(e) => {
                setUnit(e.target.value);
                setReport(undefined);
              }}
            >
              {["m", "mm", "cm", "ft", "in"].map((u) => (
                <option key={u}>{u}</option>
              ))}
            </select>
            <button
              type="button"
              className="assistant-secondary"
              disabled={pending}
              onClick={() => void inspect(0)}
            >
              {pending ? "Inspecting…" : count ? "Inspect selection" : "Inspect first 16 parts"}
            </button>
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        {report && !context.dirty && (
          <div className="space-y-1.5 break-words">
            <p role="status">
              {report.inspected} of {report.total} parts · {report.contacts.length} contact pairs
            </p>
            {report.engineeringEvaluation && (
              <GenerationEvaluationSummary evaluation={report.engineeringEvaluation} />
            )}
            {changes && (
              <p>
                Since revision {changes.previousRevisionId} · {changes.added.count} added,{" "}
                {changes.changed.count} changed, {changes.removed.count} removed
              </p>
            )}
            {report.contacts.map((pair, i) => (
              <p key={i}>
                {pair.ids.join(" / ")} · {pair.kind}
                {pair.overlap_m3
                  ? ` · ${number(pair.overlap_m3)} m³`
                  : pair.gap_mm != null && ` · ${number(pair.gap_mm)} mm`}
              </p>
            ))}
            {!!report.isolatedInSelection.length && (
              <p>Isolated in selection · {report.isolatedInSelection.join(", ")}</p>
            )}
            {report.items.map((item) => (
              <Part key={item.id} item={item} />
            ))}
            <p className="text-muted-foreground">{report.notice}</p>
            {report.nextOffset !== null && (
              <button
                type="button"
                className="assistant-link"
                disabled={pending}
                onClick={() => void inspect(report.nextOffset!)}
              >
                Inspect next page
              </button>
            )}
          </div>
        )}
      </div>
    </details>
  );
}

type TierCounts = {
  structure: number;
  envelope: number;
  foundations: number;
  connections: number;
  total: number;
};

function computeTierBreakdown(result: ToolResult): TierCounts {
  const counts: TierCounts = {
    structure: 0,
    envelope: 0,
    foundations: 0,
    connections: 0,
    total: 0,
  };

  const classify = (catalogId: string, category: string, n: number) => {
    const key = `${catalogId} ${category}`.toLowerCase();
    if (/geo\.|foundation|pile|footing|caisson|raft|pier_cap/.test(key)) {
      counts.foundations += n;
    } else if (/arch_|curtain|glaz|roof|cladding|panel|shell|facade|envelope|skylight/.test(key)) {
      counts.envelope += n;
    } else if (/conn|baseplate|gusset|bolt|anchor|pin|splice|joint|mero/.test(key)) {
      counts.connections += n;
    } else {
      counts.structure += n;
    }
    counts.total += n;
  };

  const boq: UniversalBoqItem[] | undefined = result.verificationReport?.universalBoq;
  if (Array.isArray(boq) && boq.length > 0) {
    for (const item of boq) {
      const n = typeof item.count === "number" && item.count > 0 ? item.count : 1;
      classify(item.catalogId || "", item.category || "", n);
    }
    return counts;
  }

  const bp = (result.arguments?.blueprint ?? null) as Record<string, unknown> | null;
  if (bp && typeof bp === "object") {
    const members = Array.isArray(bp.members) ? bp.members.length : 0;
    const panels = Array.isArray(bp.panels) ? bp.panels.length : 0;
    const cables = Array.isArray(bp.cables) ? bp.cables.length : 0;
    const footings = Array.isArray(bp.footings) ? bp.footings.length : 0;
    const connections = Array.isArray(bp.connections) ? bp.connections.length : 0;
    counts.structure = members + cables;
    counts.envelope = panels;
    counts.foundations = footings;
    counts.connections = connections;
    counts.total = counts.structure + counts.envelope + counts.foundations + counts.connections;
  }
  return counts;
}

/**
 * Clean emerald-accented Structure Applied & Saved Card.
 * Replaces raw JSON approval dumps with a crisp status banner, revision/component/GLB pills,
 * 1-click non-dirty viewport actions, and collapsed technical metadata.
 */
export function StructureAppliedCard({
  outcome,
  title,
}: {
  outcome: ToolResult;
  title?: string;
}) {
  const heatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const setHeatmapEnabled = useProjectStore((s) => s.setUtilizationHeatmapEnabled);
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);

  const resolvedTitle =
    outcome.title ||
    outcome.structureLabel ||
    title ||
    "Structure Applied & Saved";
  const revLabel =
    typeof outcome.revisionNumber === "number"
      ? `Revision #${outcome.revisionNumber}`
      : typeof outcome.revisionId === "number"
        ? `Revision #${outcome.revisionId}`
        : null;
  const compCount =
    outcome.universalComponentCount ?? outcome.componentCount ?? null;
  const hasGlb = typeof outcome.glbUrl === "string" && outcome.glbUrl.trim().length > 0;

  const techMeta = [
    outcome.scenarioId != null ? { k: "Scenario ID", v: String(outcome.scenarioId) } : null,
    outcome.revisionId != null ? { k: "Revision ID", v: String(outcome.revisionId) } : null,
    outcome.capabilityId ? { k: "Capability", v: outcome.capabilityId } : null,
    outcome.generationRequestHash ? { k: "Request Hash", v: outcome.generationRequestHash } : null,
    outcome.verificationDigest ? { k: "Verification Digest", v: outcome.verificationDigest } : null,
    hasGlb ? { k: "GLB Asset", v: outcome.glbUrl! } : null,
  ].filter((item): item is { k: string; v: string } => item !== null);

  return (
    <div
      role="status"
      aria-label={`Structure Applied & Saved: ${resolvedTitle}`}
      className="my-2 overflow-hidden rounded-xl border border-emerald-200 border-l-4 border-l-emerald-600 bg-white shadow-xs dark:border-[#4ADE80]/40 dark:bg-[#25272B]"
    >
      <div className="bg-emerald-50/60 px-3 py-2.5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex min-w-0 items-start gap-2">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-[#4ADE80]" />
            <div className="min-w-0">
              <div className="text-[10.5px] font-semibold uppercase tracking-wide text-emerald-700 dark:text-[#86EFAC]">
                Structure Applied &amp; Saved
              </div>
              <div className="truncate text-[13px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                {resolvedTitle}
              </div>
            </div>
          </div>
          {revLabel && (
            <span className="shrink-0 rounded-full bg-emerald-100 px-2 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums text-emerald-800 dark:bg-[#1E3829] dark:text-[#86EFAC]">
              {revLabel}
            </span>
          )}
        </div>

        {/* Metadata pills */}
        <div className="mt-2 flex flex-wrap items-center gap-1.5 font-mono text-[10px] tabular-nums">
          {compCount !== null && (
            <span className="inline-flex items-center gap-1 rounded bg-white px-2 py-0.5 font-medium text-[#334155] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:ring-[#383C44]">
              <Box className="h-3 w-3 text-[#0F766E] dark:text-white" />
              <span>{compCount} Universal Components</span>
            </span>
          )}
          <span
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium ring-1 ${
              hasGlb
                ? "bg-emerald-50 text-emerald-800 ring-emerald-200 dark:bg-[#182C21] dark:text-[#86EFAC] dark:ring-[#4ADE80]/35"
                : "bg-white text-[#475569] ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]"
            }`}
          >
            <Layers className="h-3 w-3" />
            <span>{hasGlb ? "GLB Ready" : "3D Scene Synced"}</span>
          </span>
        </div>
      </div>

      {/* 1-click non-dirty viewport actions */}
      <div className="flex flex-wrap items-center gap-1.5 border-t border-[#E2E8F0] bg-white px-3 py-2 dark:bg-[#25272B] dark:border-[#383C44]">
        <button
          type="button"
          onClick={() => window.dispatchEvent(new Event("geoai:fit-project"))}
          className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[11px] font-medium text-[#0F172A] transition-colors hover:border-[#0F766E] hover:bg-[#F0FDFA] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:bg-white/10 dark:hover:text-white"
        >
          <Crosshair className="h-3 w-3" />
          <span>Focus 3D Model</span>
        </button>

        <button
          type="button"
          onClick={() => setHeatmapEnabled(!heatmapEnabled)}
          aria-pressed={heatmapEnabled}
          className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            heatmapEnabled
              ? "bg-[#0F766E] text-white dark:bg-white dark:text-[#18191C]"
              : "border border-[#E2E8F0] bg-[#F8FAFC] text-[#334155] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:border-white dark:hover:text-white"
          }`}
        >
          <Flame className="h-3 w-3" />
          <span>FEA DCR Heatmap</span>
        </button>

        <button
          type="button"
          onClick={() => setXrayMode(xrayMode === "concrete" ? "off" : "concrete")}
          aria-pressed={xrayMode === "concrete"}
          className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            xrayMode === "concrete"
              ? "bg-[#0F766E] text-white dark:bg-white dark:text-[#18191C]"
              : "border border-[#E2E8F0] bg-[#F8FAFC] text-[#334155] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:border-white dark:hover:text-white"
          }`}
        >
          <ScanEye className="h-3 w-3" />
          <span>X-Ray Rebar</span>
        </button>
      </div>

      {/* Collapsed technical metadata disclosure */}
      {techMeta.length > 0 && (
        <details className="border-t border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-[10.5px] text-[#64748B] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
          <summary className="cursor-pointer font-medium text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]">
            Technical metadata
          </summary>
          <dl className="mt-1.5 space-y-1 font-mono text-[10px]">
            {techMeta.map((row) => (
              <div key={row.k} className="flex items-start justify-between gap-2">
                <dt className="shrink-0 text-[#64748B] dark:text-[#B8C0CC]">{row.k}</dt>
                <dd className="min-w-0 break-all text-right text-[#0F172A] dark:text-[#F1F2F4]">{row.v}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </div>
  );
}

export function ProposalReview({
  result,
  context,
  busy,
  actorRole,
  superseded = false,
  hideVerificationCard = false,
  taskFailed = false,
  onApproved,
  onDismissed,
  onExportDossier,
  onRequestFix,
}: {
  result: ToolResult;
  context: AssistantContext;
  busy: boolean;
  actorRole?: "owner" | "editor" | "reviewer" | "viewer";
  superseded?: boolean;
  hideVerificationCard?: boolean;
  taskFailed?: boolean;
  onApproved?: (outcome: ToolResult) => void;
  onDismissed?: () => void;
  onExportDossier?: () => void;
  onRequestFix?: (prompt: string) => void;
}) {
  const pipelineActorRole = useProjectStore((s) => s.pipelineActorRole);
  const studioWorkingStates = useProjectStore((s) => s.studioWorkingStates);
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const effectiveRole =
    actorRole ??
    studioWorkingStates[activeStudio]?.permissions?.role ??
    pipelineActorRole ??
    "viewer";
  const isProjectOwner = effectiveRole === "owner";
  const isEditor = effectiveRole === "editor";
  const isNewProjectDraft = result.draft?.targetScope === "new_project";
  const canAcceptDraft = isProjectOwner || isEditor || isNewProjectDraft;
  const draftAcceptTarget: "project_head" | "working_branch" | "new_project" = isNewProjectDraft
    ? "new_project"
    : isProjectOwner
      ? "project_head"
      : "working_branch";
  const [pending, setPending] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [outcome, setOutcome] = useState<ToolResult>();
  const [dismissed, setDismissed] = useState(false);
  const [error, setError] = useState("");
  const [issue, setIssue] = useState<RoutingIssue>();
  const [expandedSuperseded, setExpandedSuperseded] = useState(false);

  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [pending]);

  const tiers = useMemo(() => computeTierBreakdown(result), [result]);

  const allowInitialDirty =
    result.requestRevisionId == null &&
    context.revision_id == null &&
    (result.name === "build_master_structure" ||
      result.name === "compose_mega_project" ||
      result.name === "generate_3d_model" ||
      result.name === "synthesize_universal_structure");
  const changed =
    (!allowInitialDirty && context.dirty) ||
    result.projectId !== context.project_id ||
    (result.requestRevisionId ?? null) !== (context.revision_id ?? null) ||
    JSON.stringify(context.selected_ids) !== JSON.stringify(result.selectedIds || []);

  const check =
    result.name === "run_structural_check" || result.name === "verify_and_repair_3d_model";
  const isUniversalSynthesis =
    result.name === "synthesize_universal_structure" || result.name === "compose_mega_project";
  const effectiveQaGate = result.qaGate ?? result.verificationReport?.qaGate ?? null;
  const saveBlocked = Boolean(
    isUniversalSynthesis &&
      (result.saveBlocked ||
        effectiveQaGate?.passed === false ||
        result.verificationReport?.equilibriumProof?.verified === false ||
        result.verificationReport?.summary?.singular),
  );
  const proposalTitle =
    result.title ||
    result.megaProjectPreview?.projectTitle ||
    result.verificationReport?.title ||
    (result.name === "compose_mega_project"
      ? "Review federated multi-zone mega-project"
      : isUniversalSynthesis
        ? "Review verified 3D structure proposal"
        : result.name === "generate_3d_model" || result.name === "build_master_structure"
          ? "Review 3D model proposal"
          : `Review · ${result.name?.replaceAll("_", " ")}`);
  const revBadge =
    result.requestRevisionId != null ? `Rev ${result.requestRevisionId}` : "Draft";

  const blockedIssue: RoutingIssue | undefined = useMemo(() => {
    if (!saveBlocked) return undefined;
    const violations = effectiveQaGate?.violations ?? [];
    const msg =
      (result.saveBlockedReasons && result.saveBlockedReasons.join(" · ")) ||
      effectiveQaGate?.summary ||
      "Structural mechanism or Pre-Save BIM QA Gate blocked saving this blueprint.";
    return {
      error_code: "BIM_QA_GATE_BLOCKED",
      message: msg,
      counts: effectiveQaGate?.counts,
      violations,
    };
  }, [saveBlocked, effectiveQaGate, result.saveBlockedReasons]);

  const buildFixPrompt = (summary: string, extraViolations?: Array<{ gate?: string; code?: string; message?: string }>) => {
    const details = (extraViolations ?? [])
      .slice(0, 5)
      .map((v) => `[${v.gate || "qa"}/${v.code || "BLOCK"}] ${v.message || ""}`.trim())
      .filter(Boolean)
      .join("; ");
    const suffix = details ? ` Blockers: ${details}.` : "";
    if (result.name === "design_steel_structure") {
      return `Resolve the blocker ("${summary}") on the "${proposalTitle}" steel design.${suffix} Fix the inputs or section sizing and re-run design_steel_structure so all checks and Pre-Save BIM QA gates pass.`;
    }
    if (!isUniversalSynthesis) {
      return `Resolve the blocker ("${summary}") on the "${proposalTitle}" proposal (${result.name || "structure"}).${suffix} Provide the exact structure registry ID or validated parameters and re-run ${result.name || "build_master_structure"} (or design_steel_structure for steel warehouses/buildings) so it can be approved cleanly.`;
    }
    return `Fix the Pre-Save BIM QA Gate / save blocker ("${summary}") on the "${proposalTitle}" blueprint.${suffix} Repair any structural singularity, pad clashes, or acute tie-beams, verify with simulate_universal_blueprint until equilibrium is verified and qaGate.passed is true, and prepare an updated Save proposal.`;
  };

  if (superseded && !outcome && !expandedSuperseded) {
    return (
      <div className="my-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs text-[#64748B] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
        <button
          type="button"
          onClick={() => setExpandedSuperseded(true)}
          aria-expanded={false}
          className="flex w-full cursor-pointer items-center justify-between gap-2 text-left"
        >
          <span className="flex min-w-0 items-center gap-1.5">
            <Archive className="h-3.5 w-3.5 shrink-0 text-[#94A3B8] dark:text-[#94A3B8]" />
            <span className="truncate font-medium text-[#475569] dark:text-[#B8C0CC]">
              Superseded proposal · {revBadge}
            </span>
          </span>
          <span className="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-[#0F766E] dark:text-white">
            <span>View details</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </span>
        </button>
      </div>
    );
  }

  async function approve() {
    setElapsedSec(0);
    setPending(true);
    setIssue(undefined);
    setError("");
    try {
      if (result.draftId) {
        const clientReqId =
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? `accept-${crypto.randomUUID()}`
            : `accept-${Date.now()}`;
        const receipt = await acceptAssistantDraft(result.draftId, {
          clientRequestId: clientReqId,
          target: draftAcceptTarget,
          expectedPackageHash:
            result.reviewPackage?.packageHash ??
            result.draft?.packageHash ??
            result.packageHash ??
            "",
        });
        const store = useProjectStore.getState();
        store.setLatestReceipt(receipt);
        if (result.draft) {
          store.setActiveDraft({ ...result.draft, status: "ACCEPTED" });
        }
        const draftOutcome: ToolResult = {
          ...result,
          kind: "universal_structure_synthesized",
          revisionId: receipt.modelRevisionId ?? undefined,
          revisionNumber: receipt.modelRevisionId ?? undefined,
          projectId: receipt.projectId,
        };
        setOutcome(draftOutcome);
        onApproved?.(draftOutcome);
        window.dispatchEvent(
          new CustomEvent("geoai:model-updated", { detail: { ...draftOutcome, forceRefresh: true } }),
        );
        return;
      }

      const accepted = await api.post<ToolResult>("/api/assistant/approve-proposal", {
        ...context,
        task_id: result.taskId,
        proposal_id: result.proposalId,
        approve: true,
      });
      setOutcome(accepted);
      onApproved?.(accepted);
      if (accepted.jobId) {
        window.dispatchEvent(new CustomEvent("geoai:design-job-started", { detail: accepted }));
      }
      if (
        accepted.kind === "model_updated" ||
        accepted.kind === "master_build_0_to_100" ||
        accepted.kind === "mega_project_composed" ||
        accepted.kind === "universal_structure_synthesized" ||
        accepted.kind === "dual_audience_steel_report"
      ) {
        window.dispatchEvent(
          new CustomEvent("geoai:model-updated", { detail: { ...accepted, forceRefresh: true } }),
        );
      }
      if (
        accepted.kind === "master_build_0_to_100" ||
        accepted.kind === "mega_project_composed" ||
        accepted.kind === "universal_structure_synthesized" ||
        accepted.kind === "dual_audience_steel_report"
      ) {
        window.dispatchEvent(
          new CustomEvent("geoai:concept-built", { detail: { ...accepted, forceRefresh: true } }),
        );
        if (
          (accepted.kind === "master_build_0_to_100" || accepted.kind === "mega_project_composed") &&
          accepted.progressiveReveal !== false &&
          Array.isArray(accepted.buildStages)
        ) {
          useProjectStore
            .getState()
            .startProgressiveLayerBuild(
              accepted.buildStages,
              accepted.structureLabel || accepted.title || "3D Project",
            );
        }
      }
    } catch (e) {
      const routing = e instanceof ApiError ? routingIssue(e.detail) : undefined;
      if (routing) setIssue(routing);
      else
        setError(
          e instanceof Error
            ? e.message
            : "Recheck this proposal against the current saved revision.",
        );
    } finally {
      setPending(false);
    }
  }

  async function dismiss() {
    setPending(true);
    setError("");
    try {
      if (result.draftId) {
        await dismissAssistantDraft(result.draftId);
        const store = useProjectStore.getState();
        if (store.activeDraft?.draftId === result.draftId) {
          store.setActiveDraft(null);
          store.setActiveReviewPackage(null);
          store.setIsDraftPreviewActive(false);
        }
      }
      setDismissed(true);
      onDismissed?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not dismiss draft proposal.");
    } finally {
      setPending(false);
    }
  }

  function openCombinedDrawer() {
    const store = useProjectStore.getState();
    if (result.draft) store.setActiveDraft(result.draft);
    if (result.reviewPackage) store.setActiveReviewPackage(result.reviewPackage);
    if (Array.isArray(result.conflicts)) store.setConflicts(result.conflicts);
    store.setIsDraftPreviewActive(true);
    store.setReviewDrawerOpen(true);
  }

  if (dismissed) {
    return (
      <div
        role="status"
        className="my-1.5 rounded-lg border border-border bg-background-secondary px-3 py-2 text-xs text-muted-foreground"
      >
        Draft proposal dismissed. Saved model and unsaved local edits remain unchanged.
      </div>
    );
  }

  if (outcome) {
    return (
      <div className="my-1.5">
        {!hideVerificationCard && result.verificationReport && (
          <VerificationSummaryCard
            report={result.verificationReport}
            onExportDossier={onExportDossier}
            onRequestFix={onRequestFix}
          />
        )}
        <StructureAppliedCard outcome={outcome} title={proposalTitle} />
      </div>
    );
  }

  return (
    <div className="my-2 space-y-2">
      {!hideVerificationCard && result.verificationReport && (
        <VerificationSummaryCard
          report={result.verificationReport}
          onExportDossier={onExportDossier}
          onRequestFix={onRequestFix}
        />
      )}

      <div className="assistant-proposal-review overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-xs text-xs dark:bg-[#25272B] dark:border-[#383C44]">
        <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="flex min-w-0 items-center gap-1.5">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[#0F766E] dark:text-white" />
            <div className="min-w-0">
              <div className="truncate text-[12.5px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                {proposalTitle}
              </div>
              <div className="font-mono text-[10px] text-[#64748B] dark:text-[#B8C0CC]">
                Project {result.projectId} ·{" "}
                {result.revisionId ? `Revision ${result.revisionId}` : "New model"}
                {result.verificationDigest ? ` · #${result.verificationDigest.slice(0, 8)}` : ""}
              </div>
            </div>
          </div>
          {superseded && (
            <button
              type="button"
              onClick={() => setExpandedSuperseded(false)}
              className="inline-flex shrink-0 cursor-pointer items-center gap-0.5 text-[10.5px] font-medium text-[#64748B] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
            >
              <ChevronDown className="h-3 w-3" />
              <span>Collapse</span>
            </button>
          )}
        </div>

        <div className="space-y-2.5 px-3 py-2.5">
          {result.megaProjectPreview && (
            <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] text-[#334155] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB]">
              <div className="flex items-center justify-between font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                <span>{result.megaProjectPreview.zoneCount ?? 0} Federated Zones</span>
                <span className="font-mono text-[#0F766E] dark:text-white">
                  {result.megaProjectPreview.componentCount ?? 0} UCL parts
                </span>
              </div>
              {Array.isArray(result.megaProjectPreview.zoneSummaries) &&
                result.megaProjectPreview.zoneSummaries.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {result.megaProjectPreview.zoneSummaries.map((zs) => (
                      <span
                        key={zs.zoneId}
                        className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]"
                      >
                        {zs.title} ({zs.componentCount ?? 0})
                      </span>
                    ))}
                  </div>
                )}
            </div>
          )}
          {tiers.total > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[10.5px] text-[#64748B] dark:text-[#B8C0CC]">
                <span className="font-medium text-[#334155] dark:text-[#D1D5DB]">Component Tier Breakdown</span>
                <span className="font-mono tabular-nums">{tiers.total} total</span>
              </div>
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-[#1E2024]">
                {tiers.structure > 0 && (
                  <div
                    style={{ width: `${(tiers.structure / tiers.total) * 100}%` }}
                    className="bg-[#0F766E] dark:bg-white"
                    title={`Structure: ${tiers.structure}`}
                  />
                )}
                {tiers.envelope > 0 && (
                  <div
                    style={{ width: `${(tiers.envelope / tiers.total) * 100}%` }}
                    className="bg-sky-500"
                    title={`Envelope & Glazing: ${tiers.envelope}`}
                  />
                )}
                {tiers.foundations > 0 && (
                  <div
                    style={{ width: `${(tiers.foundations / tiers.total) * 100}%` }}
                    className="bg-amber-500"
                    title={`Foundations: ${tiers.foundations}`}
                  />
                )}
                {tiers.connections > 0 && (
                  <div
                    style={{ width: `${(tiers.connections / tiers.total) * 100}%` }}
                    className="bg-slate-500"
                    title={`Connections: ${tiers.connections}`}
                  />
                )}
              </div>
              <div className="flex flex-wrap gap-x-3 gap-y-1 font-mono text-[10px] tabular-nums text-[#475569] dark:text-[#B8C0CC]">
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-[#0F766E] dark:bg-white" />
                  Structure {tiers.structure}
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-sky-500" />
                  Envelope &amp; Glazing {tiers.envelope}
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  Foundations {tiers.foundations}
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-slate-500" />
                  Connections {tiers.connections}
                </span>
              </div>
            </div>
          )}

          {/* Collapsed technical payload accordion (closed by default) */}
          <details className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] text-[#475569] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
            <summary className="cursor-pointer font-medium text-[#334155] dark:text-[#D1D5DB]">
              Technical payload
            </summary>
            <pre className="mt-1.5 max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono text-[10px] leading-relaxed text-[#475569] dark:text-[#B8C0CC]">
              {JSON.stringify(
                {
                  proposalId: result.proposalId,
                  verificationDigest: result.verificationDigest,
                  selection: result.selectedIds,
                  inputs: result.arguments,
                },
                null,
                2,
              )}
            </pre>
          </details>

          {taskFailed ? (
            <div className="space-y-1.5 rounded-md border border-amber-200 bg-amber-50/70 px-2.5 py-2 text-[11px] text-amber-900 dark:border-[#F5B94A]/40 dark:bg-[#332714]/80 dark:text-[#FDE68A]">
              <p>This turn did not finish. Use <strong>Retry turn</strong> below to generate a fresh proposal.</p>
              {onRequestFix && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    onRequestFix(
                      buildFixPrompt(
                        blockedIssue?.message || "Incomplete turn proposal",
                        blockedIssue?.violations,
                      ),
                    )
                  }
                  className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#0F766E]/40 bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0F766E] hover:bg-[#F0FDFA] disabled:opacity-50 dark:bg-[#25272B] dark:border-white/40 dark:text-white dark:hover:bg-white/10"
                >
                  <Wrench className="h-3 w-3" />
                  <span>Ask Assistant to Fix</span>
                </button>
              )}
            </div>
          ) : changed ? (
            <p className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] text-[#64748B] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
              The saved context changed. Request a new proposal.
            </p>
          ) : saveBlocked ? (
            <div className="space-y-2 rounded-md border border-rose-300 bg-rose-50 px-2.5 py-2 text-[11px] text-rose-900 dark:border-[#F87171]/50 dark:bg-[#381F22] dark:text-[#FECACA]">
              <div className="font-semibold text-rose-800 dark:text-[#FCA5A5]">
                Save blocked until structural / BIM QA issues are repaired
              </div>
              {blockedIssue && <GenerationIssueCard issue={blockedIssue} />}
              {onRequestFix && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    onRequestFix(
                      buildFixPrompt(
                        blockedIssue?.message || "Pre-Save BIM QA Gate blocked",
                        blockedIssue?.violations,
                      ),
                    )
                  }
                  className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-rose-700 px-3 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-rose-800 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Wrench className="h-3.5 w-3.5" />
                  <span>Ask Assistant to Fix</span>
                </button>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {result.draftId && !canAcceptDraft ? (
                <span className="rounded-md border border-border bg-background-secondary px-2.5 py-2 text-xs font-medium text-muted-foreground">
                  Pending Owner Acceptance
                </span>
              ) : (
                <button
                  type="button"
                  disabled={pending || busy}
                  onClick={() => void approve()}
                  className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#0D655E] disabled:cursor-not-allowed disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  {pending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {pending
                      ? elapsedSec >= 3
                        ? `Compiling & saving 3D model (${elapsedSec}s)…`
                        : "Submitting…"
                      : result.draftId
                        ? isProjectOwner || isNewProjectDraft
                          ? "Accept Working Revision"
                          : "Save to Studio Draft & Submit for Owner"
                        : check
                          ? "Run reviewed check"
                          : isUniversalSynthesis
                            ? "Approve & Save 3D Model"
                            : "Approve and apply change"}
                  </span>
                </button>
              )}
              {result.draftId && (
                <button
                  type="button"
                  disabled={pending}
                  onClick={openCombinedDrawer}
                  className="cursor-pointer rounded-lg border border-border bg-background-secondary px-2.5 py-2 text-xs font-medium text-foreground transition hover:bg-surface-hover disabled:opacity-50"
                >
                  Open Draft Review
                </button>
              )}
              <button
                type="button"
                disabled={pending || busy}
                onClick={() => void dismiss()}
                className="cursor-pointer rounded-lg border border-border bg-card px-2.5 py-2 text-xs font-medium text-muted-foreground transition hover:bg-surface-hover hover:text-foreground disabled:opacity-50"
              >
                Dismiss
              </button>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="rounded-md border border-rose-200 bg-rose-50 px-2.5 py-2 text-[11px] text-rose-800 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]"
            >
              <p>{error}</p>
            </div>
          )}
          {issue && <GenerationIssueCard issue={issue} />}
          {(error || issue) && (
            <div className="flex flex-wrap items-center gap-1.5">
              {!changed && !saveBlocked && (
                <button
                  type="button"
                  disabled={pending || busy}
                  onClick={() => void approve()}
                  className="inline-flex cursor-pointer items-center gap-1 rounded border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-900 hover:bg-rose-100 disabled:opacity-50 dark:border-[#F87171]/50 dark:bg-[#25272B] dark:text-[#FECACA] dark:hover:bg-[#522B30]"
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>Retry Save</span>
                </button>
              )}
              {onRequestFix && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const summary = issue?.message || error || "Pre-Save BIM QA Gate blocker";
                    const list = issue?.violations ?? issue?.details?.violations;
                    onRequestFix(buildFixPrompt(summary, list));
                  }}
                  className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#0F766E]/40 bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0F766E] hover:bg-[#F0FDFA] disabled:opacity-50 dark:bg-[#25272B] dark:border-white/40 dark:text-white dark:hover:bg-white/10"
                >
                  <Wrench className="h-3 w-3" />
                  <span>Ask Assistant to Fix</span>
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
