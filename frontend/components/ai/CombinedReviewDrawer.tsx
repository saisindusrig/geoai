"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  EyeOff,
  FileWarning,
  Layers,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import type {
  DraftConflictContract,
} from "@/lib/generated/stage1";
import {
  acceptAssistantDraft,
  dismissAssistantDraft,
  normalizeStaged2DDiff,
  reconcileReceiptArtifacts,
  refreshStaleDraft,
  resolveDraftConflict,
  type AssistantDraftDiff2D,
} from "@/lib/site-assistant";
import { formatApiErrorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export interface CombinedReviewDrawerProps {
  projectId?: number | null;
  actorRole?: "owner" | "editor" | "reviewer" | "viewer";
  onAccepted?: (receipt: import("@/lib/generated/stage1").AcceptanceReceiptContract) => void;
  onDismissed?: (draftId: string) => void;
  onOpenStageReview?: () => void;
}

const RESOLUTION_LABELS: Record<
  NonNullable<DraftConflictContract["chosenResolution"]>,
  string
> = {
  keep_mine: "Keep Mine",
  use_ai: "Use AI",
  keep_both: "Keep Both",
  manual_merge: "Manual Merge",
};

const READINESS_TONE: Record<string, string> = {
  PROFESSIONALLY_APPROVED: "bg-success-muted text-success-text border-success/40",
  COMPUTATIONALLY_VERIFIED: "bg-info-muted text-info-text border-primary/40",
  DETAILED: "bg-secondary text-foreground border-border",
  PRELIMINARY: "bg-warning-muted text-warning-text border-warning/40",
  CONCEPTUAL: "bg-secondary text-muted-foreground border-border",
};

function makeRequestId(prefix: string): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function CombinedReviewDrawer({
  projectId,
  actorRole,
  onAccepted,
  onDismissed,
  onOpenStageReview,
}: CombinedReviewDrawerProps) {
  const activeDraft = useProjectStore((s) => s.activeDraft);
  const activeReviewPackage = useProjectStore((s) => s.activeReviewPackage);
  const latestReceipt = useProjectStore((s) => s.latestReceipt);
  const isDraftPreviewActive = useProjectStore((s) => s.isDraftPreviewActive);
  const isDraftStale = useProjectStore((s) => s.isDraftStale);
  const staged2dDiff = useProjectStore((s) => s.staged2dDiff);
  const staged3dDiff = useProjectStore((s) => s.staged3dDiff);
  const manualDirty2d = useProjectStore((s) => s.manualDirty2d);
  const manualDirty3d = useProjectStore((s) => s.manualDirty3d);
  const reviewDrawerOpen = useProjectStore((s) => s.reviewDrawerOpen);
  const draftBusyAction = useProjectStore((s) => s.draftBusyAction);
  const draftError = useProjectStore((s) => s.draftError);
  const conflicts = useProjectStore((s) => s.conflicts);
  const gatewayDisabled = useProjectStore((s) => s.gatewayDisabled);
  const pipelineActorRole = useProjectStore((s) => s.pipelineActorRole);
  const studioWorkingStates = useProjectStore((s) => s.studioWorkingStates);
  const activeStudio = useProjectStore((s) => s.activeStudio);

  const setActiveDraft = useProjectStore((s) => s.setActiveDraft);
  const setActiveReviewPackage = useProjectStore((s) => s.setActiveReviewPackage);
  const setLatestReceipt = useProjectStore((s) => s.setLatestReceipt);
  const setIsDraftPreviewActive = useProjectStore((s) => s.setIsDraftPreviewActive);
  const setIsDraftStale = useProjectStore((s) => s.setIsDraftStale);
  const setStaged2dDiff = useProjectStore((s) => s.setStaged2dDiff);
  const setStaged3dDiff = useProjectStore((s) => s.setStaged3dDiff);
  const setManualDirty2d = useProjectStore((s) => s.setManualDirty2d);
  const setManualDirty3d = useProjectStore((s) => s.setManualDirty3d);
  const setReviewDrawerOpen = useProjectStore((s) => s.setReviewDrawerOpen);
  const setDraftBusyAction = useProjectStore((s) => s.setDraftBusyAction);
  const setDraftError = useProjectStore((s) => s.setDraftError);
  const setConflicts = useProjectStore((s) => s.setConflicts);
  const resolveConflictInState = useProjectStore((s) => s.resolveConflictInState);

  const [manualMergeConfirmOpen, setManualMergeConfirmOpen] = useState(false);

  const effectiveRole =
    actorRole ??
    studioWorkingStates[activeStudio]?.permissions?.role ??
    pipelineActorRole ??
    "viewer";

  const hasVisibleContent = Boolean(
    activeDraft || activeReviewPackage || latestReceipt || staged2dDiff || staged3dDiff,
  );
  if (!reviewDrawerOpen || !hasVisibleContent) {
    return null;
  }

  const allConflicts =
    conflicts.length > 0 ? conflicts : (activeReviewPackage?.conflicts ?? []);
  const unresolvedConflicts = allConflicts.filter((c) => !c.resolved);
  const checks = activeReviewPackage?.checks ?? [];
  const assumedInputs = activeReviewPackage?.assumedInputs ?? [];
  const hasUnsupportedOrAssumedChecks =
    assumedInputs.length > 0 ||
    checks.some((c) => c.source === "ASSUMED" || c.status === "UNSUPPORTED");

  const changed2d =
    activeReviewPackage?.changed2DCount ??
    (staged2dDiff ? staged2dDiff.added + staged2dDiff.modified + staged2dDiff.removed : 0);
  const changed3d =
    activeReviewPackage?.changed3DCount ??
    (staged3dDiff ? staged3dDiff.added + staged3dDiff.modified + staged3dDiff.removed : 0);

  const isOwner = effectiveRole === "owner";
  const isEditor = effectiveRole === "editor";
  const isViewerOrReviewer = !isOwner && !isEditor;
  const isNewProjectDraft = activeDraft?.targetScope === "new_project";
  const acceptTarget: "project_head" | "working_branch" | "new_project" = isNewProjectDraft
    ? "new_project"
    : isOwner
      ? "project_head"
      : "working_branch";

  const hasManualDirty = manualDirty2d || manualDirty3d;
  const isCancelledByFlag =
    gatewayDisabled || activeDraft?.status === "CANCELLED_GATEWAY_DISABLED";

  const canAccept =
    Boolean(activeDraft) &&
    !isCancelledByFlag &&
    !isDraftStale &&
    unresolvedConflicts.length === 0 &&
    (isOwner || isEditor || isNewProjectDraft) &&
    draftBusyAction === null;

  const executeAccept = async (discardManualEdits = false) => {
    if (!activeDraft) return;
    setDraftBusyAction("accept");
    setDraftError(null);
    try {
      const receipt = await acceptAssistantDraft(activeDraft.draftId, {
        clientRequestId: makeRequestId("accept"),
        target: acceptTarget,
        expectedPackageHash: activeReviewPackage?.packageHash ?? activeDraft.packageHash,
        ...(isNewProjectDraft
          ? { creationClientRequestId: makeRequestId("create-proj") }
          : {}),
      });
      setLatestReceipt(receipt);
      setActiveDraft({ ...activeDraft, status: "ACCEPTED" });
      setIsDraftPreviewActive(false);
      setManualMergeConfirmOpen(false);
      if (acceptTarget === "project_head" && discardManualEdits) {
        setManualDirty2d(false);
        setManualDirty3d(false);
      }
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("geoai:model-updated", {
            detail: { projectId: receipt.projectId, revisionId: receipt.modelRevisionId, forceRefresh: true },
          }),
        );
      }
      onAccepted?.(receipt);
    } catch (err) {
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  const handlePrimaryAcceptClick = () => {
    if (!canAccept) return;
    if (acceptTarget === "project_head" && hasManualDirty && !manualMergeConfirmOpen) {
      setManualMergeConfirmOpen(true);
      return;
    }
    void executeAccept(false);
  };

  const handleDismiss = async () => {
    if (!activeDraft) {
      setIsDraftPreviewActive(false);
      setStaged2dDiff(null);
      setStaged3dDiff(null);
      setReviewDrawerOpen(false);
      return;
    }
    setDraftBusyAction("dismiss");
    setDraftError(null);
    try {
      await dismissAssistantDraft(activeDraft.draftId);
      const dismissedId = activeDraft.draftId;
      setActiveDraft(null);
      setActiveReviewPackage(null);
      setConflicts([]);
      setIsDraftPreviewActive(false);
      setIsDraftStale(false);
      setStaged2dDiff(null);
      setStaged3dDiff(null);
      setManualMergeConfirmOpen(false);
      setReviewDrawerOpen(false);
      onDismissed?.(dismissedId);
    } catch (err) {
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  const applyStagedDiffsFromDetail = (res: {
    staged2dDiff?: AssistantDraftDiff2D | null;
    staged2dSummary?: AssistantDraftDiff2D | null;
    staged3dDiff?: { added?: number; modified?: number; removed?: number; ghostBoxes?: Array<{ id?: string; label: string; center_m: [number, number, number]; size_m: [number, number, number]; color?: string }> } | null;
    staged3dSummary?: { added?: number; modified?: number; removed?: number; ghostBoxes?: Array<{ id?: string; label: string; center_m: [number, number, number]; size_m: [number, number, number]; color?: string }> } | null;
  }) => {
    const next2d = res.staged2dDiff ?? res.staged2dSummary;
    if (next2d !== undefined) {
      setStaged2dDiff(next2d === null ? null : normalizeStaged2DDiff(next2d));
    }
    const next3d = res.staged3dDiff ?? res.staged3dSummary;
    if (next3d !== undefined) {
      setStaged3dDiff(
        next3d
          ? {
              added: next3d.added ?? 0,
              modified: next3d.modified ?? 0,
              removed: next3d.removed ?? 0,
              ghostBoxes: next3d.ghostBoxes,
            }
          : null,
      );
    }
  };

  const handleRefreshStale = async () => {
    if (!activeDraft) return;
    setDraftBusyAction("refresh");
    setDraftError(null);
    try {
      const res = await refreshStaleDraft(activeDraft.draftId);
      setActiveDraft(res.draft);
      setActiveReviewPackage(res.reviewPackage);
      setConflicts(res.conflicts ?? res.reviewPackage.conflicts ?? []);
      setIsDraftStale(res.draft.status === "STALE");
      applyStagedDiffsFromDetail(res);
    } catch (err) {
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  const handleResolveConflict = async (
    conflictId: string,
    resolution: NonNullable<DraftConflictContract["chosenResolution"]>,
  ) => {
    if (!activeDraft) return;
    setDraftBusyAction(`resolve-${conflictId}`);
    setDraftError(null);
    try {
      const res = await resolveDraftConflict(activeDraft.draftId, conflictId, resolution);
      setActiveDraft(res.draft);
      setActiveReviewPackage(res.reviewPackage);
      setConflicts(res.conflicts ?? res.reviewPackage.conflicts ?? []);
      applyStagedDiffsFromDetail(res);
    } catch (err) {
      resolveConflictInState(conflictId, resolution);
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  const handleReconcileDownloads = async () => {
    if (!latestReceipt) return;
    setDraftBusyAction("reconcile");
    setDraftError(null);
    try {
      const updated = await reconcileReceiptArtifacts(latestReceipt.receiptId);
      setLatestReceipt(updated);
    } catch (err) {
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  const readinessState = activeReviewPackage?.readinessState ?? "PRELIMINARY";
  const readinessTone = READINESS_TONE[readinessState] ?? READINESS_TONE.PRELIMINARY;

  return (
    <section
      role="region"
      aria-label="Review Draft Changes"
      data-testid="combined-review-drawer"
      data-project-id={projectId ?? activeDraft?.projectId ?? ""}
      className="pointer-events-auto absolute bottom-3 left-3 z-[120] flex max-h-[calc(100%-24px)] w-[400px] max-w-[calc(100%-24px)] flex-col overflow-hidden rounded-xl border border-border bg-card text-xs text-foreground shadow-xl"
    >
      {/* Header */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-background-secondary px-3.5 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <Sparkles className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <h2 className="truncate text-[13px] font-semibold text-foreground">
                Review Draft Changes
              </h2>
              <span
                data-testid="combined-review-readiness"
                className={cn(
                  "rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
                  readinessTone,
                )}
              >
                {readinessState.replaceAll("_", " ")}
              </span>
            </div>
            <p className="text-[11px] text-muted-foreground">
              {changed2d} 2D change{changed2d === 1 ? "" : "s"} · {changed3d} 3D change
              {changed3d === 1 ? "" : "s"}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            aria-pressed={isDraftPreviewActive}
            aria-label={isDraftPreviewActive ? "Hide draft overlay" : "Show draft overlay"}
            title={isDraftPreviewActive ? "Hide draft preview overlay" : "Show draft preview overlay"}
            onClick={() => setIsDraftPreviewActive(!isDraftPreviewActive)}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-[10.5px] font-medium transition",
              isDraftPreviewActive
                ? "border-primary bg-info-muted text-info-text"
                : "border-border bg-card text-muted-foreground hover:bg-surface-hover",
            )}
          >
            {isDraftPreviewActive ? (
              <Eye className="size-3.5" aria-hidden="true" />
            ) : (
              <EyeOff className="size-3.5" aria-hidden="true" />
            )}
            <span>Preview</span>
          </button>
          <button
            type="button"
            aria-label="Hide review drawer"
            onClick={() => setReviewDrawerOpen(false)}
            className="cursor-pointer rounded-md p-1 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
        {isCancelledByFlag && (
          <div
            role="status"
            className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning-muted px-3 py-2 text-[11px] text-warning-text"
          >
            <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>Draft gateway is currently in read-only preview mode.</span>
          </div>
        )}

        {/* Stale Banner */}
        {isDraftStale && activeDraft && (
          <div
            role="status"
            data-testid="draft-stale-banner"
            className="flex items-center justify-between gap-2 rounded-lg border border-warning/40 bg-warning-muted px-3 py-2 text-[11px] text-warning-text"
          >
            <div className="flex items-center gap-1.5">
              <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
              <span>Project changed since this draft was prepared.</span>
            </div>
            <button
              type="button"
              disabled={draftBusyAction !== null || isCancelledByFlag}
              onClick={() => void handleRefreshStale()}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md bg-primary px-2 py-1 text-[10.5px] font-semibold text-primary-foreground disabled:opacity-50"
            >
              <RefreshCw
                className={cn("size-3", draftBusyAction === "refresh" && "animate-spin")}
                aria-hidden="true"
              />
              <span>Refresh Stale</span>
            </button>
          </div>
        )}

        {/* Unsaved Manual Edits Preserved Banner */}
        {hasManualDirty && (
          <div
            role="status"
            data-testid="manual-dirty-preserved-banner"
            className="flex items-start gap-2 rounded-lg border border-border bg-background-secondary px-3 py-2 text-[11px] text-foreground"
          >
            <Layers className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
            <span>
              Your unsaved {manualDirty2d && manualDirty3d ? "2D & 3D" : manualDirty2d ? "2D" : "3D"} manual
              edits are preserved and isolated from this draft preview.
            </span>
          </div>
        )}

        {/* Plain-English Owner Summary */}
        {(activeReviewPackage?.ownerSummary || activeDraft?.summary) && (
          <div className="rounded-lg border border-border bg-background-secondary p-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Summary of Proposed Changes
            </p>
            <p className="mt-1 text-xs leading-relaxed text-foreground">
              {activeReviewPackage?.ownerSummary || activeDraft?.summary}
            </p>
          </div>
        )}

        {/* Assumed / Unsupported Checks Disclosure */}
        {(hasUnsupportedOrAssumedChecks || checks.length > 0) && (
          <div className="space-y-2 rounded-lg border border-border bg-card p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                <ShieldCheck className="size-3.5 text-primary" aria-hidden="true" />
                Engineering &amp; Assumptions Check
              </span>
              <span className="text-[10.5px] text-muted-foreground">
                {checks.length} check{checks.length === 1 ? "" : "s"}
              </span>
            </div>

            {assumedInputs.length > 0 && (
              <div className="rounded-md border border-warning/40 bg-warning-muted px-2.5 py-2 text-[11px] text-warning-text">
                <p className="font-semibold">Assumed field inputs (confirm before construction):</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {assumedInputs.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {checks.length > 0 && (
              <ul className="max-h-36 space-y-1.5 overflow-y-auto">
                {checks.map((chk) => {
                  const isFlagged =
                    chk.source === "ASSUMED" ||
                    chk.status === "UNSUPPORTED" ||
                    chk.status === "FAILED";
                  return (
                    <li
                      key={chk.checkId}
                      className={cn(
                        "flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-[11px]",
                        isFlagged
                          ? "border-warning/40 bg-warning-muted text-warning-text"
                          : "border-border bg-background-secondary text-foreground",
                      )}
                    >
                      <div className="min-w-0">
                        <span className="font-medium">{chk.discipline}</span>
                        <span className="ml-1.5 text-muted-foreground">{chk.codeClause}</span>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        {chk.source === "ASSUMED" && (
                          <span className="rounded bg-warning-muted px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-warning-text ring-1 ring-warning/30">
                            ASSUMED
                          </span>
                        )}
                        <span
                          className={cn(
                            "rounded px-1.5 py-0.5 text-[9.5px] font-bold uppercase",
                            chk.status === "PASSED"
                              ? "bg-success-muted text-success-text"
                              : chk.status === "FAILED"
                                ? "bg-destructive-muted text-destructive-text"
                                : "bg-warning-muted text-warning-text",
                          )}
                        >
                          {chk.status}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}

        {/* Conflicts */}
        {allConflicts.length > 0 && (
          <div
            data-testid="draft-conflicts-section"
            className="space-y-2 rounded-lg border border-destructive/40 bg-destructive-muted p-3"
          >
            <div className="flex items-center gap-1.5 font-semibold text-destructive-text">
              <FileWarning className="size-4 shrink-0" aria-hidden="true" />
              <span>
                Conflicts ({unresolvedConflicts.length} unresolved)
              </span>
            </div>
            <ul className="space-y-2">
              {allConflicts.map((conflict) => (
                <li
                  key={conflict.conflictId}
                  data-testid={`draft-conflict-${conflict.conflictId}`}
                  className="space-y-1.5 rounded-md border border-border bg-card p-2.5 text-[11px] text-foreground"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold">
                      {conflict.studioId} · {conflict.entityOrComponentId}
                    </span>
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase",
                        conflict.resolved
                          ? "bg-success-muted text-success-text"
                          : "bg-warning-muted text-warning-text",
                      )}
                    >
                      {conflict.resolved
                        ? `Resolved (${conflict.chosenResolution ?? "done"})`
                        : conflict.conflictKind.replaceAll("_", " ")}
                    </span>
                  </div>
                  <p className="text-muted-foreground">{conflict.description}</p>
                  {!conflict.resolved && (
                    <div className="flex flex-wrap gap-1.5 pt-0.5">
                      {conflict.resolutionOptions.map((opt) => (
                        <button
                          key={opt}
                          type="button"
                          disabled={draftBusyAction !== null}
                          onClick={() => void handleResolveConflict(conflict.conflictId, opt)}
                          className="cursor-pointer rounded-md border border-border bg-background-secondary px-2 py-1 text-[10.5px] font-semibold text-foreground transition hover:bg-surface-hover disabled:opacity-50"
                        >
                          {RESOLUTION_LABELS[opt] ?? opt}
                        </button>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Phase C Artifact Publication Status */}
        {latestReceipt && (
          <div
            data-testid="receipt-publication-banner"
            className={cn(
              "space-y-2 rounded-lg border p-3 text-[11px]",
              latestReceipt.publicationState === "PUBLISHED"
                ? "border-success/40 bg-success-muted text-success-text"
                : "border-info/40 bg-info-muted text-info-text",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold">
                {latestReceipt.publicationState === "PUBLISHED" ? (
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                ) : (
                  <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden="true" />
                )}
                <span>
                  {latestReceipt.publicationState === "PUBLISHED"
                    ? "Downloads ready"
                    : "Preparing downloads…"}
                </span>
              </div>
              {latestReceipt.publicationState !== "PUBLISHED" && (
                <button
                  type="button"
                  disabled={draftBusyAction !== null}
                  onClick={() => void handleReconcileDownloads()}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-border bg-card px-2 py-1 text-[10.5px] font-semibold text-foreground hover:bg-surface-hover disabled:opacity-50"
                >
                  <Download className="size-3" aria-hidden="true" />
                  <span>Reconcile Downloads</span>
                </button>
              )}
            </div>
            {latestReceipt.pendingArtifactJobs > 0 &&
              latestReceipt.publicationState !== "PUBLISHED" && (
                <p className="text-[10.5px] opacity-90">
                  {latestReceipt.pendingArtifactJobs} export artifact
                  {latestReceipt.pendingArtifactJobs === 1 ? "" : "s"} finalizing in background.
                </p>
              )}
          </div>
        )}

        {/* Unsaved Manual Edits Confirmation Dialog (Inline inside non-modal drawer) */}
        {manualMergeConfirmOpen && (
          <div
            data-testid="manual-dirty-accept-confirm"
            className="space-y-2 rounded-lg border border-warning/40 bg-warning-muted p-3 text-[11px] text-warning-text"
          >
            <p className="font-semibold">Unsaved manual edits detected</p>
            <p>
              Choose whether to keep your unsaved manual edits or discard them before accepting
              the working revision into the project head.
            </p>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                disabled={draftBusyAction !== null}
                onClick={() => void executeAccept(false)}
                className="cursor-pointer rounded-md bg-primary px-2.5 py-1 text-[10.5px] font-semibold text-primary-foreground disabled:opacity-50"
              >
                Keep Manual Edits &amp; Accept
              </button>
              <button
                type="button"
                disabled={draftBusyAction !== null}
                onClick={() => void executeAccept(true)}
                className="cursor-pointer rounded-md border border-border bg-card px-2.5 py-1 text-[10.5px] font-semibold text-foreground hover:bg-surface-hover disabled:opacity-50"
              >
                Discard Manual Edits &amp; Accept
              </button>
              <button
                type="button"
                onClick={() => setManualMergeConfirmOpen(false)}
                className="cursor-pointer rounded-md px-2 py-1 text-[10.5px] font-medium text-muted-foreground hover:text-foreground"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {draftError && (
          <p
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive-muted px-3 py-2 text-[11px] text-destructive-text"
          >
            {draftError}
          </p>
        )}
      </div>

      {/* Footer Actions */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-border bg-background-secondary px-3.5 py-2.5">
        {isViewerOrReviewer ? (
          <div className="flex flex-1 items-center justify-between gap-2">
            <span className="text-[11px] font-medium text-muted-foreground">
              Pending Owner Acceptance
            </span>
            {effectiveRole === "reviewer" && onOpenStageReview && (
              <button
                type="button"
                onClick={onOpenStageReview}
                className="cursor-pointer rounded-md border border-border bg-card px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-surface-hover"
              >
                Open Stage Review
              </button>
            )}
          </div>
        ) : (
          <button
            type="button"
            disabled={!canAccept}
            onClick={handlePrimaryAcceptClick}
            data-testid="combined-review-accept-btn"
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-[11.5px] font-semibold text-primary-foreground transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {draftBusyAction === "accept" ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="size-3.5" aria-hidden="true" />
            )}
            <span>
              {isOwner || isNewProjectDraft
                ? "Accept Working Revision"
                : "Save to Studio Draft & Submit for Owner"}
            </span>
          </button>
        )}

        <button
          type="button"
          disabled={draftBusyAction !== null}
          onClick={() => void handleDismiss()}
          data-testid="combined-review-dismiss-btn"
          className="cursor-pointer rounded-lg border border-border bg-card px-3 py-1.5 text-[11.5px] font-semibold text-foreground transition hover:bg-surface-hover disabled:opacity-50"
        >
          Dismiss
        </button>
      </div>
    </section>
  );
}
