import { cn } from "@/lib/utils";

export const selectClassName =
  "flex h-9 w-full rounded-lg border border-border bg-card px-3 py-2 text-sm text-foreground focus:outline-none focus:border-primary focus:shadow-[var(--shadow-focus)] transition-all duration-150 cursor-pointer";

export function Select({
  className,
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(selectClassName, className)} {...props}>
      {children}
    </select>
  );
}
