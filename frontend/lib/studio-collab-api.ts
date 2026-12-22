import { ApiError, apiUrl, authenticatedFetch } from "@/lib/api";
import type { DesignReadinessState, StudioId } from "@/lib/site-assistant";
import type { StudioWorkflowStage } from "@/lib/studio-registry";
import type { EditableModelComponent } from "@/lib/types";

export type StudioStatus =
  | "draft"
  | "published"
  | "approved"
  | "rejected"
  | "stale"
  | "needs_pull";

export type LeaseScope = "entity" | "layer" | "sheet" | "component" | "zone";

export interface StudioPresenceItem {
  user_id: number;
  user_name: string;
  user_email: string;
  studio_id: StudioId;
  workflow_stage: StudioWorkflowStage;
  selected_element_uid?: string | null;
  last_seen_at: string;
}

export interface StudioPresenceHeartbeatRequest {
  studio_id: StudioId;
  workflow_stage?: StudioWorkflowStage;
  selected_element_uid?: string | null;
}

export interface ModelLeaseRequest {
  studio_id: StudioId;
  scope: LeaseScope;
  target_id: string;
  ttl_seconds?: number;
}

export interface ModelLeaseResponse {
  lease_id?: number | null;
  project_id: number;
  studio_id: StudioId;
  scope: LeaseScope;
  target_id: string;
  holder_user_id: number;
  expires_at?: string | null;
  acquired: boolean;
  released: boolean;
  forced: boolean;
  reason?: string | null;
}

export interface ExportBlockerItem {
  code: string;
  severity: "critical" | "major" | "minor";
  title: string;
  plain_english_reason: string;
  target_studio?: StudioId | null;
  target_stage: StudioWorkflowStage;
  focus_element_uids: string[];
  unblock_role?: string | null;
}

export interface ExportGateDecision {
  eligible: boolean;
  blockers: ExportBlockerItem[];
  readiness_state: DesignReadinessState;
  qa_passed: boolean;
  blocking_clash_count: number;
  stale_or_failed_studios: StudioId[];
}

export interface StudioPermissions {
  role: "viewer" | "reviewer" | "editor" | "owner" | string;
  can_view: boolean;
  can_edit: boolean;
  can_publish: boolean;
  can_approve: boolean;
  can_reject: boolean;
  can_rollback: boolean;
  allowed_studios: string[];
}

export interface PendingAiProposal {
  proposal_id: string;
  source_studio: StudioId;
  target_studio: StudioId;
  title: string;
  plain_english_summary: string;
  severity: "critical" | "major" | "minor";
  proposed_component_patches: Array<Record<string, unknown>>;
  proposed_parameter_patches: Record<string, unknown>;
  affected_element_uids: string[];
  status: "pending" | "applied_to_draft" | "dismissed";
  created_at: string;
}

export interface StudioOverviewCard {
  studio_id: StudioId;
  status: StudioStatus;
  working_revision_number: number;
  working_etag: string;
  base_federated_revision_id?: number | null;
  published_federated_revision_id?: number | null;
  has_upstream_updates: boolean;
  open_clashes_count: number;
  revalidation_status: string;
  readiness_state: DesignReadinessState;
  pending_proposals_count: number;
  active_collaborators: StudioPresenceItem[];
}

export interface StudioOverviewResponse {
  project_id: number;
  federated_head_revision_id?: number | null;
  federated_head_etag: string;
  export_eligible: boolean;
  export_blockers: ExportBlockerItem[];
  studios: Record<StudioId, StudioOverviewCard>;
}

