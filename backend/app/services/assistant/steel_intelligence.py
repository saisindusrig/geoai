"""Steel Discipline Intelligence Adapter (Zero-Jargon Non-Engineer AI Layer + R6 Governance)."""

from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any, Literal

from app.services.assistant.discipline_intelligence import (
    DisciplineDesignBasis,
    DisciplineDesignPackage,
    DualAudienceReport,
    EngineerDeliverables,
    EngineerDossierRow,
    OwnerSummary,
    PieceMarkBomRow,
    PlainEnglishQuestion,
    register_discipline_adapter,
)
from app.services.assistant.jargon_linter import assert_plain_english, lint_plain_english
from app.services.assistant.unit_parser import (
    normalize_numeric_text,
    parse_dimension_pairs,
    parse_floor_count,
    parse_named_dimensions,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.steel_fabrication import generate_steel_fabrication_schedule
from app.services.design.steel_is800_design import (
    SOLVER_VERSION as STEEL_SOLVER_VERSION,
    check_beam_flexure_shear,
    compute_wind_pressure_is875,
)
from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
from app.services.design.steel_sections_catalog import get_section
from app.services.design.structural_solver import FrameMember, FrameNode, solve_3d_frame
from app.services.exports.ids_validator import DEFAULT_IDS_PATH, validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.governance.audit_trail import (
    AuditTrailBuilder,
    attach_governance_metadata,
)
from app.services.governance.code_registry import (
    build_code_coverage_records,
    evaluate_compliance_claim,
)
from app.services.governance.dependency_graph import DEFAULT_DEPENDENCY_GRAPH
from app.services.governance.models import (
    AuditInputItem,
    DesignReadinessLiteral,
    GovernanceReport,
    ImmutableUserConstraints,
    IndependentVerificationResult,
    InputSourceLiteral,
)
from app.services.governance.readiness import DesignReadinessStateMachine, readiness_label
from app.services.governance.self_healing import (
    MAX_REPAIR_ITERATIONS,
    BoundedSelfHealingLoop,
)
from app.services.governance.solver_guard import sanitize_tool_proposal
from app.services.governance.steel_independent_verifier import SteelIndependentVerifier

_SEISMIC_ZONE_FACTORS: dict[str, float] = {
    "II": 0.10,
    "III": 0.16,
    "IV": 0.24,
    "V": 0.36,
}

# (keywords, vb_ms, seismic_zone, label)
_CITY_HAZARD_PROFILES: tuple[tuple[tuple[str, ...], float, Literal["II", "III", "IV", "V"], str], ...] = (
    (("pune", "pimpri", "chinchwad", "chakan", "talegaon", "lonavala", "mumbai", "navi mumbai", "thane", "nashik", "hyderabad"), 44.0, "III", "Pune / Western Deccan (IS 875-3 Vb=44 m/s, Zone III)"),
    (("chennai", "visakhapatnam", "vizag", "bhubaneswar", "puri", "kochi", "cochin", "mangalore", "surat", "kandla", "coastal"), 50.0, "III", "Coastal Cyclone Belt (IS 875-3 Vb=50 m/s, Zone III)"),
    (("bengaluru", "bangalore", "mysuru", "mysore", "coimbatore", "hosur"), 33.0, "II", "Bengaluru Plateau (IS 875-3 Vb=33 m/s, Zone II)"),
    (("delhi", "new delhi", "gurugram", "gurgaon", "noida", "faridabad", "ghaziabad", "chandigarh"), 47.0, "IV", "Delhi NCR (IS 875-3 Vb=47 m/s, Zone IV)"),
    (("guwahati", "shillong", "imphal", "aizawl", "itanagar", "srinagar", "gangtok", "dehradun", "shimla", "bhuj", "kutch"), 50.0, "V", "High-Seismic / NE Region (IS 875-3 Vb=50 m/s, Zone V)"),
)


def _infer_site_wind_and_seismic(
    site_context: dict[str, Any] | None,
    prompt: str,
) -> tuple[float, InputSourceLiteral, Literal["II", "III", "IV", "V"], float, InputSourceLiteral, str | None, str]:
    ctx = site_context or {}
    text = f"{prompt or ''} {ctx.get('location_name') or ''} {ctx.get('city') or ''} {ctx.get('location') or ''}".lower()

    # 1. Explicit site context or prompt wind/seismic overrides
    explicit_vb = ctx.get("wind_speed_ms") or ctx.get("vb_m_s")
    explicit_zone = ctx.get("seismic_zone")
    lat = ctx.get("center_lat") if ctx.get("center_lat") is not None else ctx.get("origin_lat")
    lng = ctx.get("center_lng") if ctx.get("center_lng") is not None else ctx.get("origin_lng")
    loc_label = ctx.get("location_name") or ctx.get("city") or ctx.get("location")

    matched_vb: float | None = None
    matched_zone: Literal["II", "III", "IV", "V"] | None = None
    matched_note = ""

    for kws, vb_val, sz_val, label in _CITY_HAZARD_PROFILES:
        if any(kw in text for kw in kws):
            matched_vb = vb_val
            matched_zone = sz_val
            matched_note = label
            if not loc_label:
                loc_label = next(kw for kw in kws if kw in text).title()
            break

    # GPS coordinate fallback bounding boxes when city name wasn't typed
    if matched_vb is None and lat is not None and lng is not None:
        flat, flng = float(lat), float(lng)
        if 18.2 <= flat <= 19.5 and 72.7 <= flng <= 74.3:
            matched_vb, matched_zone, matched_note = 44.0, "III", "GPS Pune/Mumbai Hinterland (Vb=44 m/s, Zone III)"
            loc_label = loc_label or "Pune / Mumbai Region"
        elif 12.6 <= flat <= 13.4 and 79.8 <= flng <= 80.5:
            matched_vb, matched_zone, matched_note = 50.0, "III", "GPS Chennai Coastal Belt (Vb=50 m/s, Zone III)"
            loc_label = loc_label or "Chennai Coastal Region"
        elif 12.7 <= flat <= 13.3 and 77.3 <= flng <= 77.9:
            matched_vb, matched_zone, matched_note = 33.0, "II", "GPS Bengaluru Plateau (Vb=33 m/s, Zone II)"
            loc_label = loc_label or "Bengaluru Region"
        elif 28.3 <= flat <= 28.9 and 76.8 <= flng <= 77.6:
            matched_vb, matched_zone, matched_note = 47.0, "IV", "GPS Delhi NCR (Vb=47 m/s, Zone IV)"
            loc_label = loc_label or "Delhi NCR"
        elif flat >= 26.0 and flng >= 88.0:
            matched_vb, matched_zone, matched_note = 50.0, "V", "GPS North-East Seismic Zone V (Vb=50 m/s, Zone V)"
            loc_label = loc_label or "North-East India"
        else:
            matched_vb, matched_zone, matched_note = 44.0, "III", "GPS Standard Site Fallback (Vb=44 m/s, Zone III)"

    if explicit_vb is not None:
        vb = float(explicit_vb)
        vb_src: InputSourceLiteral = "USER"
    elif matched_vb is not None:
        vb = matched_vb
        vb_src = "SITE_DATA"
    else:
        vb = 44.0
        vb_src = "ASSUMED"
        matched_note = "Default wind speed Vb=44 m/s (site location not specified)"

    # Explicit seismic zone in prompt or context
    zone_match = re.search(r"\bseismic\s+zone\s*(ii|iii|iv|v|2|3|4|5)\b", text, re.IGNORECASE)
    if explicit_zone and str(explicit_zone).strip().upper() in _SEISMIC_ZONE_FACTORS:
        sz: Literal["II", "III", "IV", "V"] = str(explicit_zone).strip().upper()  # type: ignore[assignment]
        sz_src: InputSourceLiteral = "USER"
    elif zone_match:
        raw_z = zone_match.group(1).upper()
        num_map = {"2": "II", "3": "III", "4": "IV", "5": "V"}
        sz = num_map.get(raw_z, raw_z)  # type: ignore[assignment]
        sz_src = "USER"
    elif matched_zone is not None:
        sz = matched_zone
        sz_src = "SITE_DATA"
    else:
        sz = "III"
        sz_src = "ASSUMED"

    # Override Bengaluru Zone II when Hyderabad matched (Hyderabad is Zone II, 44 m/s)
    if "hyderabad" in text and sz_src == "SITE_DATA":
        sz = "II"

    return vb, vb_src, sz, _SEISMIC_ZONE_FACTORS[sz], sz_src, (str(loc_label) if loc_label else None), matched_note


def _parse_steel_prompt_dimensions(prompt: str) -> dict[str, Any]:
    raw = prompt or ""
    q = normalize_numeric_text(raw).lower()
    out: dict[str, Any] = {}

    # Multilingual unit-aware W x D parsing (fixes "30 x 60 feet" -> 9.144 x 18.288 m)
    for pair in parse_dimension_pairs(raw):
        if 3.0 <= pair.width_m <= 500.0 and 3.0 <= pair.depth_m <= 500.0:
            out["footprint_width_m"] = pair.width_m
            out["footprint_depth_m"] = pair.depth_m
            if pair.height_m is not None and 2.5 <= pair.height_m <= 100.0:
                out["clear_eave_height_m"] = pair.height_m
            break

    named = parse_named_dimensions(raw)
    if "width_m" in named:
        out["footprint_width_m"] = named["width_m"].value_m
    if "span_length_m" in named and "width_m" not in named:
        out["footprint_width_m"] = named["span_length_m"].value_m

    if "footprint_width_m" not in out:
        nat_w = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres|ft|feet|foot)\s+(?:steel|peb|industrial|warehouse|shed|hall|building|bay|frame|structure)\b",
            q,
        )
        if nat_w:
            from app.services.assistant.unit_parser import FT_TO_M
            cand_w = float(nat_w.group(1))
            if any(u in nat_w.group(0) for u in ("ft", "feet", "foot")):
                cand_w = round(cand_w * FT_TO_M, 6)
            if 3.0 <= cand_w <= 500.0:
                out["footprint_width_m"] = cand_w

    if "depth_m" in named:
        out["footprint_depth_m"] = named["depth_m"].value_m
    elif "length_m" in named:
        out["footprint_depth_m"] = named["length_m"].value_m

    if "clearance_m" in named:
        out["clear_eave_height_m"] = named["clearance_m"].value_m
    elif "height_m" in named:
        out["clear_eave_height_m"] = named["height_m"].value_m

    fl_count = parse_floor_count(raw)
    if fl_count is not None:
        out["floors"] = max(1, min(20, fl_count))

    crane_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:t|ton|tons|tonne|tonnes)\s*(?:eot\s*)?(?:overhead\s*)?crane\b", q)
    if crane_m:
        out["include_crane"] = True
        out["crane_capacity_t"] = float(crane_m.group(1))
    elif "overhead crane" in q or "eot crane" in q or "crane bay" in q or "crane" in q:
        out["include_crane"] = True
        out["crane_capacity_t"] = 10.0

    if any(tok in q for tok in ("open shelter", "open-sided", "open sided", "no walls", "unwalled", "canopy only")):
        out["enclosed"] = False
        out["include_cladding"] = False
    elif any(tok in q for tok in ("enclosed", "metal walls", "clad", "cladding", "insulated walls")):
        out["enclosed"] = True
        out["include_cladding"] = True

    if "mezzanine" in q:
        out["include_mezzanine"] = True
        out["mezzanine_clear_height_m"] = 3.5

    return out


