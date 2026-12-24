/**
 * Authoritative 2D CAD Collaboration & Two-Tier CAS API Client
 * (/api/v2/projects/{projectId}/cad2d/*)
 *
 * - Enforces mandatory `If-Match` on all document-mutating endpoints
 * - Surfaces structured `428` (missing If-Match), `412` (stale ETag rebase),
 *   `409` (lock conflict), `422` (2D geometry / BIM QA validation), and
 *   `503` (honest unavailable BYO engine + available_engines)
 * - Subscribes to SSE `cad2d.delta_applied` events via `subscribeProjectEvents`
 * - Integrates with Electron Desktop `window.struvoDesktop?.cad2d` when present
 */

import { apiUrl, authenticatedFetch } from "@/lib/api";
import type {
  CadCommandOp,
  CadDocumentV1,
  CadSheetSpec,
  CadXrefSpec,
  Point2D,
} from "@/lib/arch-cad-kernel";
import type {
  AmbientBackgroundCheckResult,
  RepairPreview,
} from "@/lib/generated/cad2d-commands";
import { downloadFilename } from "@/lib/download";
import {
  newCommandId,
  type ProjectEventMessage,
} from "@/lib/project-events";
import { projectSseManager } from "@/lib/projectSseManager";
import type { StudioId } from "@/lib/site-assistant";

export type { AmbientBackgroundCheckResult, RepairPreview };

export interface AmbientRepairDismissResponse {
  project_id?: number;
  studio_id?: string;
  dismissed: boolean;
  finding_id: string;
  code?: string | null;
  affected_entity_ids?: string[];
  cad_etag?: string | null;
  journal_seq?: number | null;
  background_check?: AmbientBackgroundCheckResult | null;
  document?: CadDocumentV1 | null;
}

export interface Federated2DUnderlayPrimitive {
  id: string;
  element_uid?: string;
  owner_studio: StudioId;
  name?: string;
  kind: "line" | "polyline" | "rect" | "circle" | "arc" | "wall";
  layer?: string;
  color_hex?: string;
  start?: Point2D;
  end?: Point2D;
  center?: Point2D;
  radius_m?: number;
  start_deg?: number;
  end_deg?: number;
  vertices?: Array<{ x: number; y: number; bulge?: number }>;
  closed?: boolean;
  thickness_m?: number;
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  editable: false;
}

export interface Federated2DUnderlayResponse {
  project_id: number;
  studio_id: StudioId;
  federated_revision_id?: number | null;
  items: Federated2DUnderlayPrimitive[];
}

export interface CadLockRecord {
  id?: number;
  project_id?: number;
  target_kind: "entity" | "layer" | "sheet";
  target_id: string;
  holder_user_id: number;
  holder_name?: string | null;
  studio_id?: string | null;
  expires_at: string;
}

export interface Cad2DDocumentResponse {
  project_id: number;
  scenario_id: number | null;
  revision_id: number | null;
  journal_seq: number;
  blob_sha256: string;
  cad_etag: string;
  head_etag: string;
  drift_detected: boolean;
  locks: CadLockRecord[];
  document: CadDocumentV1;
}

export interface Cad2DCommandsResponse {
  project_id: number;
  journal_seq: number;
  cad_etag: string;
  blob_sha256: string;
  applied_count: number;
  created_ids: string[];
  modified_ids: string[];
  deleted_ids: string[];
  associative_updated_ids: string[];
  idempotent_replay?: boolean;
  document: CadDocumentV1;
}

export interface Cad2DCheckpointResponse {
  project_id: number;
  scenario_id: number;
  revision_id: number;
  revision_number: number;
  head_etag: string;
  cad_etag: string;
  journal_seq: number;
  blob_sha256: string;
  bim_qa_mode: string;
  verification: { passed: boolean; errors: string[]; warnings?: string[] };
  drift_detected: boolean;
}

export interface Cad2DHistoryResponse {
  project_id: number;
  journal_seq: number;
  cad_etag: string;
  blob_sha256: string;
  undone_seq?: number;
  redone_seq?: number;
  document: CadDocumentV1;
}

