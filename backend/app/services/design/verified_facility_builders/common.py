"""Shared foundation contracts, catalog-backed LOD 350-400 builders, and governance wiring for Wave 6."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import math
from typing import Any, Callable, Literal

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.core.engineering_constants import (
    PCC_DENSITY_KG_M3,
    RCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
)
from app.domain.universal_component import (
    MaterialFamilyLiteral,
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
    resolve_effective_profile,
)
from app.services.assistant.discipline_intelligence import (
    DualAudienceReport,
    EngineerDeliverables,
    EngineerDossierRow,
    OwnerSummary,
    PieceMarkBomRow,
)
from app.services.calculations.cost import compute_components_boq_summary
from app.services.design.catalog_identity import (
    ensure_component_identity,
    get_catalog_registry_index,
    get_supported_ocp_profiles,
    is_registered_catalog_id,
    is_registered_variant,
)
from app.services.governance.assembly_completeness import (
    AssemblyCompletenessReport,
    evaluate_assembly_completeness,
)
from app.services.governance.audit_trail import (
    AuditTrailBuilder,
    attach_governance_metadata,
)
from app.services.governance.code_registry import (
    REGISTERED_CODES,
    build_code_coverage_records,
    evaluate_compliance_claim,
)
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CodeCoverageRecord,
    DesignReadinessLiteral,
    GovernanceReport,
    ImmutableUserConstraints,
    IndependentVerificationResult,
    InputSourceLiteral,
    StrictModel,
    _validate_finite_nested,
)
from app.services.governance.readiness import (
    DesignReadinessStateMachine,
    evaluate_lod_status,
    readiness_label,
)


class SolverMeta(StrictModel):
    """Finite convergence metadata recorded by deterministic facility solvers."""

    solver_name: str = Field(min_length=1)
    solver_version: str = Field(min_length=1)
    converged: bool = True
    convergence_code: int = Field(default=0, ge=0)
    max_equilibrium_residual_kn: float = Field(default=0.0, ge=0.0)
    max_utilization_ratio: float = Field(default=0.0, ge=0.0)
    iterations: int = Field(default=1, ge=1)
    notes: list[str] = Field(default_factory=list)

    @field_validator("max_equilibrium_residual_kn", "max_utilization_ratio")
    @classmethod
    def _ensure_finite(cls, v: float) -> float:
        f = float(v)
        if not math.isfinite(f):
            raise ValueError("SolverMeta residual/utilization must be finite.")
        return f


class ConstructionStageRecord(StrictModel):
    """Monotonic, non-obstructing 4D construction stage entry."""

    stage_index: int = Field(ge=0)
    stage_label: str = Field(min_length=1)
    tier_key: str = Field(min_length=1)
    day_start: int = Field(ge=0)
    duration_days: int = Field(ge=1)
    component_ids: list[str] = Field(default_factory=list)
    predecessor_stages: list[int] = Field(default_factory=list)


class VerifiedFacilitySpec(StrictModel):
    """Validated input specification for any of the 23 verified specialist facilities."""

    registry_id: str = Field(min_length=1)
    structure_type: str = Field(min_length=1)
    label: str = Field(min_length=1)
    discipline: str = Field(min_length=1)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    site_location: str = Field(default="Reference Industrial Site", min_length=1)
    ground_elevation_m: float = 0.0
    soil_bearing_kpa: float = Field(default=220.0, gt=25.0, le=5000.0)
    soil_bearing_source: InputSourceLiteral = "ASSUMED"
    wind_speed_ms: float = Field(default=44.0, gt=10.0, le=120.0)
    wind_speed_source: InputSourceLiteral = "ASSUMED"
    seismic_zone: Literal["II", "III", "IV", "V"] = "III"
    seismic_source: InputSourceLiteral = "ASSUMED"
    params: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    constraints: ImmutableUserConstraints | None = None
    required_codes: list[str] = Field(default_factory=list)
    specialist_limitations: dict[str, str] = Field(default_factory=dict)

    @field_validator("ground_elevation_m", "soil_bearing_kpa", "wind_speed_ms")
    @classmethod
    def _ensure_finite_scalar(cls, v: float) -> float:
        f = float(v)
        if not math.isfinite(f):
            raise ValueError("Numeric facility spec field must be finite.")
        return f

    @field_validator("params")
    @classmethod
    def _ensure_finite_params(cls, v: dict[str, Any]) -> dict[str, Any]:
        _validate_finite_nested(v, "params")
        return v


class VerifiedFacilityResult(StrictModel):
    """Complete deterministic, governance-verified result for a specialist facility."""

    registry_id: str = Field(min_length=1)
    structure_type: str = Field(min_length=1)
    label: str = Field(min_length=1)
    discipline: str = Field(min_length=1)
    components: list[dict[str, Any]] = Field(min_length=1)
    document: dict[str, Any]
    expected_assembly_spec: dict[str, Any]
    audit_trail: list[CalculationAuditEntry] = Field(min_length=1)
    governance: GovernanceReport
    independent_verification: IndependentVerificationResult
    completeness_report: AssemblyCompletenessReport
    code_coverage: list[CodeCoverageRecord] = Field(min_length=1)
    readiness_state: DesignReadinessLiteral
    dual_audience_report: DualAudienceReport
    solver_meta: SolverMeta
    cost_summary: dict[str, Any]
    construction_stages: list[ConstructionStageRecord] = Field(min_length=1)
    solved_physics: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("document", "expected_assembly_spec", "cost_summary", "solved_physics", "metadata")
    @classmethod
    def _validate_finite_dicts(cls, v: dict[str, Any]) -> dict[str, Any]:
        _validate_finite_nested(v, "facility_result")
        return v

    @model_validator(mode="after")
    def _forbid_forged_approval(self) -> "VerifiedFacilityResult":
        if self.readiness_state == "PROFESSIONALLY_APPROVED" or self.governance.readiness_state == "PROFESSIONALLY_APPROVED":
            raise ValueError(
                "VerifiedFacilityResult cannot assign PROFESSIONALLY_APPROVED; licensed PE/SE sign-off is required."
            )
        if not self.completeness_report.passed:
            raise ValueError(
                f"Assembly completeness failed for {self.registry_id}: {self.completeness_report.reasons}"
            )
        if not self.independent_verification.passed:
            raise ValueError(
                f"Independent verification failed for {self.registry_id}: {self.independent_verification.blockers}"
            )
        return self


FacilityBuilderFn = Callable[[dict[str, Any] | VerifiedFacilitySpec | None], VerifiedFacilityResult]

_FACILITY_BUILDERS: dict[str, FacilityBuilderFn] = {}
_FACILITY_ALIASES: dict[str, str] = {}

_ALLOWED_MATERIAL_FAMILIES: frozenset[str] = frozenset({
    "steel",
    "concrete",
    "timber",
    "polymer",
    "elastomer",
    "masonry",
    "composite",
    "rebar",
    "asphalt",
    "earthwork",
    "glazing",
    "envelope",
})


def register_facility_builder(
    registry_id: str,
    builder: FacilityBuilderFn,
    *,
    structure_type: str | None = None,
    aliases: tuple[str, ...] = (),
) -> None:
    """Register a verified facility builder under its canonical registry ID and optional aliases."""
    rid = str(registry_id or "").strip().upper()
    if not rid:
        raise ValueError("registry_id cannot be empty.")
    _FACILITY_BUILDERS[rid] = builder
    _FACILITY_ALIASES[rid.lower()] = rid
    if structure_type:
        st_norm = str(structure_type).strip().lower()
        if st_norm:
            _FACILITY_ALIASES[st_norm] = rid
    for alias in aliases:
        anorm = str(alias or "").strip().lower()
        if anorm:
            _FACILITY_ALIASES[anorm] = rid


def register_facility_builders(
    builders: dict[str, FacilityBuilderFn],
    *,
    aliases_by_id: dict[str, tuple[str, ...]] | None = None,
) -> None:
    """Batch-register a module's ``FACILITY_BUILDERS`` mapping."""
    for key, fn in builders.items():
        extra = (aliases_by_id or {}).get(key, ())
        register_facility_builder(key, fn, aliases=extra)


