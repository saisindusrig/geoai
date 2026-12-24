"""Default-deny positive capability admission & structural-contract guard.

Ensures every structure generation, orchestration, simulation, or multi-zone
composition request resolves positively to an allowlisted capability in
`GENERATOR_CAPABILITY_MATRIX` with `disposition == "generation"`, while failing
closed on:
  - Non-generatable entries (`composition_only`, `site_reference_only`)
  - Any remaining `requires_verified_generator` entries in `GATED_23_IDS`
  - Unverified natural-language bypass payloads routed via `compiler.universal_blueprint`
    or `compiler.custom_parametric`, or invalid blueprint topologies
  - Unrecognized or ambiguous natural-language prompts in any language lacking a
    verified positive binding
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.core.generator_capabilities import (
    GATED_23_IDS,
    GENERATOR_CAPABILITY_MATRIX,
    PROMOTED_23_IDS,
    REGISTRY_GENERATION_CONTRACTS,
    GeneratorCapability,
    RegistryGenerationContract,
)
from app.domain.routing_errors import (
    AmbiguousStructureIntentError,
    UnsupportedStructureTypeError,
)


class CapabilityAdmissionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    admitted: bool
    capability_id: str | None = None
    registry_id: str | None = None
    canonical_registry_id: str | None = None
    test_ref: str | None = None
    disposition: str | None = None
    admission_mode: Literal[
        "explicit_id",
        "allowlisted_intent",
        "blueprint_verified",
        "matrix_explicit",
        "bespoke_first_principles",
    ]
    matched_gated_id: str | None = None
    reason: str | None = None


# All 23 specialist facilities (PROMOTED_23_IDS) are now backed by deterministic,
# governance-verified builders in `verified_facility_builders` and admitted via positive
# contract disposition (`disposition == "generation"`). Keep `_GATED_FACILITY_PATTERNS`
# empty while retaining `match_gated_facility_concept` and default-deny positive admission
# for unknown/ambiguous briefs, `composition_only` / `site_reference_only` entries, and
# invalid `compiler.universal_blueprint` / `compiler.custom_parametric` bypass attempts.
_GATED_FACILITY_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = ()

_COMPILED_GATED_PATTERNS: tuple[tuple[str, tuple[tuple[str, re.Pattern[str]], ...]], ...] = tuple(
    (
        gated_id,
        tuple(
            (
                term,
                re.compile(
                    r"(?<!\w)"
                    + re.sub(r"\\[\s_-]+", r"[\\s_/-]+", re.escape(unicodedata.normalize("NFKC", term).casefold()))
                    + r"(?!\w)",
                    re.UNICODE,
                ),
            )
            for term in terms
        ),
    )
    for gated_id, terms in _GATED_FACILITY_PATTERNS
)


def _normalize_text(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", norm).strip()


def match_gated_facility_concept(*texts: str | None) -> tuple[str, str] | None:
    """Return `(gated_registry_id, matched_term)` if any text describes a gated facility."""
    combined = _normalize_text(" ".join(t for t in texts if isinstance(t, str) and t.strip()))
    if not combined:
        return None
    for gated_id, patterns in _COMPILED_GATED_PATTERNS:
        for term, pat in patterns:
            if pat.search(combined):
                return gated_id, term
    return None


def _collect_strings(obj: Any, *, max_items: int = 200) -> list[str]:
    out: list[str] = []
    stack: list[Any] = [obj]
    while stack and len(out) < max_items:
        cur = stack.pop()
        if isinstance(cur, str):
            s = cur.strip()
            if s:
                out.append(s)
        elif isinstance(cur, dict):
            for k in (
                "title",
                "design_intent",
                "occupancy",
                "concept_summary",
                "structural_system",
                "project_title",
                "program_type",
                "label",
                "name",
                "role",
                "group",
                "notes",
                "description",
                "disclaimer",
                "metadata",
                "custom_modules",
                "members",
                "surfaces",
                "parametric_assemblies",
                "nodes",
            ):
                if k in cur:
                    stack.append(cur[k])
            for k, v in cur.items():
                if isinstance(v, str) and k not in {
                    "id",
                    "node_i",
                    "node_j",
                    "catalog_id",
                    "variant_id",
                    "design_code",
                    "rebar_code_profile_id",
                    "soil_bearing_source",
                }:
                    s = v.strip()
                    if s and s not in out:
                        out.append(s)
        elif isinstance(cur, (list, tuple)):
            stack.extend(reversed(cur[:64]))
    return out


def _extract_blueprint_dict(
    blueprint: Any,
    design_spec: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if blueprint is not None:
        if hasattr(blueprint, "model_dump"):
            return blueprint.model_dump(mode="python")
        if isinstance(blueprint, dict):
            return blueprint
    if isinstance(design_spec, dict) and isinstance(design_spec.get("blueprint"), dict):
        return design_spec["blueprint"]
    return None


def _has_valid_blueprint_topology(bp_dict: dict[str, Any]) -> bool:
    assemblies = bp_dict.get("parametric_assemblies")
    nodes = bp_dict.get("nodes")
    members = bp_dict.get("members")
    has_assemblies = isinstance(assemblies, list) and len(assemblies) >= 1
    has_graph = isinstance(nodes, list) and len(nodes) >= 2 and isinstance(members, list) and len(members) >= 1
    return bool(has_assemblies or has_graph)


def admit_capability(
    *,
    master_registry_id: str | None = None,
    asset_catalog_id: str | None = None,
    capability_id: str | None = None,
    archetype: str | None = None,
    structure_form: str | None = None,
    brief: str = "",
    design_spec: dict[str, Any] | None = None,
    semantic_profile: dict[str, Any] | None = None,
    explicit_requirements: list[str] | None = None,
    blueprint: Any = None,
    bespoke_plan: Any = None,
    allow_bespoke_discovery: bool = False,
    resolved_contract: RegistryGenerationContract | None = None,
    resolved_capability: GeneratorCapability | None = None,
    context: str = "unified_router",
) -> CapabilityAdmissionDecision:
    """Enforce default-deny positive capability admission across all generation entrypoints."""
    # 1. Explicit registry/contract disposition check (always fails closed on 23 gated + non-gen)
    if master_registry_id:
        if master_registry_id in GATED_23_IDS:
            contract = REGISTRY_GENERATION_CONTRACTS[master_registry_id]
            raise UnsupportedStructureTypeError(
                contract.reason or "Structure requires a verified specialized generator.",
                details={
                    "registry_id": contract.registry_id,
                    "canonical_registry_id": contract.canonical_registry_id,
                    "label": contract.label,
                    "disposition": contract.disposition,
                    "test_ref": contract.test_ref,
                    "matched_gated_id": master_registry_id,
                    "context": context,
                },
            )
        contract = REGISTRY_GENERATION_CONTRACTS.get(master_registry_id)
        if contract is None:
            raise UnsupportedStructureTypeError(
                "Unknown structure registry ID.",
                details={"registry_id": master_registry_id, "context": context},
            )
        if contract.disposition != "generation":
            raise UnsupportedStructureTypeError(
                contract.reason or "No compatible standalone generator is available.",
                details={
                    "registry_id": contract.registry_id,
                    "canonical_registry_id": contract.canonical_registry_id,
                    "label": contract.label,
                    "disposition": contract.disposition,
                    "test_ref": contract.test_ref,
                    "context": context,
                },
            )

    if resolved_contract is not None and resolved_contract.disposition != "generation":
        raise UnsupportedStructureTypeError(
            resolved_contract.reason or "No compatible standalone generator is available.",
            details={
                "registry_id": resolved_contract.registry_id,
                "canonical_registry_id": resolved_contract.canonical_registry_id,
                "label": resolved_contract.label,
                "disposition": resolved_contract.disposition,
                "test_ref": resolved_contract.test_ref,
                "matched_gated_id": (
                    resolved_contract.canonical_registry_id
                    if resolved_contract.canonical_registry_id in GATED_23_IDS
                    else None
                ),
                "context": context,
            },
        )

    # 2. Extract blueprint / bespoke_plan & scan all descriptive text for regulated-facility bypasses
    plan_dict: dict[str, Any] | None = None
    if bespoke_plan is not None:
        plan_dict = bespoke_plan.model_dump(mode="python") if hasattr(bespoke_plan, "model_dump") else (dict(bespoke_plan) if isinstance(bespoke_plan, dict) else None)
    elif isinstance(design_spec, dict) and isinstance(design_spec.get("bespoke_plan"), dict):
        plan_dict = design_spec["bespoke_plan"]

    bp_dict = _extract_blueprint_dict(blueprint, design_spec)
    if bp_dict is None and isinstance(plan_dict, dict) and isinstance(plan_dict.get("blueprint"), dict):
        bp_dict = plan_dict["blueprint"]

    scan_texts: list[str] = []
    if isinstance(brief, str) and brief.strip():
        scan_texts.append(brief)
    if explicit_requirements:
        scan_texts.extend(str(r) for r in explicit_requirements if isinstance(r, str))
    if isinstance(semantic_profile, dict):
        scan_texts.extend(_collect_strings(semantic_profile))
    if isinstance(design_spec, dict):
        for k in ("title", "design_intent", "occupancy", "project_title", "structural_system", "concept_summary", "custom_modules"):
            if k in design_spec:
                scan_texts.extend(_collect_strings(design_spec[k]))
    if plan_dict is not None:
        scan_texts.extend(_collect_strings(plan_dict))
    if bp_dict is not None:
        scan_texts.extend(_collect_strings(bp_dict))

    gated_hit = match_gated_facility_concept(*scan_texts)
    if gated_hit is not None:
        matched_id, matched_term = gated_hit
        gated_contract = REGISTRY_GENERATION_CONTRACTS[matched_id]
        raise UnsupportedStructureTypeError(
            f"Facility '{gated_contract.label}' ({matched_id}) requires a verified specialized generator.",
            details={
                "matched_gated_id": matched_id,
                "matched_term": matched_term,
                "label": gated_contract.label,
                "disposition": gated_contract.disposition,
                "test_ref": gated_contract.test_ref,
                "capability_id": capability_id,
                "context": context,
                "bypass_blocked": True,
            },
            suggested_actions=[
                "Select an allowlisted civil/structural capability or wait for verified generator support."
            ],
        )

    # 3. Validate explicit capability_id / asset_catalog_id / archetype / structure_form
    eff_cap = resolved_capability
    if eff_cap is None and capability_id:
        eff_cap = GENERATOR_CAPABILITY_MATRIX.get(capability_id)
        if eff_cap is None:
            raise UnsupportedStructureTypeError(
                "Unknown generator capability.",
                details={"capability_id": capability_id, "context": context},
            )

    if eff_cap is not None and eff_cap.capability_id not in GENERATOR_CAPABILITY_MATRIX:
        raise UnsupportedStructureTypeError(
            "Capability is not in the verified generator allowlist.",
            details={"capability_id": eff_cap.capability_id, "context": context},
        )

    eff_contract = resolved_contract
    if eff_contract is None and master_registry_id:
        eff_contract = REGISTRY_GENERATION_CONTRACTS.get(master_registry_id)
    if eff_contract is None and asset_catalog_id:
        asset_key = f"ASSET-{asset_catalog_id.removeprefix('ASSET-')}"
        eff_contract = REGISTRY_GENERATION_CONTRACTS.get(asset_key)
        if eff_contract is None:
            raise UnsupportedStructureTypeError(
                "Unknown asset catalog entry.",
                details={"asset_catalog_id": asset_catalog_id, "context": context},
            )
    if eff_contract is None and archetype:
        arch_key = f"ARCH-{archetype}"
        eff_contract = REGISTRY_GENERATION_CONTRACTS.get(arch_key)
    if eff_contract is None and eff_cap is not None:
        eff_contract = REGISTRY_GENERATION_CONTRACTS.get(eff_cap.registry_id)

    if eff_contract is not None and eff_contract.disposition != "generation":
        raise UnsupportedStructureTypeError(
            eff_contract.reason or "No compatible standalone generator is available.",
            details={
                "registry_id": eff_contract.registry_id,
                "canonical_registry_id": eff_contract.canonical_registry_id,
                "label": eff_contract.label,
                "disposition": eff_contract.disposition,
                "test_ref": eff_contract.test_ref,
                "context": context,
            },
        )

    brief_clean = (brief or "").strip()
    has_non_empty_brief = bool(brief_clean)

    # 4. Positive-admitted First-Principles Bespoke Plan
    if plan_dict is not None:
        from app.domain.universal_blueprint import BespokeAssemblyPlan
        from app.services.assistant.bespoke_project_planner import has_disallowed_or_ungrounded_tokens

        try:
            validated_plan = BespokeAssemblyPlan.model_validate(plan_dict)
        except Exception as exc:
            raise UnsupportedStructureTypeError(
                f"Invalid bespoke assembly plan: {exc}",
                details={"capability_id": capability_id or "compiler.universal_blueprint", "context": context},
            ) from exc
        bad_tok = has_disallowed_or_ungrounded_tokens(" ".join(scan_texts) or validated_plan.title)
        if bad_tok is not None:
            raise UnsupportedStructureTypeError(
                f"Unsupported or ungrounded concept '{bad_tok}' rejected by bespoke admission guard.",
                details={"rejected_token": bad_tok, "context": context},
            )
        if bp_dict is None or not _has_valid_blueprint_topology(bp_dict):
            raise UnsupportedStructureTypeError(
                "Bespoke assembly plan requires valid connected blueprint topology.",
                details={"capability_id": capability_id or "compiler.universal_blueprint", "context": context},
            )
        bp_contract = eff_contract or REGISTRY_GENERATION_CONTRACTS.get("ARCH-custom_parametric")
        return CapabilityAdmissionDecision(
            admitted=True,
            capability_id=(eff_cap.capability_id if eff_cap else None) or capability_id or "compiler.universal_blueprint",
            registry_id=bp_contract.registry_id if bp_contract else None,
            canonical_registry_id=bp_contract.canonical_registry_id if bp_contract else None,
            test_ref=bp_contract.test_ref if bp_contract else None,
            disposition=bp_contract.disposition if bp_contract else "generation",
            admission_mode="bespoke_first_principles",
            reason=None,
        )

    # 4b. Blueprint-backed admission (`compiler.universal_blueprint` or `simulate_universal_blueprint`)
    if bp_dict is not None:
        if not _has_valid_blueprint_topology(bp_dict):
            raise UnsupportedStructureTypeError(
                "Universal blueprint requires valid structural nodes/members or parametric assemblies.",
                details={"capability_id": capability_id or "compiler.universal_blueprint", "context": context},
            )
        target_cap_id = (eff_cap.capability_id if eff_cap else None) or capability_id or "compiler.universal_blueprint"
        bp_contract = eff_contract or REGISTRY_GENERATION_CONTRACTS.get("ARCH-custom_parametric")
        return CapabilityAdmissionDecision(
            admitted=True,
            capability_id=target_cap_id,
            registry_id=bp_contract.registry_id if bp_contract else None,
            canonical_registry_id=bp_contract.canonical_registry_id if bp_contract else None,
            test_ref=bp_contract.test_ref if bp_contract else None,
            disposition=bp_contract.disposition if bp_contract else "generation",
            admission_mode="blueprint_verified",
            reason=None,
        )

    # 5. Prevent generic compiler bypass (`compiler.universal_blueprint` / `compiler.custom_parametric`)
    #    when non-empty natural-language brief/intent is supplied without a validated blueprint or custom_modules.
    eff_cap_id = (eff_cap.capability_id if eff_cap else None) or capability_id
    if eff_cap_id in ("compiler.universal_blueprint", "compiler.custom_parametric"):
        has_custom_modules = isinstance(design_spec, dict) and bool(design_spec.get("custom_modules"))
        has_extra_intent = isinstance(design_spec, dict) and any(
            isinstance(design_spec.get(k), str) and design_spec.get(k).strip()
            for k in ("title", "design_intent", "occupancy")
        )
        if has_non_empty_brief or has_extra_intent:
            if not (eff_cap_id == "compiler.custom_parametric" and has_custom_modules and not has_non_empty_brief):
                raise UnsupportedStructureTypeError(
                    "Generic universal/custom compilers cannot accept unverified natural-language briefs without a validated structural blueprint.",
                    details={"capability_id": eff_cap_id, "context": context},
                )

    # 6. Matrix-compatible explicit ID exception & allowlisted resolution
    has_explicit_selector = bool(
        master_registry_id or asset_catalog_id or capability_id or archetype or structure_form
    )
    if has_explicit_selector and eff_contract is not None and eff_contract.disposition == "generation":
        mode: Literal["explicit_id", "allowlisted_intent", "blueprint_verified", "matrix_explicit"] = (
            "matrix_explicit" if not has_non_empty_brief else "explicit_id"
        )
        return CapabilityAdmissionDecision(
            admitted=True,
            capability_id=eff_cap_id or (eff_contract.capability_ids[0] if eff_contract.capability_ids else None),
            registry_id=eff_contract.registry_id,
            canonical_registry_id=eff_contract.canonical_registry_id,
            test_ref=eff_contract.test_ref,
            disposition=eff_contract.disposition,
            admission_mode=mode,
            reason=None,
        )

    if eff_cap is not None and eff_contract is not None and eff_contract.disposition == "generation":
        return CapabilityAdmissionDecision(
            admitted=True,
            capability_id=eff_cap.capability_id,
            registry_id=eff_contract.registry_id,
            canonical_registry_id=eff_contract.canonical_registry_id,
            test_ref=eff_contract.test_ref,
            disposition=eff_contract.disposition,
            admission_mode="allowlisted_intent",
            reason=None,
        )

    # 6b. Positive-admitted bespoke discovery (only when explicitly enabled and not a raw compiler bypass)
    if (
        allow_bespoke_discovery
        and has_non_empty_brief
        and eff_cap_id not in ("compiler.universal_blueprint", "compiler.custom_parametric")
    ):
        from app.services.assistant.bespoke_project_planner import plan_bespoke_project

        plan = plan_bespoke_project(
            brief_clean,
            overrides=design_spec if isinstance(design_spec, dict) else None,
        )
        bp_contract = REGISTRY_GENERATION_CONTRACTS.get("ARCH-custom_parametric")
        return CapabilityAdmissionDecision(
            admitted=True,
            capability_id="compiler.universal_blueprint",
            registry_id=bp_contract.registry_id if bp_contract else None,
            canonical_registry_id=bp_contract.canonical_registry_id if bp_contract else None,
            test_ref=bp_contract.test_ref if bp_contract else None,
            disposition=bp_contract.disposition if bp_contract else "generation",
            admission_mode="bespoke_first_principles",
            reason=f"Positive bespoke plan '{plan.plan_id}' ({plan.occupancy_domain}).",
        )

    # 7. Default-deny: fail closed when no positive allowlist binding exists
    raise AmbiguousStructureIntentError(
        "Select a supported allowlisted structure before generating.",
        details={"candidates": [], "context": context},
        suggested_actions=["Choose a catalog entry or provide an explicit capability ID."],
    )
