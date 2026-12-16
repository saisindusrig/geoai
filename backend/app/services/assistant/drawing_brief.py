"""Persistent Drawing Interpretation Brief & Blueprint Fidelity Audit.

Captures structured geometric, architectural, and schedule facts extracted from
an uploaded architectural/structural drawing sheet (e.g., sheet S-101) so:
  1. Multi-turn follow-ups (e.g. Turn 1 upload -> Turn 2 "generate 3d" -> Turn 3
     "raise the skylights") retain full drawing grounding even after base64 images
     are stripped from persisted task history.
  2. `simulate_universal_blueprint` can warn immediately if a generated blueprint
     drops major architectural features present in the drawing brief (such as
     curved arch ribs, eye atrium glazing, skylight dormers, cantilevered canopy,
     or battered piers).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DrawingScheduleItem(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    sku_or_label: str = Field(..., min_length=1, max_length=120)
    catalog_id: str | None = Field(default=None, max_length=120)
    quantity: int | None = Field(default=None, ge=1, le=10000)
    material_or_grade: str | None = Field(default=None, max_length=120)


class DrawingDimensions(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    length_m: float | None = Field(default=None, gt=0.5, le=500.0)
    width_m: float | None = Field(default=None, gt=0.5, le=500.0)
    ridge_height_m: float | None = Field(default=None, gt=0.5, le=200.0)
    eave_height_m: float | None = Field(default=None, ge=0.0, le=150.0)
    mezzanine_height_m: float | None = Field(default=None, gt=0.5, le=100.0)
    bay_spacing_m: float | None = Field(default=None, gt=0.5, le=50.0)
    cantilever_length_m: float | None = Field(default=None, gt=0.3, le=60.0)


class DrawingInterpretationBrief(BaseModel):
    """Structured architectural + structural summary extracted from an uploaded drawing."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    drawing_ref: str | None = Field(default=None, max_length=80)
    project_title: str = Field(..., min_length=2, max_length=160)
    structural_typology: str = Field(..., min_length=2, max_length=300)
    footprint_shape: Literal["ovoid", "elliptical", "rectangular", "circular", "polygonal", "irregular"] = "rectangular"
    dimensions_m: DrawingDimensions = Field(default_factory=DrawingDimensions)
    architectural_features: list[str] = Field(default_factory=list, max_length=24)
    structural_system: str = Field(default="", max_length=450)
    foundation_system: Literal["auto", "pad", "pile_cap", "raft"] = "auto"
    design_codes: list[str] = Field(default_factory=list, max_length=12)
    schedule_items: list[DrawingScheduleItem] = Field(default_factory=list, max_length=30)
    dimension_confidence: Literal["DRAWING_ANNOTATED", "MIXED", "CONCEPT_ASSUMPTION"] = "MIXED"
    assumptions: list[str] = Field(default_factory=list, max_length=16)


