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
      className="shrink-0 border-t border-[#E2E8F0] bg-white text-xs text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4]"
    >
      {/* Collapsed / Toggle Bar */}
      <div className="flex h-8 items-center justify-between bg-[#F8FAFC] px-3 dark:bg-[#18191C]">
        <div className="flex items-center gap-1" role="tablist" aria-label="Bottom drawer tabs">
          <button
            type="button"
            role="tab"
            aria-selected={bottomDrawerOpen && bottomDrawerTab === "schedules"}
            onClick={() => selectTab("schedules")}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium transition",
              bottomDrawerOpen && bottomDrawerTab === "schedules"
                ? "bg-white text-[#0F766E] shadow-xs ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                : "text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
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
                ? "bg-white text-[#0F766E] shadow-xs ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                : "text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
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
                ? "bg-white text-[#0F766E] shadow-xs ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-white dark:ring-[#383C44]"
                : "text-[#475569] hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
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
          className="inline-flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 text-[11px] text-[#475569] hover:bg-white hover:text-[#0F172A] dark:hover:bg-[#2E3137] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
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
        <div className="h-60 overflow-hidden border-t border-[#E2E8F0] bg-white dark:bg-[#25272B] dark:border-[#383C44]">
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
                <p className="py-8 text-center text-xs text-[#475569] dark:text-[#B8C0CC]">
                  No published checkpoints yet for {studioDef.label}. Save a draft or publish to start history.
                </p>
              ) : (
                <ul className="space-y-2">
                  {historyItems.map((item) => (
                    <li
                      key={item.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11.5px] dark:border-[#383C44] dark:bg-[#18191C]"
                    >
                      <div className="min-w-0">
                        <span className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                          {ACTION_LABELS[item.action] ?? item.action}
                        </span>
                        <span className="ml-2 text-[#475569] dark:text-[#B8C0CC]">
                          Draft v{item.working_revision_number}
                          {item.federated_revision_id ? ` · Shared v${item.federated_revision_id}` : ""}
                        </span>
                        {item.comment && (
                          <p className="mt-0.5 truncate text-[11px] text-[#475569] dark:text-[#B8C0CC]">
                            {item.comment}
                          </p>
                        )}
                      </div>
                      <span className="shrink-0 text-[10.5px] text-[#64748B] dark:text-[#B8C0CC]">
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
                <p className="py-8 text-center text-xs text-[#475569] dark:text-[#B8C0CC]">
                  Live updates from collaborators and background checks will appear here.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {studioActivityLog.map((ev) => (
                    <li
                      key={ev.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11.5px] dark:border-[#383C44] dark:bg-[#18191C]"
                    >
                      <span className="text-[#0F172A] dark:text-[#F1F2F4]">{ev.summary}</span>
                      <span className="shrink-0 text-[10.5px] text-[#64748B] dark:text-[#B8C0CC]">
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
