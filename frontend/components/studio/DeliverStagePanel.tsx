"use client";

import Link from "next/link";
import { useState } from "react";
import {
  AlertTriangle,
  Archive,
  BarChart3,
  Calendar,
  CheckCircle2,
  Download,
  FileText,
  GitCompareArrows,
  Package,
} from "lucide-react";
import { downloadFile } from "@/lib/download";
import type { StudioId } from "@/lib/site-assistant";
import {
  getDeliverablesZipUrl,
  type ExportBlockerItem,
  type StudioWorkingStateResponse,
} from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY, type StudioWorkflowStage } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

export interface DeliverStagePanelProps {
  project: Project;
  workingState: StudioWorkingStateResponse | null;
  federatedRevisionId: number | null;
  onJumpToBlocker: (studioId?: StudioId | null, stage?: StudioWorkflowStage) => void;
}

export default function DeliverStagePanel({
  project,
  workingState,
  federatedRevisionId,
  onJumpToBlocker,
}: DeliverStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const studioOverview = useProjectStore((s) => s.studioOverview);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const blockers: ExportBlockerItem[] =
    workingState?.export_blockers?.length
      ? workingState.export_blockers
      : studioOverview?.export_blockers ?? [];
  const exportEligible =
    workingState?.export_eligible ?? studioOverview?.export_eligible ?? blockers.length === 0;

  const handleDownload = async (id: string, url: string, fallbackName: string) => {
    setDownloadingId(id);
    setDownloadError(null);
    try {
      await downloadFile(url, fallbackName);
    } catch (err) {
      setDownloadError(
        err instanceof Error ? err.message : "Could not download this file right now.",
      );
    } finally {
      setDownloadingId(null);
    }
  };

  return (
    <div data-testid="deliver-stage-panel" className="space-y-4 p-3.5 text-xs text-[#0F172A] dark:text-[#F1F2F4]">
      <div className="space-y-1">
        <h2 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          {studioDef.workflowConfig.deliver.title}
        </h2>
        <p className="text-[11.5px] text-[#475569] dark:text-[#B8C0CC]">
          Download verified drawings, 3D models, and full project reports.
        </p>
      </div>

      {/* Export Readiness Gate Banner */}
      {exportEligible ? (
        <div
          data-testid="export-readiness-banner"
          data-ready="true"
          className="space-y-1.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-emerald-900 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#BBF7D0]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <CheckCircle2 className="size-4 shrink-0 text-emerald-600 dark:text-[#4ADE80]" aria-hidden="true" />
            <span>Ready for Issue</span>
          </div>
          <p className="text-[11px]">
            All quality checks and studio reviews passed. Certified deliverables are unlocked.
          </p>
        </div>
      ) : (
        <div
          data-testid="export-readiness-banner"
          data-ready="false"
          className="space-y-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-950 dark:border-[#F5B94A]/40 dark:bg-[#332714]"
        >
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="size-4 shrink-0 text-amber-600 dark:text-[#F5B94A]" aria-hidden="true" />
            <span>Blocked — Review Required Before Final Issue</span>
          </div>
          <ul className="space-y-1.5">
            {blockers.slice(0, 4).map((b, idx) => (
              <li
                key={`${b.code}-${idx}`}
                className="flex items-start justify-between gap-2 rounded-lg border border-amber-200/80 bg-white/80 p-2 text-[11px] dark:bg-[#25272B]/80"
              >
                <div className="min-w-0">
                  <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{b.title}</p>
                  <p className="text-[#475569] dark:text-[#B8C0CC]">{b.plain_english_reason}</p>
                </div>
                <button
                  type="button"
                  onClick={() => onJumpToBlocker(b.target_studio, b.target_stage ?? "review")}
                  className="shrink-0 cursor-pointer rounded-md bg-[#0F766E] px-2 py-1 text-[10.5px] font-semibold text-white hover:bg-[#115E59] dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  Fix in Review
                </button>
              </li>
            ))}
          </ul>
          <button
            type="button"
            disabled={downloadingId !== null}
            onClick={() =>
              void handleDownload(
                "preliminary-zip",
                getDeliverablesZipUrl(project.id, {
                  revisionId: federatedRevisionId,
                  draftPreview: true,
                }),
                `project-${project.id}-preliminary-preview.zip`,
              )
            }
            className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50 dark:border-[#F5B94A]/50 dark:bg-[#25272B] dark:text-[#FDE68A] dark:hover:bg-[#4A381B]"
          >
            <Download className="size-3.5" aria-hidden="true" />
            <span>Download Preliminary Draft Preview</span>
          </button>
        </div>
      )}

      {downloadError && (
        <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700 dark:bg-[#381F22] dark:text-[#FCA5A5]">
          {downloadError}
        </p>
      )}

      {/* Full Multi-Studio Deliverables Bundle */}
      <button
        type="button"
        data-testid="deliverables-zip-btn"
        disabled={!exportEligible || downloadingId !== null}
        onClick={() =>
          void handleDownload(
            "full-zip",
            getDeliverablesZipUrl(project.id, {
              revisionId: federatedRevisionId,
              draftPreview: false,
            }),
            `project-${project.id}-deliverables.zip`,
          )
        }
        className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#0F766E] px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-45 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
      >
        <Archive className="size-4" aria-hidden="true" />
        <span>
          {downloadingId === "full-zip"
            ? "Preparing Complete Package…"
            : "Download Complete Project Package (.ZIP)"}
        </span>
      </button>

      {/* Studio-Specific Deliverables */}
      <div className="space-y-2">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{studioDef.label} Deliverables</p>
        <div className="space-y-2">
          {studioDef.deliverables.map((del) => {
            const blocked = del.certifiedOnly && !exportEligible;
            const isV2 =
              del.apiVersion === "v2" || del.endpointSuffix.includes("/cad2d/exports/publish-batch");
            const sep = del.endpointSuffix.includes("?") ? "&" : "?";
            const revQs = isV2
              ? (!exportEligible ? `${sep}draft_preview=true` : "")
              : federatedRevisionId
                ? `${sep}revision_id=${encodeURIComponent(String(federatedRevisionId))}`
                : "";
            const apiBase = isV2 ? `/api/v2/projects/${project.id}` : `/api/projects/${project.id}`;
            const url = `${apiBase}${del.endpointSuffix}${revQs}`;
            const busy = downloadingId === del.id;
            return (
              <div
                key={del.id}
                className="flex items-center justify-between gap-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 dark:border-[#383C44] dark:bg-[#18191C]"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate font-semibold text-[#0F172A] dark:text-[#F1F2F4]">{del.label}</span>
                    <span className="rounded bg-white px-1.5 py-0.5 text-[9.5px] font-semibold text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]">
                      {del.format}
                    </span>
                  </div>
                  {del.description && (
                    <p className="mt-0.5 text-[10.5px] text-[#475569] dark:text-[#B8C0CC]">{del.description}</p>
                  )}
                </div>
                <button
                  type="button"
                  disabled={blocked || downloadingId !== null}
                  onClick={() =>
                    void handleDownload(
                      del.id,
                      url,
                      `project-${project.id}-${del.id}.${del.format.toLowerCase()}`,
                    )
                  }
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[11px] font-semibold text-[#0F172A] transition hover:border-[#0F766E] hover:text-[#0F766E] disabled:cursor-not-allowed disabled:opacity-45 dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
                >
                  <Download className="size-3.5" aria-hidden="true" />
                  <span>{busy ? "Downloading…" : "Download"}</span>
                </button>
              </div>
            );
          })}
        </div>
      </div>

      {/* Shared Project-Level Tools Strip */}
      <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Shared Project Reports &amp; Tools</p>
        <div className="flex flex-wrap gap-1.5">
          <Link
            href={`/projects/${project.id}/estimate`}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <Package className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            BOQ
          </Link>
          <Link
            href={`/projects/${project.id}/cost`}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <BarChart3 className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Cost
          </Link>
          <Link
            href={`/projects/${project.id}/timeline`}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <Calendar className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Timeline
          </Link>
          <Link
            href={`/projects/${project.id}/scenarios`}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <GitCompareArrows className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Scenarios
          </Link>
          <Link
            href={`/projects/${project.id}/report`}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <FileText className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            PDF Report
          </Link>
        </div>
      </div>
    </div>
  );
}
