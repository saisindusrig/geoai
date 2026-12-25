"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
import { Activity, ArrowLeftRight, Box, BrickWall, Compass, Layers, Ban, MoveVertical, MoveHorizontal, RotateCcw, ScanEye, Scissors, X } from "lucide-react";

import type { AnalysisClip, NamedSectionPlane } from "@/lib/editor-clipping";
import { cn } from "@/lib/utils";
import { useProjectStore, type XrayMode } from "@/stores/projectStore";

interface SectionXrayPopoverProps {
  boundsX: [number, number];
  boundsZ: [number, number];
  onPreviewClipChange?: (clip: AnalysisClip | null) => void;
  inline?: boolean;
}

const XRAY_OPTIONS: Array<{ id: XrayMode; label: string; title: string; icon: typeof Box }> = [
  { id: "off", label: "Solid", icon: Box, title: "Standard solid rendering" },
  { id: "concrete", label: "X-Ray Concrete", icon: BrickWall, title: "Make concrete translucent to inspect rebar cages & PT ducts" },
  { id: "envelope", label: "Ghost Envelope", icon: Layers, title: "Fade cladding, glazing, roofing & barriers" },
];

const CUTAWAY_OPTIONS = [
  { mode: "off", label: "Off", icon: Ban, title: "Show the whole model" },
  { mode: "horizontal", label: "Horizontal", icon: MoveVertical, title: "Move the cut up or down" },
  { mode: "vertical", label: "Vertical", icon: MoveHorizontal, title: "Move the cut along the model's X axis" },
  { mode: "oblique", label: "Oblique", icon: Compass, title: "Arbitrary azimuth & pitch oblique section plane" },
] as const;

const NAMED_SECTION_PRESETS: Array<{
  id: string;
  label: "A-A" | "B-B" | "C-C";
  nxEnu: number;
  nyEnu: number;
  nzEnu: number;
}> = [
  { id: "sec-A-A", label: "A-A", nxEnu: 0, nyEnu: 1, nzEnu: 0 },
  { id: "sec-B-B", label: "B-B", nxEnu: 1, nyEnu: 0, nzEnu: 0 },
  { id: "sec-C-C", label: "C-C", nxEnu: Math.SQRT1_2, nyEnu: Math.SQRT1_2, nzEnu: 0 },
];

const modeButtonClassName = "flex min-h-10 flex-col items-center justify-center gap-0.5 rounded-md border border-border bg-background-secondary px-1 py-1 text-[10px] font-medium text-foreground-secondary hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary";

