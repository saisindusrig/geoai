"use client";

import { AlertTriangle, CheckCircle2, Layers } from "lucide-react";
import { useProjectStore } from "@/stores/projectStore";

export interface PipelineStageCardPayload {
  action?: string;
  revision_id?: number | null;
  event_sequence?: number;
  summary?: string;
  paused_for_review?: boolean;
  unlocked_parts?: string[];
  stale_parts?: string[];
  draft_id?: string;
  part?: {
    zone_id: string;
    part_id: string;
    title: string;
    state: string;
    stale_reason?: string;
  };
  pipeline?: {
    stage?: string;
    concept?: { title?: string; status?: string };
  };
}

export function PipelineStageCard({
  payload,
  onSendPrompt: _unusedOnSendPrompt,
}: {
  payload: PipelineStageCardPayload;
  onSendPrompt?: (prompt: string) => void;
}) {
  void _unusedOnSendPrompt;
  const part = payload.part;
  const concept = payload.pipeline?.concept;
  const title = part ? part.title : concept?.title ? `Stage 0 · ${concept.title}` : "Project Pipeline Update";
  const status = part ? part.state : concept?.status ?? payload.action ?? "updated";
  const needsHumanReview =
    Boolean(payload.paused_for_review) ||
    concept?.status === "draft" ||
    part?.state === "awaiting_review" ||
    Boolean(payload.draft_id);

  const openCombinedReview = () => {
    const store = useProjectStore.getState();
    store.setReviewDrawerOpen(true);
    store.setIsDraftPreviewActive(true);
  };

  const openStageReview = () => {
    const store = useProjectStore.getState();
    store.setActiveWorkflowStage("review");
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("geoai:show-review"));
    }
  };

  return (
    <div
      data-testid="pipeline-stage-card"
      className="my-2 rounded-lg border border-border bg-card p-3 text-xs text-foreground shadow-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-foreground">
          <Layers className="size-3.5 text-primary" aria-hidden="true" />
          <span>{title}</span>
        </div>
        <span className="rounded-full bg-secondary px-2 py-0.5 text-[10px] font-medium uppercase text-muted-foreground">
          {String(status).replace("_", " ")}
        </span>
      </div>

      {payload.summary && <p className="mt-1.5 text-muted-foreground">{payload.summary}</p>}

      {payload.paused_for_review && (
        <p className="mt-1.5 flex items-center gap-1 text-[11px] font-medium text-warning-text">
          <CheckCircle2 className="size-3.5" aria-hidden="true" />
          Paused for your review. Inspect the 3D viewport and approve in Review before unlocking the next part.
        </p>
      )}

      {(payload.stale_parts?.length ?? 0) > 0 && (
        <p className="mt-1.5 flex items-center gap-1 text-[11px] text-warning-text">
          <AlertTriangle className="size-3.5" aria-hidden="true" />
          Reopened for re-check: {payload.stale_parts!.join(", ")}
        </p>
      )}

      {needsHumanReview && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {payload.draft_id && (
            <button
              type="button"
              onClick={openCombinedReview}
              className="cursor-pointer rounded bg-primary px-2.5 py-1 text-[11px] font-medium text-primary-foreground transition hover:opacity-90"
            >
              Open Draft Review
            </button>
          )}
          <button
            type="button"
            onClick={openStageReview}
            className="cursor-pointer rounded border border-border bg-background-secondary px-2.5 py-1 text-[11px] font-medium text-foreground transition hover:bg-surface-hover"
          >
            Open Stage Review
          </button>
        </div>
      )}
    </div>
  );
}
