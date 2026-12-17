"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { assertSession, sessionRevision } from "@/lib/firebase-auth";
import { logModelViewerState } from "@/lib/model-viewer-debug";
import {
  hasCompletedGlbModel,
  isJobGenerating,
  resolveModelUrls,
  type ResolvedModelUrls,
} from "@/lib/model-url-resolution";
import { modelLayerEnableState } from "@/lib/model-viewer-state";
import { resolveWorkspaceMapEngine } from "@/lib/map/workspace-engine";
import {
  detailModelUrl,
  detailToDesignScenario,
  extractGeneratedFilesFromDetail,
  extractLegacyScenarios,
  parseScenarioList,
} from "@/lib/scenario-api";
import type {
  DesignScenario,
  GeneratedFileInfo,
  JobStatus,
  Project,
  QuantityEstimate,
  ScenarioListResponse,
  ScenarioSummary,
  SiteAnalysis,
} from "@/lib/types";
import type { SummaryStats } from "@/components/layout/BottomSummaryBar";
import { localSandboxProject } from "@/lib/local-sandbox";
import { useProjectStore } from "@/stores/projectStore";

const scenarioStorageKey = (projectId: number) => `project-${projectId}-scenario-id`;
const validIdentity = (id: number) => Number.isSafeInteger(id) && id > 0 && id <= 2147483647;
// This is only a viewing preference, never authority or model persistence.
function preferredScenario(projectId: number): number | null {
  if (typeof window === "undefined") return null;
  try { const id = Number(localStorage.getItem(scenarioStorageKey(projectId))); return validIdentity(id) ? id : null; }
  catch { return null; }
}
function rememberScenario(projectId: number, id: number | null) {
  if (typeof window === "undefined") return;
  try {
    if (id === null) localStorage.removeItem(scenarioStorageKey(projectId));
    else if (validIdentity(id)) localStorage.setItem(scenarioStorageKey(projectId), String(id));
  } catch { /* Unavailable browser preferences must not reject saved API data. */ }
}

