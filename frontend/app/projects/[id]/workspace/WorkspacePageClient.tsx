"use client";

import "./workspace-polish.css";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import BottomSummaryBar from "@/components/layout/BottomSummaryBar";
import {
  ProjectError,
  ProjectLoading,
} from "@/components/layout/ProjectHeader";
import WorkspaceLayout from "@/components/layout/WorkspaceLayout";
import WorkspaceMapEngine from "@/components/map/WorkspaceMapEngine";
import { ProfessionalModelPanel } from "@/components/model-editor/ProfessionalModelEditor";
import WorkspaceToolRail from "@/components/workspace/WorkspaceToolRail";
import EmptyProjectStarter from "@/components/workspace/EmptyProjectStarter";
import SandboxWorkspace from "@/components/sandbox/SandboxWorkspace";
import { assetSupportsGeneration } from "@/lib/asset-types";
import { Button } from "@/components/ui/button";
import { Sun, Search } from "lucide-react";
import { useEditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useProjectData } from "@/hooks/useProjectData";
import { useActiveJobPolling } from "@/hooks/useActiveJobPolling";
import { isJobGenerating } from "@/lib/model-url-resolution";
import {
  api,
  formatApiErrorMessage,
  isUsageLimitError,
  ApiError,
} from "@/lib/api";
import { toast, toastPromise } from "@/lib/toast";
import type { GeoJSONGeometry, GenerationMode, JobStatus } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

