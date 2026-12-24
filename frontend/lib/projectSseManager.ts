import {
  subscribeProjectEvents,
  type ProjectEventMessage,
} from "@/lib/project-events";
import type { StandardsImpactItemContract } from "@/lib/generated/stage1";
import type { StudioId } from "@/lib/site-assistant";
import { isValidStudioId } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";

export type ProjectSseStatus = "connected" | "reconnecting" | "closed";

export interface ProjectSseSubscriberHandlers {
  initialSequence?: number;
  onEvent?: (event: ProjectEventMessage) => void;
  onGap?: () => void;
  onStatusChange?: (status: ProjectSseStatus) => void;
}

export interface EngineeringClarificationPauseState {
  projectId: number;
  clarificationId: string | null;
  studioId: StudioId | null;
  title?: string | null;
  message: string;
  clearHeightM?: number | null;
  requiredClearHeightM?: number | null;
  storeyHeightM?: number | null;
  beamDepthM?: number | null;
  plenumM?: number | null;
  questions?: Array<Record<string, unknown>>;
  at: string;
}

interface StreamEntry {
  projectId: number;
  unsubscribe: () => void;
  status: ProjectSseStatus;
  lastSeq: number;
  subscribers: Set<ProjectSseSubscriberHandlers>;
}

const streams = new Map<number, StreamEntry>();
const clarificationPauseByProject = new Map<number, EngineeringClarificationPauseState>();
const clarificationListeners = new Set<(projectId: number) => void>();

function notifyClarificationListeners(projectId: number): void {
  for (const listener of Array.from(clarificationListeners)) {
    listener(projectId);
  }
}

function normalizeStandardsImpactItem(raw: unknown): StandardsImpactItemContract | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const sourceKey =
    typeof r.sourceKey === "string"
      ? r.sourceKey
      : typeof r.source_key === "string"
        ? r.source_key
        : null;
  const standardName =
    typeof r.standardName === "string"
      ? r.standardName
      : typeof r.standard_name === "string"
        ? r.standard_name
        : null;
  const jurisdiction =
    typeof r.jurisdiction === "string" ? r.jurisdiction : "IN";
  const impactStatus =
    typeof r.impactStatus === "string"
      ? r.impactStatus
      : typeof r.impact_status === "string"
        ? r.impact_status
        : null;
  if (!sourceKey || !standardName || !impactStatus) return null;

  const affectedRaw = r.affectedElementIds ?? r.affected_element_ids;
  return {
    sourceKey,
    standardName,
    pinnedEdition:
      typeof r.pinnedEdition === "string"
        ? r.pinnedEdition
        : typeof r.pinned_edition === "string"
          ? r.pinned_edition
          : null,
    latestEdition:
      typeof r.latestEdition === "string"
        ? r.latestEdition
        : typeof r.latest_edition === "string"
          ? r.latest_edition
          : null,
    amendment: typeof r.amendment === "string" ? r.amendment : "",
    jurisdiction,
    impactStatus: impactStatus as StandardsImpactItemContract["impactStatus"],
    localAdoptionStatus: (
      typeof r.localAdoptionStatus === "string"
        ? r.localAdoptionStatus
        : typeof r.local_adoption_status === "string"
          ? r.local_adoption_status
          : "ADOPTED"
    ) as StandardsImpactItemContract["localAdoptionStatus"],
    accessRights: (
      typeof r.accessRights === "string"
        ? r.accessRights
        : typeof r.access_rights === "string"
          ? r.access_rights
          : "PUBLIC_OPEN"
    ) as StandardsImpactItemContract["accessRights"],
    offlineFallback: Boolean(r.offlineFallback ?? r.offline_fallback),
    signoffTransferred: false,
    affectedElementIds: Array.isArray(affectedRaw)
      ? affectedRaw.filter((x): x is string => typeof x === "string")
      : [],
    unresolvedQuestion:
      typeof r.unresolvedQuestion === "string"
        ? r.unresolvedQuestion
        : typeof r.unresolved_question === "string"
          ? r.unresolved_question
          : null,
    sourceSha256:
      typeof r.sourceSha256 === "string"
        ? r.sourceSha256
        : typeof r.source_sha256 === "string"
          ? r.source_sha256
          : null,
  };
}

