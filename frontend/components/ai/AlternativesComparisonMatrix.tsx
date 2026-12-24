"use client";

import { AlertCircle, Ban, CheckCircle2, Layers, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { EvidencedTradeoffMeasureContract } from "@/lib/generated/stage1";
import { cn } from "@/lib/utils";

export type TradeoffCostStatus = "PRICED" | "PARTIAL_EXCLUSIONS" | "UNKNOWN";

export type TradeoffHeadingKey =
  | "lowest_cost"
  | "greater_capacity"
  | "easier_construction";

export interface TradeoffAlternativeOption {
  id: string;
  title: string;
  archetype: string;
  foundationType: string;
  siteFitScore: number;
  keySpec: string;
  tradeoffNote: string;
  recommended?: boolean;
  costCrInr: number | null;
  costMUsd?: number | null;
  costStatus?: TradeoffCostStatus;
  unpricedItemCodes?: string[];
  concreteM3?: number | null;
  steelTonnes?: number | null;
  embodiedCarbonTco2e?: number | null;
  durationMonths?: number | null;
  headingCategory?: TradeoffHeadingKey | "balanced";
  evidencedMeasures?: EvidencedTradeoffMeasureContract[];
  generatePrompt?: string;
}

export interface RejectedTradeoffOption {
  id: string;
  title: string;
  archetype?: string;
  violatedConstraints: string[];
  rejectedReason: string;
}

export interface AlternativesComparisonMatrixProps {
  options: TradeoffAlternativeOption[];
  rejectedOptions?: RejectedTradeoffOption[];
  noOptionImprovesBaseline?: boolean;
  baselineLabel?: string;
  multiHeadingGroups?: Partial<
    Record<TradeoffHeadingKey, TradeoffAlternativeOption[]>
  >;
  onSelectOption?: (option: TradeoffAlternativeOption) => void;
  className?: string;
}

const HEADING_META: Array<{
  key: TradeoffHeadingKey;
  title: string;
  subtitle: string;
}> = [
  {
    key: "lowest_cost",
    title: "Lower Cost",
    subtitle: "Minimized capital & BOQ expenditure",
  },
  {
    key: "greater_capacity",
    title: "Greater Capacity",
    subtitle: "Expanded structural/site throughput",
  },
  {
    key: "easier_construction",
    title: "Easier Construction",
    subtitle: "Faster erection & reduced site complexity",
  },
];

function formatCostDisplay(opt: TradeoffAlternativeOption): {
  label: string;
  isPartialOrUnknown: boolean;
} {
  if (opt.costStatus === "PARTIAL_EXCLUSIONS") {
    return {
      label:
        opt.costCrInr != null
          ? `₹${opt.costCrInr.toFixed(2)} Cr (Partial exclusions)`
          : "Cost incomplete (Partial exclusions)",
      isPartialOrUnknown: true,
    };
  }
  if (opt.costStatus === "UNKNOWN" || opt.costCrInr == null) {
    return {
      label: "Cost unknown (unpriced rates)",
      isPartialOrUnknown: true,
    };
  }
  const usdSuffix =
    opt.costMUsd != null ? ` · $${opt.costMUsd.toFixed(2)}M` : "";
  return {
    label: `₹${opt.costCrInr.toFixed(2)} Cr${usdSuffix}`,
    isPartialOrUnknown: false,
  };
}

function groupOptionsByHeading(
  options: TradeoffAlternativeOption[],
  multiHeadingGroups?: Partial<
    Record<TradeoffHeadingKey, TradeoffAlternativeOption[]>
  >,
): Record<TradeoffHeadingKey, TradeoffAlternativeOption[]> {
  if (multiHeadingGroups) {
    return {
      lowest_cost: multiHeadingGroups.lowest_cost ?? [],
      greater_capacity: multiHeadingGroups.greater_capacity ?? [],
      easier_construction: multiHeadingGroups.easier_construction ?? [],
    };
  }

  const grouped: Record<TradeoffHeadingKey, TradeoffAlternativeOption[]> = {
    lowest_cost: [],
    greater_capacity: [],
    easier_construction: [],
  };

  const unassigned: TradeoffAlternativeOption[] = [];
  for (const opt of options) {
    if (
      opt.headingCategory === "lowest_cost" ||
      opt.headingCategory === "greater_capacity" ||
      opt.headingCategory === "easier_construction"
    ) {
      grouped[opt.headingCategory].push(opt);
    } else {
      unassigned.push(opt);
    }
  }

  // Deterministically assign uncategorized options across the 3 headings by objective metrics
  if (unassigned.length > 0) {
    const priced = unassigned.filter((o) => o.costCrInr != null);
    if (priced.length > 0 && grouped.lowest_cost.length === 0) {
      const cheapest = [...priced].sort(
        (a, b) => (a.costCrInr ?? Infinity) - (b.costCrInr ?? Infinity),
      )[0];
      grouped.lowest_cost.push(cheapest);
    }
    const remainingForCap = unassigned.filter(
      (o) => !grouped.lowest_cost.some((g) => g.id === o.id),
    );
    if (remainingForCap.length > 0 && grouped.greater_capacity.length === 0) {
      const highestFit = [...remainingForCap].sort(
        (a, b) => b.siteFitScore - a.siteFitScore,
      )[0];
      grouped.greater_capacity.push(highestFit);
    }
    const remainingForConstruct = unassigned.filter(
      (o) =>
        !grouped.lowest_cost.some((g) => g.id === o.id) &&
        !grouped.greater_capacity.some((g) => g.id === o.id),
    );
    if (
      remainingForConstruct.length > 0 &&
      grouped.easier_construction.length === 0
    ) {
      const fastest = [...remainingForConstruct].sort(
        (a, b) => (a.durationMonths ?? Infinity) - (b.durationMonths ?? Infinity),
      );
      grouped.easier_construction.push(...fastest);
    }
  }

  return grouped;
}

export default function AlternativesComparisonMatrix({
  options,
  rejectedOptions = [],
  noOptionImprovesBaseline = false,
  baselineLabel,
  multiHeadingGroups,
  onSelectOption,
  className,
}: AlternativesComparisonMatrixProps) {
  const grouped = groupOptionsByHeading(options, multiHeadingGroups);

  return (
    <section
      role="region"
      aria-label="Engineering alternatives comparison"
      className={cn(
        "space-y-4 rounded-xl border border-border bg-card p-4 text-card-foreground",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Evidenced Site &amp; Design Alternatives
          </h2>
          <p className="text-xs text-muted-foreground">
            Ranked across Lower Cost, Greater Capacity, and Easier Construction
            after filtering hard-constraint violations.
          </p>
        </div>
        {baselineLabel && (
          <span className="rounded-md border border-border bg-background-secondary px-2 py-1 text-[11px] text-foreground-secondary">
            Baseline: {baselineLabel}
          </span>
        )}
      </div>

      {noOptionImprovesBaseline && (
        <div
          role="status"
          className="flex items-start gap-2 rounded-lg border border-warning bg-warning-muted p-3 text-xs text-warning-text"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-semibold">
              No option improves on current baseline
            </p>
            <p className="mt-0.5 text-[11px]">
              Your existing saved baseline remains the best feasible option
              under active site and code constraints.
            </p>
          </div>
        </div>
      )}

      <div className="grid gap-3 md:grid-cols-3">
        {HEADING_META.map(({ key, title, subtitle }) => {
          const items = grouped[key];
          return (
            <div
              key={key}
              className="flex flex-col rounded-lg border border-border bg-background-secondary p-3"
            >
              <div className="border-b border-border pb-2">
                <h3 className="text-xs font-semibold text-foreground">
                  {title}
                </h3>
                <p className="text-[11px] text-muted-foreground">{subtitle}</p>
              </div>

              {items.length === 0 ? (
                <p className="py-4 text-xs text-muted-foreground">
                  No qualifying option in this category.
                </p>
              ) : (
                <div className="mt-2.5 space-y-2.5">
                  {items.map((opt) => {
                    const costInfo = formatCostDisplay(opt);
                    const measures = (opt.evidencedMeasures ?? []).filter(
                      (m) => m.status !== "UNAVAILABLE",
                    );
                    const unpriced = opt.unpricedItemCodes ?? [];

                    return (
                      <article
                        key={`${key}-${opt.id}`}
                        className={cn(
                          "rounded-lg border bg-card p-2.5 shadow-xs",
                          opt.recommended
                            ? "border-primary"
                            : "border-border",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <h4 className="text-xs font-semibold text-foreground">
                              {opt.title}
                            </h4>
                            <p className="text-[11px] text-muted-foreground">
                              {opt.keySpec}
                            </p>
                          </div>
                          {opt.recommended && (
                            <span className="inline-flex shrink-0 items-center gap-1 rounded bg-success-muted px-1.5 py-0.5 text-[10px] font-semibold text-success-text">
                              <Sparkles className="h-3 w-3" aria-hidden="true" />
                              Recommended
                            </span>
                          )}
                        </div>

                        <div className="mt-2 space-y-1 text-[11px]">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-muted-foreground">Cost</span>
                            <span
                              className={cn(
                                "font-mono font-medium",
                                costInfo.isPartialOrUnknown
                                  ? "text-warning-text"
                                  : "text-foreground",
                              )}
                            >
                              {costInfo.label}
                            </span>
                          </div>
                          {unpriced.length > 0 && (
                            <p className="text-[10px] text-warning-text">
                              Unpriced items: {unpriced.join(", ")}
                            </p>
                          )}
                          {opt.durationMonths != null && (
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-muted-foreground">
                                Schedule
                              </span>
                              <span className="font-mono text-foreground">
                                {opt.durationMonths.toFixed(1)} mo
                              </span>
                            </div>
                          )}
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-muted-foreground">
                              Site fit
                            </span>
                            <span className="font-mono text-foreground">
                              {opt.siteFitScore}/100
                            </span>
                          </div>
                        </div>

                        {measures.length > 0 && (
                          <div className="mt-2 space-y-1 border-t border-border pt-2">
                            <p className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                              <Layers className="h-3 w-3" aria-hidden="true" />
                              Evidenced Measures
                            </p>
                            <ul className="space-y-1">
                              {measures.map((m, idx) => (
                                <li
                                  key={`${opt.id}-${m.axis}-${idx}`}
                                  className="flex items-baseline justify-between gap-2 text-[11px]"
                                >
                                  <span className="text-foreground-secondary">
                                    <span className="uppercase text-[10px] text-muted-foreground">
                                      [{m.axis}]
                                    </span>{" "}
                                    {m.label}
                                  </span>
                                  <span className="shrink-0 font-mono text-foreground">
                                    {m.value != null
                                      ? `${m.value}${m.unit ? ` ${m.unit}` : ""}`
                                      : "Evidenced"}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        <p className="mt-2 text-[11px] text-foreground-secondary">
                          {opt.tradeoffNote}
                        </p>

                        {onSelectOption && (
                          <Button
                            type="button"
                            variant={opt.recommended ? "default" : "outline"}
                            size="sm"
                            className="mt-2.5 h-7 w-full text-xs"
                            onClick={() => onSelectOption(opt)}
                          >
                            <CheckCircle2
                              className="mr-1.5 h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            Stage Option in Preview
                          </Button>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {rejectedOptions.length > 0 && (
        <div
          role="region"
          aria-label="Rejected options violating hard constraints"
          className="rounded-lg border border-destructive bg-destructive-muted p-3"
        >
          <div className="flex items-center gap-1.5 text-xs font-semibold text-destructive-text">
            <Ban className="h-4 w-4 shrink-0" aria-hidden="true" />
            <h3>Excluded Options (Hard-Constraint Violations)</h3>
          </div>
          <ul className="mt-2 space-y-1.5">
            {rejectedOptions.map((rej) => (
              <li
                key={rej.id}
                className="rounded border border-border bg-card px-2.5 py-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">
                    {rej.title}
                  </span>
                  <span className="text-[11px] font-medium text-destructive-text">
                    Violates: {rej.violatedConstraints.join(", ")}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-foreground-secondary">
                  {rej.rejectedReason}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
