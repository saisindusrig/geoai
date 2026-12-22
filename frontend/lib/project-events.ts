/**
 * Collaborative Staged Project Pipeline API client & SSE event stream subscriber.
 *
 * Keeps shared server state synchronized across browsers using:
 *   - Strong ETag / If-Match optimistic concurrency
 *   - Scoped command_id idempotency keys
 *   - Ordered SSE replay (Last-Event-ID / ?after_seq=N) with dedupe & gap detection
 */

import { authenticatedFetch } from "@/lib/api";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

export type PipelineStudioId = "architecture" | "structural" | "mepf" | "civil";
export type PipelineStageId =
  | "concept"
  | "outer_structure"
  | "internal_structure"
  | "mepf"
  | "civil_site"
  | "final_release";

export type PipelinePartState =
  | "locked"
  | "pending"
  | "planned"
  | "running"
  | "awaiting_review"
  | "approved"
  | "blocked"
  | "failed"
  | "stale"
  | "inapplicable";

export interface GhostPreviewBox {
  label: string;
  center_m: [number, number, number];
  size_m: [number, number, number];
  color: string;
}

export interface PipelineZoneSpec {
  zone_id: string;
  title: string;
  typology: string;
  origin_m: [number, number, number];
  width_m: number;
  depth_m: number;
  height_m: number;
  floors: number;
  datum_elevation_m: number;
  primary_studio: PipelineStudioId;
  brief_text?: string;
}

export interface PipelinePartRecord {
  zone_id: string;
  part_id: string;
  title: string;
  stage_id: PipelineStageId;
  owner_studio: PipelineStudioId;
  state: PipelinePartState;
  prerequisites: string[];
  current_revision_id?: number | null;
  approved_revision_id?: number | null;
  component_ids: string[];
  block_reason?: string;
  unblock_actor?: string;
  stale_reason?: string;
  inapplicable_reason?: string;
  review_note?: string;
  metrics?: Record<string, unknown>;
}

export interface ProjectPipelineState {
  version: number;
  stage: PipelineStageId;
  navigation_mode: "zone_by_zone" | "stage_by_stage";
  auto_run_stage_parts: boolean;
  concept: {
    baseline_id: string;
    title: string;
    summary: string;
    status: "draft" | "approved";
    datum_elevation_m: number;
    soil_sbc_kpa: number;
    soil_source: "ASSUMED" | "SITE_DATA";
    jurisdiction: string;
    zones: PipelineZoneSpec[];
    assumed_inputs?: string[];
  };
  parts: Record<string, PipelinePartRecord>;
  final_release_approved: boolean;
  final_release_complete?: boolean;
  final_release_status?: "not_started" | "pending_exports" | "complete";
  final_release_revision_id?: number | null;
  missing_required_exports?: string[];
  final_release_artifacts?: Array<{
    format: "glb" | "ifc" | "dstv" | "landxml";
    label: string;
    url: string;
    revision_id: number;
    status: "not_yet_generated" | "available";
  }>;
}

export interface PipelineSnapshotResponse {
  project_id: number;
  collaborative_mode: boolean;
  canonical_scenario_id: number | null;
  head_revision_id: number | null;
  head_revision_number: number | null;
  etag: string;
  event_sequence: number;
  actor_role: "viewer" | "reviewer" | "editor" | "owner";
  actor_allowed_studios: PipelineStudioId[];
  pipeline: ProjectPipelineState | null;
  quantities: Record<string, number>;
}

export interface ProjectEventMessage {
  id: number;
  project_id: number;
  sequence: number;
  event_type: string;
  revision_id: number | null;
  etag: string;
  actor_id: number | null;
  zone_id?: string | null;
  studio_id?: string | null;
  part_id?: string | null;
  payload: Record<string, unknown>;
  created_at?: string | null;
}

export function newCommandId(prefix = "ui"): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      const detail = body?.detail;
      if (typeof detail === "string") message = detail;
      else if (detail?.message) message = detail.message;
      else if (body?.message) message = body.message;
    } catch {
      // ignore non-JSON body
    }
    const err = new Error(message) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  return (await res.json()) as T;
}

function pipelineUrl(projectId: number, suffix = ""): string {
  return `${API_URL.replace(/\/$/, "")}/api/v2/projects/${projectId}/pipeline${suffix}`;
}

export async function fetchPipelineState(projectId: number): Promise<PipelineSnapshotResponse> {
  const res = await authenticatedFetch(pipelineUrl(projectId));
  return parseJsonOrThrow<PipelineSnapshotResponse>(res);
}

