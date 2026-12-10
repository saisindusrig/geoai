"use client";

import { Ruler } from "lucide-react";
import { measurementAreaError, measurementClassification, measurementValues, type MeasurementMode, type MeasurementReadout } from "@/lib/engineering-measurement";
import type { MeasureUnit } from "@/stores/projectStore";

const formatNumber = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2, signDisplay: "negative" });

export default function MeasurementResult({ readout, mode, unit, onClear, onFinish }: {
  readout: MeasurementReadout;
  mode: MeasurementMode;
  unit: MeasureUnit;
  onClear: () => void;
  onFinish: () => void;
}) {
  const { points, status, message } = readout;
  const values = measurementValues(mode, points);
  const planOnly = mode === "area" || mode === "distance" && values.distance_m == null;
  const classification = mode === "height" && values.elevation_m != null
    ? points[0].classification : measurementClassification(points, !planOnly);
  const source = {
    UNKNOWN: "Unverified",
    VISUAL_REFERENCE: "Visual estimate",
    SURVEY_DERIVED: "Survey derived",
    ENGINEERING_RESULT: "Design geometry",
    MODEL_RELATIVE: "Relative to model",
  }[classification];
  const lengthFactor = unit === "ft" ? 1 / 0.3048 : 1;
  const length = (value: number | null | undefined) => value == null ? null : `${formatNumber.format(value * lengthFactor)} ${unit}`;
  const grade = values.grade_percent == null ? null : `${values.grade_percent.toFixed(2)}%`;
  const angle = values.angle_deg == null ? null : `${values.angle_deg.toFixed(2)}°`;
  const area = values.area_m2 == null ? null : `${formatNumber.format(values.area_m2 * lengthFactor ** 2)} ${unit}²`;
  const modelHeight = length(values.model_height_m);
  const elevation = length(values.elevation_m);
  const clearance = mode === "depth" || mode === "clearance";
  const title = clearance ? "Vertical separation" : mode === "area" ? "Plan area" :
    mode === "height" ? elevation == null && modelHeight ? "Model-relative height" : "Elevation" :
    mode === "slope" ? "Slope" : planOnly && values.horizontal_m != null ? "Horizontal distance" : "Distance";
  const value = clearance ? length(values.clearance_m) : mode === "area" ? area :
    mode === "height" ? elevation ?? modelHeight : mode === "slope" ? grade : length(values.distance_m ?? values.horizontal_m);
  const details: [string, string | null][] = [];
  if (mode === "height" && elevation && modelHeight) details.push(["Model-relative height", modelHeight]);
  if (values.horizontal_m != null && (!planOnly || mode !== "distance")) details.push(["Horizontal separation", length(values.horizontal_m)]);
  if (mode === "distance" && values.horizontal_m != null) details.push(["Elevation change", length(values.vertical_delta_m)]);
  if (mode === "slope") details.push(["Angle", angle]);
  const areaError = mode === "area" && points.length >= 3 ? measurementAreaError(points) : null;
  const instruction = message ?? (status === "sampling" ? "Sampling survey terrain…" :
    mode === "area" ? areaError ?? (status === "complete" ? classification === "MODEL_RELATIVE" ? "Projected onto the model XY plane." : "Local tangent-plane projection." :
      `${points.length} vertices · Add points or finish the plan area.`) :
    mode === "height" ? points.length ? elevation == null ? "Absolute elevation is unavailable for this point." : null : "Pick a surface point." :
    points.length < 2 ? points.length ? "Pick the second point." : "Pick the first point." :
    planOnly || value == null ? (mode === "slope" && values.horizontal_m === 0 ? "Slope requires a nonzero horizontal run." :
      "The points need elevations in a common vertical reference.") : null);

  return <section aria-label="Measurement result" className="workspace-tool-options workspace-measure-result absolute bottom-16 right-3 z-50 w-[272px] max-w-[calc(100%-7rem)] rounded-xl border border-border bg-card p-3">
    <header className="flex items-center justify-between gap-2 text-xs font-semibold">
      <span className="flex items-center gap-2"><Ruler size={16} className="text-violet-600 dark:text-violet-300" aria-hidden="true" />{title}</span>
      <button type="button" aria-label="Clear measurement" onClick={onClear} className="min-h-8 rounded px-2 text-muted-foreground hover:bg-muted">Reset</button>
    </header>
    <div role="status" className="my-2">
      {value && <p className="text-2xl font-semibold tabular-nums tracking-tight">{value}</p>}
      {instruction && <p className="mt-1 text-xs text-muted-foreground">{instruction}</p>}
    </div>
    {details.map(([label, metric]) => <div key={label} className="flex justify-between gap-3 border-t border-border py-2 text-xs">
      <span>{label}</span><span className="tabular-nums">{metric ?? "Unavailable"}</span>
    </div>)}
    {value && <p className="mt-1 text-xs font-medium">{source}{mode === "height" && elevation ? ` · ${points[0].verticalReference}` : ""}</p>}
    {mode === "area" && status === "collecting" && area && <button type="button" onClick={onFinish} className="mt-2 min-h-8 rounded bg-primary px-2.5 text-xs text-primary-foreground">Finish area</button>}
    {points.length > 0 && <details className="mt-2 border-t border-border pt-2 text-xs">
      <summary className="cursor-pointer">Source details</summary>
      <ol className="mt-2 max-h-28 list-decimal space-y-1 overflow-y-auto pl-4">
        {points.map((point, index) => <li key={index}>{point.source} · {point.horizontalReference} / {point.verticalReference}
          {point.dataset != null && ` · dataset ${point.dataset}`}{point.version != null && ` · version ${point.version}`}
          {` · ${point.status.replaceAll("_", " ").toLowerCase()}`}
        </li>)}
      </ol>
    </details>}
  </section>;
}
