"use client";

import { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Play, Plus, ShieldCheck, Sliders } from "lucide-react";
import {
  runStudioEngine,
  type StudioId,
  type StudioJurisdiction,
  type StudioRunPayload,
} from "@/lib/site-assistant";
import { addPipelineZone, fetchPipelineState, newCommandId } from "@/lib/project-events";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/utils";

const JURISDICTIONS: Array<{ id: StudioJurisdiction; label: string }> = [
  { id: "IN", label: "IN (IS / NBC)" },
  { id: "US", label: "US (IBC / AISC / ACI / ASHRAE)" },
  { id: "EU", label: "EU (Eurocodes)" },
  { id: "UK", label: "UK (BS EN)" },
];

type ParamField = {
  key: string;
  label: string;
  type: "number" | "select";
  step?: number | "any";
  min?: number;
  max?: number;
  options?: string[];
};

const STUDIO_FIELDS: Record<StudioId, ParamField[]> = {
  architecture: [
    { key: "floors", label: "Floors", type: "number", min: 1, max: 60, step: 1 },
    { key: "floor_height_m", label: "Floor height (m)", type: "number", min: 2.4, max: 24, step: "any" },
    { key: "footprint_width_m", label: "Width (m)", type: "number", min: 4, max: 400, step: "any" },
    { key: "footprint_depth_m", label: "Depth (m)", type: "number", min: 4, max: 400, step: "any" },
    { key: "wwr", label: "Window-to-wall ratio", type: "number", min: 0.05, max: 0.85, step: 0.05 },
    {
      key: "occupancy",
      label: "Occupancy",
      type: "select",
      options: ["office", "residential", "retail", "industrial", "hospitality"],
    },
  ],
  structural: [
    { key: "span_m", label: "Primary span (m)", type: "number", min: 4, step: "any" },
    { key: "length_m", label: "Length (m)", type: "number", min: 6, step: "any" },
    { key: "eave_height_m", label: "Eave / Story height (m)", type: "number", min: 2.5, step: "any" },
    { key: "live_load_kpa", label: "Live load (kPa)", type: "number", min: 0.5, step: "any" },
    { key: "soil_bearing_kpa", label: "Assumed SBC (kPa)", type: "number", min: 50, step: 10 },
    {
      key: "seismic_zone",
      label: "Seismic zone / SDC",
      type: "select",
      options: ["II", "III", "IV", "V"],
    },
  ],
  mepf: [
    { key: "cooling_setpoint_c", label: "Cooling setpoint (°C)", type: "number", min: 18, step: 0.5 },
    { key: "ambient_db_c", label: "Design ambient DB (°C)", type: "number", min: 20, step: 1 },
    { key: "occupants", label: "Occupants", type: "number", min: 1, step: 1 },
    { key: "lighting_w_m2", label: "Lighting load (W/m²)", type: "number", min: 1, step: "any" },
    { key: "supply_voltage_kv", label: "Primary voltage (kV)", type: "number", min: 0.2, step: "any" },
    {
      key: "sprinkler_hazard",
      label: "Fire hazard class",
      type: "select",
      options: ["light", "ordinary_1", "ordinary_2", "extra_1"],
    },
  ],
  civil: [
    { key: "design_speed_kmh", label: "Design speed (km/h)", type: "number", min: 20, step: 5 },
    { key: "corridor_width_m", label: "Corridor width (m)", type: "number", min: 3.5, step: "any" },
    { key: "rainfall_intensity_mm_hr", label: "Design rainfall (mm/hr)", type: "number", min: 10, step: 5 },
    { key: "excavation_depth_m", label: "Excavation depth (m)", type: "number", min: 1, step: "any" },
    { key: "soil_friction_deg", label: "Friction angle φ (°)", type: "number", min: 10, step: 1 },
    { key: "soil_cohesion_kpa", label: "Cohesion c' (kPa)", type: "number", min: 0, step: 1 },
  ],
};

export interface StudioInspectorDeckProps {
  projectId?: number;
  scenarioId?: number | null;
  onRunStudio?: (args: {
    studioId: StudioId;
    jurisdiction: StudioJurisdiction;
    prompt: string;
    parameters: Record<string, unknown>;
  }) => Promise<StudioRunPayload | void> | StudioRunPayload | void;
  onResult?: (payload: StudioRunPayload) => void;
  className?: string;
}

