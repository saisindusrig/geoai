"use client";

import { useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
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

const FLOOD_OFFSETS = [0, 3, 5.5] as const;

const toolButtonClassName = "flex min-h-10 flex-col items-center justify-center gap-0.5 rounded-md border border-border bg-background-secondary px-1 py-1 text-[10px] font-medium text-foreground-secondary hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary";

function formatOffset(offset: number) {
  return `${offset > 0 ? "+" : ""}${offset.toFixed(1)} m`;
}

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

  const { open, toggle, dismiss, panelProps, triggerProps } = useWorkspacePanel("simulation", true);
  const [activeTab, setActiveTab] = useState<SimTabId>("4d");


  const stage = STAGE_INFO[constructionPhaseIndex] ?? STAGE_INFO[5];
  const sequenceActive = simMode === "4d";
  const sequencePlaying = sequenceActive && isPlaying4D;
  const sequenceComplete = sequenceActive && stage.index === STAGE_INFO.length - 1;
  const active = simMode !== "none" || floodEnabled || gradingPreviewEnabled;
  const selectStage = (index: number) => {
    if (!sequenceActive) setSimMode("4d");
    setIsPlaying4D(false);
    setConstructionPhaseIndex(index);
  };
  const togglePlayback = () => {
    if (sequencePlaying) {
      setIsPlaying4D(false);
      return;
    }
    if (!sequenceActive) setSimMode("4d");
    if (!sequenceActive || sequenceComplete) setConstructionPhaseIndex(0);
    setIsPlaying4D(true);
  };

  const freeboardBadge = resolveFreeboardBadge(
    floodFreeboardStatus?.freeboardM ?? null,
    floodFreeboardStatus?.waterElevationM,
  );

  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const card = open ? (
    <div
      {...panelProps}
      role="dialog"
      aria-label="Engineering Simulators"
      data-workspace-popup="simulation"
      className={cn(
        "workspace-viewport-panel pointer-events-auto w-[296px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95",
        !dockCardSlot && (placement === "top" ? "absolute bottom-10 left-0 z-50" : "absolute top-10 left-0 z-50"),
      )}
    >
            <div className="workspace-viewport-panel-title mb-2 flex items-center justify-between border-b border-border pb-2">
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
                  onClick={dismiss}
                  aria-label="Close simulation controls"
                  className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              </div>
            </div>

            <div role="group" aria-label="Simulator" className="mb-2 grid grid-cols-3 gap-1.5">
              {([
                ["4d", "4D Sequence", Clapperboard],
                ["flood", "Flood HFL", Waves],
                ["grading", "Cut & Fill", Mountain],
              ] as const).map(([mode, label, Icon]) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={activeTab === mode}
                  onClick={() => setActiveTab(mode)}
                  className={toolButtonClassName}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>

            {activeTab === "4d" && (
              <section aria-label="Construction sequence" className="space-y-2 border-t border-border pt-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-[11px] font-semibold">{stage.label}</h3>
                    <p className="text-[10px] text-muted-foreground">{stage.detail}</p>
                  </div>
                  <span className="shrink-0 rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary">{stage.boqPct}% BOQ</span>
                </div>
                <input
                  type="range"
                  aria-label="4D Construction Stage"
                  aria-valuetext={stage.label}
                  min={0}
                  max={STAGE_INFO.length - 1}
                  step={1}
                  value={stage.index}
                  onChange={(event) => selectStage(Number(event.target.value))}
                  className="h-4 w-full cursor-pointer accent-primary"
                />
                <div role="group" aria-label="Jump to construction stage" className="grid grid-cols-6 gap-1">
                  {STAGE_INFO.map(({ index, label }) => (
                    <button
                      key={index}
                      type="button"
                      aria-label={label}
                      aria-pressed={stage.index === index}
                      title={label}
                      onClick={() => selectStage(index)}
                      className="min-h-6 rounded border border-border bg-background-secondary font-mono text-[10px] text-muted-foreground hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:font-semibold aria-pressed:text-primary"
                    >
                      {index}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={togglePlayback}
                    className="flex min-h-8 flex-1 items-center justify-center gap-1.5 rounded-md bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                  >
                    {sequencePlaying ? <Pause className="size-3.5" aria-hidden="true" /> : <Play className="size-3.5" aria-hidden="true" />}
                    {sequencePlaying ? "Pause 4D" : !sequenceActive ? "Start 4D Sequence" : sequenceComplete ? "Replay 4D" : "Resume 4D"}
                  </button>
                  {sequenceActive && (
                    <button type="button" onClick={resetSimulation} className="min-h-8 rounded-md border border-border px-2.5 text-[11px] font-medium hover:bg-muted">
                      Exit 4D
                    </button>
                  )}
                </div>
              </section>
            )}

            {activeTab === "flood" && (
              <section aria-label="Flood preview" className="space-y-2 border-t border-border pt-2">
                <label className="flex cursor-pointer items-center justify-between text-[11px] font-semibold">
                  <span>Show flood water</span>
                  <input type="checkbox" className="environment-switch" checked={floodEnabled} onChange={(event) => setFloodEnabled(event.target.checked)} />
                </label>
                <label className="block">
                  <span className="flex justify-between text-[11px]">
                    <span className="font-medium">Water level offset</span>
                    <span className="font-mono text-primary">{formatOffset(floodOffsetM)}</span>
                  </span>
                  <input
                    type="range"
                    aria-label="Flood Water Level Offset"
                    aria-valuetext={formatOffset(floodOffsetM)}
                    min={-1}
                    max={10}
                    step={0.1}
                    value={floodOffsetM}
                    onChange={(event) => {
                      if (!floodEnabled) setFloodEnabled(true);
                      setFloodOffsetM(Number(event.target.value));
                    }}
                    className="h-5 w-full cursor-pointer accent-primary"
                  />
                </label>
                <div role="group" aria-label="Flood offset presets" className="grid grid-cols-3 gap-1.5">
                  {FLOOD_OFFSETS.map((offset) => (
                    <button
                      key={offset}
                      type="button"
                      aria-pressed={floodEnabled && Math.abs(floodOffsetM - offset) < 0.05}
                      onClick={() => {
                        setFloodEnabled(true);
                        setFloodOffsetM(offset);
                      }}
                      className="min-h-7 rounded-md border border-border bg-background-secondary text-[11px] font-medium hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary"
                    >
                      {formatOffset(offset)}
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
                        "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#86EFAC]",
                      freeboardBadge.tone === "warning" &&
                        "border-amber-200 bg-amber-50 text-amber-800 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FCD581]",
                      freeboardBadge.tone === "danger" &&
                        "border-red-200 bg-red-50 text-red-700 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]",
                      freeboardBadge.tone === "neutral" &&
                        "border-sky-200 bg-sky-50 text-sky-800 dark:border-[#7DD3FC]/40 dark:bg-[#1A2F3D] dark:text-[#7DD3FC]"
                    )}
                  >
                    <Droplets className="size-3.5 shrink-0" />
                    <span>{freeboardBadge.text}</span>
                  </div>
                )}
              </section>
            )}

            {activeTab === "grading" && (
              <section aria-label="Grading preview" className="space-y-2 border-t border-border pt-2">
                <label className="flex cursor-pointer items-center justify-between text-[11px] font-semibold">
                  <span>Show grading preview</span>
                  <input type="checkbox" className="environment-switch" checked={gradingPreviewEnabled} onChange={(event) => setGradingPreviewEnabled(event.target.checked)} />
                </label>

                <div>
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <label htmlFor="grading-datum-offset" className="font-medium">Target datum offset</label>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-primary">{formatOffset(targetDatumOffsetM)}</span>
                      {Math.abs(targetDatumOffsetM) > 0.05 && (
                        <button
                          type="button"
                          onClick={() => setTargetDatumOffsetM(0)}
                          aria-label="Reset datum offset to zero"
                          className="text-[10px] font-medium text-primary hover:underline"
                        >
                          Zero
                        </button>
                      )}
                    </div>
                  </div>
                  <input
                    id="grading-datum-offset"
                    type="range"
                    aria-label="Target Grading Datum Offset"
                    aria-valuetext={formatOffset(targetDatumOffsetM)}
                    min={-6}
                    max={6}
                    step={0.1}
                    value={targetDatumOffsetM}
                    onChange={(event) => {
                      if (!gradingPreviewEnabled) setGradingPreviewEnabled(true);
                      setTargetDatumOffsetM(Number(event.target.value));
                    }}
                    className="h-5 w-full cursor-pointer accent-primary"
                  />
                  <div aria-hidden="true" className="flex justify-between text-[10px] text-muted-foreground">
                    <span>More cut</span>
                    <span>More fill</span>
                  </div>
                </div>

                <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px]">
                  <span className="font-medium">Cut / Fill heatmap</span>
                  <input type="checkbox" className="environment-switch" checked={showCutFillHeatmap} onChange={(event) => setShowCutFillHeatmap(event.target.checked)} />
                </label>

                {gradingPreviewEnabled && gradingMetrics && (
                  <div
                    role="status"
                    aria-label="Earthwork Cut Fill Balance"
                    className="grid grid-cols-3 gap-1.5 rounded-lg border border-border bg-muted/30 p-2 text-center"
                  >
                    <div>
                      <div className="text-[9px] font-semibold uppercase text-rose-600 dark:text-[#F87171]">Cut</div>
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

                {gradingPreviewEnabled && showCutFillHeatmap && (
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
              </section>
            )}
          </div>
  ) : null;

  return (
    <>
      <div className="relative flex items-center">
        <button
          type="button"
          {...triggerProps}
          onClick={toggle}
          aria-label="Simulators"
          title="Engineering Simulators"
          className={cn(
            "workspace-dock-panel-trigger relative flex size-7 items-center justify-center rounded-lg border transition-colors",
            active || open
              ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e] dark:border-white/45 dark:bg-white/12 dark:text-white"
              : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-white/60 dark:hover:bg-white/10 dark:hover:text-white"
          )}
        >
          <Clapperboard className="size-3.5 shrink-0" aria-hidden="true" />
          <span className="workspace-dock-trigger-label hidden">Simulators</span>
          {active && (
            <span className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-[#0f766e] dark:bg-white" />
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
                "border-emerald-300 bg-emerald-950/90 text-emerald-200 dark:border-[#4ADE80]/50",
              freeboardBadge.tone === "warning" &&
                "border-amber-300 bg-amber-950/90 text-amber-200 dark:border-[#F5B94A]/50",
              freeboardBadge.tone === "danger" && "border-red-400 bg-red-950/90 text-red-200",
              freeboardBadge.tone === "neutral" && "border-sky-300 bg-slate-900/90 text-sky-200 dark:border-[#7DD3FC]/50"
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
