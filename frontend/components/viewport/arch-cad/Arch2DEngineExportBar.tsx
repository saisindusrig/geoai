"use client";

import { useState } from "react";
import {
  Check,
  CheckCircle2,
  Cpu,
  Crosshair,
  Download,
  FilePlus2,
  FolderOpen,
  Layers,
  Lock,
  Maximize2,
  Redo2,
  Save,
  SlidersHorizontal,
  Undo2,
  Upload,
  XCircle,
} from "lucide-react";
import type { CadSheetSpec } from "@/lib/arch-cad-kernel";
import type { Cad2DEngineInfo } from "@/lib/cad2d-api";
import { getDesktopCad2DBridge } from "@/lib/cad2d-api";
import type { StudioId } from "@/lib/site-assistant";
import { cn } from "@/lib/utils";

export interface Arch2DEngineExportBarProps {
  studioId?: StudioId;
  sheets: readonly CadSheetSpec[];
  activeSheetId: string;
  wasmActive: boolean;
  onSelectSheet: (sheetId: string) => void;
  onToggleWasm: () => void;
  onAddSheet: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onZoomFit?: () => void;
  onCheckpoint: () => void;
  onImportFile: (file: File) => void;
  onExportFormat: (ext: "dxf" | "pdf" | "svg" | "png" | "dwg" | "fcstd" | "zip", publish?: boolean) => void;
  engines: readonly Cad2DEngineInfo[];
  dirty: boolean;
  busy: boolean;
  cadEtag: string;
  journalSeq: number;
  ctbTable?: string;
  enginePopoverMessage?: string | null;
  lastExportId?: string | null;
  onOpenExportInLocalCad?: () => void;
  onOpenUnderlayCal?: () => void;
}

