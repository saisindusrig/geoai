"use client";

import { useState } from "react";
import {
  Eye,
  EyeOff,
  Layers,
  MousePointerClick,
  Package,
  RefreshCw,
  Save,
  UploadCloud,
} from "lucide-react";
import ComponentBrowserPanel from "@/components/model-editor/ComponentBrowserPanel";
import { PropertiesPanel } from "@/components/model-editor/PropertiesPanel";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import { STUDIO_LIST, STUDIO_REGISTRY } from "@/lib/studio-registry";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export interface DesignStagePanelProps {
  editor: EditableModelEditor;
  workingState: StudioWorkingStateResponse | null;
  dirtyDraft: boolean;
  busyAction: string | null;
  onSaveDraft: () => void;
  onPublish: () => void;
  onPullUpdates: () => void;
}

export default function DesignStagePanel({
  editor,
  workingState,
  dirtyDraft,
  busyAction,
  onSaveDraft,
  onPublish,
  onPullUpdates,
}: DesignStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const federatedUnderlayOpacity = useProjectStore((s) => s.federatedUnderlayOpacity);
  const setFederatedUnderlayOpacity = useProjectStore((s) => s.setFederatedUnderlayOpacity);
  const studioLayerVisibility = useProjectStore((s) => s.studioLayerVisibility);
  const setStudioLayerVisibility = useProjectStore((s) => s.setStudioLayerVisibility);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);

  const [catalogOpen, setCatalogOpen] = useState(false);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const otherStudios = STUDIO_LIST.filter((s) => s.id !== activeStudio);
  const canEdit = workingState?.permissions?.can_edit ?? true;
  const canPublish = workingState?.permissions?.can_publish ?? canEdit;
  const selected = editor.selected;

  return (
    <div data-testid="design-stage-panel" className="space-y-3.5 p-3.5 text-xs text-foreground">
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-foreground">
            {studioDef.workflowConfig.design.title}
          </h2>
          <button
            type="button"
            onClick={() => setViewportMode("split_2d_3d")}
            className="cursor-pointer rounded-lg border border-border bg-background-secondary px-2 py-1 text-[10.5px] font-medium text-primary hover:bg-surface-hover"
          >
            2D + 3D Split
          </button>
        </div>
        <p className="text-[11px] text-muted-foreground">
          Changes stay in your {studioDef.label} draft until you publish them to the shared project.
        </p>
      </div>

      {/* Selected Element Properties (reusing PropertiesPanel) */}
      <div className="rounded-xl border border-border bg-card">
        <div className="flex items-center justify-between border-b border-border bg-background-secondary px-3 py-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
            <MousePointerClick className="size-3.5 text-primary" aria-hidden="true" />
            {selected ? selected.name : "Selected Element"}
          </span>
          {selected && (
            <span className="rounded bg-card px-1.5 py-0.5 text-[10px] text-muted-foreground ring-1 ring-border">
              {selected.category}
            </span>
          )}
        </div>
        {selected ? (
          <div className="max-h-72 overflow-y-auto">
            <PropertiesPanel editor={editor} />
          </div>
        ) : (
          <p className="p-3 text-[11px] text-muted-foreground">
            Click any item in the 2D drawing or 3D view to inspect and adjust its size or position.
          </p>
        )}
      </div>

      {/* Studio-Scoped Parts Catalog (reusing ComponentBrowserPanel cleanly) */}
      <div className="rounded-xl border border-border bg-card">
        <button
          type="button"
          aria-expanded={catalogOpen}
          onClick={() => setCatalogOpen((v) => !v)}
          className="flex w-full cursor-pointer items-center justify-between bg-background-secondary px-3 py-2.5 text-left font-semibold text-foreground hover:bg-surface-hover"
        >
          <span className="inline-flex items-center gap-1.5">
            <Package className="size-3.5 text-primary" aria-hidden="true" />
            Add {studioDef.label} Parts &amp; Components
          </span>
          <span className="text-[11px] font-medium text-primary">
            {catalogOpen ? "Hide" : "Browse"}
          </span>
        </button>
        {catalogOpen && (
          <div
            data-studio-catalog-container
            className="max-h-80 overflow-y-auto border-t border-border"
          >
            <ComponentBrowserPanel
              key={studioDef.id}
              editor={editor}
              allowedCategories={studioDef.catalogCategories}
              compactStudioMode
            />
          </div>
        )}
      </div>

      {/* Reference Layers from Other Studios */}
      <div className="space-y-2.5 rounded-xl border border-border bg-background-secondary p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
            <Layers className="size-3.5 text-primary" aria-hidden="true" />
            Other Studios (Reference)
          </span>
          <span className="text-[10.5px] tabular-nums text-muted-foreground">
            {Math.round(federatedUnderlayOpacity * 100)}% opacity
          </span>
        </div>

        <label className="block space-y-1">
          <span className="sr-only">Reference studio opacity</span>
          <input
            type="range"
            min={0.1}
            max={1}
            step={0.05}
            value={federatedUnderlayOpacity}
            onChange={(e) => setFederatedUnderlayOpacity(Number(e.target.value))}
            className="w-full cursor-pointer accent-primary"
          />
        </label>

        <div className="grid grid-cols-3 gap-1.5">
          {otherStudios.map((st) => {
            const visible = studioLayerVisibility[st.id];
            return (
              <button
                key={st.id}
                type="button"
                aria-pressed={visible}
                onClick={() => setStudioLayerVisibility(st.id, !visible)}
                className={cn(
                  "inline-flex cursor-pointer items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-medium transition",
                  visible
                    ? "border-primary/40 bg-card text-foreground"
                    : "border-border bg-secondary text-muted-foreground",
                )}
              >
                {visible ? (
                  <Eye className="size-3 text-primary" aria-hidden="true" />
                ) : (
                  <EyeOff className="size-3" aria-hidden="true" />
                )}
                <span>{st.shortLabel}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Draft & Publish Card */}
      <div className="space-y-2 rounded-xl border border-border bg-card p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-foreground">Draft &amp; Publishing</span>
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-[10px] font-semibold",
              dirtyDraft
                ? "bg-warning-muted text-warning-text"
                : workingState?.status === "approved"
                  ? "bg-success-muted text-success-text"
                  : "bg-background-secondary text-muted-foreground",
            )}
          >
            {dirtyDraft
              ? "Unsaved edits"
              : workingState?.status === "approved"
                ? "Approved"
                : workingState?.status === "published"
                  ? "Published"
                  : "Draft"}
          </span>
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            disabled={!canEdit || !dirtyDraft || busyAction !== null}
            onClick={onSaveDraft}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-border bg-background-secondary px-3 py-2 text-[11.5px] font-semibold text-foreground transition hover:bg-surface-hover disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Save className="size-3.5" aria-hidden="true" />
            <span>{busyAction === "save_draft" ? "Saving…" : "Save Draft"}</span>
          </button>

          <button
            type="button"
            data-testid="design-publish-btn"
            disabled={!canPublish || busyAction !== null}
            onClick={onPublish}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-[11.5px] font-semibold text-primary-foreground transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
          >
            <UploadCloud className="size-3.5" aria-hidden="true" />
            <span>{busyAction === "publish" ? "Publishing…" : "Publish"}</span>
          </button>
        </div>

        {workingState?.has_upstream_updates && (
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={onPullUpdates}
            className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-info/40 bg-info-muted px-3 py-1.5 text-[11px] font-semibold text-info-text hover:opacity-90 disabled:opacity-50"
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Pull Updates from Other Studios
          </button>
        )}
      </div>
    </div>
  );
}
