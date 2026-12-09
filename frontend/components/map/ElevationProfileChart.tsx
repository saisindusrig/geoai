"use client";

import { X } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CHART } from "@/lib/chart-theme";
import type { Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

interface Props {
  project: Project;
}

export default function ElevationProfileChart({ project }: Props) {
  const showElevationProfile = useProjectStore((s) => s.showElevationProfile);
  const toggleElevationProfile = useProjectStore((s) => s.toggleElevationProfile);
  const points = useProjectStore((s) => s.alignmentProfile);
  const hasAlignment = useProjectStore((s) => Boolean(s.drawnAlignment ?? project.alignment_geojson));

  if (!showElevationProfile || !hasAlignment) return null;

  const validElevs = points
    .map((p) => p.elevation_m)
    .filter((z): z is number => typeof z === "number" && Number.isFinite(z));
  const minZ = validElevs.length ? Math.min(...validElevs) : null;
  const maxZ = validElevs.length ? Math.max(...validElevs) : null;
  const maxGrade = points.reduce((best, p) => {
    const g = typeof p.grade_pct === "number" && Number.isFinite(p.grade_pct) ? Math.abs(p.grade_pct) : 0;
    return Math.max(best, g);
  }, 0);

  return (
    <div className="pointer-events-auto absolute bottom-12 left-3 right-3 z-20 max-w-xl rounded-lg border border-border bg-card/90 p-2.5 shadow-xl backdrop-blur-md">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
          <span>Alignment Elevation Profile</span>
          {minZ !== null && maxZ !== null && (
            <span className="font-data normal-case text-foreground">
              {minZ.toFixed(1)}–{maxZ.toFixed(1)} m · Max grade {maxGrade.toFixed(1)}%
            </span>
          )}
        </div>
        <button
          type="button"
          aria-label="Close elevation profile"
          onClick={toggleElevationProfile}
          className="rounded p-0.5 text-muted-foreground hover:bg-muted/60 hover:text-foreground"
        >
          <X className="size-3.5" />
        </button>
      </div>
      {points.length === 0 || validElevs.length === 0 ? (
        <p className="text-[10px] text-amber-300">Sampling terrain elevations along alignment…</p>
      ) : (
        <div className="h-28">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points}>
              <CartesianGrid strokeDasharray="3 3" stroke={CHART.grid} />
              <XAxis
                dataKey="distance_m"
                tick={{ fontSize: 9, fill: CHART.tick }}
                tickFormatter={(v) => `${Math.round(Number(v))}m`}
              />
              <YAxis tick={{ fontSize: 9, fill: CHART.tick }} unit="m" width={40} domain={["auto", "auto"]} />
              <Tooltip
                contentStyle={CHART.tooltip}
                formatter={(value: unknown) => [`${Number(value).toFixed(2)} m`, "Elevation"]}
                labelFormatter={(label: unknown) => `Chainage ${Number(label).toFixed(1)} m`}
              />
              <Line type="monotone" dataKey="elevation_m" stroke={CHART.accent} dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
