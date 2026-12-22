import { cn } from "@/lib/utils";

const VARIANTS = {
  warning: "text-warning-text",
  success: "text-success-text",
  accent: "text-primary",
  muted: "text-muted-foreground",
  critical: "text-destructive-text",
} as const;

export function StatusPill({
  label,
  variant = "muted",
  className,
}: {
  label: string;
  variant?: keyof typeof VARIANTS;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center text-[11px] font-semibold",
        VARIANTS[variant],
        className,
      )}
    >
      {label}
    </span>
  );
}
