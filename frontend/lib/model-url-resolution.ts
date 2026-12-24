import type { GeneratedFileInfo, JobStatus, ScenarioSummary } from "@/lib/types";

export type ScopedGeneratedFileInfo = GeneratedFileInfo & {
  model_revision_id?: number | null;
};

export type ModelUrlSource =
  | "job_final"
  | "job_preview"
  | "scenario_detail_files"
  | "scenario_detail_model_url"
  | "scenario_summary"
  | "project_files"
  | null;

export interface ResolvedModelUrls {
  modelUrl: string | null;
  modelSource: ModelUrlSource;
  excavationUrl: string | null;
  excavationSource: ModelUrlSource;
  scenarioId?: number | null;
  revisionId?: number | null;
}

export interface ResolveModelUrlInput {
  activeJob?: JobStatus | null;
  /** True while a generation job is actively running (not completed/failed). */
  generating?: boolean;
  scenarioId?: number | null;
  revisionId?: number | null;
  /** Files from GET /exports/files for the project. */
  projectFiles?: ScopedGeneratedFileInfo[];
  /** Files from GET /scenarios/{id} detail `generated_files`. */
  scenarioDetailFiles?: ScopedGeneratedFileInfo[];
  /** Summary for the currently selected scenario. */
  activeSummary?: ScenarioSummary | null;
  /** Retained only for backwards type compatibility; never used for cross-scenario fallback. */
  scenarioSummaries?: ScenarioSummary[];
  /** Optional model_url from scenario detail payload (same as summary when present). */
  scenarioDetailModelUrl?: string | null;
}

export function isJobGenerating(job: JobStatus | null | undefined): boolean {
  if (!job) return false;
  if (job.status === "completed" || job.status === "failed" || job.status === "cancelled") return false;
  if (job.stage === "completed" || job.stage === "failed" || job.stage === "cancelled") return false;
  return true;
}

function jobMatchesScope(
  job: JobStatus | null | undefined,
  scenarioId: number | null,
  revisionId: number | null,
): boolean {
  if (!job) return false;
  const result = job.result;
  if (result && typeof result === "object") {
    const rec = result as Record<string, unknown>;
    if (scenarioId != null && typeof rec.scenario_id === "number" && rec.scenario_id !== scenarioId) {
      return false;
    }
    const resRev =
      typeof rec.model_revision_id === "number"
        ? rec.model_revision_id
        : typeof rec.revision_id === "number"
          ? rec.revision_id
          : null;
    if (revisionId != null && resRev != null && resRev !== revisionId) {
      return false;
    }
  }
  return true;
}

/** Final GLB from a completed generation job (`result.glb_url` or preview fallback). */
export function jobFinalGlbUrl(job: JobStatus | null | undefined): string | null {
  if (!job) return null;
  const completed = job.status === "completed" || job.stage === "completed";
  if (!completed) return null;

  const result = job.result;
  if (result && typeof result === "object") {
    const record = result as Record<string, unknown>;
    const fromResult =
      (typeof record.final_glb_url === "string" && record.final_glb_url) ||
      (typeof record.glb_url === "string" && record.glb_url) ||
      null;
    if (fromResult) return fromResult;
  }
  if (typeof job.final_glb_url === "string" && job.final_glb_url) {
    return job.final_glb_url;
  }
  return job.preview_glb_url ?? null;
}

export function jobExcavationGlbUrl(job: JobStatus | null | undefined): string | null {
  if (!job) return null;
  const completed = job.status === "completed" || job.stage === "completed";
  if (!completed) return null;
  const result = job.result;
  if (result && typeof result === "object") {
    const url = (result as Record<string, unknown>).excavation_glb_url;
    if (typeof url === "string" && url) return url;
  }
  return null;
}

function glbFromFiles(
  files: ScopedGeneratedFileInfo[] | undefined,
  scenarioId: number | null | undefined,
  revisionId: number | null | undefined,
  fileType: "glb" | "glb-excavation",
): string | null {
  if (!files?.length) return null;
  const typed = files.filter((f) => f.file_type === fileType);
  if (!typed.length) return null;
  const scenarioMatches =
    scenarioId != null ? typed.filter((f) => f.scenario_id === scenarioId) : typed;
  if (!scenarioMatches.length) return null;
  if (revisionId != null) {
    const exactRev = scenarioMatches.find((f) => f.model_revision_id === revisionId);
    if (exactRev) return exactRev.file_url ?? null;
    const unscopedRev = scenarioMatches.find((f) => f.model_revision_id == null);
    return unscopedRev?.file_url ?? null;
  }
  return scenarioMatches[0]?.file_url ?? null;
}

