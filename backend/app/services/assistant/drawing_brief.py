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

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.universal_blueprint import BlueprintDetailingSpec, UniversalStructureBlueprint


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
    detailing_spec: BlueprintDetailingSpec | None = None


def infer_detailing_spec_from_brief(
    brief: dict[str, Any] | DrawingInterpretationBrief | None,
    *,
    fallback_lod: Literal["LOD300", "LOD350", "LOD400"] = "LOD350",
) -> BlueprintDetailingSpec:
    """Deterministically infer BlueprintDetailingSpec from a DrawingInterpretationBrief."""
    if not brief:
        return BlueprintDetailingSpec(lod_level=fallback_lod)

    if isinstance(brief, DrawingInterpretationBrief):
        if brief.detailing_spec is not None:
            return BlueprintDetailingSpec.model_validate(brief.detailing_spec)
        brief_dict = brief.model_dump(mode="python")
    elif isinstance(brief, dict):
        raw_spec = brief.get("detailing_spec")
        if raw_spec is not None:
            return BlueprintDetailingSpec.model_validate(raw_spec)
        brief_dict = brief
    else:
        return BlueprintDetailingSpec(lod_level=fallback_lod)

    parts: list[str] = [
        str(brief_dict.get("structural_typology") or ""),
        str(brief_dict.get("structural_system") or ""),
        str(brief_dict.get("foundation_system") or ""),
    ]
    for feat in brief_dict.get("architectural_features") or []:
        if feat:
            parts.append(str(feat))
    for item in brief_dict.get("schedule_items") or []:
        if isinstance(item, dict):
            for field in ("sku_or_label", "catalog_id", "material_or_grade"):
                val = item.get(field)
                if val:
                    parts.append(str(val))
            if item.get("quantity") is not None:
                parts.append(str(item["quantity"]))
        elif isinstance(item, DrawingScheduleItem):
            for val in (item.sku_or_label, item.catalog_id, item.material_or_grade):
                if val:
                    parts.append(str(val))
            if item.quantity is not None:
                parts.append(str(item.quantity))

    normalized = " ".join(" ".join(parts).lower().split())

    lod_level: Literal["LOD300", "LOD350", "LOD400"] = fallback_lod
    if any(tok in normalized for tok in ("lod400", "lod 400", "fabrication")):
        lod_level = "LOD400"
    elif any(tok in normalized for tok in ("lod300", "lod 300", "concept only")):
        lod_level = "LOD300"

    mepf_detail = not any(tok in normalized for tok in ("no mep", "structure only"))
    include_site_furniture = not any(tok in normalized for tok in ("no sitework", "no site work"))

    return BlueprintDetailingSpec(
        lod_level=lod_level,
        mepf_detail=mepf_detail,
        include_site_furniture=include_site_furniture,
    )