def extract_latest_drawing_brief(history_tasks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find the most recent persisted `drawing_brief` payload from project thread history."""
    for task in reversed(history_tasks or []):
        for ev in reversed(task.get("events") or []):
            if ev.get("type") == "drawing_brief" and isinstance(ev.get("brief"), dict):
                return ev["brief"]
            if (
                ev.get("type") == "tool_result"
                and ev.get("ok")
                and isinstance(ev.get("result"), dict)
                and ev["result"].get("kind") == "drawing_brief"
                and isinstance(ev["result"].get("brief"), dict)
            ):
                return ev["result"]["brief"]
    return None


def format_drawing_brief_for_prompt(brief: dict[str, Any]) -> str:
    """Format a persisted DrawingInterpretationBrief into a compact prompt grounding block."""
    title = brief.get("project_title") or "Uploaded Concept Drawing"
    ref = brief.get("drawing_ref")
    header = f"ACTIVE DRAWING BRIEF ({ref}: {title})" if ref else f"ACTIVE DRAWING BRIEF ({title})"
    dims = brief.get("dimensions_m") or {}
    dim_parts = [f"{k}={v}m" for k, v in dims.items() if v is not None]
    feats = [str(f) for f in (brief.get("architectural_features") or []) if f]
    sched = [
        f"{it.get('sku_or_label')}" + (f" ({it.get('catalog_id')})" if it.get("catalog_id") else "")
        for it in (brief.get("schedule_items") or [])[:10]
        if isinstance(it, dict)
    ]
    lines = [
        header,
        f"- Typology: {brief.get('structural_typology') or 'bespoke'} | Footprint: {brief.get('footprint_shape') or 'rectangular'} | Foundation: {brief.get('foundation_system') or 'auto'}",
        f"- Dimensions ({brief.get('dimension_confidence') or 'MIXED'}): {', '.join(dim_parts) if dim_parts else 'scaled concept assumptions'}",
    ]
    if brief.get("structural_system"):
        lines.append(f"- Structural System: {brief['structural_system']}")
    if feats:
        lines.append(f"- Required Architectural Features: {', '.join(feats)}")
    if sched:
        lines.append(f"- Schedule SKUs: {', '.join(sched)}")
    lines.append(
        "- Synthesis Rule: Reproduce ALL listed architectural features using `parametric_assemblies` "
        "(e.g. `ribbed_arch_shell`, `portal_atrium_ring`, `space_frame_skylight`, `cantilever_tail_spine`, "
        "`battered_pier_foundation`, `mezzanine_deck`) rather than a crude rectangular box."
    )
    return "\n".join(lines)


def audit_blueprint_against_drawing_brief(
    blueprint_dict: dict[str, Any],
    compiled: dict[str, Any],
    brief: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare compiled 3D blueprint geometry against the active DrawingInterpretationBrief."""
    if not brief:
        return {"checked": False, "warnings": [], "matched_features": []}

    raw_features = [str(f) for f in (brief.get("architectural_features") or []) if f]
    feats_text = " ".join(raw_features).lower() + " " + str(brief.get("structural_typology") or "").lower()
    expanded_kinds = set((blueprint_dict.get("metadata") or {}).get("expanded_parametric_assemblies") or [])
    for pa in blueprint_dict.get("parametric_assemblies") or []:
        if isinstance(pa, dict) and pa.get("kind"):
            expanded_kinds.add(str(pa["kind"]))

    members = blueprint_dict.get("members") or []
    surfaces = blueprint_dict.get("surfaces") or []
    has_arch = (
        "ribbed_arch_shell" in expanded_kinds
        or any(
            isinstance(m, dict) and (m.get("role") == "arch_rib" or m.get("curve_type") not in (None, "straight"))
            for m in members
        )
    )
    has_glazing = any(
        isinstance(s, dict) and (s.get("kind") == "glazing_curtain" or "curtain" in str(s.get("catalog_id") or ""))
        for s in surfaces
    )
    has_skylight = (
        "space_frame_skylight" in expanded_kinds
        or any(
            isinstance(m, dict) and any(k in str(m.get("name") or m.get("id") or "").lower() for k in ("ear", "skylight", "clerestory", "dormer"))
            for m in members
        )
    )
    has_cantilever = (
        "cantilever_tail_spine" in expanded_kinds
        or any(isinstance(m, dict) and m.get("role") in ("cantilever", "cable") for m in members)
    )
    has_mezzanine = (
        "mezzanine_deck" in expanded_kinds
        or any(
            isinstance(s, dict) and s.get("kind") == "slab" and "mezz" in str(s.get("name") or s.get("id") or "").lower()
            for s in surfaces
        )
    )

    warnings: list[str] = []
    matched: list[str] = []

    if any(k in feats_text for k in ("arch", "rib", "ovoid", "cat-back", "vault", "dome", "biomimetic")):
        if has_arch:
            matched.append("Curved arch ribs / shell")
        else:
            warnings.append(
                "Drawing brief specifies arched ribs/curved shell, but blueprint has no arch_rib/curved members or `ribbed_arch_shell` assembly."
            )
    if any(k in feats_text for k in ("glaz", "atrium", "curtain", "glass", "eye")):
        if has_glazing:
            matched.append("Architectural glazing / atrium")
        else:
            warnings.append(
                "Drawing brief specifies glazing strips or glazed atrium, but blueprint has 0 `glazing_curtain` surfaces."
            )
    if any(k in feats_text for k in ("ear", "skylight", "clerestory", "dormer")):
        if has_skylight:
            matched.append("Space-frame skylights / clerestories")
        else:
            warnings.append(
                "Drawing brief specifies roof skylights/clerestory dormers, but blueprint omitted `space_frame_skylight`."
            )
    if any(k in feats_text for k in ("cantilever", "tail", "tie-back", "canopy")):
        if has_cantilever:
            matched.append("Cantilever canopy & tie-back")
        else:
            warnings.append(
                "Drawing brief specifies a cantilevered canopy/tail spine, but blueprint omitted `cantilever_tail_spine`."
            )
    if any(k in feats_text for k in ("mezzanine", "upper deck")):
        if has_mezzanine:
            matched.append("Interior mezzanine deck")
        else:
            warnings.append(
                "Drawing brief specifies an interior mezzanine deck, but blueprint omitted `mezzanine_deck`."
            )

    return {
        "checked": True,
        "warnings": warnings,
        "matched_features": matched,
        "component_count": compiled.get("component_count", 0),
    }