/**
 * Resolve the best model + excavation URLs strictly within the active scenario/revision scope.
 *
 * Priority (saved models beat stale running jobs; cross-scenario fallback is strictly forbidden):
 * 1. Completed job final GLB (matching scenario/revision scope)
 * 2. Selected scenario detail generated files
 * 3. Selected scenario detail / summary `model_url`
 * 4. Project files API for selected scenario & revision
 *
 * During active generation only: live preview URL overrides when `preview_ready`.
 */
export function resolveModelUrls(input: ResolveModelUrlInput): ResolvedModelUrls {
  const generating = input.generating ?? isJobGenerating(input.activeJob);
  const scenarioId = input.scenarioId ?? input.activeSummary?.scenario_id ?? null;
  const revisionId = input.revisionId ?? null;

  if (
    generating &&
    input.activeJob?.preview_ready &&
    input.activeJob.preview_glb_url &&
    jobMatchesScope(input.activeJob, scenarioId, revisionId)
  ) {
    return {
      modelUrl: input.activeJob.preview_glb_url,
      modelSource: "job_preview",
      excavationUrl: null,
      excavationSource: null,
      scenarioId,
      revisionId,
    };
  }

  const finalJobUrl = jobMatchesScope(input.activeJob, scenarioId, revisionId)
    ? jobFinalGlbUrl(input.activeJob)
    : null;
  if (finalJobUrl) {
    const excavJobUrl = jobExcavationGlbUrl(input.activeJob);
    return {
      modelUrl: finalJobUrl,
      modelSource: "job_final",
      excavationUrl: excavJobUrl,
      excavationSource: excavJobUrl ? "job_final" : null,
      scenarioId,
      revisionId,
    };
  }

  const detailFilesUrl = glbFromFiles(input.scenarioDetailFiles, scenarioId, revisionId, "glb");
  if (detailFilesUrl) {
    const detailExcav = glbFromFiles(input.scenarioDetailFiles, scenarioId, revisionId, "glb-excavation");
    return {
      modelUrl: detailFilesUrl,
      modelSource: "scenario_detail_files",
      excavationUrl: detailExcav,
      excavationSource: detailExcav ? "scenario_detail_files" : null,
      scenarioId,
      revisionId,
    };
  }

  const activeSummaryMatches =
    input.activeSummary != null &&
    (scenarioId == null || input.activeSummary.scenario_id === scenarioId);
  const detailModelUrl =
    input.scenarioDetailModelUrl ?? (activeSummaryMatches ? input.activeSummary?.model_url ?? null : null);
  if (detailModelUrl) {
    const excavUrl = glbFromFiles(input.projectFiles, scenarioId, revisionId, "glb-excavation");
    return {
      modelUrl: detailModelUrl,
      modelSource: input.scenarioDetailModelUrl ? "scenario_detail_model_url" : "scenario_summary",
      excavationUrl: excavUrl,
      excavationSource: excavUrl ? "project_files" : null,
      scenarioId,
      revisionId,
    };
  }

  if (scenarioId != null) {
    const projectFilesUrl = glbFromFiles(input.projectFiles, scenarioId, revisionId, "glb");
    if (projectFilesUrl) {
      const excavUrl = glbFromFiles(input.projectFiles, scenarioId, revisionId, "glb-excavation");
      return {
        modelUrl: projectFilesUrl,
        modelSource: "project_files",
        excavationUrl: excavUrl,
        excavationSource: excavUrl ? "project_files" : null,
        scenarioId,
        revisionId,
      };
    }
  }

  return {
    modelUrl: null,
    modelSource: null,
    excavationUrl: null,
    excavationSource: null,
    scenarioId,
    revisionId,
  };
}

/** @deprecated Use resolveModelUrls */
export function resolveModelUrl(input: ResolveModelUrlInput): string | null {
  return resolveModelUrls(input).modelUrl;
}

export function hasCompletedGlbModel(resolved: ResolvedModelUrls): boolean {
  if (!resolved.modelUrl) return false;
  return resolved.modelSource !== "job_preview";
}