def apply_drawing_brief_to_blueprint(
    blueprint: UniversalStructureBlueprint,
    brief: dict[str, Any] | DrawingInterpretationBrief | None,
) -> UniversalStructureBlueprint:
    """Apply brief-inferred detailing ONLY when detailing was not explicitly set on blueprint."""
    if "detailing" in blueprint.model_fields_set:
        return blueprint
    inferred = infer_detailing_spec_from_brief(brief)
    return blueprint.model_copy(update={"detailing": inferred})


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
    brief: dict[str, Any] | DrawingInterpretationBrief | None,
) -> dict[str, Any]:
    """Compare compiled 3D blueprint geometry against the active DrawingInterpretationBrief."""
    if isinstance(brief, DrawingInterpretationBrief):
        brief = brief.model_dump(mode="json")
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

    compiled_components = compiled.get("components") if isinstance(compiled, dict) else None
    if isinstance(compiled_components, list) and len(compiled_components) > 0:
        detail_parts = list(raw_features)
        for item in brief.get("schedule_items") or []:
            if isinstance(item, dict):
                if item.get("sku_or_label"):
                    detail_parts.append(str(item["sku_or_label"]))
                if item.get("catalog_id"):
                    detail_parts.append(str(item["catalog_id"]))
        detail_text = " ".join(detail_parts).lower()

        comp_records: list[tuple[str, str, str, str, str]] = []
        for comp in compiled_components:
            if not isinstance(comp, dict):
                continue
            univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
            ident = comp.get("identity") if isinstance(comp.get("identity"), dict) else {}
            meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
            u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
            cid = str(univ.get("catalog_id") or comp.get("catalog_id") or ident.get("catalog_id") or meta.get("catalog_id") or "").lower()
            vid = str(univ.get("variant_id") or comp.get("variant_id") or meta.get("variant_id") or "").lower()
            cat = str(comp.get("category") or "").lower()
            cname = str(comp.get("name") or "").lower()
            prof = str(u_geom.get("profile") or comp.get("profile") or "").lower()
            comp_records.append((cid, vid, cat, cname, prof))

        if (
            "curtain wall" in detail_text
            or "curtain_wall" in detail_text
            or "arch_curtain_wall" in detail_text
            or ("glaz" in detail_text and "Architectural glazing / atrium" not in matched and not any("glazing_curtain" in w for w in warnings))
        ):
            if any(cid == "arch_curtain_wall" or "curtain" in cid or cat in ("glazing", "glazing_curtain") or prof == "curtain_wall" for cid, _, cat, _, prof in comp_records):
                matched.append("Detailing: Curtain wall / glazing")
            else:
                warnings.append("Drawing brief specifies curtain wall/glazing, but compiled components lack `arch_curtain_wall`.")

        if re.search(r"\bdoors?\b", detail_text) or "arch_door_assembly" in detail_text:
            if any(cid == "arch_door_assembly" or cat in ("doors", "door") or prof == "door_assembly" for cid, _, cat, _, prof in comp_records):
                matched.append("Detailing: Door assemblies")
            else:
                warnings.append("Drawing brief specifies doors, but compiled components lack `arch_door_assembly`.")

        if re.search(r"\blouvers?\b|\blouvres?\b|brise[- ]soleil", detail_text) or "arch_cladding_louvers" in detail_text:
            if any(cid == "arch_cladding_louvers" or "louver" in vid or "louver" in cname or cat == "cladding" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: Shading louvers")
            else:
                warnings.append("Drawing brief specifies shading louvers, but compiled components lack `arch_cladding_louvers`.")

        if re.search(r"\bstairs?\b|\bstaircase\b", detail_text) or "str_rcc_core_stair" in detail_text:
            if any(cid == "str_rcc_core_stair" or cat == "stairs" or "stair" in vid or "stair" in cname for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: Staircase")
            else:
                warnings.append("Drawing brief specifies a staircase, but compiled components lack `str_rcc_core_stair`.")

        if re.search(r"\bramps?\b", detail_text) or "arch_railing_ada_ramp" in detail_text:
            if any(cid == "arch_railing_ada_ramp" or "ramp" in vid or "ramp" in cname or cat == "railings" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: ADA ramp / guardrails")
            else:
                warnings.append("Drawing brief specifies an ADA ramp/railing, but compiled components lack `arch_railing_ada_ramp`.")

        if re.search(r"\bbollards?\b", detail_text) or "arch.site.hydraulic_bollard" in detail_text:
            if any(cid == "arch.site.hydraulic_bollard" or "bollard" in vid or "bollard" in cname or cat == "street_furniture" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: Site bollards")
            else:
                warnings.append("Drawing brief specifies site bollards, but compiled components lack `arch.site.hydraulic_bollard`.")

        if re.search(r"\bluminaires?\b|\bstreet lights?\b|\bexterior lighting\b", detail_text) or "arch.site.street_luminaire" in detail_text:
            if any(cid == "arch.site.street_luminaire" or "luminaire" in vid or "luminaire" in cname or cat == "lighting" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: Exterior luminaires")
            else:
                warnings.append("Drawing brief specifies exterior luminaires, but compiled components lack `arch.site.street_luminaire`.")

        if re.search(r"\bdiffusers?\b|\bvav\b", detail_text) or "mep.hvac.vav_diffuser" in detail_text:
            if any(cid == "mep.hvac.vav_diffuser" or "diffuser" in vid or "diffuser" in cname or cat == "mep_hvac" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: HVAC VAV diffusers")
            else:
                warnings.append("Drawing brief specifies HVAC diffusers, but compiled components lack `mep.hvac.vav_diffuser`.")

        if re.search(r"\bsprinklers?\b|\bhydrants?\b", detail_text) or "mep.fire.sprinkler_hydrant" in detail_text:
            if any(cid == "mep.fire.sprinkler_hydrant" or "sprinkler" in vid or "sprinkler" in cname or cat == "mep_fire" for cid, vid, cat, cname, _ in comp_records):
                matched.append("Detailing: Fire protection sprinklers")
            else:
                warnings.append("Drawing brief specifies fire sprinklers, but compiled components lack `mep.fire.sprinkler_hydrant`.")

    return {
        "checked": True,
        "warnings": warnings,
        "matched_features": matched,
        "component_count": compiled.get("component_count", 0),
    }