async function postPipelineCommand<T>(
  projectId: number,
  suffix: string,
  body: Record<string, unknown>,
  ifMatch?: string | null,
): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (ifMatch) headers["If-Match"] = ifMatch;
  const res = await authenticatedFetch(pipelineUrl(projectId, suffix), {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
  return parseJsonOrThrow<T>(res);
}

export interface DraftConceptPayload {
  title: string;
  summary?: string;
  navigation_mode?: "zone_by_zone" | "stage_by_stage";
  zones: Array<{
    zone_id: string;
    title: string;
    typology?: string;
    origin_m?: [number, number, number];
    width_m?: number;
    depth_m?: number;
    height_m?: number;
    floors?: number;
    datum_elevation_m?: number;
    primary_studio?: PipelineStudioId;
    brief_text?: string;
  }>;
}

export function draftProjectConcept(
  projectId: number,
  payload: DraftConceptPayload,
  ifMatch?: string | null,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/concept/draft",
    { command_id: newCommandId("draft-concept"), ...payload },
    ifMatch,
  );
}

export function approveProjectConcept(projectId: number, ifMatch?: string | null, note = "") {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/concept/approve",
    { command_id: newCommandId("approve-concept"), note },
    ifMatch,
  );
}

export function addPipelineZone(
  projectId: number,
  zone: PipelineZoneSpec,
  ifMatch?: string | null,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/zones",
    { command_id: newCommandId("zone-add"), zone },
    ifMatch,
  );
}

export function previewPipelinePart(projectId: number, zoneId: string, partId: string) {
  return postPipelineCommand<{ ghost_preview: GhostPreviewBox[]; summary: string; base_etag: string }>(
    projectId,
    "/parts/preview",
    { zone_id: zoneId, part_id: partId, parameters: {} },
  );
}

export function planPipelinePart(projectId: number, zoneId: string, partId: string, ifMatch?: string | null) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/plan",
    { command_id: newCommandId("plan"), zone_id: zoneId, part_id: partId, parameters: {} },
    ifMatch,
  );
}

export function executePipelinePart(
  projectId: number,
  zoneId: string,
  partId: string,
  ifMatch?: string | null,
  autoRunStageParts = false,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/execute",
    {
      command_id: newCommandId("exec"),
      zone_id: zoneId,
      part_id: partId,
      parameters: {},
      auto_run_stage_parts: autoRunStageParts,
    },
    ifMatch,
  );
}

export function approvePipelinePart(projectId: number, zoneId: string, partId: string, ifMatch?: string | null, note = "") {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/approve",
    { command_id: newCommandId("approve"), zone_id: zoneId, part_id: partId, note },
    ifMatch,
  );
}

export function undoPipelinePart(projectId: number, targetRevisionId: number, ifMatch?: string | null) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/undo",
    { command_id: newCommandId("undo"), target_revision_id: targetRevisionId },
    ifMatch,
  );
}

export function rejectPipelinePart(
  projectId: number,
  zoneId: string,
  partId: string,
  note: string,
  ifMatch?: string | null,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/reject",
    { command_id: newCommandId("reject"), zone_id: zoneId, part_id: partId, note },
    ifMatch,
  );
}

export function revisePipelinePart(
  projectId: number,
  zoneId: string,
  partId: string,
  note: string,
  ifMatch?: string | null,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/parts/revise",
    { command_id: newCommandId("revise"), zone_id: zoneId, part_id: partId, note },
    ifMatch,
  );
}

export function updateSharedInterface(
  projectId: number,
  interfaceId: string,
  datumElevationM: number,
  reason = "",
  ifMatch?: string | null,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/interfaces/update",
    { command_id: newCommandId("iface"), interface_id: interfaceId, datum_elevation_m: datumElevationM, reason },
    ifMatch,
  );
}

export function finalizePipelineRelease(
  projectId: number,
  note = "",
  ifMatch?: string | null,
  requireVerifiedExports = false,
) {
  return postPipelineCommand<Record<string, unknown>>(
    projectId,
    "/final-release",
    { command_id: newCommandId("release"), note, require_verified_exports: requireVerifiedExports },
    ifMatch,
  );
}