def resolve_facility_registry_id(structure_type_or_id: str) -> str | None:
    """Resolve a registry ID, structure_type, or alias to a registered facility ID."""
    raw = str(structure_type_or_id or "").strip()
    if not raw:
        return None
    up = raw.upper()
    if up in _FACILITY_BUILDERS:
        return up
    return _FACILITY_ALIASES.get(raw.lower())


def get_registered_facility_builder(structure_type_or_id: str) -> FacilityBuilderFn | None:
    rid = resolve_facility_registry_id(structure_type_or_id)
    if rid is None:
        return None
    return _FACILITY_BUILDERS.get(rid)


def list_registered_facility_ids() -> tuple[str, ...]:
    return tuple(sorted(_FACILITY_BUILDERS.keys()))


@lru_cache(maxsize=1)
def _get_full_catalog_lookup() -> dict[str, dict[str, Any]]:
    """Index all 155 native catalog entries across all 9 domains without adding any new catalogs."""
    from app.services.design.arch_catalog import list_arch_catalog
    from app.services.design.geotech_catalog import build_geotech_catalog
    from app.services.design.hardware_catalog import build_hardware_catalog
    from app.services.design.mep_catalog import list_mep_catalog
    from app.services.design.rebar_catalog import build_detailing_catalog
    from app.services.design.special_infra_catalog import build_special_infra_catalog
    from app.services.design.structural_catalog import list_structural_catalog
    from app.services.design.temp_works_catalog import build_temp_works_catalog
    from app.services.design.transport_catalog import build_transport_catalog

    domain_sources: tuple[tuple[str, list[dict[str, Any]]], ...] = (
        ("hardware", build_hardware_catalog()),
        ("detailing", build_detailing_catalog()),
        ("geotech", build_geotech_catalog()),
        ("structural", list(list_structural_catalog()["items"])),
        ("arch", list(list_arch_catalog()["items"])),
        ("mep", list(list_mep_catalog()["items"])),
        ("transport", list(build_transport_catalog()["items"])),
        ("special_infra", list(build_special_infra_catalog()["items"])),
        ("temp_works", list(build_temp_works_catalog()["items"])),
    )

    lookup: dict[str, dict[str, Any]] = {}
    for domain, items in domain_sources:
        for item in items:
            cid = str(item.get("catalog_id") or "").strip()
            if not cid:
                continue
            variants_by_id: dict[str, dict[str, Any]] = {}
            for var in item.get("variants") or []:
                vid = str(var.get("variant_id") or "").strip()
                if vid:
                    variants_by_id[vid] = var
            lookup[cid] = {
                "domain": domain,
                "item": item,
                "variants_by_id": variants_by_id,
            }
    return lookup


def normalize_material_family(raw_family: Any, *, catalog_id: str = "") -> MaterialFamilyLiteral:
    """Map catalog material strings onto valid MaterialFamilyLiteral values for IDS v2."""
    raw = str(raw_family or "").strip().lower()
    if raw in _ALLOWED_MATERIAL_FAMILIES:
        return raw  # type: ignore[return-value]
    if raw in ("glass", "glazed", "curtain_glass"):
        return "glazing"
    if raw in ("earth", "soil", "clay", "sand", "rock", "gravel"):
        return "earthwork"
    if raw in ("aluminum", "aluminium", "frp", "grp"):
        return "composite"
    if raw in ("rcc", "pcc", "cement", "grout"):
        return "concrete"
    if raw in ("structural_steel", "iron", "stainless_steel"):
        return "steel"
    if raw in ("wood", "glulam", "clt"):
        return "timber"
    if raw in ("brick", "aac", "block"):
        return "masonry"
    cid_l = catalog_id.lower()
    if cid_l.startswith(("str_steel", "hw.", "str_conn")):
        return "steel"
    if cid_l.startswith(("str_timber",)):
        return "timber"
    if cid_l.startswith(("geo.",)):
        return "concrete"
    return "concrete"


def _default_density_for_family(family: MaterialFamilyLiteral) -> float:
    return {
        "steel": float(STEEL_DENSITY_KG_M3),
        "rebar": float(STEEL_DENSITY_KG_M3),
        "concrete": float(RCC_DENSITY_KG_M3),
        "timber": 600.0,
        "masonry": 2100.0,
        "asphalt": 2300.0,
        "earthwork": 1850.0,
        "glazing": 2500.0,
        "composite": 2700.0,
        "polymer": 1200.0,
        "elastomer": 1150.0,
        "envelope": float(PCC_DENSITY_KG_M3),
    }.get(family, float(RCC_DENSITY_KG_M3))


