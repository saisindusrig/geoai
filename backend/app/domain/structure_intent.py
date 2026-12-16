"""Validated, JSON-serializable inputs and provenance for structure generation."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue, model_validator

GenerationMode = Literal["fast_preview", "balanced", "high_detail"]
ExecutionMode = Literal["async_job", "sync_revision", "brief_only"]
Jurisdiction = Literal["IN", "US", "EU", "UK"]
Provenance = Literal["user_provided", "site_analysis", "provisional", "missing"]
FoundationType = Literal["pile_group", "stepped_footing", "raft", "abutment_spread", "strip_footing"]
DimensionValue = int | FiniteFloat
IdempotencyKey = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)


class VerticalReference(StrictModel):
    kind: Literal["ellipsoidal", "mean_sea_level", "survey", "local", "unknown"] = "unknown"
    datum_id: str | None = None
    source: str | None = None
    elevation_m: FiniteFloat | None = None

    @model_validator(mode="after")
    def require_reference(self):
        if self.kind != "unknown" and (not self.datum_id or not self.source):
            raise ValueError("A known vertical datum requires a datum identifier and source")
        return self


class UnifiedCoordinateFrame(StrictModel):
    geographic_epsg: Literal[4326] = 4326
    projected_epsg: int | None = None
    local_frame: Literal["local_enu_meters"] = "local_enu_meters"
    origin_longitude: Annotated[float, Field(ge=-180, le=180)] | None = None
    origin_latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    origin_easting_m: FiniteFloat | None = None
    origin_northing_m: FiniteFloat | None = None
    vertical: VerticalReference = Field(default_factory=VerticalReference)


class ValidatedDesignBasis(StrictModel):
    jurisdiction: Jurisdiction = "IN"
    soil_bearing_kpa: Annotated[float, Field(gt=0)] | None = None
    wind_speed_ms: Annotated[float, Field(gt=0)] | None = None
    seismic_zone: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    live_load_kpa: Annotated[float, Field(gt=0)] | None = None
    materials: dict[Literal["concrete_grade", "rebar_grade", "structural_steel_grade"], str] = Field(default_factory=dict)
    provenance: dict[str, Provenance] = Field(default_factory=dict)


class DimensionSpecification(StrictModel):
    values: dict[str, DimensionValue] = Field(default_factory=dict)
    provenance: dict[str, Provenance] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_provenance(self):
        if self.provenance.keys() - self.values.keys():
            raise ValueError("Dimension provenance must reference a supplied dimension")
        return self


class IntentCandidate(StrictModel):
    registry_id: str
    label: str
    score: Annotated[float, Field(ge=0, le=1)]
    reasons: list[str]


class GeneratorExecutionMetadata(StrictModel):
    capability_id: str
    generator_id: str
    generator_version: str
    engine_version: str
    fidelity_tier: Literal["dedicated_parametric", "curated_composite", "simplified_envelope"]


class StructureGenerationIntent(StrictModel):
    master_registry_id: str | None = None
    asset_catalog_id: str | None = None
    capability_id: str | None = None
    archetype: str | None = None
    structure_form: str | None = None
    category_number: Annotated[int, Field(ge=1, le=17)] | None = None
    subtype: str | None = None
    brief: Annotated[str, Field(max_length=4000)] = ""
    candidate_ids: list[str] = Field(default_factory=list, max_length=32)
    design_spec: dict[str, JsonValue] | None = None
    dimensions: DimensionSpecification = Field(default_factory=DimensionSpecification)
    foundation_type: FoundationType | None = None
    design_basis: ValidatedDesignBasis = Field(default_factory=ValidatedDesignBasis)
    generation_mode: GenerationMode = "balanced"
    execution_mode: ExecutionMode = "brief_only"
    idempotency_key: IdempotencyKey | None = None
    site_snapshot_hash: str | None = None
    resolution_confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    candidate_matches: list[IntentCandidate] = Field(default_factory=list)
    semantic_profile: dict[str, JsonValue] | None = None
    explicit_requirements: list[str] = Field(default_factory=list)
    requested_dimensions: dict[str, DimensionValue] = Field(default_factory=dict)
