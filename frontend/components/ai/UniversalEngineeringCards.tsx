"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Download,
  ExternalLink,
  Flame,
  Info,
  Layers,
  Loader2,
  ScanEye,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import { authenticatedFetch } from "@/lib/api";
import {
  getCivilLandXmlUrl,
  getDstvNc1DownloadUrl,
  getIfc4x3DownloadUrl,
  openUniversalCatalogItem,
  type BespokeSpecialistBadge,
  type BespokeZoneDecomposition,
  type DualAudienceReport,
  type EngineeringClarificationArtifact,
  type EngineeringPlanArtifact,
  type StepPlanItem,
  type UniversalVerificationReport,
} from "@/lib/site-assistant";
import {
  formatAutoSizingChange,
  resolveMaxBearingKpa,
  resolveSoilBearingKpa,
} from "@/lib/dossier-export";
import { useProjectStore } from "@/stores/projectStore";

function extractSpecialistReviewEntries(
  explicitBadges: unknown,
  codeCoverageSummary: unknown,
  zoneDecomposition: unknown,
): BespokeSpecialistBadge[] {
  const badges: BespokeSpecialistBadge[] = [];
  const seenCodes = new Set<string>();
  if (Array.isArray(explicitBadges)) {
    for (const item of explicitBadges) {
      if (item && typeof item === "object") {
        const b = item as BespokeSpecialistBadge;
        if (typeof b.code === "string" && b.code) {
          seenCodes.add(b.code);
        }
        badges.push(b);
      }
    }
  }
  if (Array.isArray(codeCoverageSummary)) {
    for (const row of codeCoverageSummary) {
      if (!row || typeof row !== "object") continue;
      const rec = row as Record<string, unknown>;
      const rawCode = String(
        rec.code_id ?? rec.standard_id ?? rec.standard_name ?? rec.id ?? rec.code ?? "",
      );
      const upperCode = rawCode.toUpperCase();
      const status = String(
        rec.coverage_state ?? rec.status ?? rec.coverage ?? rec.coverage_status ?? "",
      ).toUpperCase();

      const checkCov =
        rec.check_coverage && typeof rec.check_coverage === "object" && !Array.isArray(rec.check_coverage)
          ? (rec.check_coverage as Record<string, unknown>)
          : null;
      const flaggedChecks: string[] = [];
      if (checkCov) {
        for (const [chk, st] of Object.entries(checkCov)) {
          const stUp = String(st ?? "").toUpperCase();
          if (stUp === "PARTIAL" || stUp === "UNSUPPORTED") {
            flaggedChecks.push(chk);
          }
        }
      }

      const isBespokeOrSupplement =
        upperCode.includes("BESPOKE_FREEFORM_SUPPLEMENT") ||
        upperCode.includes("BESPOKE") ||
        upperCode.includes("FREEFORM") ||
        upperCode.includes("SUPPLEMENT") ||
        flaggedChecks.some((c) => /bespoke|freeform|aeroelastic|shell_buckling/i.test(c));

      const hasFlaggedStatus = status === "PARTIAL" || status === "UNSUPPORTED" || flaggedChecks.length > 0;

      if (isBespokeOrSupplement && hasFlaggedStatus && !(rawCode && seenCodes.has(rawCode))) {
        if (rawCode) seenCodes.add(rawCode);
        const limitations: string[] = [];
        if (Array.isArray(rec.limitations)) {
          for (const x of rec.limitations) limitations.push(String(x));
        } else if (rec.limitation) {
          limitations.push(String(rec.limitation));
        }
        if (Array.isArray(rec.unsupported_reasons)) {
          for (const x of rec.unsupported_reasons) limitations.push(String(x));
        } else if (rec.unsupported_reasons && typeof rec.unsupported_reasons === "object") {
          for (const [k, v] of Object.entries(rec.unsupported_reasons as Record<string, unknown>)) {
            if (v !== undefined && v !== null) {
              limitations.push(flaggedChecks.includes(k) || Object.keys(rec.unsupported_reasons as Record<string, unknown>).length > 1 ? `${k}: ${String(v)}` : String(v));
            }
          }
        }
        const derivedState =
          status === "PARTIAL" || status === "UNSUPPORTED"
            ? status
            : checkCov && Object.values(checkCov).some((v) => String(v).toUpperCase() === "UNSUPPORTED")
              ? "UNSUPPORTED"
              : "PARTIAL";
        badges.push({
          code: rawCode || undefined,
          label: "Needs Specialist Review",
          discipline: typeof rec.discipline === "string" ? rec.discipline : undefined,
          title: String(rec.title ?? rec.standard_name ?? rec.standard ?? (rawCode || "Bespoke Freeform Geometry Supplement")),
          coverage_state: derivedState,
          code_clause: typeof rec.code_clause === "string" ? rec.code_clause : undefined,
          check_ids: flaggedChecks.length > 0 ? flaggedChecks : undefined,
          reason:
            typeof rec.reason === "string"
              ? rec.reason
              : typeof rec.notes === "string"
                ? rec.notes
                : limitations.length === 0
                  ? "Bespoke freeform member requires licensed specialist FEA & fabrication sign-off."
                  : undefined,
          limitations,
        });
      }
    }
  }
  if (Array.isArray(zoneDecomposition)) {
    for (const z of zoneDecomposition) {
      if (!z || typeof z !== "object") continue;
      const rec = z as BespokeZoneDecomposition;
      if (rec.needs_specialist_review && badges.length === 0) {
        badges.push({
          zone_id: rec.zone_id,
          label: "Needs Specialist Review",
          title: String(rec.title ?? rec.name ?? rec.label ?? rec.zone_id ?? "Bespoke Structural Zone"),
          coverage_state: "PARTIAL",
          reason: "Freeform bespoke zone flagged for licensed specialist peer review.",
        });
      }
    }
  }
  return badges;
}