export default function StudioInspectorDeck({
  projectId,
  scenarioId,
  onRunStudio,
  onResult,
  className,
}: StudioInspectorDeckProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const studioJurisdiction = useProjectStore((s) => s.studioJurisdiction);
  const setStudioJurisdiction = useProjectStore((s) => s.setStudioJurisdiction);
  const studioResults = useProjectStore((s) => s.studioResults);
  const setStudioResult = useProjectStore((s) => s.setStudioResult);
  const pipelineState = useProjectStore((s) => s.pipelineState);
  const pipelineHeadEtag = useProjectStore((s) => s.pipelineHeadEtag);
  const activePipelineZoneId = useProjectStore((s) => s.activePipelineZoneId);
  const setPipelineSnapshot = useProjectStore((s) => s.setPipelineSnapshot);
  const setActivePipelineZoneId = useProjectStore((s) => s.setActivePipelineZoneId);
  const pipelineActorRole = useProjectStore((s) => s.pipelineActorRole);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const fields = STUDIO_FIELDS[activeStudio];
  const latestResult = studioResults[activeStudio];

  const paramsByStudio = useProjectStore((s) => s.paramsByStudio);
  const setStudioParam = useProjectStore((s) => s.setStudioParam);
  const briefText = useProjectStore((s) => s.briefText);
  const setBriefText = useProjectStore((s) => s.setBriefText);
  const canonicalJurisdiction = useProjectStore((s) => s.jurisdiction);
  const setCanonicalJurisdiction = useProjectStore((s) => s.setCanonicalJurisdiction);

  const [selectedPartByStudio, setSelectedPartByStudio] = useState<Partial<Record<StudioId, string>>>({});
  const [addingZone, setAddingZone] = useState(false);
  const [running, setRunning] = useState(false);
  const [errorState, setErrorState] = useState<{ studio: StudioId; message: string } | null>(null);
  const error = errorState?.studio === activeStudio ? errorState.message : null;
  const currentPrompt = briefText ?? "";
  const effectiveJurisdiction = canonicalJurisdiction ?? studioJurisdiction;

  const studioPipelineParts = useMemo(() => {
    if (!pipelineState) return [];
    const all = Object.values(pipelineState.parts ?? {}).filter(
      (p) => p.owner_studio === activeStudio && p.state !== "inapplicable",
    );
    return all.sort((a, b) => {
      const aActive = a.zone_id === activePipelineZoneId ? 0 : 1;
      const bActive = b.zone_id === activePipelineZoneId ? 0 : 1;
      if (aActive !== bActive) return aActive - bActive;
      return `${a.zone_id}:${a.part_id}`.localeCompare(`${b.zone_id}:${b.part_id}`);
    });
  }, [pipelineState, activeStudio, activePipelineZoneId]);

  const selectedPipelinePart = useMemo(() => {
    if (!studioPipelineParts.length) return null;
    const chosen = selectedPartByStudio[activeStudio];
    if (chosen) {
      const match = studioPipelineParts.find((p) => `${p.zone_id}:${p.part_id}` === chosen);
      if (match) return match;
    }
    return (
      studioPipelineParts.find((p) => ["pending", "planned", "stale", "failed", "awaiting_review"].includes(p.state)) ??
      studioPipelineParts[0]
    );
  }, [studioPipelineParts, selectedPartByStudio, activeStudio]);

  const isCollaborative = pipelineState !== null;
  const conceptApproved = pipelineState?.concept?.status === "approved";

  const currentParams = {
    ...studioDef.defaultParameters,
    ...(paramsByStudio[activeStudio] ?? {}),
  };

  const updateParam = (key: string, value: string | number | boolean) => {
    setStudioParam(activeStudio, key, value);
  };

  const handleAddCivilZone = async () => {
    if (!projectId || !pipelineState) return;
    setErrorState(null);
    setAddingZone(true);
    try {
      const zones = pipelineState.concept?.zones ?? [];
      const maxRight = zones.reduce(
        (acc, z) => Math.max(acc, (z.origin_m?.[0] ?? 0) + (z.width_m ?? 0)),
        0,
      );
      let idx = 1;
      let newId = "z_civil_site";
      while (zones.some((z) => z.zone_id === newId)) {
        idx += 1;
        newId = `z_civil_site_${idx}`;
      }
      await addPipelineZone(
        projectId,
        {
          zone_id: newId,
          title: idx === 1 ? "Civil Site & Access Road" : `Civil Site Zone ${idx}`,
          typology: "road",
          origin_m: [Math.round((maxRight + 6) * 10) / 10, 0, 0],
          width_m: 12,
          depth_m: 45,
          height_m: 4,
          floors: 1,
          datum_elevation_m: pipelineState.concept.datum_elevation_m ?? 0,
          primary_studio: "civil",
          brief_text: currentPrompt.trim() || "Site grading, access road corridor, and approach bridge/drainage.",
        },
        pipelineHeadEtag,
      );
      const snap = await fetchPipelineState(projectId);
      setPipelineSnapshot(snap);
      setActivePipelineZoneId(newId);
      toast("Civil site zone added", { variant: "success", description: `Zone ${newId} ready in Stage 4 Civil.` });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to add civil site zone.";
      setErrorState({ studio: activeStudio, message: msg });
      toast("Could not add civil zone", { variant: "error", description: msg });
    } finally {
      setAddingZone(false);
    }
  };

  const executeRun = async (persistOverride?: boolean) => {
    const runStudioId = activeStudio;
    const promptText = currentPrompt.trim();
    const shouldPersist = persistOverride ?? true;
    setErrorState(null);
    setRunning(true);
    try {
      if (onRunStudio) {
        const res = await onRunStudio({
          studioId: runStudioId,
          jurisdiction: studioJurisdiction,
          prompt: promptText,
          parameters: currentParams,
        });
        if (res && typeof res === "object" && "studio_id" in res) {
          setStudioResult(runStudioId, res);
          onResult?.(res);
        }
        return;
      }
      if (!projectId) {
        throw new Error("Save or open a project before running the studio solver.");
      }
      const useFederate = isCollaborative && shouldPersist && selectedPipelinePart !== null;
      const res = await runStudioEngine(projectId, runStudioId, {
        jurisdiction: studioJurisdiction,
        prompt: promptText,
        parameters: currentParams,
        persist_revision: useFederate ? true : shouldPersist,
        ...(useFederate && selectedPipelinePart
          ? {
              merge_mode: "federate_part" as const,
              zone_id: selectedPipelinePart.zone_id,
              part_id: selectedPipelinePart.part_id,
              ifMatch: pipelineHeadEtag,
              idempotencyKey: newCommandId(`studio-${runStudioId}`),
            }
          : {}),
        ...(typeof scenarioId === "number" && scenarioId > 0 ? { scenario_id: scenarioId } : {}),
      });
      setStudioResult(runStudioId, res);
      onResult?.(res);
      if (useFederate) {
        try {
          const freshSnap = await fetchPipelineState(projectId);
          setPipelineSnapshot(freshSnap);
        } catch {
          // SSE will still reconcile state
        }
      }
      const resolvedScenarioId = res.scenario_id ?? scenarioId ?? undefined;
      if (shouldPersist && resolvedScenarioId) {
        window.dispatchEvent(
          new CustomEvent("geoai:concept-built", {
            detail: { projectId, scenarioId: resolvedScenarioId, revisionId: res.revision_id, studioId: runStudioId, forceRefresh: true },
          }),
        );
      }
      if (shouldPersist) {
        window.dispatchEvent(
          new CustomEvent("geoai:model-updated", {
            detail: { projectId, scenarioId: resolvedScenarioId, revisionId: res.revision_id, studioId: runStudioId, forceRefresh: true },
          }),
        );
      }
      toast(`${studioDef.label} Studio run complete`, {
        variant: res.independent_verification?.passed ? "success" : "default",
        description: `Readiness: ${res.readiness_state} · Backend: ${res.solver_backend}${shouldPersist ? "" : " (preview only)"}`,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Studio solver run failed.";
      setErrorState({ studio: runStudioId, message: msg });
      toast("Studio run failed", { variant: "error", description: msg });
    } finally {
      setRunning(false);
    }
  };

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isCollaborative && studioPipelineParts.length === 0) {
      await executeRun(false);
      return;
    }
    await executeRun(true);
  };

  return (
    <section
      data-testid="studio-inspector-deck"
      aria-label={`${studioDef.label} Studio Inspector`}
      className={cn("space-y-3 p-3 text-xs text-slate-900 dark:text-[#F1F2F4]", className)}
    >
      <header className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-[#F1F2F4]">
            <Sliders className="size-3.5 text-teal-700 dark:text-white" aria-hidden="true" />
            <span>{studioDef.label} Studio Solver</span>
          </div>
          <span
            className="rounded-full px-2 py-0.5 text-[10px] font-semibold text-white"
            style={{ backgroundColor: studioDef.accentColor }}
          >
            {studioDef.shortLabel}
          </span>
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-slate-600 dark:text-[#B8C0CC]">{studioDef.tagline}</p>
      </header>

      <form onSubmit={(e) => void handleRun(e)} className="space-y-2.5">
        <label className="block space-y-1">
          <span className="text-[11px] font-semibold text-slate-700 dark:text-[#D1D5DB]">Design Jurisdiction</span>
          <select
            aria-label="Jurisdiction"
            value={effectiveJurisdiction}
            onChange={(e) => {
              const nextJur = e.target.value as StudioJurisdiction;
              setStudioJurisdiction(nextJur);
              setCanonicalJurisdiction(nextJur);
            }}
            className="h-8 w-full rounded-lg border border-slate-200 bg-white px-2 text-xs text-slate-900 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
          >
            {JURISDICTIONS.map((j) => (
              <option key={j.id} value={j.id}>
                {j.label}
              </option>
            ))}
          </select>
        </label>

        <div className="grid grid-cols-2 gap-2">
          {fields.map((f) => {
            const val = currentParams[f.key];
            return (
              <label key={f.key} className="block space-y-1">
                <span className="block truncate text-[10.5px] font-medium text-slate-600 dark:text-[#B8C0CC]">
                  {f.label}
                </span>
                {f.type === "select" ? (
                  <select
                    aria-label={f.label}
                    value={String(val ?? "")}
                    onChange={(e) => updateParam(f.key, e.target.value)}
                    className="h-8 w-full rounded-lg border border-slate-200 bg-white px-2 text-xs text-slate-900 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
                  >
                    {(f.options ?? []).map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="number"
                    aria-label={f.label}
                    min={f.min}
                    max={f.max}
                    step={f.step ?? "any"}
                    value={typeof val === "number" ? val : Number(val ?? 0)}
                    onChange={(e) => {
                      const n = Number(e.target.value);
                      updateParam(f.key, Number.isFinite(n) ? n : 0);
                    }}
                    className="h-8 w-full rounded-lg border border-slate-200 bg-white px-2 text-xs tabular-nums text-slate-900 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
                  />
                )}
              </label>
            );
          })}
        </div>

        <label className="block space-y-1">
          <span className="text-[11px] font-medium text-slate-700 dark:text-[#D1D5DB]">Engineering Brief (optional)</span>
          <input
            type="text"
            aria-label="Engineering brief"
            value={currentPrompt}
            onChange={(e) => {
              setBriefText(e.target.value);
            }}
            placeholder={`Describe ${studioDef.label.toLowerCase()} requirements…`}
            className="h-8 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-900 placeholder:text-slate-400 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
          />
        </label>

        {isCollaborative && studioPipelineParts.length > 0 && (
          <label className="block space-y-1 rounded-lg border border-teal-200 bg-teal-50/70 p-2 dark:border-white/40 dark:bg-white/10">
            <span className="text-[10.5px] font-semibold text-teal-900 dark:text-white">
              Pipeline Mode · Federate Part
            </span>
            <select
              aria-label="Pipeline part"
              data-testid="studio-pipeline-part-select"
              value={selectedPipelinePart ? `${selectedPipelinePart.zone_id}:${selectedPipelinePart.part_id}` : ""}
              onChange={(e) =>
                setSelectedPartByStudio((prev) => ({ ...prev, [activeStudio]: e.target.value }))
              }
              className="h-7 w-full rounded border border-teal-200 bg-white px-1.5 text-[11px] text-slate-800 dark:border-white/40 dark:bg-[#25272B] dark:text-[#F1F2F4]"
            >
              {studioPipelineParts.map((p) => (
                <option key={`${p.zone_id}:${p.part_id}`} value={`${p.zone_id}:${p.part_id}`}>
                  {p.zone_id} · {p.title} ({p.state.replace("_", " ")})
                </option>
              ))}
            </select>
            {!conceptApproved && (
              <span className="block text-[10px] text-amber-700 dark:text-[#FCD581]">
                Approve Stage 0 Concept in the pipeline bar to unlock federated writes.
              </span>
            )}
          </label>
        )}

        {error && (
          <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-700 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]">
            {error}
          </p>
        )}

        {isCollaborative && studioPipelineParts.length === 0 ? (
          <div className="space-y-1.5" data-testid="studio-no-applicable-parts">
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FCD581]">
              No applicable {studioDef.label} parts in this collaborative concept yet.
            </p>
            {activeStudio === "civil" && (
              <button
                type="button"
                data-testid="inspector-add-civil-zone-btn"
                disabled={addingZone || running || (pipelineActorRole !== "owner" && pipelineActorRole !== "editor")}
                onClick={() => void handleAddCivilZone()}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-800 disabled:opacity-50"
              >
                <Plus className="size-3.5" aria-hidden="true" />
                <span>{addingZone ? "Adding Civil Site Zone…" : "+ Add Civil Site Zone"}</span>
              </button>
            )}
            <button
              type="submit"
              disabled={running || addingZone}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50 dark:border-[#4A505A] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
            >
              <Play className="size-3.5" aria-hidden="true" />
              <span>{running ? `Previewing ${studioDef.label}…` : "Preview Only (no save)"}</span>
            </button>
          </div>
        ) : (
          <button
            type="submit"
            disabled={running || (isCollaborative && !conceptApproved)}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-teal-700 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            <Play className="size-3.5" aria-hidden="true" />
            <span>
              {running
                ? `Running ${studioDef.label}…`
                : isCollaborative
                  ? `Run & Federate ${studioDef.label} Part`
                  : `Run ${studioDef.label} Solver`}
            </span>
          </button>
        )}
      </form>

      {latestResult && (
        <div
          data-testid="studio-run-summary"
          className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-2.5 dark:border-[#383C44] dark:bg-[#18191C]"
        >
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="font-semibold text-slate-800 dark:text-[#F1F2F4]">Latest Deterministic Run</span>
            <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-teal-800 dark:border-white/40 dark:bg-white/12 dark:text-white">
              {latestResult.readiness_state}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-1.5 text-[11px]">
            <div className="flex items-center gap-1 rounded-lg bg-white px-2 py-1 ring-1 ring-slate-200 dark:bg-[#25272B] dark:ring-[#383C44]">
              {latestResult.independent_verification?.passed ? (
                <CheckCircle2 className="size-3.5 text-emerald-600 dark:text-[#4ADE80]" />
              ) : (
                <AlertTriangle className="size-3.5 text-amber-600 dark:text-[#F5B94A]" />
              )}
              <span>
                Verifier:{" "}
                <strong>{latestResult.independent_verification?.passed ? "PASSED" : "REVIEW"}</strong>
              </span>
            </div>
            <div className="flex items-center gap-1 rounded-lg bg-white px-2 py-1 ring-1 ring-slate-200 dark:bg-[#25272B] dark:ring-[#383C44]">
              <ShieldCheck className="size-3.5 text-teal-700 dark:text-white" />
              <span>
                BIM QA: <strong>{latestResult.bim_qa?.passed ? "PASS" : "CHECK"}</strong>
              </span>
            </div>
          </div>

          <p className="text-[10.5px] text-slate-600 dark:text-[#B8C0CC]">
            Backend: <span className="font-mono">{latestResult.solver_backend}</span>
            {latestResult.geometry_backend ? ` · Geom: ${latestResult.geometry_backend}` : ""}
          </p>

          {Object.keys(latestResult.metrics || {}).length > 0 && (
            <div className="grid grid-cols-2 gap-1 text-[10.5px]">
              {Object.entries(latestResult.metrics)
                .slice(0, 6)
                .map(([k, v]) => (
                  <div key={k} className="rounded bg-white px-2 py-1 ring-1 ring-slate-200/80 dark:bg-[#25272B]">
                    <span className="block truncate text-[9.5px] text-slate-500 dark:text-[#B8C0CC]">
                      {k.replaceAll("_", " ")}
                    </span>
                    <strong className="tabular-nums text-slate-900 dark:text-[#F1F2F4]">
                      {typeof v === "number" ? (Number.isInteger(v) ? v : v.toFixed(2)) : String(v)}
                    </strong>
                  </div>
                ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