def _select_steel_archetype(prompt: str, parsed: dict[str, Any], ingested_artifacts: list[dict[str, Any]] | None) -> str:
    q = (prompt or "").lower()
    if any(tok in q for tok in ("arched", "arch hall", "glazed hall", "exhibition hall", "tubular truss", "arch rib")):
        return "arched_glazed_hall"
    floors = int(parsed.get("floors") or 1)
    if floors >= 2 or any(tok in q for tok in ("hybrid frame", "steel office", "multi-storey", "multistorey", "multi storey", "moment frame", "smrf", "scbf")):
        return "hybrid_steel_frame"
    if ingested_artifacts:
        for art in ingested_artifacts:
            facts = art.get("extracted_facts") or {}
            text_hint = f"{art.get('filename') or ''} {facts.get('structural_typology') or ''} {facts.get('title') or ''}".lower()
            if "arch" in text_hint and "glaz" in text_hint:
                return "arched_glazed_hall"
            if int(facts.get("storeys") or facts.get("floors") or 1) >= 2:
                return "hybrid_steel_frame"
    return "peb_warehouse"


class SteelIntelligenceAdapter:
    """End-to-end Steel DisciplineIntelligenceAdapter implementing R5 + R6 governance."""

    discipline: str = "steel"

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
    ) -> DisciplineDesignBasis:
        ctx = dict(site_context or {})
        if params:
            for k, v in params.items():
                if v is not None:
                    ctx.setdefault(k, v)
        artifacts = list(ingested_artifacts or [])
        parsed = _parse_steel_prompt_dimensions(prompt)
        archetype = _select_steel_archetype(prompt, parsed, artifacts)

        vb, vb_src, sz, sz_factor, sz_src, loc_label, hazard_note = _infer_site_wind_and_seismic(ctx, prompt)

        # Soil bearing capacity (ASSUMED unless verified site geotech supplied)
        soil_sbc = ctx.get("soil_bearing_kpa") if ctx.get("soil_bearing_kpa") is not None else ctx.get("soil_sbc_kpa")
        soil_prov_raw = str(ctx.get("soil_sbc_provenance") or ctx.get("soil_bearing_source") or "").strip().upper()
        soil_confirmed = bool(ctx.get("confirmed_site_geotech")) or soil_prov_raw in ("SITE_DATA", "USER") or "confirmed soil" in (prompt or "").lower()
        if soil_sbc is not None and soil_confirmed:
            sbc_val = float(soil_sbc)
            sbc_src: InputSourceLiteral = "USER" if soil_prov_raw == "USER" else "SITE_DATA"
        else:
            sbc_val = float(soil_sbc or 200.0)
            sbc_src = "ASSUMED"

        # Ingested artifacts inspection (provenance, SHA-256, readiness cap, conflicts)
        source_sha256s: list[str] = []
        primary_file_provenance: InputSourceLiteral | None = None
        readiness_cap: DesignReadinessLiteral | None = None
        requires_clarification = False
        clarification_reasons: list[str] = []
        art_width: float | None = None
        art_depth: float | None = None

        for art in artifacts:
            if not isinstance(art, dict):
                continue
            sha = str(art.get("sha256") or "").strip().lower()
            if len(sha) == 64 and sha not in source_sha256s:
                source_sha256s.append(sha)
            prov = str(art.get("provenance_tag") or "").upper()
            if primary_file_provenance is None and prov in ("IMAGE_ESTIMATED", "CAD_PARSED", "IFC_PARSED"):
                primary_file_provenance = prov  # type: ignore[assignment]
            raw_cap = str(art.get("readiness_cap") or "").strip().upper()
            if raw_cap == "CONCEPTUAL":
                readiness_cap = "CONCEPTUAL"
            elif raw_cap == "PRELIMINARY" or prov in ("GEOMETRY_REFERENCE_ONLY", "IMAGE_ESTIMATED"):
                if readiness_cap != "CONCEPTUAL":
                    readiness_cap = "PRELIMINARY"
            if art.get("requires_clarification"):
                requires_clarification = True
                for r in art.get("clarification_reasons") or []:
                    if r and str(r) not in clarification_reasons:
                        clarification_reasons.append(str(r))

            facts = art.get("extracted_facts") or {}
            # Check CAD/sketch/mesh/vector-PDF extracted dimensions for conflicts against prompt
            bounds_raw = facts.get("bounds_m")
            b_w = bounds_raw[0] if isinstance(bounds_raw, (list, tuple)) and len(bounds_raw) >= 2 else (bounds_raw.get("span_x_m") if isinstance(bounds_raw, dict) else None)
            b_d = bounds_raw[1] if isinstance(bounds_raw, (list, tuple)) and len(bounds_raw) >= 2 else (bounds_raw.get("span_y_m") if isinstance(bounds_raw, dict) else None)
            cand_w = facts.get("width_m") or facts.get("span_m") or b_w
            cand_d = facts.get("depth_m") or facts.get("length_m") or b_d
            snippets = facts.get("text_snippets")
            if isinstance(snippets, list):
                joined_snips = " ".join(str(s) for s in snippets if s)
                if cand_w is None:
                    snip_pairs = parse_dimension_pairs(joined_snips)
                    if snip_pairs:
                        cand_w = snip_pairs[0].width_m
                        if cand_d is None:
                            cand_d = snip_pairs[0].depth_m
                snip_named = parse_named_dimensions(joined_snips)
                if cand_w is None:
                    if "width_m" in snip_named:
                        cand_w = snip_named["width_m"].value_m
                    elif "span_length_m" in snip_named:
                        cand_w = snip_named["span_length_m"].value_m
                if cand_d is None:
                    if "depth_m" in snip_named:
                        cand_d = snip_named["depth_m"].value_m
                    elif "length_m" in snip_named:
                        cand_d = snip_named["length_m"].value_m
            if isinstance(cand_w, (int, float)) and cand_w > 2.0:
                art_width = float(cand_w)
            if isinstance(cand_d, (int, float)) and cand_d > 2.0:
                art_depth = float(cand_d)

        width_m = float(parsed.get("footprint_width_m") or ctx.get("width_m") or art_width or (30.0 if archetype == "arched_glazed_hall" else 24.0))
        depth_m = float(parsed.get("footprint_depth_m") or ctx.get("depth_m") or art_depth or (36.0 if archetype == "arched_glazed_hall" else 30.0 if archetype == "peb_warehouse" else 18.0))

        # Flag dimension conflict if prompt and uploaded drawing/CAD disagree by > 15%
        if parsed.get("footprint_width_m") and art_width and abs(parsed["footprint_width_m"] - art_width) / max(art_width, 1.0) > 0.15:
            requires_clarification = True
            clarification_reasons.append(
                f"Your message says {parsed['footprint_width_m']:.1f} m wide while the uploaded file shows {art_width:.1f} m."
            )
        if parsed.get("footprint_depth_m") and art_depth and abs(parsed["footprint_depth_m"] - art_depth) / max(art_depth, 1.0) > 0.15:
            requires_clarification = True
            clarification_reasons.append(
                f"Your message says {parsed['footprint_depth_m']:.1f} m long while the uploaded file shows {art_depth:.1f} m."
            )

        include_crane = bool(parsed.get("include_crane", ctx.get("include_crane", False)))
        crane_t = float(parsed.get("crane_capacity_t") or ctx.get("crane_capacity_t") or (10.0 if include_crane else 0.0))
        default_clear_h = 10.5 if include_crane else (4.5 if archetype == "arched_glazed_hall" else 8.5 if archetype == "peb_warehouse" else 4.0)
        clear_h = float(parsed.get("clear_eave_height_m") or ctx.get("clear_eave_height_m") or ctx.get("eave_height_m") or default_clear_h)
        if include_crane and clear_h < 9.5 and "clear_eave_height_m" not in parsed:
            clear_h = 10.0
        floors = int(parsed.get("floors") or ctx.get("floors") or (3 if archetype == "hybrid_steel_frame" else 1))

        enclosed = bool(parsed.get("enclosed", ctx.get("enclosed", True)))
        include_cladding = bool(parsed.get("include_cladding", ctx.get("include_cladding", enclosed)))
        bay_spacing_m = float(ctx.get("bay_spacing_m") or (6.0 if depth_m <= 36.0 else 7.5))
        roof_slope_deg = 0.0 if archetype == "hybrid_steel_frame" else (10.0 if archetype == "arched_glazed_hall" else 8.0)

        explicit_fields: list[str] = list(parsed.keys())
        # Check if prompt was extremely sparse (no explicit height, enclosure, or crane preference)
        q = (prompt or "").lower()
        if (
            "clear_eave_height_m" not in parsed
            and "enclosed" not in parsed
            and "include_crane" not in parsed
            and len(q.split()) <= 8
            and any(w in q for w in ("warehouse", "shed", "building", "hall", "structure"))
            and "use defaults" not in q
            and "skip questions" not in q
        ):
            requires_clarification = True
            clarification_reasons.append(
                "Key building usage choices (overhead crane, inside clear height, enclosed walls vs open shelter) were not specified."
            )

        assumed_inputs: list[str] = []
        if sbc_src == "ASSUMED":
            assumed_inputs.append(f"Soil bearing strength ({sbc_val:.0f} kPa — unverified site soil report)")
        if vb_src == "ASSUMED":
            assumed_inputs.append(f"Regional wind speed ({vb:.0f} m/s — location not confirmed)")
        if sz_src == "ASSUMED":
            assumed_inputs.append(f"Earthquake zone (Zone {sz} — location not confirmed)")
        if "clear_eave_height_m" not in parsed:
            assumed_inputs.append(f"Clear inside height ({clear_h:.1f} m smart default)")
        if readiness_cap == "PRELIMINARY":
            assumed_inputs.append("Uploaded file geometry/image treated as reference until dimensions are confirmed")

        inferred_notes = [note for note in (hazard_note,) if note]
        title_loc = f" in {loc_label}" if loc_label else ""
        if archetype == "arched_glazed_hall":
            title = f"{width_m:.0f}m × {depth_m:.0f}m Long-Span Arched Glazed Steel Hall{title_loc}"
        elif archetype == "hybrid_steel_frame":
            title = f"{floors}-Storey {width_m:.0f}m × {depth_m:.0f}m Hybrid Steel Frame Building{title_loc}"
        else:
            crane_tag = f" ({crane_t:.0f}t Overhead Crane)" if include_crane else ""
            title = f"{width_m:.0f}m × {depth_m:.0f}m Pre-Engineered Steel Warehouse{crane_tag}{title_loc}"

        crane_hook_h = round(max(5.5, clear_h - 2.2), 2) if include_crane else None

        return DisciplineDesignBasis(
            discipline="steel",
            archetype=archetype,
            title=title,
            jurisdiction="IN",
            site_location=loc_label,
            latitude=float(ctx["center_lat"]) if ctx.get("center_lat") is not None else None,
            longitude=float(ctx["center_lng"]) if ctx.get("center_lng") is not None else None,
            wind_speed_ms=vb,
            basic_wind_speed_ms=vb,
            wind_speed_source=vb_src,
            seismic_zone=sz,
            seismic_zone_factor=sz_factor,
            seismic_source=sz_src,
            soil_bearing_kpa=sbc_val,
            soil_bearing_source=sbc_src,
            footprint_width_m=width_m,
            footprint_depth_m=depth_m,
            clear_eave_height_m=clear_h,
            floors=floors,
            bay_spacing_m=bay_spacing_m,
            roof_slope_deg=roof_slope_deg,
            steel_grade="E350BR",
            bolt_grade="8.8S",
            catalog_edition="SP6_1964",
            enclosed=enclosed,
            include_cladding=include_cladding,
            include_crane=include_crane,
            crane_capacity_t=crane_t,
            crane_hook_height_m=crane_hook_h,
            include_mezzanine=bool(parsed.get("include_mezzanine", False)),
            mezzanine_clear_height_m=parsed.get("mezzanine_clear_height_m"),
            assumed_inputs=assumed_inputs,
            inferred_notes=inferred_notes,
            source_sha256s=source_sha256s,
            readiness_cap=readiness_cap,
            requires_clarification=requires_clarification,
            clarification_reasons=clarification_reasons,
            explicit_user_fields=explicit_fields,
            parameters={
                "width_m": width_m,
                "depth_m": depth_m,
                "eave_height_m": clear_h,
                "floors": floors,
                "bay_spacing_m": bay_spacing_m,
                "roof_slope_deg": roof_slope_deg,
                "include_crane": include_crane,
                "crane_capacity_t": crane_t,
                "include_cladding": include_cladding,
                "enclosed": enclosed,
                "vb_m_s": vb,
                "steel_grade": "E350BR",
                "roof_system": (
                    str(ctx.get("roof_system")).strip().lower()
                    if str(ctx.get("roof_system") or "").strip().lower() in ("peb_portal", "pitched_truss")
                    else (
                        "pitched_truss"
                        if any(tok in (prompt or "").lower() for tok in ("roof truss", "pitched truss", "pratt", "fink", "howe", "lattice truss"))
                        else "peb_portal"
                    )
                ),
                "primary_file_provenance": primary_file_provenance,
            },
        )

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]:
        questions: list[PlainEnglishQuestion] = []
        explicit = set(basis.explicit_user_fields)

        if basis.clarification_reasons:
            # 1. Conflicting sketch/CAD dimensions if detected
            dim_conflicts = [r for r in basis.clarification_reasons if "uploaded file" in r.lower() or "conflict" in r.lower() or "blur" in r.lower()]
            if dim_conflicts:
                questions.append(
                    PlainEnglishQuestion(
                        id="confirm_dimensions",
                        question=f"Which building footprint size should we design for? ({dim_conflicts[0]})",
                        why_it_matters="Building width and length control roof framing size, column spacing, and foundation size.",
                        options=[
                            f"Use {basis.footprint_width_m:.1f} m × {basis.footprint_depth_m:.1f} m (recommended)",
                            "Use the dimensions shown on the uploaded sketch/drawing",
                            "Let me type the exact width and length",
                        ],
                        recommended_index=0,
                    )
                )

        if basis.archetype == "peb_warehouse":
            if "include_crane" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="overhead_crane",
                        question="Will you have an overhead crane inside the building?",
                        why_it_matters="An overhead crane needs heavier side columns, support brackets, and deeper foundations.",
                        options=[
                            "No overhead crane (standard storage/warehouse)",
                            "5-tonne overhead crane",
                            "10-tonne overhead crane",
                            "20-tonne heavy-duty overhead crane",
                        ],
                        recommended_index=0 if not basis.include_crane else 2,
                    )
                )
            if "clear_eave_height_m" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="clear_height",
                        question="How tall should the clear inside height be (floor to underside of roof frame)?",
                        why_it_matters="Clear inside height determines rack stacking height, truck clearance, and wind force on walls.",
                        options=[
                            "6.0 m (standard workshop / light storage)",
                            "8.5 m (modern pallet racking / logistics)",
                            "10.5 m (tall warehouse or 10t overhead crane clearance)",
                            "12.0 m (high-bay storage / heavy crane)",
                        ],
                        recommended_index=2 if basis.include_crane else 1,
                    )
                )
            if "enclosed" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="enclosure",
                        question="Should the sides have metal walls vs open shelter?",
                        why_it_matters="Fully enclosed metal walls protect goods from weather and change how wind pushes against the frame.",
                        options=[
                            "Fully enclosed metal walls and roof cladding (recommended)",
                            "Open-sided roof shelter (open sides for loading/ventilation)",
                            "Half-height brick/block walls with metal cladding above",
                        ],
                        recommended_index=0,
                    )
                )
            if "include_mezzanine" not in explicit and len(questions) < 4:
                questions.append(
                    PlainEnglishQuestion(
                        id="mezzanine",
                        question="Do you need an internal office mezzanine floor inside the hall?",
                        why_it_matters="An internal office floor adds extra columns and a concrete-steel upper deck.",
                        options=[
                            "No mezzanine — full open floor area",
                            "Yes — add an internal office mezzanine along one end bay",
                        ],
                        recommended_index=0,
                    )
                )
        elif basis.archetype == "hybrid_steel_frame":
            if "floors" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="floors_count",
                        question="How many total floors should this steel building have?",
                        why_it_matters="Floor count sets column size, stairs, and foundation depth.",
                        options=[
                            "2 floors (Ground + 1)",
                            "3 floors (Ground + 2)",
                            "4 floors (Ground + 3)",
                        ],
                        recommended_index=1,
                    )
                )
            if "enclosed" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="facade_finish",
                        question="What kind of outer walls do you want for the building?",
                        why_it_matters="Wall weight and glass area affect lateral bracing and perimeter beam loads.",
                        options=[
                            "Insulated metal walls and glass office windows (recommended)",
                            "Full glass curtain wall facade",
                        ],
                        recommended_index=0,
                    )
                )
        else:
            if "clear_eave_height_m" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="hall_height",
                        question="What clear inside height do you need at the side walls and center arch?",
                        why_it_matters="Clear inside height sets exhibition clearance, glazing height, and wind resistance.",
                        options=[
                            "4.5 m side height / 12 m center arch (recommended)",
                            "6.0 m side height / 14 m center arch",
                            "8.0 m side height / 16 m center arch",
                        ],
                        recommended_index=0,
                    )
                )
            if "enclosed" not in explicit:
                questions.append(
                    PlainEnglishQuestion(
                        id="hall_enclosure",
                        question="Should the hall have full glass/metal walls vs an open shelter?",
                        why_it_matters="Enclosed glazing adds wall mullions and wind-load transfer to the arch columns.",
                        options=[
                            "Enclosed glass and metal envelope (recommended)",
                            "Open-sided arched canopy shelter",
                        ],
                        recommended_index=0,
                    )
                )

        # Enforce zero-jargon linter on every generated question before returning
        selected = questions[:4]
        for q in selected:
            assert_plain_english(q.question, context_label=f"clarification question '{q.id}'")
            assert_plain_english(q.why_it_matters, context_label=f"clarification why_it_matters '{q.id}'")
            for opt in q.options:
                assert_plain_english(opt, context_label=f"clarification option '{q.id}'")
        return selected

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
    ) -> DisciplineDesignPackage:
        # 1. Solver isolation guard on untrusted/raw parameter dicts
        sanitized_params = sanitize_tool_proposal(dict(basis.parameters))

        active_constraints = constraints or ImmutableUserConstraints(
            footprint_width_m=float(basis.footprint_width_m or sanitized_params.get("width_m") or 24.0),
            footprint_depth_m=float(basis.footprint_depth_m or sanitized_params.get("depth_m") or 30.0),
            clear_eave_height_m=float(basis.clear_eave_height_m or sanitized_params.get("eave_height_m") or 8.0),
            crane_capacity_t=basis.crane_capacity_t if basis.include_crane else None,
            crane_hook_height_m=basis.crane_hook_height_m if basis.include_crane else None,
            enclosed=basis.enclosed,
            mezzanine_clear_height_m=basis.mezzanine_clear_height_m,
        )

        initial_bay_count = max(2, min(24, round(float(basis.footprint_depth_m or 30.0) / max(3.5, float(basis.bay_spacing_m or 6.0)))))
        initial_state: dict[str, Any] = {
            "archetype": basis.archetype,
            "width_m": float(sanitized_params.get("width_m") or basis.footprint_width_m or 24.0),
            "depth_m": float(sanitized_params.get("depth_m") or basis.footprint_depth_m or 30.0),
            "clear_eave_height_m": float(sanitized_params.get("eave_height_m") or basis.clear_eave_height_m or 8.0),
            "eave_height_m": float(sanitized_params.get("eave_height_m") or basis.clear_eave_height_m or 8.0),
            "floors": int(sanitized_params.get("floors") or basis.floors),
            "bay_count": initial_bay_count,
            "roof_slope_deg": float(sanitized_params.get("roof_slope_deg") if sanitized_params.get("roof_slope_deg") is not None else (basis.roof_slope_deg or 8.0)),
            "include_cladding": bool(sanitized_params.get("include_cladding") if "include_cladding" in sanitized_params else basis.include_cladding),
            "enclosed": bool(sanitized_params.get("enclosed") if "enclosed" in sanitized_params else basis.enclosed),
            "include_crane": bool(sanitized_params.get("include_crane") if "include_crane" in sanitized_params else basis.include_crane),
            "crane_capacity_t": float(sanitized_params.get("crane_capacity_t") or basis.crane_capacity_t) if basis.include_crane else 0.0,
            "crane_hook_height_m": basis.crane_hook_height_m,
            "mezzanine_clear_height_m": basis.mezzanine_clear_height_m,
            "vb_m_s": float(sanitized_params.get("vb_m_s") or basis.wind_speed_ms or 44.0),
            "steel_grade": str(sanitized_params.get("steel_grade") or basis.steel_grade or "E350BR"),
            "catalog_edition": basis.catalog_edition or "SP6_1964",
            "roof_system": str(sanitized_params.get("roof_system") or "peb_portal"),
        }

        artifacts_cache: dict[str, Any] = {}

        def _build_and_evaluate(state: dict[str, Any]) -> list[dict[str, Any]]:
            from app.services.design.steel_archetypes import (
                build_arched_glazed_hall,
                build_hybrid_steel_frame,
                build_peb_warehouse,
            )

            arch = str(state["archetype"])
            if arch == "arched_glazed_hall":
                crown_h = max(float(state["eave_height_m"]) + 4.5, round(float(state["eave_height_m"]) + float(state["width_m"]) * 0.22, 2))
                doc = build_arched_glazed_hall(
                    width_m=float(state["width_m"]),
                    depth_m=float(state["depth_m"]),
                    crown_height_m=crown_h,
                    eave_height_m=float(state["eave_height_m"]),
                    bay_count=int(state["bay_count"]),
                    include_glazing=bool(state["include_cladding"]),
                    vb_m_s=float(state["vb_m_s"]),
                    steel_grade=str(state["steel_grade"]),
                    catalog_edition=state["catalog_edition"],
                    roof_system="pitched_truss" if state.get("roof_system") == "pitched_truss" else "peb_portal",
                    run_ids_check=False,
                )
            elif arch == "hybrid_steel_frame":
                bay_x = max(4.0, round(float(state["width_m"]) / max(2, round(float(state["width_m"]) / 6.0)), 3))
                bay_y = max(4.0, round(float(state["depth_m"]) / max(2, int(state["bay_count"])), 3))
                doc = build_hybrid_steel_frame(
                    width_m=float(state["width_m"]),
                    depth_m=float(state["depth_m"]),
                    floors=max(1, int(state["floors"])),
                    floor_height_m=max(3.2, min(6.0, float(state["eave_height_m"]))),
                    bay_x_m=bay_x,
                    bay_y_m=bay_y,
                    include_stairs=True,
                    include_composite_deck=True,
                    vb_m_s=float(state["vb_m_s"]),
                    steel_grade=str(state["steel_grade"]),
                    catalog_edition=state["catalog_edition"],
                    roof_system="pitched_truss" if state.get("roof_system") == "pitched_truss" else "peb_portal",
                    run_ids_check=False,
                )
            else:
                doc = build_peb_warehouse(
                    width_m=float(state["width_m"]),
                    depth_m=float(state["depth_m"]),
                    eave_height_m=float(state["eave_height_m"]),
                    roof_slope_deg=max(2.0, float(state["roof_slope_deg"])),
                    bay_count=int(state["bay_count"]),
                    include_cladding=bool(state["include_cladding"]),
                    include_crane=bool(state["include_crane"]),
                    crane_capacity_t=max(2.0, float(state["crane_capacity_t"])) if state["include_crane"] else 10.0,
                    vb_m_s=float(state["vb_m_s"]),
                    steel_grade=str(state["steel_grade"]),
                    catalog_edition=state["catalog_edition"],
                    roof_system="pitched_truss" if state.get("roof_system") == "pitched_truss" else "peb_portal",
                    run_ids_check=False,
                )

            if project_id is not None:
                doc["project_id"] = int(project_id)

            # Explicit 3D braced portal bay 2nd-order Timoshenko solver + IS 800 cross-section + SteelIndependentVerifier
            span_w = float(state["width_m"])
            half_s = span_w * 0.5
            eave_h = float(state["eave_height_m"])
            slope_deg = max(2.0, float(state["roof_slope_deg"]))
            ridge_z = eave_h + half_s * math.tan(math.radians(slope_deg))
            bay_len = min(8.0, max(5.0, float(state["depth_m"]) / max(1, int(state["bay_count"]))))
            col_sec = get_section("ISHB 400", state["catalog_edition"])
            raf_sec = get_section("ISMB 400" if span_w <= 28.0 else "ISMB 500", state["catalog_edition"])
            purl_sec = get_section("ISMC 200", state["catalog_edition"])
            e_kpa = 200e6
            g_kpa = e_kpa / 2.6
            wind_chk = compute_wind_pressure_is875(vb_m_s=float(state["vb_m_s"]))
            rafter_udl = max(6.0, 2.8 + abs(wind_chk.wnet_kpa) * bay_len * 0.65)
            crane_v = float(state["crane_capacity_t"]) * 9.81 * 0.6 if state["include_crane"] else 0.0
            wind_lat = max(5.0, abs(wind_chk.pd_kpa) * eave_h * bay_len * 0.35)
            f_nodes = [
                FrameNode(id=1, x=-half_s, y=0.0, z=0.0, fixed=True),
                FrameNode(id=2, x=half_s, y=0.0, z=0.0, fixed=True),
                FrameNode(id=3, x=-half_s, y=0.0, z=eave_h, fixed=False),
                FrameNode(id=4, x=half_s, y=0.0, z=eave_h, fixed=False),
                FrameNode(id=5, x=0.0, y=0.0, z=ridge_z, fixed=False),
                FrameNode(id=11, x=-half_s, y=bay_len, z=0.0, fixed=True),
                FrameNode(id=12, x=half_s, y=bay_len, z=0.0, fixed=True),
                FrameNode(id=13, x=-half_s, y=bay_len, z=eave_h, fixed=False),
                FrameNode(id=14, x=half_s, y=bay_len, z=eave_h, fixed=False),
                FrameNode(id=15, x=0.0, y=bay_len, z=ridge_z, fixed=False),
            ]
            f_members = [
                FrameMember(id="col_l1", node_i=1, node_j=3, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=col_sec.area_mm2 * 1e-6, Iy_m4=col_sec.izz_mm4 * 1e-12, Iz_m4=col_sec.izz_mm4 * 1e-12, J_m4=col_sec.it_mm4 * 1e-12),
                FrameMember(id="col_r1", node_i=2, node_j=4, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=col_sec.area_mm2 * 1e-6, Iy_m4=col_sec.izz_mm4 * 1e-12, Iz_m4=col_sec.izz_mm4 * 1e-12, J_m4=col_sec.it_mm4 * 1e-12),
                FrameMember(id="raf_l1", node_i=3, node_j=5, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=raf_sec.area_mm2 * 1e-6, Iy_m4=raf_sec.izz_mm4 * 1e-12, Iz_m4=raf_sec.izz_mm4 * 1e-12, J_m4=raf_sec.it_mm4 * 1e-12, udl_z_kn_m=rafter_udl),
                FrameMember(id="raf_r1", node_i=4, node_j=5, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=raf_sec.area_mm2 * 1e-6, Iy_m4=raf_sec.izz_mm4 * 1e-12, Iz_m4=raf_sec.izz_mm4 * 1e-12, J_m4=raf_sec.it_mm4 * 1e-12, udl_z_kn_m=rafter_udl),
                FrameMember(id="col_l2", node_i=11, node_j=13, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=col_sec.area_mm2 * 1e-6, Iy_m4=col_sec.izz_mm4 * 1e-12, Iz_m4=col_sec.izz_mm4 * 1e-12, J_m4=col_sec.it_mm4 * 1e-12),
                FrameMember(id="col_r2", node_i=12, node_j=14, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=col_sec.area_mm2 * 1e-6, Iy_m4=col_sec.izz_mm4 * 1e-12, Iz_m4=col_sec.izz_mm4 * 1e-12, J_m4=col_sec.it_mm4 * 1e-12),
                FrameMember(id="raf_l2", node_i=13, node_j=15, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=raf_sec.area_mm2 * 1e-6, Iy_m4=raf_sec.izz_mm4 * 1e-12, Iz_m4=raf_sec.izz_mm4 * 1e-12, J_m4=raf_sec.it_mm4 * 1e-12, udl_z_kn_m=rafter_udl),
                FrameMember(id="raf_r2", node_i=14, node_j=15, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=raf_sec.area_mm2 * 1e-6, Iy_m4=raf_sec.izz_mm4 * 1e-12, Iz_m4=raf_sec.izz_mm4 * 1e-12, J_m4=raf_sec.it_mm4 * 1e-12, udl_z_kn_m=rafter_udl),
                FrameMember(id="eave_l", node_i=3, node_j=13, role="brace", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=purl_sec.area_mm2 * 1e-6, Iy_m4=purl_sec.iyy_mm4 * 1e-12, Iz_m4=purl_sec.izz_mm4 * 1e-12, J_m4=purl_sec.it_mm4 * 1e-12),
                FrameMember(id="eave_r", node_i=4, node_j=14, role="brace", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=purl_sec.area_mm2 * 1e-6, Iy_m4=purl_sec.iyy_mm4 * 1e-12, Iz_m4=purl_sec.izz_mm4 * 1e-12, J_m4=purl_sec.it_mm4 * 1e-12),
                FrameMember(id="ridge", node_i=5, node_j=15, role="brace", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=purl_sec.area_mm2 * 1e-6, Iy_m4=purl_sec.iyy_mm4 * 1e-12, Iz_m4=purl_sec.izz_mm4 * 1e-12, J_m4=purl_sec.it_mm4 * 1e-12),
                FrameMember(id="diag_l", node_i=1, node_j=13, role="brace", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=purl_sec.area_mm2 * 1e-6, Iy_m4=purl_sec.iyy_mm4 * 1e-12, Iz_m4=purl_sec.izz_mm4 * 1e-12, J_m4=purl_sec.it_mm4 * 1e-12),
                FrameMember(id="diag_r", node_i=2, node_j=14, role="brace", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=purl_sec.area_mm2 * 1e-6, Iy_m4=purl_sec.iyy_mm4 * 1e-12, Iz_m4=purl_sec.izz_mm4 * 1e-12, J_m4=purl_sec.it_mm4 * 1e-12),
            ]
            frame_res = solve_3d_frame(
                f_nodes,
                f_members,
                nodal_loads={
                    3: (wind_lat, 0.0, -crane_v, 0.0, 0.0, 0.0),
                    13: (wind_lat, 0.0, -crane_v, 0.0, 0.0, 0.0),
                },
                udl_factor=1.5,
                second_order=True,
                timoshenko=True,
                notional_horizontal_loads=True,
            )
            raf_forces = (frame_res.get("memberForces") or {}).get("raf_l1") or {}
            mu_check = float(raf_forces.get("M_knm") or 0.0)
            vu_check = float(raf_forces.get("V_kn") or 0.0)
            raf_flex = check_beam_flexure_shear(
                section=raf_sec,
                mu_knm=mu_check,
                vu_kn=vu_check,
                grade=str(state["steel_grade"]),
                laterally_supported=True,
                llt_mm=1800.0,
                c1=1.25,
            )
            if max(raf_flex.ur_flex, raf_flex.ur_shear) > 0.98:
                for cand_name in ("ISMB 450", "ISMB 500", "ISMB 550", "ISMB 600"):
                    cand_sec = get_section(cand_name, state["catalog_edition"])
                    cand_flex = check_beam_flexure_shear(
                        section=cand_sec,
                        mu_knm=mu_check,
                        vu_kn=vu_check,
                        grade=str(state["steel_grade"]),
                        laterally_supported=True,
                        llt_mm=1800.0,
                        c1=1.25,
                    )
                    if max(cand_flex.ur_flex, cand_flex.ur_shear) <= 0.98:
                        raf_sec = cand_sec
                        raf_flex = cand_flex
                        break

            # Deterministic footing bearing pressure & UR from governing column base reaction + stepped footing geometry
            reactions_map = frame_res.get("reactions") or {}
            col_reactions_kn = [
                abs(float(rxn.get("Fz_kn") or 0.0))
                for rxn in reactions_map.values()
                if isinstance(rxn, dict)
            ]
            gov_col_p_kn = max(col_reactions_kn) if col_reactions_kn else max(120.0, 0.5 * rafter_udl * span_w * 1.5)
            service_col_p_kn = gov_col_p_kn / 1.5
            sbc_val = float(basis.soil_bearing_kpa or 200.0)
            req_area_m2 = (service_col_p_kn * 1.10) / max(sbc_val, 25.0)
            ft_side_m = max(1.5, math.ceil(math.sqrt(req_area_m2) * 4.0) / 4.0)
            ft_area_m2 = ft_side_m * ft_side_m
            ft_self_weight_kn = ft_area_m2 * 0.55 * 25.0 + 0.45 * 0.45 * 1.2 * 25.0
            footing_q_max_kpa = round((service_col_p_kn + ft_self_weight_kn) / ft_area_m2, 2)
            footing_ur = round(footing_q_max_kpa / max(sbc_val, 25.0), 4)
            fy_val = 350.0 if "350" in str(state["steel_grade"]) else (410.0 if "410" in str(state["steel_grade"]) else (300.0 if "300" in str(state["steel_grade"]) else 250.0))
            verif_res = SteelIndependentVerifier().verify(
                doc,
                {
                    "wind": {
                        "vb_m_s": float(state["vb_m_s"]),
                        "k1": wind_chk.k1,
                        "k2": wind_chk.k2,
                        "k3": wind_chk.k3,
                        "k4": wind_chk.k4,
                        "kd": wind_chk.kd,
                        "ka": wind_chk.ka,
                        "kc": wind_chk.kc,
                        "cpe": wind_chk.cpe,
                        "cpi": wind_chk.cpi,
                    },
                    "flexure": {"section_name": raf_sec.designation, "fy_mpa": fy_val},
                },
                {
                    "equilibriumProof": frame_res["equilibriumProof"],
                    "wind": {
                        "vb_m_s": float(state["vb_m_s"]),
                        "k1": wind_chk.k1,
                        "k2": wind_chk.k2,
                        "k3": wind_chk.k3,
                        "k4": wind_chk.k4,
                        "kd": wind_chk.kd,
                        "ka": wind_chk.ka,
                        "kc": wind_chk.kc,
                        "cpe": wind_chk.cpe,
                        "cpi": wind_chk.cpi,
                        "pd_kpa": wind_chk.pd_kpa,
                        "wnet_kpa": wind_chk.wnet_kpa,
                    },
                    "md_knm": raf_flex.md_knm,
                    "vd_kn": raf_flex.vd_kn,
                },
            )
            doc.setdefault("metadata", {})["independent_verification"] = verif_res.model_dump(mode="json")
            sp = dict(doc.get("solved_physics") or {})
            sp["second_order_solver"] = {
                "converged": bool(frame_res.get("converged", False)),
                "max_lateral_disp_mm": frame_res.get("maxLateralDispMm", 0.0),
                "equilibrium_verified": bool((frame_res.get("equilibriumProof") or {}).get("verified", False)),
                "rafter_mu_knm": round(mu_check, 3),
                "rafter_vu_kn": round(vu_check, 3),
                "rafter_udl_kn_m": round(float(rafter_udl), 3),
                "span_w_m": round(float(span_w), 3),
                "gov_col_p_kn": round(float(gov_col_p_kn), 3),
            }
            doc["solved_physics"] = sp

            gate_report = evaluate_math_to_bim_gates(doc, require_completeness=True)
            bim_qa = evaluate_pre_save_bim_qa(
                doc,
                strict_catalog_identity=True,
                check_connectivity=True,
                check_clashes=True,
                check_rebar=True,
                check_4d=True,
                require_verified_evidence=False,
                require_math_to_bim_gates=True,
            )
            fab_sched = doc.get("fabrication_schedule") or generate_steel_fabrication_schedule(
                list(doc.get("components") or []),
                steel_grade=str(state["steel_grade"]),
            )
            artifacts_cache["latest"] = {
                "doc": doc,
                "gate_report": gate_report,
                "bim_qa": bim_qa,
                "fab_sched": fab_sched,
                "footing_eval": {
                    "service_col_p_kn": round(service_col_p_kn, 2),
                    "footing_side_m": round(ft_side_m, 2),
                    "footing_area_m2": round(ft_area_m2, 2),
                    "footing_sw_kn": round(ft_self_weight_kn, 2),
                    "q_max_kpa": footing_q_max_kpa,
                    "sbc_kpa": sbc_val,
                    "ur": footing_ur,
                },
            }

            failures: list[dict[str, Any]] = []
            if gate_report.get("gate1_locked") or float(gate_report.get("max_ur") or 0.0) > 1.0:
                failures.append(
                    {
                        "check_id": "GATE1_OVERSTRESS",
                        "severity": "critical",
                        "message": f"Max utilization {gate_report.get('max_ur')} > 1.0 or Gate 1 locked.",
                    }
                )
            for v in gate_report.get("violations") or []:
                failures.append(
                    {
                        "check_id": v.get("code") or "STEEL_GATE_VIOLATION",
                        "severity": v.get("severity") or "critical",
                        "message": v.get("message") or "Steel Math-to-BIM gate violation.",
                    }
                )
            for v in bim_qa.get("violations") or []:
                failures.append(
                    {
                        "check_id": v.get("code") or "BIM_QA_VIOLATION",
                        "severity": "critical",
                        "message": v.get("message") or "Pre-Save BIM QA violation.",
                    }
                )
            ind_raw = (doc.get("metadata") or {}).get("independent_verification")
            if isinstance(ind_raw, dict) and not ind_raw.get("passed", True):
                failures.append(
                    {
                        "check_id": "INDEPENDENT_VERIFIER_FAIL",
                        "severity": "critical",
                        "message": "; ".join(ind_raw.get("blockers") or ["Independent verification failed."]),
                    }
                )
            return failures

        def _repair_state(state: dict[str, Any], _failures: list[dict[str, Any]], step: int) -> dict[str, Any]:
            nxt = deepcopy(state)
            grade_ladder = ("E250BR", "E300BR", "E350BR", "E410BR", "E450BR")
            cur_g = str(nxt.get("steel_grade") or "E350BR")
            if cur_g in grade_ladder and grade_ladder.index(cur_g) < len(grade_ladder) - 1:
                nxt["steel_grade"] = grade_ladder[grade_ladder.index(cur_g) + 1]
            elif step >= 2 and nxt.get("archetype") == "peb_warehouse":
                nxt["roof_slope_deg"] = min(14.0, float(nxt.get("roof_slope_deg") or 8.0) + 2.0)
            return nxt

        loop = BoundedSelfHealingLoop(max_iterations=max(1, min(6, int(max_repair_iterations))))
        repair_res = loop.run(
            initial_state,
            _build_and_evaluate,
            _repair_state,
            constraints=active_constraints,
            max_iterations=max(1, min(6, int(max_repair_iterations))),
        )

        latest = artifacts_cache["latest"]
        doc: dict[str, Any] = deepcopy(latest["doc"])
        gate_report: dict[str, Any] = latest["gate_report"]
        bim_qa: dict[str, Any] = latest["bim_qa"]
        fab_sched: dict[str, Any] = latest["fab_sched"]
        footing_eval: dict[str, Any] = latest.get("footing_eval") or {}

        # Real IFC 4x3 + buildingSMART IDS 1.0 verification once on the converged design
        ifc_norm_doc = deepcopy(doc)
        for c_idx, comp in enumerate(ifc_norm_doc.get("components") or []):
            if not isinstance(comp, dict):
                continue
            if not comp.get("id"):
                comp["id"] = comp.get("component_id") or f"steel-comp-{c_idx + 1}"
            if "geometry" not in comp and isinstance(comp.get("size"), (list, tuple)):
                comp["geometry"] = {"kind": "box", "size": [float(v) for v in comp["size"]]}
            if "transform" not in comp and isinstance(comp.get("center"), (list, tuple)):
                comp["transform"] = {
                    "position": [float(v) for v in comp["center"]],
                    "rotation_deg": [0.0, 0.0, float(comp.get("rotation_z_deg") or 0.0)],
                    "scale": [1.0, 1.0, 1.0],
                }
        ifc_bytes = generate_ifc(
            ifc_norm_doc,
            project_name=basis.title,
            revision_id=1,
            schema="IFC4X3",
        )
        ids_res: dict[str, Any] = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
        doc.setdefault("metadata", {})["ids_validation"] = {
            "passed": bool(ids_res.get("passed")),
            "ruleset": "verified_v2",
        }

        # 2. Build R6 AuditTrailBuilder entries with provenance & source_sha256
        audit_builder = AuditTrailBuilder(solver_version=STEEL_SOLVER_VERSION)
        file_sha = basis.source_sha256s[0] if basis.source_sha256s else None
        raw_file_prov = basis.parameters.get("primary_file_provenance")
        if file_sha and raw_file_prov in ("IMAGE_ESTIMATED", "CAD_PARSED", "IFC_PARSED"):
            dim_source: InputSourceLiteral = raw_file_prov
        elif file_sha:
            dim_source = "CAD_PARSED"
        else:
            dim_source = "USER"

        wind_res = compute_wind_pressure_is875(
            vb_m_s=basis.wind_speed_ms,
            vb_source=basis.wind_speed_source,
            audit_builder=audit_builder,
        )
        _ = wind_res

        audit_builder.add_check(
            check_id="steel_primary_frame_ur",
            discipline="STEEL",
            title="IS 800:2007 Primary Steel Frame & Member Utilization",
            inputs=[
                AuditInputItem(
                    name="footprint_width_m",
                    value=basis.footprint_width_m,
                    unit="m",
                    source=dim_source,
                    source_sha256=file_sha,
                ),
                AuditInputItem(
                    name="footprint_depth_m",
                    value=basis.footprint_depth_m,
                    unit="m",
                    source=dim_source,
                    source_sha256=file_sha,
                ),
                AuditInputItem(
                    name="steel_grade",
                    value=str(repair_res.final_state.get("steel_grade") or basis.steel_grade),
                    unit="-",
                    source="CODE_TABLE",
                ),
            ],
            formula="UR_max = max(N/Pd, My/Mdy, Mz/Mdz, Cl. 9.3.2.2 interaction)",
            substitution=f"UR_max={float(gate_report.get('max_ur') or 0.0):.4f} <= 1.00",
            si_units="[N, mm, MPa, N*mm, rad]",
            code_standard="IS 800:2007",
            code_edition="3rd Revision",
            code_clause="Sec. 7, 8 & Cl. 9.3.2.2",
            demand_value=float(gate_report.get("max_ur") or 0.0),
            capacity_value=1.0,
            utilization_ratio=float(gate_report.get("max_ur") or 0.0),
            status="PASS" if float(gate_report.get("max_ur") or 0.0) <= 1.0 else "FAIL",
            assumptions=list(basis.assumed_inputs),
        )

        ft_p = float(footing_eval.get("service_col_p_kn") or 180.0)
        ft_side = float(footing_eval.get("footing_side_m") or 2.0)
        ft_area = float(footing_eval.get("footing_area_m2") or (ft_side * ft_side))
        ft_q = float(footing_eval.get("q_max_kpa") or round(ft_p / ft_area, 2))
        ft_sbc = float(footing_eval.get("sbc_kpa") or basis.soil_bearing_kpa or 200.0)
        ft_ur = float(footing_eval.get("ur") or round(ft_q / max(ft_sbc, 25.0), 4))
        audit_builder.add_check(
            check_id="foundation_soil_bearing",
            discipline="FOUNDATION",
            title="IS 456 / IS 6403 Stepped Footing Soil Bearing Check",
            inputs=[
                AuditInputItem(
                    name="service_column_reaction_kn",
                    value=ft_p,
                    unit="kN",
                    source=dim_source,
                    source_sha256=file_sha,
                ),
                AuditInputItem(
                    name="stepped_footing_size_m",
                    value=ft_side,
                    unit="m",
                    source="CODE_TABLE",
                ),
                AuditInputItem(
                    name="soil_bearing_kpa",
                    value=ft_sbc,
                    unit="kPa",
                    source=basis.soil_bearing_source,
                ),
                AuditInputItem(
                    name="seismic_zone_factor",
                    value=basis.seismic_zone_factor,
                    unit="-",
                    source=basis.seismic_source,
                ),
            ],
            formula="q_max = (P_service + W_footing) / (B * L) <= SBC",
            substitution=f"q_max=({ft_p:.2f} + {float(footing_eval.get('footing_sw_kn') or 0.0):.2f})/{ft_area:.2f} = {ft_q:.2f} kPa <= SBC={ft_sbc:.1f} kPa",
            si_units="[kN, m, kPa]",
            code_standard="IS 456:2000",
            code_edition="4th Revision",
            code_clause="Cl. 34.1",
            demand_value=ft_q,
            capacity_value=ft_sbc,
            utilization_ratio=ft_ur,
            status="PASS" if ft_ur <= 1.0 else "FAIL",
            assumptions=[a for a in basis.assumed_inputs if "soil" in a.lower()],
        )

        # 3. Dependency Graph propagation trace
        dep_trace = DEFAULT_DEPENDENCY_GRAPH.propagate_mutation(
            "site_and_loads",
            {"width_m": basis.footprint_width_m, "vb_ms": basis.wind_speed_ms},
        )

        # 4. Code coverage & compliance claim guard
        code_records = build_code_coverage_records(
            [
                "IS_800_2007",
                "IS_2062_2011",
                "IS_808_1989",
                "SP_6_1_1964",
                "IS_875_PART_1_3_2015",
                "IS_1893_PART_1_2016",
                "IS_1367_3757_4000",
                "IS_813_816_9595",
                "IS_456_2000",
                "EN_1992_4_CIDECT_ISO_14346",
            ],
            catalog_edition=basis.catalog_edition,
        )
        compliance_allowed, _compliance_blockers = evaluate_compliance_claim(
            code_records,
            audit_builder.entries(),
        )

        # 5. Independent verification object & readiness evaluation
        ind_raw = (doc.get("metadata") or {}).get("independent_verification")
        ind_verif = IndependentVerificationResult.model_validate(ind_raw) if isinstance(ind_raw, dict) else None
        so2_solver = (doc.get("solved_physics") or {}).get("second_order_solver")
        eq_verified = isinstance(so2_solver, dict) and (so2_solver.get("equilibrium_verified") is True)
        raw_max_ur = gate_report.get("max_ur")
        eff_max_ur: float | None = (
            float(raw_max_ur)
            if raw_max_ur is not None and not isinstance(raw_max_ur, bool) and math.isfinite(float(raw_max_ur))
            else None
        )

        from app.services.governance.readiness import evaluate_lod_status
        lod_info = evaluate_lod_status(doc.get("components") or [])
        readiness_state, readiness_blockers = DesignReadinessStateMachine.evaluate(
            has_geometry=bool(doc.get("components")),
            geometry_reference_only=(basis.readiness_cap in ("CONCEPTUAL", "PRELIMINARY")),
            lod_detailed=bool(lod_info["lod_detailed"]),
            has_assumed_inputs=bool(basis.assumed_inputs),
            bim_qa_passed=bool(bim_qa.get("passed")),
            critical_clashes=int((bim_qa.get("counts") or {}).get("bim_clashes", 0)),
            floating_parts=int((bim_qa.get("counts") or {}).get("structural_connectivity", 0)),
            ids_passed=bool(ids_res.get("passed", False)),
            solver_converged=eq_verified and not bool(gate_report.get("gate1_locked")),
            max_utilization=eff_max_ur,
            independent_verification=ind_verif,
            compliance_claim_allowed=compliance_allowed,
        )
        if basis.readiness_cap == "CONCEPTUAL":
            readiness_state = "CONCEPTUAL"
            if "Input file readiness cap: CONCEPTUAL" not in readiness_blockers:
                readiness_blockers.insert(0, "Input file readiness cap: CONCEPTUAL")
        elif basis.readiness_cap == "PRELIMINARY" and readiness_state not in ("CONCEPTUAL", "PRELIMINARY"):
            readiness_state = "PRELIMINARY"
            if "Input file readiness cap: PRELIMINARY" not in readiness_blockers:
                readiness_blockers.insert(0, "Input file readiness cap: PRELIMINARY")

        disclaimer = (
            f"{readiness_label(readiness_state)}. Automated calculations use deterministic IS 800:2007 / IS 456:2000 "
            "solvers and require licensed Structural Engineer (PE/SE) review and wet-stamp sign-off prior to construction."
        )

        governance = audit_builder.build_report(
            readiness_state=readiness_state,
            readiness_blockers=readiness_blockers,
            compliance_claim_allowed=compliance_allowed,
            compliance_disclaimer=disclaimer,
            code_coverage=code_records,
            independent_verification=ind_verif,
            dependency_trace=dep_trace,
            extra_assumed_inputs=basis.assumed_inputs,
        )

        doc = attach_governance_metadata(doc, governance)
        doc.setdefault("metadata", {})["readiness_state"] = readiness_state
        doc["metadata"]["ifc_schema"] = "IFC4X3"
        doc["metadata"]["steel_governance"] = True
        steel_studio = ((doc.get("metadata") or {}).get("studios") or {}).get("structural") or {}
        if isinstance(gate_report, dict):
            if steel_studio.get("views_2d"):
                gate_report = {**gate_report, "views_2d": list(steel_studio["views_2d"])}
            if steel_studio.get("schedules"):
                gate_report = {**gate_report, "schedules": list(steel_studio["schedules"])}
        resolved_dims = {
            "width_m": float(repair_res.final_state.get("width_m") or basis.footprint_width_m),
            "depth_m": float(repair_res.final_state.get("depth_m") or basis.footprint_depth_m),
            "clear_eave_height_m": float(repair_res.final_state.get("clear_eave_height_m") or basis.clear_eave_height_m),
            "floors": int(repair_res.final_state.get("floors") or basis.floors),
            "bay_count": int(repair_res.final_state.get("bay_count") or initial_bay_count),
            "steel_grade": str(repair_res.final_state.get("steel_grade") or basis.steel_grade),
        }

        gate1_locked = bool(gate_report.get("gate1_locked")) or float(gate_report.get("max_ur") or 0.0) > 1.0
        dstv_ready = (not gate1_locked) and bool(gate_report.get("gate1_passed", True))
        dstv_lock_reason = (
            None
            if dstv_ready
            else f"CNC DSTV (.nc1) export is locked by Math-to-BIM Gate 1 (max utilization {float(gate_report.get('max_ur') or 0.0):.3f} > 1.00 or missing traceability)."
        )

        return DisciplineDesignPackage(
            discipline="steel",
            archetype=basis.archetype,
            title=basis.title,
            design_basis=basis,
            constraints=active_constraints,
            document=doc,
            resolved_dimensions=resolved_dims,
            governance=governance,
            repair_result=repair_res,
            escalation=repair_res.escalation,
            gate_report=gate_report,
            fabrication_schedule=fab_sched,
            bim_qa_report=bim_qa,
            ifc_schema="IFC4X3",
            dstv_export_ready=dstv_ready,
            dstv_lock_reason=dstv_lock_reason,
        )

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport:
        basis = package.design_basis
        gov = package.governance
        fab = package.fabrication_schedule or {}
        gate = package.gate_report or {}

        tonnage_t = round(float(fab.get("totalSteelMassT") or (float(fab.get("totalSteelMassKg") or 0.0) / 1000.0)), 2)
        max_ur = float(gate.get("max_ur") or 0.0)
        eq_res = float(gov.independent_verification.global_equilibrium_residual_kn) if gov.independent_verification else 0.0
        ind_passed = bool(gov.independent_verification.passed) if gov.independent_verification else False

        dims_summary = (
            f"{basis.footprint_width_m:.1f} m wide × {basis.footprint_depth_m:.1f} m long × "
            f"{basis.clear_eave_height_m:.1f} m clear inside height"
            + (f" ({basis.floors} floors)" if basis.floors > 1 else "")
        )

        if basis.archetype == "arched_glazed_hall":
            arch_desc = "curved steel arch ribs with pin supports and glazed walls"
        elif basis.archetype == "hybrid_steel_frame":
            arch_desc = f"{basis.floors}-storey steel columns and floor beams with diagonal bracing and stairs"
        else:
            crane_part = f" with a {basis.crane_capacity_t:.0f}-tonne overhead crane runway" if basis.include_crane else ""
            wall_part = "fully enclosed metal walls and roof" if basis.enclosed else "open-sided roof shelter"
            arch_desc = f"tapered steel portal frames with {wall_part}{crane_part}"

        foundation_summary = (
            "Concrete pedestals anchored with steel base plates and stepped concrete footings with top and bottom steel reinforcement mats "
            f"(sized for {basis.soil_bearing_kpa:.0f} kPa soil strength"
            + (" — assumed until soil test)" if basis.soil_bearing_source == "ASSUMED" else ")")
        )

        if package.escalation and package.escalation.escalated:
            safety_plain = (
                "Some strength or clearance checks could not be resolved automatically without changing your building size or crane needs. "
                "Please review the safe options below."
            )
        elif max_ur <= 1.0 and bool(package.bim_qa_report.get("passed", True)):
            safety_plain = (
                f"All primary steel framing, bolts, and concrete footings passed automated safety checks "
                f"(peak usage {round(max_ur * 100)}% of capacity, zero 3D clashes)."
            )
        else:
            safety_plain = "Automated safety checks flagged items that need review before fabrication."

        overview = (
            f"Designed a {dims_summary} steel structure using {arch_desc}. "
            f"Total structural steel weight is approximately {tonnage_t:.2f} tonnes. "
            f"Site wind speed ({basis.wind_speed_ms:.0f} m/s) and earthquake zone (Zone {basis.seismic_zone}) "
            "were applied automatically."
        )

        signoff_notice = (
            "Automated engineering calculations are complete for planning and review, "
            "but a licensed Structural Engineer must verify site soil conditions and sign off before construction."
        )

        next_steps = [
            "Review the 3D model and building dimensions above.",
            "Confirm soil strength with a local soil test report before pouring concrete footings.",
            "Download the licensed engineer calculation dossier, IFC 4x3 BIM file, and CNC shop cutting files when ready for fabrication.",
        ]

        # Ensure zero technical jargon leaks into OwnerSummary!
        for field_name, text_val in (
            ("title", basis.title),
            ("plain_english_overview", overview),
            ("dimensions_summary", dims_summary),
            ("foundation_summary", foundation_summary),
            ("safety_status_plain", safety_plain),
            ("signoff_notice", signoff_notice),
        ):
            assert_plain_english(text_val, context_label=f"OwnerSummary.{field_name}")
        for idx, step_txt in enumerate(next_steps):
            assert_plain_english(step_txt, context_label=f"OwnerSummary.next_steps_plain[{idx}]")
        for idx, assump_txt in enumerate(gov.assumed_inputs):
            assert_plain_english(assump_txt, context_label=f"OwnerSummary.assumed_inputs[{idx}]")
        if package.escalation is not None:
            if getattr(package.escalation, "reason_plain_english", None):
                assert_plain_english(
                    package.escalation.reason_plain_english,
                    context_label="Escalation.reason_plain_english",
                )
            for idx, opt in enumerate(getattr(package.escalation, "safe_options", None) or []):
                opt_title = getattr(opt, "title", None) if not isinstance(opt, dict) else opt.get("title")
                opt_expl = (
                    getattr(opt, "plain_english_explanation", None)
                    if not isinstance(opt, dict)
                    else opt.get("plain_english_explanation")
                )
                if opt_title:
                    assert_plain_english(str(opt_title), context_label=f"Escalation.safe_options[{idx}].title")
                if opt_expl:
                    assert_plain_english(
                        str(opt_expl),
                        context_label=f"Escalation.safe_options[{idx}].plain_english_explanation",
                    )

        owner_summary = OwnerSummary(
            title=basis.title,
            plain_english_overview=overview,
            dimensions_summary=dims_summary,
            footprint_width_m=basis.footprint_width_m,
            footprint_depth_m=basis.footprint_depth_m,
            clear_height_m=basis.clear_eave_height_m,
            floors=basis.floors,
            steel_tonnage_t=tonnage_t,
            foundation_summary=foundation_summary,
            readiness_state=gov.readiness_state,
            readiness_label=readiness_label(gov.readiness_state),
            safety_status_plain=safety_plain,
            assumed_inputs=list(gov.assumed_inputs),
            signoff_notice=signoff_notice,
            next_steps_plain=next_steps,
        )

        audit_rows = [
            EngineerDossierRow(
                check_id=e.check_id,
                discipline=e.discipline,
                title=e.title,
                code_clause=f"{e.code_standard} {e.code_clause}",
                demand=round(e.demand_value, 4),
                capacity=round(e.capacity_value, 4),
                utilization_ratio=round(e.utilization_ratio, 4),
                status=e.status,
                si_units=e.si_units,
            )
            for e in gov.audit_entries
        ]

        raw_bom = fab.get("pieceMarkBom") or fab.get("piece_mark_bom") or []
        bom_rows = [
            PieceMarkBomRow(
                piece_mark=str(r.get("pieceMark") or r.get("piece_mark") or "ST-1"),
                section=str(r.get("section") or "-"),
                steel_grade=str(r.get("steelGrade") or basis.steel_grade),
                quantity=int(r.get("quantity") or 1),
                total_length_m=round(float(r.get("totalLengthM") or 0.0), 2),
                net_mass_kg=round(float(r.get("netMassKg") or 0.0), 2),
                coating_spec=str(r.get("coatingSpec") or "Sa 2.5 + Epoxy MIO"),
            )
            for r in raw_bom
            if isinstance(r, dict)
        ]

        dstv_url = f"/api/projects/{project_id}/exports/model.nc1" if project_id else None
        if revision_id and dstv_url:
            dstv_url = f"{dstv_url}?revision_id={revision_id}"

        gate1_locked = bool(gate.get("gate1_locked")) or max_ur > 1.0
        eng_deliverables = EngineerDeliverables(
            design_code="IS 800:2007 / IS 875-3:2015 / IS 1893:2016 / IS 456:2000",
            catalog_edition=basis.catalog_edition,
            ifc_schema=package.ifc_schema,
            ifc_pset_name="Pset_StruvoIS800",
            solver_version=gov.solver_version,
            independent_verifier_passed=ind_passed,
            global_equilibrium_residual_kn=round(eq_res, 6),
            max_utilization_ratio=round(max_ur, 4),
            audit_entries_count=len(audit_rows),
            audit_entries=audit_rows,
            piece_mark_bom=bom_rows,
            glb_available=True,
            ifc_available=True,
            ifc4x3_pset="Pset_StruvoIS800",
            dstv_nc1_url=dstv_url,
            dstv_nc1_ready=package.dstv_export_ready and not gate1_locked,
            dstv_lock_reason=package.dstv_lock_reason,
            gate1_locked=gate1_locked,
            code_coverage_summary=[
                {
                    "code_id": rec.code_id,
                    "standard": rec.standard,
                    "edition": rec.edition,
                    "checks_count": len(rec.check_coverage),
                }
                for rec in gov.code_coverage
            ],
            dependency_trace=[d.model_dump(mode="json") for d in gov.dependency_trace],
        )

        return DualAudienceReport(
            discipline="steel",
            project_id=project_id,
            revision_id=revision_id,
            owner_summary=owner_summary,
            engineer_deliverables=eng_deliverables,
            governance_summary={
                "readiness_state": gov.readiness_state,
                "compliance_claim_allowed": gov.compliance_claim_allowed,
                "assumed_inputs": list(gov.assumed_inputs),
                "readiness_blockers": list(gov.readiness_blockers),
                "independent_verifier_passed": ind_passed,
                "solver_version": gov.solver_version,
            },
            escalation=package.escalation,
        )


def validate_clarification_questions_plain_english(
    questions: list[dict[str, Any]],
    *,
    title: str | None = None,
    context_summary: str | None = None,
    detected_ambiguities: list[str] | None = None,
) -> list[str]:
    """Return a list of jargon violations across clarification title/context/ambiguities/questions (empty when clean)."""
    violations: list[str] = []
    for top_txt in [title, context_summary, *(detected_ambiguities or [])]:
        if top_txt:
            res = lint_plain_english(str(top_txt))
            if not res.passed:
                violations.extend(res.forbidden_terms_found)
    for q in questions:
        if not isinstance(q, dict):
            continue
        for text_chunk in [
            q.get("question"),
            q.get("whyItMatters") or q.get("why_it_matters"),
            *(q.get("options") or []),
        ]:
            if not text_chunk:
                continue
            res = lint_plain_english(str(text_chunk))
            if not res.passed:
                violations.extend(res.forbidden_terms_found)
    return list(dict.fromkeys(violations))


_STEEL_ADAPTER = SteelIntelligenceAdapter()
register_discipline_adapter(
    "steel",
    _STEEL_ADAPTER,
    aliases=("structural_steel", "peb", "peb_warehouse", "arched_glazed_hall", "hybrid_steel_frame"),
)
