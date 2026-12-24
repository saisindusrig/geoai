"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Crosshair,
  GitMerge,
  Loader2,
  ShieldCheck,
  X,
} from "lucide-react";
import type {
  Staged2DDiffMetadata,
  VisualConflictDetail,
  VisualConflictEntityValue,
} from "@/lib/cad2d-api";
import type { DraftConflictContract } from "@/lib/generated/stage1";
import {
  resolveDraftConflict,
  type AssistantDraftDetailResponse,
} from "@/lib/site-assistant";
import { formatApiErrorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export type ConflictResolutionOption = NonNullable<
  DraftConflictContract["chosenResolution"]
>;

const RESOLUTION_LABELS: Record<ConflictResolutionOption, string> = {
  keep_mine: "Keep Mine",
  use_ai: "Use AI",
  keep_both: "Keep Both",
  manual_merge: "Manual Merge",
};

const DEFAULT_RESOLUTION_OPTIONS: ConflictResolutionOption[] = [
  "keep_mine",
  "use_ai",
  "keep_both",
  "manual_merge",
];

export interface VisualConflictPickerProps {
  projectId?: number | null;
  onFocusBbox?: (bbox: [number, number, number, number]) => void;
  onResolved?: (res: AssistantDraftDetailResponse) => void;
}

function formatPointPair(pt?: [number, number]): string {
  if (!pt || pt.length < 2) return "";
  return `(${pt[0].toFixed(2)}, ${pt[1].toFixed(2)})`;
}

function formatConflictValue(val?: VisualConflictEntityValue | null): {
  headline: string;
  coords: string | null;
} {
  if (!val) {
    return { headline: "Removed / Omitted", coords: null };
  }
  const headline =
    typeof val.label === "string" && val.label.trim().length > 0
      ? val.label
      : val.start && val.end
        ? `${Math.hypot(val.end[0] - val.start[0], val.end[1] - val.start[1]).toFixed(2)} m`
        : val.center && typeof val.radius_m === "number"
          ? `R ${val.radius_m.toFixed(2)} m`
          : "Geometry edit";
  let coords: string | null = null;
  if (val.start && val.end) {
    coords = `${formatPointPair(val.start)} -> ${formatPointPair(val.end)}`;
  } else if (val.center) {
    coords = `Center ${formatPointPair(val.center)}${typeof val.radius_m === "number" ? ` · r=${val.radius_m.toFixed(2)} m` : ""}`;
  } else if (Array.isArray(val.vertices) && val.vertices.length > 0) {
    coords = `${val.vertices.length} vertices`;
  }
  return { headline, coords };
}

export default function VisualConflictPicker({
  projectId,
  onFocusBbox,
  onResolved,
}: VisualConflictPickerProps) {
  const conflicts = useProjectStore((s) => s.conflicts);
  const activeDraft = useProjectStore((s) => s.activeDraft);
  const activeReviewPackage = useProjectStore((s) => s.activeReviewPackage);
  const staged2dDiff = useProjectStore((s) => s.staged2dDiff);
  const draftBusyAction = useProjectStore((s) => s.draftBusyAction);
  const draftError = useProjectStore((s) => s.draftError);

  const setActiveDraft = useProjectStore((s) => s.setActiveDraft);
  const setActiveReviewPackage = useProjectStore((s) => s.setActiveReviewPackage);
  const setConflicts = useProjectStore((s) => s.setConflicts);
  const resolveConflictInState = useProjectStore((s) => s.resolveConflictInState);
  const setStaged2dDiff = useProjectStore((s) => s.setStaged2dDiff);
  const setDraftBusyAction = useProjectStore((s) => s.setDraftBusyAction);
  const setDraftError = useProjectStore((s) => s.setDraftError);

  const [collapsed, setCollapsed] = useState(false);

  const allConflicts =
    conflicts.length > 0 ? conflicts : (activeReviewPackage?.conflicts ?? []);
  if (allConflicts.length === 0) {
    return null;
  }

  const diffMeta = (staged2dDiff ?? null) as Staged2DDiffMetadata | null;
  const detailsById: Record<string, VisualConflictDetail> =
    diffMeta?.conflict_details_by_id ?? {};
  const preservedIds = diffMeta?.preserved_omitted_ids ?? [];
  const recalcSummary = diffMeta?.recalculation_summary;
  const unresolvedCount = allConflicts.filter((c) => !c.resolved).length;

  const handleResolve = async (
    conflict: DraftConflictContract,
    resolution: ConflictResolutionOption,
  ) => {
    const draftId = activeDraft?.draftId ?? conflict.draftId;
    if (!draftId) {
      resolveConflictInState(conflict.conflictId, resolution);
      return;
    }
    setDraftBusyAction(`resolve-${conflict.conflictId}`);
    setDraftError(null);
    try {
      const res = await resolveDraftConflict(draftId, conflict.conflictId, resolution);
      if (res.draft) setActiveDraft(res.draft);
      if (res.reviewPackage) setActiveReviewPackage(res.reviewPackage);
      setConflicts(res.conflicts ?? res.reviewPackage?.conflicts ?? []);

      const nextRaw = (res.staged2dSummary ?? res.staged2dDiff) as
        | Staged2DDiffMetadata
        | null
        | undefined;
      if (nextRaw !== undefined) {
        if (nextRaw === null) {
          setStaged2dDiff(null);
        } else {
          setStaged2dDiff({
            ...diffMeta,
            ...nextRaw,
            added: nextRaw.added ?? 0,
            modified: nextRaw.modified ?? 0,
            removed: nextRaw.removed ?? 0,
            conflict_details_by_id:
              nextRaw.conflict_details_by_id ?? diffMeta?.conflict_details_by_id,
            preserved_omitted_ids:
              nextRaw.preserved_omitted_ids ?? diffMeta?.preserved_omitted_ids,
            recalculation_summary:
              nextRaw.recalculation_summary ?? diffMeta?.recalculation_summary,
          } as Staged2DDiffMetadata);
        }
      }
      onResolved?.(res);
    } catch (err) {
      setDraftError(formatApiErrorMessage(err));
    } finally {
      setDraftBusyAction(null);
    }
  };

  if (collapsed) {
    return (
      <div
        role="region"
        aria-label="2D Merge Conflicts"
        data-testid="visual-conflict-picker"
        data-project-id={projectId ?? activeDraft?.projectId ?? ""}
        className="pointer-events-auto absolute right-3 top-3 z-30"
      >
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-warning/50 bg-card px-2.5 py-1.5 text-[11px] font-semibold text-foreground shadow-md hover:bg-surface-hover"
        >
          <GitMerge className="size-3.5 text-warning-text" aria-hidden="true" />
          <span>
            2D Conflicts ({unresolvedCount} unresolved)
          </span>
        </button>
      </div>
    );
  }

  return (
    <section
      role="region"
      aria-label="2D Merge Conflicts"
      data-testid="visual-conflict-picker"
      data-project-id={projectId ?? activeDraft?.projectId ?? ""}
      className="pointer-events-auto absolute right-3 top-3 z-30 flex max-h-[calc(100%-24px)] w-[360px] max-w-[calc(100%-24px)] flex-col overflow-hidden rounded-xl border border-border bg-card text-xs text-foreground shadow-xl"
    >
      {/* Header */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-background-secondary px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <GitMerge className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <div className="min-w-0">
            <h3 className="truncate text-[12px] font-semibold text-foreground">
              2D Merge Conflict Picker
            </h3>
            <p className="text-[10.5px] text-muted-foreground">
              {unresolvedCount > 0
                ? `${unresolvedCount} conflict${unresolvedCount === 1 ? "" : "s"} require choice`
                : "All merge conflicts resolved (staged preview)"}
            </p>
          </div>
        </div>
        <button
          type="button"
          aria-label="Minimize 2D conflict picker"
          onClick={() => setCollapsed(true)}
          className="cursor-pointer rounded p-1 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Body */}
      <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto p-3">
        {preservedIds.length > 0 && (
          <div
            data-testid="visual-conflict-preserved-banner"
            className="flex items-start gap-1.5 rounded-lg border border-border bg-info-muted px-2.5 py-1.5 text-[10.5px] text-info-text"
          >
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              Preserved elements omitted from incoming DXF:{" "}
              <strong className="font-mono">{preservedIds.join(", ")}</strong>
            </span>
          </div>
        )}

        {recalcSummary && (
          <div
            data-testid="visual-conflict-recalc-summary"
            className="rounded-lg border border-border bg-background-secondary px-2.5 py-1.5 text-[10.5px] text-muted-foreground"
          >
            <span className="font-semibold text-foreground">DAG Recalculation: </span>
            <span>
              {Array.isArray(recalcSummary.recalculated_nodes)
                ? `${recalcSummary.recalculated_nodes.length} nodes updated`
                : "Updated"}
              {typeof recalcSummary.unpriced_item_count === "number" &&
              recalcSummary.unpriced_item_count > 0
                ? ` · ${recalcSummary.unpriced_item_count} unpriced BOQ item(s)`
                : ""}
            </span>
          </div>
        )}

        <ul className="space-y-2.5">
          {allConflicts.map((conflict) => {
            const detail =
              detailsById[conflict.conflictId] ??
              detailsById[conflict.entityOrComponentId];
            const currentFmt = formatConflictValue(detail?.current_value);
            const incomingFmt = formatConflictValue(detail?.incoming_value);
            const options: ConflictResolutionOption[] =
              conflict.resolutionOptions && conflict.resolutionOptions.length > 0
                ? conflict.resolutionOptions
                : DEFAULT_RESOLUTION_OPTIONS;
            const isBusy = draftBusyAction === `resolve-${conflict.conflictId}`;

            return (
              <li
                key={conflict.conflictId}
                data-testid={`visual-conflict-item-${conflict.conflictId}`}
                className="space-y-2 rounded-lg border border-border bg-background-secondary p-2.5 text-[11px]"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-mono font-semibold text-foreground">
                        {detail?.entity_id ?? conflict.entityOrComponentId}
                      </span>
                      {detail?.element_kind && (
                        <span className="rounded bg-card px-1.5 py-0.5 text-[9.5px] font-medium uppercase text-muted-foreground ring-1 ring-border">
                          {detail.element_kind}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[10.5px] text-muted-foreground">
                      {conflict.description}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {detail?.bbox_world && onFocusBbox && (
                      <button
                        type="button"
                        aria-label={`Focus ${conflict.entityOrComponentId} on canvas`}
                        title="Zoom to conflict on 2D canvas"
                        onClick={() => onFocusBbox(detail.bbox_world!)}
                        className="cursor-pointer rounded border border-border bg-card p-1 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
                      >
                        <Crosshair className="size-3" aria-hidden="true" />
                      </button>
                    )}
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase",
                        conflict.resolved
                          ? "bg-success-muted text-success-text"
                          : "bg-warning-muted text-warning-text",
                      )}
                    >
                      {conflict.resolved ? (
                        <>
                          <CheckCircle2 className="size-2.5" aria-hidden="true" />
                          <span>
                            {conflict.chosenResolution
                              ? (RESOLUTION_LABELS[conflict.chosenResolution] ??
                                conflict.chosenResolution)
                              : "Resolved"}
                          </span>
                        </>
                      ) : (
                        <>
                          <AlertTriangle className="size-2.5" aria-hidden="true" />
                          <span>
                            {(detail?.conflict_subtype ?? conflict.conflictKind).replaceAll(
                              "_",
                              " ",
                            )}
                          </span>
                        </>
                      )}
                    </span>
                  </div>
                </div>

                {/* Side-by-side Current vs Incoming Comparison */}
                {(detail?.current_value !== undefined ||
                  detail?.incoming_value !== undefined) && (
                  <div
                    data-testid={`visual-conflict-diff-${conflict.conflictId}`}
                    className="grid grid-cols-2 gap-1.5"
                  >
                    <div className="rounded-md border border-border bg-card p-2">
                      <div className="text-[9.5px] font-semibold uppercase tracking-wide text-muted-foreground">
                        Current (Mine)
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] font-semibold text-foreground">
                        {currentFmt.headline}
                      </div>
                      {currentFmt.coords && (
                        <div className="mt-0.5 truncate font-mono text-[9.5px] text-muted-foreground">
                          {currentFmt.coords}
                        </div>
                      )}
                    </div>

                    <div className="rounded-md border border-border bg-card p-2">
                      <div className="text-[9.5px] font-semibold uppercase tracking-wide text-muted-foreground">
                        Incoming (AI / DXF)
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] font-semibold text-primary">
                        {incomingFmt.headline}
                      </div>
                      {incomingFmt.coords && (
                        <div className="mt-0.5 truncate font-mono text-[9.5px] text-muted-foreground">
                          {incomingFmt.coords}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Resolution Controls */}
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {options.map((opt) => {
                    const isChosen =
                      conflict.resolved && conflict.chosenResolution === opt;
                    return (
                      <button
                        key={opt}
                        type="button"
                        disabled={draftBusyAction !== null}
                        aria-pressed={isChosen}
                        data-testid={`visual-conflict-${conflict.conflictId}-${opt}`}
                        onClick={() => void handleResolve(conflict, opt)}
                        className={cn(
                          "inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-[10.5px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                          isChosen
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-card text-foreground hover:bg-surface-hover",
                        )}
                      >
                        {isBusy && <Loader2 className="size-3 animate-spin" aria-hidden="true" />}
                        <span>{RESOLUTION_LABELS[opt] ?? opt}</span>
                      </button>
                    );
                  })}
                </div>
              </li>
            );
          })}
        </ul>

        {draftError && (
          <p
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive-muted px-2.5 py-1.5 text-[10.5px] text-destructive-text"
          >
            {draftError}
          </p>
        )}
      </div>
    </section>
  );
}
