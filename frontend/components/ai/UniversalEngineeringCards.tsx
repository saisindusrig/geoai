"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  ClipboardList,
  Compass,
  Flame,
  Layers,
  Loader2,
  Play,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Wrench,
  XCircle,
} from "lucide-react";
import { useProjectStore } from "@/stores/projectStore";
import {
  openUniversalCatalogItem,
  type EngineeringPlanArtifact,
  type StepPlanItem,
  type UniversalVerificationReport,
} from "@/lib/site-assistant";

function formatNumber(val: unknown, digits = 2, fallback = "—"): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return fallback;
  return val.toFixed(digits);
}

function dcrToneClass(dcr?: number): string {
  if (typeof dcr !== "number" || !Number.isFinite(dcr)) {
    return "border-border bg-muted text-foreground";
  }
  if (dcr <= 0.7) {
    return "border-emerald-500/30 bg-emerald-500/10 text-emerald-800";
  }
  if (dcr <= 0.95) {
    return "border-amber-500/35 bg-amber-500/10 text-amber-800";
  }
  return "border-red-500/35 bg-red-500/10 text-red-800";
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
  if (!steps.length) return null;
  const doneCount = steps.filter((s) => s.status === "done").length;
  return (
    <section
      aria-label="Antigravity engineering step checklist"
      className="my-2 rounded-xl border border-primary/25 bg-primary/[0.03] p-2.5 text-xs"
    >
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-foreground">
          <Compass className={`size-3.5 text-primary ${active ? "animate-spin" : ""}`} aria-hidden="true" />
          <span>Engineering Workflow</span>
        </div>
        <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground tabular-nums">
          <span>
            {doneCount}/{steps.length} done
          </span>
          {typeof round === "number" && typeof maxRounds === "number" && (
            <span className="rounded bg-muted px-1.5 py-0.5 font-mono">
              Round {round}/{maxRounds}
            </span>
          )}
        </div>
      </div>
      <ol className="space-y-1">
        {steps.map((step, idx) => (
          <li
            key={step.id || `${idx}:${step.title}`}
            className="flex items-start gap-1.5 text-[11px] leading-snug"
            data-step-status={step.status}
          >
            <span className="mt-0.5 shrink-0" aria-hidden="true">
              {step.status === "done" ? (
                <CheckCircle2 className="size-3.5 text-emerald-600" />
              ) : step.status === "in_progress" ? (
                <Loader2 className="size-3.5 animate-spin text-primary" />
              ) : step.status === "failed" ? (
                <XCircle className="size-3.5 text-red-600" />
              ) : (
                <Circle className="size-3.5 text-muted-foreground/60" />
              )}
            </span>
            <div className="min-w-0">
              <span
                className={
                  step.status === "done"
                    ? "text-foreground"
                    : step.status === "in_progress"
                      ? "font-semibold text-primary"
                      : step.status === "failed"
                        ? "font-semibold text-red-700"
                        : "text-muted-foreground"
                }
              >
                {step.title}
              </span>
              {step.detail && (
                <p className="text-[10px] text-muted-foreground">{step.detail}</p>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function EngineeringPlanCard({
  plan,
  busy = false,
  onApprove,
  onRefine,
}: {
  plan: EngineeringPlanArtifact;
  busy?: boolean;
  onApprove?: (approvePrompt: string) => void;
  onRefine?: (refinePrompt: string) => void;
}) {
  const refineChips = [
    { label: "Switch to pile caps", prompt: `Refine '${plan.title}' to use bored pile caps (geo.foundation.pile_cap) and re-draft the Engineering Plan.` },
    { label: "Higher seismic / wind", prompt: `Refine '${plan.title}' for Seismic Zone IV and 47 m/s cyclonic wind load and re-draft the Engineering Plan.` },
    { label: "Add RCC rebar & BBS", prompt: `Ensure '${plan.title}' includes explicit det.rebar.* RCC cages, 135-deg seismic stirrups, and BBS release checks.` },
  ];
  return (
    <section
      aria-label="Engineering Plan Artifact"
      className="mt-2 space-y-2.5 rounded-xl border border-primary/30 bg-background p-3 text-xs shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-primary">
            <ClipboardList className="size-3.5" aria-hidden="true" />
            <span>Engineering Plan Artifact</span>
          </div>
          <h4 className="mt-0.5 text-sm font-semibold text-foreground">{plan.title}</h4>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {plan.structuralSystem && (
            <span className="rounded-md border border-primary/25 bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
              {plan.structuralSystem}
            </span>
          )}
          {plan.designCode && (
            <span className="rounded-md border border-border bg-muted px-1.5 py-0.5 text-[10px] font-mono text-foreground">
              {plan.designCode}
            </span>
          )}
        </div>
      </div>

      {plan.projectBrief && (
        <p className="text-[11px] leading-relaxed text-foreground-secondary">{plan.projectBrief}</p>
      )}

      {Array.isArray(plan.morphologyDecomposition) && plan.morphologyDecomposition.length > 0 && (
        <div>
          <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            Morphology &amp; Structural Decomposition
          </p>
          <ul className="space-y-0.5 pl-4 text-[11px] list-disc text-foreground">
            {plan.morphologyDecomposition.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {Array.isArray(plan.loadPath) && plan.loadPath.length > 0 && (
        <div>
          <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            Primary Load Path
          </p>
          <div className="flex flex-wrap items-center gap-1 text-[11px]">
            {plan.loadPath.map((node, idx) => (
              <span key={idx} className="inline-flex items-center gap-1">
                <span className="rounded border border-border bg-muted/60 px-1.5 py-0.5 font-medium text-foreground">
                  {node}
                </span>
                {idx < plan.loadPath.length - 1 && (
                  <span aria-hidden="true" className="text-muted-foreground">→</span>
                )}
              </span>
            ))}
          </div>
        </div>
      )}

      {Array.isArray(plan.universalComponents) && plan.universalComponents.length > 0 && (
        <div>
          <div className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            <Layers className="size-3" aria-hidden="true" />
            <span>Universal Component Library Bill ({plan.universalComponents.length})</span>
          </div>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full border-collapse text-left text-[11px]">
              <thead className="bg-muted/60 text-[10px] text-muted-foreground">
                <tr>
                  <th className="px-2 py-1 font-semibold">Role</th>
                  <th className="px-2 py-1 font-semibold">Catalog ID</th>
                  <th className="px-2 py-1 font-semibold">Rationale</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {plan.universalComponents.map((comp, idx) => (
                  <tr key={idx}>
                    <td className="px-2 py-1 font-medium text-foreground">{comp.role}</td>
                    <td className="px-2 py-1 font-mono text-[10px] text-primary">
                      <button
                        type="button"
                        onClick={() =>
                          openUniversalCatalogItem(comp.catalog_id, comp.variant_id ?? undefined)
                        }
                        title={`Inspect ${comp.catalog_id} in Universal Component Library`}
                        className="inline-flex items-center gap-1 rounded px-1 py-0.5 text-left underline decoration-dotted underline-offset-2 transition hover:bg-primary/10"
                      >
                        <span>
                          {comp.catalog_id}
                          {comp.variant_id ? ` · ${comp.variant_id}` : ""}
                        </span>
                      </button>
                    </td>
                    <td className="px-2 py-1 text-muted-foreground">{comp.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {Array.isArray(plan.loadCases) && plan.loadCases.length > 0 && (
        <div className="flex flex-wrap items-center gap-1">
          <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground mr-1">
            Load Cases:
          </span>
          {plan.loadCases.map((lc, idx) => (
            <span
              key={idx}
              className="rounded border border-border bg-muted/40 px-1.5 py-0.5 font-mono text-[10px] text-foreground"
            >
              {lc}
            </span>
          ))}
        </div>
      )}

      {Array.isArray(plan.assumptionsAndUnknowns) && plan.assumptionsAndUnknowns.length > 0 && (
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 p-2 text-[11px] text-amber-950">
          <div className="mb-1 flex items-center gap-1 font-semibold text-amber-900">
            <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
            <span>Explicit Assumptions &amp; Unverified Inputs</span>
          </div>
          <ul className="space-y-0.5 pl-4 list-disc">
            {plan.assumptionsAndUnknowns.map((a, idx) => (
              <li key={idx}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {Array.isArray(plan.verificationCriteria) && plan.verificationCriteria.length > 0 && (
        <div>
          <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            Mathematical Verification Gates
          </p>
          <ul className="space-y-0.5 pl-4 text-[11px] list-disc text-muted-foreground">
            {plan.verificationCriteria.map((vc, idx) => (
              <li key={idx}>{vc}</li>
            ))}
          </ul>
        </div>
      )}

      {onApprove && plan.approvePrompt && (
        <div className="space-y-2 border-t border-border pt-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[10px] text-muted-foreground">
              Zero DB changes yet. Approve to run 3D FEA &amp; build verified model.
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={() => onApprove(plan.approvePrompt)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-[11px] font-semibold text-primary-foreground shadow-sm transition hover:bg-primary/90 disabled:opacity-50"
            >
              <Play className="size-3" aria-hidden="true" />
              <span>Approve Plan &amp; Build 3D</span>
            </button>
          </div>
          {onRefine && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[10px] text-muted-foreground mr-0.5">Refine:</span>
              {refineChips.map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  disabled={busy}
                  onClick={() => onRefine(chip.prompt)}
                  className="rounded-full border border-border bg-muted/50 px-2 py-0.5 text-[10px] font-medium text-foreground transition hover:border-primary/40 hover:bg-primary/10 hover:text-primary disabled:opacity-50"
                >
                  {chip.label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <p className="border-t border-border/70 pt-1.5 text-[10px] italic text-muted-foreground">
        {plan.disclaimer ||
          "Preliminary automated engineering calculation for concept coordination only — requires review and stamp by a licensed Structural Engineer before construction."}
      </p>
    </section>
  );
}

export function VerificationSummaryCard({
  report,
  compact = false,
  onFollowUp,
  onExportDossier,
}: {
  report: UniversalVerificationReport;
  compact?: boolean;
  onFollowUp?: (prompt: string) => void;
  onExportDossier?: () => void;
}) {
  const utilizationHeatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const setUtilizationHeatmapEnabled = useProjectStore((s) => s.setUtilizationHeatmapEnabled);
  const summary = report.summary || {};
  const eq = report.equilibriumProof || {};
  const stab = report.stability || {};
  const eqVerified = eq.verified ?? summary.equilibrium_verified ?? false;
  const maxDcr = summary.max_member_dcr;
  const maxDefl = summary.max_deflection_mm;
  const driftRatio = stab.drift_ratio ?? summary.drift_ratio;
  const driftDenom =
    typeof driftRatio === "number" && driftRatio > 1e-6
      ? `H/${Math.round(1 / driftRatio)}`
      : "—";
  const maxBearing = summary.max_bearing_kpa;
  const sbc = report.soilBearingKpa ?? summary.soil_bearing_kpa;
  const sbcSource = report.soilBearingSource ?? summary.soil_bearing_source;
  const componentCount =
    report.universalComponentCount ??
    summary.universal_component_count ??
    summary.component_count;
  const diffRows = report.autoSizingDiff || [];
  const passed = Boolean(report.passed ?? summary.passed);

  return (
    <section
      aria-label="Mathematical Verification & Auto-Sizing Summary"
      className="mt-2 space-y-2.5 rounded-xl border border-border bg-background p-3 text-xs shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            {passed ? (
              <ShieldCheck className="size-4 text-emerald-600 shrink-0" aria-hidden="true" />
            ) : (
              <ShieldAlert className="size-4 text-red-600 shrink-0" aria-hidden="true" />
            )}
            <strong className="truncate text-foreground">
              {report.title || "3D FEA Verification & Auto-Sizing"}
            </strong>
          </div>
          {(report.structuralSystem || report.designCode) && (
            <p className="mt-0.5 text-[10px] text-muted-foreground">
              {[report.structuralSystem, report.designCode].filter(Boolean).join(" · ")}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <span
            className={`rounded-md border px-1.5 py-0.5 text-[10px] font-bold ${
              eqVerified
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800"
                : "border-red-500/35 bg-red-500/10 text-red-800"
            }`}
          >
            Equilibrium: {eqVerified ? "VERIFIED" : "CHECK"}
          </span>
          <span
            className={`rounded-md border px-1.5 py-0.5 text-[10px] font-bold ${
              passed
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800"
                : "border-amber-500/35 bg-amber-500/10 text-amber-900"
            }`}
          >
            {passed ? "FEA PASSED" : report.status || "NEEDS REVIEW"}
          </span>
          {!compact && (
            <button
              type="button"
              aria-pressed={utilizationHeatmapEnabled}
              onClick={() => setUtilizationHeatmapEnabled(!utilizationHeatmapEnabled)}
              title="Toggle display-only structural utilization DCR heatmap on 3D viewport (never dirties saved model)"
              className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold transition ${
                utilizationHeatmapEnabled
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-muted/60 text-foreground hover:border-primary/40 hover:text-primary"
              }`}
            >
              <Flame className="size-3" aria-hidden="true" />
              <span>FEA DCR Heatmap</span>
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 tabular-nums">
        <div className={`rounded-lg border p-2 ${dcrToneClass(maxDcr)}`}>
          <div className="text-[10px] opacity-80">Max Member DCR</div>
          <div className="text-sm font-bold">{formatNumber(maxDcr, 3)}</div>
        </div>
        <div className="rounded-lg border border-border bg-muted/30 p-2">
          <div className="text-[10px] text-muted-foreground">Max Deflection</div>
          <div className="text-sm font-bold text-foreground">
            {formatNumber(maxDefl, 2)} mm
          </div>
        </div>
        <div className="rounded-lg border border-border bg-muted/30 p-2">
          <div className="text-[10px] text-muted-foreground">Lateral Drift</div>
          <div className="text-sm font-bold text-foreground">{driftDenom}</div>
        </div>
        <div className="rounded-lg border border-border bg-muted/30 p-2">
          <div className="text-[10px] text-muted-foreground">Footing vs SBC</div>
          <div className="text-xs font-bold text-foreground">
            {formatNumber(maxBearing, 1)} / {formatNumber(sbc, 0)} kPa
          </div>
          {sbcSource === "ASSUMED_GEOTECH_DEFAULT" && (
            <div className="mt-0.5 font-mono text-[9px] text-amber-800">
              ASSUMED_GEOTECH_DEFAULT
            </div>
          )}
        </div>
        <div className="rounded-lg border border-border bg-muted/30 p-2">
          <div className="text-[10px] text-muted-foreground">Global Equilibrium</div>
          <div className="text-xs font-bold text-foreground">
            ΔF {formatNumber(eq.max_force_residual_kn ?? summary.max_force_residual_kn, 4)} kN
          </div>
          <div className="text-[10px] text-muted-foreground">
            FS_ot {formatNumber(stab.overturning_fs ?? summary.overturning_fs, 2)}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-muted/30 p-2">
          <div className="text-[10px] text-muted-foreground">Universal Components</div>
          <div className="text-sm font-bold text-foreground">
            {typeof componentCount === "number" ? componentCount : "—"}
          </div>
          {typeof summary.iterations_run === "number" && (
            <div className="text-[10px] text-muted-foreground">
              {summary.iterations_run} solver pass{summary.iterations_run === 1 ? "" : "es"}
            </div>
          )}
        </div>
      </div>

      {diffRows.length > 0 && (
        <div>
          <div className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            <SlidersHorizontal className="size-3" aria-hidden="true" />
            <span>Autonomous Auto-Sizing Diff ({diffRows.length})</span>
          </div>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full border-collapse text-left text-[11px] tabular-nums">
              <thead className="bg-muted/60 text-[10px] text-muted-foreground">
                <tr>
                  <th className="px-2 py-1 font-semibold">Iter</th>
                  <th className="px-2 py-1 font-semibold">Element</th>
                  <th className="px-2 py-1 font-semibold">Upgrade</th>
                  <th className="px-2 py-1 font-semibold">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {diffRows.map((row, idx) => {
                  const target = row.target || row.member_id || row.node_id || row.field || "Member";
                  const beforeVal = row.before ?? row.from;
                  const afterVal = row.after ?? row.to;
                  const changeText =
                    beforeVal != null || afterVal != null
                      ? `${beforeVal ?? "—"} → ${afterVal ?? "—"}`
                      : row.description || "Upgraded";
                  return (
                    <tr key={idx}>
                      <td className="px-2 py-1 font-mono text-[10px]">#{row.iteration}</td>
                      <td className="px-2 py-1 font-medium text-foreground">
                        {row.member_id || row.target ? (
                          <button
                            type="button"
                            onClick={() =>
                              window.dispatchEvent(
                                new CustomEvent("geoai:locate-component", {
                                  detail: row.member_id || row.target,
                                }),
                              )
                            }
                            title={`Focus camera on ${target} in 3D viewport`}
                            className="underline decoration-dotted underline-offset-2 hover:text-primary"
                          >
                            {target}
                          </button>
                        ) : (
                          target
                        )}
                      </td>
                      <td className="px-2 py-1 font-mono text-[10px] text-primary">{changeText}</td>
                      <td className="px-2 py-1 text-muted-foreground">{row.reason || "Code DCR / stability"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!compact && report.rebarSummary && (report.rebarSummary.cage_count ?? 0) > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-muted/30 px-2 py-1.5 text-[11px]">
          <Wrench className="size-3.5 text-primary shrink-0" aria-hidden="true" />
          <span className="font-semibold text-foreground">Rebar &amp; BBS:</span>
          <span>{report.rebarSummary.cage_count} cages</span>
          <span>·</span>
          <span>{report.rebarSummary.unique_bar_marks ?? 0} bar marks</span>
          <span>·</span>
          <span>{formatNumber(report.rebarSummary.total_weight_kg, 1)} kg</span>
          {report.rebarSummary.release_status && (
            <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] text-primary">
              {report.rebarSummary.release_status}
            </span>
          )}
        </div>
      )}

      {!compact && Array.isArray(report.warnings) && report.warnings.length > 0 && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-[11px] text-amber-950">
          <div className="mb-0.5 flex items-center gap-1 font-semibold text-amber-900">
            <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
            <span>Engineering Notices</span>
          </div>
          <ul className="space-y-0.5 pl-4 list-disc">
            {report.warnings.slice(0, 6).map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {!compact && (onFollowUp || onExportDossier) && (
        <div className="flex flex-wrap items-center gap-1 pt-0.5">
          {onFollowUp && (
            <>
              <button
                type="button"
                onClick={() => onFollowUp("Audit RCC rebar clearances, seismic hooks, and BBS readiness for this verified structure.")}
                className="rounded-full border border-border bg-muted/50 px-2 py-0.5 text-[10px] font-medium text-foreground transition hover:border-primary/40 hover:bg-primary/10 hover:text-primary"
              >
                Inspect rebar &amp; BBS
              </button>
              <button
                type="button"
                onClick={() => onFollowUp("Compare foundation and structural system cost/carbon tradeoffs for this site.")}
                className="rounded-full border border-border bg-muted/50 px-2 py-0.5 text-[10px] font-medium text-foreground transition hover:border-primary/40 hover:bg-primary/10 hover:text-primary"
              >
                Compare tradeoffs
              </button>
            </>
          )}
          {onExportDossier && (
            <button
              type="button"
              onClick={onExportDossier}
              className="rounded-full border border-border bg-muted/50 px-2 py-0.5 text-[10px] font-medium text-foreground transition hover:border-primary/40 hover:bg-primary/10 hover:text-primary"
            >
              Export dossier
            </button>
          )}
        </div>
      )}

      <p className="border-t border-border/70 pt-1.5 text-[10px] italic text-muted-foreground">
        {report.disclaimer ||
          "Preliminary automated engineering calculation — requires independent verification and sign-off by a licensed Structural Engineer."}
      </p>
    </section>
  );
}
