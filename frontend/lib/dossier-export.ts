import type {
  AssistantTask,
  EngineeringPlanArtifact,
  UniversalVerificationReport,
} from "./site-assistant";

function formatMaybe(val: unknown, digits = 2): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(digits);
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
    const reports: UniversalVerificationReport[] = [];
    for (const ev of task.events || []) {
      const res = ev.result;
      if (ev.type === "engineering_plan" && ev.plan) {
        plans.push(ev.plan);
      } else if (ev.type === "tool_result" && ev.ok && res?.kind === "engineering_plan") {
        plans.push(res as unknown as EngineeringPlanArtifact);
      }
      if (ev.type === "verification_report" && ev.report) {
        reports.push(ev.report);
      } else if (ev.type === "tool_result" && ev.ok && res?.kind === "universal_blueprint_simulation") {
        reports.push(res as unknown as UniversalVerificationReport);
      } else if (ev.type === "tool_result" && ev.ok && res?.verificationReport) {
        reports.push(res.verificationReport);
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
      lines.push(`### FEA Verification Report: ${rep.title || "Universal Structure"}`);
      lines.push(`- **Status:** ${rep.passed ? "PASSED" : rep.status || "NEEDS REVIEW"}`);
      lines.push(`- **Equilibrium:** ${eq.verified ?? s.equilibrium_verified ? "VERIFIED" : "CHECK"} (ΔF = ${formatMaybe(eq.max_force_residual_kn ?? s.max_force_residual_kn, 4)} kN)`);
      lines.push(`- **Max Member DCR:** ${formatMaybe(s.max_member_dcr, 3)} | **Max Deflection:** ${formatMaybe(s.max_deflection_mm, 2)} mm`);
      lines.push(`- **Footing Bearing vs SBC:** ${formatMaybe(s.max_bearing_kpa, 1)} / ${formatMaybe(rep.soilBearingKpa ?? s.soil_bearing_kpa, 0)} kPa (${rep.soilBearingSource ?? s.soil_bearing_source ?? "UNKNOWN"})`);
      lines.push(`- **Overturning FS:** ${formatMaybe(stab.overturning_fs ?? s.overturning_fs, 2)} | **Sliding FS:** ${formatMaybe(stab.sliding_fs ?? s.sliding_fs, 2)}`);
      if (rep.autoSizingDiff?.length) {
        lines.push("");
        lines.push("| Iter | Element | Change | Reason |");
        lines.push("| :--- | :--- | :--- | :--- |");
        for (const d of rep.autoSizingDiff) {
          const target = d.target || d.member_id || d.node_id || d.field || "Member";
          const before = d.before ?? d.from ?? "—";
          const after = d.after ?? d.to ?? "—";
          lines.push(`| #${d.iteration} | ${target} | ${before} -> ${after} | ${d.reason || "Code DCR / stability"} |`);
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