export interface Cad2DEngineInfo {
  engine_id: string;
  label: string;
  license: string;
  available: boolean;
  builtin: boolean;
  supported_formats: string[];
  binary_path: string | null;
  qcad_pro_licensed?: boolean;
  reason?: string | null;
  version?: string | null;
}

export interface Cad2DBimSyncPreviewResponse {
  project_id: number;
  cad_etag: string;
  journal_seq: number;
  verification_2d: { passed: boolean; errors: string[]; warnings?: string[] };
  wall_count: number;
  curved_wall_count: number;
  curved_tessellated_segments: number;
  max_sagitta_m?: number;
  max_pairwise_aabb_iou?: number;
  opening_count: number;
  room_count: number;
  approved_part_warnings: string[];
  approved_part_conflicts?: Array<Record<string, unknown>>;
  bim_qa_preview: {
    passed?: boolean;
    summary?: string;
    counts?: Record<string, number>;
    violations?: Array<Record<string, unknown>>;
  } | null;
  independent_verification?: {
    passed?: boolean;
    verifier_id?: string;
    blockers?: string[];
  };
  physics_report_summary?: {
    passed?: boolean;
    check_count?: number;
    studio_id?: string;
  };
}

export interface Cad2DBimSyncCommitResponse {
  status?: string;
  project_id: number;
  project_type?: string;
  scenario_id: number;
  revision_id: number;
  revision_number: number;
  etag?: string;
  head_etag?: string;
  cad_etag: string;
  component_count?: number;
  bim_qa?: Record<string, unknown> | null;
  finalization?: Record<string, unknown>;
}

export interface Cad2DWasmDiffResponse {
  project_id: number;
  journal_seq: number;
  cad_etag: string;
  blob_sha256: string;
  op_count: number;
  ops: CadCommandOp[];
  applied: boolean;
  document: CadDocumentV1;
}

export interface Cad2DExportArtifact {
  blob: Blob;
  filename: string;
  mediaType: string;
  engineId: string;
  licenseName: string;
  fileSha256: string;
  exportId?: string;
}

export interface VisualConflictEntityValue {
  start?: Point2D;
  end?: Point2D;
  center?: Point2D;
  radius_m?: number;
  label?: string;
  thickness_m?: number;
  vertices?: Array<{ x: number; y: number; bulge?: number }>;
  [key: string]: unknown;
}

export interface VisualConflictDetail {
  entity_id: string;
  element_kind: string;
  conflict_subtype: "competing_geometry_edit" | "deletion_vs_edit" | "uncertain_identity" | string;
  current_value?: VisualConflictEntityValue | null;
  incoming_value?: VisualConflictEntityValue | null;
  base_value?: VisualConflictEntityValue | null;
  bbox_world?: [number, number, number, number] | null;
}

export interface Staged2DDiffMetadata {
  proposalId?: string;
  label?: string;
  changed_count?: number;
  added: number;
  modified: number;
  removed: number;
  added_ids?: string[];
  modified_ids?: string[];
  removed_ids?: string[];
  ops?: Array<Record<string, unknown>>;
  auto_merged_ops?: Array<Record<string, unknown>>;
  preserved_omitted_ids?: string[];
  uncertain_dual_kept_ids?: string[];
  reference_only_ids?: string[];
  conflict_details_by_id?: Record<string, VisualConflictDetail>;
  recalculation_summary?: Record<string, unknown>;
}

export interface DesktopCad2DBridge {
  pickLocalTool?: () => Promise<{
    ok: boolean;
    canceled?: boolean;
    toolId?: string;
    fileName?: string;
    error?: string;
    reason?: string;
  }>;
  listLocalTools?: () => Promise<{
    ok: boolean;
    tools?: Array<{ toolId: string; fileName: string; isDefault?: boolean }>;
    error?: string;
  }>;
  listVerifiedExports?: () => Promise<{
    ok: boolean;
    exports?: Array<{
      exportId: string;
      fileName: string;
      extension?: string;
      sha256: string;
      format?: string;
      createdAt?: number;
    }>;
    error?: string;
  }>;
  openExportedFile?: (opts: { exportId: string; toolId: string }) => Promise<{
    ok: boolean;
    exportId?: string;
    toolId?: string;
    error?: string;
    reason?: string;
  }>;
}

