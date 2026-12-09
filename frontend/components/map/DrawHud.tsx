"use client";

import { useEffect } from "react";
import { formatAreaForUnit, formatDistanceForUnit, lineLengthM, polygonAreaSqm } from "@/lib/geo";
import { toolInstruction } from "@/lib/map-draw";
import { Button } from "@/components/ui/button";
import { useProjectStore } from "@/stores/projectStore";

interface DrawHudProps {
  onConfirmSave?: () => void;
}

export default function DrawHud({ onConfirmSave }: DrawHudProps) {
  const activeTool = useProjectStore((s) => s.activeTool);
  const vertices = useProjectStore((s) => s.drawVertices);
  const measureUnit = useProjectStore((s) => s.measureUnit);
  const pendingSave = useProjectStore((s) => s.pendingSave);
  const corridorWidthM = useProjectStore((s) => s.corridorWidthM);
  const saving = useProjectStore(s => s.geometrySaving);
  const error = useProjectStore(s => s.drawingError);
  const editing = activeTool.startsWith("edit-");

  useEffect(() => {
    if (!error) return;
    const timer = window.setTimeout(() => {
      useProjectStore.setState({ drawingError: null });
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [error]);

  const instruction = toolInstruction(activeTool);

  let segmentLabel = "";
  let totalLabel = "";
  if (vertices.length >= 2) {
    const lastSeg = lineLengthM([vertices[vertices.length - 2], vertices[vertices.length - 1]]);
    segmentLabel = `Segment: ${formatDistanceForUnit(lastSeg, measureUnit)}`;
    totalLabel = `Total: ${formatDistanceForUnit(lineLengthM(vertices), measureUnit)}`;
  }
  const areaLabel =
    vertices.length >= 3 &&
    (activeTool === "draw-polygon" || activeTool === "measure-area" || activeTool === "draw-rectangle")
      ? `Area: ${formatAreaForUnit(polygonAreaSqm(vertices), measureUnit)}`
      : "";

  const pendingSummary =
    pendingSave?.kind === "boundary" && pendingSave.geometry.type === "Polygon"
      ? formatAreaForUnit(
          polygonAreaSqm((pendingSave.geometry.coordinates as [number, number][][])[0]),
          measureUnit,
        )
      : pendingSave?.kind === "alignment" && pendingSave.geometry.type === "LineString"
        ? formatDistanceForUnit(
            lineLengthM(pendingSave.geometry.coordinates as [number, number][]),
            measureUnit,
          )
        : "";

  return (
    <>
      {instruction && activeTool !== "select" && (!pendingSave || editing) && (
        <div className="pointer-events-none absolute left-1/2 top-[72px] z-10 max-w-[min(90vw,520px)] -translate-x-1/2 rounded-full border border-border bg-card/95 px-4 py-1.5 text-center text-xs text-foreground shadow-md backdrop-blur-md">
          {instruction}
          {activeTool === "draw-corridor" && (
            <span className="ml-2 text-muted-foreground">· Width {corridorWidthM} m</span>
          )}
        </div>
      )}

      {(segmentLabel || areaLabel) && !pendingSave && activeTool.startsWith("draw") && (
        <div className="absolute bottom-16 left-28 z-10 rounded-xl border border-border bg-background/95 px-3 py-2 text-xs font-medium space-y-0.5 shadow-md backdrop-blur-md pointer-events-none">
          {segmentLabel && <div>{segmentLabel}</div>}
          {totalLabel && vertices.length > 2 && <div>{totalLabel}</div>}
          {areaLabel && <div>{areaLabel}</div>}
        </div>
      )}

      {activeTool.startsWith("measure") && (segmentLabel || areaLabel) && (
        <div className="absolute bottom-16 left-28 z-10 rounded-xl border border-border bg-background/95 px-3 py-1.5 text-xs font-medium shadow-md backdrop-blur-md pointer-events-none">
          {areaLabel || `${segmentLabel}${totalLabel ? ` · ${totalLabel}` : ""}`}
        </div>
      )}

      {pendingSave && !editing && (
        <div
          aria-disabled={saving}
          className={`absolute bottom-2 left-1/2 -translate-x-1/2 z-30 flex h-9 items-center gap-2 rounded-xl border border-primary/25 bg-white/95 px-3 text-[11px] shadow-lg backdrop-blur-md transition-opacity ${saving ? "pointer-events-none opacity-60" : ""}`}
        >
          <span className="font-medium whitespace-nowrap text-foreground">
            {pendingSave.kind === "boundary" ? "Boundary" : "Alignment"} · <span className="font-data text-primary">{pendingSummary}</span>
          </span>
          <div className="flex items-center gap-1 pointer-events-auto">
            <Button disabled={saving} size="sm" className="h-6 rounded-lg px-2.5 text-[11px]" onClick={onConfirmSave}>
              {saving ? "Saving…" : pendingSave.kind === "boundary" ? "Save boundary" : "Save alignment"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-6 rounded-lg px-2 text-[11px] text-muted-foreground hover:text-foreground"
              disabled={saving}
              onClick={() => useProjectStore.getState().activateTool(pendingSave.kind === "boundary" ? "edit-boundary" : "edit-alignment")}
            >
              Edit
            </Button>
            <Button disabled={saving} size="sm" variant="ghost" aria-label="Discard draft" className="h-6 rounded-lg px-2 text-[11px] text-muted-foreground hover:text-destructive" onClick={() => useProjectStore.getState().cancelDrawing()}>
              Discard
            </Button>
          </div>
        </div>
      )}
      {error && <div role="alert" className="absolute bottom-32 left-1/2 -translate-x-1/2 z-40 max-w-sm rounded-xl border border-destructive/40 bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-md">{error}</div>}
    </>
  );
}
