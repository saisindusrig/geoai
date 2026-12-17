import type {
  AssistantTask,
  AutoSizingDiffItem,
  EngineeringPlanArtifact,
  UniversalVerificationReport,
} from "./site-assistant";

function formatMaybe(val: unknown, digits = 2): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(digits);
}

function toFiniteNumber(val: unknown): number | null {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string" && val.trim() !== "") {
    const parsed = Number(val);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

/**
 * Resolve a readable auto-sizing change string from `before`/`after`, `from`/`to`,
 * or backend `change` (e.g. `"SHS-150X150X6 -> ISMB-300"`). Never emits `"— -> —"`.
 */
export function formatAutoSizingChange(row: AutoSizingDiffItem, arrow = "->"): string {
  const before = row.before ?? row.from;
  const after = row.after ?? row.to;
  const beforeStr =
    before !== null && before !== undefined && String(before).trim() !== "" ? String(before).trim() : "";
  const afterStr =
    after !== null && after !== undefined && String(after).trim() !== "" ? String(after).trim() : "";
  if (beforeStr && afterStr) {
    return `${beforeStr} ${arrow} ${afterStr}`;
  }
  if (typeof row.change === "string" && row.change.trim() !== "") {
    return row.change.trim().replace(/\s*(?:->|→)\s*/g, ` ${arrow} `);
  }
  if (beforeStr) return beforeStr;
  if (afterStr) return afterStr;
  if (typeof row.description === "string" && row.description.trim() !== "") {
    return row.description.trim();
  }
  return "Section updated";
}

/**
 * Resolve real governing footing bearing pressure (kPa) from `summary.max_bearing_kpa`
 * or `foundationChecks` (`bearing_pressure_kpa`, `q_max_kpa`, `max_bearing_kpa`, or load/area).
 */
export function resolveMaxBearingKpa(report: UniversalVerificationReport): number | null {
  const summaryVal = toFiniteNumber(report.summary?.max_bearing_kpa);
  if (summaryVal !== null && summaryVal > 0) return summaryVal;

  const checks = Array.isArray(report.foundationChecks) ? report.foundationChecks : [];
  let maxFromChecks: number | null = null;
  for (const raw of checks) {
    if (!raw || typeof raw !== "object") continue;
    const fc = raw as Record<string, unknown>;
    let candidate =
      toFiniteNumber(fc.bearing_pressure_kpa) ??
      toFiniteNumber(fc.q_max_kpa) ??
      toFiniteNumber(fc.max_bearing_kpa) ??
      toFiniteNumber(fc.bearing_kpa) ??
      toFiniteNumber(fc.actual_bearing_kpa);
    if (candidate === null) {
      const loadKn =
        toFiniteNumber(fc.service_compression_kn) ??
        toFiniteNumber(fc.axial_load_kn) ??
        toFiniteNumber(fc.vertical_load_kn);
      const widthM =
        toFiniteNumber(fc.cap_width_m) ?? toFiniteNumber(fc.width_m) ?? toFiniteNumber(fc.footing_width_m);
      const lengthM =
        toFiniteNumber(fc.cap_length_m) ??
        toFiniteNumber(fc.length_m) ??
        toFiniteNumber(fc.footing_length_m) ??
        widthM;
      if (loadKn !== null && widthM !== null && lengthM !== null && widthM > 0 && lengthM > 0) {
        candidate = Math.abs(loadKn) / (widthM * lengthM);
      }
    }
    if (candidate !== null && (maxFromChecks === null || candidate > maxFromChecks)) {
      maxFromChecks = candidate;
    }
  }
  if (maxFromChecks !== null && maxFromChecks > 0) return maxFromChecks;
  return summaryVal;
}

export function resolveSoilBearingKpa(report: UniversalVerificationReport): number | null {
  return toFiniteNumber(report.soilBearingKpa) ?? toFiniteNumber(report.summary?.soil_bearing_kpa);
}

export function buildEngineeringDossierMarkdown({
  projectId,
  threadTitle,
  tasks,
}: {
  projectId: number | null;
  threadTitle?: string;
  tasks: AssistantTask[];
}): string {
  const lines: string[] = [
    `# StruvoCivil Engineering Dossier${projectId ? ` — Project #${projectId}` : ""}`,
    threadTitle ? `**Thread:** ${threadTitle}` : "",
    `**Generated:** ${new Date().toISOString()}`,
    "",
    "> **Notice:** Preliminary automated engineering calculation for concept coordination only — requires independent verification and sign-off by a licensed Structural Engineer.",
    "",
  ].filter((l) => l !== "");

  for (const [idx, task] of tasks.entries()) {
    lines.push(`## Turn ${idx + 1} (${task.status} · ${task.model})`);
    lines.push(`**Engineer Prompt:** ${task.request.message}`);
    lines.push("");

    const plans: EngineeringPlanArtifact[] = [];
    const seenPlanKeys = new Set<string>();
    const addPlan = (cand: EngineeringPlanArtifact | null | undefined) => {
      if (!cand || !cand.title) return;
      const key =
        (cand.planId || "").trim() ||
        `${cand.title}::${cand.structuralSystem || ""}::${cand.designCode || ""}`;
      if (seenPlanKeys.has(key)) return;
      seenPlanKeys.add(key);
      plans.push(cand);
    };
    const reports: UniversalVerificationReport[] = [];
    const seenReportKeys = new Set<string>();
    const addReport = (cand: UniversalVerificationReport | null | undefined) => {
      if (!cand) return;
      const key =
        (cand.verificationDigest || "").trim() ||
        `${cand.title || ""}::${cand.status || ""}::${cand.summary?.max_member_dcr ?? ""}::${cand.summary?.universal_component_count ?? ""}`;
      if (seenReportKeys.has(key)) return;
      seenReportKeys.add(key);
      reports.push(cand);
    };
    for (const ev of task.events || []) {
      const res = ev.result;
      if (ev.type === "engineering_plan" && ev.plan && !Array.isArray(ev.plan)) {
        addPlan(ev.plan);
      } else if (ev.type === "tool_result" && ev.ok && res?.kind === "engineering_plan") {
        addPlan(res as unknown as EngineeringPlanArtifact);
      }
      if (ev.type === "verification_report" && ev.report) {
        addReport(ev.report);
      } else if (ev.type === "tool_result" && ev.ok && res?.kind === "universal_blueprint_simulation") {
        addReport(res as unknown as UniversalVerificationReport);
      } else if (ev.type === "tool_result" && ev.ok && res?.verificationReport) {
        addReport(res.verificationReport);
      }
    }

    if (task.reply?.trim()) {
      lines.push("### Assistant Summary");
      lines.push(task.reply.trim());
      lines.push("");
    }

    for (const plan of plans) {
      lines.push(`### Engineering Plan Artifact: ${plan.title}`);
      lines.push(`- **Structural System:** ${plan.structuralSystem}`);
      lines.push(`- **Design Code:** ${plan.designCode}`);
      if (plan.projectBrief) {
        lines.push(`- **Brief:** ${plan.projectBrief}`);
      }
      if (plan.loadPath?.length) {
        lines.push(`- **Load Path:** ${plan.loadPath.join(" -> ")}`);
      }
      if (plan.morphologyDecomposition?.length) {
        lines.push("- **Morphology:**");
        for (const m of plan.morphologyDecomposition) lines.push(`  - ${m}`);
      }
      if (plan.universalComponents?.length) {
        lines.push("");
        lines.push("| Role | Catalog ID | Variant | Rationale |");
        lines.push("| :--- | :--- | :--- | :--- |");
        for (const c of plan.universalComponents) {
          lines.push(`| ${c.role} | \`${c.catalog_id}\` | ${c.variant_id || "default"} | ${c.rationale || ""} |`);
        }
        lines.push("");
      }
      if (plan.assumptionsAndUnknowns?.length) {
        lines.push("- **Assumptions & Unverified Inputs:**");
        for (const a of plan.assumptionsAndUnknowns) lines.push(`  - ${a}`);
      }
      lines.push("");
    }

    for (const rep of reports) {
      const s = rep.summary || {};
      const eq = rep.equilibriumProof || {};
      const stab = rep.stability || {};
      const maxBearing = resolveMaxBearingKpa(rep);
      const sbcKpa = resolveSoilBearingKpa(rep);
      lines.push(`### FEA Verification Report: ${rep.title || "Universal Structure"}`);
      lines.push(`- **Status:** ${rep.passed ? "PASSED" : rep.status || "NEEDS REVIEW"}`);
      lines.push(`- **Equilibrium:** ${eq.verified ?? s.equilibrium_verified ? "VERIFIED" : "CHECK"} (ΔF = ${formatMaybe(eq.max_force_residual_kn ?? s.max_force_residual_kn, 4)} kN)`);
      lines.push(`- **Max Member DCR:** ${formatMaybe(s.max_member_dcr, 3)} | **Max Deflection:** ${formatMaybe(s.max_deflection_mm, 2)} mm`);
      lines.push(`- **Footing Bearing vs SBC:** ${formatMaybe(maxBearing, 1)} / ${formatMaybe(sbcKpa, 0)} kPa (${rep.soilBearingSource ?? s.soil_bearing_source ?? "UNKNOWN"})`);
      lines.push(`- **Overturning FS:** ${formatMaybe(stab.overturning_fs ?? s.overturning_fs, 2)} | **Sliding FS:** ${formatMaybe(stab.sliding_fs ?? s.sliding_fs, 2)}`);
      if (rep.autoSizingDiff?.length) {
        lines.push("");
        lines.push("| Iter | Element | Change | Reason |");
        lines.push("| :--- | :--- | :--- | :--- |");
        for (const d of rep.autoSizingDiff) {
          const target = d.target || d.member_id || d.node_id || d.field || "Member";
          const change = formatAutoSizingChange(d, "->");
          lines.push(`| #${d.iteration} | ${target} | ${change} | ${d.reason || "Code DCR / stability"} |`);
        }
      }
      lines.push("");
    }
  }

  return lines.join("\n");
}

export function downloadEngineeringDossier(options: {
  projectId: number | null;
  threadTitle?: string;
  tasks: AssistantTask[];
}): void {
  const md = buildEngineeringDossierMarkdown(options);
  const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `struvocivil-project-${options.projectId ?? "draft"}-dossier.md`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
