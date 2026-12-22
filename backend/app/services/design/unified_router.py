"""Deterministic entry point for canonical structure generation."""

from dataclasses import dataclass
from importlib import import_module
import logging
from math import isclose
import re
from time import perf_counter

from pydantic import ValidationError

from app.core.generator_capabilities import (
    GENERATOR_CAPABILITY_MATRIX, REGISTRY_GENERATION_CONTRACTS, GeneratorCapability,
)
from app.core.project_catalog import asset_supports_generation
from app.domain.routing_errors import (
    AmbiguousStructureIntentError, DimensionOutOfEnvelopeError, GeneratorExecutionError,
    InvalidDesignBasisError, MissingGeometryOrCrsError, UnifiedRoutingError, UnsupportedStructureTypeError,
)
from app.domain.structure_intent import (
    DimensionSpecification, IntentCandidate, StructureGenerationIntent, ValidatedDesignBasis,
)
from app.services.design.alignment_geometry import AlignmentContext, polyline_length_xy
from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.editable_model import document_to_geometry_spec, geometry_spec_to_document, validate_document
from app.services.design.transport_alignment import ParametricAlignmentSpec
from app.services.design.semantic_intent import build_semantic_design_spec
from app.services.design.unified_context import UnifiedSiteContext, build_unified_site_context, canonical_hash, load_generation_site_inputs
from app.services.design.unified_engineering import evaluate_unified_engineering, validate_design_basis
from app.services.design.universal_spec import (
    ARCHETYPE_TO_PROJECT_TYPE,
    SemanticDesignProfile,
    UniversalStructuralSpec,
)

logger = logging.getLogger(__name__)
MIN_CONFIDENCE = 0.78
AMBIGUITY_MARGIN = 0.08
_SYNONYMS = {
    "residential house": "STRUC-01-001",
    "detached house": "STRUC-01-001",
    "residential apartment": "STRUC-01-013",
    "apartment building": "STRUC-01-013",
    "office building": "STRUC-02-001",
    "commercial office": "STRUC-02-001",
    "glulam hall": "STRUC-03-012",
    "municipal hall": "STRUC-03-020",
    "city hall": "STRUC-03-020",
    "space dome": "STRUC-04-002",
    "indoor sports arena": "STRUC-04-003",
    "sports arena": "STRUC-04-003",
    "tensile canopy": "STRUC-04-017",
    "industrial shed": "STRUC-05-003",
    "peb shed": "STRUC-05-003",
    "pre engineered building": "STRUC-05-003",
    "warehouse": "STRUC-05-005",
    "steel warehouse": "STRUC-05-005",
    "peb warehouse": "STRUC-05-005",
    "pre engineered warehouse": "STRUC-05-005",
    "pre engineered steel warehouse": "STRUC-05-005",
    "distribution center": "STRUC-05-005",
    "logistics warehouse": "STRUC-05-005",
    "logistics hub": "STRUC-05-005",
    "cold storage": "STRUC-05-006",
    "refrigerated warehouse": "STRUC-05-006",
    "grain silo": "STRUC-05-008",
    "tank farm": "STRUC-05-009",
    "cooling tower": "STRUC-05-024",
    "industrial chimney": "STRUC-05-023",
    "pipe rack": "STRUC-05-025",
    "i girder": "STRUC-06-002",
    "i girder bridge": "STRUC-06-002",
    "box girder": "STRUC-06-003",
    "box girder bridge": "STRUC-06-003",
    "arch bridge": "STRUC-06-004",
    "truss bridge": "STRUC-06-005",
    "cantilever bridge": "STRUC-06-006",
    "suspension bridge": "STRUC-06-007",
    "cable stayed bridge": "STRUC-06-008",
    "pedestrian bridge": "STRUC-06-014",
    "movable bridge": "STRUC-06-020",
    "floating bridge": "STRUC-06-026",
    "pipeline bridge": "STRUC-06-029",
    "flyover viaduct": "STRUC-06-017",
    "national highway": "STRUC-07-002",
    "rigid pavement": "STRUC-07-010",
    "signalized intersection": "STRUC-07-018",
    "traffic roundabout": "STRUC-07-019",
    "road interchange": "ASSET-interchange",
    "ballasted railway": "STRUC-08-001",
    "high speed rail": "STRUC-08-002",
    "elevated metro": "STRUC-08-004",
    "railway station": "STRUC-08-011",
    "aerial ropeway": "STRUC-08-019",
    "bored tunnel": "ASSET-tunnel",
    "utility tunnel": "STRUC-09-005",
    "cut and cover tunnel": "STRUC-09-008",
    "natm tunnel": "STRUC-09-010",
    "airport runway": "STRUC-10-002",
    "aircraft apron": "STRUC-10-004",
    "aircraft hangar": "STRUC-10-008",
    "concrete gravity dam": "STRUC-11-001",
    "arch dam": "STRUC-11-002",
    "embankment dam": "STRUC-11-005",
    "navigation lock": "STRUC-11-035",
    "water treatment plant": "STRUC-12-001",
    "elevated service reservoir": "STRUC-12-009",
    "wastewater treatment plant": "ASSET-wastewater",
    "sewage treatment plant": "STRUC-12-025",
    "sanitary landfill": "STRUC-12-039",
    "quay wall": "STRUC-13-009",
    "rubble mound breakwater": "STRUC-13-017",
    "offshore monopile": "STRUC-13-033",
    "solar pv farm": "STRUC-14-005",
    "wind turbine": "STRUC-14-008",
    "electrical substation": "STRUC-14-013",
    "telecom tower": "STRUC-14-021",
    "isolated footing": "STRUC-15-001",
    "combined footing": "STRUC-15-002",
    "strip footing": "STRUC-15-003",
    "strap footing": "STRUC-15-004",
    "raft foundation": "STRUC-15-005",
    "ring foundation": "STRUC-15-006",
    "grillage foundation": "STRUC-15-007",
    "driven pile": "STRUC-15-008",
    "bored pile": "STRUC-15-009",
    "drilled shaft": "STRUC-15-010",
    "caisson foundation": "STRUC-15-011",
    "micropile foundation": "STRUC-15-012",
    "helical pile": "STRUC-15-013",
    "diaphragm wall": "STRUC-15-014",
    "secant pile wall": "STRUC-15-015",
    "gravity retaining wall": "STRUC-15-017",
    "cantilever retaining wall": "STRUC-15-018",
    "counterfort retaining wall": "STRUC-15-019",
    "mse retaining wall": "STRUC-15-020",
    "gabion retaining wall": "STRUC-15-022",
    "sheet pile wall": "STRUC-15-023",
    "landscape retaining wall": "STRUC-16-014",
    "security barrier": "STRUC-17-008",
    "cyclone shelter": "STRUC-17-010",
}


