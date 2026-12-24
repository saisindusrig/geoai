"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Eye, Layers, Play, RotateCcw, ShieldCheck, Users, X, XCircle } from "lucide-react";
import {
  addPipelineZone,
  approvePipelinePart,
  approveProjectConcept,
  downloadReleaseArtifact,
  draftProjectConcept,
  executePipelinePart,
  fetchPipelineState,
  finalizePipelineRelease,
  planPipelinePart,
  previewPipelinePart,
  rejectPipelinePart,
  revisePipelinePart,
  undoPipelinePart,
  type PipelinePartRecord,
  type PipelineStageId,
  type PipelineStudioId,
} from "@/lib/project-events";
import { useProjectStore } from "@/stores/projectStore";
import { cn } from "@/lib/utils";

const STAGES: Array<{ id: PipelineStageId; label: string }> = [
  { id: "concept", label: "0 Concept" },
  { id: "outer_structure", label: "1 Outer" },
  { id: "internal_structure", label: "2 Internal" },
  { id: "mepf", label: "3 MEPF" },
  { id: "civil_site", label: "4 Civil" },
  { id: "final_release", label: "5 Final" },
];

const STATE_BADGE: Record<string, string> = {
  approved: "bg-emerald-100 text-emerald-800 border-emerald-200 dark:bg-[#1E3829] dark:text-[#86EFAC] dark:border-[#4ADE80]/40",
  awaiting_review: "bg-amber-100 text-amber-800 border-amber-200 dark:bg-[#3F3017] dark:text-[#FCD581] dark:border-[#F5B94A]/40",
  planned: "bg-sky-100 text-sky-800 border-sky-200 dark:bg-[#20394A] dark:text-[#7DD3FC] dark:border-[#7DD3FC]/40",
  pending: "bg-slate-100 text-slate-700 border-slate-200 dark:bg-[#1E2024] dark:text-[#D1D5DB] dark:border-[#383C44]",
  stale: "bg-orange-100 text-orange-800 border-orange-300 dark:bg-[#442C1A] dark:text-[#FDBA74]",
  failed: "bg-rose-100 text-rose-800 border-rose-200 dark:bg-[#462529] dark:text-[#FCA5A5] dark:border-[#F87171]/40",
  blocked: "bg-rose-100 text-rose-800 border-rose-200 dark:bg-[#462529] dark:text-[#FCA5A5] dark:border-[#F87171]/40",
  locked: "bg-slate-50 text-slate-400 border-slate-200 dark:bg-[#18191C] dark:text-[#94A3B8] dark:border-[#383C44]",
  inapplicable: "bg-slate-50 text-slate-400 border-slate-100 line-through dark:bg-[#18191C] dark:text-[#94A3B8] dark:border-[#32363E]",
};

const TYPOLOGY_OPTIONS: Array<{ value: string; label: string; studio: PipelineStudioId }> = [
  { value: "office", label: "Office", studio: "architecture" },
  { value: "residential", label: "Residential", studio: "architecture" },
  { value: "commercial", label: "Commercial", studio: "architecture" },
  { value: "mixed", label: "Mixed-Use", studio: "architecture" },
  { value: "industrial", label: "Industrial", studio: "structural" },
  { value: "hangar", label: "Hangar", studio: "structural" },
  { value: "road", label: "Road", studio: "civil" },
  { value: "bridge", label: "Bridge", studio: "civil" },
  { value: "civil_infra", label: "Civil / Infra", studio: "civil" },
];


export interface ProjectPipelineBarProps {
  projectId: number;
  onRevisionCommitted?: () => void;
}