export default function WorkspacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const projectId = Number(params.id);
  const isPublicDemo = searchParams.get("demo") === "1";
  const isLocalSandbox = searchParams.get("local") === "1";
  const { setActiveJob, activeJob } = useProjectStore();
  const [creatingManual, setCreatingManual] = useState(false);
  const [manualError, setManualError] = useState<string | null>(null);
  const manualRequest=useRef(false);
  const currentManualProject=useRef(projectId);
  useEffect(() => { currentManualProject.current = projectId; }, [projectId]);
  const createManualScenario = async () => {
    if (manualRequest.current || isPublicDemo || isLocalSandbox) return;
    manualRequest.current=true;
    setCreatingManual(true);setManualError(null);
    try {
      const created = await api.post<{id:number;project_id:number}>(`/api/projects/${projectId}/scenarios`,{name:'Manual concept'});
      if(currentManualProject.current!==projectId)return;
      // A late completion must not select another project's scenario.
      if (created.project_id !== projectId || !Number.isSafeInteger(created.id)) throw Error('Scenario identity mismatch. Reload the project.');
      window.dispatchEvent(new CustomEvent('geoai:concept-built',{detail:{projectId,scenarioId:created.id}}));
    } catch (error) { if(currentManualProject.current===projectId)setManualError(formatApiErrorMessage(error)); }
    finally {manualRequest.current=false;setCreatingManual(false);}
  };
  const {
    project,
    scenario,
    design,
    estimate,
    calc,
    modelFile,
    excavationFile,
    resolvedModels,
    summaryStats,
    loading,
    error,
    load,
  } = useProjectData(projectId, {
    activeJob,
    publicDemo: isPublicDemo,
    localSandbox: isLocalSandbox,
  });

  const { cancelJob, cancelling, pollingError, retryPolling } = useActiveJobPolling({
    enabled: !isLocalSandbox,
    onCompleted: () => load({ silent: true }),
    onPreviewReady: () => load({ silent: true }),
  });

  const [pendingParams, setPendingParams] = useState<Record<
    string,
    unknown
  > | null>(null);
  const generationMode: GenerationMode = "balanced";

  const [mapCreditsContainer, setMapCreditsContainer] = useState<HTMLDivElement | null>(null);
  const [dockLeftContainer, setDockLeftContainer] = useState<HTMLDivElement | null>(null);
  const [dockRightContainer, setDockRightContainer] = useState<HTMLDivElement | null>(null);
  const activeTool = useProjectStore(state => state.activeTool);
  const drawnBoundary = useProjectStore(state => state.drawnBoundary);
  const drawnAlignment = useProjectStore(state => state.drawnAlignment);
  const pendingSave = useProjectStore(state => state.pendingSave);
  const measuring = useProjectStore(state => state.scene3dMeasureTool !== "none");
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [workflowStep, setWorkflowStep] = useState("site");
  useEffect(() => {
    window.dispatchEvent(new Event("geoai:open-site-assistant"));
  }, []);
  useEffect(() => {
    let presentation = "site";
    const onPresentation = (event: Event) => {
      presentation = (event as CustomEvent<string>).detail === "site" ? "site" : "model";
      setWorkflowStep(presentation);
    };
    const onInspector = (event: Event) => {
      const tab = (event as CustomEvent<string | null>).detail;
      setWorkflowStep(tab === "properties" ? "edit" : tab === "analysis" ? "analysis" : tab === "layout" ? "review" : presentation);
    };
    window.addEventListener("geoai:presentation", onPresentation);
    window.addEventListener("geoai:presentation-view", onPresentation);
    window.addEventListener("geoai:inspector-view", onInspector);
    return () => { window.removeEventListener("geoai:presentation", onPresentation); window.removeEventListener("geoai:presentation-view", onPresentation); window.removeEventListener("geoai:inspector-view", onInspector); };
  }, []);
  const workflowClass = "rounded-lg border border-transparent px-2.5 py-1.5 text-[#475569] transition-colors hover:bg-[#f8fafc] hover:text-[#0f172a] focus-visible:outline-2 focus-visible:outline-[#0f766e] aria-[current=step]:border-[#ccfbf1] aria-[current=step]:bg-[#f0fdfa] aria-[current=step]:font-semibold aria-[current=step]:text-[#0f766e]";


  const generate = useCallback(
    async (
      parameters: Record<string, unknown>,
      mode: GenerationMode = generationMode,
    ) => {
      if (project && !assetSupportsGeneration(project.project_type)) {
        toast("Engineering generation is unavailable for this reference asset", { variant: "error" });
        return;
      }
      try {
        const res = await api.post<{ job_id: string; generation_mode: string }>(
          `/api/projects/${projectId}/design/generate`,
          {
            scenario_name: `Scenario ${new Date().toLocaleTimeString()}`,
            parameters,
            generation_mode: mode,
          },
        );
        setActiveJob({
          job_id: res.job_id,
          status: "queued",
          stage: "queued",
          stage_label: "Queued",
          progress: 5,
          preview_ready: false,
          preview_glb_url: null,
          message: "Preparing generation",
          result: null,
          error: null,
        } as JobStatus);
        toast("Design generation started", { variant: "default" });
      } catch (e) {
        const requestHint =
          e instanceof ApiError && e.requestId
            ? ` Request ID: ${e.requestId}`
            : "";
        if (isUsageLimitError(e)) {
          toast("Usage limit reached", {
            variant: "error",
            description: `${formatApiErrorMessage(e)}${requestHint}`,
          });
          return;
        }
        if (e instanceof ApiError && e.status === 403) {
          toast("Access denied", {
            variant: "error",
            description: `${formatApiErrorMessage(e)}${requestHint}`,
          });
          return;
        }
        if (e instanceof ApiError && e.status >= 500) {
          toast("Server error", {
            variant: "error",
            description: `${formatApiErrorMessage(e)}${requestHint}`,
          });
          return;
        }
        toast("Generation failed", {
          variant: "error",
          description: `${formatApiErrorMessage(e)}${requestHint}`,
        });
      }
    },
    [projectId, setActiveJob, generationMode, project],
  );

  const saveBoundary = async (g: GeoJSONGeometry) => {
    await toastPromise(
      api.put(`/api/projects/${projectId}`, { boundary_geojson: g }),
      {
        loading: "Saving boundary…",
        success: "Boundary saved",
      },
    );
    void load({ silent: true });
  };

  const saveAlignment = async (g: GeoJSONGeometry) => {
    await toastPromise(
      api.put(`/api/projects/${projectId}`, { alignment_geojson: g }),
      {
        loading: "Saving alignment…",
        success: "Alignment saved",
      },
    );
    void load({ silent: true });
  };

  const saveLocation = async (lng: number, lat: number, name: string) => {
    await toastPromise(
      api.put(`/api/projects/${projectId}`, {
        center_lng: lng,
        center_lat: lat,
        location_name: name,
      }),
      { loading: "Updating location…", success: "Location updated" },
    );
    void load({ silent: true });
  };

  const runSiteAnalysis = useCallback(async () => {
    await toastPromise(api.post(`/api/projects/${projectId}/site-analysis`), {
      loading: "Running site analysis…",
      success: "Site analysis complete",
      error: "Site analysis failed — draw a boundary or alignment first",
    });
    void load({ silent: true });
  }, [projectId, load]);
  const analyzeSite = () => router.push(`/projects/${projectId}/analysis`);

  useEffect(() => {
    if (typeof window === "undefined" || loading) return;
    if (window.location.hash === "#parameters") {
      document
        .getElementById("parameters-panel")
        ?.scrollIntoView({ behavior: "smooth" });
    }
    if (window.location.hash === "#copilot") {
      window.dispatchEvent(new CustomEvent("geoai:open-copilot"));
    }
  }, [loading]);

  useEffect(() => {
    const onDesignJobStarted = (event: Event) => {
      const detail = (event as CustomEvent<{ projectId?: number; jobId?: string; scenarioId?: number }>).detail;
      if (!detail?.jobId || (detail.projectId && detail.projectId !== projectId)) return;
      if (detail.scenarioId) {
        window.dispatchEvent(new CustomEvent("geoai:concept-built", { detail: { projectId, scenarioId: detail.scenarioId } }));
      }
      setActiveJob({
        job_id: detail.jobId,
        status: "queued",
        stage: "queued",
        stage_label: "Queued",
        progress: 5,
        preview_ready: false,
        preview_glb_url: null,
        message: "Generating 3D model…",
        result: null,
        error: null,
      } as JobStatus);
    };
    window.addEventListener("geoai:design-job-started", onDesignJobStarted);
    const onModelUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ projectId?: number }>).detail;
      if (!detail?.projectId || detail.projectId === projectId) void load({ silent: true });
    };
    window.addEventListener("geoai:model-updated", onModelUpdated);
    return () => {
      window.removeEventListener("geoai:design-job-started", onDesignJobStarted);
      window.removeEventListener("geoai:model-updated", onModelUpdated);
    };
  }, [projectId, setActiveJob, load]);

  useEffect(() => {
    if (!isLocalSandbox || !project) return;
    useProjectStore.getState().setLayers({ projectModel: true, satellite: true });
    useProjectStore.getState().setScene3dLayers({ flyover: true });
  }, [isLocalSandbox, project]);

  const modelEditor = useEditableModelEditor({
    project,
    scenario,
    localSandbox: isLocalSandbox,
    onSaved: () => load({ silent: true }),
  });

  if (loading) return <ProjectLoading />;
  if (error || !project)
    return <ProjectError error={error || "Project not found"} onRetry={load} />;
  if (isLocalSandbox) return <SandboxWorkspace project={project} editor={modelEditor} />;
  const generating = isJobGenerating(activeJob);

  const liveModelUrl = isLocalSandbox
    ? null
    : modelFile?.file_url ?? null;
  const visualOnly = Boolean(modelEditor.document?.components.length && modelEditor.document.components.every(component => component.quantity?.included === false));
  const editorStats = visualOnly
    ? { ...summaryStats, totalCost: undefined, cementBags: undefined, steelKg: undefined, excavationM3: undefined, timelineMonths: undefined, riskScore: undefined }
    : modelEditor.impact
    ? {
        ...summaryStats,
        totalCost: modelEditor.impact.total_cost_estimate,
        cementBags: modelEditor.impact.quantities.cement_bags,
        steelKg: modelEditor.impact.quantities.steel_kg + modelEditor.impact.quantities.rebar_kg,
        excavationM3: undefined,
        currency: modelEditor.impact.currency,
      }
    : summaryStats;

  return (
    <div className="engineering-workspace flex flex-1 flex-col min-h-0 overflow-hidden pb-0">
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <WorkspaceLayout
          projectId={projectId}
          defaultFocus={false}
          toolbar={<>
            {pollingError && <div role="alert" className="flex w-full items-center gap-3 border-l-2 border-warning px-3 py-2 text-warning-text"><span>Job status disconnected. {pollingError} The job may still be running.</span><button type="button" onClick={retryPolling} className="min-h-11 shrink-0 underline underline-offset-4">Retry job status</button></div>}
          <div className="flex min-w-0 items-center gap-2 text-xs" aria-label="Design workflow">
            <button aria-current={workflowStep === "site" ? "step" : undefined} className={workflowClass} onClick={() => window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "site" }))}>1 Site</button>
            <button aria-current={workflowStep === "model" || workflowStep === "edit" ? "step" : undefined} className={workflowClass} onClick={() => window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "model" }))}>2 3D Model</button>
            <button aria-current={workflowStep === "analysis" ? "step" : undefined} className={workflowClass} onClick={() => window.dispatchEvent(new Event("geoai:show-analysis"))}>3 Analyze</button>
            <button aria-current={workflowStep === "review" ? "step" : undefined} className={workflowClass} onClick={() => window.dispatchEvent(new Event("geoai:show-review"))}>4 Review</button>
            <span role="status" className="ml-auto whitespace-nowrap text-[11px] text-muted-foreground">{modelEditor.dirty ? "Draft · unsaved" : modelEditor.baseRevision ? `Saved · v${modelEditor.baseRevision.revision_number}` : "Draft"}</span>
            <Button title="Saves 3D components as a model revision. Site geometry is saved separately using Save Site." size="sm" disabled={!modelEditor.dirty || modelEditor.saving || !modelEditor.canPersist || !!modelEditor.platformPreview} onClick={() => void toastPromise(modelEditor.save(), { loading: "Saving model revision…", success: "Model revision saved", error: "Model save failed; draft retained" }).catch(() => undefined)}>{modelEditor.saving ? "Saving…" : "Save model"}</Button>
          </div></>}
          mapCreditsContainer={mapCreditsContainer}
          dockLeftContainer={dockLeftContainer}
          dockRightContainer={dockRightContainer}
          toolRail={<WorkspaceToolRail editor={modelEditor} workflowPhase={workflowStep as "site" | "model" | "edit" | "analysis" | "review"} />}
          mapToolbar={
            <div className="workspace-commandbar pointer-events-auto relative flex min-w-0 flex-wrap items-center gap-2">
              <div className="flex items-center" title="Scene / Sun study">
                <Button variant="ghost" size="icon" className="size-10 rounded-xl border border-transparent bg-transparent text-muted-foreground shadow-none hover:border-border hover:bg-white/10 hover:text-foreground" aria-label="Scene / Sun study" title="Scene / Sun study" onClick={() => window.dispatchEvent(new CustomEvent("geoai:open-scene-controls"))}><Sun className="size-4" /></Button>
              </div>
              <div className="flex items-center gap-2">
                <Button variant="ghost" size="icon" className="size-10 rounded-xl border border-transparent bg-transparent text-muted-foreground shadow-none hover:border-border hover:bg-white/10 hover:text-foreground" data-workspace-popup="search" aria-label="Search workspace" title="Search places" onClick={() => window.dispatchEvent(new CustomEvent("geoai:open-location-search"))}><Search className="size-4" /></Button>
              </div>
            </div>
          }
          ai={{
            projectId,
            design,
            onApplyParameters: setPendingParams,
            onRegenerate: generate,
            onRunSiteAnalysis: runSiteAnalysis,
            currentParameters:
              pendingParams ??
              (scenario?.input_parameters_json as
                Record<string, unknown> | undefined) ??
              null,
          }}
          compactInspector={!isPublicDemo}
          inspectorOpen={inspectorOpen}
          rightPanel={<ProfessionalModelPanel onInspectorOpenChange={setInspectorOpen} separateAssistant={!isPublicDemo} showStarter={false} editor={modelEditor} projectId={!isPublicDemo && !isLocalSandbox ? projectId : undefined} siteGeometry={project.boundary_geojson ?? project.alignment_geojson ?? (project.center_lng !== null && project.center_lat !== null ? { type: "Point", coordinates: [project.center_lng, project.center_lat] } : null)} />}
          map={
            <>
              <WorkspaceMapEngine
                project={project}
                modelUrl={liveModelUrl}
                excavationUrl={excavationFile?.file_url}
                resolvedModels={resolvedModels}
                onBoundaryDrawn={saveBoundary}
                onAlignmentDrawn={saveAlignment}
                onLocationChange={saveLocation}
                onGenerate={() =>
                  generate(
                    pendingParams ??
                      (scenario?.input_parameters_json as Record<
                        string,
                        unknown
                      >) ??
                      {},
                  )
                }
                onAnalyze={analyzeSite}
                onGenerationCompleted={load}
                onCancelJob={cancelJob}
                cancellingJob={cancelling}
                editor={modelEditor}
                editableModel={modelEditor.document}
                modelRevisionId={modelEditor.baseRevision?.id}
                selectedComponentIds={modelEditor.selectedIds}
                onSelectComponent={(id, additive) => {
                  modelEditor.select(id, additive);
                }}
              />
              {!isPublicDemo && !pendingSave && !activeJob && (
                <div className="pointer-events-none absolute bottom-16 left-1/2 z-20 w-[min(90%,30rem)] -translate-x-1/2">
                  <EmptyProjectStarter
                    projectId={projectId}
                    active={activeTool === "select" && !measuring && !pendingSave && !modelEditor.loading && !modelEditor.document}
                    hasSite={Boolean(
                      project.boundary_geojson ||
                      drawnBoundary || drawnAlignment || pendingSave ||
                      project.alignment_geojson ||
                      project.location_name ||
                      project.center_lat !== null ||
                      project.center_lng !== null
                    )}
                  >
                    {!scenario && (
                      <div className="pointer-events-auto mx-auto flex w-fit flex-wrap items-center justify-center gap-3 rounded-xl border border-border bg-background/95 px-4 py-2.5 text-xs shadow-lg backdrop-blur-md">
                        <span className="text-muted-foreground">No 3D scenario yet</span>
                        <Button size="sm" disabled={creatingManual} onClick={() => void createManualScenario()}>
                          {creatingManual ? "Creating manual scenario…" : "Create manual 3D scenario"}
                        </Button>
                        {manualError && <p role="alert" className="w-full text-center text-destructive">{manualError}</p>}
                      </div>
                    )}
                  </EmptyProjectStarter>
                </div>
              )}
            </>
          }
        />
        <BottomSummaryBar
          variant="bar"
          editor={modelEditor}
          project={project}
          baselineEstimate={estimate ? {
            concrete_m3: estimate.concrete_m3,
            steel_kg: estimate.steel_kg,
            rebar_kg: estimate.rebar_kg,
            excavation_m3: estimate.excavation_m3,
            backfill_m3: estimate.backfill_m3,
            asphalt_m3: estimate.asphalt_m3,
            total_cost_estimate: estimate.total_cost_estimate,
            currency: calc?.cost_summary?.currency ?? "INR",
          } : calc ? {
            ...calc.quantities,
            total_cost_estimate: calc.cost_summary?.total_medium,
            currency: calc.cost_summary?.currency ?? "INR",
          } : null}
          stats={editorStats}
          loading={generating}
          hideMetrics
          onCreditsContainerChange={setMapCreditsContainer}
          onDockLeftContainerChange={setDockLeftContainer}
          onDockRightContainerChange={setDockRightContainer}
        />
      </div>
    </div>
  );
}