export async function downloadReleaseArtifact(url: string, filename: string): Promise<void> {
  const fullUrl = url.startsWith("http") ? url : `${API_URL.replace(/\/$/, "")}${url}`;
  const res = await authenticatedFetch(fullUrl, { method: "GET" });
  if (!res.ok) {
    let msg = `Export download failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") msg = body.detail;
      else if (body?.detail?.message) msg = String(body.detail.message);
    } catch {
      // ignore non-JSON
    }
    throw new Error(msg);
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const cdMatch = cd.match(/filename\*=UTF-8''([^;]+)|filename="([^"]+)"|filename=([^;\s]+)/i);
  let resolvedFilename = filename;
  if (cdMatch) {
    const raw = (cdMatch[1] ?? cdMatch[2] ?? cdMatch[3] ?? "").trim();
    if (raw) {
      try {
        resolvedFilename = decodeURIComponent(raw);
      } catch {
        resolvedFilename = raw;
      }
    }
  } else {
    const contentType = (res.headers.get("Content-Type") ?? "").toLowerCase();
    if (contentType.includes("application/zip") && !resolvedFilename.toLowerCase().endsWith(".zip")) {
      resolvedFilename = resolvedFilename.replace(/\.(nc1|dstv)$/i, "") + ".zip";
    }
  }
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = resolvedFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(objUrl);
  }
}

export interface ProjectMemberRecord {
  user_id: number;
  name?: string | null;
  email?: string | null;
  role: "owner" | "editor" | "reviewer" | "viewer";
  allowed_studios: PipelineStudioId[];
  is_owner: boolean;
}

export async function listProjectMembers(projectId: number): Promise<ProjectMemberRecord[]> {
  const res = await authenticatedFetch(`${API_URL.replace(/\/$/, "")}/api/projects/${projectId}/members`);
  return parseJsonOrThrow<ProjectMemberRecord[]>(res);
}

export async function upsertProjectMember(
  projectId: number,
  payload: {
    user_id?: number;
    email?: string;
    role: "owner" | "editor" | "reviewer" | "viewer";
    allowed_studios: PipelineStudioId[];
  },
): Promise<ProjectMemberRecord> {
  const res = await authenticatedFetch(`${API_URL.replace(/\/$/, "")}/api/projects/${projectId}/members`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProjectMemberRecord>(res);
}

export async function removeProjectMember(projectId: number, memberUserId: number): Promise<void> {
  const res = await authenticatedFetch(
    `${API_URL.replace(/\/$/, "")}/api/projects/${projectId}/members/${memberUserId}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(`Failed to remove member (${res.status})`);
  }
}

/**
 * Pure sequence tracker for deduplication and gap detection.
 */
export class ProjectEventTracker {
  private lastSeq: number;

  constructor(initialSeq = 0) {
    this.lastSeq = Math.max(0, initialSeq);
  }

  get sequence(): number {
    return this.lastSeq;
  }

  sync(seq: number): void {
    if (seq > this.lastSeq) this.lastSeq = seq;
  }

  accept(event: ProjectEventMessage): "duplicate" | "gap" | "applied" {
    if (event.sequence <= this.lastSeq) {
      return "duplicate";
    }
    if (event.sequence > this.lastSeq + 1) {
      this.lastSeq = event.sequence;
      return "gap";
    }
    this.lastSeq = event.sequence;
    return "applied";
  }
}

export interface SubscribeProjectEventsOptions {
  projectId: number;
  initialSequence?: number;
  onEvent: (event: ProjectEventMessage) => void;
  onGap: () => void;
  onStatusChange?: (status: "connected" | "reconnecting" | "closed") => void;
}

/**
 * Subscribe to GET /api/v2/projects/{id}/events using authenticatedFetch streaming.
 * Automatically deduplicates events, invokes onGap on sequence gaps, and reconnects with backoff.
 */
export function subscribeProjectEvents(options: SubscribeProjectEventsOptions): () => void {
  const { projectId, initialSequence = 0, onEvent, onGap, onStatusChange } = options;
  const tracker = new ProjectEventTracker(initialSequence);
  let closed = false;
  let controller: AbortController | null = null;
  let retryDelayMs = 1000;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const scheduleReconnect = () => {
    if (closed) return;
    onStatusChange?.("reconnecting");
    timer = setTimeout(() => {
      void connect();
    }, retryDelayMs);
    retryDelayMs = Math.min(15000, retryDelayMs * 2);
  };

  const connect = async () => {
    if (closed) return;
    controller = new AbortController();
    const url = `${API_URL.replace(/\/$/, "")}/api/v2/projects/${projectId}/events?after_seq=${tracker.sequence}`;
    try {
      const res = await authenticatedFetch(url, {
        method: "GET",
        headers: {
          Accept: "text/event-stream",
          "Last-Event-ID": String(tracker.sequence),
        },
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        scheduleReconnect();
        return;
      }
      retryDelayMs = 1000;
      onStatusChange?.("connected");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (!closed) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const dataLine = block
            .split("\n")
            .find((line) => line.startsWith("data:"));
          if (!dataLine) continue;
          try {
            const parsed = JSON.parse(dataLine.slice(5).trim()) as ProjectEventMessage;
            const verdict = tracker.accept(parsed);
            if (verdict === "applied") onEvent(parsed);
            else if (verdict === "gap") onGap();
          } catch {
            // ignore malformed frame
          }
        }
      }
      if (!closed) scheduleReconnect();
    } catch {
      if (!closed) scheduleReconnect();
    }
  };

  void connect();

  return () => {
    closed = true;
    if (timer) clearTimeout(timer);
    controller?.abort();
    onStatusChange?.("closed");
  };
}
