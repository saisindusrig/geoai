"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import SiteAssistant from "@/components/ai/SiteAssistant";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import UnifiedStudioViewport from "@/components/viewport/UnifiedStudioViewport";
import { useActiveJobPolling } from "@/hooks/useActiveJobPolling";
import { useEditableModelEditor } from "@/hooks/useEditableModelEditor";
import { useProjectData } from "@/hooks/useProjectData";
import { api, formatApiErrorMessage } from "@/lib/api";
import { newCommandId, subscribeProjectEvents, type ProjectEventMessage } from "@/lib/project-events";
import {
  fetchStudioManifest,
  publishAssistantContext,
  runStudioEngine,
  type AssistantContext,
  type IngestedAttachmentSummary,
  type StudioId,
} from "@/lib/site-assistant";
import {
  studioCollabApi,
  StudioCollabApiError,
  type StudioWorkingStateResponse,
} from "@/lib/studio-collab-api";
import {
  isValidStudioId,
  STUDIO_REGISTRY,
  type StudioWorkflowStage,
} from "@/lib/studio-registry";
import { toast } from "@/lib/toast";
import type { EditableModelComponent, EditableModelDocument, GeoJSONGeometry } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";
import StudioAdvancedDrawer from "./StudioAdvancedDrawer";
import StudioBottomDrawer from "./StudioBottomDrawer";
import StudioStagePanel from "./StudioStagePanel";
import StudioToolRail from "./StudioToolRail";
import StudioTopBar from "./StudioTopBar";

const EVENT_ACTIVITY_LABELS: Record<string, string> = {
  "studio.draft_saved": "Draft saved",
  "studio.published": "Studio updates published to project",
  "studio.approved": "Studio approved",
  "studio.rejected": "Changes requested on studio",
  "studio.rolled_back": "Restored earlier studio version",
  "clash.updated": "Clash check updated",
  "revalidation.started": "Checking impact on connected studios",
  "revalidation.completed": "Connected studio checks passed",
  "revalidation.attention_required": "Connected studio needs review",
  "proposal.created": "New suggested fix ready for review",
  "lease.updated": "Element lock updated",
  "presence.updated": "Collaborator presence updated",
};

function buildInitialPlainValues(studioId: StudioId): Record<string, string | number | boolean> {
  const def = STUDIO_REGISTRY[studioId];
  const out: Record<string, string | number | boolean> = {};
  for (const p of def.plainEnglishParameters) {
    out[p.key] = p.defaultValue;
  }
  return out;
}

export interface StudioShellProps {
  projectId: number;
  initialStudio?: StudioId;
  isLocalSandbox?: boolean;
  navigateOnStudioSwitch?: boolean;
}

