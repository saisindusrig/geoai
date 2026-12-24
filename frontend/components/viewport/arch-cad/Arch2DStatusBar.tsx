"use client";

import { FileText, Moon, Sun } from "lucide-react";
import type { Point2D } from "@/lib/arch-cad-kernel";
import { cn } from "@/lib/utils";

export interface Arch2DStatusBarProps {
  cursorWorld: Point2D | null;
  snapEnabled: boolean;
  onToggleSnap: () => void;
  gridEnabled: boolean;
  onToggleGrid: () => void;
  orthoEnabled: boolean;
  onToggleOrtho: () => void;
  polarEnabled: boolean;
  onTogglePolar: () => void;
  osnapEnabled: boolean;
  onToggleOsnap: () => void;
  lwtEnabled: boolean;
  onToggleLwt: () => void;
  adaEnabled: boolean;
  onToggleAda: () => void;
  egressEnabled: boolean;
  onToggleEgress: () => void;
  ctbTable: string;
  onChangeCtb: (ctb: string) => void;
  scaleLabel: string;
  onChangeScale: (scale: string) => void;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  whiteSheetPreview?: boolean;
  advancedMode?: boolean;
}

function StatusChip({
  label,
  active,
  onClick,
  title,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
  title?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      title={title}
      onClick={onClick}
      className={cn(
        "shrink-0 cursor-pointer whitespace-nowrap rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold transition-colors",
        active
          ? "bg-teal-700 text-white dark:bg-[#1D4140] dark:text-[#75D4C5]"
          : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]",
      )}
    >
      {label}
    </button>
  );
}

export default function Arch2DStatusBar(props: Arch2DStatusBarProps) {
  const [x, y] = props.cursorWorld ?? [0, 0];
  return (
    <footer
      data-testid="arch-2d-status-bar"
      className="flex h-8 shrink-0 items-center justify-between gap-2 overflow-x-auto border-t border-slate-200 bg-white px-2 text-[10.5px] text-slate-700 select-none dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
    >
      <div className="flex shrink-0 items-center gap-1">
        <span
          data-testid="arch-2d-coord-readout"
          className="min-w-[116px] shrink-0 whitespace-nowrap rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-800 tabular-nums dark:bg-[#18191C] dark:text-[#F1F2F4]"
        >
          {x.toFixed(3)}, {y.toFixed(3)} m
        </span>
        <StatusChip label="SNAP" active={props.snapEnabled} onClick={props.onToggleSnap} title="Grid Snap" />
        <StatusChip label="GRID" active={props.gridEnabled} onClick={props.onToggleGrid} title="Show Drafting Grid" />
        <StatusChip label="ORTHO" active={props.orthoEnabled} onClick={props.onToggleOrtho} title="Orthogonal Lock (F8)" />
        <StatusChip label="POLAR" active={props.polarEnabled} onClick={props.onTogglePolar} title="Polar Angle Tracking (45°)" />
        <StatusChip label="OSNAP" active={props.osnapEnabled} onClick={props.onToggleOsnap} title="Object Snap" />
        <StatusChip label="LWT" active={props.lwtEnabled} onClick={props.onToggleLwt} title="ISO 128-20 Lineweights" />
        <StatusChip label="ADA" active={props.adaEnabled} onClick={props.onToggleAda} title="ADA 1500 mm Turning Circles" />
        <StatusChip label="EGRESS" active={props.egressEnabled} onClick={props.onToggleEgress} title="Shortest Egress Path" />
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        {props.advancedMode && (
          <select
            aria-label="CTB Plot Style"
            value={props.ctbTable}
            onChange={(e) => props.onChangeCtb(e.target.value)}
            className="shrink-0 cursor-pointer whitespace-nowrap rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB]"
          >
            <option value="monochrome.ctb">monochrome.ctb</option>
            <option value="grayscale.ctb">grayscale.ctb</option>
            <option value="xref-screened-50.ctb">xref-screened-50.ctb</option>
            <option value="presentation-color.ctb">presentation-color.ctb</option>
          </select>
        )}

        <select
          aria-label="Annotative Scale"
          value={props.scaleLabel}
          onChange={(e) => props.onChangeScale(e.target.value)}
          className="shrink-0 cursor-pointer whitespace-nowrap rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB]"
        >
          {["1:20", "1:50", "1:100", "1:200", "1:500"].map((sc) => (
            <option key={sc} value={sc}>
              {sc}
            </option>
          ))}
        </select>

        <button
          type="button"
          data-testid="arch-2d-theme-toggle"
          aria-pressed={props.whiteSheetPreview ?? !props.darkMode}
          onClick={props.onToggleDarkMode}
          className={cn(
            "inline-flex shrink-0 cursor-pointer whitespace-nowrap items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold transition-colors",
            props.whiteSheetPreview
              ? "border-[#75D4C5] bg-[#1D4140] text-[#75D4C5]"
              : props.darkMode
                ? "border-[#4A505A] bg-[#18191C] text-[#F1F2F4] hover:border-[#75D4C5] hover:text-[#75D4C5]"
                : "border-slate-200 bg-slate-50 text-slate-800 hover:bg-teal-50 hover:text-teal-800 dark:border-[#4A505A] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:bg-[#1D4140] dark:hover:text-[#75D4C5]",
          )}
        >
          {props.whiteSheetPreview ? (
            <FileText className="size-3 shrink-0" />
          ) : props.darkMode ? (
            <Moon className="size-3 shrink-0" />
          ) : (
            <Sun className="size-3 shrink-0" />
          )}
          <span>
            {props.whiteSheetPreview
              ? "White Sheet Preview"
              : props.darkMode
                ? "White Sheet"
                : "Print Light"}
          </span>
        </button>
      </div>
    </footer>
  );
}
