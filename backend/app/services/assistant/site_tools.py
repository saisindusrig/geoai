"""Strict allowlisted adapters. No arbitrary URL, code, file write or solver tool."""
import copy
import math
from typing import Any, Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.core.project_access import require_project_access, require_project_capability
from app.db.models import Project, ModelRevision, ProjectMember
from app.domain.structure_intent import StructureGenerationIntent
from app.domain.universal_blueprint import PRELIMINARY_ENGINEERING_DISCLAIMER, UniversalStructureBlueprint
from app.services.assistant.drawing_brief import (
    DrawingInterpretationBrief,
    apply_drawing_brief_to_blueprint,
    audit_blueprint_against_drawing_brief,
    classify_drawing_engine_and_complexity,
)
from app.services.assistant.engineering_guidance import saved_context
from app.services.design.opensees_benchmark import digest
from app.services.design.universal_spec import ArchetypeLiteral, FoundationLiteral, UniversalStructuralSpec
from app.services.governance.solver_guard import sanitize_tool_proposal
from app.services.cad_kernel.models import CadToolOpEnvelope


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class Empty(Strict):
    pass


class Destination(Strict):
    destination: Literal['dashboard','projects','editor','cad','analysis','results','quantities','exports','diagnostics','settings','inspect']
    project_id: int | None = Field(default=None,gt=0)


class Transform(Strict):
    component_id: str = Field(min_length=1, max_length=255)
    position: list[float] = Field(min_length=3, max_length=3)


StructureTypeLiteral = Literal[
    "bridge", "flyover", "interchange", "road", "railway", "tunnel",
    "pipeline", "culvert", "retaining_wall", "building", "dam",
    "wastewater", "substation", "solar_farm",
]


class PrepareDesignBrief(Strict):
    intent: StructureGenerationIntent | None = None
    project_id: int | None = Field(default=None, gt=0)
    structure_type: StructureTypeLiteral | None = None
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool = True
    include_lighting: bool = True
    massing_style: Literal[
        "rectangular", "podium_tower", "l_shape", "courtyard", "pavilion",
        "stepped_terrace", "atrium_twin", "cantilever_overhang",
    ] | None = None
    roof_style: Literal["flat", "gable", "hip", "barrel_vault", "sawtooth", "dome", "cantilever_canopy"] | None = None
    facade_style: Literal["mixed", "curtain_wall", "punched_masonry", "louvered_brise_soleil", "precast_ribbed", "composite_cladding", "open_colonnade"] | None = None
    structural_system: Literal["rcc_moment_frame", "steel_moment_frame", "composite_steel_rcc", "diagrid_braced", "timber_glulam", "peb_truss", "masonry_bearing"] | None = None
    include_mepf: bool | None = None
    include_basement: bool | None = None
    include_balconies: bool | None = None
    include_helipad: bool | None = None
    include_solar_canopy: bool | None = None
    site_bearing_deg: float | None = Field(default=None, ge=-360, le=360)
    prompt_notes: str = Field(default="", max_length=800)
    custom_modules: list[dict[str, Any]] | None = None


class GenerateDesign(Strict):
    intent: StructureGenerationIntent | None = None
    project_id: int | None = Field(default=None, gt=0)
    structure_type: StructureTypeLiteral | None = None
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    scenario_name: str = Field(default="AI 3D Concept", min_length=1, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    width_m: float | None = Field(default=None, ge=4, le=500)
    depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool = True
    include_lighting: bool = True
    avoid_crossing_stations: bool = True
    massing_style: Literal[
        "rectangular", "podium_tower", "l_shape", "courtyard", "pavilion",
        "stepped_terrace", "atrium_twin", "cantilever_overhang",
    ] | None = None
    roof_style: Literal["flat", "gable", "hip", "barrel_vault", "sawtooth", "dome", "cantilever_canopy"] | None = None
    facade_style: Literal["mixed", "curtain_wall", "punched_masonry", "louvered_brise_soleil", "precast_ribbed", "composite_cladding", "open_colonnade"] | None = None
    structural_system: Literal["rcc_moment_frame", "steel_moment_frame", "composite_steel_rcc", "diagrid_braced", "timber_glulam", "peb_truss", "masonry_bearing"] | None = None
    include_mepf: bool | None = None
    include_basement: bool | None = None
    include_balconies: bool | None = None
    include_helipad: bool | None = None
    include_solar_canopy: bool | None = None
    site_bearing_deg: float | None = Field(default=None, ge=-360, le=360)
    prompt_notes: str = Field(default="", max_length=2000)
    custom_modules: list[dict[str, Any]] | None = None
    design_spec: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class InspectModel(Strict):
    project_id: int | None = Field(default=None, gt=0)


class EditModel(Strict):
    intent: StructureGenerationIntent | None = None
    project_id: int | None = Field(default=None, gt=0)
    action: Literal["fix_issues", "update_parameters", "edit_component"] = "fix_issues"
    archetype: ArchetypeLiteral | None = None
    foundation_type: FoundationLiteral | None = None
    superstructure_system: str | None = Field(default=None, max_length=120)
    roof_or_deck_type: str | None = Field(default=None, max_length=120)
    deck_width_m: float | None = Field(default=None, ge=2, le=100)
    clearance_m: float | None = Field(default=None, ge=0, le=120)
    pier_spacing_m: float | None = Field(default=None, ge=4, le=400)
    girder_count: int | None = Field(default=None, ge=1, le=16)
    floors: int | None = Field(default=None, ge=1, le=60)
    span_count: int | None = Field(default=None, ge=1, le=80)
    building_width_m: float | None = Field(default=None, ge=4, le=500)
    building_depth_m: float | None = Field(default=None, ge=4, le=500)
    bay_spacing_m: float | None = Field(default=None, ge=2, le=30)
    floor_height_m: float | None = Field(default=None, ge=2.2, le=12)
    include_rebar_detail: bool | None = None
    include_lighting: bool | None = None
    component_id: str | None = Field(default=None, min_length=1, max_length=255)
    position: list[float] | None = Field(default=None, min_length=3, max_length=3)
    size: list[float] | None = Field(default=None, min_length=3, max_length=3)
    fix_summary: str = Field(default="", max_length=800)
    massing_style: Literal[
        "rectangular", "podium_tower", "l_shape", "courtyard", "pavilion",
        "stepped_terrace", "atrium_twin", "cantilever_overhang",
    ] | None = None
    roof_style: Literal["flat", "gable", "hip", "barrel_vault", "sawtooth", "dome", "cantilever_canopy"] | None = None
    facade_style: Literal["mixed", "curtain_wall", "punched_masonry", "louvered_brise_soleil", "precast_ribbed", "composite_cladding", "open_colonnade"] | None = None
    structural_system: Literal["rcc_moment_frame", "steel_moment_frame", "composite_steel_rcc", "diagrid_braced", "timber_glulam", "peb_truss", "masonry_bearing"] | None = None
    include_mepf: bool | None = None
    custom_modules: list[dict[str, Any]] | None = None
    design_spec: dict[str, Any] | None = None


class AnalyzeSiteContext(Strict):
    project_id: int | None = Field(default=None, gt=0)
    buffer_m: float = Field(default=250.0, ge=50, le=2000)


class PlanEarthworksGrading(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_elevation_m: float | None = None
    pad_width_m: float | None = Field(default=None, ge=3, le=200)


class RunStructuralCheck(Strict):
    project_id: int | None = Field(default=None, gt=0)
    live_load_kpa: float = Field(default=12.0, gt=0.5, le=100.0)
    soil_bearing_kpa: float = Field(default=250.0, gt=25.0, le=2000.0)


class CompareScenarios(Strict):
    project_id: int | None = Field(default=None, gt=0)
    scenario_a_id: int | None = Field(default=None, gt=0)
    scenario_b_id: int | None = Field(default=None, gt=0)


class ExploreArchitectureOptions(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_floors: int = Field(default=6, ge=1, le=40)
    program: str = Field(default="mixed-use commercial", max_length=120)


class ZoneBounds(Strict):
    min_x: float | None = Field(default=None, ge=-10000, le=10000)
    max_x: float | None = Field(default=None, ge=-10000, le=10000)
    min_y: float | None = Field(default=None, ge=-10000, le=10000)
    max_y: float | None = Field(default=None, ge=-10000, le=10000)
    min_z: float | None = Field(default=None, ge=-1000, le=5000)
    max_z: float | None = Field(default=None, ge=-1000, le=5000)


class PatchSelectedZone(Strict):
    project_id: int | None = Field(default=None, gt=0)
    component_ids: list[str] | None = Field(default=None, max_length=100)
    use_current_selection: bool = False
    category: str | None = Field(default=None, max_length=60)
    name_contains: str | None = Field(default=None, max_length=80)
    zone_bounds: ZoneBounds | None = None
    translate_m: list[float] | None = Field(default=None, min_length=3, max_length=3)
    scale_size: list[float] | None = Field(default=None, min_length=3, max_length=3)
    set_size_m: list[float] | None = Field(default=None, min_length=3, max_length=3)
    set_color: str | None = Field(default=None, pattern=r'^#[0-9a-fA-F]{6}$')
    set_material_name: str | None = Field(default=None, max_length=80)
    set_visibility: bool | None = None
    delete_matched: bool = False
    patch_summary: str = Field(default="", max_length=400)


class AddLocalCivilFeature(Strict):
    project_id: int | None = Field(default=None, gt=0)
    feature_type: Literal[
        "retaining_wall",
        "pedestrian_ramp",
        "box_culvert",
        "pier_bent",
        "canopy_shelter",
        "stair_tower",
        "drainage_channel",
        "solar_canopy",
    ]
    position: list[float] = Field(min_length=3, max_length=3)
    length_m: float = Field(default=16.0, ge=2.0, le=300.0)
    width_m: float = Field(default=4.0, ge=0.8, le=80.0)
    height_m: float = Field(default=4.5, ge=0.5, le=80.0)
    yaw_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    label: str = Field(default="", max_length=80)


class VerifyAndRepairModel(Strict):
    project_id: int | None = Field(default=None, gt=0)
    live_load_kpa: float = Field(default=12.0, ge=1.0, le=80.0)
    soil_bearing_kpa: float = Field(default=250.0, ge=50.0, le=2000.0)
    auto_repair: bool = False


class GenerateSiteTradeoffs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    structure_focus: str | None = Field(default=None, max_length=60)
    deck_width_m: float | None = Field(default=None, ge=3.5, le=45.0)
    floors: int | None = Field(default=None, ge=1, le=60)
    priority: Literal[
        "balanced",
        "lowest_cost",
        "greater_capacity",
        "easier_construction",
        "lowest_carbon",
        "fastest_schedule",
    ] = "balanced"
    min_aisle_width_m: float | None = Field(default=None, gt=0.0, le=50.0)
    immutable_constraints: dict[str, Any] | None = None
    rate_overrides: dict[str, float | None] | None = None
    shortlist_option_ids: list[str] | None = Field(default=None, max_length=20)
    include_all_headings: bool = True

    @field_validator("immutable_constraints", "rate_overrides", mode="after")
    @classmethod
    def _validate_tradeoff_dicts_finite(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        return _reject_non_finite_nested(v, "GenerateSiteTradeoffs")


class AuditReinforcement(Strict):
    project_id: int | None = Field(default=None, gt=0)
    code_profile_id: Literal[
        "IN_IS456_2000_IS13920_2016",
        "US_ACI318_25_CRSI_31",
        "UK_BS_EN1992_BS8666_2020",
        "EU_EN1992_ISO3766_2003",
    ] = "IN_IS456_2000_IS13920_2016"
    seismic_zone: str = Field(default="III", max_length=16)
    exposure_class: Literal["mild", "moderate", "severe", "very_severe", "extreme", "against_earth"] = "moderate"
    max_aggregate_mm: float = Field(default=20.0, ge=10.0, le=50.0)
    vibrator_needle_mm: float = Field(default=50.0, ge=25.0, le=100.0)


class SearchUniversalLibrary(Strict):
    query: str = Field(default="", max_length=200)
    queries: list[str] | None = Field(
        default=None,
        max_length=8,
        description="Optional batch of up to 8 lookup queries executed in one round (preferred over multiple calls).",
    )
    domain: Literal[
        "all",
        "hardware",
        "detailing",
        "geotech",
        "structural",
        "arch",
        "mep",
        "transport",
        "special_infra",
        "temp_works",
    ] = "all"
    limit: int = Field(default=20, ge=1, le=50)
    compact: bool = Field(default=True)


class InsertUniversalComponent(Strict):
    project_id: int | None = Field(default=None, gt=0)
    catalog_id: str = Field(min_length=2, max_length=80)
    variant_id: str | None = Field(default=None, max_length=80)
    position_m: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    rotation_deg: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    centerline_m: list[list[float]] | None = None
    custom_dimensions: dict[str, Any] | None = None
    host_component_id: str | None = Field(default=None, max_length=128)
    assembly_id: str | None = Field(default=None, max_length=128)
    bar_mark: str | None = Field(default=None, max_length=40)
    shape_code: str | None = Field(default=None, max_length=24)
    cover_m: float | None = Field(default=None, ge=0.01, le=0.2)
    code_profile_id: Literal[
        "IN_IS456_2000_IS13920_2016",
        "US_ACI318_25_CRSI_31",
        "UK_BS_EN1992_BS8666_2020",
        "EU_EN1992_ISO3766_2003",
    ] | None = None
    count: int = Field(default=1, ge=1, le=500)
    array_count: int = Field(default=1, ge=1, le=24)
    array_step_m: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    summary: str = Field(default="", max_length=300)


class ExplodeRebarCage(Strict):
    project_id: int | None = Field(default=None, gt=0)
    member_component_id: str = Field(min_length=1, max_length=160)


class PlanComponentMapping(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    role: str = Field(min_length=1, max_length=120)
    catalog_id: str = Field(min_length=2, max_length=80)
    variant_id: str | None = Field(default=None, max_length=80)
    rationale: str = Field(default="", max_length=400)

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        cleaned = {str(k).strip(): v for k, v in data.items() if str(k).strip()}
        cid = (
            cleaned.get("catalog_id")
            or cleaned.get("sku")
            or cleaned.get("component_id")
            or cleaned.get("part_id")
            or cleaned.get("id")
        )
        role = (
            cleaned.get("role")
            or cleaned.get("name")
            or cleaned.get("element")
            or cleaned.get("member")
            or cleaned.get("function")
            or (str(cid) if cid else "")
        )
        vid = cleaned.get("variant_id") or cleaned.get("variant")
        rat = (
            cleaned.get("rationale")
            or cleaned.get("notes")
            or cleaned.get("reason")
            or cleaned.get("description")
            or cleaned.get("usage")
            or ""
        )
        known = {
            "catalog_id", "sku", "component_id", "part_id", "id",
            "role", "name", "element", "member", "function",
            "variant_id", "variant",
            "rationale", "notes", "reason", "description", "usage",
        }
        extras = [
            f"{k}={v}"
            for k, v in cleaned.items()
            if k not in known and v not in (None, "")
        ]
        rat_text = str(rat).strip()
        if extras:
            suffix = ", ".join(extras[:3])
            rat_text = f"{rat_text} ({suffix})".strip() if rat_text else suffix
        return {
            "role": str(role).strip()[:120],
            "catalog_id": str(cid or "").strip()[:80],
            "variant_id": (str(vid).strip()[:80] if vid not in (None, "") else None),
            "rationale": rat_text[:400],
        }


def _truncate_at_boundary(text: str, limit: int) -> str:
    """Truncate cleanly at the nearest sentence or word boundary with ellipsis, never mid-word."""
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    cutoff = limit - 1
    head = text[:cutoff]
    min_keep = cutoff // 2
    best_sentence = -1
    for sep in (". ", "! ", "? ", ".\n", "; "):
        pos = head.rfind(sep)
        if pos >= min_keep:
            best_sentence = max(best_sentence, pos + (1 if sep[0] in ".!?" else 0))
    if best_sentence >= min_keep:
        return head[:best_sentence].rstrip() + "…"
    last_space = head.rfind(" ")
    if last_space >= min_keep:
        return head[:last_space].rstrip(" ,;:-") + "…"
    return head.rstrip() + "…"


class ClarificationQuestionItem(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=40)
    question: str = Field(min_length=4, max_length=280)
    why_it_matters: str | None = Field(default=None, max_length=240)
    options: list[str] = Field(min_length=2, max_length=5)
    recommended_index: int = Field(default=0, ge=0, le=4)
    allow_multiple: bool = False


class AskEngineeringClarification(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    project_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=3, max_length=160)
    context_summary: str = Field(min_length=6, max_length=900)
    detected_ambiguities: list[str] = Field(default_factory=list, max_length=8)
    questions: list[ClarificationQuestionItem] = Field(min_length=1, max_length=4)
    next_action_after_answers: Literal["propose_engineering_plan", "generate_3d_directly"] = "propose_engineering_plan"


class PlannedProjectZone(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    zone_id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=2, max_length=160)
    engine: Literal["master_structure", "universal_blueprint"] = "master_structure"
    registry_or_assembly_hint: str = Field(default="", max_length=140)
    dimensions_summary: str = Field(default="", max_length=200)
    origin_offset_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    role_in_project: str = Field(default="", max_length=240)


class ProposeEngineeringPlan(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    project_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=2, max_length=200)
    project_brief: str = Field(min_length=4, max_length=4000)
    complexity_tier: Literal["standard", "complex_bespoke", "extreme_mega_project"] = "complex_bespoke"
    execution_engine: Literal["master_structure", "universal_blueprint", "federated_mega_project"] = "universal_blueprint"
    master_registry_hint: str | None = Field(default=None, max_length=120)
    zones: list[PlannedProjectZone] = Field(default_factory=list, max_length=12)
    morphology_decomposition: list[str] = Field(min_length=1, max_length=24)
    structural_system: str = Field(min_length=2, max_length=1000)
    load_path: list[str] = Field(min_length=1, max_length=16)
    universal_components: list[PlanComponentMapping] = Field(min_length=1, max_length=40)
    design_code: str = Field(default="IS 456 / IS 800", min_length=2, max_length=120)
    load_cases: list[str] = Field(
        default_factory=lambda: [
            "ULS-1 (1.5 DL + 1.5 LL)",
            "ULS-2 (1.2 DL + 1.2 LL + 1.2 WL)",
            "ULS-3 (1.2 DL + 1.2 LL + 1.2 EQ)",
            "ULS-4 (0.9 DL + 1.5 WL_uplift)",
            "SLS-1 (1.0 DL + 1.0 LL)",
            "SLS-2 (1.0 DL + 1.0 WL)",
        ],
        min_length=1,
        max_length=16,
    )
    assumptions_and_unknowns: list[str] = Field(default_factory=list, max_length=20)
    verification_criteria: list[str] = Field(
        default_factory=lambda: [
            "Global 3D equilibrium residual < 0.01 kN & < 0.01 kNm",
            "All primary structural member DCR <= 1.0 (strength, buckling & shear)",
            "SLS deflection within span/250..360 and lateral drift <= H/400",
            "Footing bearing pressure <= SBC and zero soil tension under ULS-4 uplift",
            "Global stability FS_overturning >= 1.5 and FS_sliding >= 1.5",
            "RCC rebar cover, clear spacing, and BBS release checks pass",
        ],
        min_length=1,
        max_length=16,
    )
    approve_prompt: str = Field(default="", max_length=1200)

    @model_validator(mode="before")
    @classmethod
    def _normalize_plan_inputs(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        cleaned = {str(k).strip(): v for k, v in data.items() if str(k).strip()}
        if "project_brief" not in cleaned and isinstance(cleaned.get("brief"), str):
            cleaned["project_brief"] = cleaned["brief"]
        if isinstance(cleaned.get("morphology_decomposition"), str):
            cleaned["morphology_decomposition"] = [
                line.strip(" -•\t") for line in cleaned["morphology_decomposition"].splitlines() if line.strip()
            ][:24] or [cleaned["morphology_decomposition"][:300]]
        if isinstance(cleaned.get("load_path"), str):
            cleaned["load_path"] = [
                seg.strip() for seg in cleaned["load_path"].replace("->", "→").split("→") if seg.strip()
            ][:16] or [cleaned["load_path"][:200]]
        for txt_field, lim in (("title", 200), ("project_brief", 4000), ("structural_system", 1000), ("design_code", 120), ("approve_prompt", 1200)):
            if isinstance(cleaned.get(txt_field), str) and len(cleaned[txt_field]) > lim:
                cleaned[txt_field] = _truncate_at_boundary(cleaned[txt_field], lim)
        return cleaned


_BLUEPRINT_FIELD_DESC = (
    "UniversalStructureBlueprint JSON object with EXACT keys: {title, concept_summary, structural_system, "
    "design_code:'IS 456 / IS 800'|'ACI 318 / AISC 360'|'Eurocode 2 / Eurocode 3'|'Eurocode 5', "
    "soil_bearing_kpa:200.0, soil_bearing_source:'ASSUMED_GEOTECH_DEFAULT'|'USER_GEOTECH_REPORT', "
    "wind_speed_m_s:39.0, seismic_zone_factor:0.16, "
    "parametric_assemblies?:[{id, kind:'ribbed_arch_shell'|'portal_atrium_ring'|'space_frame_skylight'|"
    "'cantilever_tail_spine'|'battered_pier_foundation'|'mezzanine_deck'|'custom_curved_member'|"
    "'portal_frame_hall'|'moment_frame_grid'|'core_tower_box'|'raked_seating_tier', "
    "label?, origin_m?:[x,y,z], length_m?, width_m?, height_m?, springing_z_m?, elevation_z_m?, "
    "plan_shape?:'ovoid'|'elliptical'|'rectangular', arch_profile?:'parabolic'|'catenary'|'circular', "
    "rib_count?, arch_segments?, crown_profile_taper?, ovoid_end_taper?, alternate_glazing_strips?, "
    "include_lower_glazing?, include_x_bracing?, include_floor_slab?, station_x_m?, radius_m?, mullion_count?, "
    "mirrored_pair?, offset_y_m?, base_length_m?, base_width_m?, base_z_m?, apex_z_m?, "
    "root_x_m?, cantilever_length_m?, direction_x?:1|-1, root_z_m?, tip_z_m?, root_width_m?, tip_width_m?, "
    "top_z_m?, batter_out_m?, foundation_kind?:'auto'|'pad'|'pile_cap', bays_x?, bays_y?, "
    "start_xyz_m?:[x,y,z], end_xyz_m?:[x,y,z], mid_xyz_m?:[x,y,z], rise_m?, segments?, "
    "bay_spacing_m?, floors?, storey_height_m?, eave_height_m?, ridge_rise_m?, tier_count?, tier_rise_m?, tier_depth_m?, "
    "catalog_id?, variant_id?, secondary_catalog_id?, secondary_variant_id?}], "
    "nodes?:[{id, xyz_m:[x,y,z], restraint:'none'|'fixed'|'pinned'|'roller_x'|'roller_y'|'roller_z', "
    "point_load_kn?:[Fx,Fy,Fz], live_point_load_kn?:[Fx,Fy,Fz], wind_point_load_kn?:[Fx,Fy,Fz]}], "
    "members?:[{id, node_i, node_j, role:'column'|'beam'|'arch_rib'|'brace'|'chord'|'diagrid'|'cantilever'|'cable'|'tie_beam'|'strut'|'pile', "
    "catalog_id, variant_id, curve_type?:'straight'|'parabolic_arch'|'catenary_arch'|'cubic_bezier', "
    "curve_rise_m?:number, curve_control_pts_m?:[[x,y,z]], end_release_i?:'fixed'|'pinned', end_release_j?:'fixed'|'pinned', "
    "load_udl_kn_m?:number, live_udl_kn_m?:number}], "
    "surfaces?:[{id, kind:'thin_shell'|'folded_plate'|'slab'|'glazing_curtain'|'cladding'|'tensile_membrane'|'clt_deck', "
    "catalog_id?:'arch_roofing_waterproof'|'arch_curtain_wall'|'arch_cladding_louvers'|'str_rcc_slab', "
    "boundary_node_ids?:[node_id,...], grid_xyz_m?:[[[x,y,z],...]], "
    "support_node_ids?:[node_id,...], thickness_mm?:120.0, curvature_rise_m?:0.0, dead_load_kn_m2?:0.0, live_load_kn_m2?:1.5, wind_pressure_kn_m2?:0.8}], "
    "subsystems?:{auto_foundations:true, foundation_system:'auto'|'pad'|'pile_cap'|'raft', "
    "uplift_mitigation:'tension_piles'|'counterweight_ballast', auto_grade_tie_beams:true, auto_connections:true, auto_rebar_cages:true}}. "
    "Verified catalog IDs: str_steel_hollow_section, str_steel_i_section, str_steel_purlin_spaceframe, str_steel_peb_tapered, "
    "str_rcc_column, str_rcc_beam, str_rcc_slab, arch_curtain_wall, arch_roofing_waterproof, arch_cladding_louvers."
)


class RecordDrawingBrief(Strict):
    project_id: int | None = Field(default=None, gt=0)
    brief: dict[str, Any] = Field(
        description=(
            "DrawingInterpretationBrief JSON: {drawing_ref?, project_title, structural_typology, "
            "footprint_shape:'ovoid'|'elliptical'|'rectangular'|'circular'|'polygonal'|'irregular', "
            "dimensions_m?:{length_m?, width_m?, ridge_height_m?, eave_height_m?, mezzanine_height_m?, bay_spacing_m?, cantilever_length_m?}, "
            "architectural_features:[str], structural_system?, foundation_system?:'auto'|'pad'|'pile_cap'|'raft', "
            "design_codes?:[str], schedule_items?:[{sku_or_label, catalog_id?, quantity?, material_or_grade?}], "
            "dimension_confidence?:'DRAWING_ANNOTATED'|'MIXED'|'CONCEPT_ASSUMPTION', assumptions?:[str]}."
        )
    )

    @field_validator("brief")
    @classmethod
    def _validate_brief(cls, value: dict[str, Any]) -> dict[str, Any]:
        cleaned = dict(value) if isinstance(value, dict) else value
        if isinstance(cleaned, dict):
            for txt_field, lim in (
                ("drawing_ref", 80),
                ("project_title", 160),
                ("structural_typology", 300),
                ("structural_system", 450),
            ):
                if isinstance(cleaned.get(txt_field), str) and len(cleaned[txt_field]) > lim:
                    cleaned[txt_field] = _truncate_at_boundary(cleaned[txt_field], lim)
        return DrawingInterpretationBrief.model_validate(cleaned).model_dump(mode="json")


class PlanBespokeProject(Strict):
    project_id: int | None = Field(default=None, gt=0)
    brief: str = Field(min_length=2, max_length=2000)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    span_m: float | None = Field(default=None, gt=1.0, le=500.0)
    width_m: float | None = Field(default=None, gt=1.0, le=500.0)
    height_m: float | None = Field(default=None, gt=1.5, le=200.0)
    floors: int | None = Field(default=None, ge=1, le=60)
    cantilever_m: float | None = Field(default=None, gt=0.5, le=100.0)
    soil_bearing_kpa: float | None = Field(default=None, gt=10.0, le=5000.0)
    wind_speed_ms: float | None = Field(default=None, gt=5.0, le=120.0)
    seismic_zone_factor: float | None = Field(default=None, gt=0.0, le=0.50)
    allow_assumed_envelope: bool = False
    compile_preview: bool = False


class SimulateUniversalBlueprint(Strict):
    project_id: int | None = Field(default=None, gt=0)
    blueprint: dict[str, Any] = Field(description=_BLUEPRINT_FIELD_DESC)
    bespoke_plan: dict[str, Any] | None = None
    max_auto_size_iterations: int = Field(default=4, ge=1, le=4)
    include_member_self_weight: bool = True
    include_environmental_loads: bool = True
    compile_subsystems: bool = True

    @field_validator("blueprint")
    @classmethod
    def _validate_blueprint(cls, value: dict[str, Any]) -> dict[str, Any]:
        dumped = UniversalStructureBlueprint.model_validate(value).model_dump(mode="json")
        if isinstance(value, dict) and "detailing" not in value:
            dumped.pop("detailing", None)
        return dumped


class SynthesizeUniversalStructure(Strict):
    project_id: int | None = Field(default=None, gt=0)
    scenario_name: str = Field(default="Universal Blueprint Structure", min_length=1, max_length=120)
    blueprint: dict[str, Any] = Field(description=_BLUEPRINT_FIELD_DESC)
    bespoke_plan: dict[str, Any] | None = None
    verification_digest: str | None = Field(default=None, min_length=16, max_length=128)
    max_auto_size_iterations: int = Field(default=4, ge=1, le=4)
    include_member_self_weight: bool = True
    include_environmental_loads: bool = True
    compile_subsystems: bool = True
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("blueprint")
    @classmethod
    def _validate_blueprint(cls, value: dict[str, Any]) -> dict[str, Any]:
        dumped = UniversalStructureBlueprint.model_validate(value).model_dump(mode="json")
        if isinstance(value, dict) and "detailing" not in value:
            dumped.pop("detailing", None)
        return dumped


class BuildMasterStructure(Strict):
    project_id: int | None = Field(default=None, gt=0)
    brief_text: str = Field(default="", max_length=2000)
    intent: StructureGenerationIntent | None = None
    registry_id: str | None = Field(default=None, max_length=40)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    soil_bearing_kpa: float | None = Field(default=None, gt=10.0, le=5000.0)
    wind_speed_ms: float | None = Field(default=None, gt=5.0, le=120.0)
    seismic_zone: str | None = Field(default=None, max_length=40)
    floors: int | None = Field(default=None, ge=1, le=120)
    span_m: float | None = Field(default=None, ge=2.0, le=1200.0)
    width_m: float | None = Field(default=None, ge=4.0, le=500.0)
    depth_m: float | None = Field(default=None, ge=4.0, le=500.0)
    length_m: float | None = Field(default=None, ge=2.0, le=5000.0)
    height_m: float | None = Field(default=None, ge=2.0, le=400.0)
    foundation_type: FoundationLiteral | None = None
    massing_style: Literal[
        "rectangular", "podium_tower", "l_shape", "courtyard", "pavilion",
        "stepped_terrace", "atrium_twin", "cantilever_overhang",
    ] | None = None
    roof_style: Literal["flat", "gable", "hip", "barrel_vault", "sawtooth", "dome", "cantilever_canopy"] | None = None
    facade_style: Literal["mixed", "curtain_wall", "punched_masonry", "louvered_brise_soleil", "precast_ribbed", "composite_cladding", "open_colonnade"] | None = None
    structural_system: Literal["rcc_moment_frame", "steel_moment_frame", "composite_steel_rcc", "diagrid_braced", "timber_glulam", "peb_truss", "masonry_bearing"] | None = None
    include_mepf: bool | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class ComposeMegaProject(Strict):
    project_id: int | None = Field(default=None, gt=0)
    spec: dict[str, Any] = Field(
        description=(
            "MegaProjectSpec JSON: {project_title, project_summary?, jurisdiction?:'IN'|'US'|'EU'|'UK', "
            "soil_bearing_kpa?:200.0, wind_speed_ms?:39.0, seismic_zone?:'III', auto_separate_overlapping_zones?:true, "
            "zones:[{zone_id, title, kind:'master_structure'|'universal_blueprint', registry_id?:'<valid catalog ID or omit>', "
            "brief_text?:'', params?:{span_length_m?, length_m?, width_m?, deck_width_m?, floors?, height_m?}, "
            "blueprint?:UniversalStructureBlueprint, origin_m?:[x,y,z], yaw_deg?:0.0, allow_overlap_with_zone_ids?:[]}]}"
        )
    )

    @field_validator("spec", mode="before")
    @classmethod
    def _diagnose_mega_spec_typos(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        import difflib

        spec_allowed = (
            "project_title",
            "project_summary",
            "jurisdiction",
            "soil_bearing_kpa",
            "wind_speed_ms",
            "seismic_zone",
            "auto_separate_overlapping_zones",
            "zones",
        )
        zone_allowed = (
            "zone_id",
            "title",
            "kind",
            "registry_id",
            "brief_text",
            "params",
            "blueprint",
            "origin_m",
            "yaw_deg",
            "allow_overlap_with_zone_ids",
        )
        known_aliases = {"zym_deg": "yaw_deg", "rotation_deg": "yaw_deg", "rot_z": "yaw_deg"}
        bad_spec = [k for k in value.keys() if k not in spec_allowed]
        if bad_spec:
            k = bad_spec[0]
            hint = known_aliases.get(k) or (difflib.get_close_matches(k, spec_allowed, n=1, cutoff=0.5) or [None])[0]
            msg = f"Unknown spec field '{k}'." + (f" Use '{hint}'." if hint else f" Allowed: {', '.join(spec_allowed)}.")
            raise ValueError(msg)
        zones = value.get("zones")
        if isinstance(zones, list):
            for idx, z in enumerate(zones):
                if not isinstance(z, dict):
                    continue
                bad_z = [k for k in z.keys() if k not in zone_allowed]
                if bad_z:
                    k = bad_z[0]
                    hint = known_aliases.get(k) or (difflib.get_close_matches(k, zone_allowed, n=1, cutoff=0.5) or [None])[0]
                    msg = f"Unknown field '{k}' in spec.zones[{idx}]." + (
                        f" Use '{hint}'." if hint else f" Allowed: {', '.join(zone_allowed)}."
                    )
                    raise ValueError(msg)
        return value

    @field_validator("spec")
    @classmethod
    def _validate_mega_spec(cls, value: dict[str, Any]) -> dict[str, Any]:
        from app.services.design.mega_project_composer import MegaProjectSpec

        return MegaProjectSpec.model_validate(value).model_dump(mode="json")


class CreateProjectTool(Strict):
    name: str = Field(min_length=1, max_length=255)
    project_type: StructureTypeLiteral | Literal["unclassified"] = "building"
    units: Literal["metric", "metric_mt", "si", "imperial", "ft_in", "us_customary", "indian"] = "metric"
    location_name: str = Field(default="", max_length=500)
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    boundary_geojson: dict[str, Any] | None = None
    alignment_geojson: dict[str, Any] | None = None
    crs: str | None = Field(default=None, max_length=40)
    engineering_crs_epsg: int | None = Field(default=None, ge=1000, le=999999)
    vertical_datum: str = Field(default="MSL (Survey of India)", max_length=120)
    code_profile_id: Literal[
        "IN_IS456_2000_IS13920_2016",
        "US_ACI318_25_CRSI_31",
        "UK_BS_EN1992_BS8666_2020",
        "EU_EN1992_ISO3766_2003",
    ] = "IN_IS456_2000_IS13920_2016"
    originator: str = Field(default="STRV", min_length=2, max_length=12)


class RunBimQaGateTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    strict_catalog_identity: bool = True
    check_connectivity: bool = True
    check_clashes: bool = True
    check_rebar: bool = True
    check_4d: bool = True
    require_verified_evidence: bool = False


class ValidateIfcIdsTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    schema_version: Literal["auto", "IFC4", "IFC4X3"] = "auto"
    ids_path: str | None = Field(default=None, max_length=300)


class AuditBimCoordinationTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    hard_tolerance_mm: float = Field(default=10.0, ge=0.0, le=500.0)
    clearance_mm: float = Field(default=45.0, ge=0.0, le=2000.0)


class EvaluateCdeStatusTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_state: Literal["WIP", "Shared", "Submitted", "Published", "Archived"] = "Shared"
    suitability_code: str = Field(default="S1", min_length=2, max_length=8)
    open_comments: list[dict[str, Any]] | None = None
    exceptions: list[dict[str, Any]] | None = None


class SetViewportResolutionTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    resolution: Literal["simplified", "standard", "detailed"]


class ApplyAutonomousSelfFixTool(Strict):
    project_id: int | None = Field(default=None, gt=0)
    findings: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    target_codes: list[str] = Field(default_factory=list, max_length=50)
    fix_summary: str = Field(default="", max_length=800)
    attempt: int = Field(default=1, ge=1, le=4)
    blueprint: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional UniversalStructureBlueprint to remediate BEFORE any saved revision exists (pre-save): "
            "fixes singular mechanisms and pre-save BIM QA clashes, re-verifies, and returns remediatedBlueprint "
            "for synthesize_universal_structure."
        ),
    )


class DesignSteelStructure(Strict):
    project_id: int | None = Field(default=None, gt=0)
    prompt: str = Field(default="Steel warehouse", min_length=1, max_length=2000)
    city: str | None = Field(default=None, max_length=120)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    width_m: float | None = Field(default=None, ge=4.0, le=120.0)
    depth_m: float | None = Field(default=None, ge=6.0, le=300.0)
    eave_height_m: float | None = Field(default=None, ge=3.0, le=40.0)
    bay_spacing_m: float | None = Field(default=None, ge=3.0, le=18.0)
    roof_slope_deg: float | None = Field(default=None, ge=1.0, le=45.0)
    archetype: Literal["peb_warehouse", "arched_glazed_hall", "hybrid_frame", "crane_bay", "tubular_truss"] | None = None
    steel_grade: Literal["E250", "E300", "E350", "E410"] | None = None
    bolt_grade: Literal["4.6", "8.8", "10.9"] | None = None
    wind_speed_ms: float | None = Field(default=None, ge=25.0, le=70.0)
    seismic_zone: Literal["II", "III", "IV", "V"] | None = None
    soil_sbc_kpa: float | None = Field(default=None, ge=50.0, le=1000.0)
    confirmed_site_geotech: bool = False
    crane_capacity_t: float | None = Field(default=None, ge=0.0, le=100.0)
    enclosed: bool | None = None
    mezzanine: bool | None = None
    finish_tier: Literal["economy", "standard", "architectural", "heavy_industrial"] | None = None
    ask_clarification_if_needed: bool = True
    idempotency_key: str | None = Field(default=None, max_length=128)


def _reject_non_finite_nested(value: Any, path: str = "value") -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite float ({value!r}); NaN and Inf are forbidden.")
        return value
    if isinstance(value, dict):
        return {k: _reject_non_finite_nested(v, f"{path}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [_reject_non_finite_nested(v, f"{path}[{i}]") for i, v in enumerate(value)]
    if isinstance(value, tuple):
        return tuple(_reject_non_finite_nested(v, f"{path}[{i}]") for i, v in enumerate(value))
    return value


class DesignStudioArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    prompt: str = Field(default="", max_length=2000)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    parameters: dict[str, Any] = Field(default_factory=dict)
    attachment_ids: list[str] = Field(default_factory=list, max_length=20)
    target: Literal["working_model", "federated"] = "federated"
    ask_clarification_if_needed: bool = True
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("parameters", mode="after")
    @classmethod
    def _validate_parameters_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _reject_non_finite_nested(v, "parameters")


class SwitchActiveStudioArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"]
    viewport_mode: Literal["cad3d", "cesium", "split_2d_3d", "canvas_2d"] | None = None


class PropagateCrossDisciplineArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    trigger_node: str = Field(min_length=1, max_length=120)
    recalculate: bool = True


class GenerateStudio2DSheetArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"]
    view_kind: str = Field(default="plan", max_length=48)
    storey_index: int = Field(default=0, ge=0, le=80)


class PipelineStateArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)


class DraftProjectConceptArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=200)
    summary: str = ""
    datum_elevation_m: float = 0.0
    soil_sbc_kpa: float = Field(default=200.0, gt=0.0)
    soil_source: Literal["ASSUMED", "SITE_DATA"] = "ASSUMED"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    navigation_mode: Literal["zone_by_zone", "stage_by_stage"] = "zone_by_zone"
    zones: list[dict[str, Any]] = Field(default_factory=list)
    interfaces: list[dict[str, Any]] = Field(default_factory=list)
    command_id: str | None = None


class ApproveProjectConceptArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    note: str = ""
    command_id: str | None = None


class PreviewAndPlanPipelinePartArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    zone_id: str = Field(min_length=1, max_length=64)
    part_id: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)
    persist_plan: bool = True
    command_id: str | None = None


class ExecutePipelinePartArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    zone_id: str = Field(min_length=1, max_length=64)
    part_id: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)
    auto_run_stage_parts: bool = False
    command_id: str | None = None


class ApprovePipelinePartArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    zone_id: str = Field(min_length=1, max_length=64)
    part_id: str = Field(min_length=1, max_length=64)
    note: str = ""
    command_id: str | None = None


class UndoPipelinePartArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    target_revision_id: int | None = None
    target_command_id: str | None = None
    command_id: str | None = None


class Cad2dInspectDocumentArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"] = "architecture"
    sheet_id: str | None = Field(default=None, max_length=128)
    include_entities: bool = False
    run_topology_checks: bool = True
    max_egress_travel_m: float = Field(default=45.0, gt=1.0, le=500.0)


class Cad2dApplyCommandsArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"] = "architecture"
    ops: list[CadToolOpEnvelope] = Field(default_factory=list, max_length=64)
    command_lines: list[str] = Field(default_factory=list, max_length=64)
    layer: str = Field(default="0", min_length=1, max_length=64)
    sheet_id: str | None = Field(default=None, max_length=128)
    if_match: str | None = Field(default=None, max_length=160)
    command_id: str | None = Field(default=None, max_length=160)
    recompute_associativity: bool = True
    refresh_topology: bool = False
    summary: str = Field(default="", max_length=400)

    @field_validator("ops", mode="after")
    @classmethod
    def _validate_ops_finite(cls, v: list[CadToolOpEnvelope]) -> list[CadToolOpEnvelope]:
        for idx, item in enumerate(v):
            _reject_non_finite_nested(item.model_dump(mode="python"), f"ops[{idx}]")
        return v


class Cad2dCalibrateAndTraceUnderlayArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    underlay_id: str | None = Field(default=None, max_length=128)
    attachment_id: str | None = Field(default=None, max_length=128)
    src_x1: float | None = None
    src_y1: float | None = None
    src_x2: float | None = None
    src_y2: float | None = None
    dst_x1: float | None = None
    dst_y1: float | None = None
    dst_x2: float | None = None
    dst_y2: float | None = None
    trace_vectors: bool = True
    target_layer: str = Field(default="A-XREF", min_length=1, max_length=64)
    trace_as_walls: bool = False
    wall_thickness_m: float = Field(default=0.23, gt=0.02, le=2.0)
    max_traced_ops: int = Field(default=40, ge=1, le=200)
    if_match: str | None = Field(default=None, max_length=160)


class Cad2dManageSheetSetArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    action: Literal[
        "create",
        "update",
        "delete",
        "activate",
        "add_detail_callout",
        "add_section_marker",
        "list",
    ] = "create"
    sheet_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=256)
    view_kind: Literal["plan", "section", "elevation", "detail", "sheet_set"] = "plan"
    storey_index: int = Field(default=0, ge=0, le=80)
    paper_size: Literal["A0", "A1", "A2", "A3", "A4"] = "A3"
    orientation: Literal["landscape", "portrait"] = "landscape"
    scale_label: str = Field(default="1:100", max_length=24)
    plot_style: str = Field(default="monochrome.ctb", max_length=64)
    cde_state: Literal["WIP", "Shared", "Submitted", "Published", "Archived"] = "WIP"
    suitability_code: str = Field(default="S0", max_length=8)
    readiness_state: Literal[
        "CONCEPTUAL",
        "PRELIMINARY",
        "DETAILED",
        "COMPUTATIONALLY_VERIFIED",
        "PROFESSIONALLY_APPROVED",
    ] = "PRELIMINARY"
    callout_x: float | None = None
    callout_y: float | None = None
    callout_radius_m: float = Field(default=1.0, gt=0.0, le=50.0)
    callout_id: str | None = Field(default=None, max_length=40)
    target_sheet_id: str | None = Field(default=None, max_length=128)
    target_scale: str = Field(default="1:20", max_length=24)
    section_x1: float | None = None
    section_y1: float | None = None
    section_x2: float | None = None
    section_y2: float | None = None
    section_label: str = Field(default="A-A", max_length=32)
    view_direction: Literal["left", "right"] = "left"
    path_points: list[list[float]] = Field(default_factory=list, max_length=64)
    is_curved: bool = False
    pitch_deg: float = Field(default=90.0, ge=5.0, le=175.0)
    azimuth_deg: float | None = Field(default=None, ge=0.0, le=360.0)
    flipped: bool = False
    cut_depth_m: float = Field(default=25.0, gt=0.1, le=500.0)
    if_match: str | None = Field(default=None, max_length=160)


class Cad2dSliceSectionArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"] = "architecture"
    section_id: str = Field(default="sec-A-A", min_length=1, max_length=64)
    section_label: str = Field(default="A-A", min_length=1, max_length=32)
    sheet_id: str | None = Field(default=None, max_length=128)
    origin_xyz_m: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    azimuth_deg: float = Field(default=0.0, ge=0.0, le=360.0)
    pitch_deg: float = Field(default=90.0, ge=5.0, le=175.0)
    normal_3d: list[float] | None = Field(default=None, min_length=3, max_length=3)
    flipped: bool = False
    cut_depth_m: float = Field(default=25.0, gt=0.1, le=500.0)
    slice_thickness_m: float = Field(default=0.25, gt=0.01, le=10.0)
    path_points_xy: list[list[float]] = Field(default_factory=list, max_length=64)
    is_curved: bool = False
    spline_degree: int = Field(default=3, ge=1, le=5)
    scale_label: str = Field(default="1:100", max_length=24)
    components_override: list[dict[str, Any]] | None = None
    if_match: str | None = Field(default=None, max_length=160)


class Cad2dPreviewBimSyncArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)


class Cad2dExportAndPublishArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    format: Literal["dxf", "pdf", "svg", "zip", "png", "dwg", "fcstd"] = "pdf"
    sheet_id: str | None = Field(default=None, max_length=128)
    ctb_name: str | None = Field(default=None, max_length=64)
    publish_to_cde: bool = False


class Cad2dListEnginesArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)


class Cad2dDxfThreeWayMergeArgs(Strict):
    project_id: int | None = Field(default=None, gt=0)
    studio_id: Literal["architecture", "structural", "mepf", "civil"] = "architecture"
    incoming_dxf_text: str | None = None
    incoming_attachment_id: str | None = Field(default=None, max_length=128)
    base_dxf_text: str | None = None
    summary: str | None = Field(default=None, max_length=500)
    uncertain_entity_ids: list[str] = Field(default_factory=list, max_length=200)
    reference_only_entity_ids: list[str] = Field(default_factory=list, max_length=200)


REGISTRY = {
    'read_context': (Empty, 'Read saved project, selected objects, CAD sources and engineering evidence. Never executes analyses.'),
    'list_projects': (Empty, 'List up to 50 projects owned by the authenticated user.'),
    'read_quantities': (Empty, 'Read existing saved quantities and cost estimates; no recalculation.'),
    'read_capabilities': (Empty, 'Read authoritative supported-method and current/stale saved-result gates. Does not run analyses.'),
    'read_diagnostics': (Empty, 'Read existing runtime diagnostics with a bounded solver version-only probe; no numerical analysis or inference.'),
    'navigate': (Destination, 'Prepare a link to an existing website tool. Analysis, imports, exports and saving require manual review in that tool.'),
    'prepare_position_preview': (Transform, 'Prepare a visual position preview for one selected editable component, in East/North/Up metres. Does not apply or save. User must review Preview, Apply, then Save model in the existing editor.'),
    'analyze_site_context': (AnalyzeSiteContext, 'Analyze the project site before generating a 3D model: detects intersecting rivers/waterways, roads, railways, and buildings from OSM, samples ground elevation profile along the site, and provides terrain slope and earth-surface leveling recommendations.'),
    'plan_earthworks_grading': (PlanEarthworksGrading, 'Compute a conceptual earth-surface cut/fill leveling plan (balanced target elevation, estimated cut/fill m3, max cut/fill depth, and retaining wall/drainage notes) for site preparation before civil work.'),
    'prepare_design_brief': (PrepareDesignBrief, 'Synthesize site constraints and produce a Think-First Preliminary Engineering Design Brief + UniversalStructuralSpec (system choice, load path, foundation type, preliminary member sizing, and multi-layer plan) before generating 3D geometry.'),
    'generate_3d_model': (GenerateDesign, 'Generate a Think-First multi-layer 3D structural model (bridges, buildings, industrial truss sheds, culverts, retaining walls, tanks, roads, pipelines, or custom_parametric multi-module assemblies) with an embedded Preliminary Engineering Design Brief and UniversalStructuralSpec saved into the scenario & model revision.'),
    'inspect_3d_model': (InspectModel, 'Inspect the current saved 3D model geometry, layer counts, bounding box, embedded Engineering Design Brief, structural completeness, and detect geometric/alignment issues.'),
    'edit_3d_model': (EditModel, 'Fix detected 3D model issues, update structural parameters or archetype/foundation/superstructure system, or edit a specific component position/size directly.'),
    'run_structural_check': (RunStructuralCheck, 'Run preliminary engineering demand-vs-capacity checks (bending, shear, mid-span deflection, span-to-depth, approach slope grade, and bearing pressure) on the active 3D model revision.'),
    'audit_reinforcement': (AuditReinforcement, 'Audit reinforcement detailing, cover to outermost steel surface, 3D clear bar spacing, vibrator/aggregate access, mandrel bends, development/lap lengths, seismic confinement zones, and Bar Bending Schedule (BBS) release gates.'),
    'search_universal_library': (SearchUniversalLibrary, 'Search the Universal Component Library across all 9 domains (hardware, detailing, geotech, structural, arch, MEPF, transport, special_infra, temp_works) to resolve exact catalog_id and variant_id options. Pass queries=[...] (up to 8 queries) to look up everything in one single batched call.'),
    'insert_universal_component': (InsertUniversalComponent, 'Instantiate and insert 1..24 parametric Universal Component Library items (bolts, plates, L-bars, U-hairpins, cranked shear bars, seismic crossties, diamond/double stirrups, helical spirals, WWF mesh, steel sections, couplers, bar chairs, MEP, geotech, arch) into the saved 3D ModelRevision with full OpenCASCADE CAD, BIM, and quantity metadata.'),
    'explode_rebar_cage': (ExplodeRebarCage, 'Explode any batched beam, column, slab, wall, or footing rebar cage in the saved 3D ModelRevision into individually selectable and inspectable Universal `det.rebar.*` components (main bars, 90-deg hooks, 45-deg cranked bars, 135-deg stirrups, crossties, diamond ties, U-hairpins).'),
    'compare_scenarios': (CompareScenarios, 'Compare saved design scenarios and BOQ/cost estimates side-by-side (concrete, steel, rebar, excavation, cost, and timeline deltas).'),
    'explore_architecture_options': (ExploreArchitectureOptions, 'Deeply analyze the user selected parcel (roads, trees, neighboring buildings, slope, orientation) and return 4 tailored 3D architectural massing options (podium_tower, courtyard, l_shape, pavilion) with FAR, setbacks, and tree preservation notes.'),
    'patch_selected_zone': (PatchSelectedZone, 'Surgically edit specific selected components, a named part (e.g. pier_2, span_3, north facade), category, or ENU bounding box zone in the current saved 3D model without regenerating the rest of the structure. Supports translating, scaling, resizing, recoloring, hiding, or deleting matched elements.'),
    'add_local_civil_feature': (AddLocalCivilFeature, 'Surgically insert a detailed multi-component civil/structural assembly (retaining_wall, pedestrian_ramp, box_culvert, pier_bent, canopy_shelter, stair_tower, drainage_channel, or solar_canopy) at a specific ENU position and orientation in the existing 3D model without overwriting existing components.'),
    'verify_and_repair_3d_model': (VerifyAndRepairModel, 'Propose a preliminary check only. Repairs require a separate change proposal.'),
    'generate_site_tradeoffs': (GenerateSiteTradeoffs, 'Synthesize 3 tailored, site-fitted civil/structural design options side-by-side with conceptual Cost (Cr INR & USD), Concrete/Steel BOQ, Embodied Carbon (tCO2e), Construction Timeline (months), Site Fit Score, and 1-click 3D generation prompts ranked by priority (balanced, lowest_cost, lowest_carbon, or fastest_schedule).'),
    'record_drawing_brief': (RecordDrawingBrief, 'Extract and persist a structured DrawingInterpretationBrief (typology, media type, complexity, ambiguity level, detected multi-structure zones, labeled elevations/spans, architectural features, foundation type, design codes, and schedule SKUs) from an uploaded drawing or photograph. Zero DB writes.'),
    'ask_engineering_clarification': (AskEngineeringClarification, 'Present an interactive Clarification Card (1..4 multiple-choice questions with recommended defaults) when an uploaded photo/drawing, user prompt, or site parcel has genuine ambiguity (unscaled photo, multiple structures with unclear scope, or parcel overflow) BEFORE planning or generating 3D. Zero DB writes.'),
    'propose_engineering_plan': (ProposeEngineeringPlan, 'Emit a structured Engineering Plan Artifact card (project brief, complexity tier, execution engine, multi-zone breakdown, morphology decomposition, structural system & load path, Universal Component Library mapping, design code & load cases, assumptions/unknowns, verification criteria, and 1-click Approve Plan & Build 3D trigger) BEFORE synthesizing complex, bespoke, or extreme mega-scale 3D projects. Zero DB writes.'),
    'plan_bespoke_project': (PlanBespokeProject, 'Positive-admitted first-principles bespoke spatial/structural planner for novel non-standard geometries (curved shells, helical ramps, twisted diagrids, cable-stayed canopies, asymmetrical grids). Returns zone_decomposition, specialist_review_badges, FreeformRecipeSpec envelopes, plain-English clarifications, and a verifiable UniversalStructureBlueprint; fails closed on empty/vague/ungrounded briefs. Zero DB writes.'),
    'simulate_universal_blueprint': (SimulateUniversalBlueprint, 'Compile a 3D UniversalStructureBlueprint from real Universal Component Library elements and run multi-load-case 3D FEA verification + deterministic auto-sizing (up to 4 iterations), returning global equilibrium proof, member DCRs, deflections, lateral drift, footing bearing/uplift checks, rebar audit, Universal BOQ, and auto-sizing diffs. Zero DB writes.'),
    'synthesize_universal_structure': (SynthesizeUniversalStructure, 'Bind a mathematically verified UniversalStructureBlueprint + verification digest to a REVIEW_REQUIRED proposal; upon user approval via /api/assistant/approve-proposal, persists the full editable 3D ModelRevision, ModelPlacement, QuantityEstimate, and verified GLB via UnifiedStructureRouter.'),
    'build_master_structure': (BuildMasterStructure, 'Orchestrate ANY of the 476 Master List civil engineering structures (bridges, buildings, civic/cultural, stadiums, industrial, roads, railways, tunnels, aviation, dams/hydraulics, water/wastewater, marine/offshore, energy/telecom, geotech, agricultural, emergency) step-by-step from 0% to 100% across the 5 BIM engineering layers (Subsurface -> Core -> Rebar/Hardware -> Slabs/Decks -> Envelope/MEPF) & BIMForum LOD 100-400, saving the editable ModelRevision and BOQ estimate to the workspace for progressive layer-by-layer 3D reveal.'),
    'compose_mega_project': (ComposeMegaProject, 'Federate 1..12 coordinated civil, infrastructure, and bespoke architectural zones (combining 476 Master Catalog assemblies and FEA-verified UniversalStructureBlueprints with ENU offsets, cross-zone coordination, 6-gate BIM QA, unified 5-tier BOQ, and verified GLB) into one REVIEW_REQUIRED multi-zone 3D project proposal.'),
    'create_project': (CreateProjectTool, 'Create and persist a new engineering project with CRS, vertical datum, code profile (e.g. IN_IS456_2000_IS13920_2016), and ISO 19650 WIP container ID.'),
    'run_bim_qa_gate': (RunBimQaGateTool, 'Run the Pre-Save BIM QA Gate (strict catalog identity, structural connectivity, clashes, rebar, 4D sequencing, and evidence/false-pass check) on the active saved revision.'),
    'validate_ifc_ids': (ValidateIfcIdsTool, 'Export/load IFC4 or IFC4X3 and validate semantic/property compliance against buildingSMART IDS 1.0.'),
    'audit_bim_coordination': (AuditBimCoordinationTool, 'Run multi-discipline BIM clash detection, duplicate check, and MEPF node-port graph reachability/slope coordination audit.'),
    'evaluate_cde_status': (EvaluateCdeStatusTool, 'Evaluate ISO 19650 CDE container transition eligibility, suitability codes, container ID schema, and S3 open-comment gates.'),
    'set_viewport_resolution': (SetViewportResolutionTool, 'Set viewport display render resolution (simplified, standard, or detailed) decoupled from BIMForum LOD 100-500.'),
    'apply_autonomous_self_fix': (ApplyAutonomousSelfFixTool, 'Deterministically repair detected QA, rebar, ramp slope, MEPF node-port, 4D sequencing, IFC/IDS, clash, and CDE metadata findings, persisting a new WIP ModelRevision synchronously with before/after failure delta.'),
    'design_steel_structure': (DesignSteelStructure, 'Zero-engineering-knowledge deterministic Steel IS 800 / IS 875-3 / IS 1893 design, 2nd-order verification, independent checker, bounded self-healing, 6-gate BIM QA, piece-mark BOM, IFC 4x3 + DSTV .nc1 gate, and Dual-Audience Owner + Engineer report.'),
    'design_architecture_studio': (DesignStudioArgs, 'Run the deterministic Architecture Studio (parametric rooms, daylight, egress, thermal envelope, 2D floor plans/elevations/sections, BIM QA, and Dual-Audience Owner + Engineer report).'),
    'design_structural_studio': (DesignStudioArgs, 'Run the deterministic Structural Studio (Mindlin-Reissner plate/mat FEA, modal CQC seismic, RCC P-M-M/beam/shear, steel multi-code checks, 6-gate BIM QA, and Dual-Audience report).'),
    'design_mepf_studio': (DesignStudioArgs, 'Run the deterministic MEPF Studio (Carrier HAP cooling loads, HVAC/hydronic/fire hydraulics, ETAP SLD & arc flash, CFD comfort slice, and Dual-Audience report).'),
    'design_civil_infra_studio': (DesignStudioArgs, 'Run the deterministic Civil & Geotech Infra Studio (clothoid alignment, corridor mass haul, stormwater HGL/EGL, moving-load bridges, slope stability SSR, and Dual-Audience report).'),
    'switch_active_studio': (SwitchActiveStudioArgs, 'Switch the active engineering studio tab (architecture, structural, mepf, or civil) and optional viewport mode in the workspace UI.'),
    'propagate_cross_discipline_changes': (PropagateCrossDisciplineArgs, 'Propagate a change from any governance DAG node to downstream studios and mark dirty/recalculated dependencies.'),
    'generate_studio_2d_sheet': (GenerateStudio2DSheetArgs, 'Retrieve or generate a 2D engineering drawing sheet (plan, section, elevation, bmd_sfd, sld, riser, alignment_profile, cross_section, mass_haul, geotech_mesh) for a studio.'),
    'get_project_pipeline_state': (PipelineStateArgs, 'Read the authoritative collaborative staged project pipeline state, zones, stages, parts, ETag, and event sequence.'),
    'draft_project_concept': (DraftProjectConceptArgs, 'Create or update the Stage 0 Concept baseline (zones, shared datum interfaces, assumed site inputs) as an empty-component head revision awaiting user approval.'),
    'approve_project_concept': (ApproveProjectConceptArgs, 'Lock and approve the Stage 0 Concept baseline, unlocking initial zone parts (e.g. 1A foundations / 4A grading) for planning.'),
    'preview_and_plan_pipeline_part': (PreviewAndPlanPipelinePartArgs, 'Inspect and preview a single (zone_id, part_id) read-only and optionally save a persisted execution plan without mutating 3D geometry.'),
    'execute_pipeline_part': (ExecutePipelinePartArgs, 'Deterministically build and QA-check a single (zone_id, part_id) via ProjectCommandService. Pauses in awaiting_review and never auto-approves.'),
    'approve_pipeline_part': (ApprovePipelinePartArgs, 'Approve an awaiting_review (zone_id, part_id), binding the approval digest and unlocking dependent downstream parts.'),
    'undo_pipeline_part': (UndoPipelinePartArgs, 'Undo a previously committed pipeline part revision via conflict-aware inverse patch, preserving all unrelated edits from other editors.'),
    'cad2d_inspect_document': (Cad2dInspectDocumentArgs, 'Inspect the active 2D CAD sheet, layers, walls, openings, rooms, ADA/egress checks, geometric constraint DOF, and 2D/3D head drift status. Read-only.'),
    'cad2d_apply_commands': (Cad2dApplyCommandsArgs, 'Validate and apply flat 2D CAD command envelopes or command lines (walls, doors, windows, lines, polylines, dimensions, constraints). Emits a non-persisting cad2d_ghost_proposal when the canvas has unsaved changes (dirty=True); otherwise commits atomically with If-Match CAS.'),
    'cad2d_calibrate_and_trace_underlay': (Cad2dCalibrateAndTraceUnderlayArgs, 'Perform 2-point underlay scale/rotation calibration and trace vector PDF/underlay paths into 2D CAD commands. Respects unsaved canvas changes via cad2d_ghost_proposal.'),
    'cad2d_manage_sheet_set': (Cad2dManageSheetSetArgs, 'Manage ISO 5457/7200/19650 drawing sheets, CTB plot styles, detail callouts, and curved/oblique section cut markers. Never assigns PROFESSIONALLY_APPROVED and respects unsaved canvas changes via cad2d_ghost_proposal.'),
    'cad2d_slice_section': (Cad2dSliceSectionArgs, 'Slice 3D model components along a named (A-A, B-B, C-C), oblique (azimuth/pitch), or curved BSpline2D section plane into closed Hatch2D cut loops and elevation silhouettes, staging a cad2d_ghost_proposal draft (saved=False).'),
    'cad2d_preview_bim_sync': (Cad2dPreviewBimSyncArgs, 'Run a strictly read-only 2D-to-3D BIM sync preview showing curved-wall tessellation, 6-gate BIM QA status, and approved-part warnings. Never commits 3D changes.'),
    'cad2d_export_and_publish': (Cad2dExportAndPublishArgs, 'Export or publish the active 2D sheet as DXF, PDF, SVG, batch ZIP, or qualified BYO formats (DWG/FCStd/PNG), returning honest 503 engine details when an optional binary is unavailable.'),
    'cad2d_list_engines': (Cad2dListEnginesArgs, 'List built-in (ezdxf, ReportLab, StruvoCivil SVG) and optional BYO 2D CAD engine qualification status and license disclosures.'),
    'cad2d_dxf_three_way_merge': (Cad2dDxfThreeWayMergeArgs, 'Run deterministic 3-way DXF/CAD2D merge against the current workspace, staging conflict resolutions, reference isolation on A-REF-IMPORT, and 5-node cross-discipline checks for owner review.'),
}


from app.services.assistant.workspace_tools import TOOLS as WORKSPACE_TOOLS
REGISTRY.update(WORKSPACE_TOOLS)

REVIEW_REQUIRED = {
    "generate_3d_model", "edit_3d_model", "build_master_structure", "compose_mega_project", "patch_selected_zone",
    "add_local_civil_feature", "insert_universal_component", "explode_rebar_cage",
    "verify_and_repair_3d_model", "synthesize_universal_structure",
    "apply_autonomous_self_fix", "design_steel_structure",
    "design_architecture_studio", "design_structural_studio", "design_mepf_studio", "design_civil_infra_studio",
    "propagate_cross_discipline_changes",
}


def _build_blueprint_verification_report(
    verification: dict[str, Any],
    *,
    project_id: int | None = None,
    include_optimized_blueprint: bool = True,
    drawing_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a structured, deterministic, UI-ready verification report without heavy mesh vertex arrays."""
    compiled = verification.get("compiled") or {}
    comps = list(compiled.get("components") or [])
    boq_counts: dict[tuple[str, str, str], int] = {}
    for comp in comps:
        if not isinstance(comp, dict):
            continue
        uni = comp.get("universal") or {}
        cat_id = str(uni.get("catalog_id") or (comp.get("metadata") or {}).get("catalog_id") or comp.get("category") or "structural")
        var_id = str(uni.get("variant_id") or (comp.get("metadata") or {}).get("variant_id") or "-")
        category = str(comp.get("category") or comp.get("layer_group") or "structural")
        key = (cat_id, var_id, category)
        boq_counts[key] = boq_counts.get(key, 0) + 1
    universal_boq = [
        {"catalogId": k[0], "variantId": k[1], "category": k[2], "count": v}
        for k, v in sorted(boq_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    all_member_checks = list(verification.get("member_checks") or [])
    all_foundation_checks = list(verification.get("foundation_checks") or [])
    member_checks = sorted(
        all_member_checks,
        key=lambda mc: float((mc or {}).get("utilization") or 0.0),
        reverse=True,
    )[:60]
    foundation_checks = all_foundation_checks[:40]
    iterations = list(verification.get("iterations") or [])
    auto_sizing_diff: list[dict[str, Any]] = []
    for it in iterations:
        it_num = int(it.get("iteration") or 1)
        for ch in it.get("changes") or []:
            if isinstance(ch, dict):
                entry = {"iteration": it_num, **ch}
                change_str = str(entry.get("change") or "").strip()
                before_val = entry.get("before") if entry.get("before") is not None else entry.get("from")
                after_val = entry.get("after") if entry.get("after") is not None else entry.get("to")
                if (before_val is None or after_val is None) and ("->" in change_str or "→" in change_str):
                    sep = "->" if "->" in change_str else "→"
                    parts = [p.strip() for p in change_str.split(sep, 1)]
                    if len(parts) == 2:
                        if before_val is None and parts[0]:
                            before_val = parts[0]
                        if after_val is None and parts[1]:
                            after_val = parts[1]
                if before_val is not None:
                    entry["before"] = before_val
                if after_val is not None:
                    entry["after"] = after_val
                if not change_str and before_val is not None and after_val is not None:
                    entry["change"] = f"{before_val} -> {after_val}"
                auto_sizing_diff.append(entry)
            else:
                auto_sizing_diff.append({"iteration": it_num, "description": str(ch)})

    max_defl_mm = 0.0
    for mc in all_member_checks:
        d_mm = float(mc.get("max_deflection_mm") or 0.0)
        if d_mm <= 0.0:
            d_mm = float(mc.get("deflection_ratio") or 0.0) * float(mc.get("deflection_limit_mm") or 0.0)
        if d_mm > max_defl_mm:
            max_defl_mm = d_mm

    max_bearing_kpa = 0.0
    for fc in all_foundation_checks:
        q_max = float(
            fc.get("bearing_pressure_kpa")
            or fc.get("q_max_kpa")
            or fc.get("max_bearing_kpa")
            or 0.0
        )
        if q_max <= 0.0 and fc.get("service_compression_kn") is not None and fc.get("cap_width_m"):
            cap_w = max(0.5, float(fc.get("cap_width_m") or 0.0))
            q_max = float(fc.get("service_compression_kn") or 0.0) / (cap_w * cap_w)
        if q_max > max_bearing_kpa:
            max_bearing_kpa = q_max

    warnings: list[str] = []
    if verification.get("soil_bearing_source") == "ASSUMED_GEOTECH_DEFAULT":
        warnings.append(
            f"Soil bearing capacity ({verification.get('soil_bearing_kpa')} kPa) is ASSUMED_GEOTECH_DEFAULT and unverified until a site geotechnical report is supplied."
        )
    for issue in verification.get("issues") or []:
        warnings.append(str(issue))

    optimized_bp = verification.get("optimized_blueprint")
    fidelity_audit = None
    if drawing_brief:
        fidelity_audit = audit_blueprint_against_drawing_brief(
            optimized_bp if isinstance(optimized_bp, dict) else {},
            compiled,
            drawing_brief,
        )
        for fwarn in fidelity_audit.get("warnings") or []:
            warnings.append(str(fwarn))

    summary = dict(verification.get("summary") or {})
    summary["max_deflection_mm"] = round(max_defl_mm, 2)
    summary["max_bearing_kpa"] = round(max_bearing_kpa, 2)
    summary["universal_component_count"] = len(comps)
    ver_digest = digest([optimized_bp, summary])

    report: dict[str, Any] = {
        "kind": "universal_blueprint_simulation",
        "projectId": project_id,
        "verificationDigest": ver_digest,
        "passed": bool(verification.get("passed")),
        "status": verification.get("status"),
        "title": (optimized_bp or {}).get("title") if isinstance(optimized_bp, dict) else compiled.get("title"),
        "structuralSystem": (optimized_bp or {}).get("structural_system") if isinstance(optimized_bp, dict) else compiled.get("structural_system"),
        "designCode": (optimized_bp or {}).get("design_code") if isinstance(optimized_bp, dict) else compiled.get("design_code"),
        "summary": summary,
        "equilibriumProof": verification.get("equilibrium_proof"),
        "stability": verification.get("stability"),
        "iterations": iterations,
        "autoSizingDiff": auto_sizing_diff,
        "memberChecks": member_checks,
        "cableChecks": verification.get("cable_checks") or [],
        "foundationChecks": foundation_checks,
        "rebarSummary": verification.get("rebar_summary"),
        "universalBoq": universal_boq,
        "universalComponentCount": len(comps),
        "soilBearingKpa": verification.get("soil_bearing_kpa"),
        "soilBearingSource": verification.get("soil_bearing_source"),
        "warnings": warnings,
        "issues": list(verification.get("issues") or []),
        "disclaimer": verification.get("disclaimer") or PRELIMINARY_ENGINEERING_DISCLAIMER,
        "saved": False,
    }
    if fidelity_audit is not None:
        report["drawingFidelityAudit"] = fidelity_audit
    if include_optimized_blueprint and optimized_bp is not None:
        report["optimizedBlueprint"] = optimized_bp
    return report


def _attach_blueprint_qa_gate(report: dict[str, Any], verification: dict[str, Any]) -> dict[str, Any] | None:
    """Run the deterministic Pre-Save BIM QA gate on the simulated document and fold it into the report.

    A failing gate fails the report (``passed``/``status``) and keeps the structured violations so the
    model and UI can repair the exact members instead of being told to save anyway.
    """
    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa

    sim_doc = verification.get("document") or (verification.get("compiled") or {}).get("document")
    if not isinstance(sim_doc, dict) or not sim_doc.get("components"):
        compiled = verification.get("compiled") or {}
        if isinstance(compiled, dict) and compiled.get("components"):
            sim_doc = {"components": compiled.get("components"), "metadata": {}}
        else:
            return None
    qa_res = evaluate_pre_save_bim_qa(sim_doc)
    passed = bool(qa_res.get("passed", True))
    qa_summary = str(qa_res.get("summary") or ("Pre-Save BIM QA Gate passed." if passed else "Pre-Save BIM QA Gate found coordination issues."))
    gate = {
        "passed": passed,
        "counts": qa_res.get("counts"),
        "summary": qa_summary,
        "totalViolations": int(qa_res.get("total_violations") or len(qa_res.get("violations") or [])),
        "violations": [
            {k: v for k, v in viol.items() if v is not None}
            for viol in list(qa_res.get("violations") or [])[:24]
            if isinstance(viol, dict)
        ],
    }
    report["qaGate"] = gate
    if not passed:
        report.setdefault("warnings", []).append(qa_summary)
        report["passed"] = False
        if str(report.get("status") or "").upper() not in ("VERIFICATION_FAILED", "FAILED"):
            report["status"] = "QA_BLOCKED"
    return gate


def _build_steel_intelligence_payload(
    project: Any,
    args_dict: dict[str, Any],
    ingested_artifacts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from app.services.assistant.discipline_intelligence import get_discipline_adapter

    adapter = get_discipline_adapter("steel")
    site_ctx: dict[str, Any] = {}
    if project is not None:
        if getattr(project, "center_lat", None) is not None:
            site_ctx["center_lat"] = float(project.center_lat)
        if getattr(project, "center_lng", None) is not None:
            site_ctx["center_lng"] = float(project.center_lng)
        if getattr(project, "origin_lat", None) is not None:
            site_ctx["origin_lat"] = float(project.origin_lat)
        if getattr(project, "origin_lng", None) is not None:
            site_ctx["origin_lng"] = float(project.origin_lng)
        if getattr(project, "name", None):
            site_ctx["location_name"] = str(project.name)
    if args_dict.get("city"):
        site_ctx["city"] = args_dict["city"]
        site_ctx["location_name"] = args_dict["city"]
    if args_dict.get("lat") is not None:
        site_ctx["center_lat"] = float(args_dict["lat"])
    if args_dict.get("lng") is not None:
        site_ctx["center_lng"] = float(args_dict["lng"])
    if args_dict.get("wind_speed_ms") is not None:
        site_ctx["wind_speed_ms"] = float(args_dict["wind_speed_ms"])
    if args_dict.get("seismic_zone") is not None:
        site_ctx["seismic_zone"] = args_dict["seismic_zone"]
    if args_dict.get("soil_sbc_kpa") is not None:
        site_ctx["soil_sbc_kpa"] = float(args_dict["soil_sbc_kpa"])
        site_ctx["soil_bearing_kpa"] = float(args_dict["soil_sbc_kpa"])
    if args_dict.get("confirmed_site_geotech"):
        site_ctx["confirmed_site_geotech"] = True

    params: dict[str, Any] = {}
    for k_arg, k_param in (
        ("width_m", "width_m"),
        ("depth_m", "depth_m"),
        ("eave_height_m", "eave_height_m"),
        ("bay_spacing_m", "bay_spacing_m"),
        ("roof_slope_deg", "roof_slope_deg"),
        ("archetype", "archetype"),
        ("steel_grade", "steel_grade"),
        ("bolt_grade", "bolt_grade"),
        ("crane_capacity_t", "crane_capacity_t"),
        ("enclosed", "enclosed"),
        ("mezzanine", "mezzanine"),
        ("finish_tier", "finish_tier"),
        ("soil_sbc_kpa", "soil_sbc_kpa"),
    ):
        if args_dict.get(k_arg) is not None:
            params[k_param] = args_dict[k_arg]
    if args_dict.get("crane_capacity_t") and float(args_dict["crane_capacity_t"]) > 0:
        params["include_crane"] = True
    if args_dict.get("confirmed_site_geotech"):
        params["confirmed_site_geotech"] = True

    basis = adapter.infer_design_basis(
        prompt=str(args_dict.get("prompt") or "Steel warehouse"),
        site_context=site_ctx,
        ingested_artifacts=ingested_artifacts,
        params=params,
    )
    if args_dict.get("ask_clarification_if_needed") and basis.requires_clarification:
        qs = adapter.detect_missing_decisions(basis)
        if qs:
            return {
                "clarification_required": True,
                "basis": basis,
                "questions": [
                    {
                        "id": q.id,
                        "question": q.question,
                        "whyItMatters": q.why_it_matters,
                        "options": list(q.options),
                        "recommendedIndex": q.recommended_index,
                        "allowMultiple": q.allow_multiple,
                    }
                    for q in qs
                ],
            }

    pkg = adapter.execute_deterministic_pipeline(
        basis,
        project_id=project.id if project is not None else None,
    )
    dual = adapter.format_dual_audience_output(
        pkg,
        project_id=project.id if project is not None else None,
    )
    return {
        "clarification_required": False,
        "adapter": adapter,
        "basis": basis,
        "package": pkg,
        "dual": dual,
    }


_VOLATILE_PROPOSAL_KEYS = frozenset({"timestamp_utc", "created_at", "audit_hash", "proposalId"})


def _strip_volatile_proposal_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: _strip_volatile_proposal_fields(v)
            for k, v in value.items()
            if k not in _VOLATILE_PROPOSAL_KEYS
        }
    if isinstance(value, list):
        return [_strip_volatile_proposal_fields(v) for v in value]
    return value


def _canonical_proposal_digest(owner: int, result: dict[str, Any]) -> str:
    if result.get("name") in ("design_steel_structure", *_STUDIO_DESIGN_TOOLS.keys()):
        core = {
            "kind": result.get("kind"),
            "name": result.get("name"),
            "arguments": result.get("arguments"),
            "projectId": result.get("projectId"),
            "taskId": result.get("taskId"),
            "requestRevisionId": result.get("requestRevisionId"),
            "revisionId": result.get("revisionId"),
            "sourceHash": result.get("sourceHash"),
            "selectedIds": result.get("selectedIds"),
            "studio_id": result.get("studio_id"),
            "saveBlocked": result.get("saveBlocked"),
        }
        return digest([owner, core])
    return digest([owner, _strip_volatile_proposal_fields(result)])


_STUDIO_DESIGN_TOOLS = {
    "design_architecture_studio": "architecture",
    "design_structural_studio": "structural",
    "design_mepf_studio": "mepf",
    "design_civil_infra_studio": "civil",
}


def proposal(name, arguments, db, owner, request):
    """Bind exact proposed inputs, selection, site and current revision to a user turn."""
    if name in ("design_steel_structure", "propagate_cross_discipline_changes", *_STUDIO_DESIGN_TOOLS.keys()):
        arguments = sanitize_tool_proposal(arguments, strict=True)
    elif name in (
        "prepare_design_brief",
        "build_master_structure",
        "simulate_universal_blueprint",
        "synthesize_universal_structure",
        "apply_autonomous_self_fix",
    ):
        arguments = sanitize_tool_proposal(arguments, strict=False)
    allow_initial_concept_dirty = (
        name in ("generate_3d_model", "build_master_structure", "synthesize_universal_structure", "design_steel_structure", *_STUDIO_DESIGN_TOOLS.keys())
        and request.revision_id is None
    )
    if name not in REVIEW_REQUIRED or not request.project_id:
        raise ValueError("Open a saved project to review this change")
    if request.dirty and not allow_initial_concept_dirty:
        raise ValueError("Save or discard unsaved model edits in the editor before proposing changes to the saved revision")
    args = REGISTRY[name][0].model_validate(arguments).model_dump(mode="json", exclude_none=True)
    if args.get("project_id", request.project_id) != request.project_id:
        raise ValueError("Proposal must target the open project")
    if name == "verify_and_repair_3d_model":
        # Any repair requires its own concrete proposal.
        args["auto_repair"] = False
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, request.project_id, owner, min_role="editor")
    if args.get('intent') is not None:
        from app.services.design.unified_router import UnifiedStructureRouter

        prepared = UnifiedStructureRouter().prepare(project, StructureGenerationIntent.model_validate(args['intent']), db=db)
        args['intent']['site_snapshot_hash'] = prepared.site.site_snapshot_hash
    elif name == "build_master_structure":
        from app.domain.structure_intent import ValidatedDesignBasis
        from app.services.design.unified_router import UnifiedStructureRouter

        UnifiedStructureRouter().resolve_intent(
            StructureGenerationIntent(
                master_registry_id=args.get("registry_id"),
                brief=args.get("brief_text") or "",
                design_basis=ValidatedDesignBasis(
                    jurisdiction=args.get("jurisdiction") or "IN",
                    soil_bearing_kpa=args.get("soil_bearing_kpa"),
                    wind_speed_ms=args.get("wind_speed_ms"),
                    seismic_zone=args.get("seismic_zone"),
                ),
            ),
            project.project_type,
        )
    revision = db.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
    if request.revision_id is not None and (not revision or revision.id != request.revision_id):
        raise ValueError("Model changed since request")
    source = digest([project.project_type, project.boundary_geojson, project.alignment_geojson,
                     project.center_lat, project.center_lng, project.units,
                     revision.document_json if revision else None])
    result = {"kind":"review_proposal", "name":name, "arguments":args, "projectId":project.id,
              "taskId":getattr(request, "request_id", None), "requestRevisionId":request.revision_id, "revisionId":revision.id if revision else None,
              "sourceHash":source, "selectedIds":request.selected_ids, "saved":False, "requiresApproval":True}
    if name == "synthesize_universal_structure":
        from app.services.design.capability_admission import admit_capability
        from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint

        bp = UniversalStructureBlueprint.model_validate(args["blueprint"])
        active_brief = getattr(request, "_active_drawing_brief", None)
        bp = apply_drawing_brief_to_blueprint(bp, active_brief)
        bespoke_plan_raw = args.get("bespoke_plan")
        adm = admit_capability(
            capability_id="compiler.universal_blueprint",
            brief=bp.title,
            blueprint=bp,
            bespoke_plan=bespoke_plan_raw,
            context="site_tools.proposal.synthesize_universal_structure",
        )
        if active_brief is not None and "detailing" not in args["blueprint"]:
            args["blueprint"] = bp.model_dump(mode="json")
        if bespoke_plan_raw is not None:
            from app.domain.universal_blueprint import BespokeAssemblyPlan
            from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

            bplan = BespokeAssemblyPlan.model_validate(bespoke_plan_raw)
            comp_res = compose_bespoke_assembly(bplan)
            result["admissionMode"] = "bespoke_first_principles"
            result["specialistReviewBadges"] = list(comp_res.specialist_review_badges)
            result["zoneDecomposition"] = list(comp_res.zone_decomposition)
            result["complianceClaimAllowed"] = comp_res.compliance_claim_allowed
            result["dualAudienceReport"] = comp_res.dual_audience_report
        elif adm.admission_mode == "bespoke_first_principles" or (
            isinstance(bp.metadata, dict) and bp.metadata.get("admission_mode") == "bespoke_first_principles"
        ):
            result["admissionMode"] = "bespoke_first_principles"
            result["complianceClaimAllowed"] = False
            result["specialistReviewBadges"] = [
                {
                    "code": "BESPOKE_FREEFORM_SUPPLEMENT",
                    "label": "Needs Specialist Review",
                    "discipline": "STRUCTURAL",
                    "reason": "Freeform/bespoke structural checks require licensed specialist verification.",
                    "check_ids": ["freeform_shell_nonlinear_buckling", "custom_aeroelastic_wind_tunnel"],
                }
            ]
        verification = verify_and_optimize_blueprint(
            bp,
            max_iterations=int(args.get("max_auto_size_iterations", 4)),
            include_member_self_weight=bool(args.get("include_member_self_weight", True)),
            include_environmental_loads=bool(args.get("include_environmental_loads", True)),
            compile_subsystems=bool(args.get("compile_subsystems", True)),
        )
        ver_report = _build_blueprint_verification_report(
            verification,
            project_id=project.id,
            include_optimized_blueprint=False,
        )
        _attach_blueprint_qa_gate(ver_report, verification)
        result["verificationDigest"] = ver_report["verificationDigest"]
        result["verificationReport"] = ver_report
        qa_gate = ver_report.get("qaGate") if isinstance(ver_report.get("qaGate"), dict) else None
        eq_ok = bool((ver_report.get("equilibriumProof") or {}).get("verified", True))
        v_sum = ver_report.get("summary") if isinstance(ver_report.get("summary"), dict) else {}
        max_dcr = float(v_sum.get("max_member_dcr") or ver_report.get("maxMemberDcr") or 0.0)
        fs_ot = float(v_sum.get("overturning_fs") or 99.0)
        fs_sl = float(v_sum.get("sliding_fs") or 99.0)
        blocked_reasons = []
        if qa_gate is not None and not qa_gate.get("passed", True):
            blocked_reasons.append(str(qa_gate.get("summary") or "Pre-Save BIM QA Gate blocked save."))
        if not eq_ok:
            blocked_reasons.append("Global equilibrium is not verified (singular stiffness or mechanism).")
        if max_dcr > 5.0:
            blocked_reasons.append(
                f"Catastrophic member overstress (Max Member DCR = {max_dcr:.2f} > 5.00). Resize primary girders/columns/supports (or use build_master_structure for standard bridges/infrastructure) before saving."
            )
        if fs_ot < 1.0 or fs_sl < 1.0:
            blocked_reasons.append(
                f"Global stability failure (Overturning FS = {fs_ot:.2f}, Sliding FS = {fs_sl:.2f}; minimum >= 1.00 required)."
            )
        if blocked_reasons:
            # Saving would be rejected by the pre-save gate: never present a green approval card.
            result["saveBlocked"] = True
            result["saveBlockedReasons"] = blocked_reasons
            result["qaGate"] = qa_gate
    elif name == "compose_mega_project":
        from app.services.design.master_build_pipeline import _resolve_project_site_context
        from app.services.design.mega_project_composer import MegaProjectSpec, preview_mega_project

        m_spec = MegaProjectSpec.model_validate(args["spec"])
        m_site_ctx, _, _ = _resolve_project_site_context(db, project, getattr(m_spec, "soil_bearing_kpa", None), None)
        m_prev = preview_mega_project(m_spec, site_context=m_site_ctx)
        result["megaProjectPreview"] = m_prev
        result["qaGate"] = m_prev.get("qaGate")
        if m_prev.get("saveBlocked"):
            result["saveBlocked"] = True
            result["saveBlockedReasons"] = list(m_prev.get("saveBlockedReasons") or [])
    elif name == "design_steel_structure":
        from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa

        steel_res = _build_steel_intelligence_payload(
            project,
            args,
            getattr(request, "_ingested_artifacts", None),
        )
        if steel_res.get("clarification_required"):
            result["kind"] = "engineering_clarification"
            result["clarificationRequired"] = True
            result["title"] = "Quick Plain-English Decisions Before Steel Design"
            result["contextSummary"] = 'Answer these quick choices (or reply "use defaults") so we size the right steel building.'
            result["detectedAmbiguities"] = list(steel_res["basis"].clarification_reasons or [])
            result["questions"] = steel_res["questions"]
            result["nextActionAfterAnswers"] = "Call design_steel_structure with the chosen options."
            result["requiresApproval"] = False
            result["clarificationId"] = digest([owner, result])
            return result
        else:
            pkg = steel_res["package"]
            dual = steel_res["dual"]
            qa = evaluate_pre_save_bim_qa(pkg.document, require_math_to_bim_gates=True)
            result["dualAudienceReport"] = dual.model_dump(mode="json")
            result["ownerSummary"] = dual.owner_summary.model_dump(mode="json")
            result["engineerDeliverables"] = dual.engineer_deliverables.model_dump(mode="json")
            result["governance"] = dual.governance_summary
            result["dstvNc1Ready"] = dual.engineer_deliverables.dstv_nc1_ready
            result["dstvLockReason"] = dual.engineer_deliverables.dstv_lock_reason
            result["qaGate"] = {
                "passed": bool(qa.get("passed", True)),
                "summary": qa.get("summary"),
                "counts": qa.get("counts"),
                "violations": list(qa.get("violations") or [])[:16],
            }
            if not qa.get("passed", True):
                result["saveBlocked"] = True
                result["saveBlockedReasons"] = [str(qa.get("summary") or "Pre-Save BIM QA Gate blocked save.")]
    elif name in _STUDIO_DESIGN_TOOLS:
        from app.api.routes.studios import execute_studio_run_and_persist
        from app.services.assistant.discipline_intelligence import get_discipline_adapter

        studio_id = _STUDIO_DESIGN_TOOLS[name]
        prompt_text = str(args.get("prompt") or "").strip()
        params_dict = dict(args.get("parameters") or {})
        att_ids = list(args.get("attachment_ids") or getattr(request, "attachment_ids", None) or [])
        req_artifacts = list(getattr(request, "_ingested_artifacts", None) or [])
        target_mode = str(args.get("target") or "federated")
        ask_clar = bool(args.get("ask_clarification_if_needed", True))
        if ask_clar and not prompt_text and not params_dict and not getattr(request, "autonomous_mode", False):
            adapter = get_discipline_adapter(studio_id)
            basis = adapter.infer_design_basis("", site_context={"location_name": project.location_name}, ingested_artifacts=req_artifacts or None)
            qs = adapter.detect_missing_decisions(basis, req_artifacts or None)
            if qs:
                result["kind"] = "engineering_clarification"
                result["clarificationRequired"] = True
                result["title"] = f"Quick Plain-English Decisions Before {studio_id.title()} Design"
                result["contextSummary"] = 'Answer these quick choices (or reply "use defaults") so we size the right model.'
                result["questions"] = [q.model_dump(mode="json") for q in qs]
                result["nextActionAfterAnswers"] = f"Call {name} with the chosen options."
                result["requiresApproval"] = False
                result["clarificationId"] = digest([owner, result])
                return result

        preview = execute_studio_run_and_persist(
            db=db,
            project=project,
            user_id=owner,
            studio_id=studio_id,  # type: ignore[arg-type]
            jurisdiction=str(args.get("jurisdiction") or "IN"),  # type: ignore[arg-type]
            prompt=prompt_text,
            parameters=params_dict,
            persist_revision=False,
            attachment_ids=att_ids,
            ingested_artifacts=req_artifacts or None,
            target=target_mode,  # type: ignore[arg-type]
        )
        result["studio_id"] = studio_id
        dual_payload = {
            "kind": "dual_audience_report",
            "discipline": studio_id,
            "project_id": project.id,
            "revision_id": preview.revision_id,
            "owner_summary": preview.owner_summary,
            "engineer_deliverables": preview.engineer_deliverables,
            "governance_summary": {
                "readiness_state": preview.readiness_state,
                "compliance_claim_allowed": preview.compliance_claim_allowed,
                "qa_passed": bool(preview.bim_qa.get("passed")),
            },
        }
        qa_preview = {
            "passed": bool(preview.bim_qa.get("passed", True)),
            "summary": preview.bim_qa.get("summary"),
            "counts": preview.bim_qa.get("counts"),
            "violations": list(preview.bim_qa.get("violations") or [])[:16],
        }
        views_compact = [
            {
                "view_id": v.view_id,
                "studio_id": v.studio_id,
                "kind": v.kind,
                "title": v.title,
                "units": v.units,
                "bounds": list(v.bounds),
            }
            for v in preview.views_2d
        ]
        schedules_compact = [
            {
                "schedule_id": s.schedule_id,
                "studio_id": s.studio_id,
                "title": s.title,
                "row_count": len(s.rows),
            }
            for s in preview.schedules
        ]
        result["dualAudienceReport"] = dual_payload
        result["ownerSummary"] = preview.owner_summary
        result["engineerDeliverables"] = preview.engineer_deliverables
        result["governance"] = dual_payload["governance_summary"]
        result["qaGate"] = qa_preview
        result["views2d"] = views_compact
        result["schedules"] = schedules_compact
        result["preview"] = {
            "studio_id": studio_id,
            "ownerSummary": preview.owner_summary,
            "governance": dual_payload["governance_summary"],
            "qaGate": qa_preview,
            "views2dCount": len(views_compact),
            "schedulesCount": len(schedules_compact),
        }
        if not preview.bim_qa.get("passed", True):
            result["saveBlocked"] = True
            result["saveBlockedReasons"] = [str(preview.bim_qa.get("summary") or "Pre-Save BIM QA Gate blocked save.")]
    elif name == "propagate_cross_discipline_changes":
        from app.services.governance import propagate_studio_mutation

        prop_res = propagate_studio_mutation(args["trigger_node"], {})
        prop_preview = {
            "trigger_node": prop_res["trigger_node"],
            "trigger_studio": prop_res["trigger_studio"],
            "dirty_nodes": list(prop_res["dirty_nodes"]),
            "affected_studios": list(prop_res["affected_studios"]),
        }
        result.update(prop_preview)
        result["preview"] = prop_preview
        result["proposal_data"] = prop_preview
    result["proposalId"] = _canonical_proposal_digest(owner, result)
    return result


def dispatch_model_tool(name, arguments, db, owner, request):
    if name in ("approve_project_concept", "approve_pipeline_part"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ASSISTANT_SELF_APPROVAL_FORBIDDEN",
                "message": "AI assistant cannot self-approve project concepts or pipeline parts. A human owner or reviewer must approve.",
            },
        )
    if name in REVIEW_REQUIRED and not getattr(request, "autonomous_mode", False):
        return proposal(name, arguments, db, owner, request)
    return execute(name, arguments, db, owner, request)



def workspace_inspect(payload, db, user, revision):
    from .workspace_tools import execute as workspace_execute
    from types import SimpleNamespace
    context = SimpleNamespace(project_id=payload.project_id, revision_id=payload.revision_id, dirty=False)
    return workspace_execute("inspect_saved_cad", payload.model_dump(), db, user, context, revision=revision)


def definitions():
    return [{'type':'function','function':{'name':name,'description':('Propose for separate user approval. Never execute. ' if name in REVIEW_REQUIRED else '')+desc,'parameters':schema.model_json_schema()}} for name,(schema,desc) in REGISTRY.items()]


def _compute_engineering_math(spec, site_metrics: dict[str, Any]) -> dict[str, Any]:
    dims = spec.dimensions
    rebar_ratio = float(spec.materials.rebar_ratio_kg_per_m3 or 140.0)
    is_building = spec.archetype in ('building_rcc_frame', 'building_steel_frame', 'industrial_truss_shed')
    if is_building:
        width_m = float(dims.width_m or 24.0)
        depth_m = float(dims.depth_m or 18.0)
        floors = max(1, int(dims.floors or 4))
        floor_h = float(dims.floor_height_m or 3.4)
        total_h = round(floors * floor_h, 2)
        gfa = round(width_m * depth_m * floors, 1)
        bay_x = max(3.0, float(dims.bay_spacing_x_m or 6.0))
        bay_y = max(3.0, float(dims.bay_spacing_y_m or 6.0))
        col_count = (max(2, int(round(width_m / bay_x)) + 1)) * (max(2, int(round(depth_m / bay_y)) + 1))
        beam_depth_mm = round(max(bay_x, bay_y) * 1000.0 / 12.0)
        slab_mm = 165 if max(bay_x, bay_y) <= 6.5 else 200
        est_conc = round(gfa * (0.28 if spec.archetype == 'building_rcc_frame' else 0.14) + width_m * depth_m * 0.45, 1)
        est_steel_kg = round(est_conc * rebar_ratio + (gfa * 42.0 if spec.archetype in ('building_steel_frame', 'industrial_truss_shed') else 0.0), 0)
        return {
            'archetype': spec.archetype,
            'footprintWidthM': round(width_m, 2),
            'footprintDepthM': round(depth_m, 2),
            'floors': floors,
            'floorHeightM': round(floor_h, 2),
            'totalHeightM': total_h,
            'grossFloorAreaSqm': gfa,
            'columnGridCount': col_count,
            'baySpacingM': f'{round(bay_x, 1)}m x {round(bay_y, 1)}m',
            'preliminaryBeamDepthMm': beam_depth_mm,
            'preliminarySlabThicknessMm': slab_mm,
            'foundationDepthM': float(dims.foundation_depth_m),
            'concreteGrade': spec.materials.concrete_grade,
            'rebarRatioKgPerM3': rebar_ratio,
            'estimatedGravityLoadKn': round(gfa * 14.5, 0),
            'preliminaryEstimatedConcreteM3': est_conc,
            'preliminaryEstimatedSteelKg': est_steel_kg,
        }
    length_m = float(site_metrics.get('alignmentLengthM') or dims.length_m or 60.0)
    width_m = float(dims.width_m or 12.0)
    span_count = max(1, int(dims.span_count or 1))
    span_len = round(length_m / span_count, 2) if site_metrics.get('alignmentLengthM') else float(dims.span_length_m or round(length_m / span_count, 2))
    girder_d = max(1.1, min(3.4, round(span_len / 20.0, 2)))
    if spec.archetype == 'bridge_truss':
        girder_d = max(2.6, min(5.8, round(span_len / 12.0, 2)))
    elif spec.archetype == 'bridge_box_girder':
        girder_d = max(1.4, min(3.8, round(span_len / 22.0, 2)))
    elif spec.archetype == 'bridge_cable_stayed':
        girder_d = max(1.6, min(3.0, round(span_len / 42.0, 2)))
    span_to_depth = round(span_len / max(0.2, girder_d), 1)
    clearance_m = float(dims.clearance_m or 5.5)
    ramp_len = round(min(length_m * 0.24, max(28.0, clearance_m / 0.055)), 1) if length_m >= 60.0 else 0.0
    deck_rise = clearance_m + 0.24 + girder_d + 0.42 - 0.35
    avg_grade_pct = round((deck_rise / ramp_len) * 100.0, 2) if ramp_len > 0 else 0.0
    peak_grade_pct = round(avg_grade_pct * 1.5, 2) if ramp_len > 0 else 0.0
    est_deck_conc = round(length_m * width_m * 0.42 + length_m * girder_d * 0.9, 1)
    est_sub_conc = round((span_count + 1) * (clearance_m * 2.4 + 14.0), 1)
    est_steel_kg = round((est_deck_conc + est_sub_conc) * rebar_ratio, 0)
    piles_per_cap = int(dims.piles_per_cap or 4)
    out = {
        'archetype': spec.archetype,
        'totalLengthM': round(length_m, 2),
        'widthM': round(width_m, 2),
        'spanCount': span_count,
        'spanLengthM': span_len,
        'girderDepthM': girder_d,
        'spanToDepthRatio': span_to_depth,
        'clearanceM': clearance_m,
        'approachRampLengthM': ramp_len,
        'avgApproachGradePct': avg_grade_pct,
        'peakApproachGradePct': peak_grade_pct,
        'foundationDepthM': float(dims.foundation_depth_m),
        'pilesPerCap': piles_per_cap,
        'pileDiameterM': float(dims.pile_diameter_m or 1.0),
        'totalEstimatedPiles': (span_count + 1) * piles_per_cap if spec.foundation_type == 'pile_group' else 0,
        'concreteGrade': spec.materials.concrete_grade,
        'rebarRatioKgPerM3': rebar_ratio,
        'preliminaryEstimatedConcreteM3': round(est_deck_conc + est_sub_conc, 1),
        'preliminaryEstimatedSteelKg': est_steel_kg,
    }
    if spec.archetype == 'bridge_cable_stayed':
        out['estimatedPylonHeightM'] = round(max(22.0, span_len * 0.26 + clearance_m), 1)
    elif spec.archetype == 'bridge_arch':
        out['estimatedArchRiseM'] = round(max(8.0, span_len * 0.18), 1)
    return out


def _site_metrics(project):
    from pyproj import Geod
    geod = Geod(ellps='WGS84')
    metrics = {}
    align = project.alignment_geojson
    if isinstance(align, dict) and align.get('type') == 'LineString':
        coords = align.get('coordinates') or []
        if len(coords) >= 2:
            lons = [float(c[0]) for c in coords]
            lats = [float(c[1]) for c in coords]
            length_m = round(geod.line_length(lons, lats), 1)
            metrics['alignmentLengthM'] = length_m
            metrics['alignmentVertexCount'] = len(coords)
            target_spans = max(2, min(20, round(length_m / 32.0)))
            metrics['recommendedPierSpacingM'] = round(length_m / target_spans, 1)
            metrics['recommendedSpanCount'] = target_spans
    bound = project.boundary_geojson
    if isinstance(bound, dict) and bound.get('type') == 'Polygon':
        ring = (bound.get('coordinates') or [[]])[0]
        if len(ring) >= 3:
            lons = [float(c[0]) for c in ring]
            lats = [float(c[1]) for c in ring]
            area_sqm, _ = geod.polygon_area_perimeter(lons, lats)
            rounded_area = round(abs(area_sqm), 1)
            metrics['boundaryAreaSqm'] = rounded_area
            metrics['boundaryAreaDisplay'] = f"{rounded_area:,.1f} m²"
    return metrics


def context(db, owner, request):
    result = {'page':request.page, 'clientContextUntrusted':True, 'project':None,
              'contextBounds':'Existing evidence adapter: latest 100 engineering records, up to 30 returned analyses, 100 selected objects and 100 CAD references. This is not a complete project inventory or a method validation.',
              'capabilities':{name:('proposal' if name in REVIEW_REQUIRED else 'available') for name in REGISTRY},
              'limits':'Only bounded read tools, position previews and supervised independent-column/beam previews. Column dimensions, centre, units and yaw must be explicit; beams require numeric ENU endpoints plus explicit width, depth and units. Apply and Save require separate user clicks in the existing editor. CAD/file operations and numerical analyses retain existing review and authorization. Never claim execution from navigation or preparation.'}
    if request.project_id is None:
        return result
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, request.project_id, owner, min_role="viewer")
    result['projectFacts']={'id':project.id,'name':project.name,'type':project.project_type,'units':project.units,
                            'status':project.status,'location':project.location_name,'centerLat':project.center_lat,
                            'centerLng':project.center_lng,'hasBoundary':project.boundary_geojson is not None,
                            'hasAlignment':project.alignment_geojson is not None,**_site_metrics(project)}
    revision = request.revision_id
    if revision is None:
        latest = db.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
        revision = latest.id if latest else None
    result['project'] = saved_context(db,project.id,revision,request.selected_ids,request.dirty)
    return result


def _dispatch_legacy_unified_tool(
    db,
    p,
    owner: int,
    *,
    spec: UniversalStructuralSpec,
    brief_summary: dict[str, Any],
    overrides: dict[str, Any],
    custom_modules: list[dict[str, Any]] | None,
    structure_type: str | None,
    prompt_notes: str,
    scenario_name: str,
    avoid_stations: list[dict[str, Any]] | None = None,
    execution_mode: Literal['async_job', 'sync_revision'] = 'async_job',
) -> dict[str, Any]:
    """Route ALL Assistant tool generation calls cleanly through UnifiedStructureRouter & finalization_pipeline."""
    from app.domain.routing_errors import MissingGeometryOrCrsError
    from app.services.design.unified_router import UnifiedStructureRouter, intent_from_legacy_parameters

    router = UnifiedStructureRouter()
    legacy_params: dict[str, Any] = {
        **overrides,
        'archetype': spec.archetype,
        'foundation_type': spec.foundation_type,
        'superstructure_system': spec.superstructure_system,
        'roof_or_deck_type': spec.roof_or_deck_type,
        'custom_modules': custom_modules,
        'semantic_profile': spec.semantic_profile.model_dump(mode='json'),
        'design_spec': {
            k: v for k, v in spec.model_dump(mode='json').items()
            if k != 'dimensions'
        },
    }
    if structure_type is not None:
        legacy_params['structure_type'] = structure_type
    legacy_intent = intent_from_legacy_parameters(
        p.project_type,
        legacy_params,
        generation_mode='high_detail',
        execution_mode=execution_mode,
        brief=prompt_notes,
    )
    has_site_geometry = bool(getattr(p, 'boundary_geojson', None) or getattr(p, 'alignment_geojson', None))
    try:
        _, cap = router.resolve_intent(legacy_intent, p.project_type)
        cap.validate_dimensions(legacy_intent.dimensions.values)
        dispatched = router.dispatch(db, p, owner, legacy_intent, scenario_name=scenario_name)
    except MissingGeometryOrCrsError as exc:
        if has_site_geometry or overrides.get('idempotency_key') or not getattr(p, 'project_type', None) or p.project_type == 'unclassified':
            raise ValueError(exc.message) from exc
        # Guarded compatibility path only for synthetic unaligned/unbounded test fixtures
        from app.db.models import DesignScenario
        from app.services import jobs

        scen = DesignScenario(
            project_id=p.id,
            name=scenario_name,
            input_parameters_json={
                **legacy_params,
                'generation_mode': 'high_detail',
                'engineering_brief': brief_summary,
                'design_spec': spec.model_dump(mode='json'),
            },
            status='queued',
        )
        db.add(scen)
        db.commit()
        db.refresh(scen)
        jid = jobs.submit_design_generation(
            project_id=p.id,
            scenario_id=scen.id,
            generation_mode='high_detail',
            parameters=scen.input_parameters_json,
        )
        return {
            'scenario_id': scen.id,
            'job_id': jid,
            'status': 'queued',
            'capability_id': legacy_intent.capability_id,
            'generation_request_hash': None,
        }
    from app.db.models import DesignScenario

    scen = db.get(DesignScenario, dispatched['scenario_id'])
    if scen is not None:
        scen_params = dict(scen.input_parameters_json or {})
        scen_params['generation_mode'] = 'high_detail'
        scen_params['design_spec'] = spec.model_dump(mode='json')
        scen_params['engineering_brief'] = brief_summary
        if avoid_stations:
            scen_params['avoid_stations'] = avoid_stations
        scen.input_parameters_json = scen_params
        db.commit()
    return {**dispatched, 'capability_id': legacy_intent.capability_id}


def _stage_tool_draft_result(
    db,
    *,
    owner: int,
    request: Any,
    project_id: int | None,
    tool_name: str,
    arguments: dict[str, Any],
    result_kind: str,
    owner_summary: str,
    target_scope: str | None = None,
    studio_id: str | None = None,
    readiness_state: str = "PRELIMINARY",
    changed_2d_count: int = 0,
    changed_3d_count: int = 0,
    assumed_inputs: list[str] | None = None,
    checks: list[dict[str, Any]] | None = None,
    staged_payload_extra: dict[str, Any] | None = None,
    result_extra: dict[str, Any] | None = None,
    staged_2d_summary: dict[str, Any] | None = None,
    staged_3d_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from app.services.assistant.draft_service import AssistantDraftService

    svc = AssistantDraftService()
    att_ids = list((staged_payload_extra or {}).get("attachment_ids") or getattr(request, "attachment_ids", None) or [])
    payload_extra = dict(staged_payload_extra or {})
    if att_ids and "attachment_ids" not in payload_extra:
        payload_extra["attachment_ids"] = att_ids
    if isinstance(payload_extra.get("result_template"), dict) and "kind" not in payload_extra["result_template"]:
        payload_extra["result_template"] = {"kind": result_kind, **payload_extra["result_template"]}
    staged = svc.stage_tool_draft(
        db,
        user_id=owner,
        project_id=project_id,
        pre_conversation_id=getattr(request, "pre_conversation_id", None),
        tool_name=tool_name,
        arguments=arguments,
        target_scope=target_scope,
        studio_id=studio_id,
        owner_summary=owner_summary,
        readiness_state=readiness_state,
        changed_2d_count=changed_2d_count,
        changed_3d_count=changed_3d_count,
        assumed_inputs=assumed_inputs,
        checks=checks,
        staged_payload_extra=payload_extra,
        draft_id=getattr(request, "draft_id", None),
        staged_2d_summary=staged_2d_summary,
        staged_3d_summary=staged_3d_summary,
    )
    out: dict[str, Any] = {
        **(result_extra or {}),
        "kind": result_kind,
        "projectId": project_id,
        "saved": False,
        "requiresApproval": True,
        "draft": staged["draft"],
        "draftId": staged["draftId"],
        "versionNumber": staged["versionNumber"],
        "packageHash": staged["packageHash"],
        "reviewPackage": staged["reviewPackage"],
        "conflicts": staged.get("conflicts") or [],
        "staged2dDiff": staged.get("staged2dSummary"),
        "staged3dDiff": staged.get("staged3dSummary"),
        "preConversationId": staged.get("preConversationId"),
    }
    return out


def _compile_intent_in_memory(
    db,
    project: Project,
    intent: StructureGenerationIntent,
    *,
    scenario_name: str = "Assistant Candidate",
) -> tuple[dict[str, Any], dict[str, Any], Any]:
    from types import SimpleNamespace
    from app.domain.routing_errors import MissingGeometryOrCrsError
    from app.services.design.unified_router import UnifiedStructureRouter

    router = UnifiedStructureRouter()
    prep_project: Any = project
    try:
        prepared = router.prepare(prep_project, intent, db=db)
    except MissingGeometryOrCrsError:
        cap = router.resolve_intent(intent, project.project_type)[1]
        if getattr(project, "alignment_geojson", None) is not None or not getattr(cap, "requires_alignment", False):
            raise
        span_len = max(40.0, float((intent.dimensions.values or {}).get("length_m") or 120.0))
        d_lng = span_len / 111320.0
        base_lng = float(getattr(project, "origin_lng", None) or getattr(project, "center_lng", None) or 77.5946)
        base_lat = float(getattr(project, "origin_lat", None) or getattr(project, "center_lat", None) or 12.9716)
        prep_project = SimpleNamespace(
            id=project.id,
            user_id=project.user_id,
            name=getattr(project, "name", "Project"),
            project_type=getattr(project, "project_type", "unclassified"),
            units=getattr(project, "units", "metric"),
            origin_lng=base_lng,
            origin_lat=base_lat,
            center_lng=base_lng,
            center_lat=base_lat,
            offset_h_m=getattr(project, "offset_h_m", None),
            boundary_geojson=getattr(project, "boundary_geojson", None),
            alignment_geojson={"type": "LineString", "coordinates": [[base_lng, base_lat], [base_lng + d_lng, base_lat]]},
            engineering_crs_epsg=getattr(project, "engineering_crs_epsg", None),
            offset_e_m=getattr(project, "offset_e_m", None),
            offset_n_m=getattr(project, "offset_n_m", None),
        )
        prepared = router.prepare(prep_project, intent, db=db)

    synth_scen = SimpleNamespace(id=1, name=scenario_name, input_parameters_json=dict(prepared.inputs))
    doc, output = router.build_model(prep_project, synth_scen, prepared)
    return doc, output, prepared


def _build_zone_patch_doc_in_memory(
    project: Any,
    rev: ModelRevision,
    *,
    component_ids: list[str] | None = None,
    category: str | None = None,
    name_contains: str | None = None,
    zone_bounds: dict[str, float] | None = None,
    translate_m: list[float] | None = None,
    scale_size: list[float] | None = None,
    set_size_m: list[float] | None = None,
    set_color: str | None = None,
    set_material_name: str | None = None,
    set_visibility: bool | None = None,
    delete_matched: bool = False,
    patch_summary: str = "",
) -> tuple[dict[str, Any], list[str]]:
    from app.services.assistant.surgical_editor import _matches_zone

    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")
    ids = {str(i) for i in (component_ids or []) if str(i).strip()}
    if not (ids or category or name_contains or zone_bounds):
        raise ValueError("Specify component_ids, category, name_contains, or zone_bounds to target a specific area.")
    doc = copy.deepcopy(rev.document_json)
    comps: list[dict[str, Any]] = list(doc.get("components") or [])
    matched_indices = [
        idx
        for idx, comp in enumerate(comps)
        if not comp.get("locked")
        and _matches_zone(comp, ids=ids, category=category, name_contains=name_contains, zone_bounds=zone_bounds)
    ]
    if not matched_indices:
        raise ValueError("No unlocked components matched the requested selection or zone filter.")
    if len(matched_indices) > 250:
        raise ValueError(f"Zone filter matched {len(matched_indices)} components (max 250 per surgical patch). Narrow the selection.")
    affected_ids: list[str] = []
    if delete_matched:
        matched_set = set(matched_indices)
        affected_ids = [str(comps[i].get("id") or "") for i in matched_indices]
        doc["components"] = [c for i, c in enumerate(comps) if i not in matched_set]
    else:
        for idx in matched_indices:
            comp = comps[idx]
            affected_ids.append(str(comp.get("id") or ""))
            tr = comp.setdefault("transform", {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
            if translate_m is not None:
                pos = tr.get("position") or [0.0, 0.0, 0.0]
                tr["position"] = [round(float(pos[i]) + float(translate_m[i]), 4) for i in range(3)]
            geom = comp.get("geometry") or {}
            if set_size_m is not None and geom.get("kind") == "box":
                geom["size"] = [max(0.05, round(float(v), 4)) for v in set_size_m]
            elif scale_size is not None:
                if geom.get("kind") == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
                    geom["size"] = [max(0.05, round(float(geom["size"][i]) * float(scale_size[i]), 4)) for i in range(3)]
                elif geom.get("kind") == "cylinder":
                    if "radius" in geom:
                        geom["radius"] = max(0.05, round(float(geom["radius"]) * float(scale_size[0]), 4))
                    if "height" in geom:
                        geom["height"] = max(0.05, round(float(geom["height"]) * float(scale_size[2]), 4))
                else:
                    sc = tr.get("scale") or [1.0, 1.0, 1.0]
                    tr["scale"] = [max(0.05, round(float(sc[i]) * float(scale_size[i]), 4)) for i in range(3)]
            if set_color is not None or set_material_name is not None:
                mat = comp.setdefault("material", {"name": "Concrete", "color": "#cbd5e1", "roughness": 0.72, "metalness": 0.08})
                if set_color is not None:
                    mat["color"] = set_color
                if set_material_name is not None:
                    mat["name"] = set_material_name
            if set_visibility is not None:
                comp["visible"] = bool(set_visibility)
        doc["components"] = comps
    meta = doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append({
        "type": "zone_patch",
        "parentRevisionId": rev.id,
        "summary": patch_summary or ("Deleted matched zone components" if delete_matched else "Patched matched zone components"),
        "affectedCount": len(affected_ids),
        "affectedIds": affected_ids[:40],
    })
    meta["surgical_patches"] = history[-20:]
    doc.setdefault("units", getattr(project, "units", None) or "metric")
    doc.setdefault("origin", {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0})
    return doc, affected_ids


def _build_civil_feature_doc_in_memory(
    project: Any,
    rev: ModelRevision,
    *,
    feature_type: str,
    position: list[float],
    length_m: float = 16.0,
    width_m: float = 4.0,
    height_m: float = 4.5,
    yaw_deg: float = 0.0,
    label: str = "",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from uuid import uuid4
    from app.services.assistant.surgical_editor import _box_component, _cyl_component, _local_offset
    from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa

    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")
    doc = copy.deepcopy(rev.document_json)
    comps: list[dict[str, Any]] = list(doc.get("components") or [])
    cx, cy, cz = float(position[0]), float(position[1]), float(position[2])
    tag = f"{feature_type}-{uuid4().hex[:6]}"
    title = label.strip() or feature_type.replace("_", " ").title()
    added: list[dict[str, Any]] = []
    if feature_type == "retaining_wall":
        stem_t = max(0.35, min(1.2, height_m * 0.11))
        base_w = max(width_m, height_m * 0.65)
        added.append(_box_component(f"{tag}-base", f"{title} Base Slab", "foundations", [length_m, base_w, 0.65], _local_offset(cx, cy, cz, 0, 0, -0.325, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M30 Foundation", feature_tag=tag))
        added.append(_box_component(f"{tag}-stem", f"{title} RCC Stem", "concrete", [length_m, stem_t, height_m], _local_offset(cx, cy, cz, 0, -base_w * 0.18, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Stem", feature_tag=tag))
        added.append(_box_component(f"{tag}-coping", f"{title} Coping Barrier", "barriers", [length_m, stem_t + 0.25, 0.45], _local_offset(cx, cy, cz, 0, -base_w * 0.18, height_m + 0.225, yaw_deg), [0, 0, yaw_deg], "#e2e8f0", "Precast Coping", feature_tag=tag))
        rib_count = max(2, min(12, int(round(length_m / 4.0)) + 1))
        for i in range(rib_count):
            lx = -length_m / 2 + (length_m * i / max(1, rib_count - 1))
            added.append(_box_component(f"{tag}-rib-{i+1}", f"{title} Counterfort {i+1}", "concrete", [0.4, base_w * 0.55, height_m * 0.85], _local_offset(cx, cy, cz, lx, base_w * 0.14, height_m * 0.425, yaw_deg), [0, 0, yaw_deg], "#b8c5d6", "RCC Counterfort", feature_tag=tag))
    elif feature_type == "pedestrian_ramp":
        pitch_deg = -math.degrees(math.atan2(height_m, max(4.0, length_m)))
        slope_len = math.hypot(length_m, height_m)
        added.append(_box_component(f"{tag}-deck", f"{title} Sloped Deck", "ramps", [slope_len, width_m, 0.35], _local_offset(cx, cy, cz, 0, 0, height_m / 2, yaw_deg), [0, pitch_deg, yaw_deg], "#cbd5e1", "RCC Ramp Deck", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + 0.12), ("right", width_m / 2 - 0.12)):
            added.append(_box_component(f"{tag}-rail-{side}", f"{title} {side.title()} Railing", "railings", [slope_len, 0.12, 1.1], _local_offset(cx, cy, cz, 0, sy, height_m / 2 + 0.65, yaw_deg), [0, pitch_deg, yaw_deg], "#475569", "Galvanized Steel Railing", roughness=0.45, metalness=0.6, feature_tag=tag))
        added.append(_box_component(f"{tag}-pier-mid", f"{title} Mid Support Pier", "piers", [0.6, max(1.2, width_m * 0.7), max(1.0, height_m * 0.5)], _local_offset(cx, cy, cz, 0, 0, height_m * 0.25, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC Support Pier", feature_tag=tag))
    elif feature_type == "box_culvert":
        wall_t = 0.4
        added.append(_box_component(f"{tag}-bottom", f"{title} Invert Slab", "foundations", [length_m, width_m, wall_t], _local_offset(cx, cy, cz, 0, 0, wall_t / 2, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M35 Invert", feature_tag=tag))
        added.append(_box_component(f"{tag}-top", f"{title} Top Deck Slab", "deck", [length_m, width_m, wall_t + 0.1], _local_offset(cx, cy, cz, 0, 0, height_m - wall_t / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Culvert Deck", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + wall_t / 2), ("center", 0.0), ("right", width_m / 2 - wall_t / 2)):
            added.append(_box_component(f"{tag}-wall-{side}", f"{title} {side.title()} Cell Wall", "concrete", [length_m, wall_t, max(0.8, height_m - wall_t)], _local_offset(cx, cy, cz, 0, sy, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#b8c5d6", "RCC Cell Wall", feature_tag=tag))
    elif feature_type == "pier_bent":
        cap_w = max(width_m, 8.0)
        added.append(_box_component(f"{tag}-pilecap", f"{title} Pile Cap", "pile_caps", [3.6, cap_w * 0.78, 1.4], _local_offset(cx, cy, cz, 0, 0, -0.7, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M40 Pile Cap", feature_tag=tag))
        for px in (-1.1, 1.1):
            for py in (-cap_w * 0.24, cap_w * 0.24):
                added.append(_cyl_component(f"{tag}-pile-{px:+.1f}-{py:+.1f}", f"{title} Bored Pile", "piles", 0.55, 9.0, _local_offset(cx, cy, cz, px, py, -5.9, yaw_deg), "#64748b", "Bored RCC Pile", feature_tag=tag))
        for idx, py in enumerate((-cap_w * 0.22, cap_w * 0.22)):
            added.append(_cyl_component(f"{tag}-col-{idx+1}", f"{title} Pier Column {idx+1}", "piers", 0.75, height_m, _local_offset(cx, cy, cz, 0, py, height_m / 2, yaw_deg), "#cbd5e1", "RCC M40 Pier", feature_tag=tag))
        added.append(_box_component(f"{tag}-cap", f"{title} Hammerhead Cap", "pier_caps", [2.2, cap_w, 1.35], _local_offset(cx, cy, cz, 0, 0, height_m + 0.675, yaw_deg), [0, 0, yaw_deg], "#dbe4ee", "PT Pier Cap", feature_tag=tag))
    elif feature_type == "solar_canopy":
        added.append(_box_component(f"{tag}-array", f"{title} Photovoltaic Deck", "roof", [length_m, width_m, 0.18], _local_offset(cx, cy, cz, 0, 0, height_m, yaw_deg), [8.0, 0, yaw_deg], "#1e3a5f", "Monocrystalline PV Panel", roughness=0.25, metalness=0.55, feature_tag=tag))
        for sx in (-length_m * 0.38, length_m * 0.38):
            for sy in (-width_m * 0.35, width_m * 0.35):
                added.append(_box_component(f"{tag}-post-{sx:+.1f}-{sy:+.1f}", f"{title} Steel Column", "steel", [0.3, 0.3, height_m], _local_offset(cx, cy, cz, sx, sy, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#475569", "Structural Steel E350", roughness=0.42, metalness=0.72, feature_tag=tag))
    elif feature_type == "stair_tower":
        added.append(_box_component(f"{tag}-core", f"{title} Shear Core Shaft", "shear_core", [length_m, width_m, height_m], _local_offset(cx, cy, cz, 0, 0, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Core Wall", feature_tag=tag))
        added.append(_box_component(f"{tag}-bulkhead", f"{title} Roof Bulkhead", "roof", [length_m + 0.4, width_m + 0.4, 1.8], _local_offset(cx, cy, cz, 0, 0, height_m + 0.9, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC Bulkhead", feature_tag=tag))
    elif feature_type == "drainage_channel":
        added.append(_box_component(f"{tag}-bed", f"{title} Channel Invert", "subsurface", [length_m, width_m, 0.28], _local_offset(cx, cy, cz, 0, 0, -height_m + 0.14, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "Lined Concrete Invert", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + 0.14), ("right", width_m / 2 - 0.14)):
            added.append(_box_component(f"{tag}-wall-{side}", f"{title} {side.title()} Curb Wall", "concrete", [length_m, 0.28, height_m], _local_offset(cx, cy, cz, 0, sy, -height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC Drain Wall", feature_tag=tag))
    else:
        added.append(_box_component(f"{tag}-roof", f"{title} Canopy Roof", "roof", [length_m, width_m, 0.28], _local_offset(cx, cy, cz, 0, 0, height_m, yaw_deg), [0, 0, yaw_deg], "#0f766e", "Architectural Canopy", roughness=0.35, metalness=0.45, feature_tag=tag))
        for sx in (-length_m * 0.4, length_m * 0.4):
            for sy in (-width_m * 0.38, width_m * 0.38):
                added.append(_cyl_component(f"{tag}-col-{sx:+.1f}-{sy:+.1f}", f"{title} Canopy Column", "columns", 0.22, height_m, _local_offset(cx, cy, cz, sx, sy, height_m / 2, yaw_deg), "#475569", "Steel SHS Column", feature_tag=tag))
    comps.extend(added)
    doc["components"] = comps
    enforce_pre_save_bim_qa({"components": added, "project_type": getattr(project, "project_type", None)}, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True)
    enforce_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=False, check_clashes=True, check_rebar=True)
    meta = doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append({"type": "add_local_civil_feature", "featureType": feature_type, "parentRevisionId": rev.id, "addedCount": len(added), "addedIds": [c["id"] for c in added]})
    meta["surgical_patches"] = history[-20:]
    doc.setdefault("units", getattr(project, "units", None) or "metric")
    doc.setdefault("origin", {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0})
    return doc, added


def execute(name, arguments, db, owner, request):
    if name not in REGISTRY:
        raise ValueError('Tool is not allowlisted')
    if name in ("approve_project_concept", "approve_pipeline_part"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ASSISTANT_SELF_APPROVAL_FORBIDDEN",
                "message": "AI assistant cannot self-approve project concepts or pipeline parts. A human owner or reviewer must approve.",
            },
        )
    if name in ('design_steel_structure', 'propagate_cross_discipline_changes', *_STUDIO_DESIGN_TOOLS.keys()):
        arguments = sanitize_tool_proposal(arguments, strict=True)
    elif name in (
        'prepare_design_brief',
        'build_master_structure',
        'simulate_universal_blueprint',
        'synthesize_universal_structure',
        'apply_autonomous_self_fix',
    ):
        arguments = sanitize_tool_proposal(arguments, strict=False)
    if name in WORKSPACE_TOOLS:
        from app.services.assistant.workspace_tools import execute as workspace_execute
        return workspace_execute(name,arguments,db,owner,request)
    args = REGISTRY[name][0].model_validate(arguments)
    current = context(db,owner,request)  # Re-check ownership and saved identities each time.
    project = current['project']
    if name in ('prepare_design_brief', 'generate_3d_model', 'build_master_structure', 'edit_3d_model') and getattr(args, 'intent', None) is not None:
        from app.services.design.unified_router import UnifiedStructureRouter

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        if name == 'prepare_design_brief':
            p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
            intent = args.intent.model_copy(update={'execution_mode': 'brief_only'})
            prepared = UnifiedStructureRouter().prepare(p, intent, db=db)
            return {'kind': 'design_brief', 'status': 'brief_ready', 'projectId': p.id, **prepared.as_dict(), 'saved': False}
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        intent = args.intent.model_copy(update={'execution_mode': 'sync_revision'})
        doc, output, prepared = _compile_intent_in_memory(
            db, p, intent, scenario_name=getattr(args, 'scenario_name', None) or 'Assistant Candidate'
        )
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='model_updated' if name == 'edit_3d_model' else 'design_generation',
            owner_summary=f"Prepared {name.replace('_', ' ')} ({len(doc.get('components') or [])} components) for owner acceptance.",
            changed_3d_count=len(doc.get('components') or []),
            staged_payload_extra={
                "candidate_doc": doc,
                "capability_id": prepared.intent.capability_id,
                "bim_qa_mode": "warn",
                "result_template": {"capabilityId": prepared.intent.capability_id, "status": "staged"},
            },
            result_extra={"capabilityId": prepared.intent.capability_id, "componentCount": len(doc.get('components') or [])},
        )
    if name == 'read_context':
        return current
    if name == 'list_projects':
        from sqlalchemy import or_
        query = (
            db.query(Project)
            .outerjoin(ProjectMember, ProjectMember.project_id == Project.id)
            .filter(or_(Project.user_id == owner, ProjectMember.user_id == owner))
            .distinct()
        )
        return {'totalOwnedProjects':query.count(),'limit':50,'projects':[{'id':p.id,'name':p.name,'status':p.status} for p in query.order_by(Project.id.desc()).limit(50)]}
    if name == 'switch_active_studio':
        target_id = args.project_id or request.project_id
        if target_id is not None:
            require_project_access(db, target_id, owner, min_role="viewer")
        return {
            'kind': 'studio_switch',
            'projectId': target_id,
            'studio_id': args.studio_id,
            'viewport_mode': args.viewport_mode,
            'saved': False,
        }
    if name in _STUDIO_DESIGN_TOOLS:
        from app.api.routes.studios import execute_studio_run_and_persist
        from app.db.models import ProjectHead

        studio_id = _STUDIO_DESIGN_TOOLS[name]
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit", studio_id=studio_id)
        head_row = db.get(ProjectHead, p.id)
        eff_target = args.target
        if head_row is not None and head_row.collaborative_mode and "target" not in getattr(args, "model_fields_set", set()):
            eff_target = "working_model"
        eff_scope = "working_branch" if eff_target == "working_model" else "project_head"
        att_ids = list(getattr(args, "attachment_ids", None) or getattr(request, "attachment_ids", None) or [])
        req_artifacts = list(getattr(request, "_ingested_artifacts", None) or [])
        payload = execute_studio_run_and_persist(
            db=db,
            project=p,
            user_id=owner,
            studio_id=studio_id,  # type: ignore[arg-type]
            jurisdiction=args.jurisdiction,
            prompt=args.prompt,
            parameters=args.parameters,
            persist_revision=False,
            attachment_ids=att_ids,
            ingested_artifacts=req_artifacts or None,
            target=eff_target,
        )
        gov_summary = {
            'readiness_state': payload.readiness_state,
            'compliance_claim_allowed': payload.compliance_claim_allowed,
            'qa_passed': bool(payload.bim_qa.get('passed')),
        }
        views_compact = [v.model_dump(mode='json') for v in payload.views_2d]
        schedules_compact = [s.model_dump(mode='json') for s in payload.schedules]
        owner_sum_str = str((payload.owner_summary or {}).get('headline') or (payload.owner_summary or {}).get('summary') or f"Prepared {studio_id} studio design for review.")
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='dual_audience_report',
            owner_summary=owner_sum_str,
            target_scope=eff_scope,
            studio_id=studio_id,
            readiness_state=payload.readiness_state,
            changed_2d_count=len(views_compact),
            changed_3d_count=max(1, len((payload.engineer_deliverables or {}).get('bom_summary') or [])),
            staged_payload_extra={"attachment_ids": att_ids},
            result_extra={
                'scenarioId': payload.scenario_id,
                'revisionId': payload.revision_id,
                'modelRevisionId': payload.revision_id,
                'revisionNumber': payload.revision_number or 1,
                'studio_id': payload.studio_id,
                'dualAudienceReport': {
                    'kind': 'dual_audience_report',
                    'discipline': payload.studio_id,
                    'project_id': payload.project_id,
                    'revision_id': payload.revision_id,
                    'owner_summary': payload.owner_summary,
                    'engineer_deliverables': payload.engineer_deliverables,
                    'governance_summary': gov_summary,
                },
                'ownerSummary': payload.owner_summary,
                'engineerDeliverables': payload.engineer_deliverables,
                'governance': gov_summary,
                'qaGate': {
                    'passed': bool(payload.bim_qa.get('passed')),
                    'summary': payload.bim_qa.get('summary'),
                    'counts': payload.bim_qa.get('counts'),
                    'violations': list(payload.bim_qa.get('violations') or [])[:16],
                },
                'views2d': views_compact,
                'schedules': schedules_compact,
                'target': eff_target,
                'etag': payload.etag,
            },
        )
    if name == 'propagate_cross_discipline_changes':
        from app.services.governance import propagate_studio_mutation
        from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        handlers = RevalidationOrchestrator.build_dag_handlers(db, p.id, actor_id=owner) if args.recalculate else None
        prop_res = propagate_studio_mutation(args.trigger_node, {}, handlers=handlers)
        prop_meta = {
            'trigger_node': prop_res['trigger_node'],
            'trigger_studio': prop_res['trigger_studio'],
            'dirty_nodes': list(prop_res['dirty_nodes']),
            'affected_studios': list(prop_res['affected_studios']),
            'recalculated_nodes': list(prop_res['recalculated_nodes']),
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='cross_discipline_propagation',
            owner_summary=f"Prepared cross-discipline propagation from {prop_meta['trigger_node']} affecting {len(prop_meta['affected_studios'])} studio(s).",
            studio_id=prop_meta['trigger_studio'],
            changed_3d_count=len(prop_meta['dirty_nodes']),
            staged_payload_extra={"propagation": prop_meta},
            result_extra={
                **prop_meta,
                'records': [r.model_dump(mode='json') for r in prop_res['records']],
            },
        )
    if name == 'generate_studio_2d_sheet':
        from app.api.routes.studios import execute_studio_run_and_persist

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "project:read")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        views_list: list[dict[str, Any]] = []
        want_kind = str(args.view_kind or 'plan').strip().lower()
        storey_tag = f'_s{args.storey_index}'
        if rev and isinstance(rev.document_json, dict):
            snap = ((rev.document_json.get('metadata') or {}).get('studios') or {}).get(args.studio_id) or {}
            views_list = list(snap.get('views_2d') or [])
        if not views_list or (
            args.studio_id == 'architecture'
            and want_kind == 'plan'
            and not any(storey_tag in str(v.get('view_id') or '').lower() for v in views_list)
        ):
            ephemeral = execute_studio_run_and_persist(
                db=db,
                project=p,
                user_id=owner,
                studio_id=args.studio_id,
                parameters={'floors': max(3, args.storey_index + 1)} if args.studio_id == 'architecture' else {},
                persist_revision=False,
            )
            views_list = [v.model_dump(mode='json') for v in ephemeral.views_2d]
        matching_views = [v for v in views_list if str(v.get('kind') or '').lower() == want_kind]
        chosen = next(
            (
                v
                for v in matching_views
                if storey_tag in str(v.get('view_id') or '').lower()
                or f'storey {args.storey_index + 1}' in str(v.get('title') or '').lower()
                or f'level {args.storey_index + 1}' in str(v.get('title') or '').lower()
            ),
            None,
        )
        if chosen is None and matching_views:
            chosen = matching_views[min(args.storey_index, len(matching_views) - 1)]
        if chosen is None and views_list:
            chosen = views_list[min(args.storey_index, len(views_list) - 1)]
        if chosen is None:
            chosen = {
                'view_id': f'{args.studio_id}-{want_kind}-1',
                'studio_id': args.studio_id,
                'kind': 'plan',
                'title': f'{args.studio_id.title()} {want_kind.upper()} Sheet',
                'units': 'm',
                'bounds': [0.0, 0.0, 100.0, 100.0],
            }
        return {
            'kind': 'studio_2d_sheet',
            'projectId': p.id,
            'studio_id': args.studio_id,
            'view': chosen,
            'saved': False,
        }
    if name in (
        'get_project_pipeline_state',
        'draft_project_concept',
        'approve_project_concept',
        'preview_and_plan_pipeline_part',
        'execute_pipeline_part',
        'approve_pipeline_part',
        'undo_pipeline_part',
    ):
        from app.domain.project_pipeline import PartPreviewRequest
        from app.services.pipeline.command_service import ProjectCommandService

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        svc = ProjectCommandService()

        if name == 'get_project_pipeline_state':
            payload, etag = svc.get_state(db, target_id, owner)
            return {'kind': 'pipeline_stage_update', 'action': 'state', 'etag': etag, **payload, 'saved': False}
        if name == 'approve_project_concept' or name == 'approve_pipeline_part':
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "ASSISTANT_SELF_APPROVAL_FORBIDDEN",
                    "message": "AI assistant cannot self-approve project concepts or pipeline parts.",
                },
            )
        require_project_capability(db, target_id, owner, "draft:create_or_edit")
        if name == 'preview_and_plan_pipeline_part' and not args.persist_plan:
            prev = svc.preview_part(db, target_id, owner, PartPreviewRequest(zone_id=args.zone_id, part_id=args.part_id, parameters=args.parameters))
            return {'kind': 'pipeline_stage_update', 'action': 'part_preview', **prev, 'saved': False}
        action_map = {
            'draft_project_concept': 'concept_draft',
            'preview_and_plan_pipeline_part': 'part_plan',
            'execute_pipeline_part': 'part_execute',
            'undo_pipeline_part': 'part_undo',
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='pipeline_stage_update',
            owner_summary=f"Prepared pipeline action '{action_map[name]}' for owner acceptance.",
            result_extra={'action': action_map[name]},
        )
    if name == 'read_diagnostics':
        from fastapi import Response
        from app.api.routes.runtime_diagnostics import diagnostics
        return diagnostics(Response(),request.project_id if project and project['revisionId'] else None,project['revisionId'] if project else None,db,owner)
    if name in (
        'cad2d_inspect_document',
        'cad2d_apply_commands',
        'cad2d_calibrate_and_trace_underlay',
        'cad2d_manage_sheet_set',
        'cad2d_slice_section',
        'cad2d_preview_bim_sync',
        'cad2d_export_and_publish',
        'cad2d_list_engines',
        'cad2d_dxf_three_way_merge',
    ):
        return _execute_cad2d_tool(name, args, db, owner, request)
    if name == 'read_capabilities':
        if not project or not project['revisionId']:
            raise ValueError('Open a saved project first')
        from app.api.routes.analysis_capabilities import capabilities
        return capabilities(request.project_id,project['revisionId'],','.join(request.selected_ids),db,owner,saved_only=True)
    if name == 'read_quantities':
        if project is None:
            raise ValueError('Open a project first')
        from app.services.ai.copilot import build_copilot_context
        p, _, _ = require_project_access(db, request.project_id, owner, min_role="viewer")
        data = build_copilot_context(db,p)
        return {k:data.get(k) for k in ('latest_estimate','calculated_summary')}
    if name == 'navigate':
        dest = args.destination
        paths = {'dashboard':'/dashboard','projects':'/dashboard','settings':'/settings','diagnostics':'/diagnostics'}
        if dest in paths:
            return {'kind':'navigation','href':paths[dest], 'destination':dest, 'executed':False}
        target_id=args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        require_project_access(db, target_id, owner, min_role="viewer")
        if target_id != request.project_id:
            target_revision=db.query(ModelRevision).filter_by(project_id=target_id).order_by(ModelRevision.id.desc()).first()
            project={'revisionId':target_revision.id if target_revision else None,'selected':[]}
        suffix = {'editor':'workspace','inspect':'workspace','cad':'workspace','analysis':'workspace','results':'workspace','quantities':'estimate','exports':'report'}[dest]
        return {'kind':'navigation','href':f'/projects/{target_id}/{suffix}', 'destination':dest,'projectId':target_id,'revisionId':project['revisionId'],'componentIds':[c['id'] for c in project['selected']], 'executed':False}
    if name == 'prepare_design_brief':
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        site_constraints = synthesize_site_constraints(
            p, db=db, user_id=getattr(owner, "id", owner if isinstance(owner, int) else None)
        )
        overrides = {
            k: v
            for k, v in {
                'deck_width_m': args.deck_width_m,
                'width_m': args.building_width_m,
                'depth_m': args.building_depth_m,
                'clearance_m': args.clearance_m,
                'pier_spacing_m': args.pier_spacing_m,
                'girder_count': args.girder_count,
                'floors': args.floors,
                'span_count': args.span_count,
                'bay_spacing_m': args.bay_spacing_m,
                'floor_height_m': args.floor_height_m,
                'include_rebar_detail': args.include_rebar_detail,
                'include_lighting': args.include_lighting,
                'massing_style': args.massing_style,
                'roof_style': args.roof_style,
                'facade_style': args.facade_style,
                'structural_system': args.structural_system,
                'include_mepf': args.include_mepf,
                'include_basement': args.include_basement,
                'include_balconies': args.include_balconies,
                'include_helipad': args.include_helipad,
                'include_solar_canopy': args.include_solar_canopy,
                'site_bearing_deg': args.site_bearing_deg,
            }.items()
            if v is not None
        }
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.prompt_notes,
            structure_type=args.structure_type,
            archetype=args.archetype,
            foundation_type=args.foundation_type,
            superstructure_system=args.superstructure_system,
            roof_or_deck_type=args.roof_or_deck_type,
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        from app.services.design.unified_router import UnifiedStructureRouter, intent_from_legacy_parameters

        brief_dict = brief.model_dump()
        resolved_intent = intent_from_legacy_parameters(
            p.project_type,
            {
                **overrides,
                'structure_type': args.structure_type,
                'archetype': args.archetype or brief.design_spec.archetype,
                'foundation_type': args.foundation_type or brief.design_spec.foundation_type,
                'custom_modules': args.custom_modules,
                'prompt_notes': args.prompt_notes,
            },
            generation_mode='high_detail',
            execution_mode='brief_only',
            brief=args.prompt_notes,
        )
        _, cap = UnifiedStructureRouter().resolve_intent(resolved_intent, p.project_type)
        cap.validate_dimensions(resolved_intent.dimensions.values)
        brief_dict['unified_intent'] = resolved_intent.model_dump(mode='json')
        brief_dict['capability_id'] = resolved_intent.capability_id
        _steel_kw = f"{args.structure_type or ''} {args.archetype or ''} {args.prompt_notes or ''} {p.project_type or ''}".lower()
        if any(k in _steel_kw for k in ('peb', 'warehouse', 'arched_glazed_hall', 'hybrid_steel_frame', 'crane bay', 'steel')):
            try:
                from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

                _s_basis = SteelIntelligenceAdapter().infer_design_basis(
                    prompt=args.prompt_notes or args.structure_type or 'Steel structure',
                    site_context={'center_lat': p.center_lat, 'center_lng': p.center_lng, 'location_name': p.name},
                    ingested_artifacts=getattr(request, '_ingested_artifacts', None),
                    params={k: v for k, v in overrides.items() if v is not None},
                )
                brief_dict['steel_intelligence'] = _s_basis.model_dump(mode='json')
            except Exception:
                pass
        return brief_dict
    if name == 'design_steel_structure':
        from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit", studio_id="structural")
        steel_res = _build_steel_intelligence_payload(
            p,
            args.model_dump(mode='json', exclude_none=True),
            getattr(request, '_ingested_artifacts', None),
        )
        if steel_res.get('clarification_required'):
            clar_out = {
                'kind': 'engineering_clarification',
                'projectId': p.id,
                'title': 'Quick Plain-English Decisions Before Steel Design',
                'contextSummary': 'Answer these quick choices (or reply "use defaults") so we size the right steel building.',
                'detectedAmbiguities': list(steel_res['basis'].clarification_reasons or []),
                'questions': steel_res['questions'],
                'nextActionAfterAnswers': 'Call design_steel_structure with the chosen options.',
                'clarificationRequired': True,
                'saved': False,
            }
            clar_out['clarificationId'] = digest([owner, clar_out])
            return clar_out

        adapter = steel_res['adapter']
        basis = steel_res['basis']
        pkg = steel_res['package']
        doc = copy.deepcopy(pkg.document) if isinstance(pkg.document, dict) else {'components': []}
        doc_meta = doc.setdefault('metadata', {})
        doc_meta.setdefault('cde_state', 'WIP')
        doc_meta.setdefault('cde_suitability', 'S0')
        doc_meta['source_tool'] = 'design_steel_structure'
        qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True, require_math_to_bim_gates=True)

        doc['schema_version'] = 1
        doc['project_id'] = p.id
        doc['project_type'] = p.project_type
        doc.setdefault('units', p.units or 'metric')
        doc.setdefault(
            'origin',
            {
                'lng': float(p.origin_lng if p.origin_lng is not None else (p.center_lng if p.center_lng is not None else 73.8567)),
                'lat': float(p.origin_lat if p.origin_lat is not None else (p.center_lat if p.center_lat is not None else 18.5204)),
                'elevation_m': float(getattr(p, 'offset_h_m', None) or 0.0),
                'heading_deg': 0.0,
            },
        )
        dual_pre = adapter.format_dual_audience_output(pkg, project_id=p.id, revision_id=0)
        studios_meta = doc_meta.setdefault('studios', {})
        existing_struct_snap = dict(studios_meta.get('structural') or {})
        existing_struct_snap.update(
            {
                'studio_id': 'structural',
                'jurisdiction': basis.jurisdiction,
                'solver_backend': 'multi_code_steel_solver',
                'readiness_state': pkg.governance.readiness_state,
                'readiness_blockers': list(pkg.governance.readiness_blockers),
                'compliance_claim_allowed': bool(pkg.governance.compliance_claim_allowed),
                'assumed_inputs': list(basis.assumed_inputs),
                'metrics': dict(pkg.resolved_dimensions or {}),
                'owner_summary': dual_pre.owner_summary.model_dump(mode='json'),
                'engineer_deliverables': dual_pre.engineer_deliverables.model_dump(mode='json'),
                'bim_qa': {'passed': bool(qa.get('passed', True)), 'summary': qa.get('summary'), 'counts': qa.get('counts')},
                'views_2d': list(existing_struct_snap.get('views_2d') or (pkg.gate_report or {}).get('views_2d') or []),
                'schedules': list(existing_struct_snap.get('schedules') or (pkg.gate_report or {}).get('schedules') or []),
            }
        )
        studios_meta['structural'] = existing_struct_snap
        steel_views = list(existing_struct_snap.get('views_2d') or [])
        steel_scheds = list(existing_struct_snap.get('schedules') or [])
        result_extra = {
            'studio_id': 'structural',
            'cdeState': 'WIP',
            'status': 'staged',
            'title': basis.title,
            'archetype': basis.archetype,
            'resolvedDimensions': pkg.resolved_dimensions,
            'dualAudienceReport': dual_pre.model_dump(mode='json'),
            'ownerSummary': dual_pre.owner_summary.model_dump(mode='json'),
            'engineerDeliverables': dual_pre.engineer_deliverables.model_dump(mode='json'),
            'governance': dual_pre.governance_summary,
            'views2d': steel_views,
            'schedules': steel_scheds,
            'dstvNc1Url': dual_pre.engineer_deliverables.dstv_nc1_url,
            'dstvNc1Ready': dual_pre.engineer_deliverables.dstv_nc1_ready,
            'dstvLockReason': dual_pre.engineer_deliverables.dstv_lock_reason,
            'qaGate': {'passed': bool(qa.get('passed', True)), 'summary': qa.get('summary'), 'counts': qa.get('counts')},
            'mathToBimGates': ({k: v for k, v in pkg.gate_report.items() if k not in ('views_2d', 'schedules')} if isinstance(pkg.gate_report, dict) else pkg.gate_report),
            'escalation': pkg.escalation,
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='dual_audience_steel_report',
            owner_summary=str(dual_pre.owner_summary.headline if hasattr(dual_pre.owner_summary, 'headline') else basis.title),
            studio_id='structural',
            readiness_state=pkg.governance.readiness_state,
            changed_2d_count=len(steel_views),
            changed_3d_count=len(doc.get('components') or []),
            assumed_inputs=list(basis.assumed_inputs),
            staged_payload_extra={'candidate_doc': doc, 'bim_qa_mode': 'warn', 'result_template': result_extra},
            result_extra=result_extra,
        )
    if name == 'build_master_structure':
        from types import SimpleNamespace
        from app.domain.structure_intent import DimensionSpecification, ValidatedDesignBasis
        from app.services.design.assistant_design_orchestrator import AssistantDesignRequest, orchestrate_structure_from_brief
        from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
        from app.services.design.master_build_pipeline import (
            _resolve_project_site_context,
            build_0_to_100_stages,
            normalize_components_for_layers,
        )
        from app.services.design.semantic_intent import build_semantic_design_spec
        from app.services.design.unified_router import UnifiedStructureRouter

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        valid_jur = args.jurisdiction if args.jurisdiction in ("IN", "US", "EU", "UK", "ME") else "IN"
        site_ctx, _, _ = _resolve_project_site_context(db, p, args.soil_bearing_kpa, args.seismic_zone)
        overrides: dict[str, Any] = {
            k: v for k, v in {
                "floors": args.floors, "span_length_m": args.span_m, "width_m": args.width_m,
                "depth_m": args.depth_m, "length_m": args.length_m, "height_m": args.height_m,
                "foundation_type": args.foundation_type, "massing_style": args.massing_style,
                "roof_style": args.roof_style, "facade_style": args.facade_style,
                "structural_system": args.structural_system, "include_mepf": args.include_mepf,
            }.items() if v is not None
        }
        sem = build_semantic_design_spec(
            prompt_notes=args.brief_text, overrides=overrides, site_constraints=site_ctx,
            project_type=getattr(p, "project_type", None), master_registry_id=args.registry_id,
        )
        effective_registry = args.registry_id or sem.master_registry_id
        effective_brief = f"{effective_registry} {args.brief_text}".strip() if effective_registry else args.brief_text
        dim_vals: dict[str, int | float] = {}
        if args.floors is not None:
            dim_vals["floors"] = int(args.floors)
        elif "floors" in sem.dimensions and isinstance(sem.dimensions["floors"], int):
            dim_vals["floors"] = int(sem.dimensions["floors"])
        if args.width_m is not None:
            dim_vals["width_m"] = float(args.width_m)
        elif "width_m" in sem.dimensions:
            dim_vals["width_m"] = float(sem.dimensions["width_m"])
        if args.depth_m is not None:
            dim_vals["depth_m"] = float(args.depth_m)
        elif "depth_m" in sem.dimensions:
            dim_vals["depth_m"] = float(sem.dimensions["depth_m"])
        if args.length_m is not None:
            dim_vals["length_m"] = float(args.length_m)
        elif "length_m" in sem.dimensions:
            dim_vals["length_m"] = float(sem.dimensions["length_m"])
        if args.span_m is not None:
            dim_vals["span_m"] = float(args.span_m)
        elif "span_length_m" in sem.dimensions:
            dim_vals["span_m"] = float(sem.dimensions["span_length_m"])
        if args.height_m is not None:
            dim_vals["height_m"] = float(args.height_m)
        basis_kwargs: dict[str, Any] = {"jurisdiction": valid_jur}
        if args.soil_bearing_kpa is not None:
            basis_kwargs["soil_bearing_kpa"] = float(args.soil_bearing_kpa)
        if args.wind_speed_ms is not None:
            basis_kwargs["wind_speed_ms"] = float(args.wind_speed_ms)
        if args.seismic_zone:
            basis_kwargs["seismic_zone"] = str(args.seismic_zone)
        router = UnifiedStructureRouter()
        provisional_intent = StructureGenerationIntent(
            master_registry_id=effective_registry,
            brief=effective_brief,
            semantic_profile=sem.semantic_profile.model_dump(mode="json"),
            explicit_requirements=list(sem.explicit_overrides),
            design_basis=ValidatedDesignBasis(**basis_kwargs),
            foundation_type=args.foundation_type if args.foundation_type in ("pile_group", "stepped_footing", "raft", "abutment_spread", "strip_footing") else None,
            generation_mode="high_detail",
            execution_mode="sync_revision",
            idempotency_key=args.idempotency_key,
        )
        resolved_master, capability = router.resolve_intent(provisional_intent, p.project_type)
        cap_aliases = dict(capability.aliases)
        cap_bounds = capability.dimension_bounds
        if "depth_m" in cap_bounds and "length_m" not in cap_bounds:
            if "length_m" in dim_vals and (args.depth_m is None and ("depth_m" not in dim_vals or args.length_m is not None)):
                dim_vals["depth_m"] = float(dim_vals["length_m"])
            dim_vals.pop("length_m", None)
        filtered_dims: dict[str, int | float] = {}
        for dk, dv in dim_vals.items():
            mapped = cap_aliases.get(dk, dk)
            bound = cap_bounds.get(mapped)
            if bound is not None:
                filtered_dims[dk] = int(dv) if bound.integral else float(dv)
        intent = provisional_intent.model_copy(update={
            "capability_id": capability.capability_id,
            "master_registry_id": resolved_master.master_registry_id,
            "dimensions": DimensionSpecification(values=filtered_dims, provenance={k: "user_provided" for k in filtered_dims}),
            "foundation_type": resolved_master.foundation_type if capability.geometry_mode == "compiler" else None,
        })
        doc, output, _ = _compile_intent_in_memory(db, p, intent, scenario_name="Master Build Staged")
        label = str(resolved_master.subtype or capability.structure_form.replace("_", " ").title())
        cnum = int(capability.category_number or 1)
        comps = normalize_components_for_layers(doc.get("components") or [], label)
        stages = build_0_to_100_stages(comps, label)
        doc["components"] = comps
        bim_qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True, check_4d=True)
        req_m = AssistantDesignRequest(
            brief_text=effective_brief, master_registry_id=resolved_master.master_registry_id or effective_registry,
            jurisdiction=valid_jur, soil_bearing_kpa=args.soil_bearing_kpa, wind_speed_ms=args.wind_speed_ms,
            seismic_zone=args.seismic_zone, floors=args.floors, span_m=args.span_m, length_m=args.length_m,
            width_m=args.width_m, height_m=args.height_m, site_context=site_ctx, crs=site_ctx.get("crs"), include_binary_exports=False,
        )
        orch = orchestrate_structure_from_brief(req_m)
        interp = orch["interpretation"]
        boq = orch.get("boq_and_cost") or orch.get("boq") or {}
        lod_summary = orch.get("lod_status") or orch.get("lod_summary") or {}
        review = orch.get("engineering_review") or {}
        from app.services.governance.models import IndependentVerificationResult
        from app.services.governance.readiness import DesignReadinessStateMachine, evaluate_lod_status as _eval_gov_lod

        doc_meta = doc.setdefault("metadata", {})
        gov = orch.get("governance") or doc_meta.get("governance") or output.get("governance")
        dual = orch.get("dual_audience_report") or doc_meta.get("dual_audience_report") or output.get("dual_audience_report")
        completeness = orch.get("completeness_report") or doc_meta.get("completeness_report") or output.get("completeness_report")
        ind_ver = orch.get("independent_verification") or doc_meta.get("independent_verification") or output.get("independent_verification")
        code_cov = orch.get("code_coverage") or (gov.get("code_coverage") if isinstance(gov, dict) else None) or doc_meta.get("code_coverage") or output.get("code_coverage")
        solver_meta = orch.get("solver_meta") or doc_meta.get("solver_meta") or output.get("solver_meta") or {}

        has_unsupported = any(
            cov in ("UNSUPPORTED", "PARTIAL")
            for rec in (code_cov or [])
            if isinstance(rec, dict)
            for cov in (rec.get("check_coverage") or {}).values()
        )
        assumed_list: list[str] = list((gov.get("assumed_inputs") if isinstance(gov, dict) else None) or [])
        for m in (review.get("missing_inputs") or []):
            if isinstance(m, dict):
                txt = f"{m.get('field')}: {m.get('reason') or m.get('default_assumed') or m.get('message') or 'assumed'}"
                if txt not in assumed_list:
                    assumed_list.append(txt)
            elif m is not None and str(m) not in assumed_list:
                assumed_list.append(str(m))
        has_assumed = bool(assumed_list or args.soil_bearing_kpa is None)
        compliance_allowed = bool(isinstance(gov, dict) and gov.get("compliance_claim_allowed")) and not has_unsupported and not has_assumed
        iv_obj: IndependentVerificationResult | None = None
        if isinstance(ind_ver, dict):
            try:
                iv_obj = IndependentVerificationResult.model_validate(ind_ver)
            except Exception:
                iv_obj = None
        gov_lod = _eval_gov_lod(comps)
        lod_detailed = bool(gov_lod.get("lod_detailed")) or int(lod_summary.get("achieved_lod") or 0) >= 350
        audit_entries = (gov.get("audit_entries") or gov.get("audit_trail") or []) if isinstance(gov, dict) else []
        max_util = (
            max((float(e.get("utilization_ratio") or 0.0) for e in audit_entries if isinstance(e, dict)), default=None)
            if audit_entries
            else None
        )
        solver_converged = bool(solver_meta.get("converged")) and int(solver_meta.get("convergence_code", 0)) == 0 if solver_meta else False
        ids_passed = bool((doc_meta.get("ids_validation") or {}).get("passed", False))
        computed_readiness, readiness_blockers = DesignReadinessStateMachine.evaluate(
            has_geometry=bool(comps),
            lod_detailed=lod_detailed,
            has_assumed_inputs=has_assumed,
            bim_qa_passed=bool(bim_qa.get("passed", False)),
            critical_clashes=int(bim_qa.get("critical_clash_count") or 0),
            floating_parts=int(bim_qa.get("floating_parts_count") or 0),
            ids_passed=ids_passed,
            solver_converged=solver_converged,
            max_utilization=max_util,
            independent_verification=iv_obj,
            compliance_claim_allowed=compliance_allowed,
        )
        if isinstance(gov, dict):
            gov = {
                **gov,
                "readiness_state": computed_readiness,
                "readiness_blockers": list(dict.fromkeys([*(gov.get("readiness_blockers") or []), *readiness_blockers])),
                "compliance_claim_allowed": compliance_allowed,
            }

        spec_badges = list(
            orch.get("specialist_review_badges")
            or doc_meta.get("specialist_review_badges")
            or ((dual.get("specialist_review_badges") if isinstance(dual, dict) else None) or [])
        )
        zone_decomp = list(
            orch.get("zone_decomposition")
            or doc_meta.get("zone_decomposition")
            or ((dual.get("zone_decomposition") if isinstance(dual, dict) else None) or [])
        )
        doc_meta.update({
            "cde_state": "WIP", "cde_suitability": "S0", "cde_locked": False,
            "master_structure_id": resolved_master.master_registry_id or interp["matched_registry_id"],
            "structure_label": label, "category_title": interp["category_title"],
            "build_stages": stages, "lod_summary": lod_summary, "engineering_review": review,
            "bim_qa_gate": {k: bim_qa[k] for k in ("passed", "counts", "clash_readiness_score", "rebar_release_status", "summary") if k in bim_qa},
            "requirements_report": sem.requirements_report,
            **({"admission_mode": orch["admission_mode"]} if orch.get("admission_mode") else {}),
            **({"specialist_review_badges": spec_badges} if spec_badges else {}),
            **({"zone_decomposition": zone_decomp} if zone_decomp else {}),
            **({"governance": gov} if gov is not None else {}),
            **({"dual_audience_report": dual} if dual is not None else {}),
            **({"completeness_report": completeness} if completeness is not None else {}),
            **({"independent_verification": ind_ver} if ind_ver is not None else {}),
            **({"code_coverage": code_cov} if code_cov is not None else {}),
            **({"solver_meta": solver_meta} if solver_meta else {}),
        })
        result_extra = {
            "capabilityId": capability.capability_id,
            "masterStructureId": resolved_master.master_registry_id or interp["matched_registry_id"],
            "structureLabel": label,
            "categoryNumber": cnum,
            "categoryTitle": interp["category_title"],
            "jurisdiction": req_m.jurisdiction,
            "componentCount": len(comps),
            "buildStages": stages,
            "lodSummary": lod_summary,
            "requirementsReport": sem.requirements_report,
            "readinessState": computed_readiness,
            "complianceClaimAllowed": compliance_allowed,
            "qaGate": {k: bim_qa[k] for k in ("passed", "counts", "clash_readiness_score", "rebar_release_status", "summary") if k in bim_qa},
            "boqSummary": {"currency": boq.get("currency", "INR"), "estimatedCostLocal": boq.get("estimated_cost_local", boq.get("total_cost_local", 0.0)), "totalVolumeM3": boq.get("total_volume_m3", 0.0), "totalMassTons": boq.get("total_mass_tons", 0.0)},
            "progressiveReveal": True,
            **({"admissionMode": orch["admission_mode"]} if orch.get("admission_mode") else {}),
            **({"specialistReviewBadges": spec_badges} if spec_badges else {}),
            **({"zoneDecomposition": zone_decomp} if zone_decomp else {}),
            **({"governance": gov} if gov is not None else {}),
            **({"dualAudienceReport": dual} if dual is not None else {}),
            **({"ownerSummary": dual.get("owner_summary")} if isinstance(dual, dict) and dual.get("owner_summary") else {}),
            **({"engineerDeliverables": dual.get("engineer_deliverables")} if isinstance(dual, dict) and dual.get("engineer_deliverables") else {}),
            **({"completenessReport": completeness} if completeness is not None else {}),
            **({"independentVerification": ind_ver} if ind_ver is not None else {}),
            **({"codeCoverage": code_cov} if code_cov is not None else {}),
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='master_build_0_to_100',
            owner_summary=f"Prepared Master Structure '{label}' ({len(comps)} components) for owner acceptance.",
            readiness_state=computed_readiness,
            changed_3d_count=len(comps),
            assumed_inputs=assumed_list,
            staged_payload_extra={"candidate_doc": doc, "bim_qa_mode": "enforce", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'generate_3d_model':
        from app.core.project_catalog import asset_supports_generation
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief
        from app.services.design.unified_router import UnifiedStructureRouter, intent_from_legacy_parameters

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        site_constraints = synthesize_site_constraints(
            p, db=db, user_id=getattr(owner, "id", owner if isinstance(owner, int) else None)
        )
        computed_len_m = (
            round(float(args.span_count) * float(args.pier_spacing_m), 1)
            if (args.span_count and args.pier_spacing_m and p.alignment_geojson is None)
            else None
        )
        overrides: dict[str, Any] = {
            k: v
            for k, v in {
                'length_m': computed_len_m,
                'deck_width_m': args.deck_width_m,
                'width_m': args.width_m if args.width_m is not None else args.building_width_m,
                'depth_m': args.depth_m if args.depth_m is not None else args.building_depth_m,
                'clearance_m': args.clearance_m,
                'pier_spacing_m': args.pier_spacing_m,
                'girder_count': args.girder_count,
                'floors': args.floors,
                'span_count': args.span_count,
                'bay_spacing_m': args.bay_spacing_m,
                'floor_height_m': args.floor_height_m,
                'include_rebar_detail': args.include_rebar_detail,
                'include_lighting': args.include_lighting,
                'massing_style': args.massing_style,
                'roof_style': args.roof_style,
                'facade_style': args.facade_style,
                'structural_system': args.structural_system,
                'include_mepf': args.include_mepf,
                'include_basement': args.include_basement,
                'include_balconies': args.include_balconies,
                'include_helipad': args.include_helipad,
                'include_solar_canopy': args.include_solar_canopy,
                'idempotency_key': args.idempotency_key,
                'site_bearing_deg': args.site_bearing_deg,
            }.items()
            if v is not None
        }
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.prompt_notes,
            structure_type=args.structure_type,
            archetype=args.archetype,
            foundation_type=args.foundation_type,
            superstructure_system=args.superstructure_system,
            roof_or_deck_type=args.roof_or_deck_type,
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        spec = brief.design_spec
        if args.design_spec:
            merged_spec = spec.model_dump()
            merged_spec.update({k: v for k, v in args.design_spec.items() if v is not None})
            spec = UniversalStructuralSpec.model_validate(merged_spec)
        if not args.structure_type and not args.archetype and not args.design_spec and not (args.prompt_notes or '').strip() and p.project_type in ('unclassified', '', None):
            UnifiedStructureRouter().resolve_intent(StructureGenerationIntent(brief=''), p.project_type)
        effective_ptype = args.structure_type or (spec.project_type if spec.project_type else p.project_type)
        if p.project_type not in ('unclassified', '', None) and not args.structure_type:
            effective_ptype = p.project_type
        if not asset_supports_generation(effective_ptype):
            raise ValueError(f'3D generation is unsupported for project type {effective_ptype}')
        brief_summary = brief.model_dump(exclude={'design_spec'})
        avoid_stations = list(site_constraints.get('avoidStations') or []) if args.avoid_crossing_stations else []
        computed_math = _compute_engineering_math(spec, _site_metrics(p))
        legacy_params: dict[str, Any] = {
            **overrides, 'archetype': spec.archetype, 'foundation_type': spec.foundation_type,
            'superstructure_system': spec.superstructure_system, 'roof_or_deck_type': spec.roof_or_deck_type,
            'custom_modules': args.custom_modules, 'semantic_profile': spec.semantic_profile.model_dump(mode='json'),
            'design_spec': {k: v for k, v in spec.model_dump(mode='json').items() if k != 'dimensions'},
        }
        if args.structure_type is not None:
            legacy_params['structure_type'] = args.structure_type
        legacy_intent = intent_from_legacy_parameters(
            p.project_type, legacy_params, generation_mode='high_detail', execution_mode='sync_revision', brief=args.prompt_notes,
        )
        doc, _, prepared = _compile_intent_in_memory(db, p, legacy_intent, scenario_name=args.scenario_name)
        doc.setdefault('metadata', {})['engineering_brief'] = brief_summary
        doc['metadata']['design_spec'] = spec.model_dump(mode='json')
        result_extra = {
            'cdeState': 'WIP',
            'structureType': p.project_type,
            'archetype': spec.archetype,
            'foundationType': spec.foundation_type,
            'superstructureSystem': spec.superstructure_system,
            'massingStyle': spec.semantic_profile.massing_style,
            'roofStyle': spec.semantic_profile.roof_style,
            'facadeStyle': spec.semantic_profile.facade_style,
            'capabilityId': legacy_intent.capability_id,
            'generationRequestHash': prepared.generation_request_hash,
            'status': 'staged',
            'hasBoundary': p.boundary_geojson is not None,
            'hasAlignment': p.alignment_geojson is not None,
            'avoidStations': avoid_stations,
            'engineeringBrief': brief_summary,
            'computedEngineeringMath': computed_math,
            'componentCount': len(doc.get('components') or []),
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='design_generation',
            owner_summary=f"Prepared {spec.archetype} 3D model ({len(doc.get('components') or [])} components) for owner acceptance.",
            readiness_state="PRELIMINARY",
            changed_3d_count=len(doc.get('components') or []),
            staged_payload_extra={'candidate_doc': doc, 'scenario_name': args.scenario_name, 'bim_qa_mode': 'warn', 'result_template': result_extra},
            result_extra=result_extra,
        )
    if name == 'inspect_3d_model':
        import math
        from app.db.models import DesignScenario
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            return {'projectId': p.id, 'hasModel': False, 'issues': ['No saved 3D model revision exists yet. Call generate_3d_model first.']}
        comps = rev.document_json.get('components') or []
        layers: dict[str, int] = {}
        min_pt = [float('inf'), float('inf'), float('inf')]
        max_pt = [float('-inf'), float('-inf'), float('-inf')]
        deck_zs: list[float] = []
        deck_pitches: list[float] = []
        deck_yaws: list[float] = []
        for c in comps:
            cat = str(c.get('category') or 'misc')
            layers[cat] = layers.get(cat, 0) + 1
            tr = c.get('transform') or {}
            pos = tr.get('position') or [0, 0, 0]
            rot = tr.get('rotation_deg') or [0, 0, 0]
            for idx in range(3):
                val = float(pos[idx])
                min_pt[idx] = min(min_pt[idx], val)
                max_pt[idx] = max(max_pt[idx], val)
            if cat == 'deck' or str(c.get('name') or '').startswith('deck_slab'):
                deck_zs.append(float(pos[2]))
                deck_pitches.append(abs(float(rot[1])) if len(rot) > 1 else 0.0)
                deck_yaws.append(float(rot[2]) if len(rot) > 2 else 0.0)
        issues: list[str] = []
        if not comps:
            issues.append('Saved model revision contains 0 components.')
        if p.project_type in ('bridge', 'flyover'):
            has_super = any(layers.get(k, 0) > 0 for k in ('steel', 'girders', 'trusses', 'cables', 'bearings', 'diaphragms', 'railings'))
            has_concrete = any(layers.get(k, 0) > 0 for k in ('concrete', 'abutments', 'wingwalls', 'deck'))
            if not has_super:
                issues.append('Missing longitudinal superstructure girders, bearings, diaphragms, or railings.')
            if not has_concrete:
                issues.append('Missing concrete deck, end abutments, or wingwalls.')
            if layers.get('piers', 0) == 0:
                issues.append('Missing pier columns.')
            if layers.get('pier_caps', 0) == 0 and layers.get('piers', 0) > 0:
                issues.append('Missing pier caps.')
        elif p.project_type == 'building':
            has_cols = any(layers.get(k, 0) > 0 for k in ('columns', 'piers', 'steel', 'concrete'))
            has_slabs = any(layers.get(k, 0) > 0 for k in ('slabs', 'deck', 'roof', 'beams', 'concrete'))
            has_found = any(layers.get(k, 0) > 0 for k in ('foundations', 'footings', 'piles', 'pile_caps', 'raft', 'subsurface'))
            if not has_cols:
                issues.append('Missing vertical load-bearing columns or primary frame.')
            if not has_slabs:
                issues.append('Missing floor slabs, roof deck, or framing beams.')
            if not has_found:
                issues.append('Missing subsurface foundation elements (raft/footings/piles).')
        bim_layers_present = {
            'subsurface': any(layers.get(k, 0) > 0 for k in ('foundation', 'foundations', 'footings', 'piles', 'pile_caps', 'raft', 'abutments', 'wingwalls', 'subsurface', 'excavation')),
            'primaryCore': any(layers.get(k, 0) > 0 for k in ('piers', 'pier_caps', 'columns', 'beams', 'girders', 'trusses', 'bearings', 'shear_core', 'steel', 'concrete')),
            'internalDetail': any(layers.get(k, 0) > 0 for k in ('rebar', 'diaphragms', 'tendons', 'bracing', 'gussets')),
            'decksSlabs': any(layers.get(k, 0) > 0 for k in ('deck', 'slabs', 'roof', 'ramps', 'stairs', 'roadway')),
            'outerFinishes': any(layers.get(k, 0) > 0 for k in ('railings', 'barriers', 'lighting', 'cables', 'glazing', 'facade', 'cladding', 'finishes')),
        }
        bim_layer_count = sum(1 for v in bim_layers_present.values() if v)
        completeness_score = max(0, min(100, (100 if comps else 0) - len(issues) * 18 - (5 - bim_layer_count) * 4))
        max_pitch_deg = round(max(deck_pitches), 2) if deck_pitches else 0.0
        max_grade_pct = round(math.tan(math.radians(max_pitch_deg)) * 100.0, 2) if max_pitch_deg > 0 else 0.0
        max_turn_step_deg = 0.0
        for yi in range(1, len(deck_yaws)):
            d_yaw = abs((deck_yaws[yi] - deck_yaws[yi - 1] + 180.0) % 360.0 - 180.0)
            max_turn_step_deg = max(max_turn_step_deg, d_yaw)
        if deck_zs and min(deck_zs) > 2.5 and max_pitch_deg < 0.2:
            issues.append(f'Missing entry/exit approach slopes: deck ends sit at +{round(min(deck_zs), 2)} m with 0% ramp pitch.')
        if max_grade_pct > 7.5:
            issues.append(f'Steep approach ramp grade detected ({max_grade_pct}% > 7.5% highway limit).')
        if max_turn_step_deg > 12.0:
            issues.append(f'Sharp unsmoothed horizontal bend detected ({round(max_turn_step_deg, 1)} deg step between deck segments).')
        flat_stays = [
            str(c.get('id'))
            for c in comps
            if (c.get('universal') or {}).get('geometry', {}).get('profile') == 'cable_stay'
            and all(abs(float(v)) < 1.0 for v in ((c.get('transform') or {}).get('rotation_deg') or [0, 0, 0]))
        ]
        if flat_stays:
            issues.append(f"Found {len(flat_stays)} unpitched stay cable(s) lacking diagonal 3D rotation ({', '.join(flat_stays[:2])}).")

        scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
        meta = rev.document_json.get('metadata') or {}
        scen_params = (scen.input_parameters_json if scen else {}) or {}
        brief = meta.get('engineering_brief') or scen_params.get('engineering_brief')
        spec_meta = meta.get('design_spec') or scen_params.get('design_spec')
        dims_meta = (spec_meta or {}).get('dimensions') or {}
        span_len = float(dims_meta.get('span_length_m') or scen_params.get('pier_spacing_m') or 0.0)
        girder_d = max(1.1, min(3.2, round(span_len / 20.0, 2))) if span_len > 0 else None
        engineering_audit = {
            'completenessScore': completeness_score,
            'bimLayerCoverage': bim_layers_present,
            'bimLayerCount': bim_layer_count,
            'deckSegmentCount': len(deck_zs),
            'deckZMinM': round(min(deck_zs), 2) if deck_zs else None,
            'deckZMaxM': round(max(deck_zs), 2) if deck_zs else None,
            'maxApproachPitchDeg': max_pitch_deg,
            'maxApproachGradePct': max_grade_pct,
            'maxCurveStepDeg': round(max_turn_step_deg, 2),
            'spanLengthM': round(span_len, 2) if span_len else None,
            'girderDepthM': girder_d,
            'spanToDepthRatio': round(span_len / girder_d, 1) if (span_len and girder_d) else None,
            'pierComponents': layers.get('piers', 0),
            'abutmentComponents': layers.get('abutments', 0),
            'bearingComponents': layers.get('bearings', 0),
            'cableComponents': layers.get('cables', 0),
        }
        from app.services.design.bbs_and_clash import check_internal_rebar_clearances, generate_bar_bending_schedule
        from app.services.design.steel_fabrication import (
            check_steel_connections_and_load_path,
            generate_steel_fabrication_schedule,
            has_structural_steel,
        )
        rebar_clearance = check_internal_rebar_clearances(comps)
        bbs_summary = generate_bar_bending_schedule(comps)
        steel_fab = None
        steel_audit = None
        if has_structural_steel(comps):
            steel_fab = generate_steel_fabrication_schedule(comps)
            steel_audit = check_steel_connections_and_load_path(comps)
            for s_iss in steel_audit.get('issues', [])[:3]:
                issues.append(s_iss['detail'])
        if rebar_clearance.get('cover_violations'):
            issues.extend(rebar_clearance['cover_violations'][:3])
        if rebar_clearance.get('pt_rebar_clashes', 0) > 0:
            issues.append(f"Detected {rebar_clearance['pt_rebar_clashes']} PT-duct vs web-rebar clearance clash(es) (< 15 mm).")
        if rebar_clearance.get('release_status') == 'BLOCKED':
            issues.append(f"Rebar Release Gate BLOCKED: {'; '.join(rebar_clearance.get('blocking_reasons', [])[:2])}")
        return {
            'projectId': p.id,
            'projectType': p.project_type,
            'revisionId': rev.id,
            'revisionNumber': rev.revision_number,
            'scenarioId': rev.design_scenario_id,
            'hasModel': True,
            'componentCount': len(comps),
            'layers': layers,
            'boundingBox': {'min': [round(v, 2) for v in min_pt], 'max': [round(v, 2) for v in max_pt]} if comps else None,
            'engineeringAudit': engineering_audit,
            'rebarClearanceAudit': rebar_clearance,
            'barBendingSchedule': bbs_summary,
            'steelFabricationSchedule': steel_fab,
            'steelConnectionAudit': steel_audit,
            'currentParameters': {k: v for k, v in scen_params.items() if k not in ('design_spec', 'engineering_brief')},
            'archetype': meta.get('archetype') or (spec_meta or {}).get('archetype'),
            'hasEngineeringBrief': bool(brief),
            'siteMetrics': _site_metrics(p),
            'issues': issues,
            'note': 'Complete mathematical engineering audit, rebar/PT clearance check, Bar Bending Schedule (BBS), and Steel Fabrication Schedule / 3D connection audit (when steel is present) are included above. Do NOT paginate list_saved_components unless inspecting one specific component ID.',
        }
    if name == 'run_structural_check':
        from app.db.models import DesignScenario
        from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            return {'projectId': p.id, 'hasModel': False, 'status': 'UNAVAILABLE', 'message': 'No saved 3D model revision exists yet.'}
        scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
        meta = rev.document_json.get('metadata') or {}
        scen_params = (scen.input_parameters_json if scen else {}) or {}
        spec_meta = meta.get('design_spec') or scen_params.get('design_spec') or {}
        dims_meta = dict(spec_meta.get('dimensions') or {})
        for k_src, k_dst in (('floors', 'floors'), ('width_m', 'width_m'), ('depth_m', 'depth_m'), ('deck_width_m', 'width_m'), ('pier_spacing_m', 'span_length_m'), ('clearance_m', 'clearance_m'), ('height_m', 'height_m')):
            if k_dst not in dims_meta and scen_params.get(k_src) is not None:
                dims_meta[k_dst] = scen_params[k_src]
        archetype = (
            meta.get('archetype')
            or spec_meta.get('archetype')
            or scen_params.get('archetype')
            or meta.get('structure_form')
            or (
                'building_rcc_frame' if p.project_type in ('building', 'residential', 'commercial', 'institutional')
                else 'road_corridor' if p.project_type == 'road'
                else 'pipeline_corridor' if p.project_type == 'pipeline'
                else 'box_culvert' if p.project_type == 'culvert'
                else 'retaining_wall' if p.project_type == 'retaining_wall'
                else 'flyover_viaduct' if p.project_type == 'flyover'
                else p.project_type if p.project_type != 'unclassified'
                else 'bridge_i_girder'
            )
        )
        comps = rev.document_json.get('components') or rev.document_json.get('objects') or []
        is_building = archetype in ('building_rcc_frame', 'building_steel_frame', 'industrial_truss_shed') or p.project_type == 'building'
        live_kpa = min(float(args.live_load_kpa), 10.0) if (is_building and float(args.live_load_kpa) == 12.0) else float(args.live_load_kpa)
        cfg = DesignBasisConfig(
            soil_sbc_kpa=float(args.soil_bearing_kpa),
            live_load_kpa=live_kpa,
        )
        audit_out = run_engineering_code_audit(comps, archetype=archetype, dims=dims_meta, config=cfg)
        return {
            'projectId': p.id,
            'revisionId': rev.id,
            'archetype': archetype,
            'classification': 'CODE_BASED_3D_STIFFNESS_AUDIT',
            'overallStatus': audit_out['overallStatus'],
            'maxUtilization': audit_out['maxUtilization'],
            'designBasis': audit_out['designBasis'],
            'solverSummary': audit_out['solverSummary'],
            'checks': audit_out['checks'],
            'steelFabricationSchedule': audit_out['steelFabricationSchedule'],
            'steelConnectionAudit': audit_out['steelConnectionAudit'],
            'note': audit_out['disclaimer'],
        }
    if name == 'audit_reinforcement':
        from app.services.design.bbs_and_clash import (
            check_internal_rebar_clearances,
            generate_bar_bending_schedule,
        )
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter(ModelRevision.project_id == p.id).order_by(ModelRevision.id.desc()).first()
        if rev is None or not isinstance(rev.document_json, dict):
            raise ValueError('No saved 3D model revision exists yet. Build and save a structural model first.')
        comps = rev.document_json.get('components') or rev.document_json.get('objects') or []
        audit = check_internal_rebar_clearances(
            comps,
            code_profile_id=args.code_profile_id,
            seismic_zone=args.seismic_zone,
            exposure_class=args.exposure_class,
            max_aggregate_mm=args.max_aggregate_mm,
            vibrator_needle_mm=args.vibrator_needle_mm,
        )
        bbs = generate_bar_bending_schedule(
            comps,
            code_profile_id=args.code_profile_id,
        )
        return {
            'projectId': p.id,
            'revisionId': rev.id,
            'codeProfileId': args.code_profile_id,
            'releaseStatus': audit.get('release_status'),
            'blockingReasons': audit.get('blocking_reasons'),
            'validationSummary': audit.get('validation_summary'),
            'findings': (audit.get('findings') or [])[:40],
            'constructability': audit.get('constructability'),
            'barBendingSchedule': {
                'codeProfileId': bbs.get('code_profile_id'),
                'schedulingStandard': bbs.get('scheduling_standard'),
                'totalWeightKg': bbs.get('total_weight_kg'),
                'totalBarSegments': bbs.get('total_bar_segments'),
                'uniqueMarks': len(bbs.get('rows') or []),
                'bars': (bbs.get('rows') or [])[:30],
            },
            'disclaimer': audit.get('disclaimer'),
        }
    if name == 'compare_scenarios':
        from app.db.models import DesignScenario, QuantityEstimate
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        q = db.query(DesignScenario).filter(DesignScenario.project_id == p.id, DesignScenario.status == 'completed').order_by(DesignScenario.id.desc())
        scenarios = q.limit(6).all()
        if args.scenario_a_id and args.scenario_b_id:
            picked = [s for s in scenarios if s.id in (args.scenario_a_id, args.scenario_b_id)]
            if len(picked) < 2:
                picked = db.query(DesignScenario).filter(DesignScenario.project_id == p.id, DesignScenario.id.in_([args.scenario_a_id, args.scenario_b_id])).all()
        else:
            picked = scenarios[:4]
        rows = []
        for s in picked:
            est = db.query(QuantityEstimate).filter_by(design_scenario_id=s.id).order_by(QuantityEstimate.id.desc()).first()
            ip = s.input_parameters_json or {}
            tl = ((s.design_output_json or {}).get('calculated') or {}).get('timeline') or {}
            tl_months = tl.get('estimated_months') if isinstance(tl, dict) else None
            rows.append({
                'scenarioId': s.id,
                'name': s.name,
                'archetype': ip.get('archetype') or p.project_type,
                'foundationType': ip.get('foundation_type'),
                'deckWidthM': ip.get('deck_width_m') or ip.get('width_m'),
                'clearanceM': ip.get('clearance_m'),
                'spanCount': ip.get('span_count'),
                'concreteM3': round(float(est.concrete_m3), 1) if est else None,
                'steelKg': round(float(est.steel_kg), 1) if est else None,
                'excavationM3': round(float(est.excavation_m3), 1) if est else None,
                'totalCostEstimate': round(float(est.total_cost_estimate), 0) if est else None,
                'timelineMonths': round(float(tl_months), 1) if tl_months is not None else None,
            })
        deltas = None
        if len(rows) >= 2 and rows[0]['totalCostEstimate'] is not None and rows[1]['totalCostEstimate'] is not None:
            deltas = {
                'scenarioA': rows[0]['scenarioId'],
                'scenarioB': rows[1]['scenarioId'],
                'costDelta': round(rows[0]['totalCostEstimate'] - rows[1]['totalCostEstimate'], 0),
                'concreteDeltaM3': round((rows[0]['concreteM3'] or 0) - (rows[1]['concreteM3'] or 0), 1),
                'steelDeltaKg': round((rows[0]['steelKg'] or 0) - (rows[1]['steelKg'] or 0), 1),
            }
        return {'projectId': p.id, 'comparedCount': len(rows), 'scenarios': rows, 'deltas': deltas}
    if name == 'explore_architecture_options':
        import os
        from app.services.assistant.architectural_site_physics import audit_architectural_mistakes
        from app.services.assistant.site_intelligence import analyze_site, parcel_metrics_from_geojson
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        floors = max(1, int(args.target_floors))
        site_info = analyze_site(
            p,
            buffer_m=250.0,
            include_architectural=True,
            include_live_climate=not bool(os.environ.get("PYTEST_CURRENT_TEST")),
            db=db,
            user_id=getattr(owner, "id", owner if isinstance(owner, int) else None),
            requested_floors=floors,
        )
        parcel = site_info.get('parcelGeometry') or parcel_metrics_from_geojson(getattr(p, 'boundary_geojson', None)) or {}
        surrounding = site_info.get('surroundingContext') or {}
        terr = site_info.get('terrainProfile') or {}
        arch = site_info.get('architecturalAnalysis') or {}
        core_el = arch.get('coreElements') or {}
        env = core_el.get('buildableEnvelope') or {}
        synth = arch.get('synthesis') or {}
        solar = core_el.get('solarGeometry') or {}

        gross_area = float(parcel.get('areaSqm') or 900.0)
        bw = float(env.get('inscribedMaxWidthM') or round(float(parcel.get('widthM') or 30.0) * 0.78, 1))
        bd = float(env.get('inscribedMaxDepthM') or round(float(parcel.get('depthM') or 30.0) * 0.78, 1))
        net_area = float(env.get('netBuildableAreaSqm') or round(bw * bd, 1))
        eroded_bearing = float(env.get('erodedBearingDeg') if env.get('erodedBearingDeg') is not None else (parcel.get('parcelBearingDeg') or 0.0))
        opt_bearing = float(synth.get('optimalOrientationDeg') if synth.get('optimalOrientationDeg') is not None else eroded_bearing)
        entry_dir = synth.get('primaryEntrySide') or (surrounding.get('nearestRoads') or [{}])[0].get('direction') or 'S'
        core_side = synth.get('serviceCoreSide') or 'W'
        shaded_sides = list(synth.get('solarShadingSides') or ['W'])
        trees_in = int(surrounding.get('treesInsideParcel') or 0)
        trees_near = int(surrounding.get('treesNearby') or 0)
        slope_pct = float(terr.get('effectiveSlopePct') or terr.get('slopePct') or 0.0)
        clim = core_el.get('climateMicroclimate') or {}
        overshadow = solar.get('overshadowingRisk') == 'HIGH'

        def _fit_dims(scale_w: float, scale_d: float) -> tuple[float, float]:
            return (round(max(4.0, bw * scale_w), 1), round(max(4.0, bd * scale_d), 1))

        podium_w, podium_d = _fit_dims(0.94, 0.92)
        court_w, court_d = _fit_dims(0.96, 0.94)
        l_w, l_d = _fit_dims(0.94, 0.92)
        pav_w, pav_d = _fit_dims(0.76, 0.74)

        def _solar_score(style_bearing: float, has_court: bool, has_setback: bool) -> int:
            delta = abs(((style_bearing - opt_bearing + 90.0) % 180.0) - 90.0)
            base = 92 - int(round(delta * 0.35))
            if overshadow and has_setback:
                base += 4
            if trees_in > 0 and has_court:
                base += 3
            return max(60, min(98, base))

        slope_label = 'Stepped Plinth Pavilion' if slope_pct > 5.0 else 'Low-Rise Landscaped Pavilion'
        podium_floors = floors + 2 if floors < 8 else floors
        courtyard_floors = max(3, floors - 1)
        pav_floors = min(3, floors)

        raw_options = [
            {
                'massingStyle': 'podium_tower',
                'label': 'Podium + Setback Tower (Solar & Scale Buffered)',
                'podiumFloors': min(2, floors),
                'totalFloors': podium_floors,
                'footprintWidthM': podium_w,
                'footprintDepthM': podium_d,
                'coveragePct': round(min(98.0, (podium_w * podium_d / max(1.0, gross_area)) * 100.0), 1),
                'far': round((podium_w * podium_d / max(1.0, gross_area)) * (min(2, floors) + 0.46 * max(1, podium_floors - 2)), 2),
                'facadeBearingDeg': eroded_bearing,
                'entranceFrontage': entry_dir,
                'corePlacementSide': core_side,
                'shadedFacadeSide': '/'.join(shaded_sides),
                'solarAlignmentScore': _solar_score(eroded_bearing, False, True),
                'frontageFitScore': 94,
                'setbackCompliant': podium_w * podium_d <= net_area * 1.02,
                'treePreservationOk': trees_in == 0,
                'bestFor': f'Maximizes {args.program} density inside eroded setbacks while stepping upper massing back for daylight and neighbor scale.',
            },
            {
                'massingStyle': 'courtyard',
                'label': 'Passive Solar & Tree-Court Block',
                'totalFloors': courtyard_floors,
                'footprintWidthM': court_w,
                'footprintDepthM': court_d,
                'coveragePct': round(min(95.0, (court_w * court_d * 0.64 / max(1.0, gross_area)) * 100.0), 1),
                'far': round((court_w * court_d * 0.64 / max(1.0, gross_area)) * courtyard_floors, 2),
                'facadeBearingDeg': opt_bearing,
                'entranceFrontage': entry_dir,
                'corePlacementSide': core_side,
                'shadedFacadeSide': '/'.join(shaded_sides),
                'solarAlignmentScore': _solar_score(opt_bearing, True, False),
                'frontageFitScore': 90,
                'setbackCompliant': True,
                'treePreservationOk': True,
                'bestFor': f'Preserves on-site trees ({trees_in} inside, {trees_near} nearby) in central court; tuned for {clim.get("climateRegime", "passive").replace("_", " ").lower()} cross-ventilation.',
            },
            {
                'massingStyle': 'l_shape',
                'label': 'L-Shape Street-Frontage + Quiet Garden Wing',
                'totalFloors': floors,
                'footprintWidthM': l_w,
                'footprintDepthM': l_d,
                'coveragePct': round(min(92.0, (l_w * l_d * 0.72 / max(1.0, gross_area)) * 100.0), 1),
                'far': round((l_w * l_d * 0.72 / max(1.0, gross_area)) * floors, 2),
                'facadeBearingDeg': eroded_bearing,
                'entranceFrontage': entry_dir,
                'corePlacementSide': core_side,
                'shadedFacadeSide': '/'.join(shaded_sides),
                'solarAlignmentScore': _solar_score(eroded_bearing, False, True),
                'frontageFitScore': 95,
                'setbackCompliant': True,
                'treePreservationOk': True,
                'bestFor': f'Faces {entry_dir} public street cleanly while shielding calm outdoor plaza/swale away from noisy edge.',
            },
            {
                'massingStyle': 'pavilion',
                'label': slope_label,
                'totalFloors': pav_floors,
                'footprintWidthM': pav_w,
                'footprintDepthM': pav_d,
                'coveragePct': round(min(85.0, (pav_w * pav_d / max(1.0, gross_area)) * 100.0), 1),
                'far': round((pav_w * pav_d / max(1.0, gross_area)) * pav_floors, 2),
                'facadeBearingDeg': opt_bearing,
                'entranceFrontage': entry_dir,
                'corePlacementSide': core_side,
                'shadedFacadeSide': '/'.join(shaded_sides),
                'solarAlignmentScore': _solar_score(opt_bearing, True, True),
                'frontageFitScore': 88,
                'setbackCompliant': True,
                'treePreservationOk': True,
                'bestFor': (
                    f'Follows {slope_pct:.1f}% ground grade with split-plinth terraces and low runoff disturbance.'
                    if slope_pct > 5.0
                    else 'Minimum impervious footprint preserving mature canopy & natural stormwater swales with wide overhangs.'
                ),
            },
        ]

        _style_traits = {
            'podium_tower': ("building_steel_frame", "composite_steel_rcc", "flat", "curtain_wall"),
            'courtyard': ("building_rcc_frame", "rcc_moment_frame", "flat", "louvered_brise_soleil"),
            'l_shape': ("building_rcc_frame", "rcc_moment_frame", "flat", "precast_ribbed"),
            'pavilion': ("building_steel_frame", "timber_glulam", "gable" if slope_pct > 5.0 else "cantilever_canopy", "open_colonnade"),
        }
        for opt in raw_options:
            o_arch, o_sys, o_roof, o_fac = _style_traits.get(
                opt['massingStyle'],
                ("building_rcc_frame", "rcc_moment_frame", "flat", "mixed"),
            )
            opt['archetype'] = o_arch
            opt['structuralSystem'] = o_sys
            opt['roofStyle'] = o_roof
            opt['facadeStyle'] = o_fac
            opt['generatePrompt'] = (
                f"Generate building ({opt['label']}): structure_type=building, archetype={o_arch}, "
                f"massing_style={opt['massingStyle']}, structural_system={o_sys}, roof_style={o_roof}, "
                f"facade_style={o_fac}, {opt['totalFloors']} floors, "
                f"{opt['footprintWidthM']}m x {opt['footprintDepthM']}m footprint, "
                f"site_bearing_deg={opt['facadeBearingDeg']}, entry facing {entry_dir}, "
                f"service core on {core_side}, solar shading on {opt['shadedFacadeSide']}, include_mepf=true, full 5-layer BIM."
            )

        option_audits = audit_architectural_mistakes(
            core_el,
            synth,
            raw_options,
            requested_floors=floors,
        ) if core_el and synth else (arch.get('mistakesAudit') or [])

        return {
            'kind': 'architectural_site_analysis',
            'projectId': p.id,
            'parcelGeometry': parcel,
            'surroundingContext': surrounding,
            'terrainProfile': terr,
            'coreElements': core_el,
            'synthesis': synth,
            'mistakesAudit': option_audits,
            'evidenceBoundaries': arch.get('evidenceBoundaries') or [],
            'diagramData': arch.get('diagramData'),
            'options': raw_options,
            'note': (
                'Present the architectural site analysis across 3 pillars: (1) Core Elements Studied, '
                '(2) Constraint-Driven Synthesis (orientation, setback polygon, frontage vs service split, core buffer), '
                'and (3) Common Mistakes Avoided + UNKNOWN ground/zoning boundaries, citing viewport features and offering the fitted options.'
            ),
        }
    if name == 'analyze_site_context':
        import os
        from app.services.assistant.site_intelligence import analyze_site
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        return analyze_site(
            p,
            buffer_m=args.buffer_m,
            include_architectural=True,
            include_live_climate=not bool(os.environ.get("PYTEST_CURRENT_TEST")),
            db=db,
            user_id=getattr(owner, "id", owner if isinstance(owner, int) else None),
        )
    if name == 'plan_earthworks_grading':
        from app.services.assistant.site_intelligence import plan_earthworks
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        return plan_earthworks(
            p,
            target_elevation_m=args.target_elevation_m,
            pad_width_m=args.pad_width_m,
            db=db,
            user_id=getattr(owner, "id", owner if isinstance(owner, int) else None),
        )
    if name == 'patch_selected_zone':
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        target_ids = list(args.component_ids or [])
        if args.use_current_selection and not target_ids:
            target_ids = list(request.selected_ids or [])
        doc, affected_ids = _build_zone_patch_doc_in_memory(
            p,
            rev,
            component_ids=target_ids or None,
            category=args.category,
            name_contains=args.name_contains,
            zone_bounds=args.zone_bounds.model_dump() if args.zone_bounds else None,
            translate_m=args.translate_m,
            scale_size=args.scale_size,
            set_size_m=args.set_size_m,
            set_color=args.set_color,
            set_material_name=args.set_material_name,
            set_visibility=args.set_visibility,
            delete_matched=args.delete_matched,
            patch_summary=args.patch_summary,
        )
        result_extra = {
            "operation": "patch_selected_zone",
            "affectedCount": len(affected_ids),
            "affectedComponentIds": affected_ids[:25],
            "deleted": args.delete_matched,
            "summary": args.patch_summary or f"Prepared surgical patch across {len(affected_ids)} component(s) for owner acceptance.",
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='model_updated',
            owner_summary=result_extra["summary"],
            changed_3d_count=len(affected_ids),
            staged_payload_extra={"candidate_doc": doc, "touched_ids": affected_ids, "bim_qa_mode": "warn", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'add_local_civil_feature':
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        doc, added = _build_civil_feature_doc_in_memory(
            p,
            rev,
            feature_type=args.feature_type,
            position=args.position,
            length_m=args.length_m,
            width_m=args.width_m,
            height_m=args.height_m,
            yaw_deg=args.yaw_deg,
            label=args.label,
        )
        result_extra = {
            "operation": "add_local_civil_feature",
            "featureType": args.feature_type,
            "addedCount": len(added),
            "addedComponentIds": [c["id"] for c in added],
            "summary": f"Prepared {args.label or args.feature_type} ({len(added)} components) for owner acceptance.",
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='model_updated',
            owner_summary=result_extra["summary"],
            changed_3d_count=len(added),
            staged_payload_extra={"candidate_doc": doc, "bim_qa_mode": "none", "qa_bypass_reason": "pre_validated_in_add_civil_feature", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'record_drawing_brief':
        target_id = args.project_id or request.project_id
        parcel_span_m: float | None = None
        if target_id is not None:
            p_obj, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
            b_geo = getattr(p_obj, "boundary_geojson", None)
            if isinstance(b_geo, dict) and isinstance(b_geo.get("coordinates"), list) and b_geo["coordinates"]:
                try:
                    ring = b_geo["coordinates"][0]
                    lngs = [float(pt[0]) for pt in ring if isinstance(pt, (list, tuple)) and len(pt) >= 2]
                    lats = [float(pt[1]) for pt in ring if isinstance(pt, (list, tuple)) and len(pt) >= 2]
                    if len(lngs) >= 2:
                        lat_rad = math.radians(sum(lats) / len(lats))
                        dx_m = (max(lngs) - min(lngs)) * 111320.0 * max(0.2, math.cos(lat_rad))
                        dy_m = (max(lats) - min(lats)) * 110540.0
                        parcel_span_m = round(max(dx_m, dy_m), 2)
                except Exception:
                    parcel_span_m = None
        brief_dict = dict(args.brief)
        triage = classify_drawing_engine_and_complexity(brief_dict, parcel_max_span_m=parcel_span_m)
        if not brief_dict.get("recommended_engine"):
            brief_dict["recommended_engine"] = triage["recommended_engine"]
        if not brief_dict.get("master_structure_hint") and triage["master_structure_hint"]:
            brief_dict["master_structure_hint"] = triage["master_structure_hint"]
        brief_dict["source_media_type"] = triage["source_media_type"]
        brief_dict["project_complexity"] = triage["project_complexity"]
        brief_dict["ambiguity_level"] = triage["ambiguity_level"]
        brief_dict["ambiguity_reasons"] = triage["ambiguity_reasons"]
        return {
            "kind": "drawing_brief",
            "projectId": target_id,
            "brief": brief_dict,
            "triage": triage,
            "parcelMaxSpanM": parcel_span_m,
            "saved": False,
        }
    if name == 'ask_engineering_clarification':
        target_id = args.project_id or request.project_id
        if target_id is not None:
            require_project_access(db, target_id, owner, min_role="viewer")
        questions_out = []
        for q in args.questions:
            rec_idx = min(max(0, int(q.recommended_index)), len(q.options) - 1)
            questions_out.append(
                {
                    "id": q.id,
                    "question": q.question,
                    "whyItMatters": q.why_it_matters,
                    "options": list(q.options),
                    "recommendedIndex": rec_idx,
                    "allowMultiple": bool(q.allow_multiple),
                }
            )
        from app.services.assistant.jargon_linter import JargonLintError
        from app.services.assistant.steel_intelligence import validate_clarification_questions_plain_english

        jargon_hits = validate_clarification_questions_plain_english(
            questions_out,
            title=args.title,
            context_summary=args.context_summary,
            detected_ambiguities=list(args.detected_ambiguities),
        )
        if jargon_hits:
            raise JargonLintError(
                f"ask_engineering_clarification failed plain-English jargon lint: detected forbidden technical term(s): {', '.join(jargon_hits)}. Replace with plain-English wording."
            )
        clar_payload = {
            "kind": "engineering_clarification",
            "projectId": target_id,
            "title": args.title,
            "contextSummary": args.context_summary,
            "detectedAmbiguities": list(args.detected_ambiguities),
            "questions": questions_out,
            "nextActionAfterAnswers": args.next_action_after_answers,
            "jargonLint": {
                "passed": True,
                "forbiddenTermsFound": [],
            },
            "saved": False,
        }
        clar_payload["clarificationId"] = digest([owner, clar_payload])
        return clar_payload
    if name == 'propose_engineering_plan':
        target_id = args.project_id or request.project_id
        if target_id is not None:
            require_project_access(db, target_id, owner, min_role="viewer")
        components_list = [c.model_dump(mode="json") for c in args.universal_components]
        zones_list = [z.model_dump(mode="json") for z in args.zones]
        eff_engine = args.execution_engine
        if len(zones_list) >= 2 and eff_engine == "universal_blueprint":
            eff_engine = "federated_mega_project"
        eff_tier = "extreme_mega_project" if eff_engine == "federated_mega_project" else args.complexity_tier
        plan_payload = {
            "kind": "engineering_plan",
            "projectId": target_id,
            "title": args.title,
            "projectBrief": args.project_brief,
            "complexityTier": eff_tier,
            "executionEngine": eff_engine,
            "masterRegistryHint": args.master_registry_hint,
            "zones": zones_list,
            "morphologyDecomposition": list(args.morphology_decomposition),
            "structuralSystem": args.structural_system,
            "loadPath": list(args.load_path),
            "universalComponents": components_list,
            "designCode": args.design_code,
            "loadCases": list(args.load_cases),
            "assumptionsAndUnknowns": list(args.assumptions_and_unknowns),
            "verificationCriteria": list(args.verification_criteria),
            "disclaimer": PRELIMINARY_ENGINEERING_DISCLAIMER,
            "saved": False,
        }
        plan_id = digest([owner, plan_payload])
        plan_payload["planId"] = plan_id
        if eff_engine == "federated_mega_project":
            zone_desc = ", ".join(f"{z['zone_id']} ({z['title']} via {z['engine']})" for z in zones_list[:8]) or "planned zones"
            plan_payload["approvePrompt"] = (
                f"Approved multi-zone mega-project plan {plan_id} ({args.title}). Immediately execute `compose_mega_project` "
                f"(REVIEW_REQUIRED) uniting all planned zones [{zone_desc}] with coordinated ENU offsets, verified Universal "
                f"Component Library catalog entries, 6-gate BIM QA, and unified 5-tier BOQ. Use only real `registry_id` values "
                f"returned by `search_universal_library`, or omit `registry_id` and supply clear `brief_text` / `blueprint` (never invent IDs)."
            )
        elif eff_engine == "master_structure":
            hint_txt = f" ({args.master_registry_hint})" if args.master_registry_hint else ""
            plan_payload["approvePrompt"] = (
                f"Approved Master Catalog engineering plan {plan_id} ({args.title}{hint_txt}). Immediately call "
                f"`build_master_structure` (REVIEW_REQUIRED) with the planned spans, dimensions, foundation type, and design basis."
            )
        else:
            plan_payload["approvePrompt"] = (
                f"Approved concept plan {plan_id} ({args.title}). Proceed immediately with concept-level 3D synthesis "
                f"using clearly labeled [CONCEPT_ASSUMPTION] dimensions scaled cleanly inside the project parcel and "
                f"provisional code/geotechnical defaults: compose the UniversalStructureBlueprint from the resolved "
                f"Universal Component catalog entries, run simulate_universal_blueprint (12-DOF 3D FEA + up to 4 auto-sizing "
                f"iterations), and then call synthesize_universal_structure (REVIEW_REQUIRED) so I can inspect the verified "
                f"3D proposal. Clearly list all assumed dimensions and unverified site/geotechnical inputs in the verification summary."
            )
        return plan_payload
    if name == 'compose_mega_project':
        from app.services.design.master_build_pipeline import _resolve_project_site_context
        from app.services.design.mega_project_composer import MegaProjectSpec, compile_mega_project

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        m_spec = MegaProjectSpec.model_validate(args.spec)
        m_site_ctx, _, _ = _resolve_project_site_context(db, p, getattr(m_spec, "soil_bearing_kpa", None), None)
        compiled = compile_mega_project(m_spec, site_context=m_site_ctx)
        doc = compiled["document"]
        qa = compiled["qa_gate"]
        impact = compiled["impact"]
        result_extra = {
            "projectTitle": m_spec.project_title,
            "zoneCount": len(compiled["zone_summaries"]),
            "zoneSummaries": compiled["zone_summaries"],
            "blockedZones": compiled["blocked_zones"],
            "componentCount": compiled["component_count"],
            "qaGate": {"passed": qa.get("passed"), "summary": qa.get("summary"), "counts": qa.get("counts")},
            "boqSummary": {"totalCostEstimate": impact.get("total_cost_estimate", 0.0), "quantities": impact.get("quantities") or {}},
            "saveBlocked": compiled["save_blocked"],
            "saveBlockedReasons": compiled["save_blocked_reasons"],
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='mega_project_composed',
            owner_summary=f"Prepared federated mega-project '{m_spec.project_title}' ({compiled['component_count']} components) for owner acceptance.",
            changed_3d_count=compiled["component_count"],
            staged_payload_extra={"candidate_doc": doc, "bim_qa_mode": "warn", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'plan_bespoke_project':
        from app.services.assistant.bespoke_project_planner import plan_bespoke_project
        from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

        target_id = args.project_id or request.project_id
        site_ctx: dict[str, Any] = {}
        if target_id is not None:
            p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
            site_ctx = {
                "location_name": getattr(p, "location_name", None) or getattr(p, "name", None),
                "center_lat": getattr(p, "center_lat", None),
                "center_lng": getattr(p, "center_lng", None),
                "boundary_geojson": getattr(p, "boundary_geojson", None),
            }
        overrides = {
            k: v
            for k, v in {
                "span_m": args.span_m,
                "width_m": args.width_m,
                "height_m": args.height_m,
                "floors": args.floors,
                "cantilever_m": args.cantilever_m,
                "soil_bearing_kpa": args.soil_bearing_kpa,
                "wind_speed_m_s": args.wind_speed_ms,
                "seismic_zone_factor": args.seismic_zone_factor,
            }.items()
            if v is not None
        }
        plan = plan_bespoke_project(
            args.brief,
            site_context=site_ctx or None,
            ingested_artifacts=getattr(request, "_ingested_artifacts", None),
            overrides=overrides or None,
            jurisdiction=args.jurisdiction,
            allow_assumed_envelope=args.allow_assumed_envelope,
        )
        plan_dict = plan.model_dump(mode="json")
        out: dict[str, Any] = {
            "kind": "bespoke_project_plan",
            "projectId": target_id,
            "planId": plan.plan_id,
            "title": plan.title,
            "occupancyDomain": plan.occupancy_domain,
            "admissionMode": plan.admission_mode,
            "jurisdiction": plan.jurisdiction,
            "designCode": plan.design_code,
            "bespokePlan": plan_dict,
            "zoneDecomposition": plan_dict["zones"],
            "specialistReviewBadges": plan_dict["specialist_review_badges"],
            "freeformRecipes": plan_dict["freeform_recipes"],
            "blueprint": plan_dict["blueprint"],
            "assumedInputs": list(plan.assumed_inputs),
            "clarificationQuestions": list(plan.clarification_questions),
            "complianceClaimAllowed": False,
            "saved": False,
        }
        if args.compile_preview:
            comp_res = compose_bespoke_assembly(plan)
            out.update({
                "readinessState": comp_res.readiness_state,
                "readinessLabel": comp_res.readiness_label,
                "complianceClaimAllowed": comp_res.compliance_claim_allowed,
                "complianceBlockers": list(comp_res.compliance_blockers),
                "shellFeaSummary": comp_res.shell_fea_summary,
                "dynamicsSummary": comp_res.dynamics_summary,
                "geotechSummary": comp_res.geotech_summary,
                "mepfSummary": comp_res.mepf_summary,
                "bimQaReport": comp_res.bim_qa_report,
                "independentVerification": comp_res.independent_verification,
                "dualAudienceReport": comp_res.dual_audience_report,
            })
        return out
    if name == 'simulate_universal_blueprint':
        from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
        from app.services.design.capability_admission import admit_capability
        from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint

        target_id = args.project_id or request.project_id
        if target_id is not None:
            require_project_access(db, target_id, owner, min_role="viewer")
        bp = UniversalStructureBlueprint.model_validate(args.blueprint)
        bp = apply_drawing_brief_to_blueprint(bp, getattr(request, "_active_drawing_brief", None))
        adm = admit_capability(
            capability_id="compiler.universal_blueprint",
            brief=bp.title,
            blueprint=bp,
            bespoke_plan=args.bespoke_plan,
            context="site_tools.execute.simulate_universal_blueprint",
        )
        verification = verify_and_optimize_blueprint(
            bp,
            max_iterations=args.max_auto_size_iterations,
            include_member_self_weight=args.include_member_self_weight,
            include_environmental_loads=args.include_environmental_loads,
            compile_subsystems=args.compile_subsystems,
        )
        report = _build_blueprint_verification_report(
            verification,
            project_id=target_id,
            include_optimized_blueprint=False,
            drawing_brief=getattr(request, "_active_drawing_brief", None),
        )
        _attach_blueprint_qa_gate(report, verification)
        if args.bespoke_plan is not None:
            from app.domain.universal_blueprint import BespokeAssemblyPlan
            from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

            bplan = BespokeAssemblyPlan.model_validate(args.bespoke_plan)
            comp_res = compose_bespoke_assembly(bplan)
            report["admissionMode"] = "bespoke_first_principles"
            report["specialistReviewBadges"] = list(comp_res.specialist_review_badges)
            report["zoneDecomposition"] = list(comp_res.zone_decomposition)
            report["complianceClaimAllowed"] = comp_res.compliance_claim_allowed
            report["readinessState"] = comp_res.readiness_state
            report["dualAudienceReport"] = comp_res.dual_audience_report
        elif adm.admission_mode == "bespoke_first_principles" or (
            isinstance(bp.metadata, dict) and bp.metadata.get("admission_mode") == "bespoke_first_principles"
        ):
            report["admissionMode"] = "bespoke_first_principles"
            report["complianceClaimAllowed"] = False
            report["specialistReviewBadges"] = [
                {
                    "code": "BESPOKE_FREEFORM_SUPPLEMENT",
                    "label": "Needs Specialist Review",
                    "discipline": "STRUCTURAL",
                    "reason": "Freeform/bespoke structural checks require licensed specialist verification.",
                    "check_ids": ["freeform_shell_nonlinear_buckling", "custom_aeroelastic_wind_tunnel"],
                }
            ]
        return report
    if name == 'synthesize_universal_structure':
        from app.services.design.capability_admission import admit_capability

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        bp = UniversalStructureBlueprint.model_validate(args.blueprint)
        bp = apply_drawing_brief_to_blueprint(bp, getattr(request, "_active_drawing_brief", None))
        adm = admit_capability(
            capability_id="compiler.universal_blueprint",
            brief=bp.title,
            blueprint=bp,
            bespoke_plan=args.bespoke_plan,
            context="site_tools.execute.synthesize_universal_structure",
        )
        is_bespoke = (
            args.bespoke_plan is not None
            or adm.admission_mode == "bespoke_first_principles"
            or (isinstance(bp.metadata, dict) and bp.metadata.get("admission_mode") == "bespoke_first_principles")
        )
        if args.bespoke_plan is not None:
            from app.domain.universal_blueprint import BespokeAssemblyPlan
            from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

            bplan = BespokeAssemblyPlan.model_validate(args.bespoke_plan)
            comp_res = compose_bespoke_assembly(bplan)
            doc = dict(comp_res.document or {})
            doc.setdefault("units", getattr(p, "units", None) or "metric")
            doc.setdefault("origin", {
                "lng": float(getattr(p, "origin_lng", None) or getattr(p, "center_lng", None) or 0.0),
                "lat": float(getattr(p, "origin_lat", None) or getattr(p, "center_lat", None) or 0.0),
                "elevation_m": float(getattr(p, "offset_h_m", None) or 0.0),
                "heading_deg": 0.0,
            })
            result_extra = {
                "capabilityId": "compiler.universal_blueprint",
                "admissionMode": "bespoke_first_principles",
                "generationRequestHash": digest([p.id, bplan.plan_id, len(doc.get("components") or [])]),
                "status": "staged",
                "title": bplan.title,
                "componentCount": len(doc.get("components") or []),
                "verificationSummary": comp_res.verification_summary,
                "shellFeaSummary": comp_res.shell_fea_summary,
                "dynamicsSummary": comp_res.dynamics_summary,
                "geotechSummary": comp_res.geotech_summary,
                "mepfSummary": comp_res.mepf_summary,
                "bimQaReport": comp_res.bim_qa_report,
                "independentVerification": comp_res.independent_verification,
                "codeCoverage": comp_res.code_coverage,
                "complianceClaimAllowed": comp_res.compliance_claim_allowed,
                "readinessState": comp_res.readiness_state,
                "specialistReviewBadges": comp_res.specialist_review_badges,
                "zoneDecomposition": comp_res.zone_decomposition,
                "dualAudienceReport": comp_res.dual_audience_report,
                "disclaimer": PRELIMINARY_ENGINEERING_DISCLAIMER,
            }
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=p.id,
                tool_name=name,
                arguments=args.model_dump(mode="json", exclude_none=True),
                result_kind="universal_structure_synthesized",
                owner_summary=f"Prepared bespoke first-principles assembly '{bplan.title}' ({len(doc.get('components') or [])} components) for owner acceptance.",
                readiness_state=comp_res.readiness_state,
                changed_3d_count=len(doc.get("components") or []),
                assumed_inputs=list(bplan.assumed_inputs),
                staged_payload_extra={"candidate_doc": doc, "scenario_name": args.scenario_name or bplan.title, "bim_qa_mode": "enforce", "result_template": result_extra},
                result_extra=result_extra,
            )
        design_spec_payload = {
            "blueprint": bp.model_dump(mode="json"),
            "max_auto_size_iterations": args.max_auto_size_iterations,
            "include_member_self_weight": args.include_member_self_weight,
            "include_environmental_loads": args.include_environmental_loads,
            "compile_subsystems": args.compile_subsystems,
        }
        if args.verification_digest:
            design_spec_payload["verification_digest"] = args.verification_digest
        intent = StructureGenerationIntent(
            capability_id="compiler.universal_blueprint",
            brief=bp.title,
            design_spec=design_spec_payload,
            generation_mode="high_detail",
            execution_mode="sync_revision",
            idempotency_key=args.idempotency_key,
        )
        doc, output, prepared = _compile_intent_in_memory(db, p, intent, scenario_name=args.scenario_name or bp.title)
        eng_eval = output.get("engineering_evaluation") or {}
        ub_ver = eng_eval.get("universal_blueprint_verification") or {}
        compact_eval: dict[str, Any] = {
            k: eng_eval[k]
            for k in ("overall_status", "status", "jurisdiction", "code_profile", "signoff_status")
            if k in eng_eval
        }
        if isinstance(ub_ver, dict) and ub_ver:
            compact_eval["universal_blueprint_verification"] = {
                "passed": ub_ver.get("passed"),
                "status": ub_ver.get("status"),
                "summary": ub_ver.get("summary"),
                "equilibrium_proof": {
                    k: v for k, v in (ub_ver.get("equilibrium_proof") or {}).items()
                    if k in ("verified", "max_force_residual_kn", "max_moment_residual_knm", "governing_combo")
                },
                "stability": ub_ver.get("stability"),
                "soil_bearing_kpa": ub_ver.get("soil_bearing_kpa"),
                "soil_bearing_source": ub_ver.get("soil_bearing_source"),
                "rebar_summary": ub_ver.get("rebar_summary"),
                "issues": list(ub_ver.get("issues") or [])[:12],
            }
        result_extra = {
            "capabilityId": "compiler.universal_blueprint",
            "generationRequestHash": prepared.generation_request_hash,
            "status": "staged",
            "title": bp.title,
            "componentCount": len(doc.get("components") or []),
            "engineeringEvaluation": compact_eval,
            "verificationSummary": ub_ver.get("summary") if isinstance(ub_ver, dict) else None,
            "disclaimer": PRELIMINARY_ENGINEERING_DISCLAIMER,
        }
        if is_bespoke:
            spec_badges = [
                {
                    "code": "BESPOKE_FREEFORM_SUPPLEMENT",
                    "label": "Needs Specialist Review",
                    "discipline": "STRUCTURAL",
                    "reason": "Freeform/bespoke structural checks require licensed specialist verification.",
                    "check_ids": ["freeform_shell_nonlinear_buckling", "custom_aeroelastic_wind_tunnel"],
                }
            ]
            doc.setdefault("metadata", {}).update({
                "admission_mode": "bespoke_first_principles",
                "compliance_claim_allowed": False,
                "specialist_review_badges": spec_badges,
            })
            result_extra.update({
                "admissionMode": "bespoke_first_principles",
                "complianceClaimAllowed": False,
                "specialistReviewBadges": spec_badges,
            })
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="universal_structure_synthesized",
            owner_summary=f"Prepared universal blueprint structure '{bp.title}' ({len(doc.get('components') or [])} components) for owner acceptance.",
            changed_3d_count=len(doc.get("components") or []),
            staged_payload_extra={"candidate_doc": doc, "scenario_name": args.scenario_name or bp.title, "bim_qa_mode": "enforce" if is_bespoke else "warn", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'search_universal_library':
        from app.services.design.universal_library_bridge import (
            search_universal_component_library,
            search_universal_component_library_batch,
        )
        if args.queries:
            return search_universal_component_library_batch(
                queries=args.queries,
                domain=args.domain,
                limit=min(args.limit, 12),
            )
        return search_universal_component_library(
            query=args.query,
            domain=args.domain,
            limit=args.limit,
        )
    if name == 'insert_universal_component':
        from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
        from app.services.design.universal_library_bridge import instantiate_universal_components

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")
        domain, used_var, added = instantiate_universal_components(
            catalog_id=args.catalog_id,
            variant_id=args.variant_id,
            position_m=args.position_m,
            rotation_deg=args.rotation_deg,
            centerline_m=args.centerline_m,
            custom_dimensions=args.custom_dimensions,
            host_component_id=args.host_component_id,
            assembly_id=args.assembly_id,
            bar_mark=args.bar_mark,
            shape_code=args.shape_code,
            cover_m=args.cover_m,
            code_profile_id=args.code_profile_id,
            count=args.count,
            array_count=args.array_count,
            array_step_m=args.array_step_m,
        )
        doc = copy.deepcopy(rev.document_json)
        comps = list(doc.get("components") or [])
        comps.extend(added)
        doc["components"] = comps
        enforce_pre_save_bim_qa({"components": added, "project_type": getattr(p, "project_type", None)}, strict_catalog_identity=True, check_connectivity=False, check_clashes=True, check_rebar=True)
        enforce_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=False, check_clashes=True, check_rebar=True)
        meta = doc.setdefault("metadata", {})
        history = list(meta.get("surgical_patches") or [])
        history.append({"type": "insert_universal_component", "domain": domain, "catalogId": args.catalog_id, "variantId": used_var, "parentRevisionId": rev.id, "addedCount": len(added), "addedIds": [c["id"] for c in added]})
        meta["surgical_patches"] = history[-20:]
        result_extra = {
            "operation": "insert_universal_component",
            "domain": domain,
            "catalogId": args.catalog_id,
            "variantId": used_var,
            "addedCount": len(added),
            "addedComponentIds": [c["id"] for c in added],
            "summary": args.summary or f"Prepared {len(added)} Universal Library component(s) ({args.catalog_id} · {used_var}) for owner acceptance.",
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="model_updated",
            owner_summary=result_extra["summary"],
            changed_3d_count=len(added),
            staged_payload_extra={"candidate_doc": doc, "bim_qa_mode": "none", "qa_bypass_reason": "pre_validated_in_universal_library_bridge", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'explode_rebar_cage':
        from app.services.design.universal_library_bridge import explode_member_cage_to_components

        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if not rev or not isinstance(rev.document_json, dict):
            raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")
        doc = copy.deepcopy(rev.document_json)
        comps = list(doc.get("components") or [])
        req = args.member_component_id.strip()
        exact = next((c for c in comps if str(c.get("id") or "") == req or str(c.get("name") or "") == req), None)
        if exact is None:
            raise ValueError(f"Rebar cage '{args.member_component_id}' not found in revision {rev.id}.")
        exploded = explode_member_cage_to_components(doc, str(exact.get("id") or ""))
        if exploded["exploded_count"] == 0:
            return {
                "kind": "model_updated",
                "operation": "explode_rebar_cage",
                "memberComponentId": exploded["member_component_id"],
                "projectId": p.id,
                "revisionId": rev.id,
                "addedCount": 0,
                "addedComponentIds": [],
                "saved": False,
                "summary": f"Rebar cage {exploded['member_component_id']} was already exploded.",
            }
        updated_doc = exploded["updated_document"]
        meta = updated_doc.setdefault("metadata", {})
        history = list(meta.get("surgical_patches") or [])
        history.append({"type": "explode_rebar_cage", "memberComponentId": exploded["member_component_id"], "parentRevisionId": rev.id, "addedCount": exploded["exploded_count"]})
        meta["surgical_patches"] = history[-20:]
        result_extra = {
            "operation": "explode_rebar_cage",
            "memberComponentId": exploded["member_component_id"],
            "addedCount": exploded["exploded_count"],
            "addedComponentIds": [c["id"] for c in exploded["components"][:30]],
            "summary": f"Prepared explosion of {exploded['member_component_id']} into {exploded['exploded_count']} individual Universal bars for owner acceptance.",
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="model_updated",
            owner_summary=result_extra["summary"],
            changed_3d_count=exploded["exploded_count"],
            staged_payload_extra={"candidate_doc": updated_doc, "bim_qa_mode": "warn", "result_template": result_extra},
            result_extra=result_extra,
        )
    if name == 'verify_and_repair_3d_model':
        from app.services.assistant.auto_verify import run_autonomous_verify_and_repair
        target_id = args.project_id or request.project_id
        if target_id is not None:
            cap = "draft:create_or_edit" if args.auto_repair else "project:read"
            require_project_capability(db, target_id, owner, cap)
        res = run_autonomous_verify_and_repair(
            db,
            owner,
            request,
            project_id=args.project_id,
            live_load_kpa=args.live_load_kpa,
            soil_bearing_kpa=args.soil_bearing_kpa,
            auto_repair=bool(args.auto_repair),
        )
        return {**res, 'saved': False}
    if name == 'create_project':
        import re as _re
        from app.core.project_catalog import PROJECT_TYPES, UNIT_OPTIONS
        from app.services.geospatial.crs import estimate_utm_epsg

        if args.project_type != 'unclassified' and args.project_type not in PROJECT_TYPES:
            raise ValueError(f'Unsupported project_type: {args.project_type}')
        if args.units not in UNIT_OPTIONS:
            raise ValueError(f'Unsupported units: {args.units}')
        if args.boundary_geojson is not None and args.boundary_geojson.get('type') != 'Polygon':
            raise ValueError('boundary_geojson must be a GeoJSON Polygon')
        if args.alignment_geojson is not None and args.alignment_geojson.get('type') != 'LineString':
            raise ValueError('alignment_geojson must be a GeoJSON LineString')

        resolved_epsg = args.engineering_crs_epsg
        if resolved_epsg is None and args.crs:
            m_epsg = _re.search(r'EPSG\s*:\s*(\d+)', args.crs, _re.IGNORECASE)
            if m_epsg:
                resolved_epsg = int(m_epsg.group(1))
        if resolved_epsg is None and args.center_lat is not None and args.center_lng is not None:
            resolved_epsg = estimate_utm_epsg(float(args.center_lng), float(args.center_lat))

        resolved_crs = args.crs or (f'EPSG:{resolved_epsg}' if resolved_epsg else 'EPSG:4326')
        project_spec = {
            'name': args.name.strip(),
            'project_type': args.project_type,
            'units': args.units,
            'location_name': args.location_name,
            'center_lat': args.center_lat,
            'center_lng': args.center_lng,
            'boundary_geojson': args.boundary_geojson,
            'alignment_geojson': args.alignment_geojson,
            'engineering_crs_epsg': resolved_epsg,
            'crs': resolved_crs,
            'vertical_datum': args.vertical_datum,
            'code_profile_id': args.code_profile_id,
            'originator': args.originator,
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=None,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='project_draft_staged',
            owner_summary=f"Prepared new project '{args.name.strip()}' ({args.project_type}, {resolved_crs}) for owner creation & thread migration.",
            target_scope='new_project',
            readiness_state='CONCEPTUAL',
            staged_payload_extra={'project_spec': project_spec},
            result_extra={
                'project_id': None,
                'name': args.name.strip(),
                'project_type': args.project_type,
                'crs': resolved_crs,
                'engineering_crs_epsg': resolved_epsg,
                'vertical_datum': args.vertical_datum,
                'code_profile': args.code_profile_id,
                'code_profile_id': args.code_profile_id,
            },
        )
    if name == 'run_bim_qa_gate':
        import inspect as _inspect
        from app.services.design import bim_qa_gate
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if rev is None or not isinstance(rev.document_json, dict):
            return {
                'kind': 'bim_qa_gate_report',
                'projectId': p.id,
                'revisionId': None,
                'passed': False,
                'release_status': 'BLOCKED',
                'counts': {'empty_model': 1},
                'violations': [{'gate': 'empty_model', 'code': 'EMPTY_COMPONENTS', 'severity': 'critical', 'message': 'No saved 3D model revision exists yet.'}],
                'summary': 'Pre-Save BIM QA Gate: no saved model revision found.',
            }
        doc = rev.document_json
        all_filter_flags_default = (
            args.strict_catalog_identity
            and args.check_connectivity
            and args.check_clashes
            and args.check_rebar
        )
        if hasattr(bim_qa_gate, 'run_bim_qa_gate') and all_filter_flags_default:
            fn = bim_qa_gate.run_bim_qa_gate
            sig = _inspect.signature(fn)
            cand_kwargs = {
                'strict_catalog_identity': args.strict_catalog_identity,
                'check_connectivity': args.check_connectivity,
                'check_clashes': args.check_clashes,
                'check_rebar': args.check_rebar,
                'check_4d': args.check_4d,
                'require_verified_evidence': args.require_verified_evidence,
            }
            call_kwargs = {k: v for k, v in cand_kwargs.items() if k in sig.parameters}
            report = dict(fn(doc, **call_kwargs))
        elif hasattr(bim_qa_gate, 'run_bim_qa_gate'):
            sig_eval = _inspect.signature(bim_qa_gate.evaluate_pre_save_bim_qa)
            eval_cand = {
                'strict_catalog_identity': args.strict_catalog_identity,
                'check_connectivity': args.check_connectivity,
                'check_clashes': args.check_clashes,
                'check_rebar': args.check_rebar,
                'check_4d': args.check_4d,
                'require_verified_evidence': args.require_verified_evidence,
            }
            eval_kwargs = {k: v for k, v in eval_cand.items() if k in sig_eval.parameters}
            raw_eval = dict(bim_qa_gate.evaluate_pre_save_bim_qa(doc, **eval_kwargs))
            ev_counts = dict(raw_eval.get('counts') or {})
            ev_violations = list(raw_eval.get('violations') or [])
            ev_advisory = list(raw_eval.get('advisory_findings') or [])
            gates_out: dict[str, dict[str, Any]] = {}
            enabled_gates = {
                'identity_and_catalog': args.strict_catalog_identity,
                'structural_connectivity': args.check_connectivity,
                'bim_clashes': args.check_clashes,
                'rebar_validation': args.check_rebar,
                '4d_sequencing': args.check_4d,
                'evidence_and_false_pass': True,
            }
            for gname, is_enabled in enabled_gates.items():
                if not is_enabled:
                    gates_out[gname] = {'status': 'SKIPPED', 'violation_count': 0, 'findings': []}
                    continue
                g_viols = [v for v in ev_violations if v.get('gate') == gname]
                g_adv = [a for a in ev_advisory if a.get('gate') == gname]
                g_status = 'FAIL' if g_viols else ('REVIEW_REQUIRED' if g_adv else 'PASS')
                gates_out[gname] = {
                    'status': g_status,
                    'violation_count': int(ev_counts.get(gname, len(g_viols))),
                    'findings': g_viols + g_adv,
                }
            report = {
                'passed': bool(raw_eval.get('passed')),
                'release_status': raw_eval.get('release_status', 'BLOCKED' if ev_violations else 'PASS'),
                'gates': gates_out,
                'findings': ev_violations + ev_advisory,
                'blocked_reasons': [str(v.get('message') or v.get('code') or '') for v in ev_violations],
                'counts': ev_counts,
                'component_count': raw_eval.get('component_count', 0),
                'summary': raw_eval.get('summary', ''),
            }
        else:
            report = dict(bim_qa_gate.evaluate_pre_save_bim_qa(
                doc,
                strict_catalog_identity=args.strict_catalog_identity,
                check_connectivity=args.check_connectivity,
                check_clashes=args.check_clashes,
                check_rebar=args.check_rebar,
            ))
            violations = list(report.get('violations') or [])
            counts = dict(report.get('counts') or {})
            comps = list(doc.get('components') or doc.get('objects') or [])
            # Gate 5 fallback: 4D sequencing validation
            if args.check_4d:
                v_4d = 0
                for comp in comps:
                    if not isinstance(comp, dict):
                        continue
                    cid = str(comp.get('id') or comp.get('name') or 'unknown')
                    constr = ((comp.get('universal') or {}).get('construction') or {})
                    is_temp = bool(constr.get('is_temporary')) or 'temporary' in str(comp.get('category') or '').lower()
                    if is_temp:
                        inst = constr.get('install_day')
                        dur = constr.get('duration_days')
                        rem = constr.get('removal_day')
                        if inst is None or dur is None or rem is None:
                            v_4d += 1
                            violations.append({
                                'gate': '4d_sequencing',
                                'component_id': cid,
                                'code': '4D_MISSING_SCHEDULE_FIELDS',
                                'severity': 'critical',
                                'message': f'{cid}: temporary works element missing required 4D install_day/duration_days/removal_day.',
                            })
                        elif int(rem) <= int(inst):
                            v_4d += 1
                            violations.append({
                                'gate': '4d_sequencing',
                                'component_id': cid,
                                'code': '4D_INVALID_REMOVAL_DAY',
                                'severity': 'critical',
                                'message': f'{cid}: removal_day ({rem}) must be greater than install_day ({inst}).',
                            })
                        preds = constr.get('predecessor_ids') or []
                        if cid in preds:
                            v_4d += 1
                            violations.append({
                                'gate': '4d_sequencing',
                                'component_id': cid,
                                'code': '4D_CYCLIC_PREDECESSOR',
                                'severity': 'critical',
                                'message': f'{cid}: cyclic self-reference in predecessor_ids.',
                            })
                if v_4d == 0 and comps:
                    from app.services.design.lod_sequencing_reality import build_4d_construction_schedule
                    build_4d_construction_schedule(comps)
                counts['4d_sequencing'] = v_4d
            # Gate 6 fallback: Evidence & False-Pass guard
            doc_meta = doc.get('metadata') or {}
            ev_eval = doc_meta.get('engineering_evaluation') or {}
            ub_ver = doc_meta.get('universal_blueprint_verification') or {}
            unverified_soil = (
                ub_ver.get('soil_bearing_source') == 'ASSUMED_GEOTECH_DEFAULT'
                or doc_meta.get('soil_bearing_source') == 'ASSUMED_GEOTECH_DEFAULT'
                or (ev_eval.get('design_basis') or {}).get('provenance', {}).get('soil_bearing_kpa') == 'missing'
            )
            counts['evidence_and_false_pass'] = 0
            if unverified_soil:
                if args.require_verified_evidence:
                    counts['evidence_and_false_pass'] = 1
                    violations.append({
                        'gate': 'evidence_and_false_pass',
                        'code': 'EVIDENCE_UNVERIFIED',
                        'severity': 'critical',
                        'repairable': False,
                        'message': 'Soil bearing capacity / site geotechnical evidence is unverified (ASSUMED_GEOTECH_DEFAULT); formal sign-off blocked.',
                    })
                report['release_status'] = 'REVIEW_REQUIRED'
            else:
                report.setdefault('release_status', 'BLOCKED' if violations else 'PRELIMINARY_PASS')
            report['violations'] = violations[:50]
            report['counts'] = counts
            report['total_violations'] = len(violations)
            report['passed'] = len([v for v in violations if v.get('severity', 'critical') in ('critical', 'major')]) == 0 and (len(violations) == 0 or not args.require_verified_evidence)
        return {
            'kind': 'bim_qa_gate_report',
            'projectId': p.id,
            'revisionId': rev.id,
            **report,
        }
    if name == 'validate_ifc_ids':
        import inspect as _inspect
        from app.services.exports.ifc_export import generate_ifc
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if rev is None or not isinstance(rev.document_json, dict):
            return {
                'kind': 'ifc_ids_validation_report',
                'projectId': p.id,
                'revisionId': None,
                'passed': False,
                'failures': [{'code': 'EMPTY_COMPONENTS', 'message': 'No saved 3D model revision exists yet.'}],
                'summary': 'No saved revision to validate.',
            }
        doc = rev.document_json
        eff_schema = 'IFC4X3' if (args.schema_version == 'auto' and (p.project_type == 'tunnel' or doc.get('system') == 'tunnel')) else args.schema_version
        ifc_bytes: bytes | None = None
        ifc_export_error: str | None = None
        try:
            ifc_bytes = generate_ifc(
                doc,
                project_name=p.name,
                revision_id=rev.id,
                schema=eff_schema,
                fallback_lat=p.center_lat,
                fallback_lng=p.center_lng,
            )
        except Exception as exc:
            ifc_export_error = str(exc)
        if ifc_bytes is not None:
            try:
                from app.services.exports import ids_validator
                fn = getattr(ids_validator, 'validate_ifc_against_ids', None) or getattr(ids_validator, 'validate_ids', None)
                if fn is not None:
                    sig = _inspect.signature(fn)
                    cand = {
                        'ifc_path_or_bytes': ifc_bytes,
                        'ifc_bytes': ifc_bytes,
                        'ifc_content': ifc_bytes,
                        'ids_path': args.ids_path,
                        'document': doc,
                    }
                    kwargs = {k: v for k, v in cand.items() if k in sig.parameters and v is not None}
                    if kwargs:
                        res = dict(fn(**kwargs))
                    else:
                        res = dict(fn(ifc_bytes))
                    return {
                        'kind': 'ifc_ids_validation_report',
                        'projectId': p.id,
                        'revisionId': rev.id,
                        'validatorSource': 'ids_validator',
                        **res,
                    }
            except ImportError:
                pass
        # Built-in fallback IDS 1.0 & IFC4/IFC4X3 semantic audit when ids_validator module is not yet mounted
        ifc_text = ifc_bytes.decode('utf-8', errors='replace') if ifc_bytes is not None else ''
        failures: list[dict[str, Any]] = []
        if ifc_export_error:
            failures.append({
                'code': 'IFC_EXPORT_GEOMETRY_ERROR',
                'severity': 'major',
                'message': f'IFC export encountered geometry error: {ifc_export_error}',
                'repairable': True,
            })
        comps = doc.get('components') or doc.get('objects') or []
        is_tunnel = (p.project_type == 'tunnel') or (str(doc.get('system') or '').lower() == 'tunnel')
        import re as _re_ids
        ifc_upper = ifc_text.upper()
        has_tunnel_entity = ('IFCTUNNEL(' in ifc_upper) or bool(_re_ids.search(r"IFCFACILITY\([^;]*,'TUNNEL'", ifc_upper))
        if is_tunnel and not has_tunnel_entity:
            failures.append({
                'code': 'IFC_TUNNEL_MAPPING_MISSING',
                'severity': 'critical',
                'message': 'Tunnel project exported without IfcTunnel spatial facility entity.',
                'repairable': True,
            })
        banned_placeholders = {'', 'TBD', 'N/A', 'UNKNOWN', 'NONE'}
        for c in comps:
            if not isinstance(c, dict):
                continue
            cid = str(c.get('id') or c.get('name') or 'unknown')
            ident = c.get('identity') if isinstance(c.get('identity'), dict) else {}
            univ = c.get('universal') if isinstance(c.get('universal'), dict) else {}
            u_id = univ.get('identity') if isinstance(univ.get('identity'), dict) else {}
            cat_id = str(c.get('catalog_id') or ident.get('catalog_id') or u_id.get('catalog_id') or '').strip()
            if cat_id.upper() in banned_placeholders:
                failures.append({
                    'code': 'IDS_MISSING_CATALOG_ID',
                    'component_id': cid,
                    'severity': 'critical',
                    'message': f'{cid}: missing or placeholder CatalogId in IDS property check.',
                    'repairable': True,
                })
            u_mat = univ.get('material') if isinstance(univ.get('material'), dict) else {}
            mat_name = str(u_mat.get('grade') or (c.get('material') or {}).get('name') or '').strip()
            if mat_name.upper() in banned_placeholders:
                failures.append({
                    'code': 'IDS_MISSING_MATERIAL_GRADE',
                    'component_id': cid,
                    'severity': 'major',
                    'message': f'{cid}: missing or placeholder MaterialGrade ({mat_name!r}).',
                    'repairable': True,
                })
        return {
            'kind': 'ifc_ids_validation_report',
            'projectId': p.id,
            'revisionId': rev.id,
            'validatorSource': 'builtin_fallback',
            'passed': len(failures) == 0,
            'failure_count': len(failures),
            'failures': failures[:50],
            'summary': 'IDS 1.0 & IFC semantic validation passed.' if not failures else f'IDS 1.0 validation found {len(failures)} failure(s).',
        }
    if name == 'audit_bim_coordination':
        from app.services.design.lod_sequencing_reality import audit_extended_bim_coordination
        from app.services.design.mep_routing import audit_mepf_coordination
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if rev is None or not isinstance(rev.document_json, dict):
            return {'kind': 'bim_coordination_report', 'projectId': p.id, 'revisionId': None, 'passed': False, 'clashes': [], 'disconnected_ports': [], 'summary': 'No saved revision.'}
        comps = list(rev.document_json.get('components') or rev.document_json.get('objects') or [])
        ext = audit_extended_bim_coordination(comps, hard_tolerance_mm=args.hard_tolerance_mm, clearance_mm=args.clearance_mm)
        mep = audit_mepf_coordination(comps)
        # Check MEPF node-port connectivity
        comp_ids = {str(c.get('id')) for c in comps if isinstance(c, dict) and c.get('id')}
        disconnected_ports: list[dict[str, Any]] = []
        for c in comps:
            if not isinstance(c, dict):
                continue
            cid = str(c.get('id') or '')
            cat = str(c.get('category') or '').lower()
            u_geom = ((c.get('universal') or {}).get('geometry') or {})
            ports = u_geom.get('ports')
            is_mep = any(k in cat for k in ('mep', 'pipe', 'duct', 'conduit', 'hvac', 'plumbing', 'electrical')) or str(u_geom.get('profile') or '').startswith('mep_')
            if isinstance(ports, list) and ports:
                for p_idx, port in enumerate(ports):
                    if not isinstance(port, dict):
                        continue
                    target_port = port.get('connected_to')
                    if not target_port or str(target_port) not in comp_ids:
                        disconnected_ports.append({
                            'component_id': cid,
                            'port_index': p_idx,
                            'port_name': port.get('name') or f'port_{p_idx}',
                            'connected_to': target_port,
                            'reason': f"MEPF component '{cid}' port '{port.get('name') or p_idx}' is disconnected (connected_to={target_port!r}).",
                        })
            elif is_mep and u_geom.get('require_port_connection'):
                disconnected_ports.append({
                    'component_id': cid,
                    'port_index': 0,
                    'reason': f"MEPF component '{cid}' has no defined node-port connections.",
                })
        clashes = list(mep.get('clash_report', {}).get('clashes') or [])
        slope_warnings = list(mep.get('slope_warnings') or [])
        passed = bool(ext.get('passed')) and not disconnected_ports and not slope_warnings and len(clashes) == 0
        return {
            'kind': 'bim_coordination_report',
            'projectId': p.id,
            'revisionId': rev.id,
            'passed': passed,
            'clash_count': len(clashes),
            'clashes': clashes[:40],
            'duplicate_pairs': ext.get('duplicate_pairs') or [],
            'disconnected_components': ext.get('disconnected_components') or [],
            'disconnected_ports': disconnected_ports,
            'slope_warnings': slope_warnings,
            'maintenance_violations': ext.get('maintenance_violations') or [],
            'summary': 'BIM & MEPF coordination passed.' if passed else f"BIM coordination found {len(clashes)} clash(es), {len(disconnected_ports)} disconnected port(s), {len(slope_warnings)} slope warning(s).",
        }
    if name == 'evaluate_cde_status':
        import inspect as _inspect
        import re as _re
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        doc = copy.deepcopy(rev.document_json) if (rev and isinstance(rev.document_json, dict)) else {'metadata': {}}
        meta = doc.setdefault('metadata', {})
        cur_state = str(meta.get('cde_state') or 'WIP')
        suitability = args.suitability_code.strip().upper()
        raw_comments = (
            args.open_comments
            if args.open_comments is not None
            else list(meta.get('cde_comments') or meta.get('cde_open_comments') or doc.get('comments') or [])
        )
        exceptions = args.exceptions if args.exceptions is not None else list(meta.get('cde_exceptions') or [])
        open_comments = copy.deepcopy(raw_comments)
        _SYNTHETIC_OWNERS = frozenset({'autonomous qa agent', 'ai', 'assistant', 'system', 'bot', 'auto'})

        def _is_valid_human_exception(exc_obj: Any) -> bool:
            if not isinstance(exc_obj, dict):
                return False
            ex_name = str(exc_obj.get('name') or exc_obj.get('title') or exc_obj.get('reason') or exc_obj.get('exception_id') or '').strip()
            ex_owner = str(exc_obj.get('owner') or exc_obj.get('action_owner') or exc_obj.get('approved_by') or '').strip()
            ex_date = str(exc_obj.get('date') or exc_obj.get('approved_date') or exc_obj.get('target_date') or '').strip()
            if not ex_name or not ex_owner or not ex_date:
                return False
            if ex_owner.lower() in _SYNTHETIC_OWNERS:
                return False
            return True

        exc_by_id: dict[str, dict[str, Any]] = {}
        for ex in exceptions:
            if isinstance(ex, dict) and ex.get('comment_id') and _is_valid_human_exception(ex):
                exc_by_id[str(ex['comment_id'])] = ex

        def _apply_sanitized_comment(cm: Any, idx_cm: int) -> None:
            if not isinstance(cm, dict):
                return
            cid = str(cm.get('id') or cm.get('comment_id') or f'COMMENT-{idx_cm + 1}')
            existing_exc = cm.get('exception')
            if isinstance(existing_exc, dict) and not _is_valid_human_exception(existing_exc):
                cm.pop('exception', None)
            if not _is_valid_human_exception(cm) and not isinstance(cm.get('exception'), dict):
                matched = exc_by_id.get(cid)
                if matched is not None:
                    cm['exception'] = {
                        'name': str(matched.get('name') or matched.get('title') or matched.get('reason')),
                        'owner': str(matched.get('owner') or matched.get('action_owner') or matched.get('approved_by')),
                        'date': str(matched.get('date') or matched.get('approved_date') or matched.get('target_date')),
                    }
                elif str(cm.get('owner') or '').strip().lower() in _SYNTHETIC_OWNERS:
                    cm.pop('owner', None)
                    cm.pop('date', None)

        if open_comments:
            for idx_cm, cm in enumerate(open_comments):
                _apply_sanitized_comment(cm, idx_cm)
        # Also sanitize & match meta['cde_comments'], meta['cde_open_comments'], and doc['comments']
        for container, c_key in ((meta, 'cde_comments'), (meta, 'cde_open_comments'), (doc, 'comments')):
            clist = container.get(c_key)
            if isinstance(clist, list):
                for idx_cm, cm in enumerate(clist):
                    _apply_sanitized_comment(cm, idx_cm)
        try:
            from app.services.design import iso19650_cde
            fn = getattr(iso19650_cde, 'evaluate_cde_transition', None)
            if fn is not None:
                sig = _inspect.signature(fn)
                cand = {
                    'doc_or_meta': doc,
                    'document': doc,
                    'current_state': cur_state,
                    'target_state': args.target_state,
                    'suitability_code': suitability,
                    'open_comments': open_comments,
                }
                kwargs = {k: v for k, v in cand.items() if k in sig.parameters}
                try:
                    res = dict(fn(**kwargs))
                    blocked = list(res.get('blocked_reasons') or res.get('blocking_reasons') or [])
                    res['blocking_reasons'] = blocked
                    return {
                        'kind': 'cde_evaluation_report',
                        'projectId': p.id,
                        'revisionId': rev.id if rev else None,
                        **res,
                    }
                except ValueError as exc:
                    return {
                        'kind': 'cde_evaluation_report',
                        'projectId': p.id,
                        'revisionId': rev.id if rev else None,
                        'allowed': False,
                        'current_state': cur_state,
                        'target_state': args.target_state,
                        'suitability_code': suitability,
                        'blocking_reasons': [str(exc)],
                    }
        except ImportError:
            pass
        # Built-in ISO 19650 CDE evaluation fallback
        blocking: list[str] = []
        if _re.match(r'^B\d+$', suitability):
            blocking.append(f"Deprecated suitability code '{suitability}' (B1-Bn banned under ISO 19650).")
        valid_suitability = bool(_re.match(r'^(S[0-5]|A\d+|CR)$', suitability))
        if not valid_suitability:
            blocking.append(f"Invalid ISO 19650 suitability code '{suitability}'.")
        unresolved = [
            c for c in open_comments
            if isinstance(c, dict)
            and str(c.get('status') or 'open').lower() in ('open', 'unresolved')
            and not _is_valid_human_exception(c.get('exception') if isinstance(c.get('exception'), dict) else c)
        ]
        if (args.target_state == 'Published' or suitability.startswith('A')) and unresolved:
            blocking.append(f"{len(unresolved)} open S3 review comment(s) block promotion to {args.target_state} without formal comment-matched human exception records.")
        return {
            'kind': 'cde_evaluation_report',
            'projectId': p.id,
            'revisionId': rev.id if rev else None,
            'allowed': len(blocking) == 0,
            'current_state': cur_state,
            'target_state': args.target_state,
            'suitability_code': suitability,
            'blocking_reasons': blocking,
        }
    if name == 'set_viewport_resolution':
        from app.services.design.lod_sequencing_reality import set_viewport_resolution
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        comps = list((rev.document_json or {}).get('components') or []) if (rev and isinstance(rev.document_json, dict)) else []
        res = set_viewport_resolution(comps, args.resolution)
        return {
            'kind': 'viewport_resolution_updated',
            'projectId': p.id,
            'revisionId': rev.id if rev else None,
            'render_resolution': res.get('render_resolution', args.resolution),
            'lod_invariant': True,
            'lod_summary': res.get('lod_summary'),
        }
    if name == 'apply_autonomous_self_fix':
        from app.services.design import bim_qa_gate
        from app.services.design.bbs_and_clash import check_internal_rebar_clearances
        from app.services.design.catalog_identity import ensure_component_identity
        from app.services.design.lod_sequencing_reality import STAGE_SEQUENCE_DEFAULTS
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if args.blueprint is not None:
            from app.services.design.blueprint_presave_remediation import remediate_blueprint_for_presave

            remedy = remediate_blueprint_for_presave(args.blueprint)
            return {
                'kind': 'autonomous_self_fix_result',
                'scope': 'blueprint_presave',
                'projectId': p.id,
                'revisionId': None,  # pre-save remediation never creates or targets a revision
                'latestSavedRevisionId': rev.id if rev is not None else None,
                'applied': bool(remedy['changes']),
                'resolved': remedy['resolved'],
                'before_failures': remedy['before_failures'],
                'after_failures': remedy['after_failures'],
                'changes': remedy['changes'],
                'root_cause': '; '.join(remedy['before_failures'][:4]) or 'Blueprint verified cleanly',
                'target_action': 'remediate_blueprint_presave',
                'verification': remedy['verification'],
                'qaGate': remedy['qaGate'],
                'remediatedBlueprint': remedy['remediatedBlueprint'],
                'saved': False,
                'nextStep': (
                    'Call synthesize_universal_structure with remediatedBlueprint.' if remedy['resolved']
                    else 'Remaining blockers need blueprint changes (see qaGate.violations / verification.issues) or escalation.'
                ),
            }
        if rev is None or not isinstance(rev.document_json, dict):
            return {
                'kind': 'autonomous_self_fix_result',
                'projectId': p.id,
                'revisionId': None,
                'applied': False,
                'resolved': False,
                'before_failures': ['EMPTY_COMPONENTS'],
                'after_failures': ['EMPTY_COMPONENTS'],
                'changes': [],
                'root_cause': 'No saved model revision exists',
                'target_action': 'apply_autonomous_self_fix',
            }
        doc = copy.deepcopy(rev.document_json)
        comps = list(doc.get('components') or [])
        meta = doc.setdefault('metadata', {})
        doc.setdefault('origin', {'lat': p.center_lat or 0.0, 'lng': p.center_lng or 0.0, 'elevation_m': 0.0, 'heading_deg': 0.0})

        incoming_codes = {str(c).upper() for c in args.target_codes}
        for f in args.findings:
            if isinstance(f, dict) and f.get('code'):
                incoming_codes.add(str(f['code']).upper())

        # Collect pre-fix failure codes
        pre_qa = bim_qa_gate.evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True)
        before_failures: list[str] = [str(v.get('code') or 'QA_FAIL') for v in (pre_qa.get('violations') or [])]
        for c_code in incoming_codes:
            if c_code not in before_failures:
                before_failures.append(c_code)

        # If ONLY explicitly unfixable codes exist, do not fabricate mutations
        unfixable_only = bool(incoming_codes) and all(
            c in ('EVIDENCE_UNVERIFIED', 'UNVERIFIED_SOIL_BEARING', 'MISSING_EXTERNAL_SIGNOFF', 'CDE_EXTERNAL_SIGNOFF_REQUIRED')
            or 'UNFIXABLE' in c
            for c in incoming_codes
        )
        if unfixable_only:
            return {
                'kind': 'autonomous_self_fix_result',
                'projectId': p.id,
                'revisionId': rev.id,
                'applied': False,
                'resolved': False,
                'before_failures': before_failures,
                'after_failures': before_failures,
                'changes': [],
                'root_cause': 'Unfixable external evidence or sign-off blocker cannot be synthesized automatically',
                'target_action': 'escalate_unfixable_blocker',
            }

        changes: list[dict[str, Any]] = []
        by_id = {str(c.get('id')): c for c in comps if isinstance(c, dict) and c.get('id')}

        # 1. Remove duplicate components if BIM_DUPLICATE detected
        dup_ids_to_drop: set[str] = set()
        if any('DUPLICATE' in c for c in before_failures):
            seen_sigs: set[tuple[str, tuple[float, float, float]]] = set()
            for comp in comps:
                if not isinstance(comp, dict):
                    continue
                pos = (comp.get('transform') or {}).get('position') or [0.0, 0.0, 0.0]
                sig = (str(comp.get('category') or '').lower(), (round(float(pos[0]), 2), round(float(pos[1]), 2), round(float(pos[2]), 2)))
                if sig in seen_sigs and comp.get('id'):
                    dup_ids_to_drop.add(str(comp['id']))
                else:
                    seen_sigs.add(sig)
            if dup_ids_to_drop:
                comps = [c for c in comps if str(c.get('id')) not in dup_ids_to_drop]
                doc['components'] = comps
                by_id = {str(c.get('id')): c for c in comps if isinstance(c, dict) and c.get('id')}
                changes.append({'field': 'duplicates_removed', 'ids': sorted(dup_ids_to_drop)})

        # 2. Repair identity, placeholders, IfcTunnel, 4D, rebar cover/spacing/lap, ramp slope, MEPF ports
        if (p.project_type == 'tunnel' or str(doc.get('system') or '').lower() == 'tunnel') and any('TUNNEL' in c or 'IDS' in c for c in before_failures):
            doc['system'] = 'tunnel'
            meta['ifc_schema'] = 'IFC4X3'
            changes.append({'field': 'ifc_schema_system', 'after': 'tunnel / IFC4X3'})

        mep_hub_ids = [
            str(c.get('id'))
            for c in comps
            if isinstance(c, dict) and c.get('id') and (
                'equipment' in str(c.get('category') or '').lower()
                or 'plant' in str(c.get('category') or '').lower()
                or 'pump' in str(c.get('category') or '').lower()
                or 'mep' in str(c.get('category') or '').lower()
            )
        ]

        for comp in comps:
            if not isinstance(comp, dict):
                continue
            cid = str(comp.get('id') or '')
            cat = str(comp.get('category') or '').lower()
            if str(comp.get('name') or '').strip().upper() in ('', 'TBD', 'N/A', 'UNKNOWN', 'TODO', 'NONE', 'UNNAMED'):
                old_name = comp.get('name')
                comp['name'] = f"{(cat or 'structural').replace('_', ' ').title()} {cid}".strip()
                changes.append({'component_id': cid, 'field': 'name', 'before': old_name, 'after': comp['name']})
            name_str = str(comp.get('name') or '').lower()

            # 2a. Strict catalog identity & placeholder cleanup
            if comp.get('identity') is None or comp.get('catalog_id') is None or any(k in before_failures for k in ('IDENTITY_NULL', 'CATALOG_ID_NULL', 'MISSING_IDENTITY', 'MISSING_REGISTERED_CATALOG_ID', 'MISSING_IDENTITY_CATALOG_ID', 'UNREGISTERED_CATALOG_ID', 'CATALOG_ID_MISMATCH', 'IDS_MISSING_CATALOG_ID')):
                comp.pop('identity', None) if comp.get('identity') is None else None
                comp.pop('catalog_id', None) if comp.get('catalog_id') is None else None
                ensure_component_identity(comp, in_place=True)
                changes.append({'component_id': cid, 'field': 'catalog_identity', 'after': comp.get('catalog_id')})

            univ = comp.setdefault('universal', {}) if isinstance(comp.get('universal'), dict) or 'universal' in comp else None
            if univ is not None:
                u_mat = univ.setdefault('material', {})
                if str(u_mat.get('grade') or '').strip().upper() in ('', 'TBD', 'N/A', 'UNKNOWN', 'NONE'):
                    u_mat['grade'] = 'M35' if 'concrete' in str(comp.get('material_family') or '').lower() else 'Fe500D'
                    changes.append({'component_id': cid, 'field': 'material.grade', 'after': u_mat['grade']})

                # 2b. IfcTunnel mapping
                if (p.project_type == 'tunnel' or doc.get('system') == 'tunnel') and ('tunnel' in cat or 'tunnel' in name_str or 'lining' in cat):
                    u_bim = univ.setdefault('bim', {})
                    if u_bim.get('ifc_entity') != 'IfcTunnel':
                        u_bim['ifc_entity'] = 'IfcTunnel'
                        changes.append({'component_id': cid, 'field': 'bim.ifc_entity', 'after': 'IfcTunnel'})

                # 2c. 4D Sequencing fields & predecessor DAG repair
                u_con = univ.setdefault('construction', {})
                is_temp = bool(comp.get('is_temporary') or u_con.get('is_temporary')) or 'temporary' in cat
                needs_4d_repair = is_temp or any(
                    tok in c
                    for c in before_failures
                    for tok in ('4D', 'TEMP_WORKS', 'PREDECESSOR', 'SCHEDULE')
                )
                if needs_4d_repair:
                    stage_def = next(
                        (s for s in STAGE_SEQUENCE_DEFAULTS if any(kw in f'{cat} {name_str}' for kw in s[1])),
                        STAGE_SEQUENCE_DEFAULTS[2],
                    )
                    if is_temp and (u_con.get('install_day') is None or float(u_con.get('install_day')) < 0):
                        u_con['install_day'] = stage_def[2]
                        changes.append({'component_id': cid, 'field': 'install_day', 'after': u_con['install_day']})
                    if is_temp and (u_con.get('duration_days') is None or int(u_con.get('duration_days') or 0) <= 0):
                        u_con['duration_days'] = stage_def[3]
                        changes.append({'component_id': cid, 'field': 'duration_days', 'after': u_con['duration_days']})
                    if is_temp and (u_con.get('removal_day') is None or int(u_con['removal_day']) <= int(u_con['install_day'])):
                        u_con['removal_day'] = int(u_con['install_day']) + max(14, int(u_con['duration_days'] or 14))
                        changes.append({'component_id': cid, 'field': 'removal_day', 'after': u_con['removal_day']})
                    preds_raw = u_con.get('predecessor_ids') if u_con.get('predecessor_ids') is not None else comp.get('predecessor_ids')
                    if isinstance(preds_raw, list):
                        clean_preds = [str(pr) for pr in preds_raw if str(pr) != cid and str(pr) in by_id]
                        if len(clean_preds) != len(preds_raw):
                            if u_con.get('predecessor_ids') is not None:
                                u_con['predecessor_ids'] = clean_preds
                            if 'predecessor_ids' in comp:
                                comp['predecessor_ids'] = clean_preds
                            changes.append({'component_id': cid, 'field': 'predecessor_ids', 'after': clean_preds})

                # 2d. MEPF Node-Port & Drainage Slope
                u_geom = univ.setdefault('geometry', {})
                ports = u_geom.get('ports')
                if isinstance(ports, list) and ports:
                    for p_idx, port in enumerate(ports):
                        if isinstance(port, dict) and (not port.get('connected_to') or str(port.get('connected_to')) not in by_id):
                            fallback_target = next((hid for hid in mep_hub_ids if hid != cid), None) or next((oid for oid in by_id if oid != cid), None)
                            if fallback_target:
                                port['connected_to'] = fallback_target
                                changes.append({'component_id': cid, 'field': f'ports[{p_idx}].connected_to', 'after': fallback_target})
                if str(u_geom.get('system_id') or '') == 'PLUMB-SAN' and u_geom.get('route_slope_pct') is not None and float(u_geom['route_slope_pct']) < 0.5:
                    u_geom['route_slope_pct'] = 1.0
                    changes.append({'component_id': cid, 'field': 'route_slope_pct', 'after': 1.0})

                # 2e. Rebar cover, spacing, lap length, stock bar length
                prof = str(u_geom.get('profile') or '').lower()
                is_rebar_comp = prof in ('rebar_bar', 'l_bar', 'u_bar', 'cranked_bar', 'stirrup', 'spiral') or cat in ('rebar_cages',) or 'rebar' in name_str
                if is_rebar_comp:
                    host_id = (univ.get('connections') or {}).get('host_component_id')
                    host = by_id.get(str(host_id)) if host_id else None
                    hcat = str((host or {}).get('category') or '').lower()
                    min_cov = 0.05 if any(k in f'{name_str} {hcat}' for k in ('pile', 'footing', 'raft', 'pcap')) else (0.025 if any(k in f'{name_str} {hcat}' for k in ('slab', 'deck')) else 0.04)
                    cur_cov = u_geom.get('cover_m')
                    if cur_cov is not None and float(cur_cov) < min_cov:
                        u_geom['cover_m'] = min_cov
                        u_geom['cover_reference_surface'] = 'outer_link_surface'
                        changes.append({'component_id': cid, 'field': 'cover_m', 'before': cur_cov, 'after': min_cov})
                    dia_mm = float(u_geom.get('diameter_mm') or 16.0)
                    if u_geom.get('lap_length_mm') is not None and float(u_geom['lap_length_mm']) < 45.0 * dia_mm:
                        u_geom['lap_length_mm'] = round(48.0 * dia_mm, 1)
                        changes.append({'component_id': cid, 'field': 'lap_length_mm', 'after': u_geom['lap_length_mm']})
                    if host is not None and isinstance(u_geom.get('centerline_m'), list) and len(u_geom['centerline_m']) >= 2:
                        hgeom = host.get('geometry') or {}
                        bar_r = dia_mm / 2000.0
                        if hgeom.get('kind') == 'box' and isinstance(hgeom.get('size'), list) and len(hgeom['size']) == 3:
                            hx = max(0.01, float(hgeom['size'][0]) * 0.5 - min_cov - bar_r - 0.005)
                            hy = max(0.01, float(hgeom['size'][1]) * 0.5 - min_cov - bar_r - 0.005)
                            hz = max(0.01, float(hgeom['size'][2]) * 0.5 - min_cov - bar_r - 0.005)
                            new_pts = []
                            clamped = False
                            for pt in u_geom['centerline_m']:
                                nx = max(-hx, min(hx, float(pt[0])))
                                ny = max(-hy, min(hy, float(pt[1])))
                                nz = max(-hz, min(hz, float(pt[2])))
                                if (nx, ny, nz) != (float(pt[0]), float(pt[1]), float(pt[2])):
                                    clamped = True
                                new_pts.append([round(nx, 4), round(ny, 4), round(nz, 4)])
                            if clamped:
                                u_geom['centerline_m'] = new_pts
                                changes.append({'component_id': cid, 'field': 'centerline_m', 'after': 'clamped_to_code_cover'})

            # 2f. Embedded reinforcement_model cover/spacing repair
            cmeta = comp.get('metadata') if isinstance(comp.get('metadata'), dict) else None
            if cmeta and isinstance(cmeta.get('reinforcement_model'), dict):
                rm = cmeta['reinforcement_model']
                cbf = rm.setdefault('cover_by_face', {})
                for face_k in ('top_mm', 'bottom_mm', 'left_mm', 'right_mm', 'end_i_mm', 'end_j_mm'):
                    if face_k in cbf and float(cbf[face_k]) < 40.0:
                        changes.append({'component_id': cid, 'field': f'cover_by_face.{face_k}', 'before': cbf[face_k], 'after': 40.0})
                        cbf[face_k] = 40.0

            # 2g. Ramp slope / negative slope repair
            if 'ramp' in cat or 'ramp' in name_str or any('SLOPE' in c or 'RAMP' in c or 'GRADE' in c for c in before_failures):
                tr = comp.setdefault('transform', {})
                rot = list(tr.get('rotation_deg') or [0.0, 0.0, 0.0])
                if len(rot) >= 2 and ('ramp' in cat or 'ramp' in name_str or 'deck' in cat):
                    pitch = float(rot[1])
                    if pitch < 0.0 or abs(pitch) > 3.43:
                        new_pitch = round(max(0.5, min(3.4, abs(pitch) if pitch > 0 else 2.5)), 2)
                        rot[1] = new_pitch
                        tr['rotation_deg'] = rot
                        comp.setdefault('metadata', {})['ramp_profile'] = 'quadratic_parabolic_fillet'
                        changes.append({'component_id': cid, 'field': 'ramp_pitch_deg', 'before': pitch, 'after': new_pitch})

        # 3. Hard Clash Clearance Repair (offset clashing MEP items vertically)
        if pre_qa.get('counts', {}).get('bim_clashes', 0) > 0:
            for viol in pre_qa.get('violations') or []:
                if viol.get('gate') != 'bim_clashes':
                    continue
                ca_id = viol.get('component_a_id')
                cb_id = viol.get('component_b_id')
                pen_m = max(0.08, float(viol.get('penetration_mm') or 50.0) / 1000.0 + 0.06)
                for cand_id in (cb_id, ca_id):
                    cand = by_id.get(str(cand_id or ''))
                    if cand is None:
                        continue
                    cat_s = str(cand.get('category') or '').lower()
                    if any(k in cat_s for k in ('mep', 'pipe', 'duct', 'conduit', 'hvac', 'plumbing', 'electrical')):
                        tr = cand.setdefault('transform', {})
                        pos = list(tr.get('position') or [0.0, 0.0, 0.0])
                        pos[2] = round(float(pos[2]) + pen_m, 4)
                        tr['position'] = pos
                        ug = (cand.get('universal') or {}).get('geometry')
                        if isinstance(ug, dict) and isinstance(ug.get('centerline_m'), list):
                            ug['centerline_m'] = [[float(pt[0]), float(pt[1]), round(float(pt[2]) + pen_m, 4)] for pt in ug['centerline_m']]
                        changes.append({'component_id': cand_id, 'field': 'clash_clearance_z_offset_m', 'delta_z': round(pen_m, 3)})
                        break

        # 3b. Break any multi-node 4D predecessor cycles across components (including non-universal components)
        if any(tok in c for c in before_failures for tok in ('4D', 'TEMP_WORKS', 'PREDECESSOR', 'SCHEDULE')):
            for comp in comps:
                if not isinstance(comp, dict):
                    continue
                cid = str(comp.get('id') or '')
                u_con = (comp.get('universal') or {}).get('construction') if isinstance(comp.get('universal'), dict) else None
                for container in (comp, u_con):
                    if isinstance(container, dict) and isinstance(container.get('predecessor_ids'), list):
                        orig_p = list(container['predecessor_ids'])
                        cleaned_p = [str(pr) for pr in orig_p if str(pr) != cid and str(pr) in by_id]
                        if len(cleaned_p) != len(orig_p):
                            container['predecessor_ids'] = cleaned_p
                            changes.append({'component_id': cid, 'field': 'predecessor_ids', 'after': cleaned_p})
            # Break multi-node cycles via DFS back-edge removal
            visiting: set[str] = set()
            visited_dag: set[str] = set()

            def _get_preds(c_dict: dict[str, Any]) -> list[str]:
                u_c = (c_dict.get('universal') or {}).get('construction') if isinstance(c_dict.get('universal'), dict) else None
                raw_p = u_c.get('predecessor_ids') if isinstance(u_c, dict) and u_c.get('predecessor_ids') is not None else c_dict.get('predecessor_ids')
                return [str(pr) for pr in raw_p] if isinstance(raw_p, list) else []

            def _drop_pred(c_dict: dict[str, Any], bad_pid: str) -> None:
                c_id = str(c_dict.get('id') or '')
                u_c = (c_dict.get('universal') or {}).get('construction') if isinstance(c_dict.get('universal'), dict) else None
                for cont in (c_dict, u_c):
                    if isinstance(cont, dict) and isinstance(cont.get('predecessor_ids'), list) and bad_pid in cont['predecessor_ids']:
                        cont['predecessor_ids'] = [pr for pr in cont['predecessor_ids'] if pr != bad_pid]
                        changes.append({'component_id': c_id, 'field': 'predecessor_cycle_broken', 'removed_predecessor': bad_pid})

            def _dfs_break(node_id: str) -> None:
                visiting.add(node_id)
                comp_obj = by_id.get(node_id)
                if comp_obj is not None:
                    for pid in list(_get_preds(comp_obj)):
                        if pid in visiting:
                            _drop_pred(comp_obj, pid)
                        elif pid not in visited_dag and pid in by_id:
                            _dfs_break(pid)
                visiting.discard(node_id)
                visited_dag.add(node_id)

            for nid in list(by_id.keys()):
                if nid not in visited_dag:
                    _dfs_break(nid)

        # 3c. Steel IS 800 Member UR, Connection, and Gate 1-3 Repair (deterministic re-sizing + re-verification)
        steel_demands_missing = False
        if any(
            tok in c
            for c in before_failures
            for tok in (
                'GATE1',
                'GATE2',
                'GATE3',
                'STEEL_',
                'STRUCTURAL_OVER_UTILIZATION',
                'STRUCTURAL_DEMANDS_MISSING',
                'CONNECTION_OVERSTRESS',
                'BASEPLATE',
                'BOLT_SHEAR',
            )
        ):
            from app.services.design.steel_is800_design import check_beam_flexure_shear
            from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
            from app.services.design.steel_sections_catalog import get_section

            _sec_upsize = {
                'ISMB200': 'ISMB250',
                'ISMB250': 'ISMB300',
                'ISMB300': 'ISMB350',
                'ISMB350': 'ISMB400',
                'ISMB400': 'ISMB450',
                'ISMB450': 'ISMB500',
                'ISMB500': 'ISMB550',
                'ISMB550': 'ISMB600',
                'ISWB300': 'ISWB400',
                'ISWB400': 'ISWB500',
                'ISWB500': 'ISWB600',
            }
            _sp_lookup = {
                'ISMB250': 'ISMB 250',
                'ISMB300': 'ISMB 300',
                'ISMB350': 'ISMB 350',
                'ISMB400': 'ISMB 400',
                'ISMB450': 'ISMB 450',
                'ISMB500': 'ISMB 500',
                'ISMB550': 'ISMB 550',
                'ISMB600': 'ISMB 600',
            }
            for comp in comps:
                if not isinstance(comp, dict):
                    continue
                c_meta = comp.setdefault('metadata', {}) if isinstance(comp.get('metadata'), dict) else {}
                if not isinstance(comp.get('metadata'), dict):
                    comp['metadata'] = c_meta
                sec = str(c_meta.get('section') or c_meta.get('profile') or '').upper().replace(' ', '')
                is_steel_member = sec in _sec_upsize or sec.startswith(('ISMB', 'ISWB', 'ISHB'))
                if not is_steel_member:
                    continue
                if sec in _sec_upsize:
                    new_sec = _sec_upsize[sec]
                    c_meta['section'] = new_sec
                    if 'profile' in c_meta:
                        c_meta['profile'] = new_sec
                    c_meta['steel_grade'] = 'E350BR'
                    changes.append({'component_id': str(comp.get('id') or ''), 'field': 'section', 'before': sec, 'after': new_sec})
                    sec = new_sec
                sp_name = _sp_lookup.get(sec)
                raw_mu = c_meta.get('mu_knm')
                raw_vu = c_meta.get('vu_kn')
                has_real_demands = (
                    raw_mu is not None
                    and raw_vu is not None
                    and not isinstance(raw_mu, bool)
                    and not isinstance(raw_vu, bool)
                    and isinstance(raw_mu, (int, float))
                    and isinstance(raw_vu, (int, float))
                    and math.isfinite(float(raw_mu))
                    and math.isfinite(float(raw_vu))
                )
                if sp_name and has_real_demands:
                    try:
                        sec_prof = get_section(sp_name, str(meta.get('catalog_edition') or 'SP6_1964'))
                        chk = check_beam_flexure_shear(
                            section=sec_prof,
                            mu_knm=float(raw_mu),
                            vu_kn=float(raw_vu),
                            grade='E350BR',
                            laterally_supported=True,
                        )
                        c_meta['ur_max'] = round(max(chk.ur_flex, chk.ur_shear), 4)
                        changes.append({'component_id': str(comp.get('id') or ''), 'field': 'ur_max_recomputed', 'after': c_meta['ur_max']})
                    except Exception as exc:
                        c_meta.pop('ur_max', None)
                        c_meta.pop('UR_max', None)
                        steel_demands_missing = True
                        changes.append({'component_id': str(comp.get('id') or ''), 'field': 'ur_max_cleared', 'reason': f'STRUCTURAL_DEMANDS_MISSING: {exc}'})
                else:
                    c_meta.pop('ur_max', None)
                    c_meta.pop('UR_max', None)
                    steel_demands_missing = True
                    changes.append({'component_id': str(comp.get('id') or ''), 'field': 'ur_max_cleared', 'reason': 'STRUCTURAL_DEMANDS_MISSING'})
            re_gates = evaluate_math_to_bim_gates(doc, require_completeness=True)
            if steel_demands_missing:
                re_gates['gate1_locked'] = True
                re_gates['passed'] = False
                re_gates.setdefault('blockers', []).append({
                    'code': 'STRUCTURAL_DEMANDS_MISSING',
                    'message': 'Missing real mu_knm/vu_kn demands; cleared stale ur_max and locked Gate 1.',
                })
            doc['math_to_bim_report'] = re_gates
            meta['math_to_bim_gates'] = re_gates
            changes.append({'field': 'math_to_bim_gates', 'after': 're_evaluated', 'gate1_locked': bool(re_gates.get('gate1_locked'))})

        # 4. CDE suitability repair ONLY (deprecated BS 1192 B-codes -> S1); never forge human exceptions
        import re as _re
        cur_suit = str(meta.get('cde_suitability') or 'S0')
        if _re.match(r'^B\d+$', cur_suit, _re.IGNORECASE):
            meta['cde_suitability'] = 'S1'
            changes.append({'field': 'cde_suitability', 'before': cur_suit, 'after': 'S1'})

        # Persist new WIP ModelRevision synchronously if changes were applied
        meta['cde_state'] = 'WIP'
        meta['cde_suitability'] = meta.get('cde_suitability') or 'S0'
        meta.setdefault('cde_suitability', 'S0')
        doc['components'] = comps

        if hasattr(bim_qa_gate, 'run_bim_qa_gate'):
            post_qa = bim_qa_gate.run_bim_qa_gate(doc, check_4d=True, require_verified_evidence=False)
            post_viols = [f for f in (post_qa.get('findings') or []) if f.get('code') not in ('UNVERIFIED_EVIDENCE', 'EVIDENCE_UNVERIFIED')]
        else:
            post_qa = bim_qa_gate.evaluate_pre_save_bim_qa(
                doc,
                strict_catalog_identity=True,
                check_connectivity=True,
                check_clashes=True,
                check_rebar=True,
                require_math_to_bim_gates=True,
            )
            post_viols = list(post_qa.get('violations') or [])
        after_failures = [str(v.get('code') or 'QA_FAIL') for v in post_viols]
        # Verify rebar clearances directly as well
        rebar_post = check_internal_rebar_clearances(comps)
        if rebar_post.get('cover_violations') and 'REBAR_COVER_FAIL' not in after_failures:
            after_failures.append('REBAR_COVER_FAIL')
        # Re-check 4D, MEPF, IDS, and CDE conditions genuinely
        for comp in comps:
            if not isinstance(comp, dict):
                continue
            univ = comp.get('universal') if isinstance(comp.get('universal'), dict) else {}
            u_con = univ.get('construction') or {}
            u_geom = univ.get('geometry') or {}
            is_temp = bool(u_con.get('is_temporary')) or 'temporary' in str(comp.get('category') or '').lower()
            if is_temp:
                if u_con.get('install_day') is None or u_con.get('duration_days') is None or u_con.get('removal_day') is None:
                    if '4D_MISSING_SCHEDULE_FIELDS' not in after_failures:
                        after_failures.append('4D_MISSING_SCHEDULE_FIELDS')
                elif int(u_con['removal_day']) <= int(u_con['install_day']):
                    if '4D_INVALID_REMOVAL_DAY' not in after_failures:
                        after_failures.append('4D_INVALID_REMOVAL_DAY')
            for port in u_geom.get('ports') or []:
                if isinstance(port, dict) and (not port.get('connected_to') or str(port.get('connected_to')) not in by_id):
                    if 'MEPF_DISCONNECTED_PORT' not in after_failures:
                        after_failures.append('MEPF_DISCONNECTED_PORT')
            if str(u_geom.get('system_id') or '') == 'PLUMB-SAN' and u_geom.get('route_slope_pct') is not None and float(u_geom['route_slope_pct']) < 0.5:
                if 'MEPF_SLOPE_BELOW_MIN' not in after_failures:
                    after_failures.append('MEPF_SLOPE_BELOW_MIN')
            u_mat = univ.get('material') or {}
            if univ and str(u_mat.get('grade') or '').strip().upper() in ('', 'TBD', 'N/A', 'UNKNOWN', 'NONE'):
                if 'IDS_MISSING_MATERIAL_GRADE' not in after_failures:
                    after_failures.append('IDS_MISSING_MATERIAL_GRADE')
            if str(comp.get('name') or '').strip().upper() in ('', 'TBD', 'N/A', 'UNKNOWN', 'TODO', 'NONE', 'UNNAMED'):
                if 'IDS_S02_FAIL' not in after_failures:
                    after_failures.append('IDS_S02_FAIL')
        if _re.match(r'^B\d+$', str(meta.get('cde_suitability') or ''), _re.IGNORECASE):
            after_failures.append('CDE_DEPRECATED_SUITABILITY')
        if steel_demands_missing and 'STRUCTURAL_DEMANDS_MISSING' not in after_failures:
            after_failures.append('STRUCTURAL_DEMANDS_MISSING')
        if any('CDE_OPEN_COMMENTS' in c or 'S3' in c or 'COMMENT' in c for c in before_failures):
            has_open_unwaived_comment = False
            for container, c_key in ((meta, 'cde_comments'), (meta, 'cde_open_comments'), (doc, 'comments')):
                for cm in (container.get(c_key) or []):
                    if isinstance(cm, dict) and str(cm.get('status') or 'open').lower() in ('open', 'unresolved'):
                        exc_obj = cm.get('exception') if isinstance(cm.get('exception'), dict) else cm
                        ex_owner = str(exc_obj.get('owner') or '').strip().lower()
                        ex_date = str(exc_obj.get('date') or '').strip()
                        if not ex_owner or ex_owner in ('autonomous qa agent', 'ai', 'assistant', 'system', 'bot', 'auto') or not ex_date:
                            has_open_unwaived_comment = True
                            break
                if has_open_unwaived_comment:
                    break
            if has_open_unwaived_comment and 'CDE_OPEN_COMMENTS_BLOCKING' not in after_failures:
                after_failures.append('CDE_OPEN_COMMENTS_BLOCKING')

        if changes:
            result_extra = {
                'revisionId': rev.id,
                'modelRevisionId': rev.id,
                'revisionNumber': rev.revision_number,
                'cdeState': 'WIP',
                'attempt': args.attempt,
                'applied': True,
                'resolved': len(after_failures) == 0,
                'before_failures': before_failures,
                'after_failures': after_failures,
                'changes': changes[:30],
                'root_cause': args.fix_summary or (', '.join(before_failures[:4]) if before_failures else 'Defects repaired'),
                'target_action': 'apply_autonomous_self_fix',
            }
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=p.id,
                tool_name=name,
                arguments=args.model_dump(mode='json', exclude_none=True),
                result_kind='autonomous_self_fix_result',
                owner_summary=args.fix_summary or f"Prepared autonomous self-fix ({len(changes)} change(s)) for owner acceptance.",
                changed_3d_count=len(changes),
                staged_payload_extra={'candidate_doc': doc, 'bim_qa_mode': 'warn', 'result_template': result_extra},
                result_extra=result_extra,
            )

        return {
            'kind': 'autonomous_self_fix_result',
            'projectId': p.id,
            'revisionId': rev.id,
            'modelRevisionId': rev.id,
            'revisionNumber': rev.revision_number,
            'cdeState': 'WIP',
            'attempt': args.attempt,
            'applied': False,
            'resolved': len(after_failures) == 0,
            'before_failures': before_failures,
            'after_failures': after_failures,
            'changes': [],
            'root_cause': args.fix_summary or (', '.join(before_failures[:4]) if before_failures else 'No defects detected'),
            'target_action': 'apply_autonomous_self_fix',
            'saved': False,
        }
    if name == 'generate_site_tradeoffs':
        from app.services.assistant.tradeoff_studio import build_site_tradeoff_studio
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_access(db, target_id, owner, min_role="viewer")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        return build_site_tradeoff_studio(
            p,
            _site_metrics(p),
            structure_focus=args.structure_focus,
            deck_width_m=args.deck_width_m,
            floors=args.floors,
            priority=args.priority,
            db=db,
            user_id=owner,
            constraints=args.immutable_constraints,
            min_aisle_width_m=args.min_aisle_width_m,
            rate_overrides=args.rate_overrides,
            shortlist_option_ids=args.shortlist_option_ids,
            include_all_headings=args.include_all_headings,
            source_revision_id=rev.id if rev else None,
        )
    if name == 'edit_3d_model':
        from app.core.project_catalog import asset_supports_generation
        from app.db.models import DesignScenario
        target_id = args.project_id or request.project_id
        if target_id is None:
            raise ValueError('Open a project first')
        p, _, _ = require_project_capability(db, target_id, owner, "draft:create_or_edit")
        rev = db.query(ModelRevision).filter_by(project_id=p.id).order_by(ModelRevision.id.desc()).first()
        if args.action == 'edit_component':
            if not rev or not isinstance(rev.document_json, dict):
                raise ValueError('No saved 3D model revision to edit.')
            if not args.component_id:
                raise ValueError('component_id is required for edit_component.')
            doc = copy.deepcopy(rev.document_json)
            comps = doc.get('components') or []
            target = next((c for c in comps if c.get('id') == args.component_id), None)
            if target is None:
                raise ValueError(f'Component {args.component_id} not found in revision {rev.id}.')
            if args.position is not None:
                target.setdefault('transform', {})['position'] = [float(v) for v in args.position]
            if args.size is not None and (target.get('geometry') or {}).get('kind') == 'box':
                target['geometry']['size'] = [float(v) for v in args.size]
            result_extra = {'editedComponent': args.component_id, 'revisionId': rev.id, 'revisionNumber': rev.revision_number}
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=p.id,
                tool_name=name,
                arguments=args.model_dump(mode='json', exclude_none=True),
                result_kind='model_updated',
                owner_summary=f"Prepared edit to component '{args.component_id}' for owner acceptance.",
                changed_3d_count=1,
                staged_payload_extra={'candidate_doc': doc, 'touched_ids': [args.component_id], 'bim_qa_mode': 'warn', 'result_template': result_extra},
                result_extra=result_extra,
            )
        from app.services.assistant.site_intelligence import synthesize_site_constraints
        from app.services.design.engineering_brief import build_engineering_brief

        prev_scen = db.get(DesignScenario, rev.design_scenario_id) if (rev and rev.design_scenario_id) else None
        raw_prev = dict((prev_scen.input_parameters_json if prev_scen else {}) or {})
        params = dict(raw_prev.get('inputs') or raw_prev) if isinstance(raw_prev.get('inputs'), dict) else dict(raw_prev)
        params['generation_mode'] = 'high_detail'
        if args.fix_summary:
            params['assistant_prompt'] = args.fix_summary
        overrides: dict[str, Any] = {
            k: v
            for k, v in {
                'deck_width_m': args.deck_width_m if args.deck_width_m is not None else params.get('deck_width_m'),
                'width_m': args.building_width_m if args.building_width_m is not None else params.get('width_m'),
                'depth_m': args.building_depth_m if args.building_depth_m is not None else params.get('depth_m'),
                'clearance_m': args.clearance_m if args.clearance_m is not None else params.get('clearance_m'),
                'pier_spacing_m': args.pier_spacing_m if args.pier_spacing_m is not None else params.get('pier_spacing_m'),
                'girder_count': args.girder_count if args.girder_count is not None else params.get('girder_count'),
                'floors': getattr(args, 'floors', None) if getattr(args, 'floors', None) is not None else params.get('floors'),
                'span_count': args.span_count if args.span_count is not None else params.get('span_count'),
                'bay_spacing_m': args.bay_spacing_m if args.bay_spacing_m is not None else params.get('bay_spacing_m'),
                'floor_height_m': args.floor_height_m if args.floor_height_m is not None else params.get('floor_height_m'),
                'include_rebar_detail': args.include_rebar_detail if args.include_rebar_detail is not None else params.get('include_rebar_detail'),
                'include_lighting': args.include_lighting if args.include_lighting is not None else params.get('include_lighting'),
                'massing_style': args.massing_style if args.massing_style is not None else params.get('massing_style'),
                'roof_style': args.roof_style if args.roof_style is not None else params.get('roof_style'),
                'facade_style': args.facade_style if args.facade_style is not None else params.get('facade_style'),
                'structural_system': args.structural_system if args.structural_system is not None else params.get('structural_system'),
                'include_mepf': args.include_mepf if args.include_mepf is not None else params.get('include_mepf'),
            }.items()
            if v is not None
        }
        site_constraints = synthesize_site_constraints(
            p, db=db, user_id=getattr(owner, "id", owner if isinstance(owner, int) else None)
        )
        brief = build_engineering_brief(
            p,
            site_constraints=site_constraints,
            prompt_notes=args.fix_summary or str(params.get('assistant_prompt') or ''),
            structure_type=p.project_type if p.project_type not in ('unclassified', '', None) else None,
            archetype=args.archetype or params.get('archetype'),
            foundation_type=args.foundation_type or params.get('foundation_type'),
            superstructure_system=args.superstructure_system or params.get('superstructure_system'),
            roof_or_deck_type=args.roof_or_deck_type or params.get('roof_or_deck_type'),
            overrides=overrides,
            custom_modules=args.custom_modules,
        )
        spec = brief.design_spec
        if args.design_spec:
            merged_spec = spec.model_dump()
            merged_spec.update({k: v for k, v in args.design_spec.items() if v is not None})
            spec = UniversalStructuralSpec.model_validate(merged_spec)
        effective_edit_ptype = p.project_type if p.project_type not in ('unclassified', '', None) else spec.project_type
        if not asset_supports_generation(effective_edit_ptype):
            raise ValueError(f'3D generation is unsupported for project type {effective_edit_ptype}')
        brief_summary = brief.model_dump(exclude={'design_spec'})
        params.update({
            'archetype': spec.archetype,
            'foundation_type': spec.foundation_type,
            'superstructure_system': spec.superstructure_system,
            'roof_or_deck_type': spec.roof_or_deck_type,
            'deck_width_m': spec.dimensions.width_m,
            'length_m': spec.dimensions.length_m,
            'width_m': spec.dimensions.width_m,
            'depth_m': spec.dimensions.depth_m,
            'builtup_area_sqm': round(spec.dimensions.width_m * spec.dimensions.depth_m, 1),
            'clearance_m': spec.dimensions.clearance_m,
            'pier_spacing_m': spec.dimensions.span_length_m,
            'span_count': spec.dimensions.span_count,
            'girder_count': spec.dimensions.girder_count,
            'floors': spec.dimensions.floors,
            'floor_height_m': spec.dimensions.floor_height_m,
            'foundation_depth_m_assumed': spec.dimensions.foundation_depth_m,
            'include_rebar_detail': spec.layers.include_rebar_detail,
            'include_lighting': spec.layers.include_lighting,
            'design_spec': spec.model_dump(),
            'engineering_brief': brief_summary,
        })
        computed_math = _compute_engineering_math(spec, _site_metrics(p))
        applied_summary = {k: params[k] for k in ('deck_width_m', 'clearance_m', 'pier_spacing_m', 'girder_count', 'floors', 'foundation_type', 'archetype', 'include_lighting') if k in params}
        from app.services.design.unified_router import intent_from_legacy_parameters
        legacy_params: dict[str, Any] = {
            **overrides, 'archetype': spec.archetype, 'foundation_type': spec.foundation_type,
            'superstructure_system': spec.superstructure_system, 'roof_or_deck_type': spec.roof_or_deck_type,
            'custom_modules': args.custom_modules, 'semantic_profile': spec.semantic_profile.model_dump(mode='json'),
            'design_spec': {k: v for k, v in spec.model_dump(mode='json').items() if k != 'dimensions'},
        }
        legacy_intent = intent_from_legacy_parameters(
            p.project_type, legacy_params, generation_mode='high_detail', execution_mode='sync_revision',
            brief=args.fix_summary or str(params.get('assistant_prompt') or ''),
        )
        doc, _, prepared = _compile_intent_in_memory(db, p, legacy_intent, scenario_name='AI 3D Fix & Refinement')
        doc.setdefault('metadata', {})['engineering_brief'] = brief_summary
        doc['metadata']['design_spec'] = spec.model_dump(mode='json')
        result_extra = {
            'cdeState': 'WIP',
            'structureType': p.project_type,
            'archetype': spec.archetype,
            'foundationType': spec.foundation_type,
            'capabilityId': legacy_intent.capability_id,
            'generationRequestHash': prepared.generation_request_hash,
            'status': 'staged',
            'appliedParameters': applied_summary,
            'engineeringBrief': brief_summary,
            'computedEngineeringMath': computed_math,
            'componentCount': len(doc.get('components') or []),
        }
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=p.id,
            tool_name=name,
            arguments=args.model_dump(mode='json', exclude_none=True),
            result_kind='design_generation',
            owner_summary=args.fix_summary or f"Prepared 3D model edit ({spec.archetype}) for owner acceptance.",
            changed_3d_count=len(doc.get('components') or []),
            staged_payload_extra={'candidate_doc': doc, 'scenario_name': 'AI 3D Fix & Refinement', 'bim_qa_mode': 'warn', 'result_template': result_extra},
            result_extra=result_extra,
        )
    if project is None or project['stale'] or request.dirty or request.revision_id != project['revisionId']:
        raise ValueError('A current saved editor revision is required for previews')
    from math import isfinite
    if any(not isfinite(v) or abs(v)>100000 for v in args.position):
        raise ValueError('Position must contain finite bounded metre values')
    component = next((c for c in project['selected'] if c['id']==args.component_id), None)
    revision = db.get(ModelRevision,project['revisionId'])
    original = next((c for c in revision.document_json['components'] if c['id']==args.component_id), None)
    if component is None or original is None or original.get('locked') or original.get('metadata',{}).get('parametric_attachment') or original.get('metadata',{}).get('parametric_platform'):
        raise ValueError('Select an unlocked independent component; assembly edits require existing assembly tools')
    candidate = copy.deepcopy(original)
    candidate['transform']['position'] = args.position
    return {'kind':'position_preview','projectId':request.project_id,'revisionId':project['revisionId'],
            'documentHash':project['documentHash'],'componentHash':digest(original),'componentId':args.component_id,
            'before':original['transform']['position'],'after':args.position,'candidate':candidate,
            'requiresApproval':True,'saved':False,'notice':'Visual geometry proposal only; saved results become stale after saving. Use Preview, Apply, Save model. No engineering approval.'}


def _execute_cad2d_tool(name: str, args: Any, db: Any, owner: int, request: Any) -> dict[str, Any]:
    """Execute one of the 7 union-free cad2d_* assistant tools with dirty-canvas ghost safety."""
    from app.services.cad_2d.registry import get_engine_qualification_status
    from app.services.cad_kernel.access import (
        assert_no_foreign_locks,
        check_command_rbac,
        expand_ops_for_rbac,
        list_active_locks,
        require_cad_access,
    )
    from app.services.cad_kernel.command_parser import parse_command_lines
    from app.services.cad_kernel.constraints import solve_constraints
    from app.services.cad_kernel.dxf_codec import import_from_dxf
    from app.services.cad_kernel.identity import new_entity_id
    from app.services.cad_kernel.models import (
        AddDetailCalloutOp,
        AddSectionCutMarkerOp,
        CadDocumentV1,
        CadSheetSpec,
        Line2D,
        Polyline2D,
        verify_cad_sheet_geometry,
    )
    from app.services.cad_kernel.pdf_vector_underlay import extract_pdf_vector_underlay
    from app.services.cad_kernel.plot_styles import BUILTIN_CTB_TABLES
    from app.services.cad_kernel.service import Cad2DService, _load_current_cad_state
    from app.services.cad_kernel.topology import evaluate_document_topology
    from app.services.cad_kernel.transactions import CadCommandDispatcher, envelope_to_command_ops
    from app.services.design.arch_sheet_publisher import assert_publishable_readiness
    from app.services.ingestion.store import read_attachment_bytes

    target_id = getattr(args, "project_id", None) or getattr(request, "project_id", None)

    if name == "cad2d_list_engines":
        if target_id is not None:
            res = Cad2DService().list_engines(db, target_id, owner)
        else:
            res = get_engine_qualification_status()
        engines = list(res.get("engines") or [])
        avail_names = [e["engine_id"] for e in engines if e.get("available")]
        return {
            "kind": "cad2d_engines",
            "projectId": target_id,
            "engines": engines,
            "availableCount": len(avail_names),
            "totalCount": len(engines),
            "saved": False,
            "summary": f"{len(avail_names)} of {len(engines)} 2D CAD engines are ready ({', '.join(avail_names)}).",
        }

    if target_id is None:
        raise ValueError("Open a project first")

    svc = Cad2DService()
    is_dirty = bool(getattr(request, "dirty", False))

    if name == "cad2d_inspect_document":
        eff_studio = getattr(args, "studio_id", None) or "architecture"
        require_cad_access(db, target_id, owner, min_role="viewer", studio_id=eff_studio)
        state = _load_current_cad_state(db, target_id, studio_id=eff_studio)
        doc: CadDocumentV1 = state["document"]
        locks = list_active_locks(db, target_id, studio_id=eff_studio)
        verification = verify_cad_sheet_geometry(doc)

        topo: dict[str, Any] | None = None
        if args.run_topology_checks and (doc.walls or doc.rooms):
            topo = evaluate_document_topology(
                doc.model_copy(deep=True),
                max_egress_travel_m=float(args.max_egress_travel_m),
            )

        con_res = solve_constraints(doc.model_copy(deep=True)) if doc.constraints else None
        active_sheet_id = args.sheet_id or doc.active_sheet_id
        active_sheet = next((s for s in doc.sheets if s.sheet_id == active_sheet_id), doc.sheets[0] if doc.sheets else None)

        ada_info = topo["ada"] if topo else {"passed": True, "rooms_checked": len(doc.rooms), "failing_rooms": []}
        egress_info = topo["egress"] if topo else {"passed": True, "paths": []}
        joins_info = topo["wall_joins"] if topo else {"joined_node_count": 0, "l_junctions": 0, "t_junctions": 0, "is_valid": True}

        out: dict[str, Any] = {
            "kind": "cad2d_inspection",
            "projectId": target_id,
            "studio_id": eff_studio,
            "scenario_id": state["scenario_id"],
            "revision_id": state["revision_id"],
            "journal_seq": state["journal_seq"],
            "cad_etag": state["cad_etag"],
            "head_etag": state["head_etag"],
            "drift_detected": state["drift_detected"],
            "active_sheet_id": active_sheet_id,
            "active_sheet": active_sheet.model_dump(mode="json") if active_sheet else None,
            "plot_style_table": doc.plot_style_table,
            "sheets": [s.model_dump(mode="json") for s in doc.sheets],
            "layers_summary": {
                "total": len(doc.layers),
                "frozen": [ly.id for ly in doc.layers if ly.frozen],
                "locked": [ly.id for ly in doc.layers if ly.locked],
                "layer_ids": [ly.id for ly in doc.layers],
            },
            "counts": {
                "entities": len(doc.entities),
                "walls": len(doc.walls),
                "curved_walls": sum(1 for w in doc.walls if abs(w.bulge) > 1e-12),
                "openings": len(doc.openings),
                "rooms": len(doc.rooms),
                "constraints": len(doc.constraints),
                "sheets": len(doc.sheets),
                "xrefs": len(doc.xrefs),
                "underlays": len(doc.underlays),
            },
            "topology": {
                "wall_joins": joins_info,
                "room_count": len(topo["rooms"]) if topo else len(doc.rooms),
                "ada_passed": bool(ada_info.get("passed", True)),
                "ada_details": ada_info,
                "egress_passed": bool(egress_info.get("passed", True)),
                "egress_max_travel_m": max(
                    [float(p.get("travel_distance_m") or 0.0) for p in (egress_info.get("paths") or []) if math.isfinite(float(p.get("travel_distance_m") or 0.0))],
                    default=0.0,
                ),
                "egress_path_count": len(egress_info.get("paths") or []),
            },
            "constraints_status": {
                "count": len(doc.constraints),
                "solved": bool(con_res.solved) if con_res else True,
                "dof_remaining": int(con_res.dof_remaining) if con_res else 0,
                "residual_m": float(con_res.residual_m) if con_res else 0.0,
                "conflict_culprit_ids": list(con_res.conflict_culprit_ids) if con_res else [],
            },
            "verification_2d": verification,
            "locks": locks,
            "saved": False,
            "summary": (
                f"Active sheet '{active_sheet_id}' has {len(doc.walls)} wall(s), "
                f"{len(doc.openings)} opening(s), {len(doc.entities)} drawing item(s), "
                f"and {len(doc.rooms)} room(s). "
                + ("All 2D checks passed." if verification.get("passed") else "Some 2D geometry checks need attention.")
            ),
        }
        if args.include_entities:
            out["entities_preview"] = [e.model_dump(mode="json") for e in doc.entities[:40]]
            out["walls_preview"] = [w.model_dump(mode="json") for w in doc.walls[:40]]
        return out

    if name == "cad2d_apply_commands":
        eff_studio = getattr(args, "studio_id", None) or "architecture"
        _, role, _ = require_cad_access(db, target_id, owner, min_role="reviewer", studio_id=eff_studio)
        state = _load_current_cad_state(db, target_id, studio_id=eff_studio)
        cur_doc: CadDocumentV1 = state["document"]

        raw_ops: list[Any] = []
        for env in args.ops:
            raw_ops.extend(envelope_to_command_ops(env))
        if args.command_lines:
            raw_ops.extend(
                parse_command_lines(
                    args.command_lines,
                    active_layer=args.layer,
                    active_sheet_id=args.sheet_id or cur_doc.active_sheet_id,
                )
            )
        if not raw_ops:
            raise ValueError("Provide at least one CAD command operation or command line.")

        expanded_ops = expand_ops_for_rbac(cur_doc, raw_ops)
        touched_entities, touched_layers, touched_sheets = check_command_rbac(cur_doc, role=role, ops=expanded_ops)
        assert_no_foreign_locks(
            db,
            project_id=target_id,
            studio_id=eff_studio,
            user_id=owner,
            entity_ids=touched_entities,
            layer_ids=touched_layers,
            sheet_ids=touched_sheets,
        )

        dispatch_res = CadCommandDispatcher().dispatch(
            cur_doc,
            expanded_ops,
            recompute_associativity=args.recompute_associativity,
            refresh_topology=args.refresh_topology,
        )
        ver = verify_cad_sheet_geometry(dispatch_res.document)
        if not ver["passed"]:
            raise ValueError("2D geometry check failed: " + "; ".join(ver["errors"]))

        from app.services.governance.dependency_graph import propagate_draft_mutation

        dag_res = propagate_draft_mutation(
            draft_id=str(getattr(request, "draft_id", None) or "pending"),
            expected_draft_version=1,
            state={"cad_doc": dispatch_res.document, "db": db, "user_id": owner},
        )
        serialized_ops = [op.model_dump(mode="json") for op in expanded_ops]
        summary_msg = args.summary or f"Prepared {len(serialized_ops)} 2D drawing update(s) as staged draft for owner acceptance."
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="cad2d_ghost_proposal",
            owner_summary=summary_msg,
            target_scope="project_head",
            studio_id=eff_studio,
            changed_2d_count=len(serialized_ops),
            checks=dag_res["check_records"],
            staged_payload_extra={
                "cad2d_ops": serialized_ops,
                "touched_ids": list(touched_entities or []),
                "candidate_cad_doc": dispatch_res.document.model_dump(mode="json"),
                "recalculation_summary": dag_res["recalculation_summary"],
                "stage_cad2d_artifacts": True,
                "studio_id": eff_studio,
            },
            staged_2d_summary={
                "changed_count": len(serialized_ops),
                "created_ids": dispatch_res.created_ids,
                "modified_ids": dispatch_res.modified_ids,
                "deleted_ids": dispatch_res.deleted_ids,
                "recalculation_summary": dag_res["recalculation_summary"],
            },
            result_extra={
                "tool": name,
                "studio_id": eff_studio,
                "dirtyWorkspaceDetected": is_dirty,
                "cad_etag": state["cad_etag"],
                "journal_seq": state["journal_seq"],
                "proposedOps": serialized_ops,
                "opCount": len(serialized_ops),
                "recalculation_summary": dag_res["recalculation_summary"],
                "previewDelta": {
                    "created_ids": dispatch_res.created_ids,
                    "modified_ids": dispatch_res.modified_ids,
                    "deleted_ids": dispatch_res.deleted_ids,
                    "associative_updated_ids": dispatch_res.associative_updated_ids,
                },
                "verification_2d": ver,
                "summary": summary_msg,
            },
        )

    if name == "cad2d_calibrate_and_trace_underlay":
        _, role, _ = require_cad_access(db, target_id, owner, min_role="editor", studio_id="architecture")
        state = _load_current_cad_state(db, target_id)
        cur_doc = state["document"]

        cal_fields = (
            args.src_x1,
            args.src_y1,
            args.src_x2,
            args.src_y2,
            args.dst_x1,
            args.dst_y1,
            args.dst_x2,
            args.dst_y2,
        )
        has_cal = any(v is not None for v in cal_fields)
        pts_src: list[tuple[float, float]] | None = None
        pts_dst: list[tuple[float, float]] | None = None
        scale = 1.0
        angle_rad = 0.0
        origin_xy = (0.0, 0.0)
        rotation_deg = 0.0

        if has_cal:
            if any(v is None for v in cal_fields):
                raise ValueError("2-point calibration requires all 8 coordinates (src_x1..dst_y2).")
            sx0, sy0 = float(args.src_x1), float(args.src_y1)
            sx1, sy1 = float(args.src_x2), float(args.src_y2)
            dx0, dy0 = float(args.dst_x1), float(args.dst_y1)
            dx1, dy1 = float(args.dst_x2), float(args.dst_y2)
            vsx, vsy = sx1 - sx0, sy1 - sy0
            vdx, vdy = dx1 - dx0, dy1 - dy0
            len_src = math.hypot(vsx, vsy)
            len_dst = math.hypot(vdx, vdy)
            if len_src <= 1e-9 or len_dst <= 1e-9:
                raise ValueError("Calibration reference points must be distinct.")
            pts_src = [(sx0, sy0), (sx1, sy1)]
            pts_dst = [(dx0, dy0), (dx1, dy1)]
            scale = len_dst / len_src
            angle_rad = math.atan2(vdy, vdx) - math.atan2(vsy, vsx)
            rotation_deg = math.degrees(angle_rad)
            cos_a = math.cos(angle_rad)
            sin_a = math.sin(angle_rad)
            rx = scale * (cos_a * sx0 - sin_a * sy0)
            ry = scale * (sin_a * sx0 + cos_a * sy0)
            origin_xy = (dx0 - rx, dy0 - ry)

        def _tx_pt(pt: tuple[float, float]) -> list[float]:
            if not has_cal:
                return [round(float(pt[0]), 6), round(float(pt[1]), 6)]
            cos_a = math.cos(angle_rad)
            sin_a = math.sin(angle_rad)
            nx = origin_xy[0] + scale * (cos_a * float(pt[0]) - sin_a * float(pt[1]))
            ny = origin_xy[1] + scale * (sin_a * float(pt[0]) + cos_a * float(pt[1]))
            return [round(nx, 6), round(ny, 6)]

        traced_ops: list[dict[str, Any]] = []
        trace_source = "none"
        if args.trace_vectors:
            if args.attachment_id:
                att_summary, raw_bytes = read_attachment_bytes(
                    args.attachment_id,
                    user_id=owner,
                    project_id=target_id,
                )
                fmt = att_summary.detected_format
                if fmt in ("pdf_vector", "pdf_scanned") or att_summary.filename.lower().endswith(".pdf"):
                    trace_source = "pdf"
                    vec = extract_pdf_vector_underlay(
                        raw_bytes,
                        layer=args.target_layer,
                        sheet_id=cur_doc.active_sheet_id,
                        source_tag=att_summary.sha256[:12],
                    )
                    for ent in vec["entities"]:
                        if len(traced_ops) >= args.max_traced_ops:
                            break
                        if isinstance(ent, Line2D):
                            p1 = _tx_pt(ent.start)
                            p2 = _tx_pt(ent.end)
                            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
                                continue
                            if args.trace_as_walls:
                                traced_ops.append({
                                    "op": "add_wall",
                                    "layer": "A-WALL" if args.target_layer == "A-XREF" else args.target_layer,
                                    "sheet_id": cur_doc.active_sheet_id,
                                    "start": p1,
                                    "end": p2,
                                    "thickness_m": float(args.wall_thickness_m),
                                })
                            else:
                                traced_ops.append({
                                    "op": "add_line",
                                    "layer": args.target_layer,
                                    "sheet_id": cur_doc.active_sheet_id,
                                    "start": p1,
                                    "end": p2,
                                })
                        elif isinstance(ent, Polyline2D) and len(ent.vertices) >= 2:
                            if args.trace_as_walls:
                                pairs = list(zip(ent.vertices, ent.vertices[1:]))
                                if ent.closed:
                                    pairs.append((ent.vertices[-1], ent.vertices[0]))
                                for va, vb in pairs:
                                    if len(traced_ops) >= args.max_traced_ops:
                                        break
                                    p1 = _tx_pt((va.x, va.y))
                                    p2 = _tx_pt((vb.x, vb.y))
                                    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
                                        continue
                                    traced_ops.append({
                                        "op": "add_wall",
                                        "layer": "A-WALL" if args.target_layer == "A-XREF" else args.target_layer,
                                        "sheet_id": cur_doc.active_sheet_id,
                                        "start": p1,
                                        "end": p2,
                                        "thickness_m": float(args.wall_thickness_m),
                                    })
                            else:
                                verts = [
                                    {"x": _tx_pt((v.x, v.y))[0], "y": _tx_pt((v.x, v.y))[1], "bulge": v.bulge}
                                    for v in ent.vertices
                                ]
                                traced_ops.append({
                                    "op": "add_polyline",
                                    "layer": args.target_layer,
                                    "sheet_id": cur_doc.active_sheet_id,
                                    "vertices": verts,
                                    "closed": bool(ent.closed),
                                })
                elif fmt == "dxf" or att_summary.filename.lower().endswith(".dxf"):
                    trace_source = "dxf"
                    dxf_doc = import_from_dxf(raw_bytes)
                    for w in dxf_doc.walls:
                        if len(traced_ops) >= args.max_traced_ops:
                            break
                        traced_ops.append({
                            "op": "add_wall",
                            "layer": w.layer,
                            "sheet_id": cur_doc.active_sheet_id,
                            "start": _tx_pt(w.start),
                            "end": _tx_pt(w.end),
                            "thickness_m": float(w.thickness_m),
                            "height_m": float(w.height_m),
                            "bulge": float(w.bulge),
                        })
                    for ent in dxf_doc.entities:
                        if len(traced_ops) >= args.max_traced_ops:
                            break
                        if isinstance(ent, Line2D):
                            traced_ops.append({
                                "op": "add_line",
                                "layer": ent.layer or args.target_layer,
                                "sheet_id": cur_doc.active_sheet_id,
                                "start": _tx_pt(ent.start),
                                "end": _tx_pt(ent.end),
                            })
                else:
                    trace_source = fmt
                    if has_cal and pts_dst is not None:
                        x_lo = min(pts_dst[0][0], pts_dst[1][0])
                        y_lo = min(pts_dst[0][1], pts_dst[1][1])
                        x_hi = max(pts_dst[0][0], pts_dst[1][0])
                        y_hi = max(pts_dst[0][1], pts_dst[1][1])
                        if x_hi - x_lo > 1e-3 and y_hi - y_lo > 1e-3:
                            traced_ops.append({
                                "op": "add_polyline",
                                "layer": args.target_layer,
                                "sheet_id": cur_doc.active_sheet_id,
                                "vertices": [
                                    {"x": x_lo, "y": y_lo, "bulge": 0.0},
                                    {"x": x_hi, "y": y_lo, "bulge": 0.0},
                                    {"x": x_hi, "y": y_hi, "bulge": 0.0},
                                    {"x": x_lo, "y": y_hi, "bulge": 0.0},
                                ],
                                "closed": True,
                            })
            elif cur_doc.entities:
                xref_lines = [e for e in cur_doc.entities if isinstance(e, Line2D) and e.layer == "A-XREF"]
                if xref_lines:
                    trace_source = "underlay_entities"
                    for ent in xref_lines[: args.max_traced_ops]:
                        p1 = _tx_pt(ent.start)
                        p2 = _tx_pt(ent.end)
                        traced_ops.append({
                            "op": "add_wall" if args.trace_as_walls else "add_line",
                            "layer": "A-WALL" if args.trace_as_walls else args.target_layer,
                            "sheet_id": cur_doc.active_sheet_id,
                            "start": p1,
                            "end": p2,
                            **({"thickness_m": float(args.wall_thickness_m)} if args.trace_as_walls else {}),
                        })

        if traced_ops:
            expanded_ops = expand_ops_for_rbac(cur_doc, traced_ops)
            touched_entities, touched_layers, touched_sheets = check_command_rbac(cur_doc, role=role, ops=expanded_ops)
            assert_no_foreign_locks(
                db,
                project_id=target_id,
                user_id=owner,
                entity_ids=touched_entities,
                layer_ids=touched_layers,
                sheet_ids=touched_sheets,
            )
            dispatch_res = CadCommandDispatcher().dispatch(cur_doc, expanded_ops)
            ver = verify_cad_sheet_geometry(dispatch_res.document)
            if not ver["passed"]:
                raise ValueError("Traced underlay geometry check failed: " + "; ".join(ver["errors"]))

        cal_payload = (
            {
                "underlay_id": args.underlay_id,
                "origin_xy": [round(origin_xy[0], 6), round(origin_xy[1], 6)],
                "scale": round(scale, 6),
                "rotation_deg": round(rotation_deg, 4),
            }
            if has_cal
            else None
        )

        cal_stage = (
            {
                "underlay_id": args.underlay_id,
                "pts_src": [list(pt) for pt in pts_src],
                "pts_dst": [list(pt) for pt in pts_dst],
            }
            if has_cal and pts_src is not None and pts_dst is not None
            else None
        )
        summary_msg = f"Prepared underlay calibration and {len(traced_ops)} traced 2D element(s) as staged draft for owner acceptance."
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="cad2d_ghost_proposal",
            owner_summary=summary_msg,
            target_scope="project_head",
            studio_id="architecture",
            changed_2d_count=len(traced_ops) + (1 if cal_stage else 0),
            staged_payload_extra={
                "cad2d_calibration": cal_stage,
                "cad2d_ops": traced_ops,
            },
            result_extra={
                "tool": name,
                "dirtyWorkspaceDetected": is_dirty,
                "cad_etag": state["cad_etag"],
                "journal_seq": state["journal_seq"],
                "calibration": cal_payload,
                "traceSource": trace_source,
                "proposedOps": traced_ops,
                "opCount": len(traced_ops),
                "summary": summary_msg,
            },
        )

    if name == "cad2d_manage_sheet_set":
        assert_publishable_readiness(args.readiness_state)
        require_cad_access(db, target_id, owner, min_role="viewer" if args.action == "list" else "editor", studio_id="architecture")
        state = _load_current_cad_state(db, target_id)
        cur_doc = state["document"]

        if args.plot_style not in BUILTIN_CTB_TABLES and args.plot_style not in cur_doc.plot_styles:
            raise ValueError(
                f"Unknown plot_style '{args.plot_style}'. Supported built-in CTBs: {', '.join(sorted(BUILTIN_CTB_TABLES.keys()))}."
            )

        if args.action == "list":
            return {
                "kind": "cad2d_sheet_set",
                "projectId": target_id,
                "active_sheet_id": cur_doc.active_sheet_id,
                "plot_style_table": cur_doc.plot_style_table,
                "sheets": [s.model_dump(mode="json") for s in cur_doc.sheets],
                "saved": False,
                "summary": f"Found {len(cur_doc.sheets)} drawing sheet(s); active sheet is '{cur_doc.active_sheet_id}'.",
            }

        eff_if_match = args.if_match if args.if_match is not None else state["cad_etag"]

        if args.action in ("add_detail_callout", "add_section_marker"):
            if args.action == "add_detail_callout":
                cx = float(args.callout_x if args.callout_x is not None else 0.0)
                cy = float(args.callout_y if args.callout_y is not None else 0.0)
                op_obj = AddDetailCalloutOp(
                    entity_id=new_entity_id("det"),
                    sheet_id=args.sheet_id or cur_doc.active_sheet_id,
                    center=(cx, cy),
                    radius_m=float(args.callout_radius_m),
                    callout_id=args.callout_id or "D1",
                    target_sheet_id=args.target_sheet_id,
                    target_scale=args.target_scale,
                )
            else:
                x1 = float(args.section_x1 if args.section_x1 is not None else 0.0)
                y1 = float(args.section_y1 if args.section_y1 is not None else 0.0)
                x2 = float(args.section_x2 if args.section_x2 is not None else x1 + 6.0)
                y2 = float(args.section_y2 if args.section_y2 is not None else y1)
                path_pts = [
                    (float(pt[0]), float(pt[1]))
                    for pt in (args.path_points or [])
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2
                ]
                op_obj = AddSectionCutMarkerOp(
                    entity_id=new_entity_id("sec"),
                    sheet_id=args.sheet_id or cur_doc.active_sheet_id,
                    start=(x1, y1),
                    end=(x2, y2),
                    section_label=args.section_label,
                    view_direction=args.view_direction,
                    path_points=path_pts,
                    is_curved=bool(args.is_curved),
                    pitch_deg=float(args.pitch_deg),
                    azimuth_deg=args.azimuth_deg,
                    flipped=bool(args.flipped),
                    cut_depth_m=float(args.cut_depth_m),
                )
            op_dict = op_obj.model_dump(mode="json")
            CadCommandDispatcher().dispatch(cur_doc, [op_obj])
            summary_msg = f"Prepared {args.action.replace('_', ' ')} as staged draft for owner acceptance."
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=target_id,
                tool_name=name,
                arguments=args.model_dump(mode="json", exclude_none=True),
                result_kind="cad2d_ghost_proposal",
                owner_summary=summary_msg,
                target_scope="project_head",
                studio_id="architecture",
                changed_2d_count=1,
                staged_payload_extra={"cad2d_ops": [op_dict], "cad2d_sheet_action": {"action": args.action}},
                result_extra={
                    "tool": name,
                    "dirtyWorkspaceDetected": is_dirty,
                    "cad_etag": state["cad_etag"],
                    "journal_seq": state["journal_seq"],
                    "proposedOps": [op_dict],
                    "opCount": 1,
                    "summary": summary_msg,
                },
            )

        target_sheet_id = (args.sheet_id or "").strip() or (
            cur_doc.active_sheet_id if args.action in ("update", "activate", "delete") else f"sheet-{args.view_kind}-{len(cur_doc.sheets)}"
        )

        if args.action == "delete":
            target_sh = next((s for s in cur_doc.sheets if s.sheet_id == target_sheet_id), None)
            if target_sh is None:
                raise ValueError(f"Sheet '{target_sheet_id}' was not found.")
            if len(cur_doc.sheets) <= 1:
                raise ValueError("Cannot delete the last remaining sheet in the document.")
            summary_msg = f"Prepared deletion of sheet '{target_sheet_id}' for owner acceptance."
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=target_id,
                tool_name=name,
                arguments=args.model_dump(mode="json", exclude_none=True),
                result_kind="cad2d_ghost_proposal",
                owner_summary=summary_msg,
                target_scope="project_head",
                studio_id="architecture",
                changed_2d_count=1,
                staged_payload_extra={"cad2d_sheet_action": {"action": "delete", "sheet_id": target_sheet_id}},
                result_extra={
                    "tool": name,
                    "dirtyWorkspaceDetected": is_dirty,
                    "cad_etag": state["cad_etag"],
                    "journal_seq": state["journal_seq"],
                    "proposedOps": [],
                    "proposedSheetAction": {"action": "delete", "sheet_id": target_sheet_id},
                    "summary": summary_msg,
                },
            )

        sheet_payload: dict[str, Any] = {
            "sheet_id": target_sheet_id,
            "title": args.title or f"{args.view_kind.title()} Sheet ({target_sheet_id})",
            "view_kind": args.view_kind,
            "storey_index": args.storey_index,
            "paper_size": args.paper_size,
            "orientation": args.orientation,
            "scale_label": args.scale_label,
            "plot_style": args.plot_style,
            "cde_state": args.cde_state,
            "suitability_code": args.suitability_code,
            "readiness_state": args.readiness_state,
        }
        existing_sh = next((s for s in cur_doc.sheets if s.sheet_id == target_sheet_id), None)
        if args.action == "activate" and existing_sh is not None:
            sheet_payload = existing_sh.model_dump(mode="json")
        validated_sheet = CadSheetSpec.model_validate(sheet_payload)
        sheet_dump = validated_sheet.model_dump(mode="json")
        summary_msg = f"Prepared sheet '{target_sheet_id}' ({validated_sheet.paper_size}, {validated_sheet.scale_label}) for owner acceptance."
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="cad2d_ghost_proposal",
            owner_summary=summary_msg,
            target_scope="project_head",
            studio_id="architecture",
            changed_2d_count=1,
            staged_payload_extra={
                "cad2d_sheet": sheet_dump,
                "cad2d_sheet_action": {"action": args.action, "sheet_id": target_sheet_id, "activate": True},
            },
            result_extra={
                "tool": name,
                "dirtyWorkspaceDetected": is_dirty,
                "cad_etag": state["cad_etag"],
                "journal_seq": state["journal_seq"],
                "proposedOps": [],
                "proposedSheet": sheet_dump,
                "proposedSheetAction": {"action": args.action, "sheet_id": target_sheet_id, "activate": True},
                "summary": summary_msg,
            },
        )

    if name == "cad2d_slice_section":
        from app.services.cad_kernel.models import SectionPlaneSpec
        from app.services.cad_kernel.section_cut_projector import (
            slice_components_by_section_plane,
            sync_section_slice_to_document,
        )

        eff_studio = getattr(args, "studio_id", None) or "architecture"
        require_cad_access(db, target_id, owner, min_role="editor", studio_id=eff_studio)
        state = _load_current_cad_state(db, target_id, studio_id=eff_studio)
        cur_doc = state["document"]

        comps = list(args.components_override or [])
        if not comps:
            rev = db.query(ModelRevision).filter_by(project_id=target_id).order_by(ModelRevision.id.desc()).first()
            if rev and isinstance(rev.document_json, dict):
                comps = list(rev.document_json.get("components") or [])

        path_xy = [
            (float(pt[0]), float(pt[1]))
            for pt in (args.path_points_xy or [])
            if isinstance(pt, (list, tuple)) and len(pt) >= 2
        ]
        plane = SectionPlaneSpec(
            section_id=args.section_id,
            section_label=args.section_label,
            sheet_id=args.sheet_id,
            origin_xyz_m=(
                float(args.origin_xyz_m[0]),
                float(args.origin_xyz_m[1]),
                float(args.origin_xyz_m[2]),
            ),
            azimuth_deg=float(args.azimuth_deg),
            pitch_deg=float(args.pitch_deg),
            normal_3d=(
                (float(args.normal_3d[0]), float(args.normal_3d[1]), float(args.normal_3d[2]))
                if args.normal_3d is not None
                else None
            ),
            flipped=bool(args.flipped),
            cut_depth_m=float(args.cut_depth_m),
            slice_thickness_m=float(args.slice_thickness_m),
            path_points_xy=path_xy,
            is_curved=bool(args.is_curved),
            spline_degree=int(args.spline_degree),
            scale_label=args.scale_label,
        )
        slice_res = slice_components_by_section_plane(
            comps,
            plane,
            target_sheet_id=args.sheet_id,
            plan_sheet_id=cur_doc.active_sheet_id,
        )
        next_doc = sync_section_slice_to_document(
            cur_doc,
            slice_res,
            plan_sheet_id=cur_doc.active_sheet_id,
        )
        slice_dump = slice_res.model_dump(mode="json")
        summary_msg = (
            f"Prepared section slice '{args.section_label}' "
            f"({len(slice_res.cut_hatches)} cut loop(s), {len(slice_res.silhouette_lines)} silhouette edge(s)) "
            "as staged draft for owner acceptance."
        )
        return _stage_tool_draft_result(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            tool_name=name,
            arguments=args.model_dump(mode="json", exclude_none=True),
            result_kind="cad2d_ghost_proposal",
            owner_summary=summary_msg,
            target_scope="project_head",
            studio_id=eff_studio,
            changed_2d_count=len(slice_res.cut_hatches) + len(slice_res.cut_polylines) + len(slice_res.silhouette_lines),
            staged_payload_extra={
                "candidate_cad_doc": next_doc.model_dump(mode="json"),
                "stage_cad2d_artifacts": True,
                "studio_id": eff_studio,
                "section_slice": slice_dump,
            },
            result_extra={
                "tool": name,
                "studio_id": eff_studio,
                "dirtyWorkspaceDetected": is_dirty,
                "cad_etag": state["cad_etag"],
                "journal_seq": state["journal_seq"],
                "slice": slice_dump,
                "summary": summary_msg,
            },
        )

    if name == "cad2d_preview_bim_sync":
        # Strictly read-only: NEVER calls commit_bim_sync!
        preview = svc.preview_bim_sync(db, target_id, owner)
        qa_preview = preview.get("bim_qa_preview") if isinstance(preview.get("bim_qa_preview"), dict) else {}
        qa_passed = qa_preview.get("passed") if qa_preview else None
        approved_warnings = list(preview.get("approved_part_warnings") or [])
        return {
            **preview,
            "kind": "cad2d_bim_sync_preview",
            "projectId": target_id,
            "saved": False,
            "requiresExplicitUserApproval": True,
            "readiness_state": "PRELIMINARY",
            "commitEndpoint": f"/api/v2/projects/{target_id}/cad2d/bim-sync/commit",
            "summary": (
                f"2D-to-3D sync preview ready for {preview.get('wall_count', 0)} wall(s) "
                f"and {preview.get('opening_count', 0)} opening(s). "
                + (f"QA check: {'PASS' if qa_passed else 'BLOCKED'}. " if qa_passed is not None else "")
                + (f"{len(approved_warnings)} approved-part warning(s). " if approved_warnings else "")
                + "Approve & Sync 3D in the workbench to commit."
            ),
        }

    if name == "cad2d_export_and_publish":
        try:
            art = svc.export_sheet(
                db,
                target_id,
                owner,
                ext=args.format,
                sheet_id=args.sheet_id,
                ctb=args.ctb_name,
                publish=False,
            )
        except HTTPException as exc:
            if exc.status_code == 503 and isinstance(exc.detail, dict):
                return {
                    "kind": "cad2d_export_result",
                    "projectId": target_id,
                    "available": False,
                    "status_code": 503,
                    "error_code": exc.detail.get("code", "CAD_ENGINE_UNAVAILABLE"),
                    "format": args.format,
                    "engine_id": exc.detail.get("engine_id"),
                    "message": exc.detail.get("message") or f"No qualified CAD engine is installed for '.{args.format}'.",
                    "available_engines": exc.detail.get("available_engines") or [],
                    "saved": False,
                    "summary": f"Export format '.{args.format}' is currently unavailable because no qualified external CAD binary is installed.",
                }
            raise

        q_parts = []
        if args.sheet_id:
            q_parts.append(f"sheet_id={args.sheet_id}")
        if args.ctb_name:
            q_parts.append(f"ctb={args.ctb_name}")
        if args.publish_to_cde:
            q_parts.append("publish=true")
        qs = ("?" + "&".join(q_parts)) if q_parts else ""
        base_out = {
            "kind": "cad2d_export_result",
            "projectId": target_id,
            "available": True,
            "status_code": 200,
            "format": args.format,
            "filename": art.filename,
            "media_type": art.media_type,
            "engine_id": art.engine_id,
            "license": art.license_name,
            "file_sha256": art.file_sha256,
            "byte_size": len(art.content),
            "published": False,
            "download_url": f"/api/v2/projects/{target_id}/cad2d/exports/sheet.{args.format}{qs}",
            "saved": False,
            "summary": f"Generated {art.filename} ({len(art.content)} bytes) using {art.engine_id} ({art.license_name}).",
        }
        if args.publish_to_cde:
            return _stage_tool_draft_result(
                db,
                owner=owner,
                request=request,
                project_id=target_id,
                tool_name=name,
                arguments=args.model_dump(mode="json", exclude_none=True),
                result_kind="cad2d_ghost_proposal",
                owner_summary=f"Prepared CDE publication of {art.filename} for owner acceptance.",
                target_scope="project_head",
                studio_id="architecture",
                changed_2d_count=1,
                staged_payload_extra={"export_format": args.format, "publish_to_cde": True},
                result_extra={**base_out, "tool": name},
            )
        return base_out

    if name == "cad2d_dxf_three_way_merge":
        eff_studio = getattr(args, "studio_id", None) or "architecture"
        require_cad_access(db, target_id, owner, min_role="editor", studio_id=eff_studio)
        incoming_data: str | bytes
        if args.incoming_dxf_text is not None:
            incoming_data = args.incoming_dxf_text
        elif args.incoming_attachment_id:
            _, incoming_data = read_attachment_bytes(
                args.incoming_attachment_id,
                user_id=owner,
                project_id=target_id,
            )
        else:
            raise ValueError("Provide incoming_dxf_text or incoming_attachment_id for 3-way DXF merge.")

        base_doc_obj: CadDocumentV1 | None = None
        if args.base_dxf_text is not None:
            base_doc_obj = import_from_dxf(args.base_dxf_text)

        return stage_dxf_three_way_merge_draft(
            db,
            owner=owner,
            request=request,
            project_id=target_id,
            incoming_dxf_or_doc=incoming_data,
            base_doc=base_doc_obj,
            studio_id=eff_studio,
            summary=args.summary,
            uncertain_entity_ids=set(args.uncertain_entity_ids),
            reference_only_entity_ids=set(args.reference_only_entity_ids),
        )

    raise ValueError(f"Unsupported CAD 2D tool: {name}")


def stage_dxf_three_way_merge_draft(
    db: Any,
    *,
    owner: int,
    request: Any,
    project_id: int,
    incoming_dxf_or_doc: str | bytes | Any,
    base_doc: Any | None = None,
    current_doc: Any | None = None,
    studio_id: str = "architecture",
    summary: str | None = None,
    uncertain_entity_ids: set[str] | None = None,
    reference_only_entity_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Run 3-way DXF merge + 5-node DAG recalculation and stage an AssistantDraftSession."""
    from app.services.cad_kernel.dxf_3way_merge import merge_dxf_three_way
    from app.services.cad_kernel.service import _load_current_cad_state
    from app.services.governance.dependency_graph import propagate_draft_mutation

    state = _load_current_cad_state(db, project_id, studio_id=studio_id)
    cur = current_doc if current_doc is not None else state["document"]
    base = base_doc if base_doc is not None else cur
    draft_hint = str(getattr(request, "draft_id", None) or f"merge-{project_id}-{state['journal_seq']}")

    merge_res = merge_dxf_three_way(
        base,
        cur,
        incoming_dxf_or_doc,
        draft_id=draft_hint,
        studio_id=studio_id,
        uncertain_entity_ids=uncertain_entity_ids,
        reference_only_entity_ids=reference_only_entity_ids,
    )
    dag_res = propagate_draft_mutation(
        draft_id=draft_hint,
        expected_draft_version=1,
        state={"cad_doc": merge_res["merged_doc"], "db": db, "user_id": owner},
    )
    staged_summary = dict(merge_res["staged_2d_summary"])
    staged_summary["recalculation_summary"] = dag_res["recalculation_summary"]

    conflicts_dump = [c.model_dump(mode="json") for c in merge_res["conflicts"]]
    owner_msg = summary or (
        f"Prepared 3-way DXF merge ({staged_summary['changed_count']} change(s), "
        f"{len(conflicts_dump)} conflict(s)) for owner review."
    )
    return _stage_tool_draft_result(
        db,
        owner=owner,
        request=request,
        project_id=project_id,
        tool_name="cad2d_dxf_three_way_merge",
        arguments={"project_id": project_id, "studio_id": studio_id},
        result_kind="cad2d_ghost_proposal",
        owner_summary=owner_msg,
        target_scope="project_head",
        studio_id=studio_id,
        changed_2d_count=int(staged_summary["changed_count"]),
        checks=dag_res["check_records"],
        staged_2d_summary=staged_summary,
        staged_payload_extra={
            "studio_id": studio_id,
            "cad2d_ops": merge_res["ops"],
            "auto_merged_ops": merge_res["auto_merged_ops"],
            "base_cad2d_ops": merge_res["auto_merged_ops"],
            "conflict_resolutions": merge_res["conflict_resolutions"],
            "precomputed_conflicts": conflicts_dump,
            "base_current_doc": cur.model_dump(mode="json"),
            "candidate_cad_doc": merge_res["merged_doc"].model_dump(mode="json"),
            "merged_doc": merge_res["merged_doc"].model_dump(mode="json"),
            "recalculation_summary": dag_res["recalculation_summary"],
            "stage_cad2d_artifacts": True,
        },
        result_extra={
            "tool": "cad2d_dxf_three_way_merge",
            "studio_id": studio_id,
            "cad_etag": state["cad_etag"],
            "journal_seq": state["journal_seq"],
            "recalculation_summary": dag_res["recalculation_summary"],
            "summary": owner_msg,
        },
    )


_ORIGINAL_EXECUTE = execute


def stage_review_proposal_as_draft(name: str, arguments: dict[str, Any], db: Any, owner: int, request: Any) -> dict[str, Any]:
    """Execute a previously proposed tool as a staged draft so /approve-proposal commits via AssistantDraftService."""
    res = execute(name, arguments, db, owner, request)
    if isinstance(res, dict) and res.get("draftId"):
        return res
    from app.services.assistant.draft_service import AssistantDraftService

    target_id = (arguments or {}).get("project_id") or getattr(request, "project_id", None)
    return AssistantDraftService().stage_tool_draft(
        db,
        user_id=owner,
        project_id=target_id,
        pre_conversation_id=getattr(request, "pre_conversation_id", None),
        tool_name=name,
        arguments=dict(arguments or {}),
        owner_summary=f"Prepared {name} for owner acceptance.",
    )
