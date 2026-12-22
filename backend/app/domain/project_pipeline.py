"""Strict Pydantic v2 domain contracts for the Collaborative Staged Project Pipeline."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

StudioId = Literal["architecture", "structural", "mepf", "civil"]
StageId = Literal[
    "concept",
    "outer_structure",
    "internal_structure",
    "mepf",
    "civil_site",
    "final_release",
]
PartState = Literal[
    "locked",
    "pending",
    "planned",
    "running",
    "awaiting_review",
    "approved",
    "blocked",
    "failed",
    "stale",
    "inapplicable",
]
QaCheckStatus = Literal["passed", "failed", "deferred", "inapplicable"]
NavigationMode = Literal["zone_by_zone", "stage_by_stage"]
LodLevel = Literal["LOD_200", "LOD_300", "LOD_350", "LOD_400"]

STAGE_ORDER: tuple[StageId, ...] = (
    "concept",
    "outer_structure",
    "internal_structure",
    "mepf",
    "civil_site",
    "final_release",
)

STUDIO_ABBR: dict[StudioId, str] = {
    "architecture": "arc",
    "structural": "str",
    "mepf": "mep",
    "civil": "civ",
}


class StrictPipelineModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SharedInterfaceSpec(StrictPipelineModel):
    interface_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    owner_studio: StudioId
    referenced_zone_ids: list[str] = Field(default_factory=list)
    datum_elevation_m: float = 0.0
    parameters: dict[str, Any] = Field(default_factory=dict)
    version: int = 1
    updated_at: str | None = None


class PipelineZoneSpec(StrictPipelineModel):
    zone_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    title: str = Field(..., min_length=1, max_length=200)
    typology: Literal[
        "hangar",
        "industrial",
        "office",
        "residential",
        "commercial",
        "road",
        "bridge",
        "civil_infra",
        "mixed",
    ] = "office"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    width_m: float = Field(default=24.0, gt=0.0, le=500.0)
    depth_m: float = Field(default=18.0, gt=0.0, le=500.0)
    height_m: float = Field(default=9.0, gt=0.0, le=300.0)
    floors: int = Field(default=1, ge=1, le=100)
    datum_elevation_m: float = 0.0
    primary_studio: StudioId = "architecture"
    registry_id: str | None = None
    brief_text: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)


class ConceptBaseline(StrictPipelineModel):
    baseline_id: str
    title: str
    summary: str = ""
    status: Literal["draft", "approved"] = "draft"
    datum_elevation_m: float = 0.0
    soil_sbc_kpa: float = Field(default=200.0, gt=0.0)
    soil_source: Literal["ASSUMED", "SITE_DATA"] = "ASSUMED"
    wind_speed_ms: float = Field(default=44.0, gt=0.0)
    seismic_zone: str = "III"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    zones: list[PipelineZoneSpec] = Field(default_factory=list)
    interfaces: list[SharedInterfaceSpec] = Field(default_factory=list)
    concept_digest: str = ""
    revision_id: int | None = None
    approved_by: int | None = None
    approved_at: str | None = None
    assumed_inputs: list[str] = Field(
        default_factory=lambda: [
            "soil_sbc_kpa (ASSUMED pending geotechnical investigation)",
            "groundwater_table_m (ASSUMED)",
            "existing_utilities (ASSUMED pending site survey)",
        ]
    )


class ChangeSetManifest(StrictPipelineModel):
    zone_id: str
    owner_studio: StudioId
    part_id: str
    create_ids: list[str] = Field(default_factory=list)
    update_ids: list[str] = Field(default_factory=list)
    delete_ids: list[str] = Field(default_factory=list)


class GhostPreviewBox(StrictPipelineModel):
    label: str
    center_m: tuple[float, float, float]
    size_m: tuple[float, float, float]
    color: str = "#38bdf8"


class PipelinePartPlan(StrictPipelineModel):
    plan_id: str
    base_revision_id: int
    base_etag: str
    concept_baseline_id: str
    input_digest: str
    affected_component_ids: list[str] = Field(default_factory=list)
    dependency_impacts: list[str] = Field(default_factory=list)
    ghost_preview: list[GhostPreviewBox] = Field(default_factory=list)
    summary: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    created_by: int | None = None
    created_at: str | None = None


class QaCheckLedgerItem(StrictPipelineModel):
    check_id: str
    gate: str
    status: QaCheckStatus
    reason: str = ""
    affected_component_ids: list[str] = Field(default_factory=list)
    rerun_condition: str = ""
    unblock_role: str = ""


class LodEvidenceSummary(StrictPipelineModel):
    lod_level: LodLevel = "LOD_200"
    interface_checks_passed: bool = False
    fabrication_evidence_ready: bool = False
    solver_verified: bool = False
    independent_verifier_passed: bool = False
    pe_signoff_recorded: bool = False
    notes: list[str] = Field(default_factory=list)


class ApprovalBinding(StrictPipelineModel):
    revision_id: int
    output_digest: str
    dependency_versions_digest: str
    actor_id: int
    approved_at: str
    note: str = ""


class PipelinePartRecord(StrictPipelineModel):
    zone_id: str
    part_id: str
    title: str
    stage_id: StageId
    owner_studio: StudioId
    state: PartState = "locked"
    prerequisites: list[str] = Field(default_factory=list)  # list of "zone_id:part_id"
    plan: PipelinePartPlan | None = None
    current_revision_id: int | None = None
    current_command_id: str | None = None
    approved_revision_id: int | None = None
    approval: ApprovalBinding | None = None
    output_digest: str = ""
    component_ids: list[str] = Field(default_factory=list)
    block_reason: str = ""
    unblock_actor: str = ""
    stale_reason: str = ""
    inapplicable_reason: str = ""
    review_note: str = ""
    qa_ledger: list[QaCheckLedgerItem] = Field(default_factory=list)
    lod_evidence: LodEvidenceSummary = Field(default_factory=LodEvidenceSummary)
    metrics: dict[str, Any] = Field(default_factory=dict)
    updated_at: str | None = None


class OperationPatch(StrictPipelineModel):
    action: str
    zone_id: str | None = None
    owner_studio: StudioId | None = None
    part_id: str | None = None
    base_revision_id: int | None = None
    result_revision_id: int | None = None
    created_ids: list[str] = Field(default_factory=list)
    updated_before: dict[str, dict[str, Any]] = Field(default_factory=dict)
    deleted_before: dict[str, dict[str, Any]] = Field(default_factory=dict)
    post_hashes: dict[str, str | None] = Field(default_factory=dict)
    part_state_before: dict[str, Any] | None = None
    extra_parts_before: dict[str, dict[str, Any]] = Field(default_factory=dict)


class ReleaseExportArtifact(StrictPipelineModel):
    format: Literal["glb", "ifc", "dstv", "landxml"]
    label: str
    url: str
    revision_id: int
    status: Literal["not_yet_generated", "available"]


class ProjectPipelineState(StrictPipelineModel):
    version: int = 1
    stage: StageId = "concept"
    navigation_mode: NavigationMode = "zone_by_zone"
    auto_run_stage_parts: bool = False
    concept: ConceptBaseline
    parts: dict[str, PipelinePartRecord] = Field(default_factory=dict)  # keyed by "zone_id:part_id"
    qa_ledger: list[QaCheckLedgerItem] = Field(default_factory=list)
    final_release_approved: bool = False
    final_release_complete: bool = False
    final_release_status: Literal["not_started", "pending_exports", "complete"] = "not_started"
    final_release_revision_id: int | None = None
    final_release_artifacts: list[ReleaseExportArtifact] = Field(default_factory=list)
    missing_required_exports: list[str] = Field(default_factory=list)
    updated_at: str | None = None


# ---------------------------------------------------------------------------
# API Request DTOs
# ---------------------------------------------------------------------------


class ConceptDraftRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    title: str = Field(..., min_length=1, max_length=200)
    summary: str = ""
    datum_elevation_m: float = 0.0
    soil_sbc_kpa: float = Field(default=200.0, gt=0.0)
    soil_source: Literal["ASSUMED", "SITE_DATA"] = "ASSUMED"
    wind_speed_ms: float = Field(default=44.0, gt=0.0)
    seismic_zone: str = "III"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    navigation_mode: NavigationMode = "zone_by_zone"
    zones: list[PipelineZoneSpec] = Field(default_factory=list)
    interfaces: list[SharedInterfaceSpec] = Field(default_factory=list)


class ZoneAddRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone: PipelineZoneSpec
    expected_revision_id: int | None = None


class ConceptApproveRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    note: str = ""
    expected_revision_id: int | None = None


class PartPreviewRequest(StrictPipelineModel):
    zone_id: str
    part_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class PartPlanRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone_id: str
    part_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    expected_revision_id: int | None = None


class PartExecuteRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone_id: str
    part_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    expected_revision_id: int | None = None
    auto_run_stage_parts: bool = False
    delete_ids: list[str] = Field(default_factory=list)


class PartApproveRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone_id: str
    part_id: str
    note: str = ""
    expected_revision_id: int | None = None


class PartRejectRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone_id: str
    part_id: str
    note: str = Field(default="", max_length=1000)
    expected_revision_id: int | None = None


class PartReviseRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    zone_id: str
    part_id: str
    note: str = ""
    expected_revision_id: int | None = None


class PartUndoRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    target_revision_id: int | None = None
    target_command_id: str | None = None
    expected_revision_id: int | None = None


class SharedInterfaceUpdateRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    interface_id: str
    datum_elevation_m: float
    parameters: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    expected_revision_id: int | None = None


class FinalReleaseRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    note: str = ""
    expected_revision_id: int | None = None
    require_verified_exports: bool = False


class RestoreSnapshotRequest(StrictPipelineModel):
    command_id: str = Field(..., min_length=1, max_length=160)
    target_revision_id: int
    reason: str = ""
