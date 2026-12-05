"use client";

import { useEffect, useRef, useState } from "react";
import { RotateCcw, ScanEye, Scissors, X } from "lucide-react";

import type { AnalysisClip } from "@/lib/editor-clipping";
import { cn } from "@/lib/utils";
import { useProjectStore, type XrayMode } from "@/stores/projectStore";

interface SectionXrayPopoverProps {
  boundsX: [number, number];
  boundsZ: [number, number];
  onPreviewClipChange?: (clip: AnalysisClip | null) => void;
}

const XRAY_OPTIONS: Array<{ id: XrayMode; label: string; title: string }> = [
  { id: "off", label: "Solid", title: "Standard solid rendering" },
  { id: "concrete", label: "X-Ray Concrete", title: "Make concrete translucent to inspect rebar cages & PT ducts" },
  { id: "envelope", label: "Ghost Envelope", title: "Fade cladding, glazing, roofing & barriers" },
];

export default function SectionXrayPopover({
  boundsX,
  boundsZ,
  onPreviewClipChange,
}: SectionXrayPopoverProps) {
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const setViewportClip = useProjectStore((s) => s.setViewportClip);
  const resetViewportInspection = useProjectStore((s) => s.resetViewportInspection);

  const [open, setOpen] = useState(false);
  const [dragClip, setDragClip] = useState<AnalysisClip | null>(null);
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, []);

  const activeClip = dragClip ?? viewportClip;
  const activeCount = (xrayMode !== "off" ? 1 : 0) + (viewportClip.mode !== "off" ? 1 : 0);

  const commitClip = (clip: AnalysisClip) => {
    if (debounceRef.current) {
      window.clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    setDragClip(null);
    onPreviewClipChange?.(null);
    setViewportClip(clip);
  };

  const handleSliderInput = (mode: "horizontal" | "vertical", value: number) => {
    const next: AnalysisClip = { mode, value, size: 50 };
    setDragClip(next);
    onPreviewClipChange?.(next);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      commitClip(next);
    }, 160);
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

  const zMin = Number(boundsZ[0].toFixed(1));
  const zMax = Number(Math.max(boundsZ[0] + 1, boundsZ[1]).toFixed(1));
  const xMin = Number(boundsX[0].toFixed(1));
  const xMax = Number(Math.max(boundsX[0] + 1, boundsX[1]).toFixed(1));
  const zVal = activeClip.mode === "horizontal" ? activeClip.value : Number(((zMin + zMax) / 2).toFixed(1));
  const xVal = activeClip.mode === "vertical" ? activeClip.value : Number(((xMin + xMax) / 2).toFixed(1));

  return (
    <div className="pointer-events-auto absolute bottom-14 right-3 z-30">
      <button
        type="button"
        aria-expanded={open}
        aria-label="Section & X-Ray"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium shadow-md backdrop-blur-md transition-colors",
          activeCount > 0 || open
            ? "border-primary bg-primary text-primary-foreground"
            : "border-border bg-card/95 text-foreground hover:border-primary/40 hover:text-primary",
        )}
      >
        <Scissors className="size-3.5" aria-hidden="true" />
        <span>Section &amp; X-Ray</span>
        {activeCount > 0 && (
          <span className="grid size-4 place-items-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
            {activeCount}
          </span>
        )}
      </button>

      {open && (
        <div
          role="region"
          aria-label="Section & X-Ray controls"
          className="absolute bottom-full right-0 mb-2 w-72 rounded-xl border border-border bg-card/95 p-3 text-xs shadow-2xl backdrop-blur-xl"
        >
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-foreground">
              <ScanEye className="size-3.5 text-primary" aria-hidden="true" />
              <span>Section &amp; X-Ray</span>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label="Reset Section & X-Ray"
                title="Reset X-Ray and cutaway"
                onClick={handleReset}
                className="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-muted/60 hover:text-foreground"
              >
                <RotateCcw className="size-3" aria-hidden="true" />
                <span>Reset</span>
              </button>
              <button
                type="button"
                aria-label="Close Section & X-Ray"
                onClick={() => setOpen(false)}
                className="rounded-md p-0.5 text-muted-foreground hover:bg-muted/60 hover:text-foreground"
              >
                <X className="size-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="space-y-3">
            <div>
              <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                X-Ray Transparency
              </p>
              <div className="grid grid-cols-3 gap-1">
                {XRAY_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    aria-pressed={xrayMode === opt.id}
                    title={opt.title}
                    onClick={() => setXrayMode(opt.id)}
                    className={cn(
                      "rounded-lg border px-1.5 py-1.5 text-[11px] font-medium transition-colors",
                      xrayMode === opt.id
                        ? "border-primary bg-primary/15 text-primary"
                        : "border-border bg-background/70 text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2 border-t border-border pt-2.5">
              <div className="flex items-center justify-between">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Section Cutaway
                </p>
                {activeClip.mode !== "off" && (
                  <button
                    type="button"
                    onClick={() => commitClip({ mode: "off", value: 0, size: 50 })}
                    className="text-[10px] font-medium text-primary hover:underline"
                  >
                    Clear slice
                  </button>
                )}
              </div>

              <label className="block space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className={activeClip.mode === "horizontal" ? "font-semibold text-primary" : "text-foreground"}>
                    Horizontal Z-slice
                  </span>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {activeClip.mode === "horizontal" ? `${zVal.toFixed(1)} m` : "Off"}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Horizontal Z-slice"
                  min={zMin}
                  max={zMax}
                  step={0.25}
                  value={zVal}
                  onChange={(e) => handleSliderInput("horizontal", Number(e.target.value))}
                  onPointerUp={(e) => commitClip({ mode: "horizontal", value: Number(e.currentTarget.value), size: 50 })}
                  className="h-1.5 w-full cursor-pointer accent-primary"
                />
              </label>

              <label className="block space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className={activeClip.mode === "vertical" ? "font-semibold text-primary" : "text-foreground"}>
                    Longitudinal X-slice
                  </span>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {activeClip.mode === "vertical" ? `${xVal.toFixed(1)} m` : "Off"}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Longitudinal X-slice"
                  min={xMin}
                  max={xMax}
                  step={0.5}
                  value={xVal}
                  onChange={(e) => handleSliderInput("vertical", Number(e.target.value))}
                  onPointerUp={(e) => commitClip({ mode: "vertical", value: Number(e.currentTarget.value), size: 50 })}
                  className="h-1.5 w-full cursor-pointer accent-primary"
                />
              </label>
            </div>

            <p className="border-t border-border pt-2 text-[10px] text-muted-foreground">
              Display inspection only — never modifies the saved model or BOQ.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
