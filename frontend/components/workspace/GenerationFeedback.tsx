export type RoutingIssue = {
  error_code: string;
  message: string;
  suggested_actions?: string[];
  details?: {
    candidates?: { registry_id: string; label: string; score: number; reasons?: string[] }[];
    violations?: { dimension?: string; value?: number; bounds?: DimensionBound }[];
  };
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
  return <div role="alert" className="space-y-2 rounded-md border border-border bg-muted/50 p-2 text-xs">
    <p className="font-medium">{issue.message}</p>
    {issue.details?.violations?.map(({ dimension, value, bounds }, index) => bounds && <p key={`${dimension}-${index}`}>
      {dimension?.replaceAll("_", " ")} · requested {value} · allowed {bounds.exclusive_min ? "above " : ""}
      {bounds.min_val} to {bounds.exclusive_max ? "below " : ""}{bounds.max_val} {bounds.unit}
    </p>)}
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
