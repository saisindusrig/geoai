"""Strict Pydantic v2 DTOs for Four-Studio Federated BIM Collaboration."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.governance.models import DesignReadinessLiteral, StudioLiteral

StudioStatusLiteral = Literal["draft", "published", "approved", "rejected", "stale", "needs_pull"]
WorkflowStageLiteral = Literal["plan", "design", "analyze", "review", "deliver"]
LeaseScopeLiteral = Literal["entity", "layer", "sheet", "component", "zone"]


def _validate_finite_nested(value: Any, path: str = "") -> Any:
    """Recursively reject NaN, +Inf, and -Inf inside nested dicts/lists/tuples."""
    if isinstance(value, float):
        if not math.isfinite(value):
            loc = path or "value"
            raise ValueError(f"Non-finite float value {value!r} is forbidden at '{loc}'.")
        return value
    if isinstance(value, dict):
        for k, v in value.items():
            sub_path = f"{path}.{k}" if path else str(k)
            _validate_finite_nested(v, sub_path)
        return value
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            sub_path = f"{path}[{idx}]"
            _validate_finite_nested(item, sub_path)
        return value
    return value


class _StrictDto(BaseModel):
    """Closed Pydantic v2 DTO forbidding extra fields and non-finite IEEE-754 floats."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StudioPresenceHeartbeatRequest(_StrictDto):
    studio_id: StudioLiteral
    workflow_stage: WorkflowStageLiteral = "plan"
    selected_element_uid: str | None = Field(default=None, max_length=128)


class StudioPresenceItem(_StrictDto):
    user_id: int
    user_name: str
    user_email: str
    studio_id: StudioLiteral
    workflow_stage: WorkflowStageLiteral
    selected_element_uid: str | None = None
    last_seen_at: str


class ModelLeaseRequest(_StrictDto):
    studio_id: StudioLiteral
    scope: LeaseScopeLiteral
    target_id: str = Field(min_length=1, max_length=128)
    ttl_seconds: int = Field(default=120, ge=5, le=3600)


class ModelLeaseResponse(_StrictDto):
    lease_id: int | None = None
    project_id: int
    studio_id: StudioLiteral
    scope: LeaseScopeLiteral
    target_id: str
    holder_user_id: int
    expires_at: str | None = None
    acquired: bool = False
    released: bool = False
    forced: bool = False
    reason: str | None = None


class ExportBlockerItem(_StrictDto):
    code: str
    severity: Literal["critical", "major", "minor"] = "critical"
    title: str
    plain_english_reason: str
    target_studio: StudioLiteral | None = None
    target_stage: WorkflowStageLiteral = "review"
    focus_element_uids: list[str] = Field(default_factory=list)
    unblock_role: str | None = None


class ExportGateDecision(_StrictDto):
    eligible: bool
    blockers: list[ExportBlockerItem] = Field(default_factory=list)
    readiness_state: DesignReadinessLiteral = "PRELIMINARY"
    qa_passed: bool = True
    blocking_clash_count: int = 0
    stale_or_failed_studios: list[StudioLiteral] = Field(default_factory=list)


class StudioPermissions(_StrictDto):
    role: str
    can_view: bool = True
    can_edit: bool = False
    can_publish: bool = False
    can_approve: bool = False
    can_reject: bool = False
    can_rollback: bool = False
    allowed_studios: list[str] = Field(default_factory=list)


class PendingAiProposal(_StrictDto):
    proposal_id: str
    source_studio: StudioLiteral
    target_studio: StudioLiteral
    title: str
    plain_english_summary: str
    severity: Literal["critical", "major", "minor"]
    proposed_component_patches: list[dict[str, Any]] = Field(default_factory=list)
    proposed_parameter_patches: dict[str, Any] = Field(default_factory=dict)
    affected_element_uids: list[str] = Field(default_factory=list)
    status: Literal["pending", "applied_to_draft", "dismissed"] = "pending"
    created_at: str

    @field_validator("proposed_component_patches", "proposed_parameter_patches", mode="after")
    @classmethod
    def _validate_finite(cls, v: Any) -> Any:
        return _validate_finite_nested(v, "proposal_patches")


