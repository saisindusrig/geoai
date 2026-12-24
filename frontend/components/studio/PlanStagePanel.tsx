"use client";

import { useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Compass,
  FileUp,
  MapPin,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import {
  ASSISTANT_ACCEPTED_EXTENSIONS,
  uploadAssistantAttachment,
  type IngestedAttachmentSummary,
} from "@/lib/site-assistant";
import type { StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

export interface PlanStagePanelProps {
  project: Project;
  workingState: StudioWorkingStateResponse | null;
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
  busyAction: string | null;
  onPullUpdates: () => void;
  onApplyPlanAndContinue: () => void;
}

function confidenceBadge(summary: Record<string, string>): {
  label: string;
  tone: string;
} {
  const vals = Object.values(summary);
  if (vals.includes("MISSING_ASSUMED")) {
    return { label: "Needs Confirmation", tone: "text-amber-700 dark:text-[#FCD581]" };
  }
  if (vals.includes("ESTIMATED_LOW_CONF")) {
    return { label: "Estimated", tone: "text-sky-700 dark:text-[#7DD3FC]" };
  }
  return { label: "Verified File", tone: "text-emerald-700 dark:text-[#86EFAC]" };
}

export default function PlanStagePanel({
  project,
  workingState,
  brief,
  onChangeBrief,
  plainValues,
  solverParams,
  onChangePlainParam,
  attachments,
  onAttachmentAdded,
  confirmedInputs,
  onToggleConfirmedInput,
  busyAction,
  onPullUpdates,
  onApplyPlanAndContinue,
}: PlanStagePanelProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const setActiveTool = useProjectStore((s) => s.setActiveTool);
  const drawnBoundary = useProjectStore((s) => s.drawnBoundary);
  const drawnAlignment = useProjectStore((s) => s.drawnAlignment);
  const canonicalParamsByStudio = useProjectStore((s) => s.paramsByStudio);
  const canonicalBrief = useProjectStore((s) => s.briefText);
  const setStudioParamsBulk = useProjectStore((s) => s.setStudioParamsBulk);
  const setBriefText = useProjectStore((s) => s.setBriefText);
  const canonicalStudioParams = canonicalParamsByStudio[activeStudio] ?? {};
  const effectiveBrief = brief !== "" ? brief : canonicalBrief;

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const hasBoundaryOrPath = Boolean(
    project.boundary_geojson ||
      project.alignment_geojson ||
      drawnBoundary ||
      drawnAlignment,
  );
  const hasLocation =
    Boolean(project.location_name) ||
    (project.center_lat !== null && project.center_lng !== null);

  const handleFiles = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadError(null);
    try {
      const summary = await uploadAssistantAttachment(file, project.id);
      onAttachmentAdded(summary);
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : "Could not read that file. Please try another format.",
      );
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const assumedItems: Array<{ id: string; label: string; confirmed: boolean }> = [
    {
      id: "site_location",
      label: hasLocation
        ? `Project site: ${project.location_name || "Coordinates saved"}`
        : "Site location is using default climate & wind assumptions",
      confirmed: hasLocation || confirmedInputs.includes("site_location"),
    },
    {
      id: "site_boundary",
      label: hasBoundaryOrPath
        ? "Site boundary / corridor line recorded"
        : "Plot boundary or road path not drawn yet",
      confirmed: hasBoundaryOrPath || confirmedInputs.includes("site_boundary"),
    },
    {
      id: "ground_condition",
      label:
        activeStudio === "structural" || activeStudio === "civil"
          ? `Ground assumption: ${String(plainValues.soil_condition ?? plainValues.soil_strength ?? "medium")} soil (${String(solverParams.soil_bearing_kpa ?? "standard")} capacity)`
          : "Using standard local building rules and smart defaults",
      confirmed: confirmedInputs.includes("ground_condition"),
    },
  ];

  const canEdit = workingState?.permissions?.can_edit ?? true;

  return (
    <div data-testid="plan-stage-panel" className="space-y-4 p-3.5 text-xs text-[#0F172A] dark:text-[#F1F2F4]">
      <div className="space-y-1">
        <h2 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          {studioDef.workflowConfig.plan.title}
        </h2>
        <p className="text-[11.5px] leading-relaxed text-[#475569] dark:text-[#B8C0CC]">
          {studioDef.ownerDescription}
        </p>
      </div>

      {/* Upstream Updates Notice */}
      {workingState?.has_upstream_updates && (
        <div
          data-testid="plan-pull-upstream-card"
          className="space-y-2 rounded-xl border border-sky-200 bg-sky-50 p-3 dark:border-[#7DD3FC]/40 dark:bg-[#1A2F3D]"
        >
          <div className="flex items-start gap-2">
            <RefreshCw className="mt-0.5 size-4 shrink-0 text-sky-700 dark:text-[#7DD3FC]" aria-hidden="true" />
            <div className="min-w-0">
              <p className="font-semibold text-sky-900 dark:text-[#BAE6FD]">Updates available from other studios</p>
              <p className="mt-0.5 text-[11px] text-sky-800 dark:text-[#7DD3FC]">
                {workingState.upstream_update_summaries[0] ||
                  "Another studio published changes. Pull them into your reference view without losing your draft."}
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={onPullUpdates}
            className="w-full cursor-pointer rounded-lg border border-sky-300 bg-white px-3 py-1.5 text-[11.5px] font-semibold text-sky-900 transition hover:bg-sky-100 disabled:opacity-50 dark:border-[#7DD3FC]/50 dark:bg-[#25272B] dark:text-[#BAE6FD] dark:hover:bg-[#27465B]"
          >
            Pull Latest Updates
          </button>
        </div>
      )}

      {/* Plain-English Brief */}
      <label className="block space-y-1.5">
        <span className="text-[11.5px] font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
          What would you like to build?
        </span>
        <textarea
          rows={3}
          value={effectiveBrief}
          disabled={!canEdit}
          onChange={(e) => {
            const next = e.target.value;
            setBriefText(next);
            onChangeBrief(next);
          }}
          placeholder={`Describe your ${studioDef.label.toLowerCase()} goals in plain English…`}
          className="w-full resize-none rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs text-[#0F172A] outline-none transition focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
        />
      </label>

      {/* Site & Boundary Setup */}
      <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
            <MapPin className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            Site &amp; Location
          </span>
          <span className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">
            {hasLocation ? project.location_name || "Coordinates set" : "Default site"}
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => {
              setViewportMode("cesium");
              setActiveTool(activeStudio === "civil" ? "draw-line" : "draw-rectangle");
            }}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[11px] font-medium text-[#0F172A] transition hover:border-[#0F766E] hover:text-[#0F766E] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <Compass className="size-3.5" aria-hidden="true" />
            {activeStudio === "civil" ? "Draw Road on Map" : "Draw Site Boundary"}
          </button>
          <button
            type="button"
            onClick={() => setViewportMode("cesium")}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[11px] font-medium text-[#475569] transition hover:bg-slate-100 dark:bg-[#25272B] dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:text-[#B8C0CC]"
          >
            Open Site View
          </button>
        </div>
      </div>

      {/* Multi-Format Drag-and-Drop Ingestion Uploader */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void handleFiles(e.dataTransfer.files);
        }}
        className={cn(
          "space-y-2 rounded-xl border border-dashed p-3 transition",
          dragging
            ? "border-[#0F766E] bg-[#0F766E]/5 dark:border-white dark:bg-white/8"
            : "border-[#E2E8F0] bg-[#F8FAFC] dark:border-[#383C44] dark:bg-[#18191C]",
        )}
      >
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Import Sketch, Drawing or 3D File</p>
            <p className="text-[10.5px] text-[#475569] dark:text-[#B8C0CC]">
              Photos, sketches, PDF, CAD, BIM, or 3D reference files
            </p>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept={ASSISTANT_ACCEPTED_EXTENSIONS}
            className="hidden"
            onChange={(e) => void handleFiles(e.target.files)}
          />
          <button
            type="button"
            disabled={uploading || !canEdit}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[11px] font-semibold text-[#0F172A] transition hover:border-[#0F766E] hover:text-[#0F766E] disabled:opacity-50 dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
          >
            <FileUp className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
            <span>{uploading ? "Reading…" : "Upload"}</span>
          </button>
        </div>

        {uploadError && (
          <p role="alert" className="rounded-lg bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-700 dark:bg-[#381F22] dark:text-[#FCA5A5]">
            {uploadError}
          </p>
        )}

        {attachments.length > 0 && (
          <ul className="space-y-1.5">
            {attachments.map((att) => {
              const badge = confidenceBadge(att.confidence_summary);
              return (
                <li
                  key={att.attachment_id}
                  className="rounded-lg border border-[#E2E8F0] bg-white p-2 text-[11px] dark:bg-[#25272B] dark:border-[#383C44]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium text-[#0F172A] dark:text-[#F1F2F4]">{att.filename}</span>
                    <span
                      className={cn(
                        "shrink-0 text-[10.5px] font-semibold",
                        att.quarantined
                          ? "text-rose-700 dark:text-[#FCA5A5]"
                          : badge.tone,
                      )}
                    >
                      {att.quarantined ? "Could not verify" : badge.label}
                    </span>
                  </div>
                  {att.quarantined && att.quarantine_reason && (
                    <p className="mt-1 text-[10.5px] text-rose-700 dark:text-[#FCA5A5]">{att.quarantine_reason}</p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Plain-English Smart Defaults */}
      <div className="space-y-2.5 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Key Choices (Smart Defaults)</p>
        <div className="space-y-2.5">
          {studioDef.plainEnglishParameters.map((param) => {
            const val = canonicalStudioParams[param.key] ?? plainValues[param.key] ?? param.defaultValue;
            return (
              <label key={param.key} className="block space-y-1">
                <span className="flex items-center justify-between text-[11px] font-medium text-[#475569] dark:text-[#B8C0CC]">
                  <span>{param.label}</span>
                  {param.unit && <span className="text-[10px] text-[#64748B] dark:text-[#B8C0CC]">{param.unit}</span>}
                </span>
                {param.control === "select" && param.options ? (
                  <select
                    aria-label={param.label}
                    disabled={!canEdit}
                    value={String(val)}
                    onChange={(e) => {
                      const opt = param.options?.find(
                        (o) => String(o.value) === e.target.value,
                      );
                      const nextVal = opt?.value ?? e.target.value;
                      setStudioParamsBulk(activeStudio, {
                        [param.key]: nextVal,
                        ...(opt?.solverPatch ?? {}),
                      });
                      onChangePlainParam(
                        param.key,
                        nextVal,
                        opt?.solverPatch,
                      );
                    }}
                    className="h-9 w-full cursor-pointer rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 text-xs text-[#0F172A] outline-none transition focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
                  >
                    {param.options.map((opt) => (
                      <option key={String(opt.value)} value={String(opt.value)}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                ) : param.control === "toggle" ? (
                  <input
                    type="checkbox"
                    disabled={!canEdit}
                    checked={Boolean(val)}
                    onChange={(e) => {
                      setStudioParamsBulk(activeStudio, { [param.key]: e.target.checked });
                      onChangePlainParam(param.key, e.target.checked);
                    }}
                    className="size-4 cursor-pointer accent-[#0F766E] dark:accent-white"
                  />
                ) : (
                  <input
                    type="number"
                    aria-label={param.label}
                    disabled={!canEdit}
                    min={param.min}
                    max={param.max}
                    step={param.step ?? "any"}
                    value={typeof val === "number" ? val : Number(val ?? 0)}
                    onChange={(e) => {
                      const num = Number(e.target.value);
                      const safe = Number.isFinite(num) ? num : Number(param.defaultValue);
                      setStudioParamsBulk(activeStudio, { [param.key]: safe });
                      onChangePlainParam(param.key, safe, { [param.key]: safe });
                    }}
                    className="h-9 w-full rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 text-xs tabular-nums text-[#0F172A] outline-none transition focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
                  />
                )}
              </label>
            );
          })}
        </div>
      </div>

      {/* Assumed vs Confirmed Summary */}
      <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">What Is Confirmed vs Assumed</p>
        <ul className="space-y-1.5">
          {assumedItems.map((item) => (
            <li
              key={item.id}
              className="flex items-start justify-between gap-2 text-[11px]"
            >
              <span className="flex items-start gap-1.5 text-[#475569] dark:text-[#B8C0CC]">
                {item.confirmed ? (
                  <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-600 dark:text-[#4ADE80]" aria-hidden="true" />
                ) : (
                  <AlertCircle className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-[#F5B94A]" aria-hidden="true" />
                )}
                <span>{item.label}</span>
              </span>
              {!item.confirmed && (
                <button
                  type="button"
                  onClick={() => onToggleConfirmedInput(item.id)}
                  className="shrink-0 cursor-pointer text-[10.5px] font-semibold text-[#0F766E] hover:underline dark:text-white"
                >
                  Confirm
                </button>
              )}
            </li>
          ))}
        </ul>
      </div>

      <button
        type="button"
        data-testid="plan-generate-cta"
        disabled={!canEdit || busyAction !== null}
        onClick={onApplyPlanAndContinue}
        className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#0F766E] px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-[#115E59] focus-visible:outline-1 focus-visible:outline-offset-1 focus-visible:outline-[#0F766E]/55 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB] dark:focus-visible:outline-white/50"
      >
        <Sparkles className="size-4" aria-hidden="true" />
        <span>
          {busyAction === "run_plan"
            ? `Creating ${studioDef.label} Layout…`
            : studioDef.workflowConfig.plan.ctaLabel}
        </span>
      </button>
    </div>
  );
}
