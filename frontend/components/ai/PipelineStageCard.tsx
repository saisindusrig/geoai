"use client";

import { CheckCircle2, Layers, AlertTriangle } from "lucide-react";

export interface PipelineStageCardPayload {
  action?: string;
  revision_id?: number | null;
  event_sequence?: number;
  summary?: string;
  paused_for_review?: boolean;
  unlocked_parts?: string[];
  stale_parts?: string[];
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
  onSendPrompt,
}: {
  payload: PipelineStageCardPayload;
  onSendPrompt?: (prompt: string) => void;
}) {
  const part = payload.part;
  const concept = payload.pipeline?.concept;
  const title = part ? part.title : concept?.title ? `Stage 0 · ${concept.title}` : "Project Pipeline Update";
  const status = part ? part.state : concept?.status ?? payload.action ?? "updated";

  return (
    <div
      data-testid="pipeline-stage-card"
      className="my-2 rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-800 shadow-xs dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-[#F1F2F4]">
          <Layers className="size-3.5 text-teal-700 dark:text-white" />
          <span>{title}</span>
        </div>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium uppercase text-slate-700 dark:bg-[#1E2024] dark:text-[#D1D5DB]">
          {String(status).replace("_", " ")}
        </span>
      </div>

      {payload.summary && <p className="mt-1.5 text-slate-600 dark:text-[#B8C0CC]">{payload.summary}</p>}

      {payload.paused_for_review && (
        <p className="mt-1.5 flex items-center gap-1 text-[11px] font-medium text-amber-800 dark:text-[#FCD581]">
          <CheckCircle2 className="size-3.5 text-amber-600 dark:text-[#F5B94A]" />
          Paused for your review. Inspect the 3D viewport and approve before unlocking the next part.
        </p>
      )}

      {(payload.stale_parts?.length ?? 0) > 0 && (
        <p className="mt-1.5 flex items-center gap-1 text-[11px] text-orange-800 dark:text-[#FDBA74]">
          <AlertTriangle className="size-3.5 text-orange-500" />
          Reopened for re-check: {payload.stale_parts!.join(", ")}
        </p>
      )}

      {onSendPrompt && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {concept?.status === "draft" && !part && (
            <button
              type="button"
              onClick={() => onSendPrompt("Approve the project concept and unlock the first stage parts.")}
              className="rounded bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
            >
              Approve Concept
            </button>
          )}
          {part?.state === "awaiting_review" && (
            <button
              type="button"
              onClick={() => onSendPrompt(`Approve pipeline part ${part.zone_id}:${part.part_id}.`)}
              className="rounded bg-emerald-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-800"
            >
              Approve Part
            </button>
          )}
        </div>
      )}
    </div>
  );
}
