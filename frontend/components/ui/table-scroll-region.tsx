import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function TableScrollRegion({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return <div>
    <p className="px-3 py-2 text-xs text-muted-foreground sm:hidden">Scroll horizontally to view all columns.</p>
    <div role="region" aria-label={label} tabIndex={0} className={cn("overflow-x-auto focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-primary/60", className)}>{children}</div>
  </div>;
}