def _words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _find(registry_id: str):
    contract = REGISTRY_GENERATION_CONTRACTS.get(registry_id)
    if contract is None:
        raise UnsupportedStructureTypeError("Unknown structure registry ID.", details={"registry_id": registry_id})
    return contract


def _candidates(intent: StructureGenerationIntent, project_type: str | None) -> list[IntentCandidate]:
    brief = _words(intent.brief)
    matches = {}
    if brief:
        for contract in REGISTRY_GENERATION_CONTRACTS.values():
            if contract.disposition in ("site_reference_only", "composition_only"):
                continue
            label = _words(contract.label)
            if label == brief:
                matches[contract.canonical_registry_id] = (1.0, "Exact catalog label")
            elif len(label.split()) > 1 and f" {label} " in f" {brief} ":
                matches.setdefault(contract.canonical_registry_id, (0.86, "Complete catalog phrase"))
        for alias, registry_id in _SYNONYMS.items():
            if f" {alias} " in f" {brief} ":
                canonical = _find(registry_id).canonical_registry_id
                matches.setdefault(canonical, (0.93, "Registered structure synonym"))

    for registry_id in intent.candidate_ids:
        if registry_id in REGISTRY_GENERATION_CONTRACTS:
            canonical = _find(registry_id).canonical_registry_id
            matches.setdefault(canonical, (0.60, "Candidate proposed by the caller"))

    # A known project asset is an authorized default when the request does not describe a new structure.
    default = f"ASSET-{project_type}"
    if not brief and not intent.candidate_ids and default in REGISTRY_GENERATION_CONTRACTS:
        matches[default] = (1.0, "Explicit project asset selection")

    result = []
    for registry_id, (score, reason) in sorted(matches.items(), key=lambda item: (-item[1][0], item[0])):
        record = _find(registry_id)
        if intent.category_number is None or record.category_number == intent.category_number:
            result.append(IntentCandidate(registry_id=registry_id, label=record.label, score=score, reasons=[reason]))
    return result[:8]


@dataclass(frozen=True)
class PreparedGeneration:
    intent: StructureGenerationIntent
    capability: GeneratorCapability
    site: UnifiedSiteContext
    inputs: dict
    generation_request_hash: str

    def as_dict(self) -> dict:
        return {"intent": self.intent.model_dump(mode="json"), "site": self.site.as_dict(),
                "execution": self.capability.execution_metadata().model_dump(mode="json"),
                "generation_request_hash": self.generation_request_hash, "inputs": self.inputs}


