"use client";

import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Calendar,
  CheckCircle2,
  GitCompareArrows,
  Package,
  Play,
  Sliders,
} from "lucide-react";
import type { Studio2DViewKind } from "@/lib/site-assistant";
import type { StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

const PLAIN_VIEW_LABELS: Partial<Record<Studio2DViewKind, string>> = {
  plan: "Floor Layout",
  section: "Cross Section",
  elevation: "Exterior Elevations",
  bmd_sfd: "Beam & Column Forces",
  shell_contour: "Slab Stress Map",
  sld: "Power Distribution",
  riser: "System Riser Diagram",
  thermal_profile: "Daily Cooling & Heating",
  alignment_profile: "Road Slope Profile",
  cross_section: "Road Cross Section",
  mass_haul: "Earthwork Cut & Fill",
  geotech_mesh: "Ground Stability Map",
};

export interface AnalyzeStagePanelProps {
  project: Project;
  workingState: StudioWorkingStateResponse | null;
  busyAction: string | null;
  onRunAnalysis: () => void;
  onOpenAdvanced: () => void;
}

export default function AnalyzeStagePanel({
  project,
  workingState,
  busyAction,
  onRunAnalysis,
  onOpenAdvanced,
}: AnalyzeStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const studioResults = useProjectStore((s) => s.studioResults);
  const active2dViewKind = useProjectStore((s) => s.active2dViewKind);
  const setActive2dViewKind = useProjectStore((s) => s.setActive2dViewKind);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const archRenderMode = useProjectStore((s) => s.archRenderMode);
  const setArchRenderMode = useProjectStore((s) => s.setArchRenderMode);
  const structuralOverlayMode = useProjectStore((s) => s.structuralOverlayMode);
  const setStructuralOverlayMode = useProjectStore((s) => s.setStructuralOverlayMode);

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const latestResult = studioResults[activeStudio];
  const ownerSummary = (latestResult?.owner_summary ?? {}) as Record<string, unknown>;
  const assumedInputs = latestResult?.governance?.assumed_inputs ?? [];
  const passed = latestResult?.independent_verification?.passed;
  const qaPassed = latestResult?.bim_qa?.passed;
  const running = busyAction === "analyze";

  const statusInfo = !latestResult
    ? {
        label: "Not Checked Yet",
        detail: "Run a quick check to verify safety, comfort, and clearances for your current draft.",
        tone: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]",
        icon: Activity,
      }
    : passed && qaPassed && assumedInputs.length === 0
      ? {
          label: "Pass",
          detail:
            typeof ownerSummary.safety_status_plain === "string"
              ? ownerSummary.safety_status_plain
              : "All automated safety and performance checks passed.",
          tone: "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#BBF7D0]",
          icon: CheckCircle2,
        }
      : passed && assumedInputs.length > 0
        ? {
            label: "Preliminary (Assumptions Unverified)",
            detail: `Checks passed using ${assumedInputs.length} estimated site input${assumedInputs.length === 1 ? "" : "s"}. Confirm site data before final issue.`,
            tone: "border-amber-200 bg-amber-50 text-amber-900 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FDE68A]",
            icon: AlertTriangle,
          }
        : {
            label: "Needs Attention",
            detail:
              latestResult.readiness_blockers?.[0] ||
              "Some elements need resizing or review before final approval.",
            tone: "border-rose-200 bg-rose-50 text-rose-900 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FECACA]",
            icon: AlertTriangle,
          };

  const StatusIcon = statusInfo.icon;

  const analyticalViews = studioDef.supported2DViews.filter((v) => v.kind !== "dag_graph");

  return (
    <div data-testid="analyze-stage-panel" className="space-y-4 p-3.5 text-xs text-[#0F172A] dark:text-[#F1F2F4]">
      <div className="space-y-1">
        <h2 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          {studioDef.workflowConfig.analyze.title}
        </h2>
        <p className="text-[11.5px] text-[#475569] dark:text-[#B8C0CC]">
          Checks run against your current {studioDef.label} draft without changing your geometry.
        </p>
      </div>

      {/* Primary Action */}
      <button
        type="button"
        data-testid="analyze-run-check-btn"
        disabled={running || busyAction !== null}
        onClick={onRunAnalysis}
        className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#0F766E] px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-[#115E59] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB] dark:focus-visible:outline-white/50"
      >
        <Play className="size-4" aria-hidden="true" />
        <span>
          {running ? "Checking Safety & Performance…" : "Run Safety & Performance Check"}
        </span>
      </button>

      {/* Plain-English Status Summary */}
      <div className={cn("space-y-1.5 rounded-xl border p-3", statusInfo.tone)}>
        <div className="flex items-center gap-2">
          <StatusIcon className="size-4 shrink-0" aria-hidden="true" />
          <span className="font-semibold">{statusInfo.label}</span>
        </div>
        <p className="text-[11.5px] leading-relaxed">{statusInfo.detail}</p>
        {workingState?.revalidation_status === "running" && (
          <p className="text-[11px] font-medium">
            Re-checking impact from recent updates in other studios…
          </p>
        )}
      </div>

      {/* Analytical View Toggles */}
      <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Visual Inspection Views</p>
        <div className="flex flex-wrap gap-1.5">
          {analyticalViews.map((view) => {
            const active = active2dViewKind === view.kind;
            return (
              <button
                key={view.kind}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setActive2dViewKind(view.kind);
                  setViewportMode("split_2d_3d");
                }}
                className={cn(
                  "cursor-pointer rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition",
                  active
                    ? "border-[#0F766E] bg-[#0F766E] text-white dark:border-white dark:bg-white dark:text-[#18191C]"
                    : "border-[#E2E8F0] bg-white text-[#475569] hover:border-[#0F766E] hover:text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:border-white dark:hover:text-[#F1F2F4]",
                )}
              >
                {PLAIN_VIEW_LABELS[view.kind] ?? view.label}
              </button>
            );
          })}
        </div>

        {(activeStudio === "architecture" || activeStudio === "structural") && (
          <div className="flex flex-wrap gap-1.5 border-t border-[#E2E8F0] pt-2 dark:border-[#383C44]">
            {studioDef.overlayModes.slice(0, 4).map((ov) => {
              const active =
                activeStudio === "architecture"
                  ? archRenderMode === ov.id
                  : structuralOverlayMode === ov.id;
              return (
                <button
                  key={ov.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    if (activeStudio === "architecture") {
                      setArchRenderMode(
                        ov.id as
                          | "shaded"
                          | "clay"
                          | "hidden_line"
                          | "pbr"
                          | "daylight"
                          | "room_zones",
                      );
                    } else {
                      setStructuralOverlayMode(
                        ov.id as
                          | "none"
                          | "dcr"
                          | "bmd"
                          | "sfd"
                          | "axial"
                          | "modal"
                          | "shell_contour",
                      );
                    }
                  }}
                  className={cn(
                    "cursor-pointer rounded-md border px-2 py-1 text-[10.5px] font-medium transition",
                    active
                      ? "border-[#0F766E] bg-[#0F766E]/10 text-[#0F766E] dark:border-white dark:bg-white/12 dark:text-white"
                      : "border-[#E2E8F0] bg-white text-[#475569] hover:text-[#0F172A] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
                  )}
                >
                  {ov.label}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Shared Project Tools */}
      <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Shared Project Estimates &amp; Options</p>
        <div className="grid grid-cols-2 gap-1.5">
          <Link
            href={`/projects/${project.id}/estimate`}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <Package className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Material Quantities
          </Link>
          <Link
            href={`/projects/${project.id}/cost`}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <BarChart3 className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Cost Summary
          </Link>
          <Link
            href={`/projects/${project.id}/timeline`}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <Calendar className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Timeline
          </Link>
          <Link
            href={`/projects/${project.id}/scenarios`}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <GitCompareArrows className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Scenarios
          </Link>
        </div>
      </div>

      {/* Advanced Engineering Drawer Trigger */}
      <button
        type="button"
        data-testid="open-advanced-drawer-btn"
        onClick={onOpenAdvanced}
        className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11.5px] font-semibold text-[#0F172A] transition hover:border-[#0F766E] hover:text-[#0F766E] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white dark:focus-visible:outline-white/50"
      >
        <Sliders className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
        <span>Open Advanced Solver Settings &amp; Calculations</span>
      </button>
    </div>
  );
}