export default function Arch2DEngineExportBar(props: Arch2DEngineExportBarProps) {
  const [showExportMenu, setShowExportMenu] = useState(false);
  const [showAdvancedCad, setShowAdvancedCad] = useState(false);
  const desktopBridge = getDesktopCad2DBridge();

  const availableByoCount = props.engines.filter((e) => !e.builtin && e.available).length;
  const advancedOpen = showAdvancedCad || Boolean(props.enginePopoverMessage);

  return (
    <header
      data-testid="arch-2d-sheet-bar"
      className="relative flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] dark:border-[#383C44] dark:bg-[#18191C]"
    >
      {/* Sheet Tabs */}
      <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="CAD Sheet Tabs">
        {props.sheets.map((s) => {
          const active = !props.wasmActive && s.sheet_id === props.activeSheetId;
          return (
            <button
              key={s.sheet_id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => props.onSelectSheet(s.sheet_id)}
              className={cn(
                "inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors duration-150",
                active
                  ? "bg-teal-700 text-white shadow-xs dark:bg-white dark:text-[#18191C]"
                  : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-teal-50 hover:text-teal-800 dark:bg-[#25272B] dark:text-[#D1D5DB] dark:ring-[#383C44] dark:hover:bg-white/10 dark:hover:text-white",
              )}
            >
              <span>{s.title}</span>
              {s.frozen && <Lock className="size-3 shrink-0" aria-label="Frozen sheet" />}
            </button>
          );
        })}

        <button
          type="button"
          onClick={props.onAddSheet}
          title="Add Sheet"
          className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-dashed border-slate-300 bg-white px-1.5 py-1 text-[10.5px] font-medium text-slate-600 transition-colors duration-150 hover:border-teal-400 hover:text-teal-800 dark:border-[#4A505A] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:text-white"
        >
          <FilePlus2 className="size-3" />
          <span>+ Sheet</span>
        </button>
      </div>

      {/* Actions, Import, Checkpoint, Export & Advanced CAD Popover */}
      <div className="flex flex-wrap items-center gap-1">
        <button
          type="button"
          aria-label="CAD Undo"
          disabled={props.busy}
          onClick={props.onUndo}
          className="cursor-pointer rounded border border-slate-200 bg-white p-1 text-slate-700 transition-colors duration-150 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
        >
          <Undo2 className="size-3.5" />
        </button>
        <button
          type="button"
          aria-label="CAD Redo"
          disabled={props.busy}
          onClick={props.onRedo}
          className="cursor-pointer rounded border border-slate-200 bg-white p-1 text-slate-700 transition-colors duration-150 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
        >
          <Redo2 className="size-3.5" />
        </button>
        {props.onZoomFit && (
          <button
            type="button"
            data-testid="arch-2d-zoom-fit-btn"
            aria-label="Zoom to Fit Sheet"
            title="Zoom to Fit Sheet (ZE)"
            onClick={props.onZoomFit}
            className="cursor-pointer rounded border border-slate-200 bg-white p-1 text-slate-700 transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
          >
            <Maximize2 className="size-3.5" />
          </button>
        )}

        <button
          type="button"
          aria-label="Checkpoint 2D Revision"
          disabled={props.busy}
          onClick={props.onCheckpoint}
          className={cn(
            "inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50",
            props.dirty
              ? "border-teal-700 bg-teal-700 text-white hover:bg-teal-800 dark:border-white dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              : "border-slate-200 bg-white text-slate-700 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white",
          )}
        >
          <Save className="size-3" />
          <span>{props.dirty ? "Save Checkpoint*" : "Checkpoint"}</span>
        </button>

        <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 transition-colors duration-150 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]">
          <Upload className="size-3" />
          <span>Import</span>
          <input
            type="file"
            accept=".dxf,.pdf,.png,.jpg,.jpeg,.webp,.dwg"
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) props.onImportFile(file);
              e.currentTarget.value = "";
            }}
          />
        </label>

        {/* Export / Publish Dropdown */}
        <div className="relative">
          <button
            type="button"
            aria-expanded={showExportMenu}
            onClick={() => {
              setShowExportMenu((v) => !v);
              setShowAdvancedCad(false);
            }}
            className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
          >
            <Download className="size-3" />
            <span>Export / Publish</span>
          </button>

          {showExportMenu && (
            <div
              role="menu"
              aria-label="CAD 2D Export Menu"
              className="absolute right-0 top-full z-40 mt-1 w-60 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg dark:border-[#383C44] dark:bg-[#25272B]"
            >
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-[#94A3B8]">
                Built-in Drawing Exports
              </div>
              {(
                [
                  { ext: "dxf", label: "Export DXF (ezdxf)" },
                  { ext: "pdf", label: "Plot Vector PDF (ReportLab)" },
                  { ext: "svg", label: "Export Vector SVG" },
                  { ext: "zip", label: "Batch Publish Sheet Set (.zip)", publish: true },
                ] as const
              ).map((item) => (
                <button
                  key={item.ext}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowExportMenu(false);
                    props.onExportFormat(item.ext, "publish" in item ? item.publish : false);
                  }}
                  className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-[11px] text-slate-700 transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
                >
                  <span>{item.label}</span>
                  <Check className="size-3 text-emerald-700 dark:text-[#86EFAC]" aria-hidden="true" />
                </button>
              ))}

              <div className="my-1 border-t border-slate-200 dark:border-[#383C44]" />
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-[#94A3B8]">
                Optional Local CAD Formats
              </div>
              {(
                [
                  { ext: "dwg", label: "Export DWG (CADCraft/QCAD Pro)" },
                  { ext: "fcstd", label: "Export FreeCAD (.fcstd)" },
                  { ext: "png", label: "Export Raster PNG (LibreCAD/QCAD)" },
                ] as const
              ).map((item) => {
                const ready = props.engines.some((e) => e.available && e.supported_formats.includes(item.ext));
                return (
                  <button
                    key={item.ext}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setShowExportMenu(false);
                      props.onExportFormat(item.ext, false);
                    }}
                    className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-[11px] text-slate-700 transition-colors duration-150 hover:bg-slate-50 dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
                  >
                    <span>{item.label}</span>
                    <span className={cn("font-mono text-[10px]", ready ? "text-emerald-700 dark:text-[#86EFAC]" : "text-amber-600 dark:text-[#F5B94A]")}>
                      {ready ? "Ready" : "Local"}
                    </span>
                  </button>
                );
              })}

              {desktopBridge?.pickLocalTool && (
                <>
                  <div className="my-1 border-t border-slate-200 dark:border-[#383C44]" />
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setShowExportMenu(false);
                      void desktopBridge.pickLocalTool?.();
                    }}
                    className="flex w-full cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-left text-[11px] text-teal-800 transition-colors duration-150 hover:bg-teal-50 dark:text-white dark:hover:bg-white/10"
                  >
                    <FolderOpen className="size-3.5" />
                    <span>Configure Local CAD Tool…</span>
                  </button>
                </>
              )}
              {desktopBridge?.openExportedFile && props.lastExportId && props.onOpenExportInLocalCad && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowExportMenu(false);
                    props.onOpenExportInLocalCad?.();
                  }}
                  className="flex w-full cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-left text-[11px] font-medium text-teal-900 transition-colors duration-150 hover:bg-teal-50 dark:text-white dark:hover:bg-white/10"
                >
                  <FolderOpen className="size-3.5" />
                  <span>Open Export in Local CAD…</span>
                </button>
              )}
            </div>
          )}
        </div>

        {/* Collapsible Advanced CAD Popover (seq #, CAD ETag, WASM, CTB, BYO Engines, Underlay Cal) */}
        <div className="relative">
          <button
            type="button"
            data-testid="arch-2d-advanced-cad-btn"
            aria-expanded={advancedOpen}
            onClick={() => {
              setShowAdvancedCad((v) => !v);
              setShowExportMenu(false);
            }}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors duration-150",
              advancedOpen
                ? "border-teal-700 bg-teal-50 text-teal-900 dark:border-white dark:bg-white/12 dark:text-white"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]",
            )}
          >
            <SlidersHorizontal className="size-3 text-teal-700 dark:text-white" />
            <span>Advanced CAD</span>
          </button>

          {advancedOpen && (
            <div
              data-testid="arch-2d-advanced-cad-popover"
              className="absolute right-0 top-full z-40 mt-1 w-80 rounded-xl border border-slate-200 bg-white p-3 shadow-lg dark:border-[#383C44] dark:bg-[#25272B]"
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="text-[11px] font-semibold text-slate-900 dark:text-[#F1F2F4]">
                  Advanced CAD Diagnostics & Engines
                </span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-[#1E2024] dark:text-[#B8C0CC]">
                  seq #{props.journalSeq}
                </span>
              </div>

              <div className="mb-2 rounded-lg border border-slate-200 bg-slate-50 p-2 font-mono text-[10px] text-slate-600 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
                <div className="truncate" title={props.cadEtag}>
                  CAD ETag: {props.cadEtag}
                </div>
                <div>Plot Style: {props.ctbTable ?? "monochrome.ctb"}</div>
              </div>

              <div className="mb-2 flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  data-testid="arch-2d-wasm-tab"
                  aria-pressed={props.wasmActive}
                  onClick={props.onToggleWasm}
                  className={cn(
                    "inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-[10.5px] font-semibold transition-colors duration-150",
                    props.wasmActive
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]",
                  )}
                >
                  <Cpu className="size-3" />
                  <span>WASM DXF Worker</span>
                </button>

                {props.onOpenUnderlayCal && (
                  <button
                    type="button"
                    onClick={() => {
                      setShowAdvancedCad(false);
                      props.onOpenUnderlayCal?.();
                    }}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[10.5px] font-medium text-slate-700 transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
                  >
                    <Crosshair className="size-3 text-teal-700 dark:text-white" />
                    <span>Underlay Cal</span>
                  </button>
                )}
              </div>

              {props.enginePopoverMessage && (
                <div className="mb-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[10.5px] text-amber-900 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FDE68A]">
                  {props.enginePopoverMessage}
                </div>
              )}

              <div className="mb-1 flex items-center gap-1 text-[10.5px] font-semibold text-slate-700 dark:text-[#D1D5DB]">
                <Layers className="size-3 text-teal-700 dark:text-white" />
                <span>BYO Engines ({3 + availableByoCount} available)</span>
              </div>
              <div className="max-h-44 space-y-1.5 overflow-y-auto">
                {props.engines.map((eng) => (
                  <div
                    key={eng.engine_id}
                    className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50 p-1.5 text-[10.5px] dark:border-[#32363E] dark:bg-[#18191C]"
                  >
                    <div>
                      <div className="font-semibold text-slate-800 dark:text-[#F1F2F4]">{eng.label}</div>
                      <div className="text-[10px] text-slate-500 dark:text-[#B8C0CC]">
                        {eng.license} · {eng.supported_formats.join(", ") || "not installed"}
                      </div>
                    </div>
                    {eng.available ? (
                      <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-600 dark:text-[#4ADE80]" />
                    ) : (
                      <XCircle className="mt-0.5 size-3.5 shrink-0 text-slate-400 dark:text-[#94A3B8]" />
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
