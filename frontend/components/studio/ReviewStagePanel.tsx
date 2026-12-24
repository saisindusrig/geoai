"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Crosshair,
  Eye,
  GitCompare,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import EngineeringDossierDrawer from "@/components/workspace/EngineeringDossierDrawer";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { api, formatApiErrorMessage } from "@/lib/api";
import type {
  PendingAiProposal,
  StudioPublishHistoryItem,
  StudioWorkingStateResponse,
} from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

interface CoordinationIssueRow {
  id: number;
  title: string;
  description?: string;
  disciplineA: string;
  disciplineB: string;
  severity: string;
  status: string;
  assignedTo: string;
  componentAId: string;
  componentBId: string;
  componentAName?: string;
  componentBName?: string;
  centroidXyz: [number, number, number];
  penetrationMm: number;
}

export interface ReviewStagePanelProps {
  project: Project;
  editor: EditableModelEditor;
  workingState: StudioWorkingStateResponse | null;
  historyItems: StudioPublishHistoryItem[];
  busyAction: string | null;
  onPullUpdates: () => void;
  onApplyProposal: (proposalId: string) => void;
  onDismissProposal: (proposalId: string) => void;
  onCompareDraftVsPublished: () => void;
  onClearDiff: () => void;
  onApprove: () => void;
  onReject: (reason: string) => Promise<boolean> | boolean;
  onRollback: (targetRevisionId: number, reason: string) => Promise<boolean> | boolean;
}

