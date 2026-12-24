"use client";

import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from "lucide-react";
import { cn } from "@/lib/utils";

export type ReadinessLevel =
  | "CONCEPTUAL"
  | "PRELIMINARY"
  | "DETAILED"
  | "COMPUTATIONALLY_VERIFIED"
  | "PROFESSIONALLY_APPROVED";

const READINESS_META: Record<
  ReadinessLevel,
  { plainLabel: string; tone: "muted" | "warning" | "info" | "success"; summary: string }
> = {
  CONCEPTUAL: {
    plainLabel: "Early Idea",
    tone: "muted",
    summary: "Massing or unconfirmed reference only — not for budgeting or construction.",
  },
  PRELIMINARY: {
    plainLabel: "First Estimate",
    tone: "warning",
    summary: "Initial sizing and quantities with unverified field assumptions.",
  },
  DETAILED: {
    plainLabel: "Detailed Model",
    tone: "info",
    summary: "Geometry and detailing populated; awaiting full computational verification.",
  },
  COMPUTATIONALLY_VERIFIED: {
    plainLabel: "Checked by Software",
    tone: "info",
    summary: "Deterministic solver and QA checks passed; pending licensed PE/SE review.",
  },
  PROFESSIONALLY_APPROVED: {
    plainLabel: "Engineer Approved",
    tone: "success",
    summary: "Licensed professional sign-off recorded for this revision.",
  },
};

export function normalizeReadinessLevel(raw?: string | null): ReadinessLevel {
  const upper = String(raw || "")
    .trim()
    .toUpperCase();
  if (
    upper === "CONCEPTUAL" ||
    upper === "PRELIMINARY" ||
    upper === "DETAILED" ||
    upper === "COMPUTATIONALLY_VERIFIED" ||
    upper === "PROFESSIONALLY_APPROVED"
  ) {
    return upper;
  }
  return "PRELIMINARY";
}

export interface ReadinessAndOwnerBannerProps {
  scenarioId?: number | null;
  scenarioName?: string | null;
  revisionId?: number | null;
  revisionNumber?: number | null;
  readinessState?: string | null;
  codeStandard?: string | null;
  codeCoverageSummary?: string | null;
  assumedInputs?: readonly string[] | null;
  requiredEngineerReview?: boolean | null;
  className?: string;
}

export default function ReadinessAndOwnerBanner({
  scenarioId,
  scenarioName,
  revisionId,
  revisionNumber,
  readinessState,
  codeStandard,
  codeCoverageSummary,
  assumedInputs,
  requiredEngineerReview,
  className,
}: ReadinessAndOwnerBannerProps) {
  const level = normalizeReadinessLevel(
    readinessState ?? (scenarioId ? "PRELIMINARY" : "CONCEPTUAL"),
  );
  const meta = READINESS_META[level];
  const needsSpecialistReview =
    level !== "PROFESSIONALLY_APPROVED" && requiredEngineerReview !== false;
  const assumedList = (assumedInputs ?? []).filter((item) => Boolean(item && item.trim()));
  const hasAssumedNotice =
    assumedList.length > 0 || level === "CONCEPTUAL" || level === "PRELIMINARY";

  const badgeTone =
    meta.tone === "success"
      ? "border-success/35 bg-success-muted text-success-text"
      : meta.tone === "warning"
        ? "border-warning/35 bg-warning-muted text-warning-text"
        : meta.tone === "info"
          ? "border-ring/40 bg-[var(--surface-active-tool,var(--surface-active))] text-primary"
          : "border-border bg-background-secondary text-muted-foreground";

  const Icon =
    meta.tone === "success"
      ? CheckCircle2
      : meta.tone === "warning"
        ? AlertTriangle
        : needsSpecialistReview
          ? ShieldAlert
          : Info;

  return (
    <section
      aria-label="Design readiness and owner scope"
      className={cn(
        "min-w-0 rounded-xl border border-border bg-card px-4 py-3 text-xs text-foreground shadow-sm",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-semibold",
              badgeTone,
            )}
          >
            <Icon className="size-3.5 shrink-0" aria-hidden="true" />
            <span>
              {meta.plainLabel} · {level}
            </span>
          </span>
          {needsSpecialistReview && (
            <span className="inline-flex items-center gap-1 rounded-full border border-warning/35 bg-warning-muted px-2.5 py-0.5 font-semibold text-warning-text">
              Needs Specialist Review
            </span>
          )}
        </div>

        <span className="font-mono text-[11px] text-muted-foreground">
          Scope: Scenario #{scenarioId ?? "—"}
          {scenarioName ? ` (${scenarioName})` : ""} · Revision{" "}
          {revisionId != null
            ? `#${revisionId}${revisionNumber != null ? ` (v${revisionNumber})` : ""}`
            : "latest"}
        </span>
      </div>

      <p className="mt-2 break-words leading-relaxed text-foreground-secondary">
        {meta.summary}
        {needsSpecialistReview &&
          " Outputs require licensed PE/SE review and site survey verification before construction."}
      </p>

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        <span>
          <strong className="font-semibold text-foreground">Code coverage:</strong>{" "}
          {codeCoverageSummary ||
            `${codeStandard || "Planning defaults"} · Preliminary checks only; full code compliance requires verified inputs`}
        </span>
        {hasAssumedNotice && (
          <span className="text-warning-text">
            <strong className="font-semibold">ASSUMED inputs:</strong>{" "}
            {assumedList.length > 0
              ? assumedList.slice(0, 3).join("; ")
              : "Unverified field inputs (soil SBC, groundwater, utilities, bylaws) are assumed."}
          </span>
        )}
      </div>
    </section>
  );
}