export default function ProjectPipelineBar({ projectId, onRevisionCommitted }: ProjectPipelineBarProps) {
  const pipelineState = useProjectStore((s) => s.pipelineState);
  const pipelineLoaded = useProjectStore((s) => s.pipelineLoaded);
  const sseStatus = useProjectStore((s) => s.pipelineSseStatus);
  const headEtag = useProjectStore((s) => s.pipelineHeadEtag);
  const headRevNum = useProjectStore((s) => s.pipelineHeadRevisionId);
  const actorRole = useProjectStore((s) => s.pipelineActorRole);
  const allowedStudios = useProjectStore((s) => s.pipelineAllowedStudios);
  const activeZoneId = useProjectStore((s) => s.activePipelineZoneId);
  const activeStageId = useProjectStore((s) => s.activePipelineStageId);
  const setActiveZoneId = useProjectStore((s) => s.setActivePipelineZoneId);
  const setActiveStageId = useProjectStore((s) => s.setActivePipelineStageId);
  const setPipelineSnapshot = useProjectStore((s) => s.setPipelineSnapshot);
  const setPipelineGhostBoxes = useProjectStore((s) => s.setPipelineGhostBoxes);

  const [autoRunStage, setAutoRunStage] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedPartKey, setSelectedPartKey] = useState<string | null>(null);
  const [launcherOpen, setLauncherOpen] = useState(false);
  const [conceptTitle, setConceptTitle] = useState("Project Concept");
  const [conceptTypology, setConceptTypology] = useState("office");
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectNote, setRejectNote] = useState("");
  const rejectTriggerRef = useRef<HTMLButtonElement | null>(null);
  const rejectDialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!rejectModalOpen) return;
    const dialogEl = rejectDialogRef.current;
    const triggerEl = rejectTriggerRef.current;
    const focusables = dialogEl?.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setRejectModalOpen(false);
        return;
      }
      if (e.key === "Tab" && focusables && focusables.length > 0) {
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
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      triggerEl?.focus();
    };
  }, [rejectModalOpen]);

  const zones = pipelineState?.concept?.zones ?? [];
  const allParts = useMemo(() => Object.values(pipelineState?.parts ?? {}), [pipelineState]);

  const stageParts = useMemo(() => {
    return allParts.filter(
      (p) =>
        p.stage_id === activeStageId &&
        (!activeZoneId || p.zone_id === activeZoneId) &&
        p.state !== "inapplicable",
    );
  }, [allParts, activeStageId, activeZoneId]);

  const selectedPart: PipelinePartRecord | null = useMemo(() => {
    if (!stageParts.length) return null;
    if (selectedPartKey) {
      const found = stageParts.find((p) => `${p.zone_id}:${p.part_id}` === selectedPartKey);
      if (found) return found;
    }
    return stageParts[0];
  }, [stageParts, selectedPartKey]);

  const refreshAndNotify = async () => {
    const snap = await fetchPipelineState(projectId);
    setPipelineSnapshot(snap);
    onRevisionCommitted?.();
  };

  const runAction = async (key: string, fn: () => Promise<unknown>) => {
    setBusyKey(key);
    setErrorMsg(null);
    try {
      await fn();
      await refreshAndNotify();
    } catch (err) {
      const status = (err as { status?: number } | null)?.status;
      setErrorMsg(err instanceof Error ? err.message : "Pipeline action failed.");
      if (status === 412) {
        try {
          const fresh = await fetchPipelineState(projectId);
          setPipelineSnapshot(fresh);
        } catch {
          // ignore secondary refresh error
        }
      }
    } finally {
      setBusyKey(null);
    }
  };

  if (!pipelineLoaded && !pipelineState) {
    return (
      <div
        data-testid="project-pipeline-loading"
        className="flex items-center gap-2 border-b border-slate-200 bg-slate-50/90 px-3 py-1.5 text-xs text-slate-500 dark:border-[#383C44] dark:bg-[#18191C]/90 dark:text-[#B8C0CC]"
      >
        <Layers className="size-3.5 animate-pulse text-teal-700 dark:text-white" />
        <span>Loading staged pipeline…</span>
      </div>
    );
  }

  if (!pipelineState) {
    const canStartPipeline = actorRole === "owner" || actorRole === "editor";
    const selectedTypology = TYPOLOGY_OPTIONS.find((opt) => opt.value === conceptTypology) ?? TYPOLOGY_OPTIONS[0];
    return (
      <div
        data-testid="project-pipeline-launcher"
        className="flex flex-col gap-1 border-b border-slate-200 bg-slate-50/90 px-3 py-1.5 text-xs text-slate-700 dark:border-[#383C44] dark:bg-[#18191C]/90 dark:text-[#D1D5DB]"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
              <Layers className="size-3.5 text-teal-700 dark:text-white" />
              Staged Pipeline
            </span>
            <span className="text-[11px] text-slate-500 dark:text-[#B8C0CC]">
              {canStartPipeline
                ? "Not initialized · draft a Stage 0 concept to unlock staged reviews."
                : "Not initialized · read-only view."}
            </span>
          </div>
          {canStartPipeline ? (
            launcherOpen ? (
              <form
                className="flex flex-wrap items-center gap-1.5"
                onSubmit={(e) => {
                  e.preventDefault();
                  const title = conceptTitle.trim();
                  if (!title || busyKey !== null) return;
                  void runAction("draft-concept", () =>
                    draftProjectConcept(
                      projectId,
                      {
                        title,
                        summary: "",
                        zones: [
                          {
                            zone_id: "z1_main",
                            title: "Main Zone",
                            typology: selectedTypology.value,
                            origin_m: [0, 0, 0],
                            width_m: 24,
                            depth_m: 18,
                            height_m: 9,
                            floors: 1,
                            datum_elevation_m: 0,
                            primary_studio: selectedTypology.studio,
                          },
                        ],
                      },
                      headEtag,
                    ),
                  );
                }}
              >
                <input
                  type="text"
                  aria-label="Concept title"
                  value={conceptTitle}
                  onChange={(e) => setConceptTitle(e.target.value)}
                  placeholder="Concept title"
                  maxLength={200}
                  className="h-7 w-44 rounded border border-slate-300 bg-white px-2 text-[11px] text-slate-800 focus:border-teal-600 focus:outline-none dark:border-[#4A505A] dark:bg-[#25272B] dark:text-[#F1F2F4] dark:focus:border-white"
                />
                <select
                  aria-label="Zone typology"
                  value={conceptTypology}
                  onChange={(e) => setConceptTypology(e.target.value)}
                  className="h-7 rounded border border-slate-300 bg-white px-1.5 text-[11px] text-slate-800 focus:border-teal-600 focus:outline-none dark:border-[#4A505A] dark:bg-[#25272B] dark:text-[#F1F2F4] dark:focus:border-white"
                >
                  {TYPOLOGY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={busyKey !== null || !conceptTitle.trim()}
                  className="inline-flex h-7 items-center gap-1 rounded bg-teal-700 px-2.5 text-[11px] font-medium text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  {busyKey === "draft-concept" ? "Creating…" : "Create Draft"}
                </button>
                <button
                  type="button"
                  disabled={busyKey !== null}
                  onClick={() => {
                    setLauncherOpen(false);
                    setErrorMsg(null);
                  }}
                  className="h-7 rounded border border-slate-200 bg-white px-2 text-[11px] text-slate-600 hover:bg-slate-100 disabled:opacity-50 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
                >
                  Cancel
                </button>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setLauncherOpen(true)}
                className="inline-flex items-center gap-1 rounded bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                <Play className="size-3" />
                Start Staged Pipeline
              </button>
            )
          ) : (
            <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[10px] text-slate-500 dark:bg-[#2E3137]/70 dark:text-[#B8C0CC]">
              {actorRole}
            </span>
          )}
        </div>
      {errorMsg && (
          <div role="alert" className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] text-rose-800 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]">
            {errorMsg}
          </div>
        )}
      </div>
    );
  }

  const canEditStudio = (studio: string) =>
    actorRole === "owner" || (actorRole === "editor" && allowedStudios.includes(studio as never));
  const canReviewStudio = (studio: string) =>
    actorRole === "owner" ||
    (actorRole === "reviewer" && allowedStudios.includes(studio as never));

  return (
    <div
      data-testid="project-pipeline-bar"
      className="relative z-40 flex flex-col gap-1.5 border-b border-slate-200 bg-slate-50/95 px-3 py-2 text-xs text-slate-800 dark:border-[#383C44] dark:text-[#F1F2F4]"
    >
      {/* Row 1: Zone pills + Stage chips + Revision status */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
            <Layers className="size-3.5 text-teal-700 dark:text-white" />
            Pipeline
          </span>

          {/* Zone pills (strictly client-local filter) */}
          {zones.length > 0 && (
            <div className="flex items-center gap-1 border-r border-slate-200 pr-2 dark:border-[#383C44]" role="group" aria-label="Zones">
              {zones.map((z) => {
                const active = z.zone_id === activeZoneId;
                return (
                  <button
                    key={z.zone_id}
                    type="button"
                    onClick={() => setActiveZoneId(z.zone_id)}
                    className={cn(
                      "rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-colors",
                      active
                        ? "bg-slate-800 text-white"
                        : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100 dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:bg-[#2E3137]",
                    )}
                  >
                    {z.title}
                  </button>
                );
              })}
            </div>
          )}

          {/* Stage chips */}
          <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Pipeline stages">
            {STAGES.map((st) => {
              const active = st.id === activeStageId;
              const inStage = allParts.filter(
                (p) => p.stage_id === st.id && (!activeZoneId || p.zone_id === activeZoneId) && p.state !== "inapplicable",
              );
              const approvedCount = inStage.filter((p) => p.state === "approved").length;
              const hasStale = inStage.some((p) => p.state === "stale");
              const hasReview = inStage.some((p) => p.state === "awaiting_review");
              return (
                <button
                  key={st.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveStageId(st.id)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors",
                    active
                      ? "bg-teal-700 text-white dark:bg-white dark:text-[#18191C]"
                      : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-teal-50 dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:bg-white/10",
                  )}
                >
                  <span>{st.label}</span>
                  {st.id === "concept" ? (
                    pipelineState.concept.status === "approved" ? (
                      <CheckCircle2 className="size-3 text-emerald-400" />
                    ) : (
                      <span className="rounded bg-amber-100 px-1 text-[9px] text-amber-800 dark:bg-[#3F3017] dark:text-[#FCD581]">draft</span>
                    )
                  ) : inStage.length > 0 ? (
                    <span className={cn("text-[10px]", active ? "text-teal-100 dark:text-[#18191C]/70" : "text-slate-400 dark:text-[#94A3B8]")}>
                      {approvedCount}/{inStage.length}
                    </span>
                  ) : null}
                  {hasStale && <AlertTriangle className="size-3 text-orange-500" aria-label="Stale part" />}
                  {!hasStale && hasReview && <span className="size-1.5 rounded-full bg-amber-400" aria-label="Awaiting review" />}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2 text-[10px] text-slate-500 dark:text-[#B8C0CC]">
          <label className="inline-flex cursor-pointer items-center gap-1 text-slate-600 dark:text-[#B8C0CC]">
            <input
              type="checkbox"
              checked={autoRunStage}
              onChange={(e) => setAutoRunStage(e.target.checked)}
              className="rounded border-slate-300 dark:border-[#4A505A]"
            />
            Auto-run stage
          </label>
          <span
            data-testid="pipeline-sse-status"
            className={cn(
              "rounded px-1.5 py-0.5 text-[10px] font-medium",
              sseStatus === "connected"
                ? "bg-emerald-100 text-emerald-800 dark:bg-[#1E3829] dark:text-[#86EFAC]"
                : sseStatus === "reconnecting"
                  ? "bg-amber-100 text-amber-800 dark:bg-[#3F3017] dark:text-[#FCD581]"
                  : "bg-slate-200/70 text-slate-600 dark:bg-[#2E3137]/70 dark:text-[#B8C0CC]",
            )}
          >
            {sseStatus === "connected" ? "Live" : sseStatus === "reconnecting" ? "Reconnecting" : "Offline"}
          </span>
          <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono dark:bg-[#2E3137]/70">
            R{headRevNum ?? 0} · {actorRole}
          </span>
          <div className="relative">
            <button
              type="button"
              data-testid="pipeline-team-button"
              onClick={() => {
                if (typeof window !== "undefined") {
                  window.dispatchEvent(new CustomEvent("struvo:open-team-dialog"));
                }
              }}
              className="inline-flex items-center gap-1 rounded border border-border bg-card px-2 py-0.5 text-[10px] font-medium text-foreground hover:bg-surface-hover"
            >
              <Users className="size-3" />
              Team
            </button>
          </div>
        </div>
      </div>

      {/* Row 2: Concept gate or Sub-part action rail */}
      {activeStageId === "concept" ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#25272B]">
          <div>
            <span className="font-semibold text-slate-800 dark:text-[#F1F2F4]">{pipelineState.concept.title}</span>
            <span className="ml-2 text-slate-500 dark:text-[#B8C0CC]">
              Datum {pipelineState.concept.datum_elevation_m} m · SBC {pipelineState.concept.soil_sbc_kpa} kPa ({pipelineState.concept.soil_source})
            </span>
          </div>
          {pipelineState.concept.status === "draft" ? (
            <button
              type="button"
              disabled={busyKey !== null || (actorRole !== "owner" && actorRole !== "reviewer" && actorRole !== "editor")}
              onClick={() => void runAction("approve-concept", () => approveProjectConcept(projectId, headEtag))}
              className="inline-flex items-center gap-1 rounded bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
            >
              <ShieldCheck className="size-3.5" />
              Approve Concept & Unlock Parts
            </button>
          ) : (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 dark:text-[#86EFAC]">
              <CheckCircle2 className="size-3.5" />
              Concept Approved
            </span>
          )}
        </div>
      ) : stageParts.length > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#25272B]">
          <div className="flex flex-wrap items-center gap-1.5">
            {stageParts.map((p) => {
              const pk = `${p.zone_id}:${p.part_id}`;
              const isSel = selectedPart && `${selectedPart.zone_id}:${selectedPart.part_id}` === pk;
              return (
                <button
                  key={pk}
                  type="button"
                  onClick={() => setSelectedPartKey(pk)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] transition-colors",
                    isSel ? "ring-2 ring-teal-500 dark:ring-white" : "",
                    STATE_BADGE[p.state] ?? "bg-slate-100 text-slate-700 border-slate-200 dark:bg-[#1E2024] dark:text-[#D1D5DB] dark:border-[#383C44]",
                  )}
                >
                  <span className="font-medium">{p.title}</span>
                  <span className="text-[10px] uppercase opacity-75">{p.state.replace("_", " ")}</span>
                </button>
              );
            })}
          </div>

          {selectedPart && (
            <div className="flex flex-wrap items-center gap-1.5">
              {selectedPart.stale_reason && (
                <span className="mr-1 rounded bg-orange-50 px-2 py-0.5 text-[10px] text-orange-800 ring-1 ring-orange-200 dark:bg-[#362315] dark:text-[#FDBA74]">
                  {selectedPart.stale_reason}
                </span>
              )}
              <button
                type="button"
                disabled={busyKey !== null}
                onClick={async () => {
                  setErrorMsg(null);
                  try {
                    const prev = await previewPipelinePart(projectId, selectedPart.zone_id, selectedPart.part_id);
                    setPipelineGhostBoxes(prev.ghost_preview ?? []);
                  } catch (err) {
                    setErrorMsg(err instanceof Error ? err.message : "Preview failed.");
                  }
                }}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700 hover:bg-slate-50 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
              >
                <Eye className="size-3" /> Preview
              </button>
              <button
                type="button"
                disabled={busyKey !== null || !canEditStudio(selectedPart.owner_studio) || selectedPart.state === "locked" || selectedPart.state === "approved"}
                onClick={() => void runAction("plan", () => planPipelinePart(projectId, selectedPart.zone_id, selectedPart.part_id, headEtag))}
                className="rounded border border-sky-200 bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-800 hover:bg-sky-100 disabled:opacity-40 dark:border-[#7DD3FC]/40 dark:bg-[#1A2F3D] dark:text-[#7DD3FC] dark:hover:bg-[#27465B]"
              >
                Plan
              </button>
              <button
                type="button"
                disabled={busyKey !== null || !canEditStudio(selectedPart.owner_studio) || !["pending", "planned", "stale", "failed", "awaiting_review"].includes(selectedPart.state)}
                onClick={() => void runAction("exec", () => executePipelinePart(projectId, selectedPart.zone_id, selectedPart.part_id, headEtag, autoRunStage))}
                className="inline-flex items-center gap-1 rounded bg-teal-700 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-teal-800 disabled:opacity-40 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                <Play className="size-3" /> Execute
              </button>
              <button
                type="button"
                disabled={busyKey !== null || !canReviewStudio(selectedPart.owner_studio) || selectedPart.state !== "awaiting_review"}
                onClick={() => void runAction("approve", () => approvePipelinePart(projectId, selectedPart.zone_id, selectedPart.part_id, headEtag))}
                className="inline-flex items-center gap-1 rounded bg-emerald-700 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-emerald-800 disabled:opacity-40"
              >
                <CheckCircle2 className="size-3" /> Approve
              </button>
              <button
                ref={rejectTriggerRef}
                type="button"
                disabled={busyKey !== null || !canReviewStudio(selectedPart.owner_studio) || selectedPart.state !== "awaiting_review"}
                onClick={() => {
                  setRejectNote(selectedPart.review_note || "");
                  setRejectModalOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded border border-destructive/40 bg-destructive-muted px-2 py-0.5 text-[11px] font-medium text-destructive-text hover:opacity-90 disabled:opacity-40"
              >
                <XCircle className="size-3" /> Reject
              </button>
              {selectedPart.state === "approved" && (
                <button
                  type="button"
                  disabled={busyKey !== null || !canEditStudio(selectedPart.owner_studio)}
                  onClick={() => void runAction("revise", () => revisePipelinePart(projectId, selectedPart.zone_id, selectedPart.part_id, "Reopened for revision", headEtag))}
                  className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 hover:bg-amber-100 disabled:opacity-40 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FCD581] dark:hover:bg-[#4A381B]"
                >
                  Revise
                </button>
              )}
              <button
                type="button"
                disabled={busyKey !== null || !canEditStudio(selectedPart.owner_studio) || !selectedPart.current_revision_id}
                onClick={() => {
                  if (selectedPart.current_revision_id) {
                    void runAction("undo", () => undoPipelinePart(projectId, selectedPart.current_revision_id!, headEtag));
                  }
                }}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
              >
                <RotateCcw className="size-3" /> Undo
              </button>
            </div>
          )}
        </div>
      ) : activeStageId === "civil_site" ? (
        <div
          data-testid="pipeline-civil-empty-panel"
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#25272B]"
        >
          <span className="text-[11px] text-slate-600 dark:text-[#B8C0CC]">
            No civil site zone in this concept yet. Add a grading, access road &amp; bridge/drainage zone to unlock Stage 4 Civil.
          </span>
          <button
            type="button"
            data-testid="add-civil-site-zone-btn"
            disabled={busyKey !== null || (actorRole !== "owner" && actorRole !== "editor")}
            onClick={() => {
              const maxRight = zones.reduce(
                (acc, z) => Math.max(acc, (z.origin_m?.[0] ?? 0) + (z.width_m ?? 0)),
                0,
              );
              let idx = 1;
              let newId = "z_civil_site";
              while (zones.some((z) => z.zone_id === newId)) {
                idx += 1;
                newId = `z_civil_site_${idx}`;
              }
              void runAction("add-civil-zone", async () => {
                await addPipelineZone(
                  projectId,
                  {
                    zone_id: newId,
                    title: idx === 1 ? "Civil Site & Access Road" : `Civil Site Zone ${idx}`,
                    typology: "road",
                    origin_m: [Math.round((maxRight + 6) * 10) / 10, 0, 0],
                    width_m: 12,
                    depth_m: 45,
                    height_m: 4,
                    floors: 1,
                    datum_elevation_m: pipelineState.concept.datum_elevation_m ?? 0,
                    primary_studio: "civil",
                    brief_text: "Site grading, access road corridor, and approach bridge/drainage.",
                  },
                  headEtag,
                );
                setActiveZoneId(newId);
              });
            }}
            className="inline-flex items-center gap-1 rounded bg-emerald-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            {busyKey === "add-civil-zone" ? "Adding…" : "+ Add Civil Site Zone"}
          </button>
        </div>
      ) : activeStageId === "final_release" ? (
        <div
          data-testid="pipeline-final-release-panel"
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#25272B]"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-800 dark:text-[#F1F2F4]">Final Release</span>
            {pipelineState.final_release_approved ? (
              pipelineState.final_release_complete ? (
                <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800 dark:bg-[#1E3829] dark:text-[#86EFAC]">
                  <CheckCircle2 className="size-3" /> Release Complete (Exports Verified)
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-[#3F3017] dark:text-[#FCD581]">
                  <AlertTriangle className="size-3" /> Pending Verified Exports
                  {pipelineState.missing_required_exports?.length
                    ? ` (${pipelineState.missing_required_exports.join(", ")})`
                    : ""}
                </span>
              )
            ) : (
              <span className="text-[11px] text-slate-500 dark:text-[#B8C0CC]">Approve all applicable parts, then finalize release.</span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {!pipelineState.final_release_approved && (
              <button
                type="button"
                disabled={busyKey !== null || (actorRole !== "owner" && actorRole !== "reviewer")}
                onClick={() => void runAction("final-release", () => finalizePipelineRelease(projectId, "", headEtag))}
                className="inline-flex items-center gap-1 rounded bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800 disabled:opacity-40 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                <ShieldCheck className="size-3.5" /> Finalize Release
              </button>
            )}
            {(pipelineState.final_release_artifacts ?? []).map((art) => (
              <button
                key={art.format}
                type="button"
                disabled={busyKey !== null}
                onClick={() => {
                  const ext = art.format === "dstv" ? "nc1" : art.format === "landxml" ? "xml" : art.format;
                  void runAction(`dl-${art.format}`, () =>
                    downloadReleaseArtifact(art.url, `project_${projectId}_r${art.revision_id}.${ext}`),
                  );
                }}
                className={cn(
                  "inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium disabled:opacity-40",
                  art.status === "available"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 dark:border-[#4ADE80]/40 dark:bg-[#182C21] dark:text-[#86EFAC] dark:hover:bg-[#244432]"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]",
                )}
              >
                <Download className="size-3" />
                {art.label}
                <span className="text-[9px] uppercase opacity-75">
                  {art.status === "available" ? "verified" : "generate"}
                </span>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {rejectModalOpen && selectedPart && (
        <div
          ref={rejectDialogRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby="pipeline-reject-modal-title"
          className="fixed inset-0 z-[200] flex items-center justify-center bg-black/50 p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setRejectModalOpen(false);
          }}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const note = rejectNote.trim();
              setRejectModalOpen(false);
              void runAction("reject", () =>
                rejectPipelinePart(
                  projectId,
                  selectedPart.zone_id,
                  selectedPart.part_id,
                  note,
                  headEtag,
                ),
              );
            }}
            className="w-full max-w-md space-y-3 rounded-xl border border-border bg-card p-4 text-foreground shadow-xl"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 id="pipeline-reject-modal-title" className="text-sm font-semibold">
                Reject {selectedPart.title}
              </h3>
              <button
                type="button"
                aria-label="Close rejection dialog"
                onClick={() => setRejectModalOpen(false)}
                className="cursor-pointer rounded-md p-1 text-muted-foreground hover:bg-surface-hover"
              >
                <X className="size-4" />
              </button>
            </div>
            <textarea
              autoFocus
              rows={3}
              value={rejectNote}
              onChange={(e) => setRejectNote(e.target.value)}
              placeholder="Explain what needs to be revised before approval..."
              aria-label="Rejection note"
              className="w-full rounded-lg border border-border bg-background-secondary p-2 text-xs text-foreground"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRejectModalOpen(false)}
                className="cursor-pointer rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-surface-hover"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyKey === "reject"}
                className="cursor-pointer rounded-lg bg-destructive px-3 py-1.5 text-xs font-semibold text-on-destructive hover:opacity-90 disabled:opacity-50"
              >
                Submit Rejection
              </button>
            </div>
          </form>
        </div>
      )}

      {errorMsg && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] text-rose-800 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]">
          {errorMsg}
        </div>
      )}
    </div>
  );
}
