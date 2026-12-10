"use client";

import { useEffect } from "react";
import { Check, Pencil, PenTool, Route, SquareDashed, X } from "lucide-react";
import { formatAreaForUnit, formatDistanceForUnit, lineLengthM, polygonAreaSqm } from "@/lib/geo";
import { geometryToVertices, rectangleFromCorners, toolInstruction } from "@/lib/map-draw";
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
  const sketching = editing || activeTool.startsWith("draw-");

  useEffect(() => {
    if (!error || pendingSave || sketching) return;
    const timer = window.setTimeout(() => {
      useProjectStore.setState({ drawingError: null });
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [error, pendingSave, sketching]);

  const instruction = editing ? "Drag visible handles · Top view reveals hidden vertices"
    : activeTool === "draw-rectangle" ? vertices.length ? "Place the opposite corner" : "Place the first corner"
    : activeTool === "draw-polygon" ? "Add corners · Click the first point to close"
    : activeTool === "draw-line" ? "Click for corners · Drag for curves" : toolInstruction(activeTool);
  const isAlignment = activeTool === "draw-line" || activeTool === "edit-alignment";
  const sketchTitle = editing ? isAlignment ? "Edit alignment" : "Edit boundary"
    : activeTool === "draw-rectangle" ? "Rectangle boundary" : isAlignment ? "Draw alignment" : "Draw boundary";
  const DraftIcon = pendingSave?.kind === "alignment" ? Route : SquareDashed;

  let segmentLabel = "";
  let totalLabel = "";
  if (vertices.length >= 2) {
    const lastSeg = lineLengthM([vertices[vertices.length - 2], vertices[vertices.length - 1]]);
    segmentLabel = `Segment: ${formatDistanceForUnit(lastSeg, measureUnit)}`;
    totalLabel = `Total: ${formatDistanceForUnit(lineLengthM(vertices), measureUnit)}`;
  }
  const ring = activeTool === "draw-rectangle" && vertices.length === 2
    ? geometryToVertices(rectangleFromCorners(vertices[0], vertices[1]))
    : ["draw-polygon", "edit-boundary", "measure-area"].includes(activeTool) && vertices.length >= 3 ? vertices : null;
  const areaLabel = ring ? `Area ${formatAreaForUnit(polygonAreaSqm(ring), measureUnit)}` : "";
  const perimeterLabel = ring ? `Perimeter ${formatDistanceForUnit(lineLengthM([...ring, ring[0]]), measureUnit)}` : "";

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
  const boundaryOutline = pendingSave?.kind === "boundary" && pendingSave.geometry.type === "Polygon"
    ? (pendingSave.geometry.coordinates as [number, number][][])[0] : null;
  const perimeter = boundaryOutline?.length ? formatDistanceForUnit(lineLengthM(boundaryOutline), measureUnit) : null;

  return (
    <>
      {instruction && activeTool !== "select" && (
        <div className="workspace-viewport-readout workspace-drawing-instruction pointer-events-none absolute left-1/2 top-4 z-10 flex max-w-[min(70%,460px)] -translate-x-1/2 items-center gap-3 px-3 py-2 text-xs">
          {sketching && <strong className="flex shrink-0 items-center gap-2 text-teal-200">
            {activeTool === "draw-line" ? <PenTool size={15} aria-hidden="true" /> : isAlignment ? <Route size={15} aria-hidden="true" /> : <SquareDashed size={15} aria-hidden="true" />}
            {sketchTitle}
          </strong>}
          <span>{instruction}</span>
          {activeTool === "draw-corridor" && (
            <span className="ml-2 text-muted-foreground">· Width {corridorWidthM} m</span>
          )}
        </div>
      )}

      {(segmentLabel || areaLabel) && sketching && activeTool !== "draw-line" && (
        <div className="workspace-viewport-readout workspace-drawing-metrics pointer-events-none absolute z-10 flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-xs">
          {!ring && segmentLabel && <span>{segmentLabel}</span>}
          {!ring && totalLabel && vertices.length > 2 && <span>{totalLabel}</span>}
          {areaLabel && <span className="font-semibold text-teal-200">{areaLabel}</span>}
          {perimeterLabel && <span>{perimeterLabel}</span>}
        </div>
      )}

      {activeTool.startsWith("measure") && (segmentLabel || areaLabel) && (
        <div className="absolute bottom-16 left-28 z-10 rounded-xl border border-border bg-background/95 px-3 py-1.5 text-xs font-medium shadow-md backdrop-blur-md pointer-events-none">
          {areaLabel || `${segmentLabel}${totalLabel ? ` · ${totalLabel}` : ""}`}
        </div>
      )}

      {pendingSave && !sketching && (
        <div role="region" aria-label={pendingSave.kind === "boundary" ? "Boundary draft review" : "Alignment draft review"}
          aria-disabled={saving}
          className={`workspace-draft-review absolute z-30 flex w-max flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-border bg-card p-2 text-xs text-foreground shadow-lg transition-opacity ${saving ? "pointer-events-none opacity-70" : ""}`}
        >
          <span className="grid size-8 shrink-0 place-items-center rounded-md bg-primary/10 text-primary"><DraftIcon size={16} aria-hidden="true" /></span>
          <div>
            <p className="font-semibold">{pendingSave.kind === "boundary" ? "Boundary draft" : "Alignment draft"}</p>
            <p className="mt-0.5 text-muted-foreground tabular-nums">{pendingSummary}{perimeter && ` · ${perimeter} perimeter`}</p>
          </div>
          <div className="flex items-center gap-1 pointer-events-auto">
            <Button disabled={saving} size="sm" className="h-8 rounded-lg px-2.5 text-xs" onClick={onConfirmSave}>
              <Check size={14} aria-hidden="true" />
              {saving ? "Saving…" : pendingSave.kind === "boundary" ? "Save boundary" : "Save alignment"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-8 rounded-lg px-2 text-xs"
              disabled={saving}
              onClick={() => useProjectStore.getState().activateTool(pendingSave.kind === "boundary" ? "edit-boundary" : "edit-alignment")}
            >
              <Pencil size={13} aria-hidden="true" /> Edit
            </Button>
            <Button disabled={saving} size="icon" variant="ghost" aria-label="Discard draft" title="Discard draft" className="size-8 rounded-lg" onClick={() => useProjectStore.getState().discardSiteDraft()}>
              <X size={15} aria-hidden="true" />
            </Button>
          </div>
        </div>
      )}
      {error && <div role="alert" className="workspace-drawing-error absolute z-40 max-w-sm rounded-xl border border-destructive/40 bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-md">{error}</div>}
    </>
  );
}
