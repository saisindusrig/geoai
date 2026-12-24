"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
  Loader2,
  RefreshCw,
  Route,
  Save,
  Settings,
  Sparkles,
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

const READINESS_COMPACT_LABELS: Record<string, string> = {
  CONCEPTUAL: "CONCEPT",
  PRELIMINARY: "PRELIM",
  DETAILED: "DETAILED",
  COMPUTATIONALLY_VERIFIED: "VERIFIED",
  PROFESSIONALLY_APPROVED: "APPROVED",
};

function resolveStudioBadgeState(
  card?: StudioOverviewCard,
): { dotClass: string; label: string } {
  if (!card) return { dotClass: "bg-muted-foreground", label: "Draft" };
  if (card.open_clashes_count > 0) {
    return { dotClass: "bg-destructive", label: "Clashes" };
  }
  if (card.has_upstream_updates || card.status === "needs_pull" || card.status === "stale") {
    return { dotClass: "bg-info", label: "Needs Pull" };
  }
  if (card.status === "approved") {
    return { dotClass: "bg-success", label: "Approved" };
  }
  if (card.status === "published") {
    return { dotClass: "bg-primary", label: "Synced" };
  }
  if (card.status === "rejected") {
    return { dotClass: "bg-destructive", label: "Changes Requested" };
  }
  return { dotClass: "bg-warning", label: "Draft" };
}

