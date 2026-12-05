import { cn } from "@/lib/utils";

const variants = {
  default: "bg-muted text-foreground-secondary border-border",
  primary: "badge-info",
  secondary: "bg-muted text-muted-foreground border-border",
  outline: "bg-transparent text-muted-foreground border-border",
  accent: "bg-info-muted text-info-text border-[rgba(142,160,163,0.3)]",
  success: "badge-success",
  warning: "badge-warning",
  destructive: "badge-error",
};

export function Badge({
  className,
  variant = "default",
  children,
}: {
  className?: string;
  variant?: keyof typeof variants;
  children: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md border px-2.5 py-0.5 text-[11px] font-medium tracking-[0.01em]",
        variants[variant],
        className,
      )}
    >
      {children}
    </span>
  );
}
