"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  ExternalLink,
  FolderPlus,
  Loader2,
  MessageSquareText,
  ShieldAlert,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import { formatToolBadgeLabel } from "@/lib/assistant-presentation";
import type {
  AssistantEvent,
  ParsedAutonomousTrace,
  StepPlanItem,
  ValidationFindingItem,
} from "@/lib/site-assistant";

export const PASSIVE_READ_TOOLS = new Set([
  "read_context",
  "list_projects",
  "list_components",
  "read_component_properties",
  "list_saved_results",
  "read_saved_result",
  "read_quantities",
  "read_capabilities",
  "read_diagnostics",
  "search_universal_library",
  "analyze_site_context",
  "inspect_3d_model",
  "record_drawing_brief",
]);

function summarizeToolEvent(event: AssistantEvent): string {
  const base = formatToolBadgeLabel(event.name);
  const res = event.result;
  if (!event.ok) {
    const err = event.error || "";
    if (/schema|validation|pydantic|extra_forbidden|required/i.test(err)) {
      return `${base} · Schema normalized on retry`;
    }
    if (event.name === "simulate_universal_blueprint") {
      return `${base} · Retry required (auto-repaired)`;
    }
    return `${base} · Retry`;
  }
  if (event.name === "search_universal_library" && res) {
    const queries = Array.isArray(res.queriesRun) ? res.queriesRun.join(", ") : "";
    const count = typeof res.totalUnique === "number" ? res.totalUnique : undefined;
    if (queries && count !== undefined) return `${queries} · ${count} matches`;
    if (count !== undefined) return `${count} catalog matches`;
  }
  if (event.name === "simulate_universal_blueprint" && res) {
    const passed = res.passed === true || res.verificationSummary?.passed === true;
    const dcr = res.verificationSummary?.max_member_dcr;
    if (typeof dcr === "number") {
      return `${base} · ${passed ? "PASSED" : "Auto-repaired"} (DCR ${dcr.toFixed(2)})`;
    }
    return `${base} · ${passed ? "PASSED" : "Intermediate pass"}`;
  }
  if (event.name === "record_drawing_brief" && res) {
    const brief = (res.brief && typeof res.brief === "object" ? res.brief : res) as Record<string, unknown>;
    const title = typeof brief.title === "string" ? brief.title : "";
    return title ? `Drawing brief · ${title}` : base;
  }
  return base;
}

function summarizeGroupTitle(events: AssistantEvent[]): string {
  const names = new Set(events.map((e) => e.name || ""));
  if (names.size === 1 && names.has("search_universal_library")) {
    return "Researched Universal Component Library";
  }
  if (names.has("search_universal_library") && (names.has("analyze_site_context") || names.has("read_context"))) {
    return "Researched site & Universal Library";
  }
  if (names.has("record_drawing_brief")) {
    return "Analyzed uploaded drawing & project context";
  }
  if (names.has("analyze_site_context") || names.has("read_context")) {
    return "Inspected saved project & site context";
  }
  return "Completed read-only checks";
}

