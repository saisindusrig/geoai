"""Safe LLM design parameter planner — structured JSON only, no mesh generation."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.core.project_catalog import project_type_family
from app.services.ai import providers
from app.services.ai.design_plan_schemas import (
    DEFAULTS_BY_FAMILY,
    FAMILY_ALIASES, FAMILY_FIELDS,
    DesignPlan,
    DesignParameters,
)

logger = logging.getLogger(__name__)

from .prompts import PLANNER_SYSTEM_PROMPT, planner_schema
from .provider import AssistantProviderError


@dataclass
class PlannerResult:
    planning_mode: str  # llm | template | fallback
    parameters: dict[str, Any] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing_inputs: list[dict[str, str]] = field(default_factory=list)
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_error: str | None = None

    def to_metadata(self) -> dict[str, Any]:
        return {
            "planning_mode": self.planning_mode,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "design_assumptions": self.assumptions,
            "design_warnings": self.warnings,
            "missing_inputs": self.missing_inputs,
            "final_parameters": self.parameters,
            "error_code": self.llm_error,
            "geometry_source": "deterministic_generator",
            "parameter_source": "validated_plan" if self.planning_mode == "llm" else "form",
        }


def design_instructions(params: dict) -> str:
    raw = params.get("design_instructions") or params.get("custom_instructions") or ""
    return str(raw).strip()


def should_use_planner(params: dict) -> bool:
    """Only invoke LLM when user supplied meaningful design instructions."""
    return bool(design_instructions(params))


def _resolve_family(project_type: str) -> str:
    family = project_type_family(project_type)
    return FAMILY_ALIASES.get(family, family)


def build_planner_user_prompt(
    *,
    project_type: str,
    params: dict,
    site_ctx: dict | None,
    alignment_length_m: float | None,
    elevation_meta: dict | None,
    instructions: str,
) -> str:
    context = {
        "project_type": project_type,
        "form_parameters": {k: v for k, v in params.items() if not str(k).startswith("generation_")},
        "alignment_length_m": alignment_length_m,
        "site_context": site_ctx or {},
        "elevation_metadata": elevation_meta or {},
        "design_instructions": instructions,
    }
    return (
        f"Plan design parameters for this project.\n\n"
        f"Context:\n{json.dumps(context, indent=2, default=str, allow_nan=False)}\n\n"
        f"{json.dumps(planner_schema(_resolve_family(project_type)))}\n"
        "Return ONLY the JSON object."
    )


def _lane_derived_width(lanes: int, lane_width_m: float, *, family: str) -> float:
    shoulder = 1.0 if family == "flyover" else 0.0
    return round(lanes * lane_width_m + shoulder * 2, 2)


def apply_plan_parameters(
    project_type: str,
    form_params: dict,
    plan: DesignPlan,
) -> tuple[dict[str, Any], list[str]]:
    """Resolve lane count and width before deriving the physical carriageway."""
    family = _resolve_family(project_type)
    raw = plan.parameters.model_dump(exclude_none=True)
    if plan.project_type not in {project_type, family} or raw.keys() - FAMILY_FIELDS.get(family, frozenset()):
        raise ValueError("Plan fields do not match the requested family")
    merged = {**form_params, **raw}
    corrections = []
    defaults = DEFAULTS_BY_FAMILY.get(family, {})
    if family in ("road", "flyover"):
        key = "deck_width_m" if family == "flyover" else "road_width_m"
        if family == "road" and merged.get("lanes", 0) > 10:
            corrections.append(f"lanes lowered from {merged['lanes']} to 10")
            merged["lanes"] = 10
        explicit = raw.get(key, raw.get("total_width_m"))
        if key in raw and "total_width_m" in raw and raw[key] != raw["total_width_m"]:
            raise ValueError("Conflicting total widths")
        if {"lanes", "lane_width_m"} & raw.keys():
            lanes = merged.setdefault("lanes", defaults["lanes"])
            if explicit is not None and "lane_width_m" not in raw:
                merged["lane_width_m"] = (explicit - (2 if family == "flyover" else 0)) / lanes
            lane_width = merged.setdefault("lane_width_m", defaults["lane_width_m"])
            derived = _lane_derived_width(lanes, lane_width, family=family)
            if explicit is not None and not math.isclose(explicit, derived, abs_tol=0.005):
                raise ValueError("Inconsistent lane dimensions")
            merged[key] = derived
            if key in form_params and form_params[key] != derived:
                corrections.append(f"{key} recalculated to {derived} m from lane dimensions")
        elif explicit is not None:
            merged[key] = explicit
            if "lanes" in merged:
                merged["lane_width_m"] = (explicit - (2 if family == "flyover" else 0)) / merged["lanes"]
        if "total_width_m" in merged and key in merged:
            merged["total_width_m"] = merged[key]
        DesignParameters.model_validate({k:merged[k] for k in ("lanes","lane_width_m",key) if k in merged})
    if family == "flyover":
        length = merged.get("length_m", 500)
        if merged.get("pier_spacing_m", defaults["pier_spacing_m"]) > length:
            if length < 15:
                raise ValueError("Alignment too short for minimum pier spacing")
            merged["pier_spacing_m"] = max(15.0, length / 2)
            corrections.append(f"Pier spacing limited to {merged['pier_spacing_m']} m by alignment")
    return merged, corrections


def parse_and_validate_plan(raw: dict, project_type: str) -> DesignPlan:
    if not isinstance(raw, dict):
        raise ValueError("Expected a plan object")
    family = _resolve_family(project_type)
    if raw.get("project_type") not in (project_type, family):
        raise ValueError("Unexpected project type")
    values = raw.get("parameters")
    if not isinstance(values, dict) or values.keys() - FAMILY_FIELDS.get(family, frozenset()):
        raise ValueError("Invalid family parameters")
    parameters = dict(values)
    warnings = []
    # Preserve the existing conceptual correction policy for finite dimensions only.
    for key, value in values.items():
        if value is None:
            continue
        field = DesignParameters.model_fields[key]
        for constraint in field.metadata:
            low, high = getattr(constraint, "ge", None), getattr(constraint, "le", None)
            if low is None and high is None:
                continue
            if type(value) not in (int, float) or abs(value) > 1e12 or not math.isfinite(value):
                raise ValueError("Invalid dimension")
            if key in ("floors", "lanes") and type(value) is not int:
                raise ValueError("Expected whole number")
            if low is not None and value < low:
                parameters[key] = low
            if high is not None and value > high:
                parameters[key] = high
        if parameters[key] != value:
            warnings.append(f"{key} corrected from {value} to {parameters[key]}")
    plan = DesignPlan.model_validate({**raw, "parameters":parameters})
    plan.warnings.extend(warnings)
    return plan


def validate_inputs(params, alignment_length_m):
    for name, value in params.items():
        if name not in DesignParameters.model_fields or value is None:
            continue
        if name in ("concrete_grade","utility_type","drainage_required","service_roads_required"):
            continue
        if type(value) not in (int, float) or not 0 <= value <= 1e12 or not math.isfinite(value):
            raise ValueError(f"Invalid dimension {name}")
        if value == 0 and name != "shoulder_width_m":
            raise ValueError(f"Zero dimension {name}")
        if name in ("lanes","floors") and type(value) is not int:
            raise ValueError(f"Whole number required for {name}")
    if alignment_length_m is not None and (not math.isfinite(alignment_length_m) or alignment_length_m <= 0):
        raise ValueError("Invalid alignment length")


async def plan_design(
    *,
    project_type: str,
    params: dict,
    site_ctx: dict | None = None,
    alignment_length_m: float | None = None,
    elevation_meta: dict | None = None,
) -> PlannerResult:
    """Run optional LLM planner; always returns safe merged parameters."""
    validate_inputs(params, alignment_length_m)
    instructions = design_instructions(params)
    family = _resolve_family(project_type)

    if not should_use_planner(params):
        logger.info("Design planner: template mode (no instructions / use_llm)")
        return PlannerResult(
            planning_mode="template",
            parameters=dict(params),
            assumptions=["Deterministic template parameters used (no design instructions)"],
        )

    if not providers._provider_chain():
        logger.info("Design planner: fallback — no LLM provider configured")
        return PlannerResult(
            planning_mode="fallback",
            parameters=dict(params),
            warnings=["No LLM provider configured; using form parameters"],
            llm_error="no_provider",
        )

    user_prompt = build_planner_user_prompt(
        project_type=project_type,
        params=params,
        site_ctx=site_ctx,
        alignment_length_m=alignment_length_m,
        elevation_meta=elevation_meta,
        instructions=instructions,
    )

    try:
        raw_json, provider_name, model_name = await providers.generate_plan_json(
            PLANNER_SYSTEM_PROMPT,
            user_prompt,
        )
    except Exception as exc:
        code = exc.code if isinstance(exc, AssistantProviderError) else "TIMEOUT" if isinstance(exc, TimeoutError) else "PROVIDER_ERROR"
        logger.warning("Design planner unavailable (%s)", code)
        return PlannerResult(
            planning_mode="fallback",
            parameters=dict(params),
            warnings=["AI planning unavailable. Form parameters used."],
            llm_error=code,
        )

    try:
        if isinstance(raw_json, dict) and "parameters" not in raw_json and any(
            k in raw_json for k in ("lanes", "clearance_m", "road_width_m")
        ):
            raw_json = {
                "project_type": raw_json.get("project_type", project_type),
                "parameters": {k: v for k, v in raw_json.items() if k not in (
                    "assumptions", "warnings", "missing_inputs", "project_type"
                )},
                "assumptions": raw_json.get("assumptions", []),
                "warnings": raw_json.get("warnings", []),
                "missing_inputs": raw_json.get("missing_inputs", []),
            }
        plan = parse_and_validate_plan(raw_json, project_type)
        inputs = dict(params)
        if alignment_length_m is not None:
            inputs["length_m"] = round(alignment_length_m, 2)
            if plan.parameters.length_m is not None and plan.parameters.length_m != inputs["length_m"]:
                plan.warnings.append("Saved alignment length overrides the proposed length")
            plan.parameters.length_m = None
        merged, corrections = apply_plan_parameters(project_type, inputs, plan)
    except (ValidationError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        logger.warning("Design planner schema validation failed")
        return PlannerResult(
            planning_mode="fallback",
            parameters=dict(params),
            warnings=["AI plan failed schema validation. Form parameters used."],
            llm_provider=provider_name,
            llm_model=model_name,
            llm_error="INVALID_PLAN",
        )

    warnings = list(plan.warnings) + corrections
    assumptions = list(plan.assumptions)
    if not assumptions:
        assumptions.append(f"LLM-planned parameters for {family} concept")

    missing = [m.model_dump() for m in plan.missing_inputs]

    logger.info(
        "Design planner: LLM mode provider=%s model=%s family=%s",
        provider_name,
        model_name,
        family,
    )
    return PlannerResult(
        planning_mode="llm",
        parameters=merged,
        assumptions=assumptions,
        warnings=warnings,
        missing_inputs=missing,
        llm_provider=provider_name,
        llm_model=model_name,
    )
