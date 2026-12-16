"use client";

import "./workspace-polish.css";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import BottomSummaryBar from "@/components/layout/BottomSummaryBar";
import {
  ProjectError,
  ProjectLoading,
} from "@/components/layout/ProjectHeader";
import WorkspaceLayout from "@/components/layout/WorkspaceLayout";
import WorkspaceMapEngine from "@/components/map/WorkspaceMapEngine";
import GisLayersPopover from "@/components/map/GisLayersPopover";
import SimulationDockPopover from "@/components/map/SimulationDockPopover";
import { ProfessionalModelPanel } from "@/components/model-editor/ProfessionalModelEditor";
import WorkspaceToolRail from "@/components/workspace/WorkspaceToolRail";
import { requestWorkspacePresentation } from "@/lib/workspace-edit-actions";
import WorkspaceMenuBar from "@/components/workspace/WorkspaceMenuBar";
import EmptyProjectStarter from "@/components/workspace/EmptyProjectStarter";
import { StructureGenerationForm } from "@/components/workspace/ParameterForm";
import { GenerationEvaluationSummary, GenerationIssueCard, readGenerationEvaluation, routingIssue } from "@/components/workspace/GenerationFeedback";
import SiteAssistant from "@/components/ai/SiteAssistant";
import { assetSupportsGeneration } from "@/lib/asset-types";
import { Button } from "@/components/ui/button";
import { Check } from "lucide-react";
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
  const generationDialog = useRef<HTMLDialogElement>(null);
  const [generationOpen, setGenerationOpen] = useState(false);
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
    onCompleted: () => {
      void load({ silent: true }).finally(() => {
        const finishedScenarioId = useProjectStore.getState().activeJob?.result?.scenario_id;
        window.dispatchEvent(new CustomEvent("geoai:model-revision-refresh", { detail: { projectId, scenarioId: finishedScenarioId } }));
      });
    },
    onPreviewReady: () => load({ silent: true }),
  });

  const [pendingParams, setPendingParams] = useState<Record<
    string,
    unknown
  > | null>(null);
  const generationMode: GenerationMode = "balanced";

  const [mapCreditsContainer, setMapCreditsContainer] = useState<HTMLDivElement | null>(null);
  const [dockLeftContainer, setDockLeftContainer] = useState<HTMLDivElement | null>(null);
  const [dockCenterContainer, setDockCenterContainer] = useState<HTMLDivElement | null>(null);
  const [dockRightContainer, setDockRightContainer] = useState<HTMLDivElement | null>(null);
  const activeTool = useProjectStore(state => state.activeTool);
  const drawnBoundary = useProjectStore(state => state.drawnBoundary);
  const drawnAlignment = useProjectStore(state => state.drawnAlignment);
  const pendingSave = useProjectStore(state => state.pendingSave);
  const savingSiteGeometry = useProjectStore(state => state.geometrySaving);
  const siteSaveError = useProjectStore(state => state.drawingError?.startsWith("Could not save geometry") ?? false);
  const measuring = useProjectStore(state => state.scene3dMeasureTool !== "none");
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [workflowStep, setWorkflowStep] = useState("site");
  const [headerWorkflowSlot, setHeaderWorkflowSlot] = useState<HTMLElement | null>(null);
  const [headerSaveSlot, setHeaderSaveSlot] = useState<HTMLElement | null>(null);
  const [headerMenuSlot, setHeaderMenuSlot] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const syncHeaderSlots = () => {
      const wf = document.getElementById("workspace-header-workflow-slot");
      const sv = document.getElementById("workspace-header-save-slot");
      const mn = document.getElementById("workspace-header-menu-slot");
      setHeaderWorkflowSlot((prev) => (prev === wf ? prev : wf));
      setHeaderSaveSlot((prev) => (prev === sv ? prev : sv));
      setHeaderMenuSlot((prev) => (prev === mn ? prev : mn));
    };
    syncHeaderSlots();
    const observer = new MutationObserver(syncHeaderSlots);
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);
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

  const saveSiteGeometry = async (patch: { boundary_geojson?: GeoJSONGeometry; alignment_geojson?: GeoJSONGeometry }) => {
    await api.put(`/api/projects/${projectId}`, patch);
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
      const detail = (event as CustomEvent<{ projectId?: number; scenarioId?: number }>).detail;
      if (!detail?.projectId || detail.projectId === projectId) {
        void load({ silent: true }).finally(() => {
          window.dispatchEvent(new CustomEvent("geoai:model-revision-refresh", { detail: { projectId, scenarioId: detail?.scenarioId } }));
        });
      }
    };
    window.addEventListener("geoai:model-updated", onModelUpdated);
    return () => {
      window.removeEventListener("geoai:design-job-started", onDesignJobStarted);
      window.removeEventListener("geoai:model-updated", onModelUpdated);
    };
  }, [projectId, setActiveJob, load]);

  const modelEditor = useEditableModelEditor({
    project,
    scenario,
    localSandbox: false,
    onSaved: () => load({ silent: true }),
  });

  if (loading) return <ProjectLoading />;
  if (error || !project)
    return <ProjectError error={error || "Project not found"} onRetry={load} />;
  const generating = isJobGenerating(activeJob);

  const liveModelUrl = modelFile?.file_url ?? null;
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

  const hasUnsavedSiteGeometry = Boolean(pendingSave || drawnBoundary || drawnAlignment);
  const canSaveModel = Boolean(modelEditor.dirty && modelEditor.canPersist && !modelEditor.platformPreview);
  const handleUnifiedSave = async () => {
    const store = useProjectStore.getState();
    if (store.geometrySaving) return;
    if (hasUnsavedSiteGeometry && /^(draw|edit)-/.test(store.activeTool)) {
      useProjectStore.setState({ drawingError: "Finish the current sketch before saving your drafts." });
      return;
    }
    try {
      if (canSaveModel) await toastPromise(modelEditor.save(), {
        loading: "Saving model revision…",
        success: "Model revision saved",
        error: "Model save failed; draft retained",
      });
    } catch {
      return; // Preserve the remaining drafts after a failed model save.
    }
    if (hasUnsavedSiteGeometry && useProjectStore.getState().project?.id === projectId) {
      window.dispatchEvent(new CustomEvent("geoai:save-project", { detail: { scope: "all" } }));
    }
  };
  const savingDrafts = modelEditor.saving || savingSiteGeometry;
  const canSave = canSaveModel || hasUnsavedSiteGeometry;
  const saveButtonLabel = savingDrafts
    ? "Saving…"
    : canSaveModel && hasUnsavedSiteGeometry
      ? "Save all"
      : !canSaveModel && hasUnsavedSiteGeometry
        ? "Save site"
        : canSaveModel ? "Save model" : modelEditor.dirty ? "Save blocked" : modelEditor.baseRevision ? "Saved" : "Save model";
  const saveStatus = savingDrafts ? "Saving changes" : modelEditor.saveError || siteSaveError ? "Save failed" :
    canSave ? "Unsaved changes" : modelEditor.dirty ? "Model changes need review before saving" : "";
  const routingFailure = routingIssue(activeJob?.diagnostics?.routing_error);
  const evaluation = readGenerationEvaluation(design?.engineering_evaluation);

  return (
    <div className="engineering-workspace flex flex-1 flex-col min-h-0 overflow-hidden pb-0">
      <dialog ref={generationDialog} onClose={() => setGenerationOpen(false)} aria-label="Structure generation"
        className="m-auto max-h-[85vh] w-[min(28rem,calc(100%-2rem))] overflow-auto rounded-xl border border-border bg-background text-foreground shadow-xl backdrop:bg-black/50">
        <div className="flex justify-between border-b border-border px-3 py-2">
          <h2 className="text-sm font-semibold">Generate structure</h2>
          <button type="button" className="text-xs underline underline-offset-2" onClick={() => generationDialog.current?.close()}>Close</button>
        </div>
        {generationOpen && <StructureGenerationForm key={projectId} projectId={projectId} projectType={project.project_type}
          hasAlignment={Boolean(project.alignment_geojson)} disabled={generating || modelEditor.dirty || hasUnsavedSiteGeometry}
          onSubmitted={() => generationDialog.current?.close()} />}
      </dialog>
      {headerWorkflowSlot && createPortal(
        <div className="workspace-workflow flex items-center" role="group" aria-label="Design workflow">
          <button aria-current={workflowStep === "site" ? "step" : undefined} onClick={() => requestWorkspacePresentation("site")}>Site</button>
          <button aria-current={workflowStep === "model" || workflowStep === "edit" ? "step" : undefined} onClick={() => requestWorkspacePresentation("model")}>3D Model</button>
          <button aria-current={workflowStep === "analysis" ? "step" : undefined} onClick={() => window.dispatchEvent(new Event("geoai:show-analysis"))}>Analyze</button>
          <button aria-current={workflowStep === "review" ? "step" : undefined} onClick={() => window.dispatchEvent(new Event("geoai:show-review"))}>Review</button>
        </div>,
        headerWorkflowSlot,
      )}
      {dockCenterContainer && createPortal(
        <div className="workspace-scene-buttons flex items-center gap-1">
          <div id="workspace-scene-slot" className="flex items-center" />
          <div id="workspace-section-xray-slot" data-popover-placement="bottom" className="flex items-center" />
          <GisLayersPopover projectId={projectId} centerLat={project.center_lat} centerLng={project.center_lng} placement="bottom" />
          <SimulationDockPopover hasPath={Boolean(project.alignment_geojson || modelEditor.document?.components?.length)} placement="bottom" />
        </div>,
        dockCenterContainer,
      )}
      {headerMenuSlot && project && createPortal(
        <WorkspaceMenuBar
          projectId={projectId}
          editor={modelEditor}
          canSave={canSave && !savingDrafts}
          onSave={() => void handleUnifiedSave()}
          hasBoundary={Boolean(project.boundary_geojson || drawnBoundary)}
          hasAlignment={Boolean(project.alignment_geojson || drawnAlignment)}
          hasModel={Boolean(modelEditor.document?.components?.length)}
        />,
        headerMenuSlot,
      )}
      {headerSaveSlot && createPortal(
        <div className="workspace-save flex items-center gap-2">
          {!isPublicDemo && !isLocalSandbox && <Button size="sm" variant="secondary"
            disabled={generating || modelEditor.dirty || hasUnsavedSiteGeometry}
            onClick={() => { setGenerationOpen(true); generationDialog.current?.showModal(); }}>
            Generate
          </Button>}
          <span role="status" className="workspace-save-status text-xs text-muted-foreground">{saveStatus}</span>
          <Button size="sm" variant={canSave && !savingDrafts ? "default" : "secondary"} disabled={!canSave || savingDrafts} title={saveStatus || undefined} onClick={() => void handleUnifiedSave()}>
            {saveButtonLabel === "Saved" && <Check className="size-3.5" aria-hidden="true" />}{saveButtonLabel}
          </Button>
        </div>,
        headerSaveSlot,
      )}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <WorkspaceLayout
          projectId={projectId}
          defaultFocus={false}
          toolbar={pollingError ? <div role="alert" className="flex w-full items-center gap-3 border-l-2 border-warning px-3 py-2 text-warning-text"><span>Job status disconnected. {pollingError} The job may still be running.</span><button type="button" onClick={retryPolling} className="min-h-11 shrink-0 underline underline-offset-4">Retry job status</button></div> : routingFailure ? <GenerationIssueCard issue={routingFailure} /> : evaluation ? <GenerationEvaluationSummary evaluation={evaluation} /> : undefined}
          mapCreditsContainer={mapCreditsContainer}
          dockLeftContainer={dockLeftContainer}
          dockCenterContainer={dockCenterContainer}
          dockRightContainer={dockRightContainer}
          toolRail={<WorkspaceToolRail editor={modelEditor} workflowPhase={workflowStep as "site" | "model" | "edit" | "analysis" | "review"} />}
          mapToolbar={<></>}
          bottomBar={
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
              onDockCenterContainerChange={setDockCenterContainer}
              onDockRightContainerChange={setDockRightContainer}
            />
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
                onSaveSiteGeometry={saveSiteGeometry}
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
      </div>
      <SiteAssistant />
    </div>
  );
}