export interface StudioAuthoritativeDoc {
  components?: EditableModelComponent[];
  studio_parameters?: Record<string, unknown>;
  overlays?: Record<string, unknown>;
  views_2d?: Array<Record<string, unknown>>;
  schedules?: Array<Record<string, unknown>>;
  governance?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface StudioWorkingStateResponse {
  project_id: number;
  studio_id: StudioId;
  status: StudioStatus;
  working_revision_number: number;
  working_etag: string;
  working_doc_sha256: string;
  base_federated_revision_id?: number | null;
  federated_head_revision_id?: number | null;
  has_upstream_updates: boolean;
  upstream_update_summaries: string[];
  authoritative_doc: StudioAuthoritativeDoc;
  federated_underlay_components: EditableModelComponent[];
  shared_interface_context: Record<string, unknown>;
  open_clashes_for_studio: Array<Record<string, unknown>>;
  revalidation_status: string;
  pending_ai_proposals: PendingAiProposal[];
  readiness_state: DesignReadinessState;
  export_eligible: boolean;
  export_blockers: ExportBlockerItem[];
  permissions: StudioPermissions;
}

export interface StudioDraftSaveRequest {
  components: Array<Record<string, unknown>>;
  studio_parameters?: Record<string, unknown> | null;
  analysis_snapshot?: Record<string, unknown> | null;
  comment?: string | null;
}

export interface StudioPublishRequest {
  command_id?: string | null;
  comment?: string | null;
  confirm_reopen_approved?: boolean;
}

export interface StudioPullRequest {
  preserve_draft?: boolean;
}

export interface StudioApprovalRequest {
  note?: string | null;
}

export interface StudioRejectRequest {
  reason: string;
}

export interface StudioRollbackRequest {
  target_revision_id: number;
  scope?: "studio" | "federated";
  reason: string;
  command_id?: string | null;
}

export interface ElementDiffItem {
  element_uid: string;
  name: string;
  owner_studio: string;
  change_type: "added" | "removed" | "modified";
  transform_delta?: Record<string, unknown> | null;
  parameter_deltas?: Record<string, Record<string, unknown>>;
  clash_impact_count?: number;
}

export interface ModelDiffResponse {
  project_id: number;
  studio_id?: StudioId | null;
  from_label: string;
  to_label: string;
  added_count: number;
  removed_count: number;
  modified_count: number;
  items: ElementDiffItem[];
}

export interface StudioPublishHistoryItem {
  id: number;
  project_id: number;
  studio_id: StudioId;
  action: string;
  working_revision_number: number;
  federated_revision_id?: number | null;
  diff_summary: Record<string, unknown>;
  qa_passed: boolean;
  blocking_clash_count: number;
  actor_id?: number | null;
  comment?: string | null;
  created_at: string;
}

export interface StudioRevalidationRunRecord {
  id?: number;
  trigger_studio: StudioId;
  target_studio: StudioId;
  status: "queued" | "running" | "passed" | "attention_required" | "failed" | "superseded" | string;
  summary?: string;
  affected_dag_nodes?: string[];
  updated_at?: string;
}

export class StudioCollabApiError extends ApiError {
  public blockers: ExportBlockerItem[];

