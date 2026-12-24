"""Reusable Cross-Discipline Non-Engineer AI Intelligence Layer Contract & Registry."""

from __future__ import annotations

import math
from typing import Any, Final, Literal, Protocol, runtime_checkable

from pydantic import Field, field_validator

from app.services.governance.models import (
    DesignReadinessLiteral,
    EscalationReport,
    GovernanceReport,
    ImmutableUserConstraints,
    InputSourceLiteral,
    StrictModel,
)
from app.services.governance.self_healing import MAX_REPAIR_ITERATIONS, SelfHealingResult


class DisciplineDesignBasis(StrictModel):
    """Normalized engineering design basis inferred from plain-English prompt, site GPS, and ingested files."""

    discipline: str = Field(min_length=1, max_length=64)
    archetype: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=2, max_length=180)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    site_location: str | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    wind_speed_ms: float | None = Field(default=None, gt=10.0, le=120.0)
    basic_wind_speed_ms: float | None = Field(default=None, gt=10.0, le=120.0)
    wind_speed_source: InputSourceLiteral = "ASSUMED"
    seismic_zone: Literal["II", "III", "IV", "V"] | None = "III"
    seismic_zone_factor: float | None = Field(default=None, gt=0.0, le=0.50)
    seismic_source: InputSourceLiteral = "ASSUMED"
    soil_bearing_kpa: float | None = Field(default=None, gt=25.0, le=2000.0)
    soil_bearing_source: InputSourceLiteral = "ASSUMED"
    footprint_width_m: float | None = Field(default=None, gt=1.0, le=500.0)
    footprint_depth_m: float | None = Field(default=None, gt=1.0, le=500.0)
    clear_eave_height_m: float | None = Field(default=None, gt=1.5, le=100.0)
    floors: int = Field(default=1, ge=1, le=60)
    bay_spacing_m: float | None = Field(default=6.0, ge=2.0, le=25.0)
    roof_slope_deg: float | None = Field(default=8.0, ge=0.0, le=45.0)
    steel_grade: str | None = Field(default="E350BR", min_length=2, max_length=32)
    bolt_grade: str | None = Field(default="8.8S", min_length=2, max_length=24)
    catalog_edition: Literal["SP6_1964", "IS808_1989"] | None = "SP6_1964"
    enclosed: bool = True
    include_cladding: bool = True
    include_crane: bool = False
    crane_capacity_t: float = Field(default=0.0, ge=0.0, le=200.0)
    crane_hook_height_m: float | None = Field(default=None, gt=0.0, le=100.0)
    include_mezzanine: bool = False
    mezzanine_clear_height_m: float | None = Field(default=None, gt=0.0, le=20.0)
    assumed_inputs: list[str] = Field(default_factory=list)
    inferred_notes: list[str] = Field(default_factory=list)
    source_sha256s: list[str] = Field(default_factory=list)
    readiness_cap: DesignReadinessLiteral | None = None
    requires_clarification: bool = False
    clarification_reasons: list[str] = Field(default_factory=list)
    explicit_user_fields: list[str] = Field(default_factory=list)
    discipline_summary: dict[str, Any] = Field(default_factory=dict)
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    parameters: dict[str, Any] = Field(default_factory=dict)

    @field_validator(
        "wind_speed_ms",
        "basic_wind_speed_ms",
        "seismic_zone_factor",
        "soil_bearing_kpa",
        "footprint_width_m",
        "footprint_depth_m",
        "clear_eave_height_m",
        "bay_spacing_m",
        "roof_slope_deg",
        "crane_capacity_t",
    )
    @classmethod
    def _ensure_finite_float(cls, value: float | None) -> float | None:
        if value is None:
            return None
        fval = float(value)
        if not math.isfinite(fval):
            raise ValueError("Design basis numeric value must be finite.")
        return fval


class PlainEnglishQuestion(StrictModel):
    """Zero-jargon multiple-choice clarification question for non-engineer users."""

    id: str = Field(min_length=1, max_length=48)
    question: str = Field(min_length=6, max_length=280)
    why_it_matters: str = Field(min_length=4, max_length=240)
    options: list[str] = Field(min_length=2, max_length=5)
    recommended_index: int = Field(default=0, ge=0, le=4)
    allow_multiple: bool = False