export default function SectionXrayPopover({
  boundsX,
  boundsZ,
  onPreviewClipChange,
  inline = false,
}: SectionXrayPopoverProps) {
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);
  const utilizationHeatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const setUtilizationHeatmapEnabled = useProjectStore((s) => s.setUtilizationHeatmapEnabled);
  const undergroundView = useProjectStore((s) => s.undergroundView);
  const groundOpacity = useProjectStore((s) => s.groundOpacity);
  const setGroundOpacity = useProjectStore((s) => s.setGroundOpacity);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const setViewportClip = useProjectStore((s) => s.setViewportClip);
  const namedSectionPlanes = useProjectStore((s) => s.namedSectionPlanes);
  const activeSectionId = useProjectStore((s) => s.activeSectionId);
  const upsertNamedSectionPlane = useProjectStore((s) => s.upsertNamedSectionPlane);
  const setActiveSectionId = useProjectStore((s) => s.setActiveSectionId);
  const toggleNamedSectionFlip = useProjectStore((s) => s.toggleNamedSectionFlip);
  const resetViewportInspection = useProjectStore((s) => s.resetViewportInspection);

  const { open, toggle, dismiss, panelProps, triggerProps } = useWorkspacePanel("section-xray", true);
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [dragClip, setDragClip] = useState<AnalysisClip | null>(null);
  const debounceRef = useRef<number | null>(null);


  useEffect(() => () => {
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
  }, []);

  const subsurfaceActive = undergroundView || groundOpacity < 1;
  const automaticOpacity = undergroundView && groundOpacity === 1;
  const opacityLabel = automaticOpacity ? "Auto" : `${Math.round(groundOpacity * 100)}%`;
  const activeClip = dragClip ?? viewportClip;
  const activeSectionCount = namedSectionPlanes.filter((s) => s.active).length;
  const activeCount =
    (xrayMode !== "off" ? 1 : 0) +
    (utilizationHeatmapEnabled ? 1 : 0) +
    (subsurfaceActive ? 1 : 0) +
    (viewportClip.mode !== "off" ? 1 : 0) +
    (activeSectionCount > 0 ? 1 : 0);

  const commitClip = (clip: AnalysisClip) => {
    if (debounceRef.current) {
      window.clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    setDragClip(null);
    onPreviewClipChange?.(null);
    setViewportClip(clip);
  };

  const handleSliderInput = (
    mode: "horizontal" | "vertical" | "oblique",
    value: number,
    extra?: Partial<AnalysisClip>,
  ) => {
    const next: AnalysisClip = {
      mode,
      value,
      size: 50,
      ...(mode === "oblique"
        ? {
            azimuthDeg: extra?.azimuthDeg ?? activeClip.azimuthDeg ?? 45,
            pitchDeg: extra?.pitchDeg ?? activeClip.pitchDeg ?? 25,
            flipped: extra?.flipped ?? activeClip.flipped ?? false,
          }
        : {}),
    };
    setDragClip(next);
    onPreviewClipChange?.(next);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      commitClip(next);
    }, 45);
  };

  const handleReset = () => {
    if (debounceRef.current) {
      window.clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    setDragClip(null);
    onPreviewClipChange?.(null);
    resetViewportInspection();
  };

  useEffect(() => {
    const syncSlot = () => {
      const el = document.getElementById("workspace-section-xray-slot");
      setSlot((prev) => (prev === el ? prev : el));
    };
    syncSlot();
    const observer = new MutationObserver(syncSlot);
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);

  const cutawayMode = activeClip.mode;
  const hasSlice =
    cutawayMode === "horizontal" || cutawayMode === "vertical" || cutawayMode === "oblique";
  const sliceBounds: [number, number] =
    cutawayMode === "horizontal"
      ? boundsZ
      : cutawayMode === "oblique"
        ? [
            Number((-(Math.abs(boundsX[1] - boundsX[0]) + Math.abs(boundsZ[1] - boundsZ[0])) * 0.5).toFixed(1)),
            Number(((Math.abs(boundsX[1] - boundsX[0]) + Math.abs(boundsZ[1] - boundsZ[0])) * 0.5).toFixed(1)),
          ]
        : boundsX;
  const sliceMin = Number(sliceBounds[0].toFixed(1));
  const sliceMax = Number(Math.max(sliceBounds[0] + 1, sliceBounds[1]).toFixed(1));
  const slicePosition = Math.max(sliceMin, Math.min(sliceMax, activeClip.value));
  const obliqueAzimuth = activeClip.azimuthDeg ?? 45;
  const obliquePitch = activeClip.pitchDeg ?? 25;
  const obliqueFlipped = Boolean(activeClip.flipped);

  const chooseCutaway = (mode: (typeof CUTAWAY_OPTIONS)[number]["mode"]) => {
    if (mode === cutawayMode) return;
    if (mode === "oblique") {
      commitClip({
        mode: "oblique",
        value: 0,
        size: 50,
        azimuthDeg: activeClip.azimuthDeg ?? 45,
        pitchDeg: activeClip.pitchDeg ?? 25,
        flipped: Boolean(activeClip.flipped),
      });
      return;
    }
    const [min, max] = mode === "horizontal" ? boundsZ : boundsX;
    const value = mode === "off" ? 0 : Number(((min + max) / 2).toFixed(1));
    commitClip({ mode, value, size: 50 });
  };

  const toggleNamedSection = (preset: (typeof NAMED_SECTION_PRESETS)[number]) => {
    const existing = namedSectionPlanes.find(
      (s) => s.id === preset.id || s.label === preset.label,
    );
    if (existing) {
      const nextActive = !existing.active;
      upsertNamedSectionPlane({ ...existing, active: nextActive });
      if (nextActive) {
        setActiveSectionId(existing.id);
      } else if (activeSectionId === existing.id) {
        const remaining = namedSectionPlanes.find((s) => s.id !== existing.id && s.active);
        setActiveSectionId(remaining?.id ?? null);
      }
      return;
    }
    const midX = Number(((boundsX[0] + boundsX[1]) * 0.5).toFixed(2));
    const midZ = Number(((boundsZ[0] + boundsZ[1]) * 0.5).toFixed(2));
    const created: NamedSectionPlane = {
      id: preset.id,
      label: preset.label,
      pxEnu: midX,
      pyEnu: 0,
      pzEnu: midZ,
      nxEnu: preset.nxEnu,
      nyEnu: preset.nyEnu,
      nzEnu: preset.nzEnu,
      flipped: false,
      active: true,
    };
    upsertNamedSectionPlane(created);
    setActiveSectionId(created.id);
  };

  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const opensUp = slot?.dataset?.popoverPlacement === "top";
  const card = open ? (
    <div
      {...panelProps}
      data-workspace-popup="section-xray"
      role="region"
      aria-label="Section & X-Ray controls"
      className={cn(
        "workspace-viewport-panel pointer-events-auto w-[296px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95",
        !dockCardSlot && (opensUp ? "absolute bottom-full left-0 z-50 mb-2" : slot ? "absolute top-full left-0 z-50 mt-2" : "absolute top-full right-0 z-50 mt-2"),
      )}
    >
      <div className="workspace-viewport-panel-title mb-2 flex items-center justify-between gap-2 border-b border-border pb-1.5">
        <div className="flex items-center gap-1.5 font-semibold text-foreground">
          <ScanEye className="size-3.5 text-primary" aria-hidden="true" />
          <span>Section &amp; X-Ray</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Reset Section & X-Ray"
            title="Reset X-Ray, cutaway, and ground opacity"
            onClick={handleReset}
            className="flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            <RotateCcw className="size-3" aria-hidden="true" />
            <span>Reset</span>
          </button>
          <button
            type="button"
            aria-label="Close Section & X-Ray"
            onClick={dismiss}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="space-y-2">
        <div className="space-y-1">
          <p className="text-[11px] font-semibold text-foreground">
            X-Ray Transparency
          </p>
          <div className="grid grid-cols-3 gap-1.5">
            {XRAY_OPTIONS.map(({ id, label, title, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={xrayMode === id}
                title={title}
                onClick={() => setXrayMode(id)}
                className={modeButtonClassName}
              >
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5 border-t border-border pt-1.5">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[11px] font-semibold text-foreground">
              Structural Utilization Heatmap
            </p>
            <button
              type="button"
              aria-pressed={utilizationHeatmapEnabled}
              title="Color structural members by solved FEA DCR (display-only; does not mark model dirty)"
              onClick={() => setUtilizationHeatmapEnabled(!utilizationHeatmapEnabled)}
              className={cn(
                "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-semibold transition",
                utilizationHeatmapEnabled
                  ? "border-primary/40 bg-primary/10 text-primary"
                  : "border-border bg-background-secondary text-foreground-secondary hover:bg-muted",
              )}
            >
              <Activity className="size-3" aria-hidden="true" />
              <span>{utilizationHeatmapEnabled ? "DCR Heatmap: ON" : "FEA DCR Heatmap"}</span>
            </button>
          </div>
          {utilizationHeatmapEnabled && (
            <div
              aria-label="FEA DCR color legend"
              className="flex items-center justify-between gap-1 rounded-md border border-border bg-muted/40 px-2 py-1 text-[10px] tabular-nums"
            >
              <span className="inline-flex items-center gap-1">
                <span className="inline-block size-2 rounded-full bg-[#10B981]" aria-hidden="true" />
                <span>0.0–0.70</span>
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="inline-block size-2 rounded-full bg-[#F59E0B]" aria-hidden="true" />
                <span>0.70–0.95</span>
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="inline-block size-2 rounded-full bg-[#EF4444]" aria-hidden="true" />
                <span>&gt;0.95</span>
              </span>
            </div>
          )}
        </div>

        <div className="space-y-1.5 border-t border-border pt-1.5">
          <p className="text-[11px] font-semibold text-foreground">Section cutaway</p>
          <div role="group" aria-label="Section cutaway direction" className="grid grid-cols-4 gap-1.5">
            {CUTAWAY_OPTIONS.map(({ mode, label, icon: Icon, title }) => (
              <button
                key={mode}
                type="button"
                aria-pressed={cutawayMode === mode}
                title={title}
                onClick={() => chooseCutaway(mode)}
                className={modeButtonClassName}
              >
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
          {hasSlice && (
            <label className="block text-[11px]">
              <span className="flex items-center justify-between">
                <span className="font-medium">Cut position</span>
                <span className="font-mono text-primary">{slicePosition.toFixed(1)} m</span>
              </span>
              <input
                type="range"
                aria-label="Cut position"
                aria-valuetext={`${slicePosition.toFixed(1)} metres`}
                min={sliceMin}
                max={sliceMax}
                step={0.1}
                value={slicePosition}
                onChange={(event) => handleSliderInput(cutawayMode, Number(event.target.value))}
                onPointerUp={(event) => {
                  if (dragClip) {
                    commitClip({
                      mode: cutawayMode,
                      value: Number(event.currentTarget.value),
                      size: 50,
                      ...(cutawayMode === "oblique"
                        ? {
                            azimuthDeg: obliqueAzimuth,
                            pitchDeg: obliquePitch,
                            flipped: obliqueFlipped,
                          }
                        : {}),
                    });
                  }
                }}
                className="h-5 w-full cursor-pointer accent-primary"
              />
              <span aria-hidden="true" className="flex justify-between text-[10px] text-muted-foreground">
                <span>{cutawayMode === "horizontal" ? "Bottom" : cutawayMode === "oblique" ? "-Offset" : "Min X"}</span>
                <span>{cutawayMode === "horizontal" ? "Top" : cutawayMode === "oblique" ? "+Offset" : "Max X"}</span>
              </span>
            </label>
          )}
          {cutawayMode === "oblique" && (
            <div className="space-y-1.5 rounded-lg border border-border bg-muted/30 p-2">
              <label className="block text-[11px]">
                <span className="flex items-center justify-between">
                  <span className="font-medium">Azimuth</span>
                  <span className="font-mono text-primary">{obliqueAzimuth.toFixed(0)}°</span>
                </span>
                <input
                  type="range"
                  aria-label="Oblique azimuth"
                  aria-valuetext={`${obliqueAzimuth.toFixed(0)} degrees`}
                  min={0}
                  max={360}
                  step={1}
                  value={obliqueAzimuth}
                  onChange={(event) =>
                    handleSliderInput("oblique", slicePosition, {
                      azimuthDeg: Number(event.target.value),
                    })
                  }
                  onPointerUp={(event) => {
                    commitClip({
                      mode: "oblique",
                      value: slicePosition,
                      size: 50,
                      azimuthDeg: Number(event.currentTarget.value),
                      pitchDeg: obliquePitch,
                      flipped: obliqueFlipped,
                    });
                  }}
                  className="h-4 w-full cursor-pointer accent-primary"
                />
              </label>
              <label className="block text-[11px]">
                <span className="flex items-center justify-between">
                  <span className="font-medium">Pitch</span>
                  <span className="font-mono text-primary">{obliquePitch.toFixed(0)}°</span>
                </span>
                <input
                  type="range"
                  aria-label="Oblique pitch"
                  aria-valuetext={`${obliquePitch.toFixed(0)} degrees`}
                  min={-85}
                  max={85}
                  step={1}
                  value={obliquePitch}
                  onChange={(event) =>
                    handleSliderInput("oblique", slicePosition, {
                      pitchDeg: Number(event.target.value),
                    })
                  }
                  onPointerUp={(event) => {
                    commitClip({
                      mode: "oblique",
                      value: slicePosition,
                      size: 50,
                      azimuthDeg: obliqueAzimuth,
                      pitchDeg: Number(event.currentTarget.value),
                      flipped: obliqueFlipped,
                    });
                  }}
                  className="h-4 w-full cursor-pointer accent-primary"
                />
              </label>
              <button
                type="button"
                aria-label="Flip cut direction"
                aria-pressed={obliqueFlipped}
                onClick={() =>
                  commitClip({
                    mode: "oblique",
                    value: slicePosition,
                    size: 50,
                    azimuthDeg: obliqueAzimuth,
                    pitchDeg: obliquePitch,
                    flipped: !obliqueFlipped,
                  })
                }
                className={cn(
                  "flex w-full items-center justify-center gap-1 rounded-md border px-2 py-1 text-[10px] font-semibold transition-colors",
                  obliqueFlipped
                    ? "border-primary/40 bg-primary/10 text-primary"
                    : "border-border bg-background-secondary text-foreground-secondary hover:bg-muted",
                )}
              >
                <ArrowLeftRight className="size-3" aria-hidden="true" />
                <span>{obliqueFlipped ? "Direction: Flipped" : "Flip Direction"}</span>
              </button>
            </div>
          )}
          {(cutawayMode === "box" || cutawayMode === "terrain") && (
            <p className="text-[10px] text-muted-foreground">{cutawayMode === "box" ? "Box" : "Terrain"} cut active</p>
          )}
        </div>

        <div className="space-y-1.5 border-t border-border pt-1.5">
          <div className="flex items-center justify-between gap-2">
            <p className="flex items-center gap-1 text-[11px] font-semibold text-foreground">
              <Scissors className="size-3 text-primary" aria-hidden="true" />
              <span>Named Section Cuts</span>
            </p>
            {activeSectionCount > 0 && (
              <span className="font-mono text-[10px] text-primary">
                {activeSectionCount} active
              </span>
            )}
          </div>
          <div role="group" aria-label="Named section cuts" className="grid grid-cols-3 gap-1.5">
            {NAMED_SECTION_PRESETS.map((preset) => {
              const sec = namedSectionPlanes.find(
                (s) => s.id === preset.id || s.label === preset.label,
              );
              const isActive = Boolean(sec?.active);
              return (
                <div key={preset.id} className="flex items-center gap-0.5">
                  <button
                    type="button"
                    aria-pressed={isActive}
                    aria-label={`Section ${preset.label}`}
                    onClick={() => toggleNamedSection(preset)}
                    className={cn(
                      "flex min-h-7 flex-1 items-center justify-center rounded-md border px-1.5 py-1 text-[10px] font-semibold transition-colors",
                      isActive
                        ? "border-primary/40 bg-primary/10 text-primary"
                        : "border-border bg-background-secondary text-foreground-secondary hover:bg-muted",
                    )}
                  >
                    {preset.label}
                  </button>
                  {isActive && sec && (
                    <button
                      type="button"
                      aria-label={`Flip section ${preset.label}`}
                      aria-pressed={sec.flipped}
                      title={`Flip section ${preset.label}`}
                      onClick={() => toggleNamedSectionFlip(sec.id)}
                      className="flex min-h-7 items-center justify-center rounded-md border border-border bg-background-secondary px-1 text-[10px] text-foreground-secondary hover:bg-muted"
                    >
                      <ArrowLeftRight className="size-3" aria-hidden="true" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-1.5 border-t border-border pt-1.5">
          <label className="block space-y-0.5 text-[11px]">
            <span className="flex items-center justify-between">
              <span className="font-medium">Ground opacity</span>
              <span className="font-mono text-primary">{opacityLabel}</span>
            </span>
            <input
              type="range"
              aria-label="Ground Opacity (Subsurface)"
              aria-valuetext={opacityLabel}
              min={0.1}
              max={1}
              step={0.01}
              value={automaticOpacity ? 0.35 : groundOpacity}
              onChange={(event) => setGroundOpacity(Number(event.target.value))}
              className="h-1.5 w-full cursor-pointer accent-primary"
            />
          </label>
        </div>
      </div>
    </div>
  ) : null;
  const content = (
    <div className="relative flex items-center">
      <button
        type="button"
        aria-label="Section & X-Ray"
        title="Section & X-Ray"
        {...triggerProps}
        onClick={toggle}
        className={cn(
          "workspace-dock-panel-trigger relative flex size-7 items-center justify-center rounded-lg border transition-colors",
          activeCount > 0 || open
            ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e] dark:border-white/45 dark:bg-white/12 dark:text-white"
            : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-white/60 dark:hover:bg-white/10 dark:hover:text-white",
        )}
      >
        <ScanEye className="size-3.5 shrink-0" aria-hidden="true" />
        <span className="workspace-dock-trigger-label hidden">Section &amp; X-Ray</span>
        {activeCount > 0 && (
          <span className="absolute right-1 top-1 size-1.5 rounded-full bg-primary" />
        )}
      </button>

      {card && (dockCardSlot ? createPortal(card, dockCardSlot) : card)}
    </div>
  );
  return slot ? createPortal(content, slot) : inline ? <div className="pointer-events-auto relative flex items-center">{content}</div> : <div className="pointer-events-auto absolute top-3 right-44 z-30">{content}</div>;
}
