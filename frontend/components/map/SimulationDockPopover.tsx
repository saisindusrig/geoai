"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  Clapperboard,
  Droplets,
  Mountain,
  Pause,
  Play,
  RotateCcw,
  Waves,
  X,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

interface SimulationDockPopoverProps {
  hasPath?: boolean;
  placement?: "bottom" | "top";
}

type SimTabId = "4d" | "flood" | "grading";

const STAGE_INFO: Array<{
  index: number;
  label: string;
  detail: string;
  boqPct: number;
}> = [
  { index: 0, label: "Stage 0 · Cleared Site", detail: "Excavated footprint & setting out", boqPct: 0 },
  { index: 1, label: "Stage 1 · Subsurface & Foundation", detail: "Piles, pile caps, footings & abutments", boqPct: 22 },
  { index: 2, label: "Stage 2 · Primary Structural Core", detail: "Piers, columns, girders & beams", boqPct: 54 },
  { index: 3, label: "Stage 3 · Internal Structural Detail", detail: "Rebar cages, PT ducts & gusset plates", boqPct: 68 },
  { index: 4, label: "Stage 4 · Decks & Slabs", detail: "Bridge decks, floor slabs & stairs", boqPct: 86 },
  { index: 5, label: "Stage 5 · Envelope & Finishes", detail: "Barriers, asphalt, cladding & MEP", boqPct: 100 },
];

const FLOOD_PRESETS: Array<{ label: string; offsetM: number }> = [
  { label: "Normal Flow", offsetM: 0.0 },
  { label: "50-Yr Flood +3.0 m", offsetM: 3.0 },
  { label: "100-Yr HFL +5.5 m", offsetM: 5.5 },
];

export function resolveFreeboardBadge(freeboardM: number | null, waterElevationM?: number) {
  if (freeboardM === null || !Number.isFinite(freeboardM)) {
    return {
      tone: "neutral" as const,
      text:
        typeof waterElevationM === "number"
          ? `Water Elev: ${waterElevationM.toFixed(2)} m (Site Datum)`
          : "Water Surface Active",
    };
  }
  if (freeboardM < 0) {
    return {
      tone: "danger" as const,
      text: `DECK SUBMERGED (-${Math.abs(freeboardM).toFixed(2)} m)`,
    };
  }
  if (freeboardM < 1.5) {
    return {
      tone: "warning" as const,
      text: `Freeboard: +${freeboardM.toFixed(2)} m (Low Clearance Warning)`,
    };
  }
  return {
    tone: "safe" as const,
    text: `Freeboard: +${freeboardM.toFixed(2)} m (Safe ≥ 1.5 m)`,
  };
}