declare global {
  interface Window {
    struvoDesktop?: {
      cad2d?: DesktopCad2DBridge;
    };
  }
}

export function getDesktopCad2DBridge(): DesktopCad2DBridge | null {
  if (typeof window === "undefined") return null;
  return window.struvoDesktop?.cad2d ?? null;
}

export class Cad2DApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: Record<string, unknown>;
  readonly currentEtag?: string;
  readonly availableEngines?: Cad2DEngineInfo[];

  constructor(
    status: number,
    code: string,
    message: string,
    detail: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "Cad2DApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    if (typeof detail.current_etag === "string") {
      this.currentEtag = detail.current_etag;
    }
    if (Array.isArray(detail.available_engines)) {
      this.availableEngines = detail.available_engines as Cad2DEngineInfo[];
    }
  }

  get isStaleEtag(): boolean {
    return this.status === 412;
  }

  get isPreconditionRequired(): boolean {
    return this.status === 428;
  }

  get isLockConflict(): boolean {
    return this.status === 409;
  }

  get isValidationError(): boolean {
    return this.status === 422;
  }

  get isEngineUnavailable(): boolean {
    return this.status === 503;
  }
}

function cad2dPath(projectId: number, suffix: string, studioId?: StudioId): string {
  if (studioId) {
    return apiUrl(`/api/v2/projects/${projectId}/studios/${encodeURIComponent(studioId)}/cad2d${suffix}`);
  }
  return apiUrl(`/api/v2/projects/${projectId}/cad2d${suffix}`);
}

export function publishBatchUrl(
  projectId: number,
  studioId?: StudioId,
  options?: { ctb?: string; format?: "zip" | "pdf"; draftPreview?: boolean },
): string {
  const params = new URLSearchParams();
  if (options?.ctb) params.set("ctb", options.ctb);
  if (options?.format) params.set("format", options.format);
  if (options?.draftPreview !== undefined) params.set("draft_preview", String(options.draftPreview));
  const qs = params.toString();
  return cad2dPath(projectId, `/exports/publish-batch${qs ? `?${qs}` : ""}`, studioId);
}

function assertIfMatch(ifMatch: string | null | undefined): string {
  const trimmed = (ifMatch ?? "").trim();
  if (!trimmed) {
    throw new Cad2DApiError(
      428,
      "PRECONDITION_REQUIRED",
      "If-Match header is required on mutating CAD 2D requests. Reload document first.",
      {},
    );
  }
  return trimmed;
}

async function parseCad2DResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let body: Record<string, unknown> = {};
    try {
      body = (await res.json()) as Record<string, unknown>;
    } catch {
      body = {};
    }
    const rawDetail = body.detail;
    const detail: Record<string, unknown> =
      rawDetail && typeof rawDetail === "object"
        ? (rawDetail as Record<string, unknown>)
        : {};
    const code =
      typeof detail.code === "string"
        ? detail.code
        : res.status === 412
          ? "PRECONDITION_FAILED"
          : res.status === 428
            ? "PRECONDITION_REQUIRED"
            : res.status === 409
              ? "LOCK_CONFLICT"
              : res.status === 503
                ? "CAD_ENGINE_UNAVAILABLE"
                : "CAD2D_API_ERROR";
    const message =
      typeof detail.message === "string"
        ? detail.message
        : typeof rawDetail === "string"
          ? rawDetail
          : typeof body.message === "string"
            ? body.message
            : `CAD 2D request failed (${res.status})`;
    throw new Cad2DApiError(res.status, code, message, detail);
  }
  return (await res.json()) as T;
}

