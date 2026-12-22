export type RoutingIssue = {
  error_code: string;
  message: string;
  suggested_actions?: string[];
  counts?: Record<string, number>;
  violations?: BimQaIssueViolation[];
  details?: {
    candidates?: { registry_id: string; label: string; score: number; reasons?: string[] }[];
    violations?: Array<{
      dimension?: string;
      value?: number;
      bounds?: DimensionBound;
    } & BimQaIssueViolation>;
  };
};

export type BimQaIssueViolation = {
  gate?: string;
  code?: string;
  severity?: string;
  message?: string;
  penetration_mm?: number;
  component_a_id?: string;
  component_b_id?: string;
  element_id?: string;
};

export type DimensionBound = {
  min_val: number;
  max_val: number;
  unit: string;
  exclusive_min: boolean;
  exclusive_max: boolean;
  integral: boolean;
};

export type GenerationEvaluation = { state: string; checks: { check_id: string; status: string }[] };

export function routingIssue(value: unknown): RoutingIssue | undefined {
  if (value && typeof value === "object" && "error_code" in value &&
    typeof value.error_code === "string" && "message" in value && typeof value.message === "string") {
    return value as RoutingIssue;
  }
}

export function readGenerationEvaluation(value: unknown): GenerationEvaluation | undefined {
  if (value && typeof value === "object" && "state" in value && typeof value.state === "string" &&
    "checks" in value && Array.isArray(value.checks)) return value as GenerationEvaluation;
}

export function GenerationIssueCard({ issue, onSelect }: { issue: RoutingIssue; onSelect?: (id: string) => void }) {
  const dimViolations = (issue.details?.violations ?? []).filter((v) => v && v.bounds);
  const rawQaViolations: BimQaIssueViolation[] = [
    ...(Array.isArray(issue.violations) ? issue.violations : []),
    ...(issue.details?.violations ?? []).filter((v) => v && !v.bounds && (v.gate || v.code || v.message)),
  ];
  const qaGroups = new Map<string, BimQaIssueViolation[]>();
  for (const v of rawQaViolations) {
    const key = v.gate || "qa_gate";
    const list = qaGroups.get(key) ?? [];
    list.push(v);
    qaGroups.set(key, list);
  }

  return <div role="alert" className="space-y-2 rounded-md border border-border bg-muted/50 p-2 text-xs">
    <p className="font-medium">{issue.message}</p>
    {dimViolations.map(({ dimension, value, bounds }, index) => bounds && <p key={`${dimension}-${index}`}>
      {dimension?.replaceAll("_", " ")} · requested {value} · allowed {bounds.exclusive_min ? "above " : ""}
      {bounds.min_val} to {bounds.exclusive_max ? "below " : ""}{bounds.max_val} {bounds.unit}
    </p>)}
    {qaGroups.size > 0 && (
      <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1" aria-label="BIM QA Gate violations">
        {Array.from(qaGroups.entries()).map(([gate, items]) => (
          <div key={gate} className="rounded border border-rose-200/80 bg-rose-50/70 px-2 py-1.5 text-[11px] text-rose-950 dark:bg-[#381F22]/80">
            <div className="font-mono text-[10px] font-semibold uppercase tracking-wide text-rose-700 dark:text-[#FCA5A5]">
              {gate.replaceAll("_", " ")} ({items.length})
            </div>
            <ul className="mt-1 space-y-1">
              {items.map((item, idx) => (
                <li key={`${gate}-${item.code || "v"}-${idx}`} className="leading-snug">
                  <span className="font-mono font-semibold">{item.code || "QA_BLOCK"}</span>
                  {typeof item.penetration_mm === "number" && (
                    <span className="ml-1 rounded bg-rose-100 px-1 font-mono text-[10px] tabular-nums text-rose-800 dark:bg-[#462529] dark:text-[#FCA5A5]">
                      {item.penetration_mm.toFixed(1)} mm
                    </span>
                  )}
                  {item.message && <span> · {item.message}</span>}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    )}
    {issue.details?.candidates?.map(candidate => <div key={candidate.registry_id}>
      {onSelect ? <button type="button" className="text-left underline underline-offset-2" onClick={() => onSelect(candidate.registry_id)}>
        {candidate.label} ({candidate.registry_id})
      </button> : <span>{candidate.label} ({candidate.registry_id})</span>}
    </div>)}
    {issue.suggested_actions?.map(action => <p key={action}>{action}</p>)}
  </div>;
}

export function GenerationEvaluationSummary({ evaluation }: { evaluation: GenerationEvaluation }) {
  return <details className="rounded-md border border-border bg-background p-2 text-xs">
    <summary className="cursor-pointer font-medium">Preliminary engineering checks</summary>
    <ul className="mt-1 space-y-1">
      {evaluation.checks.map(check => <li key={check.check_id}>{check.check_id.replace(/^input\./, "").replaceAll("_", " ")} · {check.status.toLowerCase().replaceAll("_", " ")}</li>)}
    </ul>
  </details>;
}