class DisciplineDesignPackage(StrictModel):
    """Deterministic engineering package produced by a discipline pipeline."""

    discipline: str = Field(min_length=1, max_length=64)
    archetype: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=2, max_length=180)
    design_basis: DisciplineDesignBasis
    constraints: ImmutableUserConstraints
    document: dict[str, Any]
    resolved_dimensions: dict[str, Any] = Field(default_factory=dict)
    governance: GovernanceReport
    repair_result: SelfHealingResult | None = None
    escalation: EscalationReport | None = None
    gate_report: dict[str, Any] = Field(default_factory=dict)
    fabrication_schedule: dict[str, Any] = Field(default_factory=dict)
    bim_qa_report: dict[str, Any] = Field(default_factory=dict)
    ifc_schema: str = "IFC4X3"
    dstv_export_ready: bool = False
    dstv_lock_reason: str | None = None


class OwnerSummary(StrictModel):
    """Zero-jargon plain-English summary card for building owners and non-engineers."""

    title: str = Field(min_length=2, max_length=180)
    plain_english_overview: str = Field(min_length=10, max_length=1200)
    dimensions_summary: str = Field(min_length=2, max_length=280)
    footprint_width_m: float | None = Field(default=None, gt=0.0)
    footprint_depth_m: float | None = Field(default=None, gt=0.0)
    clear_height_m: float | None = Field(default=None, gt=0.0)
    floors: int | None = Field(default=None, ge=1)
    steel_tonnage_t: float | None = Field(default=None, ge=0.0)
    foundation_summary: str | None = Field(default=None, min_length=4, max_length=400)
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    readiness_state: DesignReadinessLiteral
    readiness_label: str = Field(min_length=2, max_length=160)
    safety_status_plain: str = Field(min_length=4, max_length=400)
    assumed_inputs: list[str] = Field(default_factory=list)
    signoff_notice: str = Field(min_length=10, max_length=500)
    next_steps_plain: list[str] = Field(default_factory=list)
    specialist_review_badges: list[dict[str, Any]] = Field(default_factory=list)
    zone_decomposition: list[dict[str, Any]] = Field(default_factory=list)


class EngineerDossierRow(StrictModel):
    check_id: str
    discipline: str
    title: str
    code_clause: str
    demand: float
    capacity: float
    utilization_ratio: float
    status: str
    si_units: str


class PieceMarkBomRow(StrictModel):
    piece_mark: str
    section: str
    steel_grade: str
    quantity: int = Field(ge=0)
    total_length_m: float = Field(ge=0.0)
    net_mass_kg: float = Field(ge=0.0)
    coating_spec: str


class EngineerDeliverables(StrictModel):
    """Complete licensed-engineer deliverables: calculation audit trail, BOM, IFC 4x3 & release exports."""

    design_code: str
    catalog_edition: str | None = None
    ifc_schema: str = "IFC4X3"
    ifc_pset_name: str | None = None
    solver_version: str
    independent_verifier_passed: bool
    global_equilibrium_residual_kn: float = Field(default=0.0, ge=0.0)
    max_utilization_ratio: float = Field(default=0.0, ge=0.0)
    audit_entries_count: int = Field(ge=0)
    audit_entries: list[EngineerDossierRow] = Field(default_factory=list)
    piece_mark_bom: list[PieceMarkBomRow] = Field(default_factory=list)
    glb_available: bool = True
    ifc_available: bool = True
    ifc4x3_pset: str | None = None
    dstv_nc1_url: str | None = None
    dstv_nc1_ready: bool = False
    dstv_lock_reason: str | None = None
    gate1_locked: bool = False
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    deliverable_links: list[dict[str, Any]] = Field(default_factory=list)
    code_coverage_summary: list[dict[str, Any]] = Field(default_factory=list)
    dependency_trace: list[dict[str, Any]] = Field(default_factory=list)


class DualAudienceReport(StrictModel):
    """Synchronized Owner Plain-English Summary + Licensed Engineer Deliverables payload."""

    kind: str = Field(default="dual_audience_report", min_length=2, max_length=64)
    discipline: str
    project_id: int | None = None
    revision_id: int | None = None
    owner_summary: OwnerSummary
    engineer_deliverables: EngineerDeliverables
    governance_summary: dict[str, Any] = Field(default_factory=dict)
    escalation: EscalationReport | None = None
    specialist_review_badges: list[dict[str, Any]] = Field(default_factory=list)
    zone_decomposition: list[dict[str, Any]] = Field(default_factory=list)


