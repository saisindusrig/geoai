"use client";

import { formatRiskText, riskSeverity, type RiskSeverity } from "@/lib/format-display";
import { StatusPill } from "@/components/project-results/StatusPill";
import { cn } from "@/lib/utils";

const SEV_LABEL: Record<RiskSeverity, { label: string; variant: "critical" | "warning" | "muted" }> = {
  critical: { label: "Critical", variant: "critical" },
  review: { label: "Review required", variant: "warning" },
  info: { label: "Info", variant: "muted" },
};

export default function RiskList({
  items,
  emptyMessage = "No critical issues detected yet.",
}: {
  items?: unknown[] | null;
  emptyMessage?: string;
}) {
  if (!Array.isArray(items)) {
    return <p role="status" className="text-xs text-warning-text">Risk information is unavailable. Engineering review is still required.</p>;
  }
  const seen = new Set<string>();
  const parsed = items
    .map((item) => {
      const raw = formatRiskText(item).trim();
      const text = raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : "";
      return { text, severity: riskSeverity(item) };
    })
    .filter((x) => {
      if (!x.text) return false;
      const key = x.text.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

  if (parsed.length === 0) {
    return <p className="text-[11px] text-muted-foreground leading-relaxed">{emptyMessage}</p>;
  }

  return (
    <ul className="space-y-2">
      {parsed.map(({ text, severity }, i) => {
        const meta = SEV_LABEL[severity];
        return (
          <li
            key={i}
            className={cn(
              "rounded-lg border px-3 py-2 text-[11px] leading-relaxed text-foreground-secondary",
              severity === "critical"
                ? "border-destructive/25 bg-destructive-muted"
                : severity === "review"
                  ? "border-warning/20 bg-warning-muted"
                  : "border-border bg-background-secondary/50",
            )}
          >
            <div className="flex items-start justify-between gap-2 mb-1">
              <StatusPill label={meta.label} variant={meta.variant} className="shrink-0" />
            </div>
            {text}
          </li>
        );
      })}
    </ul>
  );
}
