"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  Activity,
  AlertTriangle,
  Bot,
  Box,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  Columns2,
  FileSpreadsheet,
  Globe,
  RefreshCw,
  Route,
  Save,
  Settings,
  Trash2,
  UploadCloud,
  UserPlus,
  Users,
  Wind,
} from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import {
  listProjectMembers,
  removeProjectMember,
  upsertProjectMember,
  type PipelineStudioId,
  type ProjectMemberRecord,
} from "@/lib/project-events";
import type { StudioId, ViewportEngineMode } from "@/lib/site-assistant";
import type { StudioOverviewCard, StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import {
  STUDIO_IDS,
  STUDIO_LIST,
  type StudioWorkflowStage,
} from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

const DESKTOP_ROOT_HREF =
  process.env.NEXT_PUBLIC_STRUVOCIVIL_DESKTOP === "true" ? "/dashboard" : "/";

const STUDIO_ICONS: Record<StudioId, typeof Building2> = {
  architecture: Building2,
  structural: Activity,
  mepf: Wind,
  civil: Route,
};

const WORKFLOW_STEPS: Array<{ id: StudioWorkflowStage; label: string }> = [
  { id: "plan", label: "Plan" },
  { id: "design", label: "Design" },
  { id: "analyze", label: "Analyze" },
  { id: "review", label: "Review" },
  { id: "deliver", label: "Deliver" },
];

const VIEWPORT_OPTIONS: Array<{
  mode: ViewportEngineMode;
  label: string;
  title: string;
  icon: typeof Box;
}> = [
  { mode: "canvas_2d", label: "2D", title: "2D Drawing View", icon: FileSpreadsheet },
  { mode: "split_2d_3d", label: "2D+3D", title: "Synchronized 2D + 3D View", icon: Columns2 },
  { mode: "cad3d", label: "3D", title: "3D BIM View", icon: Box },
  { mode: "cesium", label: "Site", title: "Earth & Site Context", icon: Globe },
];

function resolveStudioBadgeState(
  card?: StudioOverviewCard,
): { dotClass: string; label: string } {
  if (!card) return { dotClass: "bg-slate-300", label: "Draft" };
  if (card.open_clashes_count > 0) {
    return { dotClass: "bg-rose-500", label: "Clashes" };
  }
  if (card.has_upstream_updates || card.status === "needs_pull" || card.status === "stale") {
    return { dotClass: "bg-sky-500", label: "Needs Pull" };
  }
  if (card.status === "approved") {
    return { dotClass: "bg-emerald-600", label: "Approved" };
  }
  if (card.status === "published") {
    return { dotClass: "bg-teal-600 dark:bg-white", label: "Synced" };
  }
  if (card.status === "rejected") {
    return { dotClass: "bg-rose-500", label: "Changes Requested" };
  }
  return { dotClass: "bg-amber-500", label: "Draft" };
}

export interface StudioTopBarProps {
  project: Project;
  workingState: StudioWorkingStateResponse | null;
  dirtyDraft: boolean;
  busyAction: string | null;
  assistantOpen: boolean;
  onSelectStudio: (studio: StudioId) => void;
  onSelectStage: (stage: StudioWorkflowStage) => void;
  onSaveDraft: () => void;
  onPublish: () => void;
  onPullUpdates: () => void;
  onToggleAssistant: () => void;
}

export default function StudioTopBar({
  project,
  workingState,
  dirtyDraft,
  busyAction,
  assistantOpen,
  onSelectStudio,
  onSelectStage,
  onSaveDraft,
  onPublish,
  onPullUpdates,
  onToggleAssistant,
}: StudioTopBarProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const activeWorkflowStage = useProjectStore((s) => s.activeWorkflowStage);
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const studioOverview = useProjectStore((s) => s.studioOverview);
  const studioPresenceList = useProjectStore((s) => s.studioPresenceList);
  const pipelineActorRole = useProjectStore((s) => s.pipelineActorRole);

  const [teamOpen, setTeamOpen] = useState(false);
  const [teamPos, setTeamPos] = useState<{ top: number; right: number } | null>(null);
  const teamBtnRef = useRef<HTMLButtonElement | null>(null);
  const [members, setMembers] = useState<ProjectMemberRecord[]>([]);
  const [teamLoading, setTeamLoading] = useState(false);
  const [teamError, setTeamError] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"editor" | "reviewer" | "viewer">("editor");
  const [inviteStudios, setInviteStudios] = useState<PipelineStudioId[]>([...STUDIO_IDS]);
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);

  const actorRole = workingState?.permissions?.role ?? pipelineActorRole ?? "viewer";
  const canEdit = workingState?.permissions?.can_edit ?? (actorRole === "owner" || actorRole === "editor");
  const canPublish = workingState?.permissions?.can_publish ?? canEdit;
  const isOwner = actorRole === "owner";

  useEffect(() => {
    if (!teamOpen) return;
    const syncPos = () => {
      const rect = teamBtnRef.current?.getBoundingClientRect();
      if (!rect) return;
      setTeamPos({
        top: Math.max(8, Math.round(rect.bottom + 6)),
        right: Math.max(12, Math.round(window.innerWidth - rect.right)),
      });
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setTeamOpen(false);
    };
    syncPos();
    window.addEventListener("resize", syncPos);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("resize", syncPos);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [teamOpen]);

  const loadMembers = async () => {
    setTeamLoading(true);
    setTeamError(null);
    try {
      const rows = await listProjectMembers(project.id);
      setMembers(rows);
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Could not load team members.");
    } finally {
      setTeamLoading(false);
    }
  };

  const toggleTeam = () => {
    const next = !teamOpen;
    if (next) {
      const rect = teamBtnRef.current?.getBoundingClientRect();
      if (rect) {
        setTeamPos({
          top: Math.max(8, Math.round(rect.bottom + 6)),
          right: Math.max(12, Math.round(window.innerWidth - rect.right)),
        });
      }
      void loadMembers();
    }
    setTeamOpen(next);
  };

  const handleInvite = async () => {
    const email = inviteEmail.trim();
    if (!email) return;
    setTeamLoading(true);
    setTeamError(null);
    try {
      await upsertProjectMember(project.id, {
        email,
        role: inviteRole,
        allowed_studios: inviteStudios,
      });
      setInviteEmail("");
      await loadMembers();
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Could not invite team member.");
    } finally {
      setTeamLoading(false);
    }
  };

  const handleUpdateMember = async (
    m: ProjectMemberRecord,
    role: ProjectMemberRecord["role"],
    allowedStudios: PipelineStudioId[],
  ) => {
    setTeamLoading(true);
    setTeamError(null);
    try {
      await upsertProjectMember(project.id, {
        user_id: m.user_id,
        role,
        allowed_studios: allowedStudios,
      });
      await loadMembers();
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Could not update permissions.");
    } finally {
      setTeamLoading(false);
    }
  };

  const handleRemoveMember = async (memberUserId: number) => {
    setTeamLoading(true);
    setTeamError(null);
    try {
      await removeProjectMember(project.id, memberUserId);
      await loadMembers();
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Could not remove member.");
    } finally {
      setTeamLoading(false);
    }
  };

  const activeCollaboratorsCount = studioPresenceList.length;
  const needsPull = Boolean(workingState?.has_upstream_updates);
  const isSaving = busyAction === "save_draft";
  const isPublishing = busyAction === "publish";
  const isPulling = busyAction === "pull";

  const primarySyncButton = useMemo(() => {
    if (needsPull) {
      return {
        label: isPulling ? "Pulling…" : "Pull Updates",
        onClick: onPullUpdates,
        disabled: isPulling || busyAction !== null,
        icon: RefreshCw,
        tone: "border-sky-300 bg-sky-50 text-sky-900 hover:bg-sky-100 dark:border-[#7DD3FC]/50 dark:bg-[#1A2F3D] dark:text-[#BAE6FD] dark:hover:bg-[#27465B]",
      };
    }
    if (dirtyDraft) {
      return {
        label: isSaving ? "Saving…" : "Save Draft",
        onClick: onSaveDraft,
        disabled: !canEdit || isSaving || busyAction !== null,
        icon: Save,
        tone: "border-[#0F766E] bg-[#0F766E] text-white hover:bg-[#115E59] dark:border-white dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]",
      };
    }
    if (workingState?.status === "approved" && !dirtyDraft) {
      return {
        label: "Approved",
        onClick: onPublish,
        disabled: true,
        icon: CheckCircle2,
        tone: "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#86EFAC]",
      };
    }
    if (workingState?.status === "published" && !dirtyDraft) {
      return {
        label: "Synced",
        onClick: onPublish,
        disabled: !canPublish || busyAction !== null,
        icon: Check,
        tone: "border-[#E2E8F0] bg-[#F8FAFC] text-[#0F172A] hover:bg-slate-100 dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4]",
      };
    }
    return {
      label: isPublishing ? "Publishing…" : "Publish",
      onClick: onPublish,
      disabled: !canPublish || isPublishing || busyAction !== null,
      icon: UploadCloud,
      tone: "border-[#0F766E] bg-[#0F766E] text-white hover:bg-[#115E59] dark:border-white dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]",
    };
  }, [
    needsPull,
    isPulling,
    dirtyDraft,
    isSaving,
    canEdit,
    workingState?.status,
    isPublishing,
    canPublish,
    busyAction,
    onPullUpdates,
    onSaveDraft,
    onPublish,
  ]);

  const SyncIcon = primarySyncButton.icon;

  return (
    <header
      data-testid="studio-top-bar"
      className="z-[140] flex h-[52px] min-h-[52px] w-full shrink-0 items-center justify-between gap-2 border-b border-[#E2E8F0] bg-white px-3 text-xs text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4]"
    >
      {/* Left: Brand, Project Switcher, 4-Studio Switcher */}
      <div className="flex min-w-0 items-center gap-2">
        <Link
          href={DESKTOP_ROOT_HREF}
          aria-label="Back to projects"
          title="Back to projects"
          className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg border border-transparent transition hover:bg-[#F8FAFC] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:hover:bg-[#2E3137] dark:focus-visible:outline-white/50"
        >
          <BrandLogo variant="icon" className="w-7" decorative />
        </Link>

        <div className="relative min-w-0">
          <button
            type="button"
            onClick={() => setProjectMenuOpen((v) => !v)}
            aria-expanded={projectMenuOpen}
            className="flex max-w-[170px] cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-left transition hover:bg-[#F8FAFC] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:hover:bg-[#2E3137] dark:focus-visible:outline-white/50"
          >
            <span className="truncate text-[13px] font-semibold tracking-tight text-[#0F172A] dark:text-[#F1F2F4]">
              {project.name}
            </span>
            <ChevronDown className="size-3.5 shrink-0 text-[#475569] dark:text-[#B8C0CC]" aria-hidden="true" />
          </button>
          {projectMenuOpen && (
            <div
              role="menu"
              aria-label="Project navigation"
              className="absolute left-0 top-full z-[170] mt-1 w-52 rounded-xl border border-[#E2E8F0] bg-white p-1.5 shadow-lg dark:bg-[#25272B] dark:border-[#383C44]"
            >
              <Link
                href="/dashboard"
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
              >
                All Projects
              </Link>
              <Link
                href={`/projects/${project.id}/estimate`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
              >
                Material Quantities
              </Link>
              <Link
                href={`/projects/${project.id}/cost`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
              >
                Cost Summary
              </Link>
              <Link
                href={`/projects/${project.id}/timeline`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
              >
                Construction Timeline
              </Link>
              <Link
                href={`/projects/${project.id}/report`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]"
              >
                Project Report
              </Link>
            </div>
          )}
        </div>

        <span aria-hidden="true" className="h-5 w-px bg-[#E2E8F0] dark:bg-[#2E3137]" />

        <nav
          aria-label="Engineering Studios"
          role="tablist"
          className="flex items-center gap-1"
        >
          {STUDIO_LIST.map((studio) => {
            const Icon = STUDIO_ICONS[studio.id];
            const active = activeStudio === studio.id;
            const card = studioOverview?.studios?.[studio.id];
            const badge = resolveStudioBadgeState(card);
            return (
              <button
                key={studio.id}
                type="button"
                role="tab"
                aria-selected={active}
                data-testid={`studio-switch-${studio.id}`}
                onClick={() => onSelectStudio(studio.id)}
                title={`${studio.label}: ${badge.label}`}
                className={cn(
                  "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11.5px] font-semibold transition-all duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:focus-visible:outline-white/50",
                  active
                    ? "border-[#0F766E] bg-[#0F766E] text-white shadow-xs dark:border-white dark:bg-white dark:text-[#18191C]"
                    : "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569] hover:border-slate-300 hover:bg-white hover:text-[#0F172A] dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
                )}
              >
                <Icon className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="hidden xl:inline">{studio.label}</span>
                <span className="xl:hidden">{studio.shortLabel}</span>
                <span
                  aria-label={`${studio.label} status: ${badge.label}`}
                  className={cn(
                    "size-2 shrink-0 rounded-full ring-1",
                    active ? "ring-white/70" : "ring-white dark:ring-[#18191C]",
                    badge.dotClass,
                  )}
                />
              </button>
            );
          })}
        </nav>
      </div>

      {/* Center: 5-Step Workflow Stepper */}
      <nav
        aria-label="Studio Workflow"
        role="tablist"
        className="hidden items-center gap-1 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 md:flex dark:border-[#383C44] dark:bg-[#18191C]"
      >
        {WORKFLOW_STEPS.map((step, index) => {
          const active = activeWorkflowStage === step.id;
          const hasReviewAttention =
            step.id === "review" &&
            ((workingState?.open_clashes_for_studio?.length ?? 0) > 0 ||
              (workingState?.pending_ai_proposals?.filter((p) => p.status === "pending").length ?? 0) > 0);
          return (
            <button
              key={step.id}
              type="button"
              role="tab"
              aria-selected={active}
              data-testid={`workflow-step-${step.id}`}
              onClick={() => onSelectStage(step.id)}
              className={cn(
                "inline-flex h-7 cursor-pointer items-center gap-1 rounded-lg px-2.5 text-[11.5px] font-medium transition-colors duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:focus-visible:outline-white/50",
                active
                  ? "bg-white font-semibold text-[#0F766E] shadow-xs ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                  : "text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
              )}
            >
              <span className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">{index + 1}.</span>
              <span>{step.label}</span>
              {hasReviewAttention && (
                <AlertTriangle className="size-3 text-amber-600 dark:text-[#F5B94A]" aria-label="Needs attention" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Right: Viewport Mode, Team/Presence, Primary Sync, Settings, AI */}
      <div className="flex shrink-0 items-center gap-1.5">
        <div
          role="group"
          aria-label="Viewport Mode"
          className="hidden items-center gap-0.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 lg:flex dark:border-[#383C44] dark:bg-[#18191C]"
        >
          {VIEWPORT_OPTIONS.map(({ mode, label, title, icon: Icon }) => {
            const active = viewportMode === mode;
            return (
              <button
                key={mode}
                type="button"
                aria-pressed={active}
                title={title}
                data-testid={`viewport-mode-${mode}`}
                onClick={() => setViewportMode(mode)}
                className={cn(
                  "inline-flex h-7 cursor-pointer items-center gap-1 rounded-md px-2 text-[11px] font-medium transition-colors focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:focus-visible:outline-white/50",
                  active
                    ? "bg-white text-[#0F766E] shadow-xs ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                    : "text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
                )}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        {/* Team & Presence */}
        <button
          ref={teamBtnRef}
          type="button"
          data-testid="studio-team-button"
          aria-expanded={teamOpen}
          onClick={toggleTeam}
          className="inline-flex h-8 cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2 text-[11px] font-medium text-[#0F172A] transition hover:bg-[#F8FAFC] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137] dark:focus-visible:outline-white/50"
        >
          <Users className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
          <span className="hidden sm:inline">Team</span>
          {activeCollaboratorsCount > 0 && (
            <span className="rounded-full bg-[#0F766E]/10 px-1.5 text-[10px] font-semibold text-[#0F766E] dark:bg-white/12 dark:text-white">
              {activeCollaboratorsCount}
            </span>
          )}
        </button>

        {/* Primary Sync Pill */}
        <button
          type="button"
          data-testid="studio-primary-sync-btn"
          disabled={primarySyncButton.disabled}
          onClick={primarySyncButton.onClick}
          className={cn(
            "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11.5px] font-semibold transition-all duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 disabled:cursor-not-allowed disabled:opacity-55 dark:focus-visible:outline-white/50",
            primarySyncButton.tone,
          )}
        >
          <SyncIcon className={cn("size-3.5", isPulling && "animate-spin")} aria-hidden="true" />
          <span>{primarySyncButton.label}</span>
        </button>

        <Link
          href="/settings"
          aria-label="Open settings"
          title="Settings"
          className="grid size-8 cursor-pointer place-items-center rounded-lg border border-[#E2E8F0] bg-white text-[#475569] transition hover:bg-[#F8FAFC] hover:text-[#0F172A] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4] dark:focus-visible:outline-white/50"
        >
          <Settings className="size-4" aria-hidden="true" />
        </Link>

        <button
          type="button"
          data-testid="studio-ai-toggle"
          aria-pressed={assistantOpen}
          onClick={onToggleAssistant}
          className={cn(
            "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11.5px] font-semibold transition focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:focus-visible:outline-white/50",
            assistantOpen
              ? "border-[#0F766E] bg-[#0F766E]/10 text-[#0F766E] dark:border-white dark:bg-white/12 dark:text-white"
              : "border-[#E2E8F0] bg-white text-[#0F172A] hover:bg-[#F8FAFC] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:bg-[#2E3137]",
          )}
        >
          <Bot className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
          <span>AI</span>
        </button>
      </div>

      {teamOpen &&
        teamPos &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="dialog"
            aria-label="Project Team and Collaborators"
            data-testid="studio-team-popover"
            style={{ top: teamPos.top, right: teamPos.right }}
            className="fixed z-[180] w-80 max-w-[calc(100vw-24px)] rounded-xl border border-[#E2E8F0] bg-white p-3 text-left text-xs text-[#0F172A] shadow-xl dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="font-semibold">Team & Active Collaborators</span>
              <button
                type="button"
                onClick={() => setTeamOpen(false)}
                className="cursor-pointer rounded px-1.5 py-0.5 text-[11px] text-[#475569] hover:bg-[#F8FAFC] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
              >
                Close
              </button>
            </div>

            {studioPresenceList.length > 0 && (
              <div className="mb-2.5 space-y-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2 dark:border-[#383C44] dark:bg-[#18191C]">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-[#475569] dark:text-[#B8C0CC]">
                  Active Now
                </p>
                {studioPresenceList.map((p) => (
                  <div
                    key={`${p.user_id}-${p.studio_id}`}
                    className="flex items-center justify-between text-[11px]"
                  >
                    <span className="truncate font-medium">{p.user_name || p.user_email}</span>
                    <span className="rounded bg-white px-1.5 py-0.5 text-[10px] capitalize text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]">
                      {p.studio_id} · {p.workflow_stage}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {teamError && (
              <p role="alert" className="mb-2 rounded bg-rose-50 px-2 py-1 text-[11px] text-rose-700 dark:bg-[#381F22] dark:text-[#FCA5A5]">
                {teamError}
              </p>
            )}

            {isOwner && (
              <div className="mb-2.5 space-y-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2 dark:border-[#383C44] dark:bg-[#18191C]">
                <div className="flex gap-1">
                  <input
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="colleague@company.com"
                    aria-label="Invite email"
                    className="min-w-0 flex-1 rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] outline-none focus:border-[#0F766E] dark:bg-[#25272B] dark:border-[#383C44] dark:focus:border-white"
                  />
                  <select
                    aria-label="Invite role"
                    value={inviteRole}
                    onChange={(e) =>
                      setInviteRole(e.target.value as "editor" | "reviewer" | "viewer")
                    }
                    className="cursor-pointer rounded-md border border-[#E2E8F0] bg-white px-1.5 py-1 text-[11px] dark:bg-[#25272B] dark:border-[#383C44]"
                  >
                    <option value="editor">Editor</option>
                    <option value="reviewer">Reviewer</option>
                    <option value="viewer">Viewer</option>
                  </select>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <div className="flex flex-wrap gap-1.5">
                    {STUDIO_LIST.map((st) => (
                      <label
                        key={st.id}
                        className="inline-flex cursor-pointer items-center gap-0.5 text-[10px] text-[#475569] dark:text-[#B8C0CC]"
                      >
                        <input
                          type="checkbox"
                          checked={inviteStudios.includes(st.id)}
                          onChange={(e) =>
                            setInviteStudios((prev) =>
                              e.target.checked
                                ? [...prev, st.id]
                                : prev.filter((x) => x !== st.id),
                            )
                          }
                        />
                        {st.shortLabel}
                      </label>
                    ))}
                  </div>
                  <button
                    type="button"
                    disabled={teamLoading || !inviteEmail.trim()}
                    onClick={() => void handleInvite()}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#0F766E] px-2 py-1 text-[10.5px] font-semibold text-white hover:bg-[#115E59] disabled:opacity-45 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                  >
                    <UserPlus className="size-3" /> Invite
                  </button>
                </div>
              </div>
            )}

            <div className="max-h-48 space-y-1.5 overflow-y-auto">
              {teamLoading && members.length === 0 ? (
                <p className="py-2 text-center text-[11px] text-[#475569] dark:text-[#B8C0CC]">Loading team…</p>
              ) : members.length === 0 ? (
                <p className="py-2 text-center text-[11px] text-[#475569] dark:text-[#B8C0CC]">
                  Only you are on this project right now.
                </p>
              ) : (
                members.map((m) => (
                  <div
                    key={m.user_id}
                    className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-[11px] font-medium">
                        {m.name || m.email || `Member #${m.user_id}`}
                      </span>
                      {m.is_owner ? (
                        <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 dark:bg-[#2E3137] dark:text-[#D1D5DB]">
                          Owner
                        </span>
                      ) : isOwner ? (
                        <div className="flex items-center gap-1">
                          <select
                            aria-label={`Role for ${m.email || m.user_id}`}
                            value={m.role}
                            disabled={teamLoading}
                            onChange={(e) =>
                              void handleUpdateMember(
                                m,
                                e.target.value as ProjectMemberRecord["role"],
                                m.allowed_studios,
                              )
                            }
                            className="cursor-pointer rounded border border-[#E2E8F0] bg-white px-1 py-0.5 text-[10px] dark:bg-[#25272B] dark:border-[#383C44]"
                          >
                            <option value="editor">Editor</option>
                            <option value="reviewer">Reviewer</option>
                            <option value="viewer">Viewer</option>
                          </select>
                          <button
                            type="button"
                            aria-label={`Remove ${m.email || m.user_id}`}
                            disabled={teamLoading}
                            onClick={() => void handleRemoveMember(m.user_id)}
                            className="cursor-pointer rounded p-0.5 text-rose-600 hover:bg-rose-50 dark:text-[#F87171] dark:hover:bg-[#381F22]"
                          >
                            <Trash2 className="size-3" />
                          </button>
                        </div>
                      ) : (
                        <span className="rounded bg-white px-1.5 py-0.5 text-[10px] capitalize text-[#475569] dark:bg-[#25272B] dark:text-[#B8C0CC]">
                          {m.role}
                        </span>
                      )}
                    </div>
                    {!m.is_owner && (
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {STUDIO_LIST.map((st) => (
                          <label
                            key={st.id}
                            className="inline-flex cursor-pointer items-center gap-0.5 text-[10px] text-[#475569] dark:text-[#B8C0CC]"
                          >
                            <input
                              type="checkbox"
                              checked={m.allowed_studios.includes(st.id)}
                              disabled={teamLoading || !isOwner}
                              onChange={(e) => {
                                const next = e.target.checked
                                  ? [...m.allowed_studios, st.id]
                                  : m.allowed_studios.filter((x) => x !== st.id);
                                void handleUpdateMember(m, m.role, next);
                              }}
                            />
                            {st.shortLabel}
                          </label>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>,
          document.body,
        )}
    </header>
  );
}