class StudioOverviewCard(_StrictDto):
    studio_id: StudioLiteral
    status: StudioStatusLiteral
    working_revision_number: int
    working_etag: str
    base_federated_revision_id: int | None = None
    published_federated_revision_id: int | None = None
    has_upstream_updates: bool = False
    open_clashes_count: int = 0
    revalidation_status: str = "idle"
    readiness_state: DesignReadinessLiteral = "CONCEPTUAL"
    pending_proposals_count: int = 0
    active_collaborators: list[StudioPresenceItem] = Field(default_factory=list)


class StudioOverviewResponse(_StrictDto):
    project_id: int
    federated_head_revision_id: int | None = None
    federated_head_etag: str
    export_eligible: bool
    export_blockers: list[ExportBlockerItem] = Field(default_factory=list)
    studios: dict[StudioLiteral, StudioOverviewCard]


class StudioWorkingStateResponse(_StrictDto):
    project_id: int
    studio_id: StudioLiteral
    status: StudioStatusLiteral
    working_revision_number: int
    working_etag: str
    working_doc_sha256: str
    base_federated_revision_id: int | None = None
    federated_head_revision_id: int | None = None
    has_upstream_updates: bool = False
    upstream_update_summaries: list[str] = Field(default_factory=list)
    authoritative_doc: dict[str, Any]
    federated_underlay_components: list[dict[str, Any]] = Field(default_factory=list)
    shared_interface_context: dict[str, Any] = Field(default_factory=dict)
    open_clashes_for_studio: list[dict[str, Any]] = Field(default_factory=list)
    revalidation_status: str = "idle"
    pending_ai_proposals: list[PendingAiProposal] = Field(default_factory=list)
    readiness_state: DesignReadinessLiteral = "CONCEPTUAL"
    export_eligible: bool = False
    export_blockers: list[ExportBlockerItem] = Field(default_factory=list)
    permissions: StudioPermissions


class StudioDraftSaveRequest(_StrictDto):
    components: list[dict[str, Any]]
    studio_parameters: dict[str, Any] | None = None
    analysis_snapshot: dict[str, Any] | None = None
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("components", "studio_parameters", "analysis_snapshot", mode="after")
    @classmethod
    def _validate_finite(cls, v: Any) -> Any:
        return _validate_finite_nested(v, "draft")


class StudioPublishRequest(_StrictDto):
    command_id: str | None = Field(default=None, max_length=160)
    comment: str | None = Field(default=None, max_length=1000)
    confirm_reopen_approved: bool = False


class StudioPullRequest(_StrictDto):
    preserve_draft: bool = True


class StudioApprovalRequest(_StrictDto):
    note: str | None = Field(default=None, max_length=1000)


class StudioRejectRequest(_StrictDto):
    reason: str = Field(min_length=4, max_length=1000)

    @field_validator("reason", mode="after")
    @classmethod
    def _strip_non_blank(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 4:
            raise ValueError("Rejection reason must contain at least 4 non-whitespace characters.")
        return s


class StudioRollbackRequest(_StrictDto):
    target_revision_id: int = Field(gt=0)
    scope: Literal["studio", "federated"] = "studio"
    reason: str = Field(min_length=3, max_length=500)
    command_id: str | None = Field(default=None, max_length=160)


class ElementDiffItem(_StrictDto):
    element_uid: str
    name: str
    owner_studio: str
    change_type: Literal["added", "removed", "modified"]
    transform_delta: dict[str, Any] | None = None
    parameter_deltas: dict[str, dict[str, Any]] = Field(default_factory=dict)
    clash_impact_count: int = 0


class ModelDiffResponse(_StrictDto):
    project_id: int
    studio_id: StudioLiteral | None = None
    from_label: str
    to_label: str
    added_count: int
    removed_count: int
    modified_count: int
    items: list[ElementDiffItem] = Field(default_factory=list)


class StudioPublishHistoryItem(_StrictDto):
    id: int
    project_id: int
    studio_id: StudioLiteral
    action: str
    working_revision_number: int
    federated_revision_id: int | None = None
    diff_summary: dict[str, Any] = Field(default_factory=dict)
    qa_passed: bool = True
    blocking_clash_count: int = 0
    actor_id: int | None = None
    comment: str | None = None
    created_at: str
