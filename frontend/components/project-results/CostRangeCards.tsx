import { GlassCard } from "@/components/ui/glass-card";
import { formatCurrency } from "@/lib/utils";
import { cn } from "@/lib/utils";

export default function CostRangeCards({
  low,
  medium,
  high,
  currency = "INR",
}: {
  low: number;
  medium: number;
  high: number;
  currency?: string;
}) {
  const items = [
    { key: "low", label: "Low", value: low, helper: "Conservative scope & rates" },
    { key: "medium", label: "Medium", value: medium, helper: "Most likely planning estimate", highlight: true },
    { key: "high", label: "High", value: high, helper: "Includes contingency & risk buffer" },
  ] as const;

  return (
    <GlassCard className="flex h-full flex-col justify-between p-4 sm:p-5">
      <div>
        <h3 className="mb-4 text-sm font-semibold text-foreground">Cost range</h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {items.map((item) => {
            const { key, label, value, helper } = item;
            const highlight = "highlight" in item && item.highlight;
            return (
              <div
                key={key}
                className={cn(
                  "rounded-lg border p-3 text-center transition-colors",
                  highlight
                    ? "border-primary/40 bg-info-muted"
                    : "border-border bg-background-secondary/70",
                )}
              >
                <p className="text-[11px] font-medium text-muted-foreground">{label}</p>
                <p className={cn("mt-1 font-data text-sm font-bold sm:text-base", highlight ? "text-primary" : "text-foreground")}>
                  {formatCurrency(value, currency)}
                </p>
                <p className="mt-1.5 text-[10px] leading-snug text-muted-foreground">{helper}</p>
              </div>
            );
          })}
        </div>
      </div>
      <p className="mt-4 border-t border-border pt-3 text-[11px] text-muted-foreground">
        Preliminary planning cost bounds including conservative and contingency assumptions.
      </p>
    </GlassCard>
  );
}