export default function ToolActivityGroup({
  events,
  selfCorrected = false,
}: {
  events: AssistantEvent[];
  selfCorrected?: boolean;
}) {
  const [open, setOpen] = useState(false);
  if (!events.length) return null;

  const title = summarizeGroupTitle(events);
  const failedCount = events.filter((e) => !e.ok).length;
  const totalUniqueItems = events.reduce((acc, ev) => {
    const n = ev.result?.totalUnique;
    return acc + (typeof n === "number" ? n : 0);
  }, 0);

  return (
    <div className="my-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs text-[#334155]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full cursor-pointer items-center justify-between gap-2 text-left"
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {open ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#64748B]" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[#64748B]" />
          )}
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
          <span className="truncate font-medium text-[#0F172A]">{title}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] tabular-nums text-[#64748B]">
          {totalUniqueItems > 0 && (
            <span className="rounded bg-white px-1.5 py-0.5 text-[#334155] ring-1 ring-[#E2E8F0]">
              {totalUniqueItems} items
            </span>
          )}
          {failedCount > 0 && selfCorrected && (
            <span className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-800">
              Auto-corrected
            </span>
          )}
          <span>
            {events.length} {events.length === 1 ? "step" : "steps"}
          </span>
        </span>
      </button>

      {open && (
        <ul className="mt-1.5 space-y-1 border-t border-[#E2E8F0] pt-1.5 text-[11px]">
          {events.map((ev, idx) => (
            <li key={idx} className="flex items-start gap-1.5 leading-snug text-[#475569]">
              {ev.ok ? (
                <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />
              ) : (
                <Wrench className="mt-0.5 h-3 w-3 shrink-0 text-amber-600" />
              )}
              <div className="min-w-0">
                <span className="font-medium text-[#334155]">{formatToolBadgeLabel(ev.name)}</span>
                {ev.ok && summarizeToolEvent(ev) !== formatToolBadgeLabel(ev.name) && (
                  <span className="ml-1.5 text-[#64748B]">— {summarizeToolEvent(ev)}</span>
                )}
                {!ev.ok && (
                  <span className="ml-1.5 text-amber-700">
                    {selfCorrected ? "Schema normalized on retry" : ev.error || "Retry required"}
                  </span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * Unified collapsible WorkflowTracePanel merging AntigravityStepChecklist,
 * passive/intermediate tool calls (including failed FEA retries), round_note
 * progress updates, and thinking trace into one compact rail:
 * - Expanded while `active === true` (streaming)
 * - Auto-collapsed on completion into a 1-line summary pill
 *   (e.g. `7/7 steps · 4 rounds · 1 auto-repair`).
 */
export function WorkflowTracePanel({
  steps = [],
  toolEvents = [],
  roundNotes = [],
  thinkingText = "",
  round,
  maxRounds,
  active = false,
}: {
  steps?: StepPlanItem[];
  toolEvents?: AssistantEvent[];
  roundNotes?: Array<{ text: string; round?: number }>;
  thinkingText?: string;
  round?: number;
  maxRounds?: number;
  active?: boolean;
}) {
  const [userExpanded, setUserExpanded] = useState(false);

  const hasSteps = steps.length > 0;
  const hasTools = toolEvents.length > 0;
  const hasNotes = roundNotes.length > 0;
  const hasThinking = thinkingText.trim().length > 0;

  if (!hasSteps && !hasTools && !hasNotes && !hasThinking) return null;

  // If there are ONLY passive read tools and no steps/roundNotes/thinking, preserve the crisp group title
  const passiveOnly =
    !hasSteps &&
    !hasNotes &&
    !hasThinking &&
    hasTools &&
    toolEvents.every((ev) => ev.name && PASSIVE_READ_TOOLS.has(ev.name));

  const doneCount = steps.filter((s) => s.status === "done").length;
  const autoRepairCount = toolEvents.filter(
    (e) =>
      !e.ok ||
      (e.name === "simulate_universal_blueprint" &&
        e.result &&
        e.result.passed === false),
  ).length;

  const isOpen = active ? true : userExpanded;

  const summaryParts: string[] = [];
  if (hasSteps) {
    summaryParts.push(`${doneCount}/${steps.length} steps`);
  } else if (hasTools) {
    summaryParts.push(`${toolEvents.length} ${toolEvents.length === 1 ? "check" : "checks"}`);
  }
  if (typeof round === "number" && round > 0) {
    summaryParts.push(`${round} ${round === 1 ? "round" : "rounds"}`);
  } else if (hasNotes) {
    summaryParts.push(`${roundNotes.length} ${roundNotes.length === 1 ? "note" : "notes"}`);
  }
  if (autoRepairCount > 0) {
    summaryParts.push(`${autoRepairCount} auto-repair`);
  }

  const headline = active
    ? steps.find((s) => s.status === "in_progress")?.title || "Running engineering workflow"
    : passiveOnly
      ? summarizeGroupTitle(toolEvents)
      : "Engineering Workflow";

  return (
    <div
      className="my-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs text-[#0F172A]"
      aria-label="Engineering workflow trace"
    >
      <button
        type="button"
        onClick={() => setUserExpanded((v) => !v)}
        aria-expanded={isOpen}
        className="flex w-full cursor-pointer items-center justify-between gap-2 text-left"
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {!active &&
            (isOpen ? (
              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[#64748B]" />
            ))}
          {active ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#0F766E]" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
          )}
          <span className="truncate font-medium text-[#0F172A]">{headline}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] tabular-nums text-[#64748B]">
          {summaryParts.length > 0 && (
            <span className="rounded bg-white px-1.5 py-0.5 text-[#475569] ring-1 ring-[#E2E8F0]">
              {summaryParts.join(" · ")}
            </span>
          )}
          {active && typeof round === "number" && round > 0 && maxRounds && (
            <span className="text-[10px] text-[#64748B]">
              ({round}/{maxRounds})
            </span>
          )}
        </span>
      </button>

      {isOpen && (
        <div className="mt-2 space-y-2 border-t border-[#E2E8F0] pt-2 text-[11px]">
          {hasSteps && (
            <ol className="space-y-1">
              {steps.map((step, i) => {
                const st = step.status || "pending";
                return (
                  <li key={step.id || `${step.title}-${i}`} className="flex items-start gap-2 leading-snug">
                    {st === "done" ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    ) : st === "in_progress" ? (
                      <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-[#0F766E]" />
                    ) : st === "failed" ? (
                      <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
                    ) : (
                      <Circle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-300" />
                    )}
                    <span
                      className={
                        st === "in_progress"
                          ? "font-medium text-[#0F172A]"
                          : st === "done"
                            ? "text-[#475569]"
                            : st === "failed"
                              ? "font-medium text-rose-700"
                              : "text-[#64748B]"
                      }
                    >
                      {step.title}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}

          {hasTools && (
            <ul className="space-y-1 border-t border-[#E2E8F0]/70 pt-1.5 first:border-t-0 first:pt-0">
              {toolEvents.map((ev, idx) => {
                const isRetry =
                  !ev.ok ||
                  (ev.name === "simulate_universal_blueprint" && ev.result?.passed === false);
                return (
                  <li key={idx} className="flex items-start gap-1.5 leading-snug text-[#475569]">
                    {isRetry ? (
                      <Wrench className="mt-0.5 h-3 w-3 shrink-0 text-amber-600" />
                    ) : (
                      <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />
                    )}
                    <span className="min-w-0 truncate">{summarizeToolEvent(ev)}</span>
                  </li>
                );
              })}
            </ul>
          )}

          {hasNotes && (
            <div className="space-y-1 border-t border-[#E2E8F0]/70 pt-1.5">
              {roundNotes.map((note, idx) => (
                <div key={idx} className="flex items-start gap-1.5 text-[10.5px] leading-snug text-[#475569]">
                  <MessageSquareText className="mt-0.5 h-3 w-3 shrink-0 text-[#94A3B8]" />
                  <span>
                    {typeof note.round === "number" && (
                      <strong className="mr-1 font-mono text-[10px] text-[#64748B]">
                        R{note.round}
                      </strong>
                    )}
                    {note.text}
                  </span>
                </div>
              ))}
            </div>
          )}

          {hasThinking && (
            <details className="border-t border-[#E2E8F0]/70 pt-1.5 text-[10.5px] text-[#64748B]">
              <summary className="flex cursor-pointer items-center gap-1 font-medium text-[#475569]">
                <Sparkles className="h-3 w-3 text-[#0F766E]" />
                <span>Reasoning notes</span>
              </summary>
              <p className="mt-1 max-h-32 overflow-y-auto whitespace-pre-wrap leading-relaxed text-[#475569]">
                {thinkingText}
              </p>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function severityBadgeStyle(severity: string): string {
  const s = severity.toUpperCase();
  if (s === "BLOCKER" || s === "ERROR" || s === "FAIL" || s === "CRITICAL") {
    return "bg-rose-100 text-rose-800 ring-1 ring-rose-300";
  }
  if (s === "MAJOR" || s === "WARNING" || s === "WARN" || s === "MINOR") {
    return s === "MAJOR"
      ? "bg-orange-100 text-orange-800 ring-1 ring-orange-300"
      : "bg-amber-100 text-amber-800 ring-1 ring-amber-300";
  }
  return "bg-sky-100 text-sky-800 ring-1 ring-sky-300";
}

export function AutonomousAgentPanel({
  trace,
  onOpenProject,
  onFixFindings,
}: {
  trace: ParsedAutonomousTrace;
  onOpenProject?: (projectId: number, href?: string) => void;
  onFixFindings?: (prompt: string) => void;
}) {
  if (!trace.hasAutonomousData) return null;

  const groupedFindings = new Map<string, ValidationFindingItem[]>();
  for (const f of trace.findings) {
    const key = f.gate || "QA Gate";
    const list = groupedFindings.get(key) ?? [];
    list.push(f);
    groupedFindings.set(key, list);
  }

  return (
    <div className="my-2 space-y-2" aria-label="Autonomous engineering execution">
      <div
        className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs text-[#0F172A]"
        aria-label="Autonomous agent workflow phases"
      >
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="font-semibold text-[#0F172A]">Autonomous Agent Loop</span>
          <span className="font-mono text-[10px] text-[#64748B]">
            {trace.phases.filter((p) => p.status === "done").length}/{trace.phases.length} phases
          </span>
        </div>
        <ol className="flex flex-wrap items-center gap-1.5">
          {trace.phases.map((p, idx) => (
            <li
              key={p.key}
              data-phase={p.key}
              data-status={p.status}
              title={p.detail || p.label}
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-medium ${
                p.status === "done"
                  ? "bg-emerald-100 text-emerald-800"
                  : p.status === "active"
                    ? "bg-[#CCFBF1] text-[#0F766E] ring-1 ring-[#0F766E]/40"
                    : p.status === "error"
                      ? "bg-rose-100 text-rose-800"
                      : "bg-slate-100 text-slate-500"
              }`}
            >
              {p.status === "done" ? (
                <CheckCircle2 className="h-3 w-3 shrink-0" />
              ) : p.status === "active" ? (
                <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
              ) : p.status === "error" ? (
                <XCircle className="h-3 w-3 shrink-0" />
              ) : (
                <Circle className="h-3 w-3 shrink-0" />
              )}
              <span>{p.label}</span>
              {idx < trace.phases.length - 1 && (
                <span aria-hidden="true" className="ml-0.5 text-slate-400">
                  →
                </span>
              )}
            </li>
          ))}
        </ol>
      </div>

      {trace.createdProject && (
        <section
          aria-label="Project Created"
          className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-2.5 text-xs text-[#0F172A]"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-emerald-900">
              <FolderPlus className="h-4 w-4 shrink-0 text-emerald-700" />
              <span>
                Project Created · #{trace.createdProject.project_id}
                {trace.createdProject.name ? ` (${trace.createdProject.name})` : ""}
              </span>
            </div>
            {onOpenProject && (
              <button
                type="button"
                onClick={() =>
                  onOpenProject(trace.createdProject!.project_id, trace.createdProject!.href)
                }
                className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md border border-emerald-300 bg-white px-2 py-0.5 text-[11px] font-medium text-emerald-800 hover:bg-emerald-100"
              >
                <span>Open project</span>
                <ExternalLink className="h-3 w-3" />
              </button>
            )}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5 text-[10.5px]">
            {trace.createdProject.crs && (
              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[#334155] ring-1 ring-emerald-200">
                CRS: {trace.createdProject.crs}
              </span>
            )}
            {trace.createdProject.vertical_datum && (
              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[#334155] ring-1 ring-emerald-200">
                Datum: {trace.createdProject.vertical_datum}
              </span>
            )}
            {trace.createdProject.code_profile && (
              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[#334155] ring-1 ring-emerald-200">
                Code: {trace.createdProject.code_profile}
              </span>
            )}
            {trace.createdProject.cde_state && (
              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[#334155] ring-1 ring-emerald-200">
                CDE: {trace.createdProject.cde_state}
              </span>
            )}
          </div>
        </section>
      )}

      {groupedFindings.size > 0 && (
        <section
          aria-label="Validation Findings"
          className="rounded-lg border border-[#E2E8F0] bg-white p-2.5 text-xs text-[#0F172A]"
        >
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 font-semibold text-[#0F172A]">
              <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
              Validation Findings
            </span>
            <div className="flex items-center gap-1.5">
              {onFixFindings && (
                <button
                  type="button"
                  onClick={() =>
                    onFixFindings(
                      `Self-fix these validation findings and re-verify: ${trace.findings
                        .slice(0, 4)
                        .map((f) => `${f.code} (${f.message})`)
                        .join("; ")}`,
                    )
                  }
                  className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#0F766E]/40 bg-[#F0FDFA] px-1.5 py-0.5 text-[10px] font-semibold text-[#0F766E] hover:bg-[#CCFBF1]"
                >
                  <Wrench className="h-2.5 w-2.5" />
                  <span>Fix findings</span>
                </button>
              )}
              <span className="font-mono text-[10px] text-[#64748B]">
                {trace.findings.length} {trace.findings.length === 1 ? "finding" : "findings"}
              </span>
            </div>
          </div>
          <div className="space-y-1.5">
            {[...groupedFindings.entries()].map(([gate, items]) => (
              <div key={gate} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-1.5">
                <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-[#334155]">
                  <span>{gate}</span>
                  <span className="font-mono text-[10px] text-[#64748B]">{items.length}</span>
                </div>
                <ul className="space-y-1">
                  {items.map((f, idx) => (
                    <li
                      key={`${f.code}-${idx}`}
                      className="flex items-start gap-1.5 text-[11px] leading-snug text-[#334155]"
                    >
                      <span
                        className={`mt-0.5 shrink-0 rounded px-1.5 py-0.2 text-[9.5px] font-bold uppercase ${severityBadgeStyle(
                          f.severity,
                        )}`}
                      >
                        {f.severity}
                      </span>
                      <div className="min-w-0">
                        <span className="font-mono text-[10px] text-[#475569]">{f.code}</span>{" "}
                        <span>{f.message}</span>
                        {f.repairable && (
                          <span className="ml-1.5 rounded bg-amber-50 px-1 py-0.2 text-[9.5px] font-medium text-amber-700 ring-1 ring-amber-200">
                            auto-fixable
                          </span>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {trace.selfFixAttempts.length > 0 && (
        <section aria-label="Self-Fix Iterations" className="space-y-1.5">
          {trace.selfFixAttempts.map((att) => {
            const deltaText =
              typeof att.after_failures === "number"
                ? `${att.before_failures} → ${att.after_failures} failures`
                : `${att.before_failures} failures`;
            const improved =
              typeof att.after_failures === "number" && att.after_failures < att.before_failures;
            return (
              <details
                key={att.attempt}
                open={att.attempt === trace.selfFixAttempts.length}
                className="rounded-lg border border-amber-200 bg-amber-50/50 px-2.5 py-1.5 text-xs text-[#0F172A]"
              >
                <summary className="flex cursor-pointer items-center justify-between gap-2 font-medium">
                  <span className="flex items-center gap-1.5">
                    <Wrench className="h-3.5 w-3.5 shrink-0 text-amber-700" />
                    <span>
                      Self-Fix Attempt {att.attempt}/{att.max_attempts}
                    </span>
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                      improved
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {deltaText}
                  </span>
                </summary>
                <div className="mt-1.5 space-y-1 border-t border-amber-200/70 pt-1.5 text-[11px] text-[#334155]">
                  <p>
                    <strong className="font-semibold">Root cause:</strong> {att.root_cause}
                  </p>
                  {(att.applied_fix || att.target_action) && (
                    <p>
                      <strong className="font-semibold">Applied fix:</strong>{" "}
                      {att.applied_fix || att.target_action}
                    </p>
                  )}
                  {att.status && (
                    <p className="flex items-center gap-1 text-[10.5px] text-[#64748B]">
                      <AlertTriangle className="h-3 w-3 text-amber-600" />
                      <span>Status: {att.status}</span>
                    </p>
                  )}
                </div>
              </details>
            );
          })}
        </section>
      )}
    </div>
  );
}