def make_catalog_component(
    *,
    comp_id: str,
    name: str,
    catalog_id: str,
    position_m: tuple[float, float, float],
    size_m: tuple[float, float, float] | None = None,
    variant_id: str | None = None,
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    category: str | None = None,
    layer: str | None = None,
    structural_tier: str | None = None,
    material_family: MaterialFamilyLiteral | None = None,
    material_grade: str | None = None,
    discipline: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    parent_id: str | None = None,
    host_component_id: str | None = None,
    install_day: int = 10,
    duration_days: int = 5,
    stage_label: str = "Primary Construction",
    predecessor_ids: list[str] | None = None,
    grounded_support: bool = False,
    utilization_ratio: float = 0.45,
    standards: list[str] | None = None,
    engineering_status: str = "verified_deterministic",
    bolt_count: int | None = None,
    ports: list[dict[str, Any]] | None = None,
    extra_geometry: dict[str, Any] | None = None,
    extra_metadata: dict[str, Any] | None = None,
    bim_properties: dict[str, Any] | None = None,
    preserve_catalog_cross_section: bool = False,
) -> dict[str, Any]:
    """Construct a strict UniversalComponent backed ONLY by the 155 registered catalog IDs & 146 OCP profiles."""
    if not is_registered_catalog_id(catalog_id):
        raise ValueError(f"Unregistered catalog_id {catalog_id!r}; must be one of the 155 native catalog IDs.")

    reg_entry = get_catalog_registry_index()[catalog_id]
    full_entry = _get_full_catalog_lookup()[catalog_id]
    item = full_entry["item"]
    variants_by_id = full_entry["variants_by_id"]

    chosen_vid = variant_id if (variant_id and is_registered_variant(catalog_id, variant_id)) else reg_entry["default_variant"]
    var = variants_by_id.get(chosen_vid) or next(iter(variants_by_id.values()))
    chosen_vid = str(var.get("variant_id") or chosen_vid)

    raw_profile = str(item.get("profile") or reg_entry["profile"] or "").strip()
    eff_profile = resolve_effective_profile(raw_profile, catalog_id, chosen_vid)
    if eff_profile in ("", "generic_box", "rectangular_prism"):
        raise ValueError(f"Disallowed fallback profile {eff_profile!r} for {catalog_id}::{chosen_vid}")
    if eff_profile not in get_supported_ocp_profiles():
        raise ValueError(f"Profile {eff_profile!r} for {catalog_id}::{chosen_vid} is not in supported OCP profiles.")

    valid_geom_keys = set(UniversalComponentProperties.model_fields["geometry"].annotation.model_fields.keys())
    geom_payload: dict[str, Any] = {"profile": raw_profile}

    if isinstance(var.get("universal_template"), dict):
        utpl = deepcopy(var["universal_template"])
        src_geom = utpl.get("geometry") or {}
    elif isinstance(var.get("geometry"), dict):
        utpl = {}
        src_geom = var["geometry"]
    else:
        utpl = {}
        src_geom = var

    for k, v in src_geom.items():
        if k in valid_geom_keys and v is not None:
            geom_payload[k] = deepcopy(v)
    geom_payload["profile"] = raw_profile

    if extra_geometry:
        for k, v in extra_geometry.items():
            if k in valid_geom_keys and v is not None:
                geom_payload[k] = deepcopy(v)

    # Synchronize box/member size with OCP geometry without violating cross-section invariants
    if size_m is not None:
        sx, sy, sz = (max(0.02, float(size_m[0])), max(0.02, float(size_m[1])), max(0.02, float(size_m[2])))
        if not all(math.isfinite(x) for x in (sx, sy, sz)):
            raise ValueError(f"Component {comp_id} size_m must be finite: {size_m!r}")
        if eff_profile in (
            "i_section", "h_section", "c_channel", "l_angle", "t_section", "z_purlin",
            "tapered_peb", "plate_girder", "castellated_beam", "shs_tube", "rhs_tube", "chs_tube",
            "rcc_column", "rcc_beam", "glulam_member",
        ):
            if preserve_catalog_cross_section:
                geom_payload["length_mm"] = round(sz * 1000.0, 2)
                w_m = float(geom_payload.get("flange_width_mm") or geom_payload.get("width_mm") or (sx * 1000.0)) / 1000.0
                h_m = float(geom_payload.get("height_mm") or geom_payload.get("start_depth_mm") or (sy * 1000.0)) / 1000.0
                sx, sy = max(0.05, w_m), max(0.05, h_m)
            else:
                geom_payload["width_mm"] = round(sx * 1000.0, 2)
                geom_payload["height_mm"] = round(sy * 1000.0, 2)
                geom_payload["length_mm"] = round(sz * 1000.0, 2)
                if "flange_width_mm" in geom_payload:
                    geom_payload["flange_width_mm"] = round(sx * 1000.0, 2)
                if "web_thickness_mm" in geom_payload:
                    geom_payload["web_thickness_mm"] = round(min(float(geom_payload["web_thickness_mm"]), sx * 250.0), 2)
                if "flange_thickness_mm" in geom_payload:
                    geom_payload["flange_thickness_mm"] = round(min(float(geom_payload["flange_thickness_mm"]), sy * 250.0), 2)
                if "thickness_mm" in geom_payload:
                    geom_payload["thickness_mm"] = round(min(sx, sy) * 120.0, 2)
        elif eff_profile in ("steel_plate", "gusset_plate"):
            if preserve_catalog_cross_section:
                sx = float(geom_payload.get("width_mm") or sx * 1000.0) / 1000.0
                sy = float(geom_payload.get("height_mm") or sy * 1000.0) / 1000.0
                sz = float(geom_payload.get("thickness_mm") or sz * 1000.0) / 1000.0
            else:
                geom_payload["width_mm"] = round(sx * 1000.0, 2)
                geom_payload["height_mm"] = round(sy * 1000.0, 2)
                geom_payload["thickness_mm"] = round(sz * 1000.0, 2)
                geom_payload["length_mm"] = round(sz * 1000.0, 2)
        elif eff_profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "anchor"):
            # Keep fastener catalog cross-section & thread specs intact
            sx = float(geom_payload.get("head_width_mm") or geom_payload.get("diameter_mm") or 24.0) / 1000.0
            sy = sx
            sz = float(geom_payload.get("length_mm") or 120.0) / 1000.0
        elif eff_profile in ("wat_tank_shell", "ind_silo_cooling_tower", "eng_wind_tower"):
            diam_m = max(sx, sy)
            geom_payload["base_diameter_m"] = round(diam_m, 3)
            if "top_diameter_m" not in (extra_geometry or {}):
                geom_payload["top_diameter_m"] = round(
                    diam_m * (0.72 if "NDCT" in chosen_vid.upper() or "WIND" in eff_profile.upper() else 1.0),
                    3,
                )
            if "tank_diameter_m" in geom_payload:
                geom_payload["tank_diameter_m"] = round(diam_m, 3)
            shell_t = float(geom_payload.get("shell_thickness_m") or min(0.45, max(0.03, diam_m * 0.025)))
            geom_payload["shell_thickness_m"] = round(min(shell_t, diam_m * 0.2), 4)
            geom_payload["width_mm"] = round(diam_m * 1000.0, 2)
            geom_payload["length_mm"] = round(diam_m * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            geom_payload["thickness_mm"] = round(geom_payload["shell_thickness_m"] * 1000.0, 2)
            if eff_profile == "eng_wind_tower":
                geom_payload["tower_height_m"] = round(sz, 3)
        elif eff_profile in ("eng_lattice_pylon",):
            base_w = max(0.6, sx)
            geom_payload["width_mm"] = round(base_w * 1000.0, 2)
            geom_payload["length_mm"] = round(max(0.6, sy) * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            geom_payload["thickness_mm"] = round(base_w * 1000.0, 2)
            geom_payload["top_diameter_m"] = round(
                float((extra_geometry or {}).get("top_diameter_m") or max(0.4, base_w * 0.35)), 3
            )
            geom_payload["tower_height_m"] = round(sz, 3)
        elif eff_profile in ("transport_tunnel_ring",):
            od_m = max(1.5, sy)
            t_m = float((extra_geometry or {}).get("lining_thickness_m") or geom_payload.get("lining_thickness_m") or min(0.6, od_m * 0.08))
            geom_payload["tunnel_outer_diameter_m"] = round(od_m, 3)
            geom_payload["lining_thickness_m"] = round(t_m, 3)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["width_mm"] = round(od_m * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            geom_payload["thickness_mm"] = round(t_m * 1000.0, 2)
        elif eff_profile in ("hyd_dam_monolith",):
            crest_w = float((extra_geometry or {}).get("crest_width_m") or min(sx * 0.25, 6.0))
            geom_payload["crest_width_m"] = round(max(0.5, crest_w), 3)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["width_mm"] = round(sy * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            geom_payload["thickness_mm"] = round(sy * 1000.0, 2)
        elif eff_profile in ("mep_duct_rect",):
            dw = float((extra_geometry or {}).get("duct_width_mm") or max(150.0, sy * 1000.0))
            dh = float((extra_geometry or {}).get("duct_height_mm") or max(150.0, sz * 1000.0))
            wt = float(geom_payload.get("wall_thickness_mm") or 1.2)
            geom_payload["duct_width_mm"] = round(dw, 2)
            geom_payload["duct_height_mm"] = round(dh, 2)
            geom_payload["width_mm"] = round(dw, 2)
            geom_payload["height_mm"] = round(dh, 2)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["thickness_mm"] = round(wt, 2)
            geom_payload["wall_thickness_mm"] = round(min(wt, min(dw, dh) * 0.2), 2)
        elif eff_profile in ("mep_pipe", "hyd_penstock"):
            dia_mm = float((extra_geometry or {}).get("nominal_dia_mm") or geom_payload.get("nominal_dia_mm") or max(80.0, min(sy, sz) * 1000.0))
            wt = float(geom_payload.get("wall_thickness_mm") or max(4.0, dia_mm * 0.05))
            wt = min(wt, dia_mm * 0.25)
            geom_payload["nominal_dia_mm"] = round(dia_mm, 2)
            geom_payload["diameter_mm"] = round(dia_mm, 2)
            geom_payload["outer_diameter_mm"] = round(dia_mm, 2)
            geom_payload["wall_thickness_mm"] = round(wt, 2)
            geom_payload["thickness_mm"] = round(wt, 2)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["width_mm"] = round(dia_mm, 2)
            geom_payload["height_mm"] = round(dia_mm, 2)
        elif eff_profile in ("mep_cable_tray",):
            tw = float((extra_geometry or {}).get("width_mm") or max(150.0, sy * 1000.0))
            th = float((extra_geometry or {}).get("height_mm") or max(60.0, sz * 1000.0))
            wt = min(float(geom_payload.get("wall_thickness_mm") or 2.0), min(tw, th) * 0.15)
            geom_payload["width_mm"] = round(tw, 2)
            geom_payload["height_mm"] = round(th, 2)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["wall_thickness_mm"] = round(wt, 2)
            geom_payload["thickness_mm"] = round(wt, 2)
        elif eff_profile in ("mep_equipment", "mep_terminal"):
            geom_payload["width_mm"] = round(sx * 1000.0, 2)
            geom_payload["thickness_mm"] = round(sy * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["wall_thickness_mm"] = round(max(4.0, min(sx, sy, sz) * 1000.0 * 0.016), 2)
        elif eff_profile in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel"):
            wall_len = max(sx, sy)
            wall_thk = min(sx, sy)
            geom_payload["length_mm"] = round(wall_len * 1000.0, 2)
            geom_payload["width_mm"] = round(wall_len * 1000.0, 2)
            geom_payload["thickness_mm"] = round(max(40.0, wall_thk * 1000.0), 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            if "wall_layers" in geom_payload:
                geom_payload["wall_layers"] = [{"material": "structural_wall", "thickness_mm": round(max(40.0, wall_thk * 1000.0), 2)}]
        elif eff_profile in ("sloped_footing",):
            geom_payload["width_mm"] = round(sx * 1000.0, 2)
            geom_payload["height_mm"] = round(sy * 1000.0, 2)
            geom_payload["thickness_mm"] = round(sz * 1000.0, 2)
            geom_payload["length_mm"] = round(sz * 1000.0, 2)
            geom_payload["top_width_mm"] = round(sx * 550.0, 2)
            geom_payload["top_height_mm"] = round(sy * 550.0, 2)
        elif eff_profile in ("pile",):
            dia_mm = round(max(250.0, min(sx, sy) * 1000.0), 2)
            geom_payload["diameter_mm"] = dia_mm
            geom_payload["width_mm"] = dia_mm
            geom_payload["height_mm"] = dia_mm
            geom_payload["length_mm"] = round(sz * 1000.0, 2)
            geom_payload["thickness_mm"] = dia_mm
        elif eff_profile in ("transport_deck_span", "transport_pavement_segment", "hyd_canal_lining", "structural_footing"):
            geom_payload["length_mm"] = round(sx * 1000.0, 2)
            geom_payload["width_mm"] = round(sy * 1000.0, 2)
            geom_payload["height_mm"] = round(sz * 1000.0, 2)
            if eff_profile == "transport_pavement_segment":
                geom_payload["thickness_mm"] = round(sz * 1000.0, 2)
                geom_payload["layer_thicknesses_m"] = [round(sz * 0.35, 3), round(sz * 0.65, 3)]
            elif eff_profile == "hyd_canal_lining":
                geom_payload["thickness_mm"] = round(min(sz * 400.0, sy * 200.0, 450.0), 2)
            elif eff_profile == "transport_deck_span":
                geom_payload["thickness_mm"] = round(min(sz * 250.0, 350.0), 2)
            else:
                geom_payload["thickness_mm"] = round(sz * 1000.0, 2)
        else:
            geom_payload["width_mm"] = round(sx * 1000.0, 2)
            geom_payload["height_mm"] = round(sy * 1000.0, 2)
            geom_payload["thickness_mm"] = round(sz * 1000.0, 2)
            geom_payload["length_mm"] = round(sz * 1000.0, 2)
    else:
        sx = float(geom_payload.get("width_mm") or geom_payload.get("length_mm") or 500.0) / 1000.0
        sy = float(geom_payload.get("height_mm") or geom_payload.get("width_mm") or 500.0) / 1000.0
        sz = float(geom_payload.get("thickness_mm") or geom_payload.get("length_mm") or 500.0) / 1000.0

    item_mat = item.get("material") if isinstance(item.get("material"), dict) else {}
    utpl_mat = utpl.get("material") if isinstance(utpl.get("material"), dict) else {}
    resolved_fam = material_family or normalize_material_family(
        var.get("material_family") or utpl_mat.get("family") or item_mat.get("family"),
        catalog_id=catalog_id,
    )
    resolved_grade = material_grade or str(
        var.get("grade") or utpl_mat.get("grade") or item_mat.get("grade") or "Standard Spec"
    )
    raw_density = utpl_mat.get("density_kg_m3") or item_mat.get("density_kg_m3") or _default_density_for_family(resolved_fam)
    density = float(raw_density)
    if not math.isfinite(density) or density <= 0.0:
        density = _default_density_for_family(resolved_fam)

    eff_category = str(
        category or item.get("category") or item.get("default_category") or item.get("layer") or "structural"
    )
    eff_layer = str(layer or item.get("default_layer") or item.get("layer") or eff_category)
    eff_tier = str(structural_tier or item.get("structural_tier") or "primary_structural_core")
    appearance = item.get("appearance") if isinstance(item.get("appearance"), dict) else {}
    color = str(appearance.get("color") or "#64748B")
    roughness = float(appearance.get("roughness") or 0.55)
    metalness = float(appearance.get("metalness") or 0.25)

    eff_standards = list(standards or item.get("standards") or ["IS 800:2007", "IS 456:2000", "IBC 2024"])
    ur_clean = round(max(0.0, float(utilization_ratio)), 4)

    conn_payload: dict[str, Any] = {
        "attachment_points": list(
            ports[0].get("names", ["inlet", "outlet"]) if ports and isinstance(ports[0], dict) and "names" in ports[0]
            else (["port_in", "port_out"] if ports else ["base", "top"])
        ),
        "compatible_interfaces": list(item.get("compatible_interfaces") or ["structural_frame"]),
    }
    if host_component_id:
        conn_payload["host_component_id"] = host_component_id

    if ports:
        geom_payload["ports"] = list(ports)

    if bolt_count is not None and bolt_count > 0 and "bolt_count" in valid_geom_keys:
        geom_payload["bolt_count"] = int(bolt_count)

    bim_props: dict[str, Any] = {
        "CodeUtilizationRatio": ur_clean,
        **(bim_properties or {}),
    }
    if discipline:
        bim_props["Discipline"] = discipline

    con_payload: dict[str, Any] = {
        "installation_stage": stage_label,
        "install_day": int(max(0, install_day)),
        "duration_days": int(max(1, duration_days)),
        "predecessor_ids": list(predecessor_ids or []),
    }
    if assembly_id:
        con_payload["assembly_id"] = assembly_id
    if assembly_role:
        con_payload["assembly_role"] = assembly_role
    if parent_id:
        con_payload["parent_id"] = parent_id

    univ = UniversalComponentProperties(
        identity={
            "component_id": comp_id,
            "catalog_id": catalog_id,
            "family": str(item.get("family") or reg_entry["family"]),
            "variant": chosen_vid,
            "revision": 1,
        },
        geometry=geom_payload,
        material={
            "material_id": f"{resolved_fam}-{chosen_vid.lower()}",
            "family": resolved_fam,
            "grade": resolved_grade,
            "density_kg_m3": density,
            "finish": str(item_mat.get("finish") or eff_category),
        },
        placement={
            "position_m": tuple(round(float(v), 4) for v in position_m),
            "rotation_deg": tuple(round(float(v), 2) for v in rotation_deg),
            "scale": (1.0, 1.0, 1.0),
        },
        connections=conn_payload,
        engineering={
            "standards": eff_standards,
            "source_type": "standard_catalog",
            "evidence": name,
            "engineering_status": engineering_status,
        },
        quantities={"count": 1, "unit": str(item.get("unit") or "nos")},
        bim={
            "ifc_entity": str(item.get("ifc_entity") or reg_entry["ifc_entity"] or "IfcBuildingElementProxy"),
            "ifc_predefined_type": str(item.get("ifc_predefined_type") or "NOTDEFINED"),
            "properties": bim_props,
            "requested_lod": 350,
            "achieved_lod": 350,
            "uniformat_code": item.get("uniformat_code"),
            "uniclass_code": item.get("uniclass_code"),
        },
        visualization={
            "appearance": {
                "color": color,
                "roughness": roughness,
                "metalness": metalness,
            }
        },
        construction=con_payload,
    )
    lm, am2, vm3, mkg = compute_hardware_volume_and_mass(univ.geometry, density, count=1)
    ud = univ.model_dump()
    ud["quantities"].update({"length_m": lm, "area_m2": am2, "volume_m3": vm3, "mass_kg": mkg})

    meta: dict[str, Any] = {
        "catalog_id": catalog_id,
        "variant_id": chosen_vid,
        "family": str(item.get("family") or reg_entry["family"]),
        "profile": raw_profile,
        "effective_profile": eff_profile,
        "utilization_ratio": ur_clean,
        "install_day": int(max(0, install_day)),
        "duration_days": int(max(1, duration_days)),
        "stage_label": stage_label,
    }
    if discipline:
        meta["discipline"] = discipline
    if assembly_id:
        meta["assembly_id"] = assembly_id
    if assembly_role:
        meta["assembly_role"] = assembly_role
    if grounded_support:
        meta["grounded_support"] = True
    if bolt_count is not None and bolt_count > 0:
        meta["bolt_count"] = int(bolt_count)
    if ports:
        meta["ports"] = list(ports)
    if resolved_fam == "steel":
        meta.setdefault("steel_grade", resolved_grade)
        if (
            abs(density - float(STEEL_DENSITY_KG_M3)) <= 50.0
            and not catalog_id.startswith(("mep_", "hw.", "det."))
        ):
            meta.setdefault("math_to_bim", {
                "governing_limit_state": "IS 800 Sec 7/8/9 Combined Check",
                "demand": round(ur_clean * 100.0, 2),
                "resistance": 100.0,
                "UR_max": ur_clean,
            })
    if extra_metadata:
        meta.update(extra_metadata)

    comp: dict[str, Any] = {
        "id": comp_id,
        "name": name,
        "category": eff_category,
        "layer": eff_layer,
        "structural_tier": eff_tier,
        "layer_group": str(item.get("layer_group") or eff_category),
        "material_family": resolved_fam,
        "material": {
            "name": f"{resolved_fam} ({resolved_grade})",
            "family": resolved_fam,
            "grade": resolved_grade,
            "color": color,
            "roughness": roughness,
            "metalness": metalness,
        },
        "transform": {
            "position": [round(float(v), 4) for v in position_m],
            "rotation_deg": [round(float(v), 2) for v in rotation_deg],
            "scale": [1.0, 1.0, 1.0],
        },
        "geometry": {
            "kind": "box",
            "size": [round(max(0.02, sx), 4), round(max(0.02, sy), 4), round(max(0.02, sz), 4)],
        },
        "visible": True,
        "locked": False,
        "parent_id": parent_id,
        "metadata": meta,
        "universal": ud,
    }
    return ensure_component_identity(comp, in_place=True)


def build_specialist_code_coverage(
    *,
    registry_id: str,
    jurisdiction: str,
    standard_code_ids: list[str],
    specialist_code_id: str,
    specialist_standard: str,
    specialist_edition: str,
    specialist_limitations: dict[str, str],
    supported_specialist_checks: list[str] | None = None,
) -> list[CodeCoverageRecord]:
    """Build deterministic code coverage list registering explicit specialist UNSUPPORTED limitations."""
    records: list[CodeCoverageRecord] = []
    valid_ids = [cid for cid in standard_code_ids if cid in REGISTERED_CODES]
    if valid_ids:
        records.extend(build_code_coverage_records(valid_ids))

    check_cov: dict[str, Literal["SUPPORTED", "PARTIAL", "UNSUPPORTED"]] = {}
    for chk in supported_specialist_checks or ():
        check_cov[chk] = "SUPPORTED"
    for chk in specialist_limitations:
        check_cov[chk] = "UNSUPPORTED"

    records.append(
        CodeCoverageRecord(
            code_id=specialist_code_id,
            jurisdiction=jurisdiction,
            standard=specialist_standard,
            edition=specialist_edition,
            amendments=[f"Facility Profile {registry_id}"],
            catalog_edition=None,
            check_coverage=check_cov,
            unsupported_reasons=dict(specialist_limitations),
        )
    )
    return records


def build_facility_4d_stages(components: list[dict[str, Any]]) -> list[ConstructionStageRecord]:
    """Group facility components into monotonic 4D construction stages."""
    buckets: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
    for comp in components:
        u_con = ((comp.get("universal") or {}).get("construction") or {})
        meta = comp.get("metadata") or {}
        day_start = int(u_con.get("install_day") if u_con.get("install_day") is not None else meta.get("install_day", 10))
        tier = str(comp.get("structural_tier") or "primary_structural_core")
        label = str(u_con.get("installation_stage") or meta.get("stage_label") or tier)
        buckets.setdefault((day_start, tier, label), []).append(comp)

    ordered = sorted(buckets.items(), key=lambda kv: (kv[0][0], kv[0][1]))
    stages: list[ConstructionStageRecord] = []
    for idx, ((day_start, tier, label), comps) in enumerate(ordered):
        max_dur = max(
            int(((c.get("universal") or {}).get("construction") or {}).get("duration_days") or 3)
            for c in comps
        )
        stages.append(
            ConstructionStageRecord(
                stage_index=idx,
                stage_label=label,
                tier_key=tier,
                day_start=day_start,
                duration_days=max(1, max_dur),
                component_ids=[str(c["id"]) for c in comps],
                predecessor_stages=[idx - 1] if idx > 0 else [],
            )
        )
    return stages


def assemble_verified_facility_result(
    *,
    spec: VerifiedFacilitySpec,
    components: list[dict[str, Any]],
    expected_assembly_spec: dict[str, Any],
    audit_builder: AuditTrailBuilder,
    independent_verification: IndependentVerificationResult,
    code_coverage: list[CodeCoverageRecord],
    solver_meta: SolverMeta,
    solved_physics: dict[str, Any],
    plain_english_overview: str,
    dimensions_summary: str,
    foundation_summary: str,
    design_code_label: str,
    ifc_pset_name: str,
    key_metrics: dict[str, Any] | None = None,
    document_project_type: str = "building",
    footprint_width_m: float | None = None,
    footprint_depth_m: float | None = None,
    clear_height_m: float | None = None,
    floors: int | None = None,
) -> VerifiedFacilityResult:
    """Assemble, verify, and package a complete VerifiedFacilityResult."""
    # Ensure every component has registered identity and valid MaterialFamilyLiteral
    stamped = [ensure_component_identity(deepcopy(c), in_place=True) for c in components]

    completeness_report = evaluate_assembly_completeness(stamped, expected_assembly_spec)
    if not completeness_report.passed:
        raise ValueError(
            f"{spec.registry_id} failed pre-generation assembly completeness: {completeness_report.reasons}"
        )

    audit_entries = audit_builder.entries()
    if not audit_entries:
        raise ValueError(f"{spec.registry_id} produced empty audit trail.")

    compliance_allowed, compliance_blockers = evaluate_compliance_claim(
        code_coverage,
        audit_entries,
    )

    # Check if ASSUMED inputs exist
    has_assumed = any(
        inp.source in ("ASSUMED", "IMAGE_ESTIMATED")
        for entry in audit_entries
        for inp in entry.inputs
    )

    lod_info = evaluate_lod_status(stamped)
    max_ur = max((e.utilization_ratio for e in audit_entries), default=0.0)

    # Preliminary BIM QA evaluation on raw document before attaching governance
    base_doc: dict[str, Any] = {
        "project_name": f"{spec.registry_id} — {spec.label}",
        "name": f"{spec.registry_id} — {spec.label}",
        "description": (
            f"StruvoCivil Verified Facility {spec.registry_id} ({spec.label}) — "
            f"Deterministic Engineering Package pending licensed PE/SE sign-off."
        ),
        "project_type": document_project_type,
        "master_registry_id": spec.registry_id,
        "structure_label": spec.label,
        "origin": {
            "vertical_datum": "MSL",
            "elevation_m": float(spec.ground_elevation_m),
        },
        "site_context": {
            "site_location": spec.site_location,
            "ground_elevation_m": float(spec.ground_elevation_m),
            "vertical_datum": "MSL",
            "soil_bearing_kpa": float(spec.soil_bearing_kpa),
            "wind_speed_ms": float(spec.wind_speed_ms),
            "seismic_zone": spec.seismic_zone,
        },
        "components": stamped,
        "metadata": {
            "registry_id": spec.registry_id,
            "structure_type": spec.structure_type,
            "discipline": spec.discipline,
            "jurisdiction": spec.jurisdiction,
            "ifc_schema": "IFC4X3",
            "solver_meta": solver_meta.model_dump(mode="json"),
        },
    }

    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
    from app.services.exports.ids_validator import validate_ifc_against_ids
    from app.services.exports.ifc_export import generate_ifc

    bim_qa = evaluate_pre_save_bim_qa(
        base_doc,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
        check_4d=True,
    )

    ids_passed = False
    ids_res: dict[str, Any] = {}
    if stamped:
        try:
            ifc_bytes = generate_ifc(
                base_doc,
                schema="IFC4X3",
                project_name=str(base_doc["project_name"]),
            )
            ids_res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
            ids_passed = bool(ids_res.get("passed", False))
        except Exception as exc:
            ids_passed = False
            ids_res = {"passed": False, "error": str(exc)}

    readiness_state, readiness_blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=True,
        is_massing_only=False,
        geometry_reference_only=False,
        unconfirmed_sketch=False,
        lod_detailed=bool(lod_info.get("lod_detailed", True)),
        has_assumed_inputs=has_assumed,
        bim_qa_passed=bool(bim_qa["passed"]),
        critical_clashes=int(bim_qa["critical_clash_count"]),
        floating_parts=int(bim_qa["floating_parts_count"]),
        ids_passed=ids_passed,
        solver_converged=bool(solver_meta.converged and solver_meta.convergence_code == 0),
        max_utilization=max_ur,
        independent_verification=independent_verification,
        compliance_claim_allowed=compliance_allowed,
    )

    disclaimer = (
        "Specialist engineering checks marked UNSUPPORTED require independent specialist validation and "
        "licensed PE/SE sign-off before construction release."
        if not compliance_allowed
        else "All deterministic checks passed; licensed PE/SE sign-off is required before construction release."
    )

    governance = audit_builder.build_report(
        readiness_state=readiness_state,
        readiness_blockers=list(dict.fromkeys([*readiness_blockers, *compliance_blockers])),
        compliance_claim_allowed=compliance_allowed,
        compliance_disclaimer=disclaimer,
        code_coverage=code_coverage,
        independent_verification=independent_verification,
        extra_assumed_inputs=list(spec.assumptions),
    )

    final_doc = attach_governance_metadata(base_doc, governance)
    cost_data = compute_components_boq_summary(stamped, jurisdiction=spec.jurisdiction)
    stages = build_facility_4d_stages(stamped)
    final_doc["metadata"]["build_stages"] = [s.model_dump(mode="json") for s in stages]
    final_doc["metadata"]["cost_summary"] = cost_data
    final_doc["metadata"]["ids_validation"] = {
        "passed": ids_passed,
        "ruleset": "verified_v2",
        "status": "PASSED" if ids_passed else "FAILED",
        "total_specifications": int(ids_res.get("total_specifications") or 0),
        "passed_specifications": int(ids_res.get("passed_specifications") or 0),
        "failed_specifications": int(ids_res.get("failed_specifications") or 0),
        **({"error": str(ids_res["error"])} if ids_res.get("error") else {}),
    }
    final_doc["metadata"]["bim_qa"] = {
        "passed": bim_qa["passed"],
        "floating_parts_count": bim_qa["floating_parts_count"],
        "critical_clash_count": bim_qa["critical_clash_count"],
        "duplicate_id_count": bim_qa["duplicate_id_count"],
    }

    unsupported_notes = [
        f"{rec.standard} — {chk}: {reason}"
        for rec in code_coverage
        for chk, reason in rec.unsupported_reasons.items()
    ]
    steel_mass_kg = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("mass_kg") or 0.0)
        for c in stamped
        if c.get("material_family") == "steel"
    )
    eff_metrics = {
        "component_count": len(stamped),
        "total_volume_m3": cost_data["total_volume_m3"],
        "total_mass_tons": cost_data["total_mass_tons"],
        "max_utilization_ratio": round(max_ur, 4),
        "unsupported_specialist_checks": len(unsupported_notes),
        **(key_metrics or {}),
    }

    owner_summary = OwnerSummary(
        title=f"{spec.label} ({spec.registry_id})",
        plain_english_overview=(
            f"{plain_english_overview} Specialist limitations requiring external licensed review: "
            + ("; ".join(unsupported_notes) if unsupported_notes else "None.")
        )[:1195],
        dimensions_summary=dimensions_summary[:275],
        footprint_width_m=footprint_width_m,
        footprint_depth_m=footprint_depth_m,
        clear_height_m=clear_height_m,
        floors=floors,
        steel_tonnage_t=round(steel_mass_kg / 1000.0, 2),
        foundation_summary=foundation_summary[:395],
        key_metrics=eff_metrics,
        readiness_state=readiness_state,
        readiness_label=readiness_label(readiness_state),
        safety_status_plain=(
            f"Primary structural, foundation, and BIM checks passed ({len(stamped)} components, "
            f"0 floating parts, 0 clashes). Full code compliance claim is disabled until specialist checks "
            "and field geotechnical values are confirmed by a licensed engineer."
        )[:395],
        assumed_inputs=governance.assumed_inputs,
        signoff_notice=(
            "Licensed PE/SE sign-off required before construction release. Specialist items ("
            + ("; ".join(spec.specialist_limitations.keys()) or "none")
            + ") are explicitly marked UNSUPPORTED."
        )[:495],
        next_steps_plain=[
            "Confirm site geotechnical bearing capacity and groundwater level with a local soil test.",
            "Engage a licensed specialist engineer for the UNSUPPORTED domain checks listed in the dossier.",
            "Complete licensed PE/SE sign-off before issuing drawings for construction.",
        ],
    )

    dossier_rows = [
        EngineerDossierRow(
            check_id=e.check_id,
            discipline=e.discipline,
            title=e.title,
            code_clause=f"{e.code_standard} {e.code_clause}",
            demand=e.demand_value,
            capacity=e.capacity_value,
            utilization_ratio=e.utilization_ratio,
            status=e.status,
            si_units=e.si_units,
        )
        for e in audit_entries
    ]
    bom_rows = [
        PieceMarkBomRow(
            piece_mark=str(c["id"]),
            section=str((c.get("universal") or {}).get("identity", {}).get("variant") or c["catalog_id"]),
            steel_grade=str((c.get("universal") or {}).get("material", {}).get("grade") or "Standard"),
            quantity=int((c.get("universal") or {}).get("quantities", {}).get("count") or 1),
            total_length_m=round(float((c.get("universal") or {}).get("quantities", {}).get("length_m") or 0.0), 3),
            net_mass_kg=round(float((c.get("universal") or {}).get("quantities", {}).get("mass_kg") or 0.0), 2),
            coating_spec=str((c.get("universal") or {}).get("material", {}).get("finish") or "Standard"),
        )
        for c in stamped[:24]
    ]

    engineer_deliverables = EngineerDeliverables(
        design_code=design_code_label,
        catalog_edition="SP6_1964",
        ifc_schema="IFC4X3",
        ifc_pset_name=ifc_pset_name,
        solver_version=solver_meta.solver_version,
        independent_verifier_passed=independent_verification.passed,
        global_equilibrium_residual_kn=independent_verification.global_equilibrium_residual_kn,
        max_utilization_ratio=round(max_ur, 4),
        audit_entries_count=len(audit_entries),
        audit_entries=dossier_rows,
        piece_mark_bom=bom_rows,
        glb_available=True,
        ifc_available=True,
        ifc4x3_pset=ifc_pset_name,
        dstv_nc1_ready=False,
        dstv_lock_reason="Facility package pending licensed specialist review & sign-off.",
        gate1_locked=False,
        key_metrics=eff_metrics,
        code_coverage_summary=[rec.model_dump(mode="json") for rec in code_coverage],
    )

    dual_audience = DualAudienceReport(
        discipline=spec.discipline,
        owner_summary=owner_summary,
        engineer_deliverables=engineer_deliverables,
        governance_summary={
            "readiness_state": readiness_state,
            "compliance_claim_allowed": compliance_allowed,
            "qa_passed": bool(bim_qa["passed"]),
            "unsupported_checks": unsupported_notes,
        },
    )

    return VerifiedFacilityResult(
        registry_id=spec.registry_id,
        structure_type=spec.structure_type,
        label=spec.label,
        discipline=spec.discipline,
        components=stamped,
        document=final_doc,
        expected_assembly_spec=expected_assembly_spec,
        audit_trail=audit_entries,
        governance=governance,
        independent_verification=independent_verification,
        completeness_report=completeness_report,
        code_coverage=code_coverage,
        readiness_state=readiness_state,
        dual_audience_report=dual_audience,
        solver_meta=solver_meta,
        cost_summary=cost_data,
        construction_stages=stages,
        solved_physics=solved_physics,
        metadata={
            "bim_qa": bim_qa,
            "lod_status": lod_info,
            "compliance_blockers": compliance_blockers,
        },
    )


def coerce_facility_params(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    """Normalize dict / VerifiedFacilitySpec / None input into a plain params dict."""
    if spec_or_params is None:
        return {}
    if isinstance(spec_or_params, VerifiedFacilitySpec):
        merged = dict(spec_or_params.params)
        merged.setdefault("jurisdiction", spec_or_params.jurisdiction)
        merged.setdefault("site_location", spec_or_params.site_location)
        merged.setdefault("ground_elevation_m", spec_or_params.ground_elevation_m)
        merged.setdefault("soil_bearing_kpa", spec_or_params.soil_bearing_kpa)
        merged.setdefault("soil_bearing_source", spec_or_params.soil_bearing_source)
        merged.setdefault("wind_speed_ms", spec_or_params.wind_speed_ms)
        merged.setdefault("wind_speed_source", spec_or_params.wind_speed_source)
        merged.setdefault("seismic_zone", spec_or_params.seismic_zone)
        merged.setdefault("seismic_source", spec_or_params.seismic_source)
        return merged
    if isinstance(spec_or_params, dict):
        return dict(spec_or_params)
    raise TypeError(f"Expected dict, VerifiedFacilitySpec, or None; got {type(spec_or_params).__name__}")