class UnifiedStructureRouter:
    def resolve_intent(self, intent: StructureGenerationIntent, project_type: str | None = None):
        explicit = []
        if intent.master_registry_id:
            explicit.append(_find(intent.master_registry_id))
            if not intent.master_registry_id.startswith("STRUC-"):
                raise UnsupportedStructureTypeError("A Master Structure ID must identify a Master Structure entry.")
        if intent.asset_catalog_id:
            asset = intent.asset_catalog_id.removeprefix("ASSET-")
            explicit.append(_find(f"ASSET-{asset}"))
        if intent.capability_id:
            capability = GENERATOR_CAPABILITY_MATRIX.get(intent.capability_id)
            if capability is None:
                raise UnsupportedStructureTypeError("Unknown generator capability.", details={"capability_id": intent.capability_id})
            explicit.append(_find(capability.registry_id))
        archetype = intent.archetype or (intent.design_spec or {}).get("archetype")
        if archetype is not None:
            explicit.append(_find(f"ARCH-{archetype}"))
        if intent.design_spec is not None and archetype is None and not explicit:
            raise InvalidDesignBasisError("The structured design specification must identify its archetype or capability.")

        choices = []
        allowed = None
        if explicit:
            record = explicit[0]
            allowed = set(record.capability_ids)
            for item in explicit[1:]:
                allowed.intersection_update(item.capability_ids)
            if intent.capability_id:
                allowed.intersection_update({intent.capability_id})
            if (len(explicit) > 1 or intent.capability_id) and not allowed:
                raise AmbiguousStructureIntentError(
                    "The explicit selections identify different structures.",
                    details={"candidates": [{"registry_id": item.registry_id, "label": item.label, "score": 1.0,
                                             "reasons": ["Explicit selection"]} for item in explicit]},
                )
            confidence = 1.0
        elif intent.structure_form:
            forms = [cap for cap in GENERATOR_CAPABILITY_MATRIX.values() if cap.structure_form == intent.structure_form]
            if not forms:
                raise UnsupportedStructureTypeError("Unknown canonical structure form.", details={"structure_form": intent.structure_form})
            record = _find(forms[0].registry_id)
            confidence = 1.0
        else:
            choices = _candidates(intent, project_type)
            same_capability_tie = False
            if len(choices) > 1 and choices[0].score >= MIN_CONFIDENCE:
                top_tied = [c for c in choices if choices[0].score - c.score < AMBIGUITY_MARGIN]
                top_caps = {tuple(_find(c.registry_id).capability_ids) for c in top_tied}
                if len(top_caps) == 1 and next(iter(top_caps)):
                    same_capability_tie = True
            if (not choices or choices[0].score < MIN_CONFIDENCE
                    or (len(choices) > 1 and choices[0].score - choices[1].score < AMBIGUITY_MARGIN and not same_capability_tie)):
                raise AmbiguousStructureIntentError(
                    "Select the intended structure before generating.",
                    details={"candidates": [choice.model_dump(mode="json") for choice in choices]},
                    suggested_actions=["Choose a catalog entry or provide an explicit capability ID."],
                )
            record = _find(choices[0].registry_id)
            confidence = choices[0].score

        if not record.capability_ids:
            raise UnsupportedStructureTypeError(
                record.reason or "No compatible standalone generator is available.",
                details={"registry_id": record.registry_id, "canonical_registry_id": record.canonical_registry_id,
                         "label": record.label, "disposition": record.disposition},
            )
        rank = {"dedicated_parametric": 0, "curated_composite": 1, "simplified_envelope": 2}
        capability = min((GENERATOR_CAPABILITY_MATRIX[key] for key in (allowed or record.capability_ids)),
                         key=lambda cap: (rank[cap.fidelity_tier], cap.capability_id))
        if intent.structure_form and intent.structure_form != capability.structure_form:
            raise AmbiguousStructureIntentError("The requested form conflicts with the selected capability.",
                                                details={"capability_id": capability.capability_id,
                                                         "structure_form": capability.structure_form})
        if intent.category_number is not None and intent.category_number != capability.category_number:
            raise AmbiguousStructureIntentError("The requested category conflicts with the selected capability.",
                                                details={"category_number": capability.category_number})

        sem_profile_payload = dict(intent.semantic_profile) if isinstance(intent.semantic_profile, dict) else None
        explicit_reqs = list(intent.explicit_requirements)
        if not sem_profile_payload and (intent.brief or (intent.design_spec and "semantic_profile" in intent.design_spec)):
            spec_sem = (intent.design_spec or {}).get("semantic_profile")
            if isinstance(spec_sem, dict) and spec_sem:
                sem_profile_payload = dict(spec_sem)
            elif intent.brief and capability.code_audit_domain == "building":
                sem_res = build_semantic_design_spec(
                    prompt_notes=intent.brief,
                    overrides={**(intent.design_spec or {}), **dict(intent.dimensions.values)},
                    structure_type=intent.structure_form or capability.code_audit_domain,
                    project_type=project_type,
                    archetype=capability.archetype_alias,
                    master_registry_id=record.canonical_registry_id if record.canonical_registry_id.startswith("STRUC-") else None,
                    capability_id=capability.capability_id,
                )
                sem_profile_payload = sem_res.semantic_profile.model_dump(mode="json")
                if not explicit_reqs:
                    explicit_reqs = list(sem_res.explicit_overrides)

        # When non-explicit natural language or generic building requests bespoke architectural/structural forms,
        # promote to composable building compiler instead of collapsing into a fixed-box residential/office assembly.
        if (
            not explicit
            and sem_profile_payload
            and capability.capability_id in ("residential_house", "residential_apartment", "commercial_office", "municipal_hall")
        ):
            p_sem = SemanticDesignProfile.model_validate(sem_profile_payload)
            has_compositional_form = (
                p_sem.massing_style != "rectangular"
                or p_sem.roof_style != "flat"
                or p_sem.facade_style not in ("mixed", "punched_masonry", "curtain_wall")
                or p_sem.structural_system in ("steel_moment_frame", "composite_steel_rcc", "diagrid_braced", "timber_glulam", "peb_truss")
                or p_sem.include_basement
                or p_sem.include_helipad
                or p_sem.include_solar_canopy
                or p_sem.include_stilts
                or p_sem.include_post_tensioned_slabs
            )
            if has_compositional_form:
                target_cap_id = (
                    "compiler.industrial_truss_shed"
                    if p_sem.structural_system == "peb_truss"
                    else "compiler.building_steel_frame"
                    if p_sem.structural_system in ("steel_moment_frame", "composite_steel_rcc", "diagrid_braced")
                    else "compiler.building_rcc_frame"
                )
                capability = GENERATOR_CAPABILITY_MATRIX[target_cap_id]

        return intent.model_copy(update={
            "capability_id": capability.capability_id, "category_number": capability.category_number,
            "master_registry_id": record.canonical_registry_id if record.canonical_registry_id.startswith("STRUC-") else None,
            "asset_catalog_id": record.canonical_registry_id.removeprefix("ASSET-") if record.canonical_registry_id.startswith("ASSET-") else None,
            "structure_form": capability.structure_form, "subtype": _find(record.canonical_registry_id).label,
            "archetype": capability.archetype_alias, "resolution_confidence": confidence, "candidate_matches": choices,
            "semantic_profile": sem_profile_payload,
            "explicit_requirements": explicit_reqs,
        }), capability

    def prepare(self, project, intent: StructureGenerationIntent, *, db=None) -> PreparedGeneration:
        resolved, capability = self.resolve_intent(intent, project.project_type)
        basis = resolved.design_basis
        basis = basis.model_copy(update={"provenance": {
            **{key: "user_provided" if getattr(basis, key) is not None else "missing"
               for key in ("soil_bearing_kpa", "wind_speed_ms", "seismic_zone", "live_load_kpa")},
            **basis.provenance,
        }})
        resolved = resolved.model_copy(update={"design_basis": basis})
        try:
            site = build_unified_site_context(
                project, requires_alignment=capability.requires_alignment,
                requested_floors=resolved.dimensions.values.get("floors"),
                **(load_generation_site_inputs(db, project.id) if db is not None else {}),
            )
            if resolved.site_snapshot_hash and resolved.site_snapshot_hash != site.site_snapshot_hash:
                raise MissingGeometryOrCrsError("Site inputs changed after the brief was prepared.",
                                                suggested_actions=["Review the current site and prepare the generation again."])
            values = dict(resolved.dimensions.values)
            design_spec = dict(resolved.design_spec or {})
            spec_dims = design_spec.pop("dimensions", {})
            if not isinstance(spec_dims, dict):
                raise InvalidDesignBasisError("The structured design dimensions must be an object.")
            spec_dims = dict(spec_dims)
            massing_style = design_spec.pop("massing_style", None) or spec_dims.pop("massing_style", None)
            for key, value in spec_dims.items():
                if key in values and values[key] != value:
                    raise DimensionOutOfEnvelopeError("The request supplies conflicting values for a dimension.",
                                                      details={"dimension": key})
                values[key] = value
            material_spec = design_spec.pop("materials", {})
            if material_spec and material_spec != basis.materials:
                raise InvalidDesignBasisError("Supply material grades in the validated design basis.")
            if "foundation_type" in design_spec and resolved.foundation_type and design_spec["foundation_type"] != resolved.foundation_type:
                raise InvalidDesignBasisError("The request specifies two different foundation types.")
            validate_design_basis(basis, capability)
            inputs = self._generator_inputs(capability, resolved, site, values, design_spec, massing_style=massing_style)
        except ValidationError as exc:
            raise InvalidDesignBasisError("Invalid generator design specification.", details={
                "violations": exc.errors(include_url=False, include_input=False, include_context=False),
            }) from exc
        metadata = capability.execution_metadata().model_dump(mode="json")
        _design_spec_dict = dict(resolved.design_spec) if isinstance(resolved.design_spec, dict) else {}
        _semantic_dict = dict(resolved.semantic_profile) if isinstance(resolved.semantic_profile, dict) else {}
        if not _semantic_dict and resolved.brief:
            _semantic_dict = build_semantic_design_spec(
                prompt_notes=resolved.brief,
                overrides={**_design_spec_dict, **dict(values)},
                site_constraints=site.site_analysis if isinstance(site.site_analysis, dict) else {},
                structure_type=resolved.structure_form or capability.code_audit_domain,
                project_type=getattr(project, "project_type", None),
                archetype=resolved.archetype or capability.archetype_alias,
                master_registry_id=resolved.master_registry_id or capability.registry_id,
                capability_id=capability.capability_id,
                has_alignment=site.alignment_geographic is not None,
            ).semantic_profile.model_dump(mode="json")
        generation_hash = canonical_hash({
            "site_snapshot_hash": site.site_snapshot_hash,
            "execution": metadata,
            "inputs": inputs,
            "requested_dimensions": values,
            "foundation_type": resolved.foundation_type,
            "design_spec": _design_spec_dict,
            "semantic_profile": _semantic_dict,
            "explicit_requirements": list(resolved.explicit_requirements),
            "basis": basis.model_dump(mode="json"),
            "generation_mode": resolved.generation_mode,
            "fidelity_tier": capability.fidelity_tier,
        })
        resolved = resolved.model_copy(update={"site_snapshot_hash": site.site_snapshot_hash,
            "dimensions": DimensionSpecification(values=values, provenance={
                key: resolved.dimensions.provenance.get(key, "user_provided") for key in values})})
        return PreparedGeneration(resolved, capability, site, inputs, generation_hash)

    @staticmethod
    def _generator_inputs(capability, intent, site, values, design_spec, *, massing_style=None):
        values = dict(values)
        line = site.alignment_local["coordinates"] if capability.requires_alignment else None
        actual_length = polyline_length_xy(line) if line else None
        supplied_length = values.pop("length_m", None) if line else None
        if actual_length is not None:
            if not 1 <= actual_length <= 5000:
                raise DimensionOutOfEnvelopeError("Alignment length exceeds the generation envelope.",
                                                  details={"length_m": actual_length, "min_val": 1, "max_val": 5000})
            if supplied_length is not None and not isclose(actual_length, supplied_length, rel_tol=0.001, abs_tol=0.05):
                raise DimensionOutOfEnvelopeError("Requested length conflicts with the site alignment.",
                                                  details={"requested_length_m": supplied_length, "alignment_length_m": actual_length})
        inputs = capability.validate_dimensions(values)
        if capability.capability_id == "compiler.universal_blueprint":
            from app.domain.universal_blueprint import UniversalStructureBlueprint
            from app.services.design.universal_blueprint_compiler import default_universal_blueprint

            allowed_bp_keys = {
                "blueprint", "max_auto_size_iterations", "include_member_self_weight",
                "include_environmental_loads", "compile_subsystems", "verification_digest",
                "title", "design_intent",
            }
            extra_keys = set(design_spec.keys()) - allowed_bp_keys
            if extra_keys:
                raise InvalidDesignBasisError(
                    "Unknown keys in universal blueprint design_spec.",
                    details={"unexpected_keys": sorted(extra_keys)},
                )
            raw_bp = design_spec.get("blueprint")
            if raw_bp is not None:
                blueprint = UniversalStructureBlueprint.model_validate(raw_bp)
            else:
                blueprint = default_universal_blueprint()
            max_iters = int(design_spec.get("max_auto_size_iterations", 4))
            if not 1 <= max_iters <= 4:
                raise InvalidDesignBasisError("max_auto_size_iterations must be between 1 and 4.")
            return {
                "blueprint": blueprint.model_dump(mode="json"),
                "max_auto_size_iterations": max_iters,
                "include_member_self_weight": bool(design_spec.get("include_member_self_weight", True)),
                "include_environmental_loads": bool(design_spec.get("include_environmental_loads", True)),
                "compile_subsystems": bool(design_spec.get("compile_subsystems", True)),
                **({"verification_digest": str(design_spec["verification_digest"])} if design_spec.get("verification_digest") else {}),
            }

        if capability.geometry_mode == "compiler":
            if actual_length is not None:
                inputs["length_m"] = actual_length
            project_type = ARCHETYPE_TO_PROJECT_TYPE[capability.archetype_alias]
            if "project_type" in design_spec and design_spec["project_type"] != project_type:
                raise InvalidDesignBasisError("The design specification's project type conflicts with its archetype.")
            foundation = intent.foundation_type or design_spec.get("foundation_type")
            if foundation and capability.code_audit_domain == "building" and foundation not in ({"raft", "pile_group", "stepped_footing", "strip_footing"}):
                raise InvalidDesignBasisError("This building capability does not implement the selected foundation geometry.")
            spec_dimensions = {
                **inputs,
                **({"massing_style": massing_style} if massing_style is not None and capability.code_audit_domain == "building" else {}),
            }
            spec_payload = {
                **design_spec, "archetype": capability.archetype_alias,
                "project_type": project_type, "dimensions": spec_dimensions,
                "materials": intent.design_basis.materials,
                **({"foundation_type": intent.foundation_type} if intent.foundation_type else {}),
            }
            for basis_key in ("soil_bearing_kpa", "wind_speed_ms", "seismic_zone", "live_load_kpa"):
                basis_val = getattr(intent.design_basis, basis_key, None)
                if basis_val is not None and basis_key not in spec_payload:
                    spec_payload[basis_key] = basis_val
            if intent.semantic_profile and "semantic_profile" not in spec_payload:
                spec_payload["semantic_profile"] = intent.semantic_profile
            spec = UniversalStructuralSpec.model_validate(spec_payload, strict=True, extra="forbid")
            if capability.archetype_alias == "custom_parametric" and not spec.custom_modules:
                raise InvalidDesignBasisError("Custom generation requires explicit modules.", details={"required": ["custom_modules"]})
            return spec.model_dump(mode="json")

        if design_spec or intent.foundation_type:
            raise InvalidDesignBasisError("This assembly uses its own geometry and foundation contract.",
                                          details={"capability_id": capability.capability_id})
        if line:
            alignment = capability.schema.model_fields["alignment"].get_default(call_default_factory=True)
            payload = {**alignment.model_dump(), "waypoints_xy": [tuple(pair) for pair in line]}
            samples = site.dem_samples
            if capability.supports_dem_profile and len(samples) > 1 and samples[0].get("station_m") == 0:
                base = samples[0]["original_elevation_m"]
                payload["ground_station_offsets_m"] = [
                    (sample["station_m"], sample["original_elevation_m"] - base) for sample in samples
                ]
            config = capability.build_spec(inputs)
            if capability.code_audit_domain == "tunnel":
                if 2 * config.lining_thickness_m >= config.outer_diameter_m:
                    raise DimensionOutOfEnvelopeError("Tunnel lining leaves no interior opening.")
                payload["start_elevation_m"] = -config.overburden_depth_m
            inputs["alignment"] = ParametricAlignmentSpec.model_validate(payload, strict=True)
        spec = capability.build_spec(inputs)
        # Propagate validated design-basis physics parameters to schemas that accept them
        schema_fields = getattr(capability.schema, "model_fields", {}) or {}
        basis_patch: dict = {}
        for basis_key in ("soil_bearing_kpa", "wind_speed_ms", "seismic_zone", "live_load_kpa"):
            basis_val = getattr(intent.design_basis, basis_key, None)
            if basis_val is not None and basis_key in schema_fields and basis_key not in inputs:
                basis_patch[basis_key] = basis_val
        if intent.design_basis.soil_bearing_kpa is not None and "allowable_bearing_kpa" in schema_fields and "allowable_bearing_kpa" not in inputs:
            basis_patch["allowable_bearing_kpa"] = intent.design_basis.soil_bearing_kpa
        if basis_patch:
            spec = capability.build_spec({**inputs, **basis_patch})
        if capability.structure_form in {"gravity_dam", "arch_dam", "embankment_dam"}:
            if spec.water_depth_m >= spec.dam_height_m or spec.crest_width_m >= spec.base_width_m:
                raise DimensionOutOfEnvelopeError("Dam geometry requires water below the crest and a base wider than the crest.")
        if capability.structure_form == "steel_peb_shed" and spec.ridge_height_m <= spec.eave_height_m:
            raise DimensionOutOfEnvelopeError("The ridge must be higher than the eaves.")
        return spec.model_dump(mode="json")

    @staticmethod
    def build_model(project, scenario, prepared: PreparedGeneration):
        capability = prepared.capability
        started = perf_counter()
        try:
            module = import_module(f"app.services.design.{capability.engine}")
            generator = getattr(module, capability.factory)
            if capability.capability_id == "compiler.universal_blueprint":
                from app.domain.universal_blueprint import UniversalStructureBlueprint
                from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint

                bp = UniversalStructureBlueprint.model_validate(prepared.inputs["blueprint"])
                verification = verify_and_optimize_blueprint(
                    bp,
                    max_iterations=int(prepared.inputs.get("max_auto_size_iterations", 4)),
                    include_member_self_weight=bool(prepared.inputs.get("include_member_self_weight", True)),
                    include_environmental_loads=bool(prepared.inputs.get("include_environmental_loads", True)),
                    compile_subsystems=bool(prepared.inputs.get("compile_subsystems", True)),
                )
                compiled = verification.get("compiled") or {}
                raw_components = list(compiled.get("components") or [])
                if not raw_components:
                    raise GeneratorExecutionError(
                        "Universal blueprint verification rejected the structural topology.",
                        details={"issues": list(verification.get("issues") or [])},
                    )
                _fam_hex = {
                    "steel": "#475569",
                    "concrete": "#b6b2a8",
                    "glass": "#8cc8e8",
                    "timber": "#9c7248",
                    "aluminum": "#8c99a6",
                    "composite": "#7b8794",
                    "rebar": "#a85432",
                }
                norm_components = []
                for comp in raw_components:
                    c = dict(comp)
                    c.setdefault("visible", True)
                    c.setdefault("locked", False)
                    if not isinstance(c.get("quantity"), dict):
                        c["quantity"] = {"included": bool(c.get("quantity_included", True))}
                    uni_app = ((c.get("universal") or {}).get("visualization") or {}).get("appearance") or {}
                    fam = str(c.get("material_family") or (c.get("material") or {}).get("family") if isinstance(c.get("material"), dict) else c.get("material_family") or "steel")
                    fallback_hex = str(uni_app.get("color") or _fam_hex.get(fam.lower(), "#64748b"))
                    if not isinstance(c.get("material"), dict):
                        c["material"] = {
                            "name": fam.title(),
                            "family": fam,
                            "color": fallback_hex,
                            "opacity": float(uni_app.get("opacity", 0.42 if fam.lower() == "glass" else 1.0)),
                        }
                    else:
                        mat_copy = dict(c["material"])
                        if not isinstance(mat_copy.get("color"), str) or not mat_copy["color"].strip():
                            mat_copy["color"] = fallback_hex
                        mat_copy.setdefault("name", fam.title())
                        mat_copy.setdefault("family", fam)
                        if "opacity" not in mat_copy and "opacity" in uni_app:
                            mat_copy["opacity"] = float(uni_app["opacity"])
                        c["material"] = mat_copy
                    norm_components.append(c)
                compact_verification = {
                    "passed": bool(verification.get("passed")),
                    "status": verification.get("status"),
                    "summary": verification.get("summary"),
                    "iterations": verification.get("iterations"),
                    "equilibrium_proof": verification.get("equilibrium_proof"),
                    "stability": verification.get("stability"),
                    "member_checks": verification.get("member_checks"),
                    "cable_checks": verification.get("cable_checks"),
                    "foundation_checks": verification.get("foundation_checks"),
                    "rebar_summary": verification.get("rebar_summary"),
                    "soil_bearing_kpa": verification.get("soil_bearing_kpa"),
                    "soil_bearing_source": verification.get("soil_bearing_source"),
                    "disclaimer": verification.get("disclaimer"),
                    "issues": verification.get("issues"),
                }
                document = {
                    "schema_version": 1,
                    "project_id": project.id,
                    "scenario_id": scenario.id,
                    "project_type": project.project_type,
                    "units": "metric",
                    "components": norm_components,
                    "metadata": {
                        "source": "universal_blueprint_compiler",
                        "frame": "local_enu_meters",
                        "title": bp.title,
                        "structural_system": bp.structural_system,
                        "design_code": bp.design_code,
                        "soil_bearing_kpa": bp.soil_bearing_kpa,
                        "soil_bearing_source": bp.soil_bearing_source,
                        "disclaimer": bp.disclaimer,
                        "subsystem_counts": compiled.get("subsystem_counts"),
                        "bounds_m": compiled.get("bounds_m"),
                        "universal_blueprint": verification.get("optimized_blueprint") or bp.model_dump(mode="json"),
                        "universal_blueprint_verification": compact_verification,
                    },
                }
                geometry = document_to_geometry_spec(document)
                output = {
                    "derived": {
                        "assembly_id": compiled.get("assembly_id"),
                        "title": bp.title,
                        "verification_summary": verification.get("summary"),
                    },
                    "geometry_spec": geometry,
                    "universal_blueprint_verification": compact_verification,
                }
            elif capability.geometry_mode == "compiler":
                spec = UniversalStructuralSpec.model_validate(prepared.inputs)
                if prepared.intent.semantic_profile and not prepared.inputs.get("semantic_profile"):
                    spec = spec.model_copy(update={"semantic_profile": SemanticDesignProfile.model_validate(prepared.intent.semantic_profile)})
                local = prepared.site.alignment_local if capability.requires_alignment else None
                alignment = None
                if local:
                    frame = prepared.site.coordinate_frame
                    alignment = AlignmentContext("alignment", spec.dimensions.length_m, list(map(tuple, local["coordinates"])),
                                                 frame.origin_longitude, frame.origin_latitude,
                                                 prepared.site.alignment_geographic["coordinates"])
                elevation_profile = None
                if alignment and capability.supports_dem_profile and len(prepared.site.dem_samples) > 1:
                    from app.services.design.elevation_profile import build_profile_from_samples

                    samples = prepared.site.dem_samples
                    if samples[0].get("station_m") == 0:
                        elevation_profile = build_profile_from_samples(
                            length_m=alignment.length_m, distances_m=[sample["station_m"] for sample in samples],
                            elevations_m=[sample["original_elevation_m"] for sample in samples],
                            provider="project_dem", assumed=True,
                        )
                output = generator(spec, alignment_ctx=alignment, elevation_profile=elevation_profile)
                geometry = output["geometry_spec"]
                document = geometry_spec_to_document(project, scenario, geometry)
                document.setdefault("metadata", {})["semantic_profile"] = spec.semantic_profile.model_dump(mode="json")
                document["metadata"]["requirements_report"] = {
                    "explicit_overrides": list(spec.semantic_profile.explicit_overrides),
                    "conflicting_requirements": list(spec.semantic_profile.conflicting_requirements),
                    "unsupported_requirements": list(spec.semantic_profile.unsupported_requirements),
                }
            else:
                # Compositional override for generic building assembly requests that specify bespoke forms/roofs/MEPF
                sem_dict = prepared.intent.semantic_profile if isinstance(prepared.intent.semantic_profile, dict) else {}
                use_compositional = False
                if capability.code_audit_domain == "building" and capability.capability_id in ("residential_house", "residential_apartment", "commercial_office", "municipal_hall") and sem_dict:
                    p_sem = SemanticDesignProfile.model_validate(sem_dict)
                    use_compositional = (
                        p_sem.massing_style != "rectangular"
                        or p_sem.roof_style != "flat"
                        or p_sem.facade_style not in ("mixed",)
                        or p_sem.structural_system != "rcc_moment_frame"
                        or p_sem.include_helipad
                        or p_sem.include_basement
                        or p_sem.include_solar_canopy
                        or p_sem.include_stilts
                        or p_sem.include_post_tensioned_slabs
                    )
                if use_compositional:
                    from app.services.design.universal_compiler import compile_universal_design

                    p_sem = SemanticDesignProfile.model_validate(sem_dict)
                    comp_arch = (
                        "industrial_truss_shed"
                        if p_sem.structural_system == "peb_truss"
                        else "building_steel_frame"
                        if p_sem.structural_system in ("steel_moment_frame", "composite_steel_rcc", "diagrid_braced")
                        else "building_rcc_frame"
                    )
                    dims_in = prepared.inputs
                    comp_spec = UniversalStructuralSpec.model_validate({
                        "archetype": comp_arch,
                        "project_type": getattr(project, "project_type", "building") or "building",
                        "foundation_type": prepared.intent.foundation_type or p_sem.foundation_preference or ("pile_group" if int(dims_in.get("floors") or 3) >= 6 else "stepped_footing"),
                        "dimensions": {
                            "width_m": float(dims_in.get("width_m") or 24.0),
                            "depth_m": float(dims_in.get("depth_m") or 18.0),
                            "length_m": float(max(dims_in.get("width_m") or 24.0, dims_in.get("depth_m") or 18.0)),
                            "floors": int(dims_in.get("floors") or 3),
                            "floor_height_m": float(dims_in.get("floor_height_m") or 3.6),
                            "massing_style": p_sem.massing_style,
                        },
                        "semantic_profile": p_sem.model_dump(mode="json"),
                    })
                    output = compile_universal_design(comp_spec)
                    geometry = output["geometry_spec"]
                    document = geometry_spec_to_document(project, scenario, geometry)
                    document.setdefault("metadata", {})["semantic_profile"] = p_sem.model_dump(mode="json")
                    document["metadata"]["requirements_report"] = {
                        "explicit_overrides": list(p_sem.explicit_overrides),
                        "conflicting_requirements": list(p_sem.conflicting_requirements),
                        "unsupported_requirements": list(p_sem.unsupported_requirements),
                    }
                else:
                    spec = capability.schema.model_validate(prepared.inputs)
                    result = generator(spec)
                    document = {
                        "schema_version": 1, "project_id": project.id, "scenario_id": scenario.id,
                        "project_type": project.project_type, "units": "metric", "components": result["components"],
                        "metadata": {"source": "ai_generate", "frame": "local_enu_meters"},
                    }
                    if sem_dict:
                        document["metadata"]["semantic_profile"] = sem_dict
                    geometry = document_to_geometry_spec(document)
                    output = {"derived": {"assembly_id": result.get("assembly_id")}, "geometry_spec": geometry}
            frame = prepared.site.coordinate_frame
            # Editable model schema uses zero as a local drawing origin. Absolute height lives in placement provenance.
            document["origin"] = {"lng": frame.origin_longitude if frame.origin_longitude is not None else 0.0,
                                  "lat": frame.origin_latitude if frame.origin_latitude is not None else 0.0,
                                  "elevation_m": 0.0, "heading_deg": 0.0}
            document["generator_parameters"] = {"canonical_intent": prepared.intent.model_dump(mode="json"),
                                                 "generation_request_hash": prepared.generation_request_hash}
            document["metadata"].update({"coordinate_frame": frame.model_dump(mode="json"),
                                          "site_snapshot_hash": prepared.site.site_snapshot_hash,
                                          "generation_request_hash": prepared.generation_request_hash,
                                          "arch_site_analysis": prepared.site.site_analysis if capability.supports_arch_site_physics else None,
                                          "site_provenance": prepared.site.provenance})
            document["system"] = capability.code_audit_domain
            if capability.code_audit_domain in {"bridge", "road", "railway", "tunnel", "aviation", "marine", "pipeline", "water", "dams_hydraulic", "hydraulic"}:
                document["metadata"]["ifc_schema"] = "IFC4X3"
            errors = validate_document(document, project_id=project.id, scenario_id=scenario.id, project_type=project.project_type)
            if not document["components"] or errors:
                raise GeneratorExecutionError("Generator produced an invalid editable model.", details={"violations": errors})
            bim_qa = enforce_pre_save_bim_qa(
                document,
                strict_catalog_identity=True,
                check_connectivity=True,
                check_clashes=True,
                check_rebar=True,
            )
            solved_phys = (
                output.get("solved_physics")
                or (output.get("derived") or {}).get("solved_physics")
                or (result.get("solved_physics") if capability.geometry_mode != "compiler" and capability.capability_id != "compiler.universal_blueprint" and isinstance(locals().get("result"), dict) else None)
            )
            if solved_phys is None and capability.capability_id == "compiler.universal_blueprint":
                solved_phys = {
                    "system": bp.structural_system,
                    "solver": "12-DOF Direct Stiffness FEA + Auto-Sizing",
                    "soil_bearing_kpa": bp.soil_bearing_kpa,
                    "summary": compact_verification.get("summary"),
                }
            if solved_phys is not None:
                output["solved_physics"] = solved_phys
                output.setdefault("derived", {})["solved_physics"] = solved_phys
                document.setdefault("metadata", {})["solved_physics"] = solved_phys
            output["engineering_evaluation"] = evaluate_unified_engineering(document, geometry, prepared.intent.design_basis, capability)
            if solved_phys is not None:
                output["engineering_evaluation"]["solved_physics"] = solved_phys
            output["engineering_evaluation"]["bim_qa_gate"] = bim_qa
            if "universal_blueprint_verification" in output:
                output["engineering_evaluation"]["universal_blueprint_verification"] = output["universal_blueprint_verification"]
            document["metadata"]["engineering_evaluation"] = output["engineering_evaluation"]
            document["metadata"]["bim_qa_gate"] = {k: bim_qa[k] for k in ("passed", "counts", "clash_readiness_score", "rebar_release_status", "summary") if k in bim_qa}
            return document, output
        except UnifiedRoutingError:
            raise
        except Exception as exc:
            logger.exception("Unified generator failed: %s", capability.capability_id)
            raise GeneratorExecutionError("The selected generator failed during model construction.",
                                          details={"capability_id": capability.capability_id}) from exc
        finally:
            logger.info("unified_generation project=%s scenario=%s capability=%s hash=%s build_seconds=%.3f",
                        project.id, scenario.id, capability.capability_id, prepared.generation_request_hash, perf_counter() - started)

    def dispatch(self, db, project, owner_id, intent: StructureGenerationIntent, request=None, *, scenario_name=None):
        prepared = self.prepare(project, intent, db=db)
        if intent.execution_mode == "brief_only":
            return {"status": "brief_ready", **prepared.as_dict()}

        from app.services.design.finalization_pipeline import (
            enqueue_unified_generation, finalize_generated_structure, reserve_generation,
        )

        row = reserve_generation(db, project, owner_id, prepared, scenario_name=scenario_name, request=request)
        if intent.execution_mode == "async_job":
            return enqueue_unified_generation(row)
        return finalize_generated_structure(db, project, row)