function applyWave2StoreSync(projectId: number, ev: ProjectEventMessage): void {
  const store = useProjectStore.getState();
  if (store.project?.id && store.project.id !== projectId) return;

  const payload = (ev.payload ?? {}) as Record<string, unknown>;
  const eventStudio =
    isValidStudioId(ev.studio_id)
      ? ev.studio_id
      : isValidStudioId(payload.studioId)
        ? (payload.studioId as StudioId)
        : isValidStudioId(payload.target_studio)
          ? (payload.target_studio as StudioId)
          : isValidStudioId(payload.studio_id)
            ? (payload.studio_id as StudioId)
            : null;

  if (ev.event_type === "draft.stale") {
    const draftId = typeof payload.draft_id === "string" ? payload.draft_id : null;
    if (store.activeDraft && (!draftId || store.activeDraft.draftId === draftId)) {
      store.setIsDraftStale(true);
      store.setActiveDraft({ ...store.activeDraft, status: "STALE" });
    }
    return;
  }

  if (ev.event_type === "model.revision_saved" || ev.event_type === "studio.published") {
    if (store.activeDraft) {
      const snap = store.activeDraft.sourceSnapshot;
      const incomingRev = ev.revision_id;
      const incomingEtag = ev.etag;
      const baseChanged =
        (typeof incomingRev === "number" &&
          typeof snap.federatedRevisionId === "number" &&
          incomingRev > snap.federatedRevisionId) ||
        (typeof incomingEtag === "string" &&
          typeof snap.federatedEtag === "string" &&
          incomingEtag !== snap.federatedEtag);
      if (baseChanged) {
        store.setIsDraftStale(true);
      }
    }
    return;
  }

  if (ev.event_type === "assistant.draft_accepted") {
    const nested =
      payload.receipt && typeof payload.receipt === "object"
        ? (payload.receipt as Record<string, unknown>)
        : null;
    const src = nested ?? payload;
    const receiptId =
      typeof src.receiptId === "string"
        ? src.receiptId
        : typeof src.receipt_id === "string"
          ? src.receipt_id
          : null;
    const draftId =
      typeof src.draftId === "string"
        ? src.draftId
        : typeof src.draft_id === "string"
          ? src.draft_id
          : typeof payload.draft_id === "string"
            ? payload.draft_id
            : null;
    if (receiptId) {
      const existing = store.latestReceipt;
      const acceptedTargetRaw = src.acceptedTarget ?? src.accepted_target;
      const acceptedTarget =
        acceptedTargetRaw === "project_head" ||
        acceptedTargetRaw === "working_branch" ||
        acceptedTargetRaw === "new_project"
          ? acceptedTargetRaw
          : (existing?.acceptedTarget ?? "project_head");
      const pubStateRaw = src.publicationState ?? src.publication_state;
      const publicationState =
        pubStateRaw === "PENDING_ARTIFACTS" ||
        pubStateRaw === "PUBLISHED" ||
        pubStateRaw === "FAILED_RETRYABLE" ||
        pubStateRaw === "DEAD_LETTER"
          ? pubStateRaw
          : (existing?.publicationState ?? "PENDING_ARTIFACTS");
      const modelRevisionId =
        typeof src.modelRevisionId === "number"
          ? src.modelRevisionId
          : typeof src.revision_id === "number"
            ? src.revision_id
            : typeof ev.revision_id === "number"
              ? ev.revision_id
              : (existing?.modelRevisionId ?? null);
      const pendingJobsRaw = src.pendingArtifactJobs ?? src.pending_artifact_jobs;
      const pendingArtifactJobs =
        typeof pendingJobsRaw === "number"
          ? pendingJobsRaw
          : publicationState === "PUBLISHED"
            ? 0
            : (existing?.pendingArtifactJobs ?? 0);
      store.setLatestReceipt({
        receiptId,
        draftId: draftId ?? existing?.draftId ?? store.activeDraft?.draftId ?? "",
        projectId:
          typeof src.projectId === "number"
            ? src.projectId
            : typeof src.project_id === "number"
              ? src.project_id
              : projectId,
        modelRevisionId,
        clientRequestId:
          typeof src.clientRequestId === "string"
            ? src.clientRequestId
            : typeof src.client_request_id === "string"
              ? src.client_request_id
              : (existing?.clientRequestId ?? ""),
        acceptedTarget,
        publicationState,
        pendingArtifactJobs,
        createdAt:
          typeof src.createdAt === "string"
            ? src.createdAt
            : typeof src.created_at === "string"
              ? src.created_at
              : (existing?.createdAt ?? new Date().toISOString()),
      });
    }
    if (draftId && store.activeDraft?.draftId === draftId) {
      store.setActiveDraft({ ...store.activeDraft, status: "ACCEPTED" });
    }
    return;
  }

  if (ev.event_type === "artifacts.published") {
    const receiptId = typeof payload.receipt_id === "string" ? payload.receipt_id : null;
    if (store.latestReceipt && (!receiptId || store.latestReceipt.receiptId === receiptId)) {
      store.setLatestReceipt({
        ...store.latestReceipt,
        publicationState: "PUBLISHED",
        pendingArtifactJobs: 0,
      });
    }
    return;
  }

  if (ev.event_type === "revalidation.queued" || ev.event_type === "revalidation.started") {
    const updatingMap =
      payload.updatingByStudio && typeof payload.updatingByStudio === "object"
        ? (payload.updatingByStudio as Record<string, unknown>)
        : null;
    if (updatingMap) {
      for (const [k, v] of Object.entries(updatingMap)) {
        if (isValidStudioId(k)) {
          store.setStudioUpdating(k, Boolean(v));
        }
      }
    }
    const targets: StudioId[] = [];
    if (eventStudio && !updatingMap) targets.push(eventStudio);
    if (Array.isArray(payload.target_studios)) {
      for (const s of payload.target_studios) {
        if (isValidStudioId(s) && !targets.includes(s)) targets.push(s);
      }
    }
    for (const studio of targets) {
      store.setStudioUpdating(studio, true);
    }
    return;
  }

  if (
    ev.event_type === "engineering_clarification" ||
    ev.event_type === "clarification.required" ||
    ev.event_type === "revalidation.clarification_required" ||
    (ev.event_type.startsWith("revalidation.") &&
      (typeof payload.pending_clarification_id === "string" ||
        typeof payload.clarification_id === "string" ||
        Boolean(payload.clarification_required)))
  ) {
    const updatingMap =
      payload.updatingByStudio && typeof payload.updatingByStudio === "object"
        ? (payload.updatingByStudio as Record<string, unknown>)
        : null;
    if (updatingMap) {
      for (const [k, v] of Object.entries(updatingMap)) {
        if (isValidStudioId(k)) {
          store.setStudioUpdating(k, Boolean(v));
        }
      }
    } else if (eventStudio) {
      store.setStudioUpdating(eventStudio, false);
    }
    const clarificationId =
      typeof payload.pending_clarification_id === "string"
        ? payload.pending_clarification_id
        : typeof payload.clarification_id === "string"
          ? payload.clarification_id
          : typeof payload.clarificationId === "string"
            ? payload.clarificationId
            : null;
    const title = typeof payload.title === "string" ? payload.title : null;
    const message =
      typeof payload.contextSummary === "string"
        ? payload.contextSummary
        : typeof payload.plain_english_reason === "string"
          ? payload.plain_english_reason
          : typeof payload.message === "string"
            ? payload.message
            : typeof payload.question === "string"
              ? payload.question
              : typeof payload.summary === "string"
                ? payload.summary
                : "Clear height or engineering clarification required before continuing.";
    const clearHeightM =
      typeof payload.clear_headroom_m === "number"
        ? payload.clear_headroom_m
        : typeof payload.clear_height_m === "number"
          ? payload.clear_height_m
          : null;
    const requiredClearHeightM =
      typeof payload.required_clear_height_m === "number"
        ? payload.required_clear_height_m
        : typeof payload.ceiling_clear_height_m === "number"
          ? payload.ceiling_clear_height_m
          : null;
    if (store.activeReviewPackage && clarificationId) {
      store.setActiveReviewPackage({
        ...store.activeReviewPackage,
        pendingClarificationId: clarificationId,
      });
    }
    store.setErrorBanner(message);
    if (eventStudio) {
      const triggerStudio = isValidStudioId(payload.trigger_studio)
        ? (payload.trigger_studio as StudioId)
        : eventStudio;
      store.upsertRevalidationRun({
        trigger_studio: triggerStudio,
        target_studio: eventStudio,
        status: "attention_required",
        summary: message,
      });
    }
    const pauseState: EngineeringClarificationPauseState = {
      projectId,
      clarificationId,
      studioId: eventStudio,
      title,
      message,
      clearHeightM,
      requiredClearHeightM,
      storeyHeightM: typeof payload.storey_height_m === "number" ? payload.storey_height_m : null,
      beamDepthM: typeof payload.beam_depth_m === "number" ? payload.beam_depth_m : null,
      plenumM: typeof payload.plenum_m === "number" ? payload.plenum_m : null,
      questions: Array.isArray(payload.questions)
        ? (payload.questions as Array<Record<string, unknown>>)
        : undefined,
      at: ev.created_at ?? new Date().toISOString(),
    };
    clarificationPauseByProject.set(projectId, pauseState);
    notifyClarificationListeners(projectId);
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("struvo:engineering-clarification", { detail: pauseState }),
      );
    }
    store.pushStudioActivity({
      eventType: ev.event_type,
      summary: message,
      studioId: eventStudio,
      at: ev.created_at ?? undefined,
    });
    return;
  }

  if (ev.event_type.startsWith("revalidation.")) {
    const updatingMap =
      payload.updatingByStudio && typeof payload.updatingByStudio === "object"
        ? (payload.updatingByStudio as Record<string, unknown>)
        : null;
    if (updatingMap) {
      for (const [k, v] of Object.entries(updatingMap)) {
        if (isValidStudioId(k)) {
          store.setStudioUpdating(k, Boolean(v));
        }
      }
    } else {
      const targets: StudioId[] = [];
      if (eventStudio) targets.push(eventStudio);
      if (Array.isArray(payload.target_studios)) {
        for (const s of payload.target_studios) {
          if (isValidStudioId(s) && !targets.includes(s)) targets.push(s);
        }
      }
      for (const studio of targets) {
        store.setStudioUpdating(studio, false);
      }
    }
    if (ev.event_type === "revalidation.completed" && clarificationPauseByProject.has(projectId)) {
      clarificationPauseByProject.delete(projectId);
      notifyClarificationListeners(projectId);
    }
    return;
  }

  if (ev.event_type === "standards.update_detected") {
    const rawItems = Array.isArray(payload.items) ? payload.items : [];
    const normalizedItems = rawItems
      .map(normalizeStandardsImpactItem)
      .filter((x): x is StandardsImpactItemContract => x !== null);
    if (normalizedItems.length > 0) {
      store.setStandardsImpacts(normalizedItems, {
        checkedAt: ev.created_at ?? undefined,
      });
    } else if (payload.impact) {
      const single = normalizeStandardsImpactItem(payload.impact);
      if (single) {
        store.upsertStandardsImpact(single);
      }
    }
    const summary =
      typeof payload.plain_english_summary === "string"
        ? payload.plain_english_summary
        : typeof payload.summary === "string"
          ? payload.summary
          : "Updated engineering standard detected for project";
    store.pushStudioActivity({
      eventType: ev.event_type,
      summary,
      studioId: eventStudio,
      at: ev.created_at ?? undefined,
    });
    return;
  }

  if (ev.event_type === "cad2d.ambient_findings") {
    const summary =
      typeof payload.plain_english_summary === "string"
        ? payload.plain_english_summary
        : typeof payload.summary === "string"
          ? payload.summary
          : "Ambient 2D CAD check findings updated";
    store.pushStudioActivity({
      eventType: ev.event_type,
      summary,
      studioId: eventStudio,
      at: ev.created_at ?? undefined,
    });
  }
}