@runtime_checkable
class DisciplineIntelligenceAdapter(Protocol):
    """Reusable cross-discipline plugin protocol for non-engineer autonomous workflows."""

    discipline: str

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> DisciplineDesignBasis: ...

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]: ...

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
    ) -> DisciplineDesignPackage: ...

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport: ...


_DISCIPLINE_ADAPTERS: dict[str, DisciplineIntelligenceAdapter] = {}


def register_discipline_adapter(
    key: str,
    adapter: DisciplineIntelligenceAdapter,
    *,
    aliases: tuple[str, ...] = (),
) -> None:
    """Register a discipline adapter under its primary key and optional aliases."""
    norm = str(key or "").strip().lower()
    if not norm:
        raise ValueError("Discipline adapter key cannot be empty.")
    _DISCIPLINE_ADAPTERS[norm] = adapter
    for alias in aliases:
        anorm = str(alias or "").strip().lower()
        if anorm:
            _DISCIPLINE_ADAPTERS[anorm] = adapter


_STUDIO_LAZY_ALIASES: Final[frozenset[str]] = frozenset({
    "architecture", "arch", "architectural", "building",
    "structural", "structure", "rcc", "shell", "concrete",
    "mepf", "mep", "hvac", "electrical", "plumbing", "fire",
    "civil", "infra", "infrastructure", "geotech", "geotechnical", "highway", "rail", "bridge",
})

_TIMBER_LAZY_ALIASES: Final[frozenset[str]] = frozenset({
    "timber", "glulam", "clt", "glulam_clt_hall", "mass_timber", "wood",
})

_LAZY_DISCIPLINE_MODULES: Final[dict[str, str]] = {
    **{k: "app.services.assistant.steel_intelligence" for k in ("steel", "structural_steel", "peb", "peb_warehouse", "arched_glazed_hall", "hybrid_steel_frame")},
    **{k: "app.services.assistant.studio_intelligence_adapters" for k in _STUDIO_LAZY_ALIASES},
    **{k: "app.services.design.timber_design_engine" for k in _TIMBER_LAZY_ALIASES},
}


def get_discipline_adapter(key: str) -> DisciplineIntelligenceAdapter:
    """Fetch a registered discipline intelligence adapter."""
    norm = str(key or "").strip().lower()
    if norm not in _DISCIPLINE_ADAPTERS:
        # Lazy-import adapter module so cold callers don't need explicit bootstrap imports
        mod_path = _LAZY_DISCIPLINE_MODULES.get(norm)
        if mod_path == "app.services.assistant.steel_intelligence":
            from app.services.assistant import steel_intelligence  # noqa: F401
        elif mod_path == "app.services.assistant.studio_intelligence_adapters":
            from app.services.assistant import studio_intelligence_adapters  # noqa: F401
        elif mod_path == "app.services.design.timber_design_engine":
            from app.services.design import timber_design_engine  # noqa: F401
    if norm not in _DISCIPLINE_ADAPTERS:
        raise KeyError(f"No DisciplineIntelligenceAdapter registered for '{key}'.")
    return _DISCIPLINE_ADAPTERS[norm]


def has_discipline_adapter(key: str) -> bool:
    norm = str(key or "").strip().lower()
    if norm not in _DISCIPLINE_ADAPTERS:
        mod_path = _LAZY_DISCIPLINE_MODULES.get(norm)
        if mod_path == "app.services.assistant.steel_intelligence":
            from app.services.assistant import steel_intelligence  # noqa: F401
        elif mod_path == "app.services.assistant.studio_intelligence_adapters":
            from app.services.assistant import studio_intelligence_adapters  # noqa: F401
        elif mod_path == "app.services.design.timber_design_engine":
            from app.services.design import timber_design_engine  # noqa: F401
    return norm in _DISCIPLINE_ADAPTERS


def list_discipline_adapters() -> list[str]:
    from app.services.assistant import steel_intelligence  # noqa: F401
    from app.services.assistant import studio_intelligence_adapters  # noqa: F401

    return sorted(_DISCIPLINE_ADAPTERS.keys())