def intent_from_legacy_parameters(
    project_type: str | None,
    parameters: dict | None = None,
    *,
    generation_mode: str = "balanced",
    execution_mode: str = "async_job",
    brief: str = "",
) -> StructureGenerationIntent:
    """Translate legacy parameter payloads into a validated StructureGenerationIntent."""
    params = dict(parameters or {})
    if isinstance(params.get("intent"), dict):
        return StructureGenerationIntent.model_validate({**params["intent"], "generation_mode": generation_mode, "execution_mode": execution_mode})

    raw_basis = dict(params.get("design_basis") or {}) if isinstance(params.get("design_basis"), dict) else {}
    for key in ("jurisdiction", "soil_bearing_kpa", "wind_speed_ms", "seismic_zone", "live_load_kpa"):
        if params.get(key) is not None and key not in raw_basis:
            raw_basis[key] = params[key]
    materials = dict(raw_basis.get("materials") or {})
    for key in ("concrete_grade", "rebar_grade", "structural_steel_grade"):
        if params.get(key) is not None and key not in materials:
            materials[key] = params[key]
    if materials:
        raw_basis["materials"] = materials
    design_basis = ValidatedDesignBasis.model_validate(raw_basis) if raw_basis else ValidatedDesignBasis()

    master_id = params.get("master_registry_id") or params.get("registry_id")
    asset_id = params.get("asset_catalog_id")
    cap_id = params.get("capability_id")
    arch = params.get("archetype")
    form = params.get("structure_form")
    raw_spec = dict(params["design_spec"]) if isinstance(params.get("design_spec"), dict) else None
    if arch is None and raw_spec and raw_spec.get("archetype"):
        arch = raw_spec["archetype"]
    if not any((master_id, asset_id, cap_id, arch, form)):
        broad_type = params.get("structure_type") or project_type or ""
        if broad_type and asset_supports_generation(broad_type):
            asset_id = broad_type
    prompt_text = str(brief or params.get("brief") or params.get("assistant_prompt") or params.get("prompt_notes") or "").strip()
    foundation = params.get("foundation_type") or (raw_spec.get("foundation_type") if raw_spec else None)

    provisional = StructureGenerationIntent(
        master_registry_id=master_id,
        asset_catalog_id=asset_id,
        capability_id=cap_id,
        archetype=arch,
        structure_form=form,
        brief=prompt_text,
        design_basis=design_basis,
        foundation_type=foundation,
        generation_mode=generation_mode if generation_mode in ("fast_preview", "balanced", "high_detail") else "balanced",
        execution_mode=execution_mode,
        idempotency_key=params.get("idempotency_key"),
    )
    resolved_base, capability = UnifiedStructureRouter().resolve_intent(provisional, project_type)
    bounds = capability.dimension_bounds
    aliases = dict(capability.aliases)

    dim_values: dict[str, int | float] = {}
    dim_prov: dict[str, str] = {}
    explicit_dims = params.get("dimensions") if isinstance(params.get("dimensions"), dict) else {}
    for k, v in explicit_dims.items():
        if type(v) in (int, float):
            bound = bounds.get(aliases.get(k, k))
            dim_values[k] = int(v) if (bound and bound.integral and isinstance(v, float) and v.is_integer()) else v
            dim_prov[k] = "user_provided"
        else:
            dim_values[k] = v  # Preserve invalid values so strict validation reports them.

    spec_dims = dict(raw_spec.get("dimensions") or {}) if raw_spec and isinstance(raw_spec.get("dimensions"), dict) else {}
    legacy_candidates = {
        **spec_dims,
        **{
            k: params[k]
            for k in (
                "deck_width_m", "width_m", "depth_m", "length_m", "clearance_m",
                "pier_spacing_m", "span_length_m", "span_count", "girder_count",
                "floors", "floor_height_m", "bay_spacing_m", "bay_spacing_x_m",
                "bay_spacing_y_m", "height_m", "foundation_depth_m",
                "pile_diameter_m", "piles_per_cap", "site_bearing_deg",
                "span_m", "main_span_m",
            )
            if params.get(k) is not None
        },
    }
    for k, v in legacy_candidates.items():
        if type(v) not in (int, float):
            continue
        target_keys: list[str] = []
        if k in bounds or k in aliases:
            target_keys = [k]
        elif k == "deck_width_m" and "width_m" in bounds and "width_m" not in explicit_dims and "width_m" not in dim_values:
            target_keys = ["width_m"]
        elif k == "pier_spacing_m" and "span_length_m" in bounds and "span_length_m" not in explicit_dims and "span_length_m" not in dim_values:
            target_keys = ["span_length_m"]
        elif k == "bay_spacing_m":
            target_keys = [bk for bk in ("bay_spacing_x_m", "bay_spacing_y_m") if bk in bounds and bk not in explicit_dims and bk not in dim_values]
        for tk in target_keys:
            if tk in dim_values:
                continue
            bound = bounds.get(aliases.get(tk, tk))
            dim_values[tk] = int(v) if (bound and bound.integral and isinstance(v, float) and v.is_integer()) else v
            dim_prov[tk] = "user_provided" if k in params and params.get(k) is not None else "provisional"

    clean_spec = None
    sem_dict = None
    if isinstance(params.get("semantic_profile"), dict):
        sem_dict = dict(params["semantic_profile"])
    elif raw_spec and isinstance(raw_spec.get("semantic_profile"), dict):
        sem_dict = dict(raw_spec["semantic_profile"])
    elif capability.code_audit_domain == "building":
        sem_ovr = {
            k: params[k]
            for k in (
                "massing_style", "roof_style", "facade_style", "structural_system",
                "include_mepf", "include_basement", "include_balconies", "include_helipad",
                "include_solar_canopy", "include_crane_runway", "include_stilts",
                "width_m", "depth_m", "floors", "floor_height_m", "foundation_type",
            )
            if params.get(k) is not None
        }
        if prompt_text or sem_ovr:
            sem_res = build_semantic_design_spec(
                prompt_notes=prompt_text,
                overrides={**(spec_dims or {}), **sem_ovr},
                structure_type=asset_id or form or capability.code_audit_domain,
                project_type=project_type,
                archetype=capability.archetype_alias,
                master_registry_id=master_id,
                capability_id=capability.capability_id,
            )
            sem_dict = sem_res.semantic_profile.model_dump(mode="json")

    if capability.capability_id == "compiler.universal_blueprint":
        allowed_bp_keys = {
            "blueprint", "max_auto_size_iterations", "include_member_self_weight",
            "include_environmental_loads", "compile_subsystems", "verification_digest",
            "title", "design_intent",
        }
        clean_spec = {k: raw_spec[k] for k in allowed_bp_keys if raw_spec and k in raw_spec and raw_spec[k] is not None}
        if params.get("blueprint") is not None:
            clean_spec["blueprint"] = params["blueprint"]
        if not clean_spec:
            clean_spec = None
    elif capability.geometry_mode == "compiler":
        allowed_spec_keys = {"superstructure_system", "roof_or_deck_type", "layers", "site_constraints", "custom_modules", "title", "design_intent", "semantic_profile"}
        clean_spec = {k: raw_spec[k] for k in allowed_spec_keys if raw_spec and k in raw_spec and raw_spec[k] is not None}
        for k in ("superstructure_system", "roof_or_deck_type", "custom_modules"):
            if params.get(k) is not None:
                clean_spec[k] = params[k]
        if sem_dict and "semantic_profile" not in clean_spec:
            clean_spec["semantic_profile"] = sem_dict
        if params.get("include_rebar_detail") is not None or params.get("include_lighting") is not None:
            layers = dict(clean_spec.get("layers") or {})
            if params.get("include_rebar_detail") is not None:
                layers["include_rebar_detail"] = bool(params["include_rebar_detail"])
            if params.get("include_lighting") is not None:
                layers["include_lighting"] = bool(params["include_lighting"])
            clean_spec["layers"] = layers
        if params.get("massing_style") is not None:
            clean_spec["massing_style"] = params["massing_style"]
        elif spec_dims.get("massing_style") is not None:
            clean_spec["massing_style"] = spec_dims["massing_style"]
        if not clean_spec:
            clean_spec = None

    return resolved_base.model_copy(update={
        "dimensions": DimensionSpecification(values=dim_values, provenance=dim_prov),
        "design_spec": clean_spec,
        "semantic_profile": sem_dict,
        "explicit_requirements": list((sem_dict or {}).get("explicit_overrides") or []),
        "foundation_type": foundation or resolved_base.foundation_type,
    })


def restore_prepared(payload: dict) -> PreparedGeneration:
    from app.domain.structure_intent import UnifiedCoordinateFrame

    intent = StructureGenerationIntent.model_validate(payload["intent"])
    site = dict(payload["site"])
    site["coordinate_frame"] = UnifiedCoordinateFrame.model_validate(site["coordinate_frame"])
    capability = GENERATOR_CAPABILITY_MATRIX[intent.capability_id]
    if capability.execution_metadata().model_dump(mode="json") != payload["execution"]:
        raise GeneratorExecutionError("The queued generator version is unavailable.", details={"capability_id": capability.capability_id})
    return PreparedGeneration(intent, capability, UnifiedSiteContext(**site), payload["inputs"], payload["generation_request_hash"])
