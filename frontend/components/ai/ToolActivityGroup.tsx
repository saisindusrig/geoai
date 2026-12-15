"use client";

import { useState } from "react";
import { AlertCircle, CheckCircle2, ChevronDown, ChevronRight, Search, Sparkles } from "lucide-react";
import { formatToolBadgeLabel } from "@/lib/assistant-presentation";
import type { AssistantEvent } from "@/lib/site-assistant";

export const PASSIVE_READ_TOOLS = new Set([
  "search_universal_library",
  "read_context",
  "read_quantities",
  "read_capabilities",
  "read_diagnostics",
  "list_projects",
  "list_components",
  "read_component_properties",
  "list_saved_results",
  "read_saved_result",
  "inspect_3d_model",
  "inspect_saved_cad",
  "audit_reinforcement",
  "analyze_site_context",
]);

function summarizeToolDetail(ev: AssistantEvent): string | null {
  const res = ev.result;
  if (!ev.ok) {
    if (ev.error?.includes("Schema validation error")) {
      return "Schema normalized on retry";
    }
    return ev.error ? ev.error.slice(0, 90) : "Check reported an issue";
  }
  if (!res) return null;
  if (ev.name === "search_universal_library") {
    const q = (res as { queriesRun?: string[]; totalMatched?: number; totalUnique?: number }).queriesRun;
    const count = (res as { totalUnique?: number; totalMatched?: number }).totalUnique ?? (res as { totalMatched?: number }).totalMatched;
    if (Array.isArray(q) && q.length) {
      return `${q.join(", ")}${typeof count === "number" ? ` · ${count} matches` : ""}`;
    }
    if (typeof count === "number") return `${count} catalog matches`;
  }
  if (typeof (res as { componentCount?: number }).componentCount === "number") {
    return `${(res as { componentCount: number }).componentCount} components`;
  }
  if (res.kind) return res.kind.replaceAll("_", " ");
  return null;
}

function groupHeadline(events: AssistantEvent[]): string {
  const names = new Set(events.map((e) => e.name).filter(Boolean));
  if (names.size === 1 && names.has("search_universal_library")) {
    return "Researched Universal Component Library";
  }
  if (names.has("search_universal_library") && (names.has("analyze_site_context") || names.has("read_context"))) {
    return "Researched site & Universal Library";
  }
  if (names.has("inspect_saved_cad") || names.has("inspect_3d_model") || names.has("audit_reinforcement")) {
    return "Inspected model & engineering evidence";
  }
  return "Checked project & catalog evidence";
}

export default function ToolActivityGroup({
  events,
  selfCorrected = false,
}: {
  events: AssistantEvent[];
  selfCorrected?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  if (!events.length) return null;

  const hasFailure = events.some((e) => !e.ok) && !selfCorrected;
  const totalMatches = events.reduce((acc, e) => {
    const r = e.result as { totalUnique?: number; totalMatched?: number; items?: unknown[] } | undefined;
    if (e.name === "search_universal_library" && r) {
      return acc + (Array.isArray(r.items) ? r.items.length : Number(r.totalUnique ?? r.totalMatched ?? 0));
    }
    return acc;
  }, 0);

  return (
    <div
      className="my-2 rounded-xl border border-border bg-muted/50 text-xs"
      aria-label="Grouped research and verification steps"
    >
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition hover:bg-muted/80"
      >
        <div className="flex min-w-0 items-center gap-2">
          {hasFailure ? (
            <AlertCircle className="size-3.5 shrink-0 text-amber-600" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" aria-hidden="true" />
          )}
          <span className="truncate font-medium text-foreground">{groupHeadline(events)}</span>
          <span className="shrink-0 rounded-full border border-border bg-background px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground tabular-nums">
            {events.length} step{events.length === 1 ? "" : "s"}
          </span>
          {totalMatches > 0 && (
            <span className="hidden sm:inline-flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary tabular-nums">
              <Search className="size-2.5" aria-hidden="true" />
              {totalMatches} items
            </span>
          )}
          {selfCorrected && (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
              <Sparkles className="size-2.5" aria-hidden="true" />
              Auto-corrected
            </span>
          )}
        </div>
        {expanded ? (
          <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        )}
      </button>

      {expanded && (
        <ul className="space-y-1 border-t border-border/80 px-3 py-2 text-[11px]">
          {events.map((ev, idx) => {
            const detail = summarizeToolDetail(ev);
            return (
              <li key={idx} className="flex items-start justify-between gap-2 leading-snug">
                <span className="flex min-w-0 items-center gap-1.5 text-foreground">
                  <span
                    aria-hidden="true"
                    className={`size-1.5 shrink-0 rounded-full ${ev.ok ? "bg-emerald-500" : "bg-amber-500"}`}
                  />
                  <span className="truncate font-medium">{formatToolBadgeLabel(ev.name)}</span>
                </span>
                {detail && (
                  <span className="max-w-[55%] truncate font-mono text-[10px] text-muted-foreground">
                    {detail}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