export default function StudioShell({
  projectId,
  initialStudio,
  isLocalSandbox = false,
  navigateOnStudioSwitch = true,
}: StudioShellProps) {
  const router = useRouter();
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const setActiveStudio = useProjectStore((s) => s.setActiveStudio);
  const activeWorkflowStage = useProjectStore((s) => s.activeWorkflowStage);
  const setActiveWorkflowStage = useProjectStore((s) => s.setActiveWorkflowStage);
  const studioJurisdiction = useProjectStore((s) => s.studioJurisdiction);
  const setStudioManifest = useProjectStore((s) => s.setStudioManifest);
  const setStudioResult = useProjectStore((s) => s.setStudioResult);
  const setAdvancedDrawerOpen = useProjectStore((s) => s.setAdvancedDrawerOpen);
  const setStudioOverview = useProjectStore((s) => s.setStudioOverview);
  const studioWorkingStates = useProjectStore((s) => s.studioWorkingStates);
  const setStudioWorkingState = useProjectStore((s) => s.setStudioWorkingState);
  const studioPublishHistory = useProjectStore((s) => s.studioPublishHistory);
  const setStudioPublishHistory = useProjectStore((s) => s.setStudioPublishHistory);
  const setStudioPresenceList = useProjectStore((s) => s.setStudioPresenceList);
  const activeModelDiff = useProjectStore((s) => s.activeModelDiff);
  const setActiveModelDiff = useProjectStore((s) => s.setActiveModelDiff);
  const federatedUnderlayOpacity = useProjectStore((s) => s.federatedUnderlayOpacity);
  const studioLayerVisibility = useProjectStore((s) => s.studioLayerVisibility);
  const dirtyDagNodes = useProjectStore((s) => s.dirtyDagNodes);
  const pushStudioActivity = useProjectStore((s) => s.pushStudioActivity);
  const upsertRevalidationRun = useProjectStore((s) => s.upsertRevalidationRun);
  const busyAction = useProjectStore((s) => s.collabBusyAction);
  const setBusyAction = useProjectStore((s) => s.setCollabBusyAction);
  const activeJob = useProjectStore((s) => s.activeJob);

  const [assistantOpen, setAssistantOpen] = useState(false);
  const [briefByStudio, setBriefByStudio] = useState<Partial<Record<StudioId, string>>>({});
  const [plainByStudio, setPlainByStudio] = useState<
    Partial<Record<StudioId, Record<string, string | number | boolean>>>
  >({});
  const [solverParamsByStudio, setSolverParamsByStudio] = useState<
    Partial<Record<StudioId, Record<string, string | number | boolean>>>
  >({});
  const [attachments, setAttachments] = useState<IngestedAttachmentSummary[]>([]);
  const [confirmedInputs, setConfirmedInputs] = useState<string[]>([]);

  const {
    project,
    scenario,
    resolvedModels,
    excavationFile,
    loading,
    error,
    load,
  } = useProjectData(projectId, {
    activeJob,
    localSandbox: isLocalSandbox,
  });

  const { cancelJob, cancelling } = useActiveJobPolling({
    enabled: !isLocalSandbox,
    onCompleted: () => {
      void load({ silent: true });
    },
    onPreviewReady: () => load({ silent: true }),
  });

  const modelEditor = useEditableModelEditor({
    project,
    scenario,
    localSandbox: isLocalSandbox,
    onSaved: () => load({ silent: true }),
  });

  // Sync URL initialStudio into store on mount / route change
  const lastAppliedInitialRef = useRef<string>("");
  useEffect(() => {
    if (!initialStudio) return;
    const resolved = isValidStudioId(initialStudio) ? initialStudio : "architecture";
    const key = `${projectId}:${resolved}`;
    if (lastAppliedInitialRef.current === key) return;
    lastAppliedInitialRef.current = key;
    setActiveStudio(resolved, { pin: true });
  }, [projectId, initialStudio, setActiveStudio]);

  const loadCollaborationData = useCallback(
    async (studioId: StudioId) => {
      if (isLocalSandbox || !Number.isSafeInteger(projectId) || projectId <= 0) return;
      try {
        const [overview, working, history, presence] = await Promise.all([
          studioCollabApi.getOverview(projectId).catch(() => null),
          studioCollabApi.getWorkingModel(projectId, studioId).catch(() => null),
          studioCollabApi.getHistory(projectId, studioId, 30).catch(() => []),
          studioCollabApi.listPresence(projectId).catch(() => []),
        ]);
        if (overview) setStudioOverview(overview);
        if (working) setStudioWorkingState(studioId, working);
        setStudioPublishHistory(studioId, history);
        setStudioPresenceList(presence);
      } catch {
        // Non-fatal in preview/unauthenticated states
      }
    },
    [
      isLocalSandbox,
      projectId,
      setStudioOverview,
      setStudioWorkingState,
      setStudioPublishHistory,
      setStudioPresenceList,
    ],
  );

  // Load studio manifest + collaboration working state
  useEffect(() => {
    if (isLocalSandbox || !Number.isSafeInteger(projectId) || projectId <= 0) return;
    let active = true;
    void fetchStudioManifest(projectId)
      .then((manifest) => {
        if (active) setStudioManifest(manifest);
      })
      .catch(() => {});
    void loadCollaborationData(activeStudio);
    return () => {
      active = false;
    };
  }, [projectId, isLocalSandbox, activeStudio, setStudioManifest, loadCollaborationData]);

  // Subscribe to SSE live events
  useEffect(() => {
    if (isLocalSandbox || !Number.isSafeInteger(projectId) || projectId <= 0) return;
    const handleEvent = (ev: ProjectEventMessage) => {
      const label = EVENT_ACTIVITY_LABELS[ev.event_type];
      if (label) {
        const msg =
          typeof ev.payload?.plain_english_summary === "string"
            ? ev.payload.plain_english_summary
            : typeof ev.payload?.summary === "string"
              ? ev.payload.summary
              : ev.studio_id
                ? `${STUDIO_REGISTRY[ev.studio_id as StudioId]?.label ?? ev.studio_id}: ${label}`
                : label;
        pushStudioActivity({
          eventType: ev.event_type,
          summary: msg,
          studioId: ev.studio_id,
          at: ev.created_at ?? undefined,
        });
      }
      if (ev.event_type.startsWith("revalidation.")) {
        upsertRevalidationRun({
          trigger_studio: (ev.payload?.trigger_studio as StudioId) ?? activeStudio,
          target_studio: (ev.studio_id as StudioId) ?? activeStudio,
          status:
            ev.event_type === "revalidation.started"
              ? "running"
              : ev.event_type === "revalidation.completed"
                ? "passed"
                : "attention_required",
          summary: typeof ev.payload?.summary === "string" ? ev.payload.summary : undefined,
        });
      }
      if (
        ev.event_type.startsWith("studio.") ||
        ev.event_type === "clash.updated" ||
        ev.event_type === "proposal.created" ||
        ev.event_type.startsWith("revalidation.")
      ) {
        void loadCollaborationData(useProjectStore.getState().activeStudio);
      }
      if (ev.event_type === "presence.updated") {
        void studioCollabApi
          .listPresence(projectId)
          .then((list) => setStudioPresenceList(list))
          .catch(() => {});
      }
    };

    const unsubscribe = subscribeProjectEvents({
      projectId,
      onEvent: handleEvent,
      onGap: () => {
        void loadCollaborationData(useProjectStore.getState().activeStudio);
      },
    });
    return () => {
      unsubscribe();
    };
  }, [
    projectId,
    isLocalSandbox,
    activeStudio,
    loadCollaborationData,
    pushStudioActivity,
    upsertRevalidationRun,
    setStudioPresenceList,
  ]);

  // Presence heartbeat
  useEffect(() => {
    if (isLocalSandbox || !Number.isSafeInteger(projectId) || projectId <= 0) return;
    const sendBeat = () => {
      void studioCollabApi
        .heartbeatPresence(projectId, {
          studio_id: activeStudio,
          workflow_stage: activeWorkflowStage,
          selected_element_uid: modelEditor.selectedIds[0] ?? null,
        })
        .then((list) => setStudioPresenceList(list))
        .catch(() => {});
    };
    sendBeat();
    const timer = window.setInterval(sendBeat, 30000);
    return () => window.clearInterval(timer);
  }, [
    projectId,
    isLocalSandbox,
    activeStudio,
    activeWorkflowStage,
    modelEditor.selectedIds,
    setStudioPresenceList,
  ]);

  // Mount SiteAssistant dock slot + sync assistant state
  useEffect(() => {
    window.dispatchEvent(new Event("geoai:workspace-assistant-slots"));
    const onOpenState = (e: Event) => {
      setAssistantOpen(Boolean((e as CustomEvent<boolean>).detail));
    };
    window.addEventListener("geoai:assistant-open-state", onOpenState);
    return () => window.removeEventListener("geoai:assistant-open-state", onOpenState);
  }, []);

  // Listen to legacy inspector/stage triggers cleanly
  useEffect(() => {
    const onOpenInspector = () => setAdvancedDrawerOpen(true);
    const onShowAnalysis = () => setActiveWorkflowStage("analyze");
    const onShowReview = () => setActiveWorkflowStage("review");
    window.addEventListener("geoai:open-studio-inspector", onOpenInspector);
    window.addEventListener("geoai:show-analysis", onShowAnalysis);
    window.addEventListener("geoai:show-review", onShowReview);
    return () => {
      window.removeEventListener("geoai:open-studio-inspector", onOpenInspector);
      window.removeEventListener("geoai:show-analysis", onShowAnalysis);
      window.removeEventListener("geoai:show-review", onShowReview);
    };
  }, [setAdvancedDrawerOpen, setActiveWorkflowStage]);

  const currentWorkingState: StudioWorkingStateResponse | null =
    studioWorkingStates[activeStudio] ?? null;

  // Publish studio + workflow context to SiteAssistant
  useEffect(() => {
    const extendedContext: AssistantContext & Record<string, unknown> = {
      project_id: projectId,
      revision_id: modelEditor.baseRevision?.id ?? null,
      selected_ids: modelEditor.selectedIds,
      dirty: modelEditor.dirty,
      active_studio: activeStudio,
      activeStudio,
      activeStage: activeWorkflowStage,
      workingRevision: currentWorkingState?.working_revision_number ?? null,
      openClashes: currentWorkingState?.open_clashes_for_studio?.length ?? 0,
      staleDependencies: [
        ...dirtyDagNodes,
        ...(currentWorkingState?.upstream_update_summaries ?? []),
      ],
    };
    publishAssistantContext(extendedContext);
  }, [
    projectId,
    modelEditor.baseRevision?.id,
    modelEditor.selectedIds,
    modelEditor.dirty,
    activeStudio,
    activeWorkflowStage,
    currentWorkingState?.working_revision_number,
    currentWorkingState?.open_clashes_for_studio?.length,
    currentWorkingState?.upstream_update_summaries,
    dirtyDagNodes,
  ]);

  const effectivePlainValues = useMemo(
    () => ({
      ...buildInitialPlainValues(activeStudio),
      ...(plainByStudio[activeStudio] ?? {}),
    }),
    [activeStudio, plainByStudio],
  );

  const effectiveSolverParams = useMemo(
    () => ({
      ...STUDIO_REGISTRY[activeStudio].defaultParameters,
      ...((currentWorkingState?.authoritative_doc?.studio_parameters as Record<
        string,
        string | number | boolean
      >) ?? {}),
      ...(solverParamsByStudio[activeStudio] ?? {}),
    }),
    [activeStudio, currentWorkingState?.authoritative_doc?.studio_parameters, solverParamsByStudio],
  );

  const currentBrief = briefByStudio[activeStudio] ?? "";

  const handleSelectStudio = (nextStudio: StudioId) => {
    setActiveStudio(nextStudio);
    setActiveModelDiff(null);
    if (navigateOnStudioSwitch && !isLocalSandbox && Number.isSafeInteger(projectId) && projectId > 0) {
      router.push(`/projects/${projectId}/studios/${nextStudio}`);
    }
  };

  const handleChangePlainParam = (
    key: string,
    value: string | number | boolean,
    solverPatch?: Record<string, unknown>,
  ) => {
    setPlainByStudio((prev) => ({
      ...prev,
      [activeStudio]: {
        ...buildInitialPlainValues(activeStudio),
        ...(prev[activeStudio] ?? {}),
        [key]: value,
      },
    }));
    if (solverPatch) {
      setSolverParamsByStudio((prev) => ({
        ...prev,
        [activeStudio]: {
          ...(prev[activeStudio] ?? {}),
          ...(solverPatch as Record<string, string | number | boolean>),
        },
      }));
    }
  };

  const activeStudioComponents = useMemo<EditableModelComponent[]>(() => {
    const workingComps = currentWorkingState?.authoritative_doc?.components;
    if (Array.isArray(workingComps) && workingComps.length > 0 && !modelEditor.dirty) {
      return workingComps;
    }
    return modelEditor.document?.components ?? workingComps ?? [];
  }, [currentWorkingState?.authoritative_doc?.components, modelEditor.document?.components, modelEditor.dirty]);

  // Merge active studio's components with visible federated underlay components for UnifiedStudioViewport
  const viewportEditableModel = useMemo<EditableModelDocument | null>(() => {
    const baseDoc = modelEditor.document;
    const underlay = (currentWorkingState?.federated_underlay_components ?? []).filter((comp) => {
      const meta = comp.metadata as { owner_studio?: StudioId; ownership?: { owner_studio?: StudioId } } | undefined;
      const owner = meta?.ownership?.owner_studio ?? meta?.owner_studio;
      return !owner || studioLayerVisibility[owner] !== false;
    });

    if (!baseDoc && activeStudioComponents.length === 0 && underlay.length === 0) {
      return null;
    }
    const seenIds = new Set<string>();
    const combined: EditableModelComponent[] = [];
    for (const c of activeStudioComponents) {
      if (c?.id && !seenIds.has(c.id)) {
        seenIds.add(c.id);
        combined.push(c);
      }
    }
    for (const u of underlay) {
      if (u?.id && !seenIds.has(u.id)) {
        seenIds.add(u.id);
        combined.push(u);
      }
    }
    return {
      schema_version: baseDoc?.schema_version ?? 1,
      project_id: projectId,
      scenario_id: baseDoc?.scenario_id ?? scenario?.id ?? 0,
      project_type: baseDoc?.project_type ?? project?.project_type ?? "building",
      units: baseDoc?.units ?? "metric",
      origin: baseDoc?.origin ?? { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: baseDoc?.generator_parameters ?? effectiveSolverParams,
      components: combined,
      metadata: baseDoc?.metadata ?? { source: "studio_working_model", frame: "local_enu_meters" },
    };
  }, [
    modelEditor.document,
    activeStudioComponents,
    currentWorkingState?.federated_underlay_components,
    studioLayerVisibility,
    projectId,
    scenario?.id,
    project?.project_type,
    effectiveSolverParams,
  ]);

  const handleTransformSyncTo2D = async (
    changes: Array<{ id: string; transform: EditableModelComponent["transform"] }>,
  ) => {
    if (isLocalSandbox || changes.length === 0) return;
    const patchMap = new Map(changes.map((c) => [c.id, c.transform]));
    const baseComponents =
      activeStudioComponents.length > 0
        ? activeStudioComponents
        : (modelEditor.document?.components ?? []);
    const mergedComponents = baseComponents.map((comp) => {
      const nextTransform = patchMap.get(comp.id);
      return nextTransform ? { ...comp, transform: nextTransform } : comp;
    });
    try {
      let etag = currentWorkingState?.working_etag ?? "";
      if (!etag) {
        const working = await studioCollabApi.getWorkingModel(projectId, activeStudio);
        etag = working.working_etag;
      }
      const saved = await studioCollabApi.saveDraft(
        projectId,
        activeStudio,
        {
          components: mergedComponents as unknown as Array<Record<string, unknown>>,
          studio_parameters: effectiveSolverParams,
          comment: "3D transform sync to working model",
        },
        etag,
      );
      setStudioWorkingState(activeStudio, saved);
      await loadCollaborationData(activeStudio);
    } catch (err) {
      toast("Could not sync 3D edit to studio draft", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    }
  };

  const handleSaveDraft = async () => {
    if (isLocalSandbox) return;
    setBusyAction("save_draft");
    try {
      const etag = currentWorkingState?.working_etag ?? "";
      const next = await studioCollabApi.saveDraft(
        projectId,
        activeStudio,
        {
          components: activeStudioComponents as unknown as Array<Record<string, unknown>>,
          studio_parameters: effectiveSolverParams,
          comment: "Draft saved from studio workspace",
        },
        etag,
      );
      setStudioWorkingState(activeStudio, next);
      if (modelEditor.dirty && modelEditor.canPersist) {
        await modelEditor.save().catch(() => undefined);
      }
      toast(`${STUDIO_REGISTRY[activeStudio].label} draft saved`, { variant: "success" });
      await loadCollaborationData(activeStudio);
    } catch (err) {
      toast("Could not save draft", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handlePublish = async () => {
    if (isLocalSandbox) return;
    setBusyAction("publish");
    try {
      let working = currentWorkingState;
      if (modelEditor.dirty && working?.working_etag) {
        working = await studioCollabApi.saveDraft(
          projectId,
          activeStudio,
          {
            components: activeStudioComponents as unknown as Array<Record<string, unknown>>,
            studio_parameters: effectiveSolverParams,
          },
          working.working_etag,
        );
        setStudioWorkingState(activeStudio, working);
      }
      const etag = working?.working_etag ?? "";
      const published = await studioCollabApi.publish(
        projectId,
        activeStudio,
        {
          command_id: newCommandId(`pub-${activeStudio}`),
          comment: `Published ${STUDIO_REGISTRY[activeStudio].label} studio changes`,
        },
        etag,
      );
      setStudioWorkingState(activeStudio, published);
      toast(`${STUDIO_REGISTRY[activeStudio].label} published to project`, {
        variant: "success",
      });
      await loadCollaborationData(activeStudio);
      await load({ silent: true });
    } catch (err) {
      toast("Publish blocked", {
        variant: "error",
        description:
          err instanceof StudioCollabApiError
            ? err.message
            : formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handlePullUpdates = async () => {
    if (isLocalSandbox) return;
    setBusyAction("pull");
    try {
      const updated = await studioCollabApi.pull(projectId, activeStudio, {
        preserve_draft: true,
      });
      setStudioWorkingState(activeStudio, updated);
      toast("Reference updates pulled (your draft was preserved)", { variant: "success" });
      await loadCollaborationData(activeStudio);
    } catch (err) {
      toast("Could not pull updates", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const executeStudioRun = async (actionTag: "run_plan" | "analyze") => {
    if (isLocalSandbox) return;
    setBusyAction(actionTag);
    try {
      const payload = await runStudioEngine(projectId, activeStudio, {
        jurisdiction: studioJurisdiction,
        prompt: currentBrief.trim(),
        parameters: effectiveSolverParams,
        persist_revision: true,
        target: "working_model",
        confirmed_inputs: confirmedInputs,
        ...(scenario?.id ? { scenario_id: scenario.id } : {}),
        ...(attachments.length > 0
          ? { attachment_ids: attachments.map((a) => a.attachment_id) }
          : {}),
      });
      setStudioResult(activeStudio, payload);
      toast(
        actionTag === "run_plan"
          ? `${STUDIO_REGISTRY[activeStudio].label} layout created in draft`
          : `${STUDIO_REGISTRY[activeStudio].label} safety check complete`,
        { variant: payload.independent_verification?.passed ? "success" : "default" },
      );
      await loadCollaborationData(activeStudio);
      await load({ silent: true });
      if (actionTag === "run_plan") {
        setActiveWorkflowStage("design");
      }
    } catch (err) {
      toast("Check failed", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyProposal = async (proposalId: string) => {
    setBusyAction(`proposal-apply-${proposalId}`);
    try {
      const next = await studioCollabApi.applyProposal(projectId, activeStudio, proposalId);
      setStudioWorkingState(activeStudio, next);
      toast("Suggested fix applied to your draft", { variant: "success" });
    } catch (err) {
      toast("Could not apply fix", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDismissProposal = async (proposalId: string) => {
    setBusyAction(`proposal-dismiss-${proposalId}`);
    try {
      const next = await studioCollabApi.dismissProposal(projectId, activeStudio, proposalId);
      setStudioWorkingState(activeStudio, next);
    } catch (err) {
      toast("Could not dismiss suggestion", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCompareDraftVsPublished = async () => {
    setBusyAction("compare");
    try {
      const diff = await studioCollabApi.compareStudio(projectId, activeStudio, {
        compareDraft: true,
      });
      setActiveModelDiff(diff);
    } catch (err) {
      toast("Could not compare changes", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApprove = async () => {
    setBusyAction("approve");
    try {
      const next = await studioCollabApi.approve(projectId, activeStudio, {});
      setStudioWorkingState(activeStudio, next);
      toast(`${STUDIO_REGISTRY[activeStudio].label} approved`, { variant: "success" });
      await loadCollaborationData(activeStudio);
    } catch (err) {
      toast("Approval blocked", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleReject = async (reason: string): Promise<boolean> => {
    setBusyAction("reject");
    try {
      const next = await studioCollabApi.reject(projectId, activeStudio, { reason });
      setStudioWorkingState(activeStudio, next);
      toast(`Feedback sent for ${STUDIO_REGISTRY[activeStudio].label}`, { variant: "default" });
      await loadCollaborationData(activeStudio);
      return true;
    } catch (err) {
      toast("Could not submit feedback", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
      return false;
    } finally {
      setBusyAction(null);
    }
  };

  const handleRollback = async (
    targetRevisionId: number,
    reason: string,
  ): Promise<boolean> => {
    setBusyAction("rollback");
    try {
      const next = await studioCollabApi.rollback(projectId, activeStudio, {
        target_revision_id: targetRevisionId,
        scope: "studio",
        reason,
        command_id: newCommandId(`rollback-${activeStudio}`),
      });
      setStudioWorkingState(activeStudio, next);
      toast(`Restored version #${targetRevisionId}`, { variant: "success" });
      await loadCollaborationData(activeStudio);
      await load({ silent: true });
      return true;
    } catch (err) {
      toast("Restore failed", {
        variant: "error",
        description: formatApiErrorMessage(err),
      });
      return false;
    } finally {
      setBusyAction(null);
    }
  };

  const handleJumpToBlocker = (studioId?: StudioId | null, stage?: StudioWorkflowStage) => {
    if (studioId && isValidStudioId(studioId) && studioId !== activeStudio) {
      handleSelectStudio(studioId);
    }
    setActiveWorkflowStage(stage ?? "review");
  };

  if (loading) return <ProjectLoading />;
  if (error || !project) {
    return <ProjectError error={error || "Project not found"} onRetry={load} />;
  }

  return (
    <div
      data-testid="studio-shell"
      data-active-studio={activeStudio}
      data-active-stage={activeWorkflowStage}
      className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-white text-[#0F172A] dark:bg-[#25272B] dark:text-[#F1F2F4]"
    >
      {/* Zone 1: Single 52px Top Bar */}
      <StudioTopBar
        project={project}
        workingState={currentWorkingState}
        dirtyDraft={modelEditor.dirty}
        busyAction={busyAction}
        assistantOpen={assistantOpen}
        onSelectStudio={handleSelectStudio}
        onSelectStage={setActiveWorkflowStage}
        onSaveDraft={() => void handleSaveDraft()}
        onPublish={() => void handlePublish()}
        onPullUpdates={() => void handlePullUpdates()}
        onToggleAssistant={() =>
          window.dispatchEvent(new Event("geoai:toggle-site-assistant"))
        }
      />

      {/* Middle 3 Zones + Assistant Dock */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Zone 2: 56px Tool Rail */}
        <StudioToolRail
          projectId={project.id}
          editor={modelEditor}
          onOpenAdvanced={() => setAdvancedDrawerOpen(true)}
          onRunCheck={() => void executeStudioRun("analyze")}
        />

        {/* Zone 3: Primary Spatial Canvas (~72% area) */}
        <main className="relative min-h-0 min-w-0 flex-1 overflow-hidden bg-[#F8FAFC] dark:bg-[#18191C]">
          <UnifiedStudioViewport
            project={project}
            modelUrl={null}
            excavationUrl={excavationFile?.file_url}
            resolvedModels={resolvedModels}
            onSaveSiteGeometry={async (patch: {
              boundary_geojson?: GeoJSONGeometry;
              alignment_geojson?: GeoJSONGeometry;
            }) => {
              await api.put(`/api/projects/${projectId}`, patch);
              void load({ silent: true });
            }}
            onLocationChange={async (lng: number, lat: number, name: string) => {
              await api.put(`/api/projects/${projectId}`, {
                center_lng: lng,
                center_lat: lat,
                location_name: name,
              });
              void load({ silent: true });
            }}
            onGenerate={() => void executeStudioRun("run_plan")}
            onAnalyze={() => setActiveWorkflowStage("analyze")}
            onGenerationCompleted={() => void load({ silent: true })}
            onDraftSynced={() => void loadCollaborationData(activeStudio)}
            onCancelJob={cancelJob}
            cancellingJob={cancelling}
            editor={modelEditor}
            editableModel={viewportEditableModel}
            modelRevisionId={modelEditor.baseRevision?.id}
            selectedComponentIds={modelEditor.selectedIds}
            onSelectComponent={(id, additive) => modelEditor.select(id, additive)}
            activeWorkflowStage={activeWorkflowStage}
            activeStudio={activeStudio}
            federatedUnderlayOpacity={federatedUnderlayOpacity}
            activeModelDiff={activeModelDiff}
            onTransformSyncTo2D={(changes) => {
              void handleTransformSyncTo2D(changes);
            }}
          />
        </main>

        {/* Zone 4: Contextual Stage Inspector Panel */}
        <StudioStagePanel
          project={project}
          editor={modelEditor}
          workingState={currentWorkingState}
          historyItems={studioPublishHistory[activeStudio] ?? []}
          dirtyDraft={modelEditor.dirty}
          busyAction={busyAction}
          brief={currentBrief}
          onChangeBrief={(next) =>
            setBriefByStudio((prev) => ({ ...prev, [activeStudio]: next }))
          }
          plainValues={effectivePlainValues}
          solverParams={effectiveSolverParams}
          onChangePlainParam={handleChangePlainParam}
          attachments={attachments}
          onAttachmentAdded={(att) => setAttachments((prev) => [...prev, att])}
          confirmedInputs={confirmedInputs}
          onToggleConfirmedInput={(key) =>
            setConfirmedInputs((prev) =>
              prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
            )
          }
          onSaveDraft={() => void handleSaveDraft()}
          onPublish={() => void handlePublish()}
          onPullUpdates={() => void handlePullUpdates()}
          onApplyPlanAndContinue={() => void executeStudioRun("run_plan")}
          onRunAnalysis={() => void executeStudioRun("analyze")}
          onApplyProposal={(id) => void handleApplyProposal(id)}
          onDismissProposal={(id) => void handleDismissProposal(id)}
          onCompareDraftVsPublished={() => void handleCompareDraftVsPublished()}
          onClearDiff={() => setActiveModelDiff(null)}
          onApprove={() => void handleApprove()}
          onReject={handleReject}
          onRollback={handleRollback}
          onJumpToBlocker={handleJumpToBlocker}
          onOpenAdvanced={() => setAdvancedDrawerOpen(true)}
        />

        {/* Docked SiteAssistant Slot */}
        <div id="workspace-assistant-slot" className="min-h-0 shrink-0" />
      </div>

      {/* Zone 5: Collapsible Bottom Drawer (collapsed by default) */}
      <StudioBottomDrawer
        projectId={project.id}
        historyItems={studioPublishHistory[activeStudio] ?? []}
        onFocusComponent={(id) => modelEditor.select(id, false)}
      />

      {/* Slide-Over Advanced Engineering Drawer */}
      <StudioAdvancedDrawer
        projectId={project.id}
        scenarioId={scenario?.id ?? null}
        editor={modelEditor}
        onRevisionCommitted={() => {
          void loadCollaborationData(activeStudio);
          void load({ silent: true });
        }}
      />

      <SiteAssistant />
    </div>
  );
}