export default function ReviewStagePanel({
  project,
  editor,
  workingState,
  historyItems,
  busyAction,
  onPullUpdates,
  onApplyProposal,
  onDismissProposal,
  onCompareDraftVsPublished,
  onClearDiff,
  onApprove,
  onReject,
  onRollback,
}: ReviewStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const activeClashFocus = useProjectStore((s) => s.activeClashFocus);
  const setActiveClashFocus = useProjectStore((s) => s.setActiveClashFocus);
  const activeModelDiff = useProjectStore((s) => s.activeModelDiff);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const [issues, setIssues] = useState<CoordinationIssueRow[]>([]);
  const [clashBusy, setClashBusy] = useState(false);
  const [clashError, setClashError] = useState<string | null>(null);
  const [previewProposalId, setPreviewProposalId] = useState<string | null>(null);
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectError, setRejectError] = useState<string | null>(null);
  const [rollbackModalRevId, setRollbackModalRevId] = useState<number | null>(null);
  const [rollbackReason, setRollbackReason] = useState("Restore earlier verified version");
  const [signoffOpen, setSignoffOpen] = useState(false);

  const rejectTriggerRef = useRef<HTMLButtonElement | null>(null);
  const rejectDialogRef = useRef<HTMLDivElement | null>(null);
  const rollbackTriggerRef = useRef<HTMLButtonElement | null>(null);
  const rollbackDialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!rejectModalOpen) return;
    const dialogEl = rejectDialogRef.current;
    const triggerEl = rejectTriggerRef.current;
    if (dialogEl && !dialogEl.contains(document.activeElement)) {
      const focusables = dialogEl.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusables.length > 0) {
        focusables[0].focus();
      } else {
        dialogEl.focus();
      }
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setRejectModalOpen(false);
        return;
      }
      if (e.key === "Tab" && dialogEl) {
        const focusables = dialogEl.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      triggerEl?.focus();
    };
  }, [rejectModalOpen]);

  useEffect(() => {
    if (rollbackModalRevId === null) return;
    const dialogEl = rollbackDialogRef.current;
    const triggerEl = rollbackTriggerRef.current;
    if (dialogEl) {
      const focusables = dialogEl.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusables.length > 0) {
        focusables[0].focus();
      } else {
        dialogEl.focus();
      }
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setRollbackModalRevId(null);
        return;
      }
      if (e.key === "Tab" && dialogEl) {
        const focusables = dialogEl.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      triggerEl?.focus();
    };
  }, [rollbackModalRevId]);

  useEffect(() => {
    let active = true;
    void api
      .get<{ issues?: CoordinationIssueRow[] }>(
        `/api/projects/${project.id}/bim-coordination/summary`,
      )
      .then((res) => {
        if (active && Array.isArray(res?.issues)) {
          setIssues(res.issues);
        }
      })
      .catch(() => {
        // Fall back gracefully to workingState.open_clashes_for_studio
      });
    return () => {
      active = false;
    };
  }, [project.id, workingState?.working_revision_number]);

  const handleRunClashes = async () => {
    setClashBusy(true);
    setClashError(null);
    try {
      const res = await api.post<{ issues?: CoordinationIssueRow[] }>(
        `/api/projects/${project.id}/bim-coordination/run`,
        { hard_tolerance_mm: 10, clearance_mm: 45 },
      );
      if (Array.isArray(res?.issues)) {
        setIssues(res.issues);
      }
    } catch (err) {
      setClashError(formatApiErrorMessage(err));
    } finally {
      setClashBusy(false);
    }
  };

  const handleResolveIssue = async (issueId: number, status: string) => {
    setClashError(null);
    try {
      await api.patch(`/api/projects/${project.id}/bim-coordination/issues/${issueId}`, {
        status,
      });
      setIssues((prev) =>
        prev.map((it) => (it.id === issueId ? { ...it, status } : it)),
      );
      if (status === "resolved" && activeClashFocus?.issueId === issueId) {
        setActiveClashFocus(null);
      }
    } catch (err) {
      setClashError(formatApiErrorMessage(err));
    }
  };

  const isolateClash = (iss: CoordinationIssueRow) => {
    if (activeClashFocus?.issueId === iss.id) {
      setActiveClashFocus(null);
      return;
    }
    setActiveClashFocus({
      issueId: iss.id,
      componentAId: iss.componentAId,
      componentBId: iss.componentBId,
      centroid: iss.centroidXyz ?? [0, 0, 0],
      penetrationMm: iss.penetrationMm,
      label: `${iss.disciplineA}×${iss.disciplineB}`,
    });
    if (iss.componentAId) {
      editor.select(iss.componentAId, false);
      window.dispatchEvent(
        new CustomEvent("geoai:locate-component", { detail: iss.componentAId }),
      );
    }
  };

  const pendingProposals: PendingAiProposal[] = (
    workingState?.pending_ai_proposals ?? []
  ).filter((p) => p.status === "pending");

  const activeIssues: CoordinationIssueRow[] =
    issues.length > 0
      ? issues.filter((i) => i.status === "open" || i.status === "in_review")
      : ((workingState?.open_clashes_for_studio ?? []) as unknown as CoordinationIssueRow[]);

  const canApprove = workingState?.permissions?.can_approve ?? false;
  const canReject = workingState?.permissions?.can_reject ?? false;
  const canRollback = workingState?.permissions?.can_rollback ?? false;

  const rollbackTargets = historyItems.filter(
    (h) => h.federated_revision_id && h.federated_revision_id > 0,
  );

  const submitReject = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = rejectReason.trim();
    if (trimmed.length < 4) {
      setRejectError("Please enter a short reason (at least 4 characters).");
      return;
    }
    setRejectError(null);
    const ok = await onReject(trimmed);
    if (ok) {
      setRejectReason("");
      setRejectModalOpen(false);
    }
  };

  const submitRollback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rollbackModalRevId) return;
    const trimmed = rollbackReason.trim() || "Restore earlier version";
    const ok = await onRollback(rollbackModalRevId, trimmed);
    if (ok) {
      setRollbackModalRevId(null);
    }
  };

  return (
    <div data-testid="review-stage-panel" className="space-y-4 p-3.5 text-xs text-[#0F172A] dark:text-[#F1F2F4]">
      <div className="space-y-1">
        <h2 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          {studioDef.workflowConfig.review.title}
        </h2>
        <p className="text-[11.5px] text-[#475569] dark:text-[#B8C0CC]">
          Review updates from other studios, resolve interference clashes, and approve when ready.
        </p>
      </div>

      {/* 1. Cross-Discipline Updates & AI Proposals */}
      <section className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Cross-Studio Updates</span>
          {workingState?.has_upstream_updates && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onPullUpdates}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-sky-300 bg-white px-2 py-1 text-[11px] font-semibold text-sky-900 hover:bg-sky-50 dark:border-[#7DD3FC]/50 dark:bg-[#25272B] dark:text-[#BAE6FD]"
            >
              <RefreshCw className="size-3" aria-hidden="true" />
              Pull Updates
            </button>
          )}
        </div>
        {workingState?.upstream_update_summaries?.length ? (
          <ul className="space-y-1 text-[11px] text-[#475569] dark:text-[#B8C0CC]">
            {workingState.upstream_update_summaries.map((msg, i) => (
              <li key={i} className="rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 dark:bg-[#25272B] dark:border-[#383C44]">
                {msg}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">
            {workingState?.revalidation_status === "running"
              ? "Checking how recent project updates affect this studio…"
              : "Your studio is aligned with the latest published project changes."}
          </p>
        )}

        {pendingProposals.length > 0 && (
          <div className="space-y-2 border-t border-[#E2E8F0] pt-2 dark:border-[#383C44]">
            <p className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#0F766E] dark:text-white">
              <Sparkles className="size-3.5" aria-hidden="true" />
              Suggested Fixes ({pendingProposals.length})
            </p>
            {pendingProposals.map((prop) => {
              const previewing = previewProposalId === prop.proposal_id;
              return (
                <div
                  key={prop.proposal_id}
                  data-testid={`ai-proposal-${prop.proposal_id}`}
                  className="space-y-2 rounded-lg border border-[#E2E8F0] bg-white p-2.5 dark:bg-[#25272B] dark:border-[#383C44]"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{prop.title}</span>
                    <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold capitalize text-amber-800 dark:bg-[#332714] dark:text-[#FCD581]">
                      {prop.severity}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">{prop.plain_english_summary}</p>
                  {previewing && (
                    <p className="rounded bg-[#F8FAFC] px-2 py-1 text-[10.5px] text-[#0F766E] dark:bg-[#18191C] dark:text-white">
                      Affects {prop.affected_element_uids.length} element(s). Applying updates your draft only.
                    </p>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setPreviewProposalId(previewing ? null : prop.proposal_id);
                        if (prop.affected_element_uids[0]) {
                          editor.select(prop.affected_element_uids[0], false);
                        }
                      }}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[10.5px] font-medium text-[#0F172A] hover:bg-slate-100 dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4]"
                    >
                      <Eye className="size-3" aria-hidden="true" />
                      {previewing ? "Hide Preview" : "Preview"}
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => onApplyProposal(prop.proposal_id)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#0F766E] px-2 py-1 text-[10.5px] font-semibold text-white hover:bg-[#115E59] disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                    >
                      <Check className="size-3" aria-hidden="true" />
                      Apply to Draft
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => onDismissProposal(prop.proposal_id)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[10.5px] font-medium text-[#475569] hover:bg-slate-50 dark:bg-[#25272B] dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:text-[#B8C0CC]"
                    >
                      <X className="size-3" aria-hidden="true" />
                      Dismiss
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 2. Clash Detection & Issues */}
      <section className="space-y-2 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
            Interference &amp; Clash Checks ({activeIssues.length})
          </span>
          <button
            type="button"
            disabled={clashBusy}
            onClick={() => void handleRunClashes()}
            className="cursor-pointer rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] disabled:opacity-50 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            {clashBusy ? "Scanning…" : "Check Clashes"}
          </button>
        </div>

        {clashError && (
          <p role="alert" className="rounded bg-rose-50 px-2 py-1 text-[11px] text-rose-700 dark:bg-[#381F22] dark:text-[#FCA5A5]">
            {clashError}
          </p>
        )}

        {activeClashFocus && (
          <div className="flex items-center justify-between rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-900 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FECACA]">
            <span>Focused on clash {activeClashFocus.label}</span>
            <button
              type="button"
              onClick={() => setActiveClashFocus(null)}
              className="cursor-pointer font-semibold underline"
            >
              Clear Focus
            </button>
          </div>
        )}

        {activeIssues.length === 0 ? (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-2 text-[11px] text-emerald-900 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#BBF7D0]">
            <CheckCircle2 className="size-4 shrink-0 text-emerald-600 dark:text-[#4ADE80]" aria-hidden="true" />
            <span>No open clashes detected between studios.</span>
          </div>
        ) : (
          <ul className="max-h-52 space-y-1.5 overflow-y-auto">
            {activeIssues.map((iss) => {
              const isolated = activeClashFocus?.issueId === iss.id;
              return (
                <li
                  key={iss.id}
                  className={cn(
                    "space-y-1.5 rounded-lg border p-2",
                    isolated ? "border-rose-400 bg-rose-50/40" : "border-[#E2E8F0] bg-[#F8FAFC] dark:border-[#383C44] dark:bg-[#18191C]",
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{iss.title}</span>
                    <span className="shrink-0 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-rose-800 dark:bg-[#462529] dark:text-[#FCA5A5]">
                      {iss.severity}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => isolateClash(iss)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2 py-0.5 text-[10.5px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
                    >
                      <Crosshair className="size-3" aria-hidden="true" />
                      {isolated ? "Showing in View" : "Locate in 2D / 3D"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleResolveIssue(iss.id, "resolved")}
                      className="inline-flex cursor-pointer items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10.5px] font-medium text-emerald-800 hover:bg-emerald-100 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#86EFAC] dark:hover:bg-[#244432]"
                    >
                      <Check className="size-3" aria-hidden="true" />
                      Mark Resolved
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* 3. Visual Change Comparison & Rollback */}
      <section className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Compare Changes &amp; History</span>
          {activeModelDiff ? (
            <button
              type="button"
              onClick={onClearDiff}
              className="cursor-pointer text-[11px] font-semibold text-[#0F766E] hover:underline dark:text-white"
            >
              Clear Highlight
            </button>
          ) : (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={onCompareDraftVsPublished}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
            >
              <GitCompare className="size-3" aria-hidden="true" />
              Compare Draft
            </button>
          )}
        </div>

        {activeModelDiff && (
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-2 text-[11px] dark:bg-[#25272B] dark:border-[#383C44]">
            <p className="font-medium text-[#0F172A] dark:text-[#F1F2F4]">
              {activeModelDiff.from_label} → {activeModelDiff.to_label}
            </p>
            <p className="mt-0.5 text-[#475569] dark:text-[#B8C0CC]">
              {activeModelDiff.added_count} added · {activeModelDiff.modified_count} updated ·{" "}
              {activeModelDiff.removed_count} removed
            </p>
          </div>
        )}

        {canRollback && rollbackTargets.length > 0 && (
          <div className="flex items-center justify-between border-t border-[#E2E8F0] pt-2 dark:border-[#383C44]">
            <span className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">
              Latest published version #{rollbackTargets[0].federated_revision_id}
            </span>
            <button
              ref={rollbackTriggerRef}
              type="button"
              onClick={() => setRollbackModalRevId(rollbackTargets[0].federated_revision_id ?? null)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[10.5px] font-medium text-[#0F172A] hover:bg-slate-100 dark:bg-[#25272B] dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:text-[#F1F2F4]"
            >
              <RotateCcw className="size-3" aria-hidden="true" />
              Restore Version
            </button>
          </div>
        )}
      </section>

      {/* 4. Role-Gated Approve / Reject / Engineer Sign-Off */}
      <section className="space-y-2.5 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Studio Approval</span>
          <span className="rounded-full bg-[#F8FAFC] px-2 py-0.5 text-[10px] font-semibold capitalize text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:ring-[#383C44]">
            Your role: {workingState?.permissions?.role ?? "viewer"}
          </span>
        </div>

        {!canApprove && !canReject && (
          <p className="rounded-lg bg-[#F8FAFC] px-2.5 py-2 text-[11px] text-[#475569] dark:bg-[#18191C] dark:text-[#B8C0CC]">
            Only a project reviewer or owner can approve or request changes for {studioDef.label}.
          </p>
        )}

        <div className="flex gap-2">
          <button
            type="button"
            data-testid="review-approve-btn"
            disabled={!canApprove || busyAction !== null}
            onClick={onApprove}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-2 text-[11.5px] font-semibold text-white transition hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-45 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            <ShieldCheck className="size-3.5" aria-hidden="true" />
            <span>{busyAction === "approve" ? "Approving…" : "Approve Studio"}</span>
          </button>

          <button
            ref={rejectTriggerRef}
            type="button"
            data-testid="review-reject-btn"
            disabled={!canReject || busyAction !== null}
            onClick={() => setRejectModalOpen(true)}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11.5px] font-semibold text-rose-800 transition hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-45 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5] dark:hover:bg-[#522B30]"
          >
            <XCircle className="size-3.5" aria-hidden="true" />
            <span>Request Changes</span>
          </button>
        </div>

        <button
          type="button"
          onClick={() => setSignoffOpen((v) => !v)}
          className="w-full cursor-pointer rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-[11px] font-semibold text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
        >
          {signoffOpen ? "Hide Licensed Engineer Sign-Off" : "Licensed Engineer Sign-Off"}
        </button>

        {signoffOpen && (
          <div className="space-y-1.5 pt-1">
            <p className="rounded-lg bg-[#F8FAFC] px-2.5 py-1.5 text-[10.5px] text-[#475569] dark:bg-[#18191C] dark:text-[#B8C0CC]">
              Requires <strong>COMPUTATIONALLY_VERIFIED</strong> readiness, exact revision SHA-256 binding, and an active verified PE/SE credential.
              {(workingState?.federated_head_revision_id ?? workingState?.base_federated_revision_id)
                ? ` Active federated rev: #${workingState?.federated_head_revision_id ?? workingState?.base_federated_revision_id}.`
                : ""}
            </p>
            <EngineeringDossierDrawer projectId={project.id} />
          </div>
        )}
      </section>

      {/* Accessible React Rejection Modal (zero window.prompt) */}
      {rejectModalOpen && (
        <div
          ref={rejectDialogRef}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby="studio-reject-modal-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setRejectModalOpen(false);
          }}
          className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[2px]"
        >
          <form
            onSubmit={(e) => void submitReject(e)}
            className="w-full max-w-md space-y-3 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-xl dark:bg-[#25272B] dark:border-[#383C44]"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 id="studio-reject-modal-title" className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                Request Changes for {studioDef.label}
              </h3>
              <button
                type="button"
                aria-label="Close request changes dialog"
                onClick={() => setRejectModalOpen(false)}
                className="cursor-pointer rounded-lg p-1 text-[#475569] hover:bg-[#F8FAFC] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
              >
                <X className="size-4" />
              </button>
            </div>
            <p className="text-xs text-[#475569] dark:text-[#B8C0CC]">
              Explain what needs to be adjusted before {studioDef.label} can be approved.
            </p>
            <textarea
              autoFocus
              rows={3}
              required
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g. Please raise the ground-floor duct clearance above 2.8m"
              className="w-full rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs text-[#0F172A] outline-none focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
            />
            {rejectError && (
              <p role="alert" className="text-xs text-rose-700 dark:text-[#FCA5A5]">
                {rejectError}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRejectModalOpen(false)}
                className="cursor-pointer rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#475569] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyAction === "reject"}
                className="cursor-pointer rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {busyAction === "reject" ? "Submitting…" : "Send Feedback"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Accessible React Rollback Confirmation Modal */}
      {rollbackModalRevId !== null && (
        <div
          ref={rollbackDialogRef}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby="studio-rollback-modal-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setRollbackModalRevId(null);
          }}
          className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[2px]"
        >
          <form
            onSubmit={(e) => void submitRollback(e)}
            className="w-full max-w-md space-y-3 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-xl dark:bg-[#25272B] dark:border-[#383C44]"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="size-4 text-amber-600 dark:text-[#F5B94A]" aria-hidden="true" />
              <h3 id="studio-rollback-modal-title" className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                Restore Earlier Version #{rollbackModalRevId}
              </h3>
            </div>
            <p className="text-xs text-[#475569] dark:text-[#B8C0CC]">
              This creates a new published checkpoint using the {studioDef.label} design from version #{rollbackModalRevId}, without deleting history.
            </p>
            <input
              type="text"
              required
              value={rollbackReason}
              onChange={(e) => setRollbackReason(e.target.value)}
              aria-label="Reason for restoring version"
              className="h-9 w-full rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 text-xs text-[#0F172A] outline-none focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRollbackModalRevId(null)}
                className="cursor-pointer rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#475569] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyAction === "rollback"}
                className="cursor-pointer rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#115E59] disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                {busyAction === "rollback" ? "Restoring…" : "Confirm Restore"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