export const cad2dApi = {
  async getDocument(projectId: number, studioId?: StudioId): Promise<Cad2DDocumentResponse> {
    const res = await authenticatedFetch(cad2dPath(projectId, "/document", studioId), {
      method: "GET",
    });
    return parseCad2DResponse<Cad2DDocumentResponse>(res);
  },

  async fetchFederated2DUnderlay(
    projectId: number,
    studioId?: StudioId,
  ): Promise<Federated2DUnderlayResponse> {
    const res = await authenticatedFetch(
      cad2dPath(projectId, "/underlay/federated", studioId),
      { method: "GET" },
    );
    return parseCad2DResponse<Federated2DUnderlayResponse>(res);
  },

  async getFederatedUnderlay(
    projectId: number,
    studioId?: StudioId,
  ): Promise<Federated2DUnderlayResponse> {
    return cad2dApi.fetchFederated2DUnderlay(projectId, studioId);
  },

  async applyCommands(
    projectId: number,
    payload: {
      commands: Array<CadCommandOp | Record<string, unknown>>;
      command_id?: string;
      recompute_associativity?: boolean;
      refresh_topology?: boolean;
    },
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<Cad2DCommandsResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = payload.command_id ?? newCommandId("cad2d");
    const res = await authenticatedFetch(cad2dPath(projectId, "/commands", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({
        commands: payload.commands,
        command_id: cmdId,
        recompute_associativity: payload.recompute_associativity ?? true,
        refresh_topology: payload.refresh_topology ?? false,
      }),
    });
    return parseCad2DResponse<Cad2DCommandsResponse>(res);
  },

  async checkpoint(
    projectId: number,
    ifMatch: string,
    prompt?: string,
    commandId?: string,
    studioId?: StudioId,
  ): Promise<Cad2DCheckpointResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = commandId ?? newCommandId("cadchk");
    const res = await authenticatedFetch(cad2dPath(projectId, "/checkpoint", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({ prompt: prompt ?? null, command_id: cmdId }),
    });
    return parseCad2DResponse<Cad2DCheckpointResponse>(res);
  },

  async undo(
    projectId: number,
    ifMatch: string,
    commandId?: string,
    studioId?: StudioId,
  ): Promise<Cad2DHistoryResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = commandId ?? newCommandId("cadundo");
    const res = await authenticatedFetch(cad2dPath(projectId, "/undo", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({ command_id: cmdId }),
    });
    return parseCad2DResponse<Cad2DHistoryResponse>(res);
  },

  async redo(
    projectId: number,
    ifMatch: string,
    commandId?: string,
    studioId?: StudioId,
  ): Promise<Cad2DHistoryResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = commandId ?? newCommandId("cadredo");
    const res = await authenticatedFetch(cad2dPath(projectId, "/redo", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({ command_id: cmdId }),
    });
    return parseCad2DResponse<Cad2DHistoryResponse>(res);
  },

  async reconcileHead(
    projectId: number,
    mode: "restore_2d_to_revision" | "advance_revision_to_2d",
    ifMatch: string,
    commandId?: string,
    studioId?: StudioId,
  ): Promise<Cad2DDocumentResponse & { mode: string }> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = commandId ?? newCommandId("cadrec");
    const res = await authenticatedFetch(cad2dPath(projectId, "/reconcile-head", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({ mode, command_id: cmdId }),
    });
    return parseCad2DResponse<Cad2DDocumentResponse & { mode: string }>(res);
  },

  async acquireLock(
    projectId: number,
    req: {
      target_kind: "entity" | "layer" | "sheet";
      target_id: string;
      ttl_seconds?: number;
      studio_id?: string;
    },
    studioId?: StudioId,
  ): Promise<{ acquired: boolean; lock: CadLockRecord }> {
    const res = await authenticatedFetch(cad2dPath(projectId, "/locks/acquire", studioId), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...req,
        ...(studioId && !req.studio_id ? { studio_id: studioId } : {}),
      }),
    });
    return parseCad2DResponse<{ acquired: boolean; lock: CadLockRecord }>(res);
  },

  async releaseLock(
    projectId: number,
    req: { target_kind: "entity" | "layer" | "sheet"; target_id: string; force?: boolean; studio_id?: string },
    studioId?: StudioId,
  ): Promise<{ released: boolean }> {
    const res = await authenticatedFetch(cad2dPath(projectId, "/locks/release", studioId), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...req,
        ...(studioId && !req.studio_id ? { studio_id: studioId } : {}),
      }),
    });
    return parseCad2DResponse<{ released: boolean }>(res);
  },

  async upsertSheet(
    projectId: number,
    sheetId: string,
    payload: Partial<CadSheetSpec> & { activate?: boolean },
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<{ project_id: number; journal_seq: number; cad_etag: string; sheet: CadSheetSpec; document: CadDocumentV1 }> {
    const etag = assertIfMatch(ifMatch);
    const res = await authenticatedFetch(cad2dPath(projectId, `/sheets/${encodeURIComponent(sheetId)}`, studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
      },
      body: JSON.stringify(payload),
    });
    return parseCad2DResponse(res);
  },

  async deleteSheet(
    projectId: number,
    sheetId: string,
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<{ project_id: number; journal_seq: number; cad_etag: string; deleted_sheet_id: string; document: CadDocumentV1 }> {
    const etag = assertIfMatch(ifMatch);
    const res = await authenticatedFetch(cad2dPath(projectId, `/sheets/${encodeURIComponent(sheetId)}`, studioId), {
      method: "DELETE",
      headers: { "If-Match": etag },
    });
    return parseCad2DResponse(res);
  },

  async attachXref(
    projectId: number,
    payload: {
      xref_id?: string;
      mode?: "overlay" | "attach";
      source_kind?: string;
      source_ref_id?: string;
      pinned_sha256?: string;
      offset_xy?: Point2D;
      rotation_deg?: number;
      scale?: number;
      layer_overrides?: Record<string, unknown>;
    },
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<{ project_id: number; journal_seq: number; cad_etag: string; xref: CadXrefSpec; document: CadDocumentV1 }> {
    const etag = assertIfMatch(ifMatch);
    const res = await authenticatedFetch(cad2dPath(projectId, "/xrefs/attach", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
      },
      body: JSON.stringify(payload),
    });
    return parseCad2DResponse(res);
  },

  async bindXref(
    projectId: number,
    xrefId: string,
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<{ project_id: number; journal_seq: number; cad_etag: string; xref_id: string; document: CadDocumentV1 }> {
    const etag = assertIfMatch(ifMatch);
    const res = await authenticatedFetch(cad2dPath(projectId, `/xrefs/${encodeURIComponent(xrefId)}/bind`, studioId), {
      method: "POST",
      headers: { "If-Match": etag },
    });
    return parseCad2DResponse(res);
  },

  async calibrateUnderlay(
    projectId: number,
    payload: { underlay_id?: string | null; pts_src: [Point2D, Point2D]; pts_dst: [Point2D, Point2D] },
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<{
    project_id: number;
    journal_seq: number;
    cad_etag: string;
    transform: { origin_xy: Point2D; scale: number; rotation_deg: number };
    document: CadDocumentV1;
  }> {
    const etag = assertIfMatch(ifMatch);
    const res = await authenticatedFetch(cad2dPath(projectId, "/underlays/calibrate", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
      },
      body: JSON.stringify(payload),
    });
    return parseCad2DResponse(res);
  },

  async wasmBridgeDiff(
    projectId: number,
    payload: { dxf_text: string; apply?: boolean; command_id?: string },
    ifMatch: string,
    studioId?: StudioId,
  ): Promise<Cad2DWasmDiffResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = payload.command_id ?? newCommandId("wasm");
    const res = await authenticatedFetch(cad2dPath(projectId, "/wasm-bridge/diff", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({
        dxf_text: payload.dxf_text,
        apply: payload.apply ?? true,
        command_id: cmdId,
      }),
    });
    return parseCad2DResponse<Cad2DWasmDiffResponse>(res);
  },

  async previewBimSync(projectId: number, studioId?: StudioId): Promise<Cad2DBimSyncPreviewResponse> {
    const res = await authenticatedFetch(cad2dPath(projectId, "/bim-sync/preview", studioId), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    return parseCad2DResponse<Cad2DBimSyncPreviewResponse>(res);
  },

  async commitBimSync(
    projectId: number,
    ifMatch: string,
    commandId?: string,
    studioId?: StudioId,
  ): Promise<Cad2DBimSyncCommitResponse> {
    const etag = assertIfMatch(ifMatch);
    const cmdId = commandId ?? newCommandId("bimsync");
    const res = await authenticatedFetch(cad2dPath(projectId, "/bim-sync/commit", studioId), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
        "Idempotency-Key": cmdId,
      },
      body: JSON.stringify({ command_id: cmdId }),
    });
    return parseCad2DResponse<Cad2DBimSyncCommitResponse>(res);
  },

  async listEngines(projectId: number, studioId?: StudioId): Promise<{ project_id: number; engines: Cad2DEngineInfo[] }> {
    const res = await authenticatedFetch(cad2dPath(projectId, "/engines", studioId), {
      method: "GET",
    });
    return parseCad2DResponse<{ project_id: number; engines: Cad2DEngineInfo[] }>(res);
  },

  async exportSheet(
    projectId: number,
    ext: "dxf" | "pdf" | "svg" | "png" | "dwg" | "fcstd" | "zip",
    options?: { sheetId?: string; ctb?: string; publish?: boolean; studioId?: StudioId },
  ): Promise<Cad2DExportArtifact> {
    const params = new URLSearchParams();
    if (options?.sheetId) params.set("sheet_id", options.sheetId);
    if (options?.ctb) params.set("ctb", options.ctb);
    if (options?.publish) params.set("publish", "true");
    const qs = params.toString();
    const res = await authenticatedFetch(
      cad2dPath(projectId, `/exports/sheet.${ext}${qs ? `?${qs}` : ""}`, options?.studioId),
      { method: "GET" },
    );
    if (!res.ok) {
      await parseCad2DResponse<never>(res);
    }
    const blob = await res.blob();
    const filename = downloadFilename(
      res.headers.get("Content-Disposition"),
      `sheet-${options?.sheetId ?? "plan"}.${ext}`,
    );
    const exportId = res.headers.get("X-Struvo-Cad2D-Export-Id")?.trim() || undefined;
    return {
      blob,
      filename,
      mediaType: res.headers.get("Content-Type") ?? "application/octet-stream",
      engineId: res.headers.get("X-Struvo-Cad2D-Engine") ?? "ezdxf",
      licenseName: res.headers.get("X-Struvo-Cad2D-License") ?? "MIT",
      fileSha256: res.headers.get("X-Struvo-File-SHA256") ?? "",
      exportId,
    };
  },

  async publishBatch(
    projectId: number,
    studioId?: StudioId,
    options?: { ctb?: string; format?: "zip" | "pdf"; draftPreview?: boolean },
  ): Promise<Cad2DExportArtifact> {
    const url = publishBatchUrl(projectId, studioId, options);
    const res = await authenticatedFetch(url, { method: "GET" });
    if (!res.ok) {
      await parseCad2DResponse<never>(res);
    }
    const fmt = options?.format ?? "zip";
    const blob = await res.blob();
    const filename = downloadFilename(
      res.headers.get("Content-Disposition"),
      `${studioId ?? "architecture"}-sheets.${fmt}`,
    );
    const exportId = res.headers.get("X-Struvo-Cad2D-Export-Id")?.trim() || undefined;
    return {
      blob,
      filename,
      mediaType: res.headers.get("Content-Type") ?? "application/octet-stream",
      engineId: res.headers.get("X-Struvo-Cad2D-Engine") ?? "ezdxf",
      licenseName: res.headers.get("X-Struvo-Cad2D-License") ?? "MIT",
      fileSha256: res.headers.get("X-Struvo-File-SHA256") ?? "",
      exportId,
    };
  },

  async importFile(
    projectId: number,
    file: File,
    ifMatch: string,
    options?: { mode?: "merge" | "replace"; tracePdfVectors?: boolean; studioId?: StudioId },
  ): Promise<Cad2DDocumentResponse & { extracted?: Record<string, unknown> }> {
    const etag = assertIfMatch(ifMatch);
    const form = new FormData();
    form.append("file", file);
    form.append("mode", options?.mode ?? "merge");
    form.append("trace_pdf_vectors", String(options?.tracePdfVectors ?? true));
    const res = await authenticatedFetch(cad2dPath(projectId, "/import", options?.studioId), {
      method: "POST",
      headers: { "If-Match": etag },
      body: form,
    });
    return parseCad2DResponse(res);
  },

  async backgroundCheck(
    projectId: number,
    options?: {
      studioId?: StudioId;
      enabled?: boolean;
      maxSegments?: number;
      timeBudgetMs?: number;
      maxEgressTravelM?: number;
      dismissedFindingIds?: string[];
      includeDocSnapshots?: boolean;
    },
  ): Promise<AmbientBackgroundCheckResult> {
    const res = await authenticatedFetch(
      cad2dPath(projectId, "/background-check", options?.studioId),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(options?.enabled !== undefined ? { enabled: options.enabled } : {}),
          ...(options?.maxSegments !== undefined ? { max_segments: options.maxSegments } : {}),
          ...(options?.timeBudgetMs !== undefined ? { time_budget_ms: options.timeBudgetMs } : {}),
          ...(options?.maxEgressTravelM !== undefined
            ? { max_egress_travel_m: options.maxEgressTravelM }
            : {}),
          ...(options?.dismissedFindingIds !== undefined
            ? { dismissed_finding_ids: options.dismissedFindingIds }
            : {}),
          ...(options?.includeDocSnapshots !== undefined
            ? { include_doc_snapshots: options.includeDocSnapshots }
            : {}),
        }),
      },
    );
    return parseCad2DResponse<AmbientBackgroundCheckResult>(res);
  },

  async dismissAmbientRepair(
    projectId: number,
    payload: {
      finding_id: string;
      code?: string;
      affected_entity_ids?: string[];
      command_id?: string;
    },
    ifMatch?: string | null,
    studioId?: StudioId,
  ): Promise<AmbientRepairDismissResponse> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    const trimmedEtag = (ifMatch ?? "").trim();
    if (trimmedEtag) {
      headers["If-Match"] = trimmedEtag;
    }
    const cmdId = payload.command_id ?? newCommandId("ambdim");
    headers["Idempotency-Key"] = cmdId;
    const res = await authenticatedFetch(
      cad2dPath(projectId, "/ambient-repairs/dismiss", studioId),
      {
        method: "POST",
        headers,
        body: JSON.stringify({
          finding_id: payload.finding_id,
          ...(payload.code ? { code: payload.code } : {}),
          ...(payload.affected_entity_ids
            ? { affected_entity_ids: payload.affected_entity_ids }
            : {}),
          command_id: cmdId,
        }),
      },
    );
    return parseCad2DResponse<AmbientRepairDismissResponse>(res);
  },
};

export function subscribeCad2DEvents(
  projectId: number,
  handlers: {
    studioId?: StudioId;
    initialSequence?: number;
    onDeltaApplied?: (event: ProjectEventMessage) => void;
    onCheckpointOrSync?: (event: ProjectEventMessage) => void;
    onGap?: () => void;
    onStatusChange?: (status: "connected" | "reconnecting" | "closed") => void;
  },
): () => void {
  return projectSseManager.acquire(projectId, {
    initialSequence: handlers.initialSequence,
    onEvent: (ev) => {
      if (handlers.studioId && ev.studio_id && ev.studio_id !== handlers.studioId) {
        return;
      }
      if (ev.event_type === "cad2d.delta_applied") {
        handlers.onDeltaApplied?.(ev);
      } else if (
        ev.event_type === "cad2d.checkpoint_committed" ||
        ev.event_type === "cad2d.bim_sync.committed" ||
        ev.event_type === "cad2d.bim_synced" ||
        ev.event_type === "studio.published" ||
        ev.event_type === "studio.draft_saved"
      ) {
        handlers.onCheckpointOrSync?.(ev);
      }
    },
    onGap: () => handlers.onGap?.(),
    onStatusChange: handlers.onStatusChange,
  });
}
