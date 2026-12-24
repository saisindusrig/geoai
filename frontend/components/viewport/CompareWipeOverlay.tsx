"use client";

import { useCallback, useRef } from "react";
import { Columns2, GripVertical, Layers, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CompareWipeMode } from "@/stores/slices/compareAndRepairSlice";
import { cn } from "@/lib/utils";

export interface CompareWipeOverlayProps {
  mode: CompareWipeMode;
  splitRatio: number;
  onModeChange: (mode: CompareWipeMode) => void;
  onSplitRatioChange: (ratio: number) => void;
  beforeLabel?: string;
  afterLabel?: string;
  onClose?: () => void;
  className?: string;
}

const MODE_OPTIONS: Array<{ id: CompareWipeMode; label: string }> = [
  { id: "before", label: "Before" },
  { id: "after", label: "After" },
  { id: "overlay", label: "Overlay" },
  { id: "split_wipe", label: "Split-Wipe" },
];

function clampRatio(val: number): number {
  if (!Number.isFinite(val)) return 0.5;
  return Math.min(1, Math.max(0, val));
}

export default function CompareWipeOverlay({
  mode,
  splitRatio,
  onModeChange,
  onSplitRatioChange,
  beforeLabel = "Before (Saved)",
  afterLabel = "After (Staged)",
  onClose,
  className,
}: CompareWipeOverlayProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const safeRatio = clampRatio(splitRatio);
  const pct = Math.round(safeRatio * 100);

  const updateFromClientX = useCallback(
    (clientX: number) => {
      const rect = containerRef.current?.getBoundingClientRect();
      if (!rect || rect.width <= 0) return;
      const next = clampRatio((clientX - rect.left) / rect.width);
      onSplitRatioChange(Number(next.toFixed(3)));
    },
    [onSplitRatioChange],
  );

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    updateFromClientX(e.clientX);
    const onMove = (moveEv: PointerEvent) => {
      updateFromClientX(moveEv.clientX);
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 0.01 : 0.05;
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
      e.preventDefault();
      onSplitRatioChange(Number(clampRatio(safeRatio - step).toFixed(3)));
    } else if (e.key === "ArrowRight" || e.key === "ArrowUp") {
      e.preventDefault();
      onSplitRatioChange(Number(clampRatio(safeRatio + step).toFixed(3)));
    } else if (e.key === "Home") {
      e.preventDefault();
      onSplitRatioChange(0);
    } else if (e.key === "End") {
      e.preventDefault();
      onSplitRatioChange(1);
    }
  };

  return (
    <div
      ref={containerRef}
      role="region"
      aria-label="Viewport comparison overlay"
      className={cn(
        "pointer-events-none absolute inset-0 z-30 flex flex-col justify-between",
        className,
      )}
    >
      {/* Top mode switcher bar */}
      <div className="flex items-center justify-center p-2.5">
        <div className="pointer-events-auto inline-flex items-center gap-1 rounded-xl border border-border bg-card/95 p-1 shadow-md backdrop-blur-xs">
          <span className="inline-flex items-center gap-1 px-2 text-[11px] font-semibold text-foreground-secondary">
            {mode === "split_wipe" ? (
              <Columns2 className="h-3.5 w-3.5 text-info-text" aria-hidden="true" />
            ) : (
              <Layers className="h-3.5 w-3.5 text-info-text" aria-hidden="true" />
            )}
            Compare
          </span>
          <div role="tablist" aria-label="Comparison view mode" className="flex items-center gap-0.5">
            {MODE_OPTIONS.map((opt) => {
              const active = mode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => onModeChange(opt.id)}
                  className={cn(
                    "rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors",
                    active
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-foreground-secondary hover:bg-surface-hover hover:text-foreground",
                  )}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          {onClose && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label="Close compare mode"
              className="ml-1 h-6 w-6 p-0 text-muted-foreground hover:text-foreground"
              onClick={onClose}
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          )}
        </div>
      </div>

      {/* Split-Wipe vertical divider & draggable handle */}
      {mode === "split_wipe" && (
        <>
          <div
            style={{ left: `${pct}%` }}
            className="pointer-events-none absolute inset-y-0 w-px -translate-x-1/2 bg-primary shadow-sm"
          />
          <div
            role="slider"
            tabIndex={0}
            aria-label="Compare split position"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            aria-valuetext={`${pct}% split`}
            style={{ left: `${pct}%` }}
            onPointerDown={handlePointerDown}
            onKeyDown={handleKeyDown}
            className="pointer-events-auto absolute top-1/2 flex h-9 w-6 -translate-x-1/2 -translate-y-1/2 cursor-ew-resize items-center justify-center rounded-full border border-border bg-card text-foreground shadow-md focus-visible:outline-2 focus-visible:outline-ring"
          >
            <GripVertical className="h-4 w-4" aria-hidden="true" />
          </div>

          <div className="flex items-center justify-between px-3 pb-3 text-[11px] font-medium">
            <span className="rounded-md border border-border bg-card/90 px-2 py-0.5 text-foreground shadow-xs">
              {beforeLabel}
            </span>
            <span className="rounded-md border border-border bg-card/90 px-2 py-0.5 text-foreground shadow-xs">
              {afterLabel}
            </span>
          </div>
        </>
      )}
    </div>
  );
}