export const projectSseManager = {
  acquire(projectId: number, handlers: ProjectSseSubscriberHandlers): () => void {
    if (!Number.isSafeInteger(projectId) || projectId <= 0) {
      return () => {};
    }
    let entry = streams.get(projectId);
    if (!entry) {
      const subscribers = new Set<ProjectSseSubscriberHandlers>();
      subscribers.add(handlers);
      const createdEntry: StreamEntry = {
        projectId,
        unsubscribe: () => {},
        status: "reconnecting",
        lastSeq: Math.max(0, handlers.initialSequence ?? 0),
        subscribers,
      };
      streams.set(projectId, createdEntry);
      createdEntry.unsubscribe = subscribeProjectEvents({
        projectId,
        initialSequence: createdEntry.lastSeq,
        onEvent: (ev) => {
          if (ev.sequence > createdEntry.lastSeq) {
            createdEntry.lastSeq = ev.sequence;
          }
          applyWave2StoreSync(projectId, ev);
          for (const sub of Array.from(createdEntry.subscribers)) {
            sub.onEvent?.(ev);
          }
        },
        onGap: () => {
          for (const sub of Array.from(createdEntry.subscribers)) {
            sub.onGap?.();
          }
        },
        onStatusChange: (status) => {
          createdEntry.status = status;
          for (const sub of Array.from(createdEntry.subscribers)) {
            sub.onStatusChange?.(status);
          }
        },
      });
      entry = createdEntry;
    } else {
      entry.subscribers.add(handlers);
      if (entry.status !== "closed") {
        handlers.onStatusChange?.(entry.status);
      }
    }

    let released = false;
    return () => {
      if (released) return;
      released = true;
      const current = streams.get(projectId);
      if (!current) return;
      current.subscribers.delete(handlers);
      if (current.subscribers.size === 0) {
        streams.delete(projectId);
        current.unsubscribe();
      }
    };
  },

  getActiveStreamCount(projectId?: number): number {
    if (typeof projectId === "number") {
      return streams.has(projectId) ? 1 : 0;
    }
    return streams.size;
  },

  getClarificationPause(projectId: number): EngineeringClarificationPauseState | null {
    return clarificationPauseByProject.get(projectId) ?? null;
  },

  clearClarificationPause(projectId: number): void {
    if (clarificationPauseByProject.delete(projectId)) {
      notifyClarificationListeners(projectId);
    }
    const store = useProjectStore.getState();
    if (store.activeReviewPackage?.pendingClarificationId) {
      store.setActiveReviewPackage({
        ...store.activeReviewPackage,
        pendingClarificationId: null,
      });
    }
  },

  subscribeClarificationPause(listener: (projectId: number) => void): () => void {
    clarificationListeners.add(listener);
    return () => {
      clarificationListeners.delete(listener);
    };
  },
};

export function resetProjectSseManagerForTests(): void {
  for (const entry of streams.values()) {
    entry.subscribers.clear();
    try {
      entry.unsubscribe();
    } catch {
      // ignore teardown errors in test cleanup
    }
  }
  streams.clear();
  clarificationPauseByProject.clear();
  clarificationListeners.clear();
}