export function BespokeZoneDecompositionCard({
  zones,
  specialistBadges,
}: {
  zones?: BespokeZoneDecomposition[];
  specialistBadges?: BespokeSpecialistBadge[];
}) {
  const safeZones = Array.isArray(zones) ? zones.filter((z) => z && typeof z === "object") : [];
  const safeBadges = Array.isArray(specialistBadges)
    ? specialistBadges.filter((b) => b && typeof b === "object")
    : [];

  if (safeZones.length === 0 && safeBadges.length === 0) return null;

  return (
    <div
      data-testid="bespoke-zone-decomposition-card"
      className="mx-3.5 mb-2.5 space-y-2 rounded-lg border border-border bg-muted/40 p-2.5 text-[11.5px] text-foreground"
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-foreground">
          <Layers className="h-3.5 w-3.5 text-primary" />
          <span>Bespoke Zone Decomposition</span>
        </div>
        {safeBadges.length > 0 && (
          <span
            data-testid="needs-specialist-review-badge"
            className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300"
          >
            <ShieldAlert className="h-3 w-3" />
            <span>{String(safeBadges[0]?.label || "Needs Specialist Review")}</span>
          </span>
        )}
      </div>

      {safeZones.length > 0 && (
        <div className="space-y-1.5">
          {safeZones.map((zone, idx) => {
            const label = String(zone.title ?? zone.name ?? zone.label ?? zone.zone_id ?? `Zone ${idx + 1}`);
            const catalogBadge =
              zone.catalog_tag ??
              (zone.catalog_id
                ? zone.variant_id
                  ? `${zone.catalog_id}:${zone.variant_id}`
                  : zone.catalog_id
                : undefined);
            return (
              <div
                key={`${zone.zone_id ?? label}-${idx}`}
                className="rounded-md border border-border bg-card px-2.5 py-2 text-card-foreground"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="font-semibold">{label}</span>
                  <div className="flex flex-wrap items-center gap-1">
                    {catalogBadge && (
                      <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[9.5px] text-muted-foreground">
                        {String(catalogBadge)}
                      </span>
                    )}
                    {zone.needs_specialist_review && (
                      <span className="rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-800 dark:text-amber-300">
                        Needs Specialist Review
                      </span>
                    )}
                  </div>
                </div>
                {zone.morphology && (
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    <span className="font-semibold text-foreground">Morphology: </span>
                    {String(zone.morphology)}
                  </div>
                )}
                {zone.structural_system && (
                  <div className="mt-0.5 text-[11px] text-muted-foreground">
                    <span className="font-semibold text-foreground">Structural System: </span>
                    {String(zone.structural_system)}
                  </div>
                )}
                {zone.load_path_summary && (
                  <div className="mt-0.5 text-[11px] text-muted-foreground">
                    <span className="font-semibold text-foreground">Load Path: </span>
                    {String(zone.load_path_summary)}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {safeBadges.length > 0 && (
        <div
          data-testid="specialist-review-limitations"
          className="space-y-1.5 rounded-md border border-amber-500/35 bg-amber-500/10 px-2.5 py-2 text-[11px] text-amber-900 dark:text-amber-200"
        >
          {safeBadges.map((badge, idx) => {
            const heading = String(
              badge.title ??
                (badge.code && badge.label ? `${badge.label} · ${badge.code}` : badge.label ?? badge.code ?? "Specialist Engineering Verification Required"),
            );
            return (
              <div key={idx} className="space-y-0.5">
                <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-3 w-3 shrink-0" />
                  <span>{heading}</span>
                  {badge.discipline && (
                    <span className="rounded bg-amber-500/20 px-1 py-0.5 font-mono text-[9.5px]">
                      {String(badge.discipline)}
                    </span>
                  )}
                  {badge.coverage_state && (
                    <span className="rounded bg-amber-500/20 px-1 py-0.5 font-mono text-[9.5px]">
                      {String(badge.coverage_state)}
                    </span>
                  )}
                  {badge.code_clause && (
                    <span className="font-mono text-[9.5px] opacity-85">{String(badge.code_clause)}</span>
                  )}
                </div>
                {badge.reason && <p className="pl-4 text-[10.5px]">{String(badge.reason)}</p>}
                {Array.isArray(badge.check_ids) && badge.check_ids.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1 pl-4 text-[10px]">
                    {badge.check_ids.map((chk, cIdx) => (
                      <span key={cIdx} className="rounded bg-amber-500/15 px-1.5 py-0.5 font-mono">
                        {String(chk)}
                      </span>
                    ))}
                  </div>
                )}
                {Array.isArray(badge.limitations) && badge.limitations.length > 0 && (
                  <ul className="list-disc space-y-0.5 pl-8 text-[10.5px]">
                    {badge.limitations.map((lim, lIdx) => (
                      <li key={lIdx}>{String(lim)}</li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function formatNumber(val: unknown, digits = 2, fallback = "—"): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return fallback;
  return val.toFixed(digits);
}

function formatDriftRatio(val: unknown): string {
  if (typeof val !== "number" || !Number.isFinite(val) || val <= 0) return "—";
  const denom = Math.round(1 / val);
  return `H/${denom}`;
}

export function AntigravityStepChecklist({
  steps,
  round,
  maxRounds,
  active,
}: {
  steps: StepPlanItem[];
  round?: number;
  maxRounds?: number;
  active?: boolean;
}) {
  const [expanded, setExpanded] = useState(Boolean(active));
  if (!steps.length) return null;
  const doneCount = steps.filter((s) => s.status === "done").length;
  const totalCount = steps.length;
  const isOpen = active ? true : expanded;

  return (
    <div
      className="my-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-xs text-[#0F172A] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4]"
      aria-label="Engineering workflow checklist"
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={isOpen}
        className="flex w-full cursor-pointer items-center justify-between gap-2 text-left"
      >
        <div className="flex items-center gap-1.5 font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          {active ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0F766E] dark:text-white" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-[#4ADE80]" />
          )}
          <span>Engineering Workflow</span>
          <span className="font-mono text-[11px] font-normal tabular-nums text-[#64748B] dark:text-[#B8C0CC]">
            {doneCount}/{totalCount} done
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {typeof round === "number" && round > 0 && (
            <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]">
              Round {round}
              {maxRounds ? `/${maxRounds}` : ""}
            </span>
          )}
          {!active && (
            <span className="text-[#64748B] dark:text-[#B8C0CC]">
              {isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          )}
        </div>
      </button>

      {isOpen && (
        <ol className="mt-2 space-y-1 border-t border-[#E2E8F0] pt-2 dark:border-[#383C44]">
          {steps.map((step, i) => {
            const st = step.status || "pending";
            return (
              <li
                key={step.id || `${step.title}-${i}`}
                className="flex items-start gap-2 text-[11.5px] leading-snug"
              >
                {st === "done" ? (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-[#4ADE80]" />
                ) : st === "in_progress" ? (
                  <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-[#0F766E] dark:text-white" />
                ) : st === "failed" ? (
                  <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600 dark:text-[#F87171]" />
                ) : (
                  <Circle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-300" />
                )}
                <span
                  className={
                    st === "in_progress"
                      ? "font-medium text-[#0F172A] dark:text-[#F1F2F4]"
                      : st === "done"
                        ? "text-[#475569] dark:text-[#B8C0CC]"
                        : st === "failed"
                          ? "font-medium text-rose-700 dark:text-[#FCA5A5]"
                          : "text-[#64748B] dark:text-[#B8C0CC]"
                  }
                >
                  {step.title}
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

export function EngineeringClarificationCard({
  clarification,
  disabled,
  initialSelections,
  initialNote,
  initialSubmitted,
  turnFailed,
  onAnswersChange,
  onSubmitAnswers,
}: {
  clarification: EngineeringClarificationArtifact;
  disabled?: boolean;
  initialSelections?: Record<string, number[]>;
  initialNote?: string;
  initialSubmitted?: boolean;
  turnFailed?: boolean;
  onAnswersChange?: (state: {
    selections: Record<string, number[]>;
    customNote: string;
    submitted: boolean;
  }) => void;
  onSubmitAnswers?: (prompt: string) => void;
}) {
  const [selections, setSelections] = useState<Record<string, number[]>>(() => {
    if (initialSelections && Object.keys(initialSelections).length > 0) {
      return initialSelections;
    }
    const init: Record<string, number[]> = {};
    for (const q of clarification.questions || []) {
      const rec = Math.min(Math.max(0, q.recommendedIndex ?? 0), Math.max(0, (q.options?.length || 1) - 1));
      init[q.id] = [rec];
    }
    return init;
  });
  const [customNote, setCustomNote] = useState(initialNote ?? "");
  const [submittedState, setSubmittedState] = useState<{
    value: boolean;
    submittedWhileFailed: boolean;
  }>(() => ({
    value: Boolean(initialSubmitted) && !turnFailed,
    submittedWhileFailed: false,
  }));
  const submitted = submittedState.value && (!turnFailed || submittedState.submittedWhileFailed);

  useEffect(() => {
    if (turnFailed && !submitted && submittedState.value) {
      onAnswersChange?.({ selections, customNote, submitted: false });
    }
  }, [turnFailed, submitted, submittedState.value, selections, customNote, onAnswersChange]);

  const toggleOption = (qId: string, idx: number, allowMultiple?: boolean) => {
    if (disabled || submitted) return;
    setSelections((prev) => {
      const cur = prev[qId] || [];
      let updated: Record<string, number[]>;
      if (allowMultiple) {
        if (cur.includes(idx)) {
          const next = cur.filter((v) => v !== idx);
          updated = { ...prev, [qId]: next.length ? next : [idx] };
        } else {
          updated = { ...prev, [qId]: [...cur, idx] };
        }
      } else {
        updated = { ...prev, [qId]: [idx] };
      }
      onAnswersChange?.({ selections: updated, customNote, submitted });
      return updated;
    });
  };

  const buildReplyPrompt = (useDefaultsOnly: boolean) => {
    const rawNext = clarification.nextActionAfterAnswers?.trim();
    const nextStep =
      rawNext === "generate_3d_directly"
        ? "Now generate the verified 3D proposal using the selected engineering engine."
        : !rawNext || rawNext === "propose_engineering_plan"
          ? "Now draft the structured Engineering Plan (`propose_engineering_plan`) using these confirmed decisions."
          : rawNext;
    const lines = (clarification.questions || []).map((q, idx) => {
      const rec = Math.min(Math.max(0, q.recommendedIndex ?? 0), Math.max(0, (q.options?.length || 1) - 1));
      const chosenIndices = useDefaultsOnly ? [rec] : selections[q.id] || [rec];
      const labels = chosenIndices.map((i) => q.options[i] ?? q.options[0]).filter(Boolean);
      return `${idx + 1}. ${q.question} -> ${labels.join("; ")}`;
    });
    const notePart = !useDefaultsOnly && customNote.trim() ? `\nAdditional engineer notes: ${customNote.trim()}` : "";
    return `Confirmed engineering scope & parameters for "${clarification.title}":\n${lines.join("\n")}${notePart}\n\n${nextStep}`;
  };

  const handleConfirm = (useDefaultsOnly = false) => {
    if (!onSubmitAnswers || disabled) return;
    setSubmittedState({ value: true, submittedWhileFailed: Boolean(turnFailed) });
    onAnswersChange?.({ selections, customNote, submitted: true });
    onSubmitAnswers(buildReplyPrompt(useDefaultsOnly));
  };

  return (
    <div
      className="my-2 overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-xs dark:bg-[#25272B] dark:border-[#383C44]"
      aria-label={`Engineering Clarification: ${clarification.title}`}
    >
      <div className="border-b border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#0F766E] dark:text-white">
            <Sliders className="h-3.5 w-3.5" />
            <span>Scope &amp; Scale Clarification</span>
          </div>
          <span className="rounded-full bg-amber-50 px-2 py-0.5 font-mono text-[10px] font-medium text-amber-800 ring-1 ring-amber-200 dark:bg-[#332714] dark:text-[#FCD581] dark:ring-[#F5B94A]/35">
            {clarification.questions?.length || 0} decisions
          </span>
        </div>
        <h4 className="mt-1 text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{clarification.title}</h4>
        <p className="mt-0.5 text-xs leading-relaxed text-[#475569] dark:text-[#B8C0CC]">{clarification.contextSummary}</p>
      </div>

      <div className="space-y-3 px-3.5 py-3 text-xs text-[#334155] dark:text-[#D1D5DB]">
        {clarification.detectedAmbiguities && clarification.detectedAmbiguities.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-2.5 py-2 dark:border-[#F5B94A]/40 dark:bg-[#332714]/80">
            <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-amber-900 dark:text-[#FDE68A]">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600 dark:text-[#F5B94A]" />
              <span>Why we are confirming before modeling</span>
            </div>
            <ul className="space-y-0.5 text-[11px] text-amber-950/90">
              {clarification.detectedAmbiguities.map((amb, i) => (
                <li key={i} className="leading-snug">
                  • {amb}
                </li>
              ))}
            </ul>
          </div>
        )}

        {(clarification.questions || []).map((q, qIdx) => {
          const recIdx = Math.min(Math.max(0, q.recommendedIndex ?? 0), Math.max(0, (q.options?.length || 1) - 1));
          const selected = selections[q.id] || [recIdx];
          return (
            <div key={q.id || qIdx} className="space-y-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 dark:border-[#383C44] dark:bg-[#18191C]">
              <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                {qIdx + 1}. {q.question}
              </div>
              {q.whyItMatters && <p className="text-[11px] text-[#64748B] dark:text-[#B8C0CC]">{q.whyItMatters}</p>}
              <div className="space-y-1 pt-0.5">
                {(q.options || []).map((opt, oIdx) => {
                  const isChosen = selected.includes(oIdx);
                  const isRec = oIdx === recIdx;
                  return (
                    <button
                      key={`${q.id}-${oIdx}`}
                      type="button"
                      disabled={disabled || submitted}
                      aria-pressed={isChosen}
                      onClick={() => toggleOption(q.id, oIdx, q.allowMultiple)}
                      className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-left text-[11.5px] transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                        isChosen
                          ? "border-[#0F766E] bg-[#F0FDFA] font-medium text-[#0F172A] dark:border-white dark:bg-white/12 dark:text-[#F1F2F4]"
                          : "border-[#E2E8F0] bg-white text-[#334155] hover:border-[#94A3B8] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#D1D5DB]"
                      }`}
                    >
                      <span className="leading-snug">{opt}</span>
                      {isRec && (
                        <span className="shrink-0 font-mono text-[10px] font-semibold text-[#0F766E] dark:text-white">
                          Recommended
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}

        <div>
          <input
            type="text"
            value={customNote}
            disabled={disabled || submitted}
            onChange={(e) => {
              const nextNote = e.target.value;
              setCustomNote(nextNote);
              onAnswersChange?.({ selections, customNote: nextNote, submitted });
            }}
            placeholder="Optional engineering note (e.g. main span 280m, 4 lanes + lower walkway)..."
            aria-label="Additional engineering note"
            className="w-full rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:bg-white focus:outline-none dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:placeholder:text-[#7A8290] dark:focus:border-white"
          />
        </div>

        {onSubmitAnswers && (
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <button
              type="button"
              disabled={disabled || submitted}
              onClick={() => handleConfirm(false)}
              className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-55 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>{submitted ? "Submitted choices" : "Confirm & Continue"}</span>
            </button>
            <button
              type="button"
              disabled={disabled || submitted}
              onClick={() => handleConfirm(true)}
              className="inline-flex cursor-pointer items-center justify-center rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] font-medium text-[#475569] transition-colors hover:border-[#0F766E] hover:text-[#0F766E] disabled:cursor-not-allowed disabled:opacity-55 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-white dark:hover:text-white"
            >
              Use Recommended Defaults
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export function EngineeringPlanCard({
  plan,
  disabled,
  onApprove,
  onRefine,
}: {
  plan: EngineeringPlanArtifact;
  disabled?: boolean;
  onApprove?: (prompt: string) => void;
  onRefine?: (prompt: string) => void;
}) {
  const [showAssumptions, setShowAssumptions] = useState(true);
  const [showCriteria, setShowCriteria] = useState(false);

  const refineChips = [
    { label: "Switch to pile caps", prompt: `Refine plan ${plan.planId || ""}: use reinforced concrete pile caps instead of pad footings.` },
    { label: "Increase span +20%", prompt: `Refine plan ${plan.planId || ""}: increase primary clear span by 20% and re-check load path.` },
    { label: "Steel -> Concrete frame", prompt: `Refine plan ${plan.planId || ""}: evaluate an RCC frame alternative to steel.` },
    { label: "Check Seismic Zone IV", prompt: `Refine plan ${plan.planId || ""}: update lateral design to Seismic Zone IV with higher ductility.` },
  ];

  const effectiveEngine =
    plan.executionEngine ||
    (plan.zones && plan.zones.length >= 2 ? "federated_mega_project" : "universal_blueprint");

  const handleApprove = () => {
    if (!onApprove) return;
    const raw = (plan.approvePrompt || "").trim();
    const looksNonExecutable =
      !raw ||
      /concept plan only|next,\s*confirm|confirm native dimensions|before composing/i.test(raw);
    let buildPrompt: string;
    if (effectiveEngine === "federated_mega_project") {
      buildPrompt = !looksNonExecutable
        ? raw
        : `Approved multi-zone mega-project plan "${plan.title}" (${plan.planId || "mega"}). Immediately call compose_mega_project (REVIEW_REQUIRED) uniting all planned zones with coordinated ENU offsets, verified Universal Component Library entries, 6-gate BIM QA, and unified 5-tier BOQ.`;
    } else if (effectiveEngine === "master_structure") {
      buildPrompt = !looksNonExecutable
        ? raw
        : `Approved Master Catalog engineering plan "${plan.title}" (${plan.planId || "master"}). Immediately call build_master_structure (REVIEW_REQUIRED) using the planned spans, dimensions, foundation type, and design basis.`;
    } else {
      buildPrompt = looksNonExecutable
        ? `Approved engineering plan "${plan.title}" (${plan.planId || "concept"}). Proceeding with stated [CONCEPT_ASSUMPTION] values. Immediately compose the 3D UniversalStructureBlueprint, run simulate_universal_blueprint (FEA + auto-sizing + rebar + BOQ), and call synthesize_universal_structure so I can approve and save the 3D model.`
        : `Approved plan "${plan.title}" (${plan.planId || "concept"}): ${raw}\n\nProceed immediately with stated [CONCEPT_ASSUMPTION] values: compose the 3D UniversalStructureBlueprint, run simulate_universal_blueprint, and call synthesize_universal_structure.`;
    }
    onApprove(buildPrompt);
  };

  return (
    <div
      className="my-2 overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-xs dark:bg-[#25272B] dark:border-[#383C44]"
      aria-label={`Engineering Plan: ${plan.title}`}
    >
      {/* Header */}
      <div className="border-b border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#0F766E] dark:text-white">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Engineering Plan Artifact</span>
            {plan.complexityTier === "extreme_mega_project" && (
              <span className="rounded bg-[#0F766E]/10 px-1.5 py-0.5 font-mono text-[9.5px] font-bold text-[#0F766E] dark:bg-white/12 dark:text-white">
                MEGA-PROJECT
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            <span className="rounded-full bg-[#F0FDFA] px-2 py-0.5 font-mono text-[10px] font-medium text-[#0F766E] ring-1 ring-[#CCFBF1] dark:bg-white/12 dark:text-white dark:ring-white/25">
              {effectiveEngine === "federated_mega_project"
                ? "Multi-Zone Federation"
                : effectiveEngine === "master_structure"
                  ? "Master Catalog LOD 350+"
                  : "Universal Blueprint FEA"}
            </span>
            <span className="rounded-full bg-white px-2 py-0.5 font-mono text-[10px] font-medium text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]">
              {plan.designCode || "IS 456 / IS 800"}
            </span>
          </div>
        </div>
        <h4 className="mt-1 text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{plan.title}</h4>
        <p className="mt-0.5 text-xs leading-relaxed text-[#475569] dark:text-[#B8C0CC]">{plan.projectBrief}</p>
      </div>

      <div className="space-y-2.5 px-3.5 py-3 text-xs text-[#334155] dark:text-[#D1D5DB]">
        {/* Structural system & Load path */}
        <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="flex items-center gap-1.5 font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
            <Layers className="h-3.5 w-3.5 text-[#0F766E] dark:text-white" />
            <span>{plan.structuralSystem}</span>
          </div>
          {plan.loadPath?.length > 0 && (
            <p className="mt-1 text-[11px] leading-relaxed text-[#475569] dark:text-[#B8C0CC]">
              <span className="font-semibold text-[#334155] dark:text-[#D1D5DB]">Load Path: </span>
              {plan.loadPath.join(" → ")}
            </p>
          )}
        </div>

        {/* Multi-Zone Execution Matrix (Extreme / Federated Projects) */}
        {plan.zones && plan.zones.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
              Coordinated Project Zones ({plan.zones.length})
            </div>
            <div className="max-h-48 space-y-1 overflow-y-auto pr-0.5">
              {plan.zones.map((z, idx) => (
                <div
                  key={`${z.zone_id}-${idx}`}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                      {idx + 1}. {z.title}
                    </span>
                    <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[9.5px] font-medium text-[#0F766E] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]">
                      {z.engine === "master_structure" ? "Master Catalog" : "FEA Blueprint"}
                      {z.registry_or_assembly_hint ? ` · ${z.registry_or_assembly_hint}` : ""}
                    </span>
                  </div>
                  {(z.dimensions_summary || z.role_in_project) && (
                    <div className="mt-0.5 text-[11px] text-[#475569] dark:text-[#B8C0CC]">
                      {[z.dimensions_summary, z.role_in_project].filter(Boolean).join(" — ")}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Bespoke Zone Decomposition & Specialist Review Card */}
        {(Boolean(plan.zone_decomposition?.length) || Boolean(plan.specialist_review_badges?.length)) && (
          <div className="-mx-3.5">
            <BespokeZoneDecompositionCard
              zones={plan.zone_decomposition}
              specialistBadges={plan.specialist_review_badges}
            />
          </div>
        )}

        {/* Morphology decomposition */}
        {plan.morphologyDecomposition?.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
              Morphology Decomposition
            </div>
            <ul className="space-y-1">
              {plan.morphologyDecomposition.map((item, idx) => (
                <li key={idx} className="flex items-start gap-1.5 text-[11.5px] leading-snug">
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#0F766E] dark:bg-white" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Universal Library Components */}
        {plan.universalComponents?.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
              Universal Library Components ({plan.universalComponents.length})
            </div>
            <div className="max-h-44 space-y-1 overflow-y-auto pr-0.5">
              {plan.universalComponents.map((comp, idx) => (
                <div
                  key={`${comp.catalog_id}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-1.5 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
                >
                  <div className="min-w-0">
                    <div className="font-medium text-[#0F172A] dark:text-[#F1F2F4]">{comp.role}</div>
                    {comp.rationale && (
                      <div className="text-[10.5px] text-[#64748B] dark:text-[#B8C0CC]">{comp.rationale}</div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => openUniversalCatalogItem(comp.catalog_id, comp.variant_id || undefined)}
                    title="Inspect this component in the Universal Library"
                    className="inline-flex cursor-pointer items-center gap-1 rounded bg-white px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#0F766E] ring-1 ring-[#CCFBF1] transition-colors hover:bg-[#F0FDFA] dark:bg-[#25272B] dark:text-white dark:ring-white/25 dark:hover:bg-white/10"
                  >
                    <Box className="h-3 w-3" />
                    <span>{comp.catalog_id}</span>
                    {comp.variant_id && <span className="text-[#64748B] dark:text-[#B8C0CC]">· {comp.variant_id}</span>}
                    <ExternalLink className="h-2.5 w-2.5 opacity-70" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Load Cases */}
        {plan.loadCases?.length > 0 && (
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-[10.5px] font-semibold text-[#64748B] dark:text-[#B8C0CC]">Load Cases:</span>
            {plan.loadCases.map((lc, i) => (
              <span
                key={i}
                className="rounded bg-[#F8FAFC] px-1.5 py-0.5 font-mono text-[10px] text-[#334155] ring-1 ring-[#E2E8F0] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:ring-[#383C44]"
              >
                {lc}
              </span>
            ))}
          </div>
        )}

        {/* Assumptions & Unknowns */}
        {plan.assumptionsAndUnknowns?.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-2.5 py-1.5 dark:border-[#F5B94A]/40 dark:bg-[#332714]/80">
            <button
              type="button"
              onClick={() => setShowAssumptions((v) => !v)}
              className="flex w-full cursor-pointer items-center justify-between text-[11px] font-semibold text-amber-900 dark:text-[#FDE68A]"
            >
              <span className="flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-600 dark:text-[#F5B94A]" />
                Assumptions &amp; Unverified Inputs ({plan.assumptionsAndUnknowns.length})
              </span>
              {showAssumptions ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </button>
            {showAssumptions && (
              <ul className="mt-1.5 space-y-1 text-[11px] text-amber-950/90">
                {plan.assumptionsAndUnknowns.map((a, i) => (
                  <li key={i} className="leading-snug">
                    • {a}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Verification Criteria */}
        {plan.verificationCriteria?.length > 0 && (
          <div>
            <button
              type="button"
              onClick={() => setShowCriteria((v) => !v)}
              className="flex cursor-pointer items-center gap-1 text-[11px] font-medium text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
            >
              {showCriteria ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              <span>Verification Gate Criteria ({plan.verificationCriteria.length})</span>
            </button>
            {showCriteria && (
              <ul className="mt-1 space-y-0.5 pl-4 text-[11px] text-[#475569] dark:text-[#B8C0CC]">
                {plan.verificationCriteria.map((c, i) => (
                  <li key={i} className="list-disc">
                    {c}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Quick Refine Chips */}
        {onRefine && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {refineChips.map((chip) => (
              <button
                key={chip.label}
                type="button"
                disabled={disabled}
                onClick={() => onRefine(chip.prompt)}
                className="cursor-pointer rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[10.5px] font-medium text-[#334155] transition-colors hover:border-[#0F766E] hover:bg-[#F0FDFA] hover:text-[#0F766E] disabled:cursor-not-allowed disabled:opacity-50 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:border-white dark:hover:bg-white/10 dark:hover:text-white"
              >
                {chip.label}
              </button>
            ))}
          </div>
        )}

        {/* Primary CTA */}
        {onApprove && (
          <div className="flex items-center gap-2 pt-1">
            <button
              type="button"
              disabled={disabled}
              onClick={handleApprove}
              className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#0D655E] disabled:cursor-not-allowed disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>Approve Plan &amp; Build 3D</span>
            </button>
          </div>
        )}

        {plan.disclaimer && (
          <p className="border-t border-[#E2E8F0] pt-2 text-[10.5px] leading-snug text-[#64748B] dark:border-[#383C44] dark:text-[#B8C0CC]">
            {plan.disclaimer}
          </p>
        )}
      </div>
    </div>
  );
}

type VerificationTabId = "overview" | "diff" | "rebar" | "boq" | "notices";

export function VerificationSummaryCard({
  report,
  onExportDossier,
  onRequestFix,
}: {
  report: UniversalVerificationReport;
  onExportDossier?: () => void;
  onRequestFix?: (fixPrompt: string) => void;
}) {
  const [activeTab, setActiveTab] = useState<VerificationTabId>("overview");
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [showFullDisclaimer, setShowFullDisclaimer] = useState(false);

  const heatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const setHeatmapEnabled = useProjectStore((s) => s.setUtilizationHeatmapEnabled);
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);

  const summary = report.summary || {};
  const eq = report.equilibriumProof || {};
  const stab = report.stability || {};
  const passed = Boolean(report.passed ?? summary.passed);
  const eqVerified = Boolean(eq.verified ?? summary.equilibrium_verified);
  const isSingular = Boolean(summary.singular);
  const qaGate = report.qaGate ?? null;
  const qaBlocked = qaGate?.passed === false;
  const isBlocked = !eqVerified || isSingular || qaBlocked;

  const maxDcr = summary.max_member_dcr;
  const maxDefl = summary.max_deflection_mm;
  const driftRatio = stab.drift_ratio ?? summary.drift_ratio;
  const otFs = stab.overturning_fs ?? summary.overturning_fs;
  const slFs = stab.sliding_fs ?? summary.sliding_fs;
  const maxBearing = resolveMaxBearingKpa(report);
  const sbcKpa = resolveSoilBearingKpa(report);
  const sbcSource = report.soilBearingSource ?? summary.soil_bearing_source ?? "ASSUMED_GEOTECH_DEFAULT";
  const compCount =
    report.universalComponentCount ??
    summary.universal_component_count ??
    summary.component_count ??
    null;

  const diffRows = useMemo(
    () => (Array.isArray(report.autoSizingDiff) ? report.autoSizingDiff : []),
    [report.autoSizingDiff],
  );
  const boqRows = useMemo(
    () => (Array.isArray(report.universalBoq) ? report.universalBoq : []),
    [report.universalBoq],
  );
  const noticeRows = useMemo(() => {
    const out: string[] = [];
    if (Array.isArray(report.warnings)) out.push(...report.warnings);
    if (Array.isArray(report.issues)) out.push(...report.issues);
    return out;
  }, [report.warnings, report.issues]);

  const rebar = report.rebarSummary;
  const rebarStatus = rebar?.release_status || (rebar ? "READY" : null);

  const dcrTone = isSingular
    ? "text-rose-700 dark:text-[#FCA5A5]"
    : typeof maxDcr === "number"
      ? maxDcr <= 0.85
        ? "text-emerald-700 dark:text-[#86EFAC]"
        : maxDcr <= 1.0
          ? "text-amber-700 dark:text-[#FCD581]"
          : "text-rose-700 dark:text-[#FCA5A5]"
      : "text-[#0F172A] dark:text-[#F1F2F4]";

  const bearingUtil =
    typeof maxBearing === "number" && typeof sbcKpa === "number" && sbcKpa > 0
      ? maxBearing / sbcKpa
      : null;
  const bearingTone =
    bearingUtil !== null
      ? bearingUtil <= 0.85
        ? "text-emerald-700 dark:text-[#86EFAC]"
        : bearingUtil <= 1.0
          ? "text-amber-700 dark:text-[#FCD581]"
          : "text-rose-700 dark:text-[#FCA5A5]"
      : "text-[#0F172A] dark:text-[#F1F2F4]";

  const tabs: Array<{ id: VerificationTabId; label: string; count?: number }> = [
    { id: "overview", label: "Overview" },
    { id: "diff", label: "Auto-Sizing Diff", count: diffRows.length },
    { id: "rebar", label: "Rebar & BBS", count: rebar?.cage_count },
    { id: "boq", label: "Universal BOQ", count: boqRows.length },
    { id: "notices", label: "Notices", count: noticeRows.length },
  ];

  const compactDisclaimer =
    "Preliminary automated engineering calculation. Requires licensed SE review.";
  const fullDisclaimer = (report.disclaimer || "").trim();
  const hasLongDisclaimer =
    fullDisclaimer.length > 0 && fullDisclaimer.toLowerCase() !== compactDisclaimer.toLowerCase();

  return (
    <section
      className="my-2 overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-xs dark:bg-[#25272B] dark:border-[#383C44]"
      aria-label={`FEA Verification Report: ${report.title || "Universal Blueprint"}`}
    >
      {/* Crisp 1-line Header Bar */}
      <div
        className={`border-b border-[#E2E8F0] px-2.5 py-2 ${
          isBlocked
            ? "border-t-2 border-t-rose-600 bg-rose-50/50"
            : passed
              ? "bg-[#F8FAFC] border-t-2 border-t-emerald-500 dark:bg-[#18191C]"
              : "bg-amber-50/40 border-t-2 border-t-amber-500"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            {isBlocked ? (
              <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-600 dark:text-[#F87171]" />
            ) : passed ? (
              <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-[#4ADE80]" />
            ) : (
              <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-[#F5B94A]" />
            )}
            <div className="min-w-0">
              <div
                className="truncate text-[12px] font-semibold leading-tight text-[#0F172A] dark:text-[#F1F2F4]"
                title={[report.title, report.designCode, report.structuralSystem].filter(Boolean).join(" · ")}
              >
                {report.title || "3D FEA & Code Verification"}
              </div>
              {(report.designCode || report.structuralSystem) && (
                <div className="truncate font-mono text-[9.5px] leading-tight text-[#64748B] dark:text-[#B8C0CC]">
                  {[report.designCode, report.structuralSystem].filter(Boolean).join(" · ")}
                </div>
              )}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <span
              className={`inline-flex items-center rounded-full px-1.5 py-0.5 font-mono text-[9.5px] font-semibold ${
                isBlocked
                  ? "bg-rose-100 text-rose-800 dark:bg-[#462529] dark:text-[#FCA5A5]"
                  : passed
                    ? "bg-emerald-100 text-emerald-800 dark:bg-[#1E3829] dark:text-[#86EFAC]"
                    : "bg-amber-100 text-amber-900 dark:bg-[#3F3017] dark:text-[#FDE68A]"
              }`}
            >
              {isBlocked ? "BLOCKED" : passed ? "FEA PASSED" : report.status || "REVIEW"}
            </span>
            <button
              type="button"
              onClick={() => setHeatmapEnabled(!heatmapEnabled)}
              aria-pressed={heatmapEnabled}
              aria-label={heatmapEnabled ? "FEA DCR Heatmap: ON" : "FEA DCR Heatmap"}
              title={heatmapEnabled ? "Hide 3D FEA DCR Heatmap" : "Toggle 3D FEA DCR Heatmap (display-only)"}
              className={`!min-h-0 inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-md transition-colors ${
                heatmapEnabled
                  ? "bg-[#0F766E] text-white dark:bg-white dark:text-[#18191C]"
                  : "bg-white text-[#475569] ring-1 ring-[#E2E8F0] hover:border-[#0F766E] hover:text-[#0F766E] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:border-white dark:hover:text-white"
              }`}
            >
              <Flame className="h-3 w-3" />
            </button>
            {onExportDossier && (
              <button
                type="button"
                onClick={onExportDossier}
                aria-label="Export Dossier"
                title="Export engineering verification dossier (.md)"
                className="!min-h-0 inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-md bg-white text-[#475569] ring-1 ring-[#E2E8F0] transition-colors hover:text-[#0F766E] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:text-white"
              >
                <Download className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Deduplicated Blocked Strip */}
      {isBlocked && (
        <div
          role="alert"
          className="border-b border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[10.5px] text-rose-950 dark:border-[#F87171]/40 dark:bg-[#381F22]"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="truncate font-mono text-[10px] font-bold tracking-wide text-rose-800 dark:text-[#FCA5A5]">
              {isSingular || !eqVerified ? "MECHANISM / UNSTABLE · CANNOT SAVE" : "BIM QA BLOCKED · CANNOT SAVE"}
            </span>
            {onRequestFix && (
              <button
                type="button"
                onClick={() => {
                  const reasons: string[] = [];
                  if (isSingular || !eqVerified) {
                    reasons.push(
                      `singular/equilibrium failed (residual=${formatNumber(eq.max_force_residual_kn ?? summary.max_force_residual_kn, 2)} kN)`,
                    );
                  }
                  if (qaBlocked) {
                    reasons.push(qaGate?.summary || "Pre-Save BIM QA Gate failed");
                  }
                  onRequestFix(
                    `Repair the blocked blueprint "${report.title || "structure"}" (${reasons.join("; ")}). Fix support fixity/bracing and eliminate clashes/rebar errors, re-run simulate_universal_blueprint until passed, then propose save.`,
                  );
                }}
                className="!min-h-0 inline-flex shrink-0 cursor-pointer items-center gap-1 rounded border border-rose-300 bg-white px-2 py-0.5 text-[10px] font-semibold text-rose-800 hover:bg-rose-100 dark:border-[#F87171]/50 dark:bg-[#25272B] dark:text-[#FCA5A5] dark:hover:bg-[#522B30]"
              >
                <Wrench className="h-2.5 w-2.5" />
                <span>Fix in Chat</span>
              </button>
            )}
          </div>
          {qaBlocked && Array.isArray(qaGate?.violations) && qaGate.violations.length > 0 ? (
            <ul className="mt-1 space-y-0.5 text-[10px] leading-snug text-rose-900 dark:text-[#FECACA]">
              {qaGate.violations.slice(0, 3).map((v, idx) => (
                <li key={`${v.code || "v"}-${idx}`} className="truncate" title={v.message || v.code || ""}>
                  <span className="font-mono font-semibold">{v.code || v.gate || "QA"}</span>
                  {v.message ? ` · ${v.message}` : ""}
                </li>
              ))}
              {qaGate.violations.length > 3 && (
                <li className="font-mono text-[9.5px] text-rose-700 dark:text-[#FCA5A5]">
                  +{qaGate.violations.length - 3} more coordination issues
                </li>
              )}
            </ul>
          ) : (
            qaBlocked && qaGate?.summary && <p className="mt-0.5 truncate text-[10px] text-rose-900 dark:text-[#FECACA]">{qaGate.summary}</p>
          )}
        </div>
      )}

      {/* Compact 4-KPI Strip */}
      <div className="grid grid-cols-2 gap-1.5 border-b border-[#E2E8F0] bg-white p-2 text-xs dark:bg-[#25272B] dark:border-[#383C44]">
        <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[9.5px] font-medium text-[#64748B] dark:text-[#B8C0CC]">Max Member DCR</div>
          <div className={`mt-0.5 font-mono text-[12.5px] font-semibold leading-tight tabular-nums ${dcrTone}`}>
            {isSingular ? "INVALID" : formatNumber(maxDcr, 3)}
          </div>
          <div className="font-mono text-[9.5px] tabular-nums text-[#64748B] dark:text-[#B8C0CC]">
            {isSingular ? "Mechanism · unrestrained" : `Defl. ${formatNumber(maxDefl, 2)} mm`}
          </div>
        </div>

        <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[9.5px] font-medium text-[#64748B] dark:text-[#B8C0CC]">Lateral Drift</div>
          <div className="mt-0.5 font-mono text-[12.5px] font-semibold leading-tight tabular-nums text-[#0F172A] dark:text-[#F1F2F4]">
            {formatDriftRatio(driftRatio)}
          </div>
          <div className="font-mono text-[9.5px] tabular-nums text-[#64748B] dark:text-[#B8C0CC]">
            OT {formatNumber(otFs, 2)} · SL {formatNumber(slFs, 2)}
          </div>
        </div>

        <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[9.5px] font-medium text-[#64748B] dark:text-[#B8C0CC]">Footing Bearing</div>
          <div className={`mt-0.5 font-mono text-[12px] font-semibold leading-tight tabular-nums ${bearingTone}`}>
            {formatNumber(maxBearing, 1)} / {formatNumber(sbcKpa, 0)} kPa
          </div>
          <div className="truncate font-mono text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]" title={sbcSource}>
            {sbcSource === "ASSUMED_GEOTECH_DEFAULT" ? "SBC Assumed" : sbcSource}
          </div>
        </div>

        <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[9.5px] font-medium text-[#64748B] dark:text-[#B8C0CC]">Equilibrium: {eqVerified ? "VERIFIED" : "CHECK"}</div>
          <div className="mt-0.5 flex items-center gap-1 font-mono text-[11.5px] font-semibold leading-tight tabular-nums text-[#0F172A] dark:text-[#F1F2F4]">
            <span className={eqVerified ? "text-emerald-700 dark:text-[#86EFAC]" : "text-rose-700 dark:text-[#FCA5A5]"}>
              ΔF {formatNumber(eq.max_force_residual_kn ?? summary.max_force_residual_kn, 4)} kN
            </span>
          </div>
          <div className="truncate font-mono text-[9.5px] tabular-nums text-[#64748B] dark:text-[#B8C0CC]">
            {rebarStatus ? `Rebar: ${rebarStatus}` : compCount != null ? `${compCount} components` : "Steel / RCC"}
          </div>
        </div>
      </div>

      {/* Collapsible Details Toggle + Tabbed Scrollable Inspector */}
      <button
        type="button"
        aria-expanded={detailsOpen}
        onClick={() => setDetailsOpen((o) => !o)}
        className="!min-h-0 flex w-full cursor-pointer items-center justify-between gap-2 bg-[#F8FAFC] px-2.5 py-1.5 text-left text-[10.5px] font-medium text-[#475569] transition-colors hover:bg-slate-100 hover:text-[#0F172A] dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
      >
        <span className="truncate font-mono tabular-nums">
          Details · {diffRows.length} diffs
          {rebar?.cage_count != null ? ` · ${rebar.cage_count} cages` : ""}
          {boqRows.length > 0 ? ` · ${boqRows.length} BOQ` : ""}
          {noticeRows.length > 0 ? ` · ${noticeRows.length} notices` : ""}
        </span>
        {detailsOpen ? <ChevronDown className="h-3.5 w-3.5 shrink-0" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0" />}
      </button>

      {detailsOpen && (
      <div className="border-t border-[#E2E8F0] bg-white dark:bg-[#25272B] dark:border-[#383C44]">
        <div
          role="tablist"
          aria-label="Verification report details"
          className="flex items-center gap-0.5 overflow-x-auto border-b border-[#E2E8F0] bg-[#F8FAFC] px-2 pt-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
        >
          {tabs.map((tab) => {
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-t-md border-b-2 px-2 py-1.5 text-[11px] font-medium transition-colors ${
                  selected
                    ? "border-[#0F766E] bg-white text-[#0F766E] dark:bg-[#25272B] dark:border-white dark:text-white"
                    : "border-transparent text-[#64748B] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
                }`}
              >
                <span>{tab.label}</span>
                {typeof tab.count === "number" && (
                  <span
                    className={`rounded-full px-1.5 py-0.2 font-mono text-[9.5px] tabular-nums ${
                      selected
                        ? "bg-[#F0FDFA] text-[#0F766E] dark:bg-white/12 dark:text-white"
                        : "bg-slate-200/70 text-[#475569] dark:bg-[#2E3137]/70 dark:text-[#B8C0CC]"
                    }`}
                  >
                    {tab.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div
          role="tabpanel"
          className="max-h-60 overflow-y-auto px-3 py-2.5 text-xs text-[#334155] dark:text-[#D1D5DB]"
        >
          {activeTab === "overview" && (
            <div className="space-y-2">
              <div className="grid grid-cols-3 gap-1.5 font-mono text-[10.5px] tabular-nums">
                <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Max Deflection</div>
                  <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{formatNumber(maxDefl, 2)} mm</div>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Components</div>
                  <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{compCount ?? "—"}</div>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Iterations</div>
                  <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                    {summary.iterations_run ?? report.iterations?.length ?? 1}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-1.5 font-mono text-[10.5px] tabular-nums">
                <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Overturning / Sliding FS</div>
                  <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                    {formatNumber(otFs, 2)} / {formatNumber(slFs, 2)}
                  </div>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Moment Residual ΔM</div>
                  <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                    {formatNumber(eq.max_moment_residual_knm ?? summary.max_moment_residual_knm, 4)} kN·m
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
                {diffRows.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setActiveTab("diff")}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[10.5px] font-medium text-[#0F766E] hover:bg-[#F0FDFA] dark:border-[#383C44] dark:bg-[#18191C] dark:text-white dark:hover:bg-white/10"
                  >
                    <Sliders className="h-3 w-3" />
                    <span>{diffRows.length} auto-sizing changes</span>
                  </button>
                )}
                {rebar && (
                  <button
                    type="button"
                    onClick={() => setActiveTab("rebar")}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[10.5px] font-medium text-[#334155] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:text-white"
                  >
                    <Wrench className="h-3 w-3" />
                    <span>
                      {rebar.cage_count ?? 0} cages · {formatNumber(rebar.total_weight_kg, 1)} kg
                    </span>
                  </button>
                )}
                {noticeRows.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setActiveTab("notices")}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-amber-200 bg-amber-50/70 px-2 py-1 text-[10.5px] font-medium text-amber-800 hover:bg-amber-100/70 dark:border-[#F5B94A]/40 dark:bg-[#332714]/80 dark:text-[#FCD581]"
                  >
                    <AlertTriangle className="h-3 w-3" />
                    <span>{noticeRows.length} notices</span>
                  </button>
                )}
              </div>
            </div>
          )}

          {activeTab === "diff" && (
            diffRows.length > 0 ? (
              <table className="w-full border-collapse text-left text-[11px]">
                <thead className="sticky top-0 bg-white text-[10px] font-semibold uppercase tracking-wide text-[#64748B] dark:bg-[#25272B] dark:text-[#B8C0CC]">
                  <tr className="border-b border-[#E2E8F0] dark:border-[#383C44]">
                    <th className="py-1 pr-2">Iter</th>
                    <th className="py-1 pr-2">Element</th>
                    <th className="py-1 pr-2">Change</th>
                    <th className="py-1">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]/70">
                  {diffRows.map((row, i) => {
                    const target = row.target || row.member_id || row.node_id || row.field || "member";
                    const changeStr = formatAutoSizingChange(row, "→");
                    return (
                      <tr key={i} className="hover:bg-[#F8FAFC] dark:hover:bg-[#2E3137]">
                        <td className="py-1.5 pr-2 font-mono text-[10px] tabular-nums text-[#64748B] dark:text-[#B8C0CC]">
                          #{row.iteration ?? i + 1}
                        </td>
                        <td className="py-1.5 pr-2">
                          <button
                            type="button"
                            onClick={() =>
                              window.dispatchEvent(
                                new CustomEvent("geoai:locate-component", { detail: target }),
                              )
                            }
                            className="cursor-pointer font-mono text-[10.5px] font-medium text-[#0F766E] underline decoration-[#0F766E]/40 underline-offset-2 hover:text-[#0D655E] dark:text-white"
                            title="Locate element in 3D viewport"
                          >
                            {target}
                          </button>
                        </td>
                        <td className="py-1.5 pr-2 font-mono text-[10.5px] text-[#0F172A] dark:text-[#F1F2F4]">
                          {changeStr}
                        </td>
                        <td className="py-1.5 text-[10.5px] text-[#64748B] dark:text-[#B8C0CC]">
                          {row.reason || "Code DCR / stability"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <p className="py-2 text-[11px] text-[#64748B] dark:text-[#B8C0CC]">
                All initial sections satisfied strength, deflection, and stability checks without resizing.
              </p>
            )
          )}

          {activeTab === "rebar" && (
            rebar ? (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
                  <div className="space-y-0.5">
                    <div className="text-[11px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                      IS 456 / IS 13920 Rebar &amp; BBS Gate
                    </div>
                    <div className="font-mono text-[11px] tabular-nums text-[#475569] dark:text-[#B8C0CC]">
                      {rebar.cage_count ?? 0} cages · {rebar.unique_bar_marks ?? 0} bar marks ·{" "}
                      {formatNumber(rebar.total_weight_kg, 1)} kg
                    </div>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                      rebar.release_status === "RELEASE_READY"
                        ? "bg-emerald-100 text-emerald-800 dark:bg-[#1E3829] dark:text-[#86EFAC]"
                        : "bg-amber-100 text-amber-900 dark:bg-[#3F3017] dark:text-[#FDE68A]"
                    }`}
                  >
                    {rebar.release_status || "DRAFT"}
                  </span>
                </div>

                {rebar.validation_summary && (
                  <div className="grid grid-cols-3 gap-1.5 font-mono text-[10.5px] tabular-nums">
                    <div className="rounded border border-[#E2E8F0] px-2 py-1.5 dark:border-[#383C44]">
                      <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Passed Cages</div>
                      <div className="font-semibold text-emerald-700 dark:text-[#86EFAC]">
                        {rebar.validation_summary.passed_cages ?? 0}
                      </div>
                    </div>
                    <div className="rounded border border-[#E2E8F0] px-2 py-1.5 dark:border-[#383C44]">
                      <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Blocked Cages</div>
                      <div className="font-semibold text-rose-700 dark:text-[#FCA5A5]">
                        {rebar.validation_summary.blocked_cages ?? 0}
                      </div>
                    </div>
                    <div className="rounded border border-[#E2E8F0] px-2 py-1.5 dark:border-[#383C44]">
                      <div className="font-sans text-[9.5px] text-[#64748B] dark:text-[#B8C0CC]">Warnings</div>
                      <div className="font-semibold text-amber-700 dark:text-[#FCD581]">
                        {rebar.validation_summary.warnings ?? 0}
                      </div>
                    </div>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => setXrayMode(xrayMode === "concrete" ? "off" : "concrete")}
                  aria-pressed={xrayMode === "concrete"}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    xrayMode === "concrete"
                      ? "bg-[#0F766E] text-white dark:bg-white dark:text-[#18191C]"
                      : "bg-[#F8FAFC] text-[#334155] ring-1 ring-[#E2E8F0] hover:text-[#0F766E] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:ring-[#383C44] dark:hover:text-white"
                  }`}
                >
                  <ScanEye className="h-3.5 w-3.5" />
                  <span>{xrayMode === "concrete" ? "X-Ray Rebar: ON" : "X-Ray Rebar in 3D"}</span>
                </button>
              </div>
            ) : (
              <p className="py-2 text-[11px] text-[#64748B] dark:text-[#B8C0CC]">
                No reinforced concrete rebar cages were required for this blueprint.
              </p>
            )
          )}

          {activeTab === "boq" && (
            boqRows.length > 0 ? (
              <div className="space-y-1">
                {boqRows.map((b, i) => (
                  <div
                    key={`${b.catalogId}-${b.variantId}-${i}`}
                    className="flex items-center justify-between gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
                  >
                    <button
                      type="button"
                      onClick={() => openUniversalCatalogItem(b.catalogId, b.variantId)}
                      className="inline-flex min-w-0 cursor-pointer items-center gap-1 truncate font-mono text-[10.5px] font-medium text-[#0F766E] hover:underline dark:text-white"
                    >
                      <Box className="h-3 w-3 shrink-0" />
                      <span className="truncate">{b.catalogId}</span>
                      {b.variantId && <span className="text-[#64748B] dark:text-[#B8C0CC]">· {b.variantId}</span>}
                    </button>
                    <span className="shrink-0 font-mono text-[10.5px] font-semibold tabular-nums text-[#0F172A] dark:text-[#F1F2F4]">
                      × {b.count}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="py-2 text-[11px] text-[#64748B] dark:text-[#B8C0CC]">
                Universal BOQ breakdown not included in this verification snapshot.
              </p>
            )
          )}

          {activeTab === "notices" && (
            noticeRows.length > 0 ? (
              <ul className="space-y-1.5">
                {noticeRows.map((w, i) => (
                  <li
                    key={i}
                    className="flex items-start gap-1.5 rounded-md border border-amber-200 bg-amber-50/70 px-2 py-1.5 text-[11px] leading-snug text-amber-950 dark:border-[#F5B94A]/40 dark:bg-[#332714]/80"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-[#F5B94A]" />
                    <span>{w}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-2 text-[11px] text-[#64748B] dark:text-[#B8C0CC]">No engineering notices or warnings.</p>
            )
          )}
        </div>
      </div>
      )}

      {/* Compact Disclaimer Footer */}
      <div className="border-t border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-[10.5px] text-[#64748B] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1 truncate">
            <Info className="h-3 w-3 shrink-0 text-[#94A3B8] dark:text-[#94A3B8]" />
            <span className="truncate">{compactDisclaimer}</span>
          </span>
          {hasLongDisclaimer && (
            <button
              type="button"
              onClick={() => setShowFullDisclaimer((v) => !v)}
              aria-expanded={showFullDisclaimer}
              className="shrink-0 cursor-pointer font-medium text-[#0F766E] hover:underline dark:text-white"
            >
              {showFullDisclaimer ? "Hide" : "Full disclaimer"}
            </button>
          )}
        </div>
        {showFullDisclaimer && hasLongDisclaimer && (
          <p className="mt-1 leading-relaxed text-[#475569] dark:text-[#B8C0CC]">{fullDisclaimer}</p>
        )}
      </div>
    </section>
  );
}

const READINESS_BADGE_STYLES: Record<string, string> = {
  PROFESSIONALLY_APPROVED: "text-emerald-700 dark:text-[#86EFAC]",
  COMPUTATIONALLY_VERIFIED: "text-teal-700 dark:text-white",
  DETAILED: "text-sky-700 dark:text-[#7DD3FC]",
  PRELIMINARY: "text-amber-700 dark:text-[#FCD581]",
  CONCEPTUAL: "text-slate-600 dark:text-[#B8C0CC]",
};

type AnyRecord = Record<string, unknown>;

async function triggerAuthenticatedDownload(url: string, fallbackName: string): Promise<void> {
  if (typeof document === "undefined") return;
  const apiBase = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001").replace(/\/$/, "");
  const fullUrl = /^https?:\/\//i.test(url)
    ? url
    : `${apiBase}${url.startsWith("/") ? url : `/${url}`}`;
  const resp = await authenticatedFetch(fullUrl);
  if (!resp.ok) {
    throw new Error(`Export download failed (${resp.status}).`);
  }
  const blob = await resp.blob();
  const objUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objUrl;
    link.download = fallbackName;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } finally {
    URL.revokeObjectURL(objUrl);
  }
}

export function DualAudienceEngineeringCard({
  report,
  onExportDossier,
}: {
  report: DualAudienceReport | AnyRecord;
  onExportDossier?: () => void;
}) {
  const [engineerOpen, setEngineerOpen] = useState(false);
  const [downloadErr, setDownloadErr] = useState<string | null>(null);
  const raw = report as AnyRecord;
  const owner = ((raw.owner_summary ?? raw.ownerSummary ?? {}) as AnyRecord);
  const eng = ((raw.engineer_deliverables ?? raw.engineerDeliverables ?? {}) as AnyRecord);

  const readinessKey = String(
    owner.readiness_state ?? owner.readinessState ?? eng.readiness_state ?? eng.readinessState ?? "PRELIMINARY",
  ).toUpperCase();
  const badgeStyle = READINESS_BADGE_STYLES[readinessKey] ?? READINESS_BADGE_STYLES.PRELIMINARY;
  const rawLabel = String(owner.readiness_label ?? owner.readinessLabel ?? "");
  const badgeText = rawLabel && rawLabel.includes(readinessKey) ? rawLabel : readinessKey;

  const title = String(owner.title ?? "Steel Structural Design Summary");
  const overview = String(
    owner.plain_english_overview ??
      owner.plainEnglishOverview ??
      "Deterministic structural sizing and code verification summary.",
  );
  const dimensionsSummary = String(
    owner.dimensions_summary ?? owner.dimensionsSummary ?? "—",
  );
  const steelTonnageT = Number(owner.steel_tonnage_t ?? owner.steelTonnageT ?? 0);
  const foundationSummary = String(
    owner.foundation_summary ?? owner.foundationSummary ?? "RCC pedestals & footings",
  );
  const safetyPlain = String(
    owner.safety_status_plain ??
      owner.safetyStatusPlain ??
      "Deterministic IS 800 / IS 456 structural sizing and verification summary.",
  );
  const rawSignoff = String(
    owner.signoff_notice ??
      owner.peReviewNotice ??
      "Automated calculations require licensed PE/SE review and sign-off before construction.",
  );
  const signoffNotice = rawSignoff
    .replace(/^(COMPUTATIONALLY_VERIFIED|PROFESSIONALLY_APPROVED|PRELIMINARY|DETAILED|CONCEPTUAL)\s*[—–-]\s*/i, "")
    .trim();
  const assumedInputsRaw = owner.assumed_inputs ?? owner.assumedInputs;
  const assumedInputs = Array.isArray(assumedInputsRaw)
    ? assumedInputsRaw.map((x) => String(x))
    : [];

  const projectId = (raw.project_id ?? raw.projectId ?? null) as number | null;
  const revisionId = (raw.revision_id ?? raw.revisionId ?? null) as number | null;
  const studioKey = String(raw.studio_id ?? raw.discipline ?? "steel").toLowerCase();
  const isSteelOrStructural =
    studioKey === "steel" ||
    studioKey === "structural" ||
    Boolean(eng.dstv_nc1_ready);

  const studioBadgeLabel =
    studioKey === "architecture"
      ? "Architecture Studio · Owner Summary (Plain English)"
      : studioKey === "mepf"
        ? "MEPF Studio · Owner Summary (Plain English)"
        : studioKey === "civil"
          ? "Civil & Infra Studio · Owner Summary (Plain English)"
          : "Owner Summary (Plain English)";

  const tile1Label =
    studioKey === "architecture"
      ? "Building Footprint & Area"
      : studioKey === "mepf"
        ? "Cooling & Ventilation"
        : studioKey === "civil"
          ? "Alignment & Corridor"
          : "Building Dimensions";
  const tile1Value =
    studioKey === "mepf"
      ? String(owner.hvac_summary ?? dimensionsSummary)
      : studioKey === "civil"
        ? String(owner.corridor_summary ?? dimensionsSummary)
        : dimensionsSummary;

  const tile2Label =
    studioKey === "architecture"
      ? "Envelope & Daylight"
      : studioKey === "mepf"
        ? "Electrical & Fault Load"
        : studioKey === "civil"
          ? "Earthwork & Drainage"
          : "Estimated Steel Tonnage";
  const tile2Value =
    studioKey === "architecture"
      ? String(owner.envelope_summary ?? owner.daylight_summary ?? "Code-checked envelope & daylight")
      : studioKey === "mepf"
        ? String(owner.electrical_summary ?? "SLD & Arc-Flash checked")
        : studioKey === "civil"
          ? String(owner.earthwork_summary ?? "Cut/fill & stormwater checked")
          : `${formatNumber(steelTonnageT, 1)} t`;

  const tile3Label =
    studioKey === "architecture"
      ? "Egress & Spatial Program"
      : studioKey === "mepf"
        ? "Piping & Fire Safety"
        : studioKey === "civil"
          ? "Geotech & Slope Stability"
          : "Foundation Summary";
  const tile3Value =
    studioKey === "architecture"
      ? String(owner.egress_summary ?? foundationSummary)
      : studioKey === "mepf"
        ? String(owner.plumbing_fire_summary ?? foundationSummary)
        : studioKey === "civil"
          ? String(owner.geotech_summary ?? foundationSummary)
          : foundationSummary;

  const maxUr = Number(eng.max_utilization_ratio ?? eng.maxUr ?? 0);
  const eqResidual = Number(eng.global_equilibrium_residual_kn ?? eng.globalEquilibriumResidualKn ?? 0);
  const indPassed = Boolean(eng.independent_verifier_passed ?? eng.independentVerifierPassed ?? true);
  const designCode = String(eng.design_code ?? eng.designCode ?? "IS 800:2007");
  const ifcSchema = String(eng.ifc_schema ?? eng.ifcSchema ?? "IFC4X3");
  const catalogEdition = String(eng.catalog_edition ?? eng.catalogEdition ?? "SP6_1964");
  const ifcPset = String(eng.ifc4x3_pset ?? eng.ifc_pset_name ?? "Pset_StruvoIS800");

  const ifcAvailable = Boolean(eng.ifc_available ?? eng.ifcAvailable ?? (eng.ifcExportUrl || projectId));
  const ifcHref =
    (typeof eng.ifcExportUrl === "string" && eng.ifcExportUrl) ||
    (projectId ? getIfc4x3DownloadUrl(projectId, revisionId) : null);

  const dstvHref =
    (typeof eng.dstv_nc1_url === "string" && eng.dstv_nc1_url) ||
    (typeof eng.dstvExportUrl === "string" && eng.dstvExportUrl) ||
    (projectId ? getDstvNc1DownloadUrl(projectId, revisionId) : null);

  const explicitUnlocked =
    typeof eng.gate1Unlocked === "boolean"
      ? eng.gate1Unlocked
      : typeof eng.dstv_nc1_ready === "boolean"
        ? eng.dstv_nc1_ready
        : undefined;
  const gate1Locked = Boolean(
    eng.gate1_locked ||
      maxUr > 1.0 ||
      readinessKey === "PRELIMINARY" ||
      readinessKey === "CONCEPTUAL" ||
      explicitUnlocked === false,
  );
  const dstvLocked = gate1Locked || !dstvHref;
  const dstvLockMessage = String(
    eng.dstv_lock_reason ??
      eng.lockReason ??
      (gate1Locked
        ? "Gate 1 locked: CNC DSTV (.nc1) fabrication download is disabled until utilization <= 1.0 and readiness is verified."
        : "Save the 3D design revision first to unlock CNC shop files."),
  );

  const auditRows = (
    Array.isArray(eng.audit_entries)
      ? eng.audit_entries
      : Array.isArray(eng.auditEntries)
        ? eng.auditEntries
        : []
  ) as AnyRecord[];
  const bomRows = (
    Array.isArray(eng.piece_mark_bom)
      ? eng.piece_mark_bom
      : Array.isArray(eng.pieceMarkBom)
        ? eng.pieceMarkBom
        : []
  ) as AnyRecord[];
  const auditCount = Number(eng.audit_entries_count ?? auditRows.length);

  return (
    <section
      data-testid="dual-audience-steel-card"
      className="my-2 overflow-hidden rounded-xl border border-[#CBD5E1] bg-white shadow-sm dark:bg-[#25272B] dark:border-[#4A505A]"
    >
      {/* 1. Owner Plain-English Summary */}
      <div className="border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#0F766E] dark:text-white">
              <Sparkles className="h-3.5 w-3.5" />
              <span>{studioBadgeLabel}</span>
            </div>
            <h3 className="mt-0.5 text-[14px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
              {title}
            </h3>
          </div>
          <span
            data-testid="readiness-badge"
            className={`inline-flex items-center text-[11px] font-semibold ${badgeStyle}`}
          >
            {badgeText}
          </span>
        </div>
        <p className="mt-1.5 text-[12px] leading-relaxed text-[#334155] dark:text-[#D1D5DB]">
          {overview}
        </p>
      </div>

      {/* Owner Metrics Grid */}
      <div className="grid grid-cols-1 gap-2.5 p-3.5 sm:grid-cols-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
            {tile1Label}
          </div>
          <div className="mt-0.5 text-[12px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
            {tile1Value}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
            {tile2Label}
          </div>
          <div className="mt-0.5 text-[14px] font-bold text-[#0F172A] dark:text-[#F1F2F4]">
            {tile2Value}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-[#64748B] dark:text-[#B8C0CC]">
            {tile3Label}
          </div>
          <div className="mt-0.5 text-[11.5px] font-medium text-[#1E293B] dark:text-[#F1F2F4]">
            {tile3Value}
          </div>
        </div>
      </div>

      {/* Safety Status */}
      <div className="mx-3.5 mb-2.5 flex items-start gap-2 rounded-lg border border-[#CCFBF1] bg-[#F0FDFA] px-3 py-2 text-[11.5px] text-[#115E59] dark:border-white/40 dark:bg-white/12 dark:text-white">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#0F766E] dark:text-white" />
        <span>{safetyPlain}</span>
      </div>

      {/* Bespoke Zone Decomposition & Specialist Review Badges */}
      <BespokeZoneDecompositionCard
        zones={
          (Array.isArray(raw.zone_decomposition)
            ? raw.zone_decomposition
            : Array.isArray(raw.zoneDecomposition)
              ? raw.zoneDecomposition
              : Array.isArray(owner.zone_decomposition)
                ? owner.zone_decomposition
                : []) as BespokeZoneDecomposition[]
        }
        specialistBadges={extractSpecialistReviewEntries(
          Array.isArray(raw.specialist_review_badges)
            ? raw.specialist_review_badges
            : Array.isArray(raw.specialistReviewBadges)
              ? raw.specialistReviewBadges
              : owner.specialist_review_badges,
          Array.isArray(eng.code_coverage_summary)
            ? eng.code_coverage_summary
            : eng.code_coverage,
          Array.isArray(raw.zone_decomposition)
            ? raw.zone_decomposition
            : Array.isArray(raw.zoneDecomposition)
              ? raw.zoneDecomposition
              : owner.zone_decomposition,
        )}
      />

      {/* Assumed Inputs Warning */}
      {assumedInputs.length > 0 && (
        <div
          data-testid="assumed-inputs-warning"
          className="mx-3.5 mb-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FDE68A]"
        >
          <div className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-[#F5B94A]" />
            <span>Assumed Field Inputs (Verify Before Construction)</span>
          </div>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
            {assumedInputs.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {/* PE/SE Sign-Off Notice */}
      <div className="mx-3.5 mb-3 flex items-start gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11px] text-[#475569] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#64748B] dark:text-[#B8C0CC]" />
        <span>{signoffNotice}</span>
      </div>

      {/* 2. Collapsible Licensed Engineer Deliverables */}
      <div className="border-t border-[#E2E8F0] dark:border-[#383C44]">
        <button
          type="button"
          onClick={() => setEngineerOpen((v) => !v)}
          aria-expanded={engineerOpen}
          className="flex w-full cursor-pointer items-center justify-between bg-[#F1F5F9] px-4 py-2.5 text-left text-[12px] font-semibold text-[#0F172A] hover:bg-[#E2E8F0]/70 dark:bg-[#1E2024] dark:text-[#F1F2F4]"
        >
          <span className="flex items-center gap-2">
            <Sliders className="h-3.5 w-3.5 text-[#0F766E] dark:text-white" />
            <span>Licensed Engineer Deliverables ({designCode})</span>
          </span>
          <span className="flex items-center gap-2 text-[11px] font-medium text-[#475569] dark:text-[#B8C0CC]">
            <span>
              UR max {formatNumber(maxUr, 2)} · {auditCount} checks
            </span>
            {engineerOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          </span>
        </button>

        {engineerOpen && (
          <div className="space-y-3 p-3.5 text-[11.5px]">
            {/* Solver / Verification Metadata */}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                <div className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">Max Utilization</div>
                <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  {formatNumber(maxUr, 3)}
                </div>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                <div className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">Equilibrium Residual</div>
                <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  {formatNumber(eqResidual, 4)} kN
                </div>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                <div className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">Independent Verifier</div>
                <div className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  {indPassed ? "PASSED" : "REVIEW REQUIRED"}
                </div>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
                <div className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">IFC / Catalog</div>
                <div className="truncate font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  {ifcSchema} ({catalogEdition})
                </div>
              </div>
            </div>

            {/* Calculation Audit Dossier Table */}
            {auditRows.length > 0 && (
              <div>
                <div className="mb-1 text-[11px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  Deterministic Calculation Audit Dossier
                </div>
                <div className="max-h-52 overflow-auto rounded-lg border border-[#E2E8F0] dark:border-[#383C44]">
                  <table className="w-full min-w-[460px] border-collapse text-left text-[11px]">
                    <thead className="bg-[#F8FAFC] text-[#475569] dark:bg-[#18191C] dark:text-[#B8C0CC]">
                      <tr>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Check</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Clause</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">Demand</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">Capacity</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">UR</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {auditRows.map((row, idx) => (
                        <tr key={String(row.check_id ?? idx)} className="border-b border-[#F1F5F9] last:border-b-0 dark:border-[#32363E]">
                          <td className="px-2 py-1 text-[#0F172A] min-w-[120px] dark:text-[#F1F2F4]">{String(row.title ?? "")}</td>
                          <td className="px-2 py-1 text-[#475569] min-w-[96px] dark:text-[#B8C0CC]">{String(row.code_clause ?? "")}</td>
                          <td className="px-2 py-1 text-right text-[#334155] whitespace-nowrap tabular-nums dark:text-[#D1D5DB]">
                            {formatNumber(row.demand ?? row.demand_value, 2)} {String(row.si_units ?? "")}
                          </td>
                          <td className="px-2 py-1 text-right text-[#334155] whitespace-nowrap tabular-nums dark:text-[#D1D5DB]">
                            {formatNumber(row.capacity ?? row.capacity_value, 2)} {String(row.si_units ?? "")}
                          </td>
                          <td className="px-2 py-1 text-right font-semibold text-[#0F172A] whitespace-nowrap tabular-nums dark:text-[#F1F2F4]">
                            {formatNumber(row.utilization_ratio, 3)}
                          </td>
                          <td className="px-2 py-1 font-medium text-[#0F766E] whitespace-nowrap dark:text-white">{String(row.status ?? "")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Piece-Mark BOM Table */}
            {bomRows.length > 0 && (
              <div>
                <div className="mb-1 text-[11px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                  Fabrication Piece-Mark BOM
                </div>
                <div className="max-h-48 overflow-auto rounded-lg border border-[#E2E8F0] dark:border-[#383C44]">
                  <table className="w-full min-w-[440px] border-collapse text-left text-[11px]">
                    <thead className="bg-[#F8FAFC] text-[#475569] dark:bg-[#18191C] dark:text-[#B8C0CC]">
                      <tr>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Mark</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Section</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold whitespace-nowrap dark:border-[#383C44]">Grade</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">Qty</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">Length (m)</th>
                        <th className="border-b border-[#E2E8F0] px-2 py-1.5 font-semibold text-right whitespace-nowrap dark:border-[#383C44]">Mass (kg)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {bomRows.map((row, idx) => (
                        <tr key={`${String(row.piece_mark ?? idx)}-${idx}`} className="border-b border-[#F1F5F9] last:border-b-0 dark:border-[#32363E]">
                          <td className="px-2 py-1 font-medium text-[#0F172A] whitespace-nowrap dark:text-[#F1F2F4]">{String(row.piece_mark ?? "")}</td>
                          <td className="px-2 py-1 text-[#334155] min-w-[130px] dark:text-[#D1D5DB]">{String(row.section ?? "")}</td>
                          <td className="px-2 py-1 text-[#475569] whitespace-nowrap dark:text-[#B8C0CC]">{String(row.steel_grade ?? row.grade ?? "")}</td>
                          <td className="px-2 py-1 text-right text-[#334155] whitespace-nowrap tabular-nums dark:text-[#D1D5DB]">{String(row.quantity ?? 0)}</td>
                          <td className="px-2 py-1 text-right text-[#334155] whitespace-nowrap tabular-nums dark:text-[#D1D5DB]">{formatNumber(row.total_length_m, 2)}</td>
                          <td className="px-2 py-1 text-right font-medium text-[#0F172A] whitespace-nowrap tabular-nums dark:text-[#F1F2F4]">
                            {formatNumber(row.net_mass_kg ?? row.total_mass_kg, 1)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Deliverable Export Actions */}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {ifcHref && ifcAvailable && (
                <button
                  type="button"
                  onClick={() => {
                    setDownloadErr(null);
                    void triggerAuthenticatedDownload(
                      ifcHref,
                      `struvocivil-project-${projectId ?? "draft"}.ifc`,
                    ).catch((err) => {
                      setDownloadErr(err instanceof Error ? err.message : "IFC download failed.");
                    });
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#4A505A] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
                >
                  <Download className="h-3.5 w-3.5 text-[#0F766E] dark:text-white" />
                  <span>Download IFC 4x3 ({ifcPset})</span>
                </button>
              )}

              {studioKey === "civil" && projectId && (
                <button
                  type="button"
                  onClick={() => {
                    setDownloadErr(null);
                    void triggerAuthenticatedDownload(
                      getCivilLandXmlUrl(projectId),
                      `struvocivil-project-${projectId}-alignment.xml`,
                    ).catch((err) => {
                      setDownloadErr(err instanceof Error ? err.message : "LandXML download failed.");
                    });
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#4A505A] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
                >
                  <Download className="h-3.5 w-3.5 text-[#047857]" />
                  <span>Download LandXML 1.2</span>
                </button>
              )}

              {isSteelOrStructural && (dstvLocked ? (
                <button
                  type="button"
                  disabled
                  title={dstvLockMessage}
                  data-testid="dstv-nc1-locked-button"
                  className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-[11px] font-medium text-red-700 opacity-85 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]"
                >
                  <ShieldAlert className="h-3.5 w-3.5" />
                  <span>Download DSTV .nc1 (Locked: Gate 1)</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    if (!dstvHref) return;
                    setDownloadErr(null);
                    void triggerAuthenticatedDownload(
                      dstvHref,
                      `struvocivil-project-${projectId ?? "draft"}.nc1`,
                    ).catch((err) => {
                      setDownloadErr(err instanceof Error ? err.message : "DSTV .nc1 download failed.");
                    });
                  }}
                  data-testid="dstv-nc1-download-link"
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#0F766E] bg-[#0F766E] px-3 py-1.5 text-[11px] font-medium text-white hover:bg-[#0D9488] dark:border-white dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Download DSTV .nc1</span>
                </button>
              ))}

              {onExportDossier && (
                <button
                  type="button"
                  onClick={onExportDossier}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-[11px] font-medium text-[#334155] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#4A505A] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span>Export Calculation Dossier</span>
                </button>
              )}
            </div>

            {downloadErr && (
              <p className="text-[11px] text-red-700 dark:text-[#FCA5A5]" role="alert">
                {downloadErr}
              </p>
            )}

            {isSteelOrStructural && dstvLocked && (
              <p data-testid="dstv-lock-reason" className="text-[11px] text-red-700 dark:text-[#FCA5A5]">
                {dstvLockMessage}
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

export const DualAudienceReportCard = DualAudienceEngineeringCard;
export const DualAudienceSteelCard = DualAudienceEngineeringCard;