export function useProjectData(
  projectId: number,
  options?: {
    activeJob?: JobStatus | null;
    publicDemo?: boolean;
    localSandbox?: boolean;
  },
) {
  const identityRevision = useRef(sessionRevision());
  const loadSequence = useRef(0);
  const scenarioSequence = useRef(0);
  const invalidateRequests = useCallback(() => { loadSequence.current++; scenarioSequence.current++; }, []);
  const [project, setProject] = useState<Project | null>(null);
  const [scenarioSummaries, setScenarioSummaries] = useState<ScenarioSummary[]>([]);
  const [scenario, setScenario] = useState<DesignScenario | null>(null);
  const [scenarioDetailFiles, setScenarioDetailFiles] = useState<GeneratedFileInfo[]>([]);
  const [scenarioDetailModelUrl, setScenarioDetailModelUrl] = useState<string | null>(null);
  const [estimate, setEstimate] = useState<QuantityEstimate | null>(null);
  const [analysis, setAnalysis] = useState<SiteAnalysis | null>(null);
  const [files, setFiles] = useState<GeneratedFileInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const legacyScenariosRef = useRef<Map<number, DesignScenario>>(new Map());
  const activeJob = options?.activeJob ?? null;
  const publicDemo = options?.publicDemo ?? false;
  const localSandbox = options?.localSandbox ?? false;
  const clearScenario = useCallback(() => {
    setScenario(null);
    setScenarioDetailFiles([]);
    setScenarioDetailModelUrl(null);
    useProjectStore.getState().syncDesignMeshFromSpec(null);
  }, []);

  const pickSummary = useCallback((list: ScenarioSummary[], preferredId?: number | null) => {
    if (preferredId) {
      const found = list.find((s) => s.scenario_id === preferredId);
      if (found) return found;
    }
    return (
      list.find((s) => s.status === "completed") ??
      list.find((s) => s.status === "draft") ??
      list.find((s) => s.status !== "failed") ??
      list[0] ??
      null
    );
  }, []);

  const applyScenarioDetail = useCallback((detail: Record<string, unknown>, expectedId: number) => {
    assertSession(identityRevision.current);
    const mapped = detailToDesignScenario(detail);
    if (mapped.id !== expectedId) throw new Error("Scenario response identity mismatch.");
    setScenario(mapped);
    setScenarioDetailFiles(extractGeneratedFilesFromDetail(detail));
    setScenarioDetailModelUrl(detailModelUrl(detail));
    const spec = mapped.design_output_json?.geometry_spec;
    useProjectStore.getState().syncDesignMeshFromSpec(spec ?? null);
    return mapped;
  }, []);

  const loadScenarioDetail = useCallback(
    async (summary: ScenarioSummary, legacy?: Map<number, DesignScenario>, parentCurrent: () => boolean = () => true) => {
      const sequence = ++scenarioSequence.current;
      const current = () => sequence === scenarioSequence.current && parentCurrent();
      const check = () => { assertSession(identityRevision.current); if (!current()) throw new Error("Scenario request superseded; no previous data applied."); };
      check();
      assertSession(identityRevision.current);
      const legacyScenario = legacy?.get(summary.scenario_id);
      if (legacyScenario?.design_output_json) {
        setScenario(legacyScenario);
        setScenarioDetailFiles([]);
        setScenarioDetailModelUrl(null);
        const spec = legacyScenario.design_output_json?.geometry_spec;
        useProjectStore.getState().syncDesignMeshFromSpec(spec ?? null);
        rememberScenario(projectId, summary.scenario_id);
        return legacyScenario;
      }

      const detail = await api.getOptional<Record<string, unknown>>(
        `/api/projects/${projectId}/scenarios/${summary.scenario_id}`,
      );
      check();
      if (detail) {
        const mapped = applyScenarioDetail(detail, summary.scenario_id);
        rememberScenario(projectId, summary.scenario_id);
        return mapped;
      }

      if (legacyScenario) {
        setScenario(legacyScenario);
        setScenarioDetailFiles([]);
        setScenarioDetailModelUrl(null);
        useProjectStore.getState().syncDesignMeshFromSpec(legacyScenario.design_output_json?.geometry_spec ?? null);
        return legacyScenario;
      }

      throw new ApiError(404, "Scenario not found");
    },
    [applyScenarioDetail, projectId],
  );

  const load = useCallback(async (loadOptions?: { silent?: boolean }) => {
    if (!validIdentity(projectId)) {
      setError("Invalid project identity. Open a valid project from Projects.");
      setLoading(false);
      return;
    }
    const sequence = ++loadSequence.current;
    scenarioSequence.current++;
    const current = () => sequence === loadSequence.current;
    const check = () => { assertSession(identityRevision.current); if (!current()) throw new Error("Project request superseded."); };
    if (!loadOptions?.silent) {
      setLoading(true);
    }
    setError("");
    try {
      assertSession(identityRevision.current);
      if (localSandbox) {
        const sandboxProject = localSandboxProject();
        setProject(sandboxProject);
        useProjectStore.getState().setProject(sandboxProject);
        setScenarioSummaries([]);
        clearScenario();
        setFiles([]);
        setEstimate(null);
        setAnalysis(null);
        return;
      }
      if (publicDemo) {
        const demoProject = await api.get<Project>("/api/projects/demo");
        check();
        setProject(demoProject);
        useProjectStore.getState().setProject(demoProject);
        setScenarioSummaries([]);
        clearScenario();
        setFiles([]);
        setEstimate(null);
        setAnalysis(null);
        return;
      }
      const storedId = preferredScenario(projectId);

      const [p, scenarioRes, fileList] = await Promise.all([
        api.get<Project>(`/api/projects/${projectId}`),
        api.get<ScenarioListResponse | ScenarioSummary[] | DesignScenario[]>(
          `/api/projects/${projectId}/scenarios`,
        ),
        api.get<GeneratedFileInfo[]>(`/api/projects/${projectId}/exports/files`),
      ]);
      check();
      if (p.id !== projectId) throw new Error("Project response identity mismatch.");
      setProject(p);
      useProjectStore.getState().setProject(p);
      const legacyScenarios = extractLegacyScenarios(scenarioRes);
      legacyScenariosRef.current = legacyScenarios;
      const summaries = parseScenarioList(scenarioRes);
      setScenarioSummaries(summaries);
      setFiles(fileList);

      const picked = pickSummary(summaries, storedId);
      if (picked) {
        try {
          await loadScenarioDetail(picked, legacyScenarios, current);
        } catch (e) {
          check();
          if (e instanceof Error && e.message.startsWith("Scenario request superseded")) return;
          if (e instanceof ApiError && e.status === 404) rememberScenario(projectId, null);
          const fallback = pickSummary(summaries, null);
          if (fallback && fallback.scenario_id !== picked.scenario_id) {
            await loadScenarioDetail(fallback, legacyScenarios, current);
          } else {
            clearScenario();
          }
        }
      } else {
        clearScenario();
      }

      const [e, a] = await Promise.all([
        api.getOptional<QuantityEstimate>(`/api/projects/${projectId}/estimates`),
        api.getOptional<SiteAnalysis>(`/api/projects/${projectId}/site-analysis`),
      ]);
      check();
      setEstimate(e);
      setAnalysis(a);
    } catch (e) {
      if (current()) setError(String(e instanceof Error ? e.message : e));
    } finally {
      if (current() && !loadOptions?.silent) {
        setLoading(false);
      }
    }
  }, [projectId, pickSummary, loadScenarioDetail, publicDemo, localSandbox, clearScenario]);

  useEffect(() => {
    const refreshConcept = (event: Event) => {
      const detail = (event as CustomEvent<{ projectId: number; scenarioId?: number }>).detail;
      if (detail?.projectId !== projectId || publicDemo || localSandbox) return;
      if (detail.scenarioId) rememberScenario(projectId, detail.scenarioId);
      void load({ silent: true });
    };
    window.addEventListener("geoai:concept-built", refreshConcept);
    window.addEventListener("geoai:model-updated", refreshConcept);
    return () => {
      window.removeEventListener("geoai:concept-built", refreshConcept);
      window.removeEventListener("geoai:model-updated", refreshConcept);
    };
  }, [projectId, publicDemo, localSandbox, load]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(async () => {
      if (cancelled) return;
      setProject(null); setScenario(null); setScenarioSummaries([]); setFiles([]);
      setScenarioDetailFiles([]); setScenarioDetailModelUrl(null); setEstimate(null); setAnalysis(null);
      legacyScenariosRef.current = new Map();
      await load();
    });
    return () => {
      cancelled = true;
      invalidateRequests();
    };
  }, [load, invalidateRequests]);

  const selectScenario = useCallback(
    async (summary: ScenarioSummary) => {
      if (summary.scenario_id !== scenario?.id && !window.dispatchEvent(new Event("geoai:before-scenario-change", {cancelable:true}))) return false;
      await loadScenarioDetail(summary, legacyScenariosRef.current);
      return true;
    },
    [loadScenarioDetail, scenario?.id],
  );

  const scenarios: DesignScenario[] = useMemo(
    () =>
      scenarioSummaries.map((s) => ({
        id: s.scenario_id,
        name: s.name,
        status: s.status,
        created_at: s.created_at ?? "",
        input_parameters_json: null,
        design_output_json:
          scenario?.id === s.scenario_id ? scenario.design_output_json : null,
        assumptions_json: scenario?.id === s.scenario_id ? scenario.assumptions_json : s.key_assumptions ?? null,
      })),
    [scenarioSummaries, scenario],
  );

  const calc = scenario?.design_output_json?.calculated;
  const activeSummary = scenarioSummaries.find((s) => s.scenario_id === scenario?.id);
  // The estimates endpoint returns project-latest, not necessarily this scenario.
  const activeEstimate = estimate?.design_scenario_id === scenario?.id ? estimate : null;

  const generating = isJobGenerating(activeJob);

  const resolvedModels: ResolvedModelUrls = useMemo(
    () =>
      resolveModelUrls({
        activeJob,
        generating,
        scenarioId: scenario?.id ?? null,
        projectFiles: files,
        scenarioDetailFiles,
        activeSummary,
        scenarioSummaries,
        scenarioDetailModelUrl,
      }),
    [
      activeJob,
      generating,
      scenario?.id,
      files,
      scenarioDetailFiles,
      activeSummary,
      scenarioSummaries,
      scenarioDetailModelUrl,
    ],
  );

  const modelFile = useMemo((): GeneratedFileInfo | undefined => {
    if (!resolvedModels.modelUrl) return undefined;
    return {
      id: 0,
      file_type: "glb",
      file_url: resolvedModels.modelUrl,
      scenario_id: scenario?.id ?? activeSummary?.scenario_id ?? null,
      created_at: activeSummary?.created_at ?? "",
    };
  }, [resolvedModels.modelUrl, scenario?.id, activeSummary]);

  const excavationFile = useMemo((): GeneratedFileInfo | undefined => {
    if (!resolvedModels.excavationUrl) return undefined;
    return {
      id: 0,
      file_type: "glb-excavation",
      file_url: resolvedModels.excavationUrl,
      scenario_id: scenario?.id ?? activeSummary?.scenario_id ?? null,
      created_at: activeSummary?.created_at ?? "",
    };
  }, [resolvedModels.excavationUrl, scenario?.id, activeSummary]);

  useEffect(() => {
    if (!project || !resolvedModels.modelUrl) return;
    const enable = modelLayerEnableState(project.project_type, true);
    useProjectStore.getState().setLayers(enable.layers);
    useProjectStore.getState().setScene3dLayers(enable.scene3dLayers);

    logModelViewerState({
      scenarioId: scenario?.id ?? null,
      modelUrl: resolvedModels.modelUrl,
      modelSource: resolvedModels.modelSource,
      mapEngine: resolveWorkspaceMapEngine(hasCompletedGlbModel(resolvedModels)),
      projectModelLayerEnabled: enable.projectModelEnabled,
      generating,
    });
  }, [
    project,
    resolvedModels,
    scenario?.id,
    generating,
  ]);

  const summaryStats: SummaryStats = {
    totalCost:
      activeEstimate?.total_cost_estimate ??
      activeSummary?.cost_total ??
      calc?.cost_summary.total_medium,
    cementBags: activeEstimate?.cement_bags ?? calc?.quantities.cement_bags,
    steelKg: activeEstimate
      ? (activeEstimate.steel_kg ?? 0) + (activeEstimate.rebar_kg ?? 0)
      : calc?.quantities
        ? (calc.quantities.steel_kg ?? 0) + (calc.quantities.rebar_kg ?? 0)
        : undefined,
    excavationM3: activeEstimate?.excavation_m3 ?? calc?.quantities.excavation_m3,
    timelineMonths: calc?.timeline.estimated_months_medium as number | undefined,
    areaSqm: analysis?.area_sqm ?? undefined,
    riskScore: analysis?.risks_json?.length
      ? Math.min(10, analysis.risks_json.length + 3)
      : scenario?.design_output_json?.risks?.length
        ? Math.min(10, scenario.design_output_json.risks.length + 4)
        : undefined,
    currency: calc?.cost_summary.currency,
  };

  return {
    project,
    scenarios,
    scenarioSummaries,
    scenario,
    selectScenario,
    estimate: activeEstimate,
    analysis,
    files,
    loading,
    error,
    load,
    calc,
    modelFile,
    excavationFile,
    resolvedModels,
    summaryStats,
    design: scenario?.design_output_json ?? null,
  };
}
