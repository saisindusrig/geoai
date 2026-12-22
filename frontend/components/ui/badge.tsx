import { cn } from "@/lib/utils";

const variants = {
  default: "text-foreground-secondary",
  primary: "text-primary",
  secondary: "text-muted-foreground",
  outline: "text-muted-foreground",
  accent: "text-info-text",
  success: "text-success-text",
  warning: "text-warning-text",
  destructive: "text-destructive-text",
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
        "inline-flex items-center text-[11px] font-semibold tracking-[0.01em]",
        variants[variant],
        className,
      )}
    >
      {children}
    </span>
  );
}