  constructor(
    status: number,
    message: string,
    detail?: Record<string, unknown>,
    requestId?: string,
    code?: string,
    blockers: ExportBlockerItem[] = [],
  ) {
    super(status, message, detail, requestId, code);
    this.name = "StudioCollabApiError";
    this.blockers = blockers;
  }
}

function studioBasePath(projectId: number, suffix = ""): string {
  return apiUrl(`/api/v2/projects/${encodeURIComponent(String(projectId))}/studios${suffix}`);
}

export function getDeliverablesZipUrl(
  projectId: number,
  options?: { revisionId?: number | null; draftPreview?: boolean },
): string {
  const params = new URLSearchParams();
  if (options?.revisionId) params.set("revision_id", String(options.revisionId));
  if (options?.draftPreview) params.set("draft_preview", "true");
  const qs = params.toString();
  return `/api/projects/${encodeURIComponent(String(projectId))}/exports/deliverables.zip${qs ? `?${qs}` : ""}`;
}

async function parseStudioCollabResponse<T>(res: Response): Promise<T> {
  if (res.ok) {
    return (await res.json()) as T;
  }
  let message = `Studio request failed (${res.status})`;
  let detailObj: Record<string, unknown> | undefined;
  let code: string | undefined;
  let blockers: ExportBlockerItem[] = [];
  try {
    const body = (await res.json()) as Record<string, unknown>;
    const detail = body.detail;
    if (typeof detail === "string") {
      message = detail;
    } else if (detail && typeof detail === "object") {
      detailObj = detail as Record<string, unknown>;
      if (typeof detailObj.message === "string") message = detailObj.message;
      if (typeof detailObj.code === "string") code = detailObj.code;
      if (Array.isArray(detailObj.blockers)) {
        blockers = detailObj.blockers as ExportBlockerItem[];
      }
    } else if (typeof body.message === "string") {
      message = body.message;
    }
    if (!code && typeof body.code === "string") code = body.code;
  } catch {
    // ignore non-JSON body
  }
  throw new StudioCollabApiError(
    res.status,
    message,
    detailObj,
    res.headers.get("X-Request-ID") ?? undefined,
    code,
    blockers,
  );
}

export const studioCollabApi = {
  async getOverview(projectId: number): Promise<StudioOverviewResponse> {
    const res = await authenticatedFetch(studioBasePath(projectId, "/overview"), { method: "GET" });
    return parseStudioCollabResponse<StudioOverviewResponse>(res);
  },

  async getWorkingModel(projectId: number, studioId: StudioId): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/working-model`),
      { method: "GET" },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async saveDraft(
    projectId: number,
    studioId: StudioId,
    req: StudioDraftSaveRequest,
    ifMatch: string,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/draft`),
      {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "If-Match": ifMatch,
        },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async publish(
    projectId: number,
    studioId: StudioId,
    req: StudioPublishRequest,
    ifMatch: string,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/publish`),
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "If-Match": ifMatch,
        },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async pull(
    projectId: number,
    studioId: StudioId,
    req: StudioPullRequest = { preserve_draft: true },
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/pull`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async compareStudio(
    projectId: number,
    studioId: StudioId,
    options?: { fromRev?: number | null; toRev?: number | null; compareDraft?: boolean },
  ): Promise<ModelDiffResponse> {
    const params = new URLSearchParams();
    if (options?.fromRev) params.set("from_rev", String(options.fromRev));
    if (options?.toRev) params.set("to_rev", String(options.toRev));
    if (options?.compareDraft) params.set("compare_draft", "true");
    const qs = params.toString();
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/compare${qs ? `?${qs}` : ""}`),
      { method: "GET" },
    );
    return parseStudioCollabResponse<ModelDiffResponse>(res);
  },

  async diffFederatedRevisions(
    projectId: number,
    options?: { fromRev?: number | null; toRev?: number | null },
  ): Promise<ModelDiffResponse> {
    const params = new URLSearchParams();
    if (options?.fromRev) params.set("from_rev", String(options.fromRev));
    if (options?.toRev) params.set("to_rev", String(options.toRev));
    const qs = params.toString();
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/revisions/diff${qs ? `?${qs}` : ""}`),
      { method: "GET" },
    );
    return parseStudioCollabResponse<ModelDiffResponse>(res);
  },

  async approve(
    projectId: number,
    studioId: StudioId,
    req: StudioApprovalRequest = {},
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/approve`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async reject(
    projectId: number,
    studioId: StudioId,
    req: StudioRejectRequest,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/reject`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async rollback(
    projectId: number,
    studioId: StudioId,
    req: StudioRollbackRequest,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/rollback`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async getHistory(
    projectId: number,
    studioId: StudioId,
    limit = 50,
  ): Promise<StudioPublishHistoryItem[]> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/${encodeURIComponent(studioId)}/history?limit=${limit}`),
      { method: "GET" },
    );
    return parseStudioCollabResponse<StudioPublishHistoryItem[]>(res);
  },

  async applyProposal(
    projectId: number,
    studioId: StudioId,
    proposalId: string,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(
        projectId,
        `/${encodeURIComponent(studioId)}/proposals/${encodeURIComponent(proposalId)}/apply`,
      ),
      { method: "POST" },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async dismissProposal(
    projectId: number,
    studioId: StudioId,
    proposalId: string,
  ): Promise<StudioWorkingStateResponse> {
    const res = await authenticatedFetch(
      studioBasePath(
        projectId,
        `/${encodeURIComponent(studioId)}/proposals/${encodeURIComponent(proposalId)}/dismiss`,
      ),
      { method: "POST" },
    );
    return parseStudioCollabResponse<StudioWorkingStateResponse>(res);
  },

  async heartbeatPresence(
    projectId: number,
    req: StudioPresenceHeartbeatRequest,
  ): Promise<StudioPresenceItem[]> {
    const res = await authenticatedFetch(studioBasePath(projectId, "/presence/heartbeat"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    return parseStudioCollabResponse<StudioPresenceItem[]>(res);
  },

  async listPresence(projectId: number, studioId?: StudioId): Promise<StudioPresenceItem[]> {
    const qs = studioId ? `?studio_id=${encodeURIComponent(studioId)}` : "";
    const res = await authenticatedFetch(studioBasePath(projectId, `/presence${qs}`), {
      method: "GET",
    });
    return parseStudioCollabResponse<StudioPresenceItem[]>(res);
  },

  async acquireLease(projectId: number, req: ModelLeaseRequest): Promise<ModelLeaseResponse> {
    const res = await authenticatedFetch(studioBasePath(projectId, "/leases/acquire"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    return parseStudioCollabResponse<ModelLeaseResponse>(res);
  },

  async releaseLease(
    projectId: number,
    req: ModelLeaseRequest,
    force = false,
  ): Promise<ModelLeaseResponse> {
    const res = await authenticatedFetch(
      studioBasePath(projectId, `/leases/release${force ? "?force=true" : ""}`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
    return parseStudioCollabResponse<ModelLeaseResponse>(res);
  },
};
