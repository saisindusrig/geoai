"use client";

import { useState } from "react";
import { ChevronRight, Eye, Lock, LockOpen, Layers, X } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";
import type { EditScopeMode, PartEditPreviewSummary } from "@/stores/slices/selectionSlice";

const SCOPE_OPTIONS: ReadonlyArray<{ id: EditScopeMode; label: string; hint: string }> = [
  { id: "single_occurrence", label: "This Copy Only", hint: "Edit only this occurrence" },
  { id: "whole_assembly", label: "Whole Assembly", hint: "Edit all occurrences in this assembly" },
  { id: "matching_copies", label: "All Matching Copies", hint: "Edit all matching type occurrences across zones" },
];

export interface ViewportSelectionHudProps {
  projectId?: number;
  revisionId?: number | null;
  draftId?: string | null;
  onScopePreviewed?: (summary: PartEditPreviewSummary) => void;
  className?: string;
}

export default function ViewportSelectionHud({
  projectId,
  revisionId = null,
  draftId = null,
  onScopePreviewed,
  className,
}: ViewportSelectionHudProps) {
  const selectedIds = useProjectStore((s) => s.selectedIds);
  const activeInstance = useProjectStore((s) => s.activeInstance);
  const hierarchyPath = useProjectStore((s) => s.hierarchyPath);
  const editScope = useProjectStore((s) => s.editScope);
  const directTargetIds = useProjectStore((s) => s.directTargetIds);
  const lockedExceptionIds = useProjectStore((s) => s.lockedExceptionIds);
  const previewScopeSummary = useProjectStore((s) => s.previewScopeSummary);
  const setEditScope = useProjectStore((s) => s.setEditScope);
  const toggleLockException = useProjectStore((s) => s.toggleLockException);
  const setLockException = useProjectStore((s) => s.setLockException);
  const setPreviewScopeSummary = useProjectStore((s) => s.setPreviewScopeSummary);
  const clearSelection = useProjectStore((s) => s.clearSelection);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (selectedIds.length === 0 && !activeInstance) {
    return null;
  }

  const targetOccurrenceId =
    activeInstance?.occurrenceId ?? activeInstance?.id ?? selectedIds[0];
  const isLocked = Boolean(
    activeInstance?.locked || lockedExceptionIds.includes(targetOccurrenceId),
  );
  const breadcrumb =
    hierarchyPath.length > 0
      ? hierarchyPath
      : ["Site", "Zone", "Structure", "Assembly", targetOccurrenceId];

  const handleToggleLock = async () => {
    const nextLocked = !isLocked;
    setError(null);
    toggleLockException(targetOccurrenceId);
    if (!projectId) return;
    setBusy(true);
    try {
      const res = await api.patch<{ occurrence_id?: string; locked?: boolean }>(
        `/api/projects/${projectId}/occurrences/${encodeURIComponent(targetOccurrenceId)}/override-lock`,
        {
          locked: nextLocked,
          draft_id: draftId,
          base_revision_id: revisionId,
        },
      );
      if (typeof res?.locked === "boolean") {
        setLockException(targetOccurrenceId, res.locked);
      }
    } catch (err) {
      setLockException(targetOccurrenceId, !nextLocked);
      setError(err instanceof Error ? err.message : "Could not update override lock.");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewScope = async () => {
    const targets = directTargetIds.length > 0 ? directTargetIds : selectedIds;
    if (!targets.length) return;
    setError(null);
    if (!projectId) {
      const localSummary: PartEditPreviewSummary = {
        edit_scope: editScope,
        target_ids: targets,
        affected_occurrence_ids: targets.filter((id) => !lockedExceptionIds.includes(id)),
        locked_occurrence_ids: targets.filter((id) => lockedExceptionIds.includes(id)),
        affected_zone_ids: activeInstance?.zoneId ? [activeInstance.zoneId] : ["default"],
        before_count: targets.length,
        after_count: targets.length,
        summary: `${targets.filter((id) => !lockedExceptionIds.includes(id)).length} occurrence(s) targeted (${editScope}).`,
      };
      setPreviewScopeSummary(localSummary);
      onScopePreviewed?.(localSummary);
      return;
    }

    setBusy(true);
    try {
      const res = await api.post<PartEditPreviewSummary>(
        `/api/projects/${projectId}/part-edits/preview-scope`,
        {
          edit_scope: editScope,
          target_ids: targets,
          locked_exception_ids: lockedExceptionIds,
          revision_id: revisionId,
          draft_id: draftId,
        },
      );
      setPreviewScopeSummary(res);
      onScopePreviewed?.(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not preview edit scope.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      role="region"
      aria-label="Selection and edit scope"
      data-testid="viewport-selection-hud"
      className={cn(
        "pointer-events-auto flex flex-col gap-2 rounded-xl border border-border bg-card/95 p-2.5 text-xs text-card-foreground shadow-md backdrop-blur-md",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <nav aria-label="Selection hierarchy" className="flex min-w-0 flex-wrap items-center gap-1 text-[11px]">
          {breadcrumb.map((segment, index) => (
            <span key={`${segment}-${index}`} className="inline-flex items-center gap-1">
              {index > 0 && <ChevronRight className="size-3 shrink-0 text-muted-foreground" aria-hidden="true" />}
              <span
                className={cn(
                  "truncate max-w-[140px]",
                  index === breadcrumb.length - 1
                    ? "font-semibold text-foreground"
                    : "text-muted-foreground",
                )}
              >
                {segment}
              </span>
            </span>
          ))}
        </nav>

        <button
          type="button"
          aria-label="Clear selection"
          onClick={clearSelection}
          className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <div role="group" aria-label="Edit scope" className="inline-flex items-center gap-1 rounded-lg border border-border bg-muted p-0.5">
          {SCOPE_OPTIONS.map((opt) => {
            const active = editScope === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                aria-pressed={active}
                title={opt.hint}
                onClick={() => setEditScope(opt.id)}
                className={cn(
                  "rounded-md px-2 py-1 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  active
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-muted-foreground hover:bg-surface-hover hover:text-foreground",
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          aria-pressed={isLocked}
          disabled={busy}
          onClick={() => void handleToggleLock()}
          className={cn(
            "inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
            isLocked
              ? "border-warning bg-warning-muted text-warning-text"
              : "border-border bg-background text-foreground-secondary hover:bg-surface-hover hover:text-foreground",
          )}
        >
          {isLocked ? (
            <Lock className="size-3" aria-hidden="true" />
          ) : (
            <LockOpen className="size-3" aria-hidden="true" />
          )}
          <span>{isLocked ? "Override locked" : "Lock exception"}</span>
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => void handlePreviewScope()}
          className="inline-flex items-center gap-1 rounded-lg border border-border bg-background px-2 py-1 text-[11px] font-medium text-foreground transition-colors hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
        >
          <Eye className="size-3 text-primary" aria-hidden="true" />
          <span>Preview scope</span>
        </button>
      </div>

      {previewScopeSummary && (
        <div
          role="status"
          data-testid="viewport-selection-preview-summary"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/70 px-2.5 py-1.5 text-[11px]"
        >
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
            <Layers className="size-3 text-primary" aria-hidden="true" />
            <span>{previewScopeSummary.summary}</span>
          </span>
          <span className="font-mono text-[10px] text-muted-foreground">
            {previewScopeSummary.affected_occurrence_ids.length} affected ·{" "}
            {previewScopeSummary.locked_occurrence_ids.length} locked ·{" "}
            {previewScopeSummary.affected_zone_ids.length} zone(s)
          </span>
        </div>
      )}

      {error && (
        <p
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive-muted px-2 py-1 text-[11px] text-destructive-text"
        >
          {error}
        </p>
      )}
    </section>
  );
}
