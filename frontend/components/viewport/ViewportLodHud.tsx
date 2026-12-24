"use client";

import { Cpu, Gauge } from "lucide-react";
import type { RenderResolution } from "@/lib/bim-lod-4d";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

const RESOLUTION_OPTIONS: ReadonlyArray<{ id: RenderResolution; label: string }> = [
  { id: "simplified", label: "Simplified" },
  { id: "standard", label: "Standard" },
  { id: "detailed", label: "Detailed" },
];

export interface ViewportLodHudProps {
  className?: string;
}

export default function ViewportLodHud({ className }: ViewportLodHudProps) {
  const renderResolution = useProjectStore((s) => s.renderResolution);
  const activeEngine = useProjectStore((s) => s.activeEngine);
  const loadingProgressPct = useProjectStore((s) => s.loadingProgressPct);
  const instancedDrawCalls = useProjectStore((s) => s.instancedDrawCalls);
  const instancedElementCount = useProjectStore((s) => s.instancedElementCount);
  const activeCameraDistanceM = useProjectStore((s) => s.activeCameraDistanceM);
  const lodTierLabel = useProjectStore((s) => s.lodTierLabel);
  const setRenderResolution = useProjectStore((s) => s.setRenderResolution);

  return (
    <section
      role="region"
      aria-label="Viewport level of detail"
      data-testid="viewport-lod-hud"
      className={cn(
        "pointer-events-auto flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card/95 px-2.5 py-1.5 text-[11px] text-card-foreground shadow-sm backdrop-blur-md",
        className,
      )}
    >
      <span className="inline-flex items-center gap-1 font-semibold text-foreground" data-testid="lod-tier-label">
        <Gauge className="size-3.5 text-primary" aria-hidden="true" />
        <span>{lodTierLabel}</span>
      </span>

      <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
        {activeEngine}
      </span>

      <label className="inline-flex items-center gap-1 text-muted-foreground">
        <span className="sr-only">Render resolution</span>
        <select
          aria-label="Render resolution"
          value={renderResolution}
          onChange={(e) => setRenderResolution(e.target.value as RenderResolution)}
          className="cursor-pointer rounded-md border border-border bg-background px-1.5 py-0.5 text-[11px] font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {RESOLUTION_OPTIONS.map((opt) => (
            <option key={opt.id} value={opt.id}>
              {opt.label}
            </option>
          ))}
        </select>
      </label>

      <span
        className="inline-flex items-center gap-1 font-mono text-[10px] text-muted-foreground"
        data-testid="lod-instancing-metrics"
      >
        <Cpu className="size-3 text-primary" aria-hidden="true" />
        <span>
          {instancedElementCount} inst · {instancedDrawCalls} draws
          {activeCameraDistanceM > 0 ? ` · ${activeCameraDistanceM.toFixed(1)} m` : ""}
        </span>
      </span>

      {loadingProgressPct < 100 && (
        <span className="rounded bg-info-muted px-1.5 py-0.5 font-mono text-[10px] text-info-text">
          {Math.round(loadingProgressPct)}%
        </span>
      )}
    </section>
  );
}
