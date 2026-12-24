"use client";

import {
  Activity,
  ChevronDown,
  ChevronUp,
  History,
  Table2,
} from "lucide-react";
import StudioDockDrawer from "@/components/workspace/StudioDockDrawer";
import type { StudioPublishHistoryItem } from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export interface StudioBottomDrawerProps {
  projectId: number;
  historyItems: StudioPublishHistoryItem[];
  onFocusComponent?: (componentId: string) => void;
}

const ACTION_LABELS: Record<string, string> = {
  checkpoint: "Draft Saved",
  publish: "Published to Project",
  pull: "Pulled Updates",
  approve: "Approved",
  reject: "Changes Requested",
  rollback: "Restored Version",
};

export default function StudioBottomDrawer({
  projectId,
  historyItems,
  onFocusComponent,
}: StudioBottomDrawerProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const bottomDrawerOpen = useProjectStore((s) => s.bottomDrawerOpen);
  const setBottomDrawerOpen = useProjectStore((s) => s.setBottomDrawerOpen);
  const bottomDrawerTab = useProjectStore((s) => s.bottomDrawerTab);
  const setBottomDrawerTab = useProjectStore((s) => s.setBottomDrawerTab);
  const studioActivityLog = useProjectStore((s) => s.studioActivityLog);

  const studioDef = STUDIO_REGISTRY[activeStudio];

  const selectTab = (tab: "schedules" | "history" | "activity") => {
    if (bottomDrawerOpen && bottomDrawerTab === tab) {
      setBottomDrawerOpen(false);
      return;
    }
    setBottomDrawerTab(tab);
    setBottomDrawerOpen(true);
  };

  return (
    <section
      data-testid="studio-bottom-drawer"
      aria-label="Schedules, Revision History and Live Activity"
      className="shrink-0 border-t border-border bg-card text-xs text-foreground"
    >
      {/* Collapsed / Toggle Bar */}
      <div className="flex h-8 items-center justify-between bg-background-secondary px-3">
        <div className="flex items-center gap-1" role="tablist" aria-label="Bottom drawer tabs">
          <button
            type="button"
            role="tab"
            aria-selected={bottomDrawerOpen && bottomDrawerTab === "schedules"}
            onClick={() => selectTab("schedules")}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium transition",
              bottomDrawerOpen && bottomDrawerTab === "schedules"
                ? "bg-card text-primary shadow-xs ring-1 ring-border"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <Table2 className="size-3.5" aria-hidden="true" />
            <span>Schedules</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={bottomDrawerOpen && bottomDrawerTab === "history"}
            onClick={() => selectTab("history")}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium transition",
              bottomDrawerOpen && bottomDrawerTab === "history"
                ? "bg-card text-primary shadow-xs ring-1 ring-border"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <History className="size-3.5" aria-hidden="true" />
            <span>Revision History ({historyItems.length})</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={bottomDrawerOpen && bottomDrawerTab === "activity"}
            onClick={() => selectTab("activity")}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium transition",
              bottomDrawerOpen && bottomDrawerTab === "activity"
                ? "bg-card text-primary shadow-xs ring-1 ring-border"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <Activity className="size-3.5" aria-hidden="true" />
            <span>Live Activity ({studioActivityLog.length})</span>
          </button>
        </div>

        <button
          type="button"
          aria-expanded={bottomDrawerOpen}
          aria-label={bottomDrawerOpen ? "Collapse bottom drawer" : "Expand bottom drawer"}
          onClick={() => setBottomDrawerOpen(!bottomDrawerOpen)}
          className="inline-flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-surface-hover hover:text-foreground"
        >
          <span>{bottomDrawerOpen ? "Hide" : "Show"}</span>
          {bottomDrawerOpen ? (
            <ChevronDown className="size-3.5" aria-hidden="true" />
          ) : (
            <ChevronUp className="size-3.5" aria-hidden="true" />
          )}
        </button>
      </div>

      {/* Expanded Body */}
      {bottomDrawerOpen && (
        <div className="h-60 overflow-hidden border-t border-border bg-card">
          {bottomDrawerTab === "schedules" && (
            <StudioDockDrawer
              projectId={projectId}
              onFocusComponent={onFocusComponent}
              className="h-full border-t-0 shadow-none"
            />
          )}

          {bottomDrawerTab === "history" && (
            <div className="h-full overflow-y-auto p-3">
              {historyItems.length === 0 ? (
                <p className="py-8 text-center text-xs text-muted-foreground">
                  No published checkpoints yet for {studioDef.label}. Save a draft or publish to start history.
                </p>
              ) : (
                <ul className="space-y-2">
                  {historyItems.map((item) => (
                    <li
                      key={item.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background-secondary px-3 py-2 text-[11.5px]"
                    >
                      <div className="min-w-0">
                        <span className="font-semibold text-foreground">
                          {ACTION_LABELS[item.action] ?? item.action}
                        </span>
                        <span className="ml-2 text-muted-foreground">
                          Draft v{item.working_revision_number}
                          {item.federated_revision_id ? ` · Shared v${item.federated_revision_id}` : ""}
                        </span>
                        {item.comment && (
                          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                            {item.comment}
                          </p>
                        )}
                      </div>
                      <span className="shrink-0 text-[10.5px] text-muted-foreground">
                        {new Date(item.created_at).toLocaleString()}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {bottomDrawerTab === "activity" && (
            <div className="h-full overflow-y-auto p-3">
              {studioActivityLog.length === 0 ? (
                <p className="py-8 text-center text-xs text-muted-foreground">
                  Live updates from collaborators and background checks will appear here.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {studioActivityLog.map((ev) => (
                    <li
                      key={ev.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background-secondary px-3 py-2 text-[11.5px]"
                    >
                      <span className="text-foreground">{ev.summary}</span>
                      <span className="shrink-0 text-[10.5px] text-muted-foreground">
                        {new Date(ev.at).toLocaleTimeString()}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
