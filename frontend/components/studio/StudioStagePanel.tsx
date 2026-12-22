"use client";

import { Sliders } from "lucide-react";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { IngestedAttachmentSummary, StudioId } from "@/lib/site-assistant";
import type {
  StudioPublishHistoryItem,
  StudioWorkingStateResponse,
} from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY, type StudioWorkflowStage } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";
import AnalyzeStagePanel from "./AnalyzeStagePanel";
import DeliverStagePanel from "./DeliverStagePanel";
import DesignStagePanel from "./DesignStagePanel";
import PlanStagePanel from "./PlanStagePanel";
import ReviewStagePanel from "./ReviewStagePanel";

const STAGES: Array<{ id: StudioWorkflowStage; label: string }> = [
  { id: "plan", label: "Plan" },
  { id: "design", label: "Design" },
  { id: "analyze", label: "Analyze" },
  { id: "review", label: "Review" },
  { id: "deliver", label: "Deliver" },
];

export interface StudioStagePanelProps {
  project: Project;
  editor: EditableModelEditor;
  workingState: StudioWorkingStateResponse | null;
  historyItems: StudioPublishHistoryItem[];
  dirtyDraft: boolean;
  busyAction: string | null;
  brief: string;
  onChangeBrief: (next: string) => void;
  plainValues: Record<string, string | number | boolean>;
  solverParams: Record<string, string | number | boolean>;
  onChangePlainParam: (
    key: string,
    value: string | number | boolean,
    solverPatch?: Record<string, unknown>,
  ) => void;
  attachments: IngestedAttachmentSummary[];
  onAttachmentAdded: (item: IngestedAttachmentSummary) => void;
  confirmedInputs: string[];
  onToggleConfirmedInput: (key: string) => void;
  onSaveDraft: () => void;
  onPublish: () => void;
  onPullUpdates: () => void;
  onApplyPlanAndContinue: () => void;
  onRunAnalysis: () => void;
  onApplyProposal: (proposalId: string) => void;
  onDismissProposal: (proposalId: string) => void;
  onCompareDraftVsPublished: () => void;
  onClearDiff: () => void;
  onApprove: () => void;
  onReject: (reason: string) => Promise<boolean> | boolean;
  onRollback: (targetRevisionId: number, reason: string) => Promise<boolean> | boolean;
  onJumpToBlocker: (studioId?: StudioId | null, stage?: StudioWorkflowStage) => void;
  onOpenAdvanced: () => void;
}

export default function StudioStagePanel({
  project,
  editor,
  workingState,
  historyItems,
  dirtyDraft,
  busyAction,
  brief,
  onChangeBrief,
  plainValues,
  solverParams,
  onChangePlainParam,
  attachments,
  onAttachmentAdded,
  confirmedInputs,
  onToggleConfirmedInput,
  onSaveDraft,
  onPublish,
  onPullUpdates,
  onApplyPlanAndContinue,
  onRunAnalysis,
  onApplyProposal,
  onDismissProposal,
  onCompareDraftVsPublished,
  onClearDiff,
  onApprove,
  onReject,
  onRollback,
  onJumpToBlocker,
  onOpenAdvanced,
}: StudioStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const activeWorkflowStage = useProjectStore((s) => s.activeWorkflowStage);
  const setActiveWorkflowStage = useProjectStore((s) => s.setActiveWorkflowStage);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const federatedRevisionId =
    workingState?.federated_head_revision_id ??
    workingState?.base_federated_revision_id ??
    editor.baseRevision?.id ??
    null;

  return (
    <aside
      data-testid="studio-stage-panel"
      aria-label={`${studioDef.label} Workflow Inspector`}
      className="flex h-full min-h-0 w-[336px] shrink-0 flex-col border-l border-[#E2E8F0] bg-white text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4]"
    >
      {/* Compact mobile stage selector (hidden on md+ where StudioTopBar shows the stepper) */}
      <div className="flex items-center gap-1 border-b border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1.5 md:hidden dark:border-[#383C44] dark:bg-[#18191C]">
        {STAGES.map((st) => (
          <button
            key={st.id}
            type="button"
            onClick={() => setActiveWorkflowStage(st.id)}
            className={cn(
              "flex-1 cursor-pointer rounded-md py-1 text-[11px] font-medium",
              activeWorkflowStage === st.id
                ? "bg-[#0F766E] text-white dark:bg-white dark:text-[#18191C]"
                : "text-[#475569] hover:bg-white dark:hover:bg-[#2E3137] dark:text-[#B8C0CC]",
            )}
          >
            {st.label}
          </button>
        ))}
      </div>

      {/* Scrollable Stage Body */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {activeWorkflowStage === "plan" && (
          <PlanStagePanel
            project={project}
            workingState={workingState}
            brief={brief}
            onChangeBrief={onChangeBrief}
            plainValues={plainValues}
            solverParams={solverParams}
            onChangePlainParam={onChangePlainParam}
            attachments={attachments}
            onAttachmentAdded={onAttachmentAdded}
            confirmedInputs={confirmedInputs}
            onToggleConfirmedInput={onToggleConfirmedInput}
            busyAction={busyAction}
            onPullUpdates={onPullUpdates}
            onApplyPlanAndContinue={onApplyPlanAndContinue}
          />
        )}

        {activeWorkflowStage === "design" && (
          <DesignStagePanel
            editor={editor}
            workingState={workingState}
            dirtyDraft={dirtyDraft}
            busyAction={busyAction}
            onSaveDraft={onSaveDraft}
            onPublish={onPublish}
            onPullUpdates={onPullUpdates}
          />
        )}

        {activeWorkflowStage === "analyze" && (
          <AnalyzeStagePanel
            project={project}
            workingState={workingState}
            busyAction={busyAction}
            onRunAnalysis={onRunAnalysis}
            onOpenAdvanced={onOpenAdvanced}
          />
        )}

        {activeWorkflowStage === "review" && (
          <ReviewStagePanel
            project={project}
            editor={editor}
            workingState={workingState}
            historyItems={historyItems}
            busyAction={busyAction}
            onPullUpdates={onPullUpdates}
            onApplyProposal={onApplyProposal}
            onDismissProposal={onDismissProposal}
            onCompareDraftVsPublished={onCompareDraftVsPublished}
            onClearDiff={onClearDiff}
            onApprove={onApprove}
            onReject={onReject}
            onRollback={onRollback}
          />
        )}

        {activeWorkflowStage === "deliver" && (
          <DeliverStagePanel
            project={project}
            workingState={workingState}
            federatedRevisionId={federatedRevisionId}
            onJumpToBlocker={onJumpToBlocker}
          />
        )}
      </div>

      {/* Persistent Footer Trigger for Advanced Engineering Drawer */}
      <div className="shrink-0 border-t border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
        <button
          type="button"
          data-testid="studio-advanced-drawer-trigger"
          onClick={onOpenAdvanced}
          className="flex w-full cursor-pointer items-center justify-between rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[11.5px] font-semibold text-[#0F172A] transition hover:border-[#0F766E] hover:text-[#0F766E] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white dark:focus-visible:outline-white/50"
        >
          <span className="inline-flex items-center gap-1.5">
            <Sliders className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Advanced Engineering
          </span>
          <span className="text-[10.5px] font-normal text-[#475569] dark:text-[#B8C0CC]">Pro tools</span>
        </button>
      </div>
    </aside>
  );
}