export default function SimulationDockPopover({
  placement = "bottom",
}: SimulationDockPopoverProps) {
  const simMode = useProjectStore((s) => s.simMode);
  const setSimMode = useProjectStore((s) => s.setSimMode);
  const constructionPhaseIndex = useProjectStore((s) => s.constructionPhaseIndex);
  const setConstructionPhaseIndex = useProjectStore((s) => s.setConstructionPhaseIndex);
  const isPlaying4D = useProjectStore((s) => s.isPlaying4D);
  const setIsPlaying4D = useProjectStore((s) => s.setIsPlaying4D);
  const resetSimulation = useProjectStore((s) => s.resetSimulation);

  const floodEnabled = useProjectStore((s) => s.floodEnabled);
  const setFloodEnabled = useProjectStore((s) => s.setFloodEnabled);
  const floodOffsetM = useProjectStore((s) => s.floodOffsetM);
  const setFloodOffsetM = useProjectStore((s) => s.setFloodOffsetM);
  const floodFreeboardStatus = useProjectStore((s) => s.floodFreeboardStatus);

  const gradingPreviewEnabled = useProjectStore((s) => s.gradingPreviewEnabled);
  const setGradingPreviewEnabled = useProjectStore((s) => s.setGradingPreviewEnabled);
  const targetDatumOffsetM = useProjectStore((s) => s.targetDatumOffsetM);
  const setTargetDatumOffsetM = useProjectStore((s) => s.setTargetDatumOffsetM);
  const showCutFillHeatmap = useProjectStore((s) => s.showCutFillHeatmap);
  const setShowCutFillHeatmap = useProjectStore((s) => s.setShowCutFillHeatmap);
  const gradingMetrics = useProjectStore((s) => s.gradingMetrics);

  const [open, setOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<SimTabId>("4d");

  useEffect(() => {
    const onOtherOpen = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      if (detail !== "simulation") setOpen(false);
    };
    window.addEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    return () => {
      window.removeEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    };
  }, []);

  const stage = STAGE_INFO[constructionPhaseIndex] ?? STAGE_INFO[5];
  const active = simMode !== "none" || floodEnabled || gradingPreviewEnabled;
  const freeboardBadge = resolveFreeboardBadge(
    floodFreeboardStatus?.freeboardM ?? null,
    floodFreeboardStatus?.waterElevationM,
  );

  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const card = open ? (
    <div
      role="dialog"
      aria-label="4D Sequencing & Simulators"
      className={cn(
        "pointer-events-auto w-[316px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md",
        !dockCardSlot && (placement === "top" ? "absolute bottom-10 left-0 z-50" : "absolute top-10 left-0 z-50"),
      )}
    >
            <div className="mb-2 flex items-center justify-between border-b border-border pb-2">
              <div className="flex items-center gap-1.5">
                <Clapperboard className="size-3.5 text-primary" />
                <span className="text-xs font-semibold text-foreground">
                  Engineering Simulators
                </span>
              </div>
              <div className="flex items-center gap-1">
                {active && (
                  <button
                    type="button"
                    onClick={() => {
                      resetSimulation();
                      setFloodEnabled(false);
                      setGradingPreviewEnabled(false);
                    }}
                    aria-label="Reset simulation"
                    className="rounded px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    <RotateCcw className="inline size-3" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close simulation controls"
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              </div>
            </div>

            {/* Simulator Tabs */}
            <div className="mb-2 grid grid-cols-3 gap-1 rounded-lg bg-muted/70 p-0.5">
              <button
                type="button"
                onClick={() => setActiveTab("4d")}
                className={cn(
                  "rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
                  activeTab === "4d"
                    ? "bg-white text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                4D Sequence
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("flood")}
                className={cn(
                  "rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
                  activeTab === "flood"
                    ? "bg-white text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                Flood HFL
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("grading")}
                className={cn(
                  "rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
                  activeTab === "grading"
                    ? "bg-white text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                Cut &amp; Fill
              </button>
            </div>

            {/* TAB 1: 4D Construction Sequencing & Driver-Eye Fly-Through */}
            {activeTab === "4d" && (
              <div className="space-y-3">
                <div className="rounded-lg border border-border bg-muted/30 p-2.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                      4D Construction Sequencing
                    </span>
                    <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary">
                      {stage.boqPct}% BOQ
                    </span>
                  </div>

                  <div>
                    <div className="text-[11px] font-semibold text-foreground">{stage.label}</div>
                    <div className="text-[10px] text-muted-foreground">{stage.detail}</div>
                  </div>

                  <input
                    type="range"
                    aria-label="4D Construction Stage"
                    min={0}
                    max={5}
                    step={1}
                    value={constructionPhaseIndex}
                    onChange={(e) => {
                      if (simMode !== "4d") setSimMode("4d");
                      setIsPlaying4D(false);
                      setConstructionPhaseIndex(Number(e.target.value));
                    }}
                    className="h-1.5 w-full cursor-pointer accent-primary"
                  />

                  <div className="flex items-center justify-between font-mono text-[9px] text-muted-foreground">
                    {STAGE_INFO.map((s) => (
                      <button
                        key={s.index}
                        type="button"
                        onClick={() => {
                          if (simMode !== "4d") setSimMode("4d");
                          setIsPlaying4D(false);
                          setConstructionPhaseIndex(s.index);
                        }}
                        className={cn(
                          "rounded px-1 py-0.5",
                          constructionPhaseIndex === s.index && simMode === "4d"
                            ? "bg-primary text-primary-foreground font-semibold"
                            : "hover:text-foreground"
                        )}
                      >
                        S{s.index}
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-1.5 pt-0.5">
                    <button
                      type="button"
                      onClick={() => {
                        if (simMode !== "4d") {
                          setSimMode("4d");
                          setConstructionPhaseIndex(0);
                          setIsPlaying4D(true);
                        } else {
                          setIsPlaying4D(!isPlaying4D);
                        }
                      }}
                      className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-primary px-2.5 py-1.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                    >
                      {simMode === "4d" && isPlaying4D ? (
                        <>
                          <Pause className="size-3" />
                          <span>Pause 4D</span>
                        </>
                      ) : (
                        <>
                          <Play className="size-3" />
                          <span>{simMode === "4d" ? "Play 4D" : "Start 4D Sequence"}</span>
                        </>
                      )}
                    </button>
                    {simMode === "4d" && (
                      <button
                        type="button"
                        onClick={resetSimulation}
                        className="rounded-lg border border-border bg-white px-2.5 py-1.5 text-[11px] font-medium text-foreground hover:bg-muted"
                      >
                        Exit 4D
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* TAB 2: Flood & High-Water Level (HFL) Simulator */}
            {activeTab === "flood" && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    <Waves className="size-3" />
                    <span>Flood &amp; High-Water Level (HFL)</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setFloodEnabled(!floodEnabled)}
                    className={cn(
                      "rounded-lg border px-2 py-0.5 text-[10px] font-medium transition-colors",
                      floodEnabled
                        ? "border-sky-600 bg-sky-600 text-white"
                        : "border-border bg-white text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {floodEnabled ? "Water On" : "Water Off"}
                  </button>
                </div>

                <label className="block space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-medium text-foreground">Water Level Offset</span>
                    <span className="font-mono text-[10px] text-foreground">
                      {floodOffsetM >= 0 ? `+${floodOffsetM.toFixed(1)}` : floodOffsetM.toFixed(1)} m
                    </span>
                  </div>
                  <input
                    type="range"
                    aria-label="Flood Water Level Offset"
                    min={-1}
                    max={10}
                    step={0.1}
                    value={floodOffsetM}
                    onChange={(e) => {
                      if (!floodEnabled) setFloodEnabled(true);
                      setFloodOffsetM(Number(e.target.value));
                    }}
                    className="h-1.5 w-full cursor-pointer accent-sky-600"
                  />
                  <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                    <span>-1.0 m</span>
                    <span>+10.0 m</span>
                  </div>
                </label>

                <div className="grid grid-cols-3 gap-1">
                  {FLOOD_PRESETS.map((preset) => (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => {
                        setFloodEnabled(true);
                        setFloodOffsetM(preset.offsetM);
                      }}
                      className={cn(
                        "rounded-lg border px-1.5 py-1.5 text-[10px] font-medium transition-colors",
                        floodEnabled && Math.abs(floodOffsetM - preset.offsetM) < 0.05
                          ? "border-sky-500/40 bg-sky-500/15 text-sky-700"
                          : "border-border bg-white text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>

                {floodEnabled && (
                  <div
                    role="status"
                    aria-label="Bridge Freeboard Status"
                    className={cn(
                      "flex items-center gap-1.5 rounded-lg border px-2.5 py-2 text-[11px] font-semibold",
                      freeboardBadge.tone === "safe" &&
                        "border-emerald-200 bg-emerald-50 text-emerald-700",
                      freeboardBadge.tone === "warning" &&
                        "border-amber-200 bg-amber-50 text-amber-800",
                      freeboardBadge.tone === "danger" &&
                        "border-red-200 bg-red-50 text-red-700",
                      freeboardBadge.tone === "neutral" &&
                        "border-sky-200 bg-sky-50 text-sky-800"
                    )}
                  >
                    <Droplets className="size-3.5 shrink-0" />
                    <span>{freeboardBadge.text}</span>
                  </div>
                )}
              </div>
            )}

            {/* TAB 3: 3D Earthwork Cut & Fill Grading Preview */}
            {activeTab === "grading" && (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    <Mountain className="size-3" />
                    <span>3D Earthwork Cut &amp; Fill</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setGradingPreviewEnabled(!gradingPreviewEnabled)}
                    className={cn(
                      "rounded-lg border px-2 py-0.5 text-[10px] font-medium transition-colors",
                      gradingPreviewEnabled
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-white text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {gradingPreviewEnabled ? "Grading On" : "Grading Off"}
                  </button>
                </div>

                <label className="block space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-medium text-foreground">Target Datum Offset</span>
                    <span className="flex items-center gap-1.5">
                      {Math.abs(targetDatumOffsetM) > 0.05 && (
                        <button
                          type="button"
                          onClick={() => setTargetDatumOffsetM(0)}
                          className="text-[10px] font-medium text-primary hover:underline"
                        >
                          0.0 m
                        </button>
                      )}
                      <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-foreground">
                        {targetDatumOffsetM >= 0
                          ? `+${targetDatumOffsetM.toFixed(1)}`
                          : targetDatumOffsetM.toFixed(1)}{" "}
                        m
                      </span>
                    </span>
                  </div>
                  <input
                    type="range"
                    aria-label="Target Grading Datum Offset"
                    min={-6}
                    max={6}
                    step={0.1}
                    value={targetDatumOffsetM}
                    onChange={(e) => {
                      if (!gradingPreviewEnabled) setGradingPreviewEnabled(true);
                      setTargetDatumOffsetM(Number(e.target.value));
                    }}
                    className="h-1.5 w-full cursor-pointer accent-primary"
                  />
                  <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                    <span>-6.0 m (Cut)</span>
                    <span>+6.0 m (Fill)</span>
                  </div>
                </label>

                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/30 px-2.5 py-1.5">
                  <span className="text-[11px] font-medium text-foreground">
                    Cut / Fill Heatmap
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowCutFillHeatmap(!showCutFillHeatmap)}
                    className={cn(
                      "rounded-lg border px-2 py-0.5 text-[10px] font-medium transition-colors",
                      showCutFillHeatmap
                        ? "border-primary/30 bg-primary/15 text-primary"
                        : "border-border bg-white text-muted-foreground"
                    )}
                  >
                    {showCutFillHeatmap ? "On" : "Off"}
                  </button>
                </div>

                {gradingPreviewEnabled && gradingMetrics && (
                  <div
                    role="status"
                    aria-label="Earthwork Cut Fill Balance"
                    className="grid grid-cols-3 gap-1.5 rounded-lg border border-border bg-muted/30 p-2 text-center"
                  >
                    <div>
                      <div className="text-[9px] font-semibold uppercase text-rose-600">Cut</div>
                      <div className="font-mono text-[11px] font-semibold text-foreground">
                        {Math.round(gradingMetrics.cutM3).toLocaleString()} m³
                      </div>
                    </div>
                    <div>
                      <div className="text-[9px] font-semibold uppercase text-teal-600">Fill</div>
                      <div className="font-mono text-[11px] font-semibold text-foreground">
                        {Math.round(gradingMetrics.fillM3).toLocaleString()} m³
                      </div>
                    </div>
                    <div>
                      <div className="text-[9px] font-semibold uppercase text-muted-foreground">
                        Net Balance
                      </div>
                      <div className="font-mono text-[11px] font-semibold text-foreground">
                        {gradingMetrics.netBalanceM3 >= 0 ? "+" : ""}
                        {Math.round(gradingMetrics.netBalanceM3).toLocaleString()} m³
                      </div>
                    </div>
                  </div>
                )}

                {showCutFillHeatmap && (
                  <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <span className="inline-block size-2 rounded-full bg-rose-500" /> Cut
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="inline-block size-2 rounded-full bg-stone-300" /> 0 m
                    </span>
                    <span className="flex items-center gap-1">
                      <span className="inline-block size-2 rounded-full bg-teal-500" /> Fill
                    </span>
                  </div>
                )}
              </div>
            )}

          </div>
  ) : null;

  return (
    <>
      <div className="relative flex items-center">
        <button
          type="button"
          onClick={() => {
            const next = !open;
            setOpen(next);
            if (next) {
              window.dispatchEvent(
                new CustomEvent("geoai:commandbar-popover-open", { detail: "simulation" }),
              );
            }
          }}
          aria-label="4D Sequencing"
          aria-expanded={open}
          title="4D Sequencing, Flood HFL & Cut/Fill Grading"
          className={cn(
            "relative flex size-7 items-center justify-center rounded-lg border transition-colors",
            active || open
              ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e]"
              : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e]"
          )}
        >
          <Clapperboard className="size-3.5" />
          {active && (
            <span className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-[#0f766e]" />
          )}
        </button>

        {card && (dockCardSlot ? createPortal(card, dockCardSlot) : card)}
      </div>

      {/* Floating Bridge Freeboard / Flood HFL HUD when water is active */}
      {typeof document !== "undefined" &&
        floodEnabled &&
        createPortal(
          <div
            role="status"
            aria-label="Flood HFL Clearance HUD"
            className={cn(
              "pointer-events-auto fixed bottom-14 left-1/2 z-40 flex -translate-x-1/2 items-center gap-2.5 rounded-full border px-4 py-1.5 text-xs font-semibold shadow-xl backdrop-blur-md",
              freeboardBadge.tone === "safe" &&
                "border-emerald-300 bg-emerald-950/90 text-emerald-200",
              freeboardBadge.tone === "warning" &&
                "border-amber-300 bg-amber-950/90 text-amber-200",
              freeboardBadge.tone === "danger" && "border-red-400 bg-red-950/90 text-red-200",
              freeboardBadge.tone === "neutral" && "border-sky-300 bg-slate-900/90 text-sky-200"
            )}
          >
            <Waves className="size-3.5" />
            <span>{freeboardBadge.text}</span>
            <button
              type="button"
              onClick={() => setFloodEnabled(false)}
              className="rounded-lg bg-white/10 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-white/20"
            >
              Hide Water
            </button>
          </div>,
          document.body,
        )}
    </>
  );
}
