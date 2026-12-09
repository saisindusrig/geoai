"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RotateCcw, ScanEye, X } from "lucide-react";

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
  const groundOpacity = useProjectStore((s) => s.groundOpacity);
  const setGroundOpacity = useProjectStore((s) => s.setGroundOpacity);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const setViewportClip = useProjectStore((s) => s.setViewportClip);
  const resetViewportInspection = useProjectStore((s) => s.resetViewportInspection);

  const [open, setOpen] = useState(false);
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [dragClip, setDragClip] = useState<AnalysisClip | null>(null);
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    const onOtherOpen = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      if (detail !== "section-xray") setOpen(false);
    };
    window.addEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    return () => {
      window.removeEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, []);

  const activeClip = dragClip ?? viewportClip;
  const activeCount =
    (xrayMode !== "off" ? 1 : 0) +
    (groundOpacity < 0.999 ? 1 : 0) +
    (viewportClip.mode !== "off" ? 1 : 0);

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
      if (el) setSlot((prev) => (prev === el ? prev : el));
    };
    syncSlot();
    const observer = new MutationObserver(syncSlot);
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);

  const zMin = Number(boundsZ[0].toFixed(1));
  const zMax = Number(Math.max(boundsZ[0] + 1, boundsZ[1]).toFixed(1));
  const xMin = Number(boundsX[0].toFixed(1));
  const xMax = Number(Math.max(boundsX[0] + 1, boundsX[1]).toFixed(1));
  const zVal = activeClip.mode === "horizontal" ? activeClip.value : Number(((zMin + zMax) / 2).toFixed(1));
  const xVal = activeClip.mode === "vertical" ? activeClip.value : Number(((xMin + xMax) / 2).toFixed(1));

  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const opensUp = slot?.dataset?.popoverPlacement === "top";
  const card = open ? (
    <div
      role="region"
      aria-label="Section & X-Ray controls"
      className={cn(
        "pointer-events-auto w-[316px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md",
        !dockCardSlot && (opensUp ? "absolute bottom-full left-0 z-50 mb-2" : "absolute top-full left-0 z-50 mt-2"),
      )}
    >
      <div className="mb-2 flex items-center justify-between gap-2 border-b border-border pb-1.5">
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
            className="flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            <RotateCcw className="size-3" aria-hidden="true" />
            <span>Reset</span>
          </button>
          <button
            type="button"
            aria-label="Close Section & X-Ray"
            onClick={() => setOpen(false)}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="space-y-2">
        <div className="space-y-1">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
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
                  "flex min-h-[36px] items-center justify-center rounded-lg border px-1.5 py-1 text-center text-[10px] leading-tight font-medium transition-colors",
                  xrayMode === opt.id
                    ? "border-primary bg-primary/15 text-primary"
                    : "border-border bg-white text-foreground hover:bg-muted/50",
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-2">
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
              <span className={activeClip.mode === "horizontal" ? "font-semibold text-primary" : "font-medium text-foreground"}>
                Horizontal Z-slice
              </span>
              <span className={cn(
                "rounded px-1.5 py-0.5 font-mono text-[10px]",
                activeClip.mode === "horizontal"
                  ? "bg-primary/15 font-semibold text-primary"
                  : "text-muted-foreground",
              )}>
                {activeClip.mode === "horizontal" ? `${zVal.toFixed(1)} m` : "Off"}
              </span>
            </div>
            <input
              type="range"
              aria-label="Horizontal Z-slice"
              min={zMin}
              max={zMax}
              step={0.1}
              value={zVal}
              onChange={(e) => handleSliderInput("horizontal", Number(e.target.value))}
              onPointerUp={(e) => commitClip({ mode: "horizontal", value: Number(e.currentTarget.value), size: 50 })}
              className="h-1.5 w-full cursor-pointer accent-primary"
            />
          </label>

          <label className="block space-y-1">
            <div className="flex items-center justify-between text-[11px]">
              <span className={activeClip.mode === "vertical" ? "font-semibold text-primary" : "font-medium text-foreground"}>
                Longitudinal X-slice
              </span>
              <span className={cn(
                "rounded px-1.5 py-0.5 font-mono text-[10px]",
                activeClip.mode === "vertical"
                  ? "bg-primary/15 font-semibold text-primary"
                  : "text-muted-foreground",
              )}>
                {activeClip.mode === "vertical" ? `${xVal.toFixed(1)} m` : "Off"}
              </span>
            </div>
            <input
              type="range"
              aria-label="Longitudinal X-slice"
              min={xMin}
              max={xMax}
              step={0.1}
              value={xVal}
              onChange={(e) => handleSliderInput("vertical", Number(e.target.value))}
              onPointerUp={(e) => commitClip({ mode: "vertical", value: Number(e.currentTarget.value), size: 50 })}
              className="h-1.5 w-full cursor-pointer accent-primary"
            />
          </label>
        </div>

        <div className="space-y-1.5 rounded-lg border border-border bg-muted/30 p-2">
          <div className="flex items-center justify-between">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              Ground Opacity (Subsurface)
            </div>
            <span className={cn(
              "rounded px-1.5 py-0.5 font-mono text-[10px]",
              groundOpacity < 0.999 ? "bg-primary/15 font-semibold text-primary" : "text-muted-foreground",
            )}>
              {groundOpacity >= 0.999 ? "100% Solid" : `${Math.round(groundOpacity * 100)}% Underground`}
            </span>
          </div>
          <input
            type="range"
            aria-label="Ground Opacity (Subsurface)"
            min={0.15}
            max={1}
            step={0.01}
            value={groundOpacity}
            onChange={(e) => setGroundOpacity(Number(e.target.value))}
            className="h-1.5 w-full cursor-pointer accent-primary"
          />
          <div className="flex items-center justify-between text-[9px] text-muted-foreground">
            <span>15% Underground</span>
            <span>100% Solid</span>
          </div>
          <div className="flex items-center gap-1.5 pt-0.5">
            <button
              type="button"
              onClick={() => setGroundOpacity(0.28)}
              className={cn(
                "flex-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors",
                Math.abs(groundOpacity - 0.28) < 0.03
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-border bg-white text-foreground hover:bg-muted/50"
              )}
            >
              Inspect Piles / Subsurface
            </button>
            {groundOpacity < 0.999 && (
              <button
                type="button"
                onClick={() => setGroundOpacity(1.0)}
                className="rounded-lg border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
              >
                Solid
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  ) : null;
  const content = (
    <div className="relative flex items-center">
      <button
        type="button"
        aria-expanded={open}
        aria-label="Section & X-Ray"
        title="Section & X-Ray"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) {
            window.dispatchEvent(
              new CustomEvent("geoai:commandbar-popover-open", { detail: "section-xray" }),
            );
          }
        }}
        className={cn(
          "relative grid size-7 cursor-pointer place-items-center rounded-lg border transition-colors focus:outline-none focus-visible:outline-none",
          activeCount > 0 || open
            ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e]"
            : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e]",
        )}
      >
        <ScanEye className="size-3.5" aria-hidden="true" />
        {activeCount > 0 && (
          <span className="absolute right-1 top-1 size-1.5 rounded-full bg-primary" />
        )}
      </button>

      {card && (dockCardSlot ? createPortal(card, dockCardSlot) : card)}
    </div>
  );
  return slot ? createPortal(content, slot) : <div className="pointer-events-auto absolute top-3 right-28 z-30">{content}</div>;
}
