"""Strict Stage-1 contracts for Wave 2 unified assistant drafts, conflicts, review packages, and receipts."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.domain.stage1 import Contract, Digest, Finite, Id

DraftTargetScope = Literal["project_head", "working_branch", "new_project"]
DraftStatus = Literal[
    "ACTIVE",
    "STALE",
    "CONFLICT",
    "ACCEPTED",
    "DISMISSED",
    "CANCELLED_GATEWAY_DISABLED",
]
ConflictKind = Literal[
    "stale_base",
    "concurrent_manual_edit",
    "lease_held",
    "schema_mismatch",
]
ConflictResolutionOption = Literal[
    "keep_mine",
    "use_ai",
    "keep_both",
    "manual_merge",
]
CheckStatus = Literal["PASSED", "FAILED", "PARTIAL", "UNSUPPORTED", "PENDING"]
CheckSource = Literal[
    "USER",
    "SITE_DATA",
    "CODE_TABLE",
    "CAD_PARSED",
    "IFC_PARSED",
    "IMAGE_ESTIMATED",
    "ASSUMED",
]
ReadinessState = Literal[
    "CONCEPTUAL",
    "PRELIMINARY",
    "DETAILED",
    "COMPUTATIONALLY_VERIFIED",
    "PROFESSIONALLY_APPROVED",
]
PublicationState = Literal[
    "PENDING_ARTIFACTS",
    "PUBLISHED",
    "FAILED_RETRYABLE",
    "DEAD_LETTER",
]
EditScopeMode = Literal[
    "single_occurrence",
    "whole_assembly",
    "matching_copies",
]
StandardsImpactStatus = Literal[
    "UNCHANGED",
    "NOT_ADOPTED_OR_INAPPLICABLE",
    "APPLICABLE_SUPPORTED",
    "APPLICABLE_UNSUPPORTED",
    "SOURCE_UNAVAILABLE",
    "ACCESS_EXPIRED",
    "SOLVER_SUPERSEDED",
    "OUT_OF_SCOPE",
]
LocalAdoptionStatus = Literal[
    "ADOPTED",
    "NOT_ADOPTED",
    "PENDING",
    "TRANSITION",
    "INAPPLICABLE",
    "UNKNOWN",
]
StandardsAccessRights = Literal[
    "PUBLIC_OPEN",
    "LICENSED_ACTIVE",
    "EXPIRED",
    "REVOKED",
    "UNAVAILABLE",
]
TradeoffMeasureAxis = Literal[
    "space",
    "time",
    "environment",
    "cost",
    "capacity",
    "constructability",
]
TradeoffMeasureStatus = Literal["EVIDENCED", "PARTIAL", "UNAVAILABLE"]
AmbientFindingSeverity = Literal["INFO", "WARNING", "BLOCKER"]


class SourceSnapshotContract(Contract):
    project_id: int | None = None
    federated_revision_id: int | None = None
    federated_etag: str | None = None
    cad_journal_seqs: dict[str, int] = Field(default_factory=dict)
    cad_blob_sha256s: dict[str, str] = Field(default_factory=dict)
    studio_working_etags: dict[str, str] = Field(default_factory=dict)
    captured_at: Annotated[str, Field(min_length=1, max_length=64)]
    review_branch_parent_revision_id: int | None = None
    input_fingerprint: Annotated[str, Field(max_length=128)] | None = None


class DraftConflictContract(Contract):
    conflict_id: Id
    draft_id: Id
    studio_id: Annotated[str, Field(min_length=1, max_length=32)]
    entity_or_component_id: Annotated[str, Field(min_length=1, max_length=160)]
    conflict_kind: ConflictKind
    description: Annotated[str, Field(min_length=1, max_length=2000)]
    resolution_options: Annotated[list[ConflictResolutionOption], Field(min_length=1, max_length=8)]
    resolved: bool = False
    chosen_resolution: ConflictResolutionOption | None = None


class CheckRecordContract(Contract):
    check_id: Id
    discipline: Annotated[str, Field(min_length=1, max_length=64)]
    code_clause: Annotated[str, Field(min_length=1, max_length=160)]
    status: CheckStatus
    source: CheckSource
    tolerance: Annotated[str, Field(max_length=255)]
    verifier_version: Annotated[str, Field(min_length=1, max_length=64)]
    amendment: Annotated[str, Field(max_length=128)]
    utilization: Finite | None = None


class DraftVersionContract(Contract):
    draft_id: Id
    version_number: Annotated[int, Field(ge=1)]
    project_id: int | None = None
    pre_conversation_id: Id | None = None
    target_scope: DraftTargetScope
    studio_id: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    status: DraftStatus
    source_snapshot: SourceSnapshotContract
    package_hash: Annotated[str, Field(min_length=1, max_length=128)]
    summary: Annotated[str, Field(max_length=4000)]
    created_at: Annotated[str, Field(min_length=1, max_length=64)]


class StandardsImpactItemContract(Contract):
    source_key: Annotated[str, Field(min_length=1, max_length=96)]
    standard_name: Annotated[str, Field(min_length=1, max_length=160)]
    pinned_edition: Annotated[str, Field(max_length=64)] | None = None
    latest_edition: Annotated[str, Field(max_length=64)] | None = None
    amendment: Annotated[str, Field(max_length=128)] = ""
    jurisdiction: Annotated[str, Field(min_length=1, max_length=32)]
    impact_status: StandardsImpactStatus
    local_adoption_status: LocalAdoptionStatus = "ADOPTED"
    access_rights: StandardsAccessRights = "PUBLIC_OPEN"
    offline_fallback: bool = False
    signoff_transferred: Literal[False] = False
    affected_element_ids: Annotated[list[Id], Field(max_length=500)] = Field(default_factory=list)
    unresolved_question: Annotated[str, Field(max_length=2000)] | None = None
    source_sha256: Digest | None = None


class EvidencedTradeoffMeasureContract(Contract):
    axis: TradeoffMeasureAxis
    label: Annotated[str, Field(min_length=1, max_length=160)]
    value: Finite | None = None
    unit: Annotated[str, Field(max_length=32)] = ""
    status: TradeoffMeasureStatus = "EVIDENCED"
    evidence_source: Annotated[str, Field(min_length=1, max_length=255)]


class AmbientFindingContract(Contract):
    finding_id: Id
    code: Annotated[str, Field(min_length=1, max_length=64)]
    severity: AmbientFindingSeverity
    title: Annotated[str, Field(min_length=1, max_length=255)]
    plain_english_reason: Annotated[str, Field(min_length=1, max_length=2000)]
    affected_entity_ids: Annotated[list[Id], Field(max_length=500)] = Field(default_factory=list)
    repairable: bool = False
    dismissed: bool = False
    repair_preview_id: Id | None = None


class ReviewPackageContract(Contract):
    package_id: Id
    draft_id: Id
    version_number: Annotated[int, Field(ge=1)]
    package_hash: Annotated[str, Field(min_length=1, max_length=128)]
    readiness_state: ReadinessState
    owner_summary: Annotated[str, Field(max_length=4000)]
    changed_2d_count: Annotated[int, Field(ge=0)]
    changed_3d_count: Annotated[int, Field(ge=0)]
    assumed_inputs: Annotated[list[str], Field(max_length=100)] = Field(default_factory=list)
    checks: Annotated[list[CheckRecordContract], Field(max_length=500)] = Field(default_factory=list)
    conflicts: Annotated[list[DraftConflictContract], Field(max_length=200)] = Field(default_factory=list)
    pending_clarification_id: Id | None = None
    signoff_transferred: Literal[False] = False
    standards_impacts: Annotated[list[StandardsImpactItemContract], Field(max_length=200)] = Field(default_factory=list)
    evidenced_measures: Annotated[list[EvidencedTradeoffMeasureContract], Field(max_length=200)] = Field(default_factory=list)
    ambient_findings: Annotated[list[AmbientFindingContract], Field(max_length=200)] = Field(default_factory=list)


class AcceptanceReceiptContract(Contract):
    receipt_id: Id
    draft_id: Id
    project_id: int
    model_revision_id: int | None = None
    client_request_id: Id
    accepted_target: DraftTargetScope
    publication_state: PublicationState
    pending_artifact_jobs: Annotated[int, Field(ge=0)]
    created_at: Annotated[str, Field(min_length=1, max_length=64)]


class EditScopeRequestContract(Contract):
    edit_scope: EditScopeMode
    target_ids: Annotated[list[Id], Field(min_length=1, max_length=500)]
    locked_exception_ids: Annotated[list[Id], Field(max_length=500)] = Field(default_factory=list)


class DraftContracts(Contract):
    source_snapshot: SourceSnapshotContract
    draft_conflict: DraftConflictContract
    check_record: CheckRecordContract
    draft_version: DraftVersionContract
    review_package: ReviewPackageContract
    acceptance_receipt: AcceptanceReceiptContract
    edit_scope_request: EditScopeRequestContract
    standards_impact_item: StandardsImpactItemContract
    evidenced_tradeoff_measure: EvidencedTradeoffMeasureContract
    ambient_finding: AmbientFindingContract