function trapFocusKeyDown(container: HTMLElement | null, e: KeyboardEvent): void {
  if (e.key !== "Tab" || !container) return;
  const focusables = container.querySelectorAll<HTMLElement>(
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  );
  if (focusables.length === 0) return;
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
  const updatingByStudio = useProjectStore((s) => s.updatingByStudio);
  const activeDraft = useProjectStore((s) => s.activeDraft);
  const activeReviewPackage = useProjectStore((s) => s.activeReviewPackage);
  const setReviewDrawerOpen = useProjectStore((s) => s.setReviewDrawerOpen);
  const setIsDraftPreviewActive = useProjectStore((s) => s.setIsDraftPreviewActive);

  const [teamOpen, setTeamOpen] = useState(false);
  const [teamPos, setTeamPos] = useState<{ top: number; right: number } | null>(null);
  const teamBtnRef = useRef<HTMLButtonElement | null>(null);
  const teamDialogRef = useRef<HTMLDivElement | null>(null);
  const [members, setMembers] = useState<ProjectMemberRecord[]>([]);
  const [teamLoading, setTeamLoading] = useState(false);
  const [teamError, setTeamError] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"editor" | "reviewer" | "viewer">("editor");
  const [inviteStudios, setInviteStudios] = useState<PipelineStudioId[]>([...STUDIO_IDS]);

  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const projectMenuBtnRef = useRef<HTMLButtonElement | null>(null);
  const projectMenuRef = useRef<HTMLDivElement | null>(null);

  const activeStudioIdx = Math.max(0, STUDIO_LIST.findIndex((s) => s.id === activeStudio));
  const [rovingOverride, setRovingOverride] = useState<{ studio: StudioId; idx: number } | null>(null);
  const rovingStudioIdx =
    rovingOverride?.studio === activeStudio ? rovingOverride.idx : activeStudioIdx;
  const studioTabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const actorRole = workingState?.permissions?.role ?? pipelineActorRole ?? "viewer";
  const canEdit = workingState?.permissions?.can_edit ?? (actorRole === "owner" || actorRole === "editor");
  const canPublish = workingState?.permissions?.can_publish ?? canEdit;
  const isOwner = actorRole === "owner";

  const hasPendingDraft = Boolean(
    activeDraft &&
      (activeDraft.status === "ACTIVE" ||
        activeDraft.status === "STALE" ||
        activeDraft.status === "CONFLICT"),
  );
  const readinessState =
    workingState?.readiness_state ??
    activeReviewPackage?.readinessState ??
    "PRELIMINARY";

  const loadMembers = useCallback(async () => {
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
  }, [project.id]);

  const openTeamDialog = useCallback(() => {
    const rect = teamBtnRef.current?.getBoundingClientRect();
    if (rect) {
      setTeamPos({
        top: Math.max(8, Math.round(rect.bottom + 6)),
        right: Math.max(12, Math.round(window.innerWidth - rect.right)),
      });
    } else {
      setTeamPos({ top: 56, right: 16 });
    }
    void loadMembers();
    setTeamOpen(true);
  }, [loadMembers]);

  useEffect(() => {
    const onOpenTeam = () => openTeamDialog();
    window.addEventListener("struvo:open-team-dialog", onOpenTeam);
    return () => window.removeEventListener("struvo:open-team-dialog", onOpenTeam);
  }, [openTeamDialog]);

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
      if (e.key === "Escape") {
        e.preventDefault();
        setTeamOpen(false);
        return;
      }
      trapFocusKeyDown(teamDialogRef.current, e);
    };
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        teamDialogRef.current &&
        !teamDialogRef.current.contains(target) &&
        !teamBtnRef.current?.contains(target)
      ) {
        setTeamOpen(false);
      }
    };
    syncPos();
    const focusTimer = window.setTimeout(() => {
      const firstBtn = teamDialogRef.current?.querySelector<HTMLElement>(
        "button:not([disabled]), input:not([disabled])",
      );
      firstBtn?.focus();
    }, 0);
    const teamBtn = teamBtnRef.current;
    window.addEventListener("resize", syncPos);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onPointerDown);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener("resize", syncPos);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onPointerDown);
      teamBtn?.focus();
    };
  }, [teamOpen]);

  useEffect(() => {
    if (!projectMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setProjectMenuOpen(false);
        return;
      }
      trapFocusKeyDown(projectMenuRef.current, e);
    };
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        projectMenuRef.current &&
        !projectMenuRef.current.contains(target) &&
        !projectMenuBtnRef.current?.contains(target)
      ) {
        setProjectMenuOpen(false);
      }
    };
    const focusTimer = window.setTimeout(() => {
      projectMenuRef.current?.querySelector<HTMLElement>("a[href], button")?.focus();
    }, 0);
    const projectMenuBtn = projectMenuBtnRef.current;
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onPointerDown);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onPointerDown);
      projectMenuBtn?.focus();
    };
  }, [projectMenuOpen]);

  const toggleTeam = () => {
    if (teamOpen) {
      setTeamOpen(false);
    } else {
      openTeamDialog();
    }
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
        tone: "border-info/40 bg-info-muted text-info-text hover:opacity-90",
      };
    }
    if (dirtyDraft) {
      return {
        label: isSaving ? "Saving…" : "Save Draft",
        onClick: onSaveDraft,
        disabled: !canEdit || isSaving || busyAction !== null,
        icon: Save,
        tone: "border-primary bg-primary text-primary-foreground hover:opacity-90",
      };
    }
    if (workingState?.status === "approved" && !dirtyDraft) {
      return {
        label: "Approved",
        onClick: onPublish,
        disabled: true,
        icon: CheckCircle2,
        tone: "border-success/40 bg-success-muted text-success-text",
      };
    }
    if (workingState?.status === "published" && !dirtyDraft) {
      return {
        label: "Synced",
        onClick: onPublish,
        disabled: !canPublish || busyAction !== null,
        icon: Check,
        tone: "border-border bg-background-secondary text-foreground hover:bg-surface-hover",
      };
    }
    return {
      label: isPublishing ? "Publishing…" : "Publish",
      onClick: onPublish,
      disabled: !canPublish || isPublishing || busyAction !== null,
      icon: UploadCloud,
      tone: "border-primary bg-primary text-primary-foreground hover:opacity-90",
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
      className="z-[140] flex h-[52px] min-h-[52px] w-full shrink-0 items-center justify-between gap-1.5 border-b border-border bg-card px-2.5 text-xs text-foreground min-[1440px]:gap-2 min-[1440px]:px-3"
    >
      {/* Left: Brand, Project Switcher, 4-Studio Switcher */}
      <div className="flex min-w-0 shrink items-center gap-1.5 min-[1440px]:gap-2">
        <Link
          href={DESKTOP_ROOT_HREF}
          aria-label="Back to projects"
          title="Back to projects"
          className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg border border-transparent transition hover:bg-surface-hover focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring"
        >
          <BrandLogo variant="icon" className="w-7" decorative />
        </Link>

        <div className="relative min-w-0 max-w-[120px] min-[1440px]:max-w-[152px] shrink">
          <button
            ref={projectMenuBtnRef}
            type="button"
            onClick={() => setProjectMenuOpen((v) => !v)}
            aria-expanded={projectMenuOpen}
            aria-haspopup="dialog"
            className="flex w-full max-w-full min-w-0 cursor-pointer items-center gap-1 overflow-hidden rounded-lg px-2 py-1 text-left transition hover:bg-surface-hover focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring"
          >
            <span className="min-w-0 truncate text-[12.5px] font-semibold tracking-tight text-foreground">
              {project.name}
            </span>
            <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          </button>
          {projectMenuOpen && (
            <div
              ref={projectMenuRef}
              role="dialog"
              aria-modal="true"
              aria-label="Project navigation"
              className="absolute left-0 top-full z-[170] mt-1 w-52 rounded-xl border border-border bg-card p-1.5 shadow-lg"
            >
              <Link
                href="/dashboard"
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-surface-hover"
              >
                All Projects
              </Link>
              <Link
                href={`/projects/${project.id}/estimate`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-surface-hover"
              >
                Material Quantities
              </Link>
              <Link
                href={`/projects/${project.id}/cost`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-surface-hover"
              >
                Cost Summary
              </Link>
              <Link
                href={`/projects/${project.id}/timeline`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-surface-hover"
              >
                Construction Timeline
              </Link>
              <Link
                href={`/projects/${project.id}/report`}
                onClick={() => setProjectMenuOpen(false)}
                className="block cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-surface-hover"
              >
                Project Report
              </Link>
            </div>
          )}
        </div>

        <span aria-hidden="true" className="h-5 w-px shrink-0 bg-border" />

        <nav
          aria-label="Engineering Studios"
          role="tablist"
          className="flex shrink-0 items-center gap-1"
        >
          {STUDIO_LIST.map((studio, idx) => {
            const Icon = STUDIO_ICONS[studio.id];
            const active = activeStudio === studio.id;
            const card = studioOverview?.studios?.[studio.id];
            const badge = resolveStudioBadgeState(card);
            const isUpdating = Boolean(updatingByStudio[studio.id]);
            const showUpdatingPill = isUpdating && active;
            return (
              <button
                key={studio.id}
                ref={(el) => {
                  studioTabRefs.current[idx] = el;
                }}
                type="button"
                role="tab"
                aria-selected={active}
                tabIndex={rovingStudioIdx === idx ? 0 : -1}
                data-testid={`studio-switch-${studio.id}`}
                onClick={() => onSelectStudio(studio.id)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowRight") {
                    e.preventDefault();
                    const nextIdx = (idx + 1) % STUDIO_LIST.length;
                    setRovingOverride({ studio: activeStudio, idx: nextIdx });
                    studioTabRefs.current[nextIdx]?.focus();
                  } else if (e.key === "ArrowLeft") {
                    e.preventDefault();
                    const prevIdx = (idx - 1 + STUDIO_LIST.length) % STUDIO_LIST.length;
                    setRovingOverride({ studio: activeStudio, idx: prevIdx });
                    studioTabRefs.current[prevIdx]?.focus();
                  } else if (e.key === "Home") {
                    e.preventDefault();
                    setRovingOverride({ studio: activeStudio, idx: 0 });
                    studioTabRefs.current[0]?.focus();
                  } else if (e.key === "End") {
                    e.preventDefault();
                    const lastIdx = STUDIO_LIST.length - 1;
                    setRovingOverride({ studio: activeStudio, idx: lastIdx });
                    studioTabRefs.current[lastIdx]?.focus();
                  } else if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectStudio(studio.id);
                  }
                }}
                title={`${studio.label}: ${isUpdating ? "Updating…" : badge.label}`}
                className={cn(
                  "inline-flex h-8 shrink-0 cursor-pointer items-center gap-1 rounded-lg border px-2 text-[11px] font-semibold transition-all duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring min-[1600px]:gap-1.5 min-[1600px]:px-2.5 min-[1600px]:text-[11.5px]",
                  active
                    ? "border-primary bg-primary text-primary-foreground shadow-xs"
                    : "border-border bg-background-secondary text-muted-foreground hover:bg-surface-hover hover:text-foreground",
                )}
              >
                <Icon className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="hidden min-[1600px]:inline">{studio.label}</span>
                <span className="min-[1600px]:hidden">{studio.shortLabel}</span>
                {isUpdating && (
                  showUpdatingPill ? (
                    <span
                      data-testid={`studio-updating-${studio.id}`}
                      className="inline-flex items-center gap-0.5 rounded bg-info-muted px-1 py-0.5 text-[9.5px] font-semibold text-info-text"
                    >
                      <Loader2 className="size-2.5 animate-spin" aria-hidden="true" />
                      <span>Updating…</span>
                    </span>
                  ) : (
                    <span className="sr-only">Updating…</span>
                  )
                )}
                <span
                  aria-label={`${studio.label} status: ${badge.label}`}
                  className={cn(
                    "size-2 shrink-0 rounded-full ring-1",
                    active ? "ring-primary-foreground/70" : "ring-card",
                    badge.dotClass,
                  )}
                />
              </button>
            );
          })}
        </nav>

        {hasPendingDraft && (
          <button
            type="button"
            data-testid="topbar-pending-review-badge"
            onClick={() => {
              setIsDraftPreviewActive(true);
              setReviewDrawerOpen(true);
            }}
            className="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-full border border-warning/40 bg-warning-muted px-2 text-[10.5px] font-semibold text-warning-text transition hover:opacity-90"
          >
            <Sparkles className="size-3 shrink-0" aria-hidden="true" />
            <span>Pending Review</span>
          </button>
        )}
      </div>

      {/* Center: 5-Step Workflow Stepper */}
      <nav
        aria-label="Studio Workflow"
        role="tablist"
        className="hidden items-center gap-0.5 rounded-xl border border-border bg-background-secondary p-0.5 md:flex min-[1440px]:gap-1"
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
                "inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-lg px-2 min-[1600px]:px-2.5 text-[11px] min-[1600px]:text-[11.5px] font-medium transition-colors duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring",
                active
                  ? "bg-card font-semibold text-primary shadow-xs ring-1 ring-border"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <span className="hidden min-[1600px]:inline text-[10px] text-muted-foreground">
                {index + 1}.
              </span>
              <span>{step.label}</span>
              {hasReviewAttention && (
                <AlertTriangle className="size-3 text-warning-text" aria-label="Needs attention" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Right: Viewport Mode, ReadinessBadge, Team/Presence, Primary Sync, Settings, AI */}
      <div className="flex shrink-0 items-center gap-1 min-[1440px]:gap-1.5">
        {/* Compact Viewport Mode dropdown <1440px */}
        <div className="hidden lg:flex min-[1440px]:hidden">
          <select
            aria-label="Viewport Mode"
            value={viewportMode}
            onChange={(e) => setViewportMode(e.target.value as ViewportEngineMode)}
            className="h-8 cursor-pointer rounded-lg border border-border bg-background-secondary px-2 text-[11px] font-medium text-foreground focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring"
          >
            {VIEWPORT_OPTIONS.map(({ mode, label }) => (
              <option key={mode} value={mode}>
                {label}
              </option>
            ))}
          </select>
        </div>

        {/* Segmented Viewport Mode >=1440px */}
        <div
          role="group"
          aria-label="Viewport Mode"
          className="hidden items-center gap-0.5 rounded-lg border border-border bg-background-secondary p-0.5 min-[1440px]:flex"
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
                  "inline-flex h-7 cursor-pointer items-center gap-1 rounded-md px-2 text-[11px] font-medium transition-colors focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring",
                  active
                    ? "bg-card text-primary shadow-xs ring-1 ring-border"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        {/* Concise Readiness Badge */}
        <span
          data-testid="topbar-readiness-badge"
          title={`Readiness: ${readinessState}`}
          className="hidden xl:inline-flex h-7 items-center rounded-md border border-border bg-background-secondary px-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground"
        >
          <span className="min-[1600px]:hidden">
            {READINESS_COMPACT_LABELS[readinessState] ?? readinessState}
          </span>
          <span className="hidden min-[1600px]:inline">
            {readinessState.replaceAll("_", " ")}
          </span>
        </span>

        {/* Team & Presence */}
        <button
          ref={teamBtnRef}
          type="button"
          data-testid="studio-team-button"
          aria-expanded={teamOpen}
          aria-haspopup="dialog"
          aria-label="Team"
          onClick={toggleTeam}
          className="inline-flex h-8 cursor-pointer items-center gap-1 rounded-lg border border-border bg-card px-2 text-[11px] font-medium text-foreground transition hover:bg-surface-hover focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring"
        >
          <Users className="size-3.5 text-primary" aria-hidden="true" />
          <span className="hidden min-[1440px]:inline">Team</span>
          {activeCollaboratorsCount > 0 && (
            <span className="rounded-full bg-info-muted px-1.5 text-[10px] font-semibold text-info-text">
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
            "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11px] min-[1440px]:text-[11.5px] font-semibold transition-all duration-150 focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-55",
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
          className="grid size-8 cursor-pointer place-items-center rounded-lg border border-border bg-card text-muted-foreground transition hover:bg-surface-hover hover:text-foreground focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring"
        >
          <Settings className="size-4" aria-hidden="true" />
        </Link>

        <button
          type="button"
          data-testid="studio-ai-toggle"
          aria-pressed={assistantOpen}
          onClick={onToggleAssistant}
          className={cn(
            "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11.5px] font-semibold transition focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-ring",
            assistantOpen
              ? "border-primary bg-info-muted text-info-text"
              : "border-border bg-card text-foreground hover:bg-surface-hover",
          )}
        >
          <Bot className="size-3.5 text-primary" aria-hidden="true" />
          <span>AI</span>
        </button>
      </div>

      {teamOpen &&
        teamPos &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={teamDialogRef}
            role="dialog"
            aria-modal="true"
            aria-label="Project Team and Collaborators"
            data-testid="studio-team-popover"
            style={{ top: teamPos.top, right: teamPos.right }}
            className="fixed z-[180] w-80 max-w-[calc(100vw-24px)] rounded-xl border border-border bg-card p-3 text-left text-xs text-foreground shadow-xl"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="font-semibold">Team & Active Collaborators</span>
              <button
                type="button"
                onClick={() => setTeamOpen(false)}
                className="cursor-pointer rounded px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-surface-hover"
              >
                Close
              </button>
            </div>

            {studioPresenceList.length > 0 && (
              <div className="mb-2.5 space-y-1 rounded-lg border border-border bg-background-secondary p-2">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                  Active Now
                </p>
                {studioPresenceList.map((p) => (
                  <div
                    key={`${p.user_id}-${p.studio_id}`}
                    className="flex items-center justify-between text-[11px]"
                  >
                    <span className="truncate font-medium">{p.user_name || p.user_email}</span>
                    <span className="rounded bg-card px-1.5 py-0.5 text-[10px] capitalize text-muted-foreground ring-1 ring-border">
                      {p.studio_id} · {p.workflow_stage}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {teamError && (
              <p role="alert" className="mb-2 rounded bg-destructive-muted px-2 py-1 text-[11px] text-destructive-text">
                {teamError}
              </p>
            )}

            {isOwner && (
              <div className="mb-2.5 space-y-1.5 rounded-lg border border-border bg-background-secondary p-2">
                <div className="flex gap-1">
                  <input
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="colleague@company.com"
                    aria-label="Invite email"
                    className="min-w-0 flex-1 rounded-md border border-border bg-card px-2 py-1 text-[11px] outline-none focus:border-ring"
                  />
                  <select
                    aria-label="Invite role"
                    value={inviteRole}
                    onChange={(e) =>
                      setInviteRole(e.target.value as "editor" | "reviewer" | "viewer")
                    }
                    className="cursor-pointer rounded-md border border-border bg-card px-1.5 py-1 text-[11px]"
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
                        className="inline-flex cursor-pointer items-center gap-0.5 text-[10px] text-muted-foreground"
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
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-primary px-2 py-1 text-[10.5px] font-semibold text-primary-foreground hover:opacity-90 disabled:opacity-45"
                  >
                    <UserPlus className="size-3" /> Invite
                  </button>
                </div>
              </div>
            )}

            <div className="max-h-48 space-y-1.5 overflow-y-auto">
              {teamLoading && members.length === 0 ? (
                <p className="py-2 text-center text-[11px] text-muted-foreground">Loading team…</p>
              ) : members.length === 0 ? (
                <p className="py-2 text-center text-[11px] text-muted-foreground">
                  Only you are on this project right now.
                </p>
              ) : (
                members.map((m) => (
                  <div
                    key={m.user_id}
                    className="rounded-lg border border-border bg-background-secondary p-1.5"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-[11px] font-medium">
                        {m.name || m.email || `Member #${m.user_id}`}
                      </span>
                      {m.is_owner ? (
                        <span className="rounded bg-secondary px-1.5 py-0.5 text-[10px] font-semibold text-foreground">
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
                            className="cursor-pointer rounded border border-border bg-card px-1 py-0.5 text-[10px]"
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
                            className="cursor-pointer rounded p-0.5 text-destructive-text hover:bg-destructive-muted"
                          >
                            <Trash2 className="size-3" />
                          </button>
                        </div>
                      ) : (
                        <span className="rounded bg-card px-1.5 py-0.5 text-[10px] capitalize text-muted-foreground">
                          {m.role}
                        </span>
                      )}
                    </div>
                    {!m.is_owner && (
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {STUDIO_LIST.map((st) => (
                          <label
                            key={st.id}
                            className="inline-flex cursor-pointer items-center gap-0.5 text-[10px] text-muted-foreground"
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
