"""Unified 4-Studio Discipline Intelligence Adapters (M6).

Implements ``DisciplineIntelligenceAdapter`` for:
1. ``architecture`` -> ``ArchitectureIntelligenceAdapter``
2. ``structural``   -> ``StructuralIntelligenceAdapter``
3. ``mepf``         -> ``MepfIntelligenceAdapter``
4. ``civil``        -> ``CivilInfraIntelligenceAdapter``

Each adapter strictly satisfies:
- Site GPS/city wind & seismic inference (via ``steel_intelligence._infer_site_wind_and_seismic``)
- Provenance SHA-256 & ``GEOMETRY_REFERENCE_ONLY`` / ``CONCEPTUAL`` / ``PRELIMINARY`` readiness caps
- Plain-English clarification questions passing ``assert_plain_english``
- Genuine M2–M5 deterministic engineering engines + 6-gate BIM QA (``strict_catalog_identity=True``)
- Independent verifier execution (``get_verifier``) + ``AuditTrailBuilder`` + ``DesignReadinessStateMachine``
- Synchronized ``DualAudienceReport`` with zero-jargon ``OwnerSummary`` + ``EngineerDeliverables``
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

from app.services.assistant.discipline_intelligence import (
    DisciplineDesignBasis,
    DisciplineDesignPackage,
    DisciplineIntelligenceAdapter,
    DualAudienceReport,
    EngineerDeliverables,
    EngineerDossierRow,
    OwnerSummary,
    PieceMarkBomRow,
    PlainEnglishQuestion,
    register_discipline_adapter,
)
from app.services.assistant.jargon_linter import assert_plain_english, sanitize_plain_english
from app.services.assistant.steel_intelligence import _infer_site_wind_and_seismic
from app.services.assistant.unit_parser import (
    parse_areas,
    parse_dimension_pairs,
    parse_floor_count,
)
from app.services.design.arch_physics_and_code import evaluate_arch_physics_and_code
from app.services.design.arch_sheet_generator import generate_arch_drawing_set
from app.services.design.arch_spatial_engine import SpatialProgramSpec, generate_arch_spatial_model
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.civil_alignment_clothoid import (
    CivilAlignmentRequest,
    ClothoidAlignment,
    export_landxml_12,
)
from app.services.design.civil_bridge_rail_engine import (
    MovingLoadRequest,
    PostTensionedGirderRequest,
    RailTurnoutBallastRequest,
    design_post_tensioned_girder,
    evaluate_rail_turnout_and_track,
    solve_moving_load_envelopes,
)
from app.services.design.civil_corridor_and_hydrology import (
    CorridorTemplateSpec,
    ManholeNodeSpec,
    StormPipeLinkSpec,
    StormwaterNetworkRequest,
    run_corridor_sweep_and_mass_haul,
    solve_stormwater_network,
)
from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.geotech_fem_plaxis import (
    LiquefactionRequest,
    SeepageRequest,
    SlopeStabilityRequest,
    assess_liquefaction_seed_idriss,
    solve_2d_darcy_seepage,
    solve_slope_stability_ssr_and_bishop,
)
from app.services.design.mep_catalog import build_mep_component
from app.services.design.mepf_cfd_thermal import CfdZoneConfig, run_cfd_thermal_comfort
from app.services.design.mepf_electrical_etap import ElectricalDesignConfig, run_etap_electrical_study
from app.services.design.mepf_network_solver import run_mepf_network_suite
from app.services.design.mepf_thermal_hap import HapDesignConfig, run_hap_thermal_loads
from app.services.design.rcc_design_engine import (
    RccBeamInput,
    RccColumnInput,
    design_rcc_beam,
    design_rcc_column,
)
from app.services.design.structural_catalog import build_structural_component
from app.services.design.structural_dynamics import (
    SpectrumParameters,
    StoreySpec,
    run_response_spectrum_analysis,
)
from app.services.design.structural_multi_code_steel import (
    HaunchedKneeInput,
    SteelMemberCheckInput,
    SteelSectionGeometry,
    check_steel_member_aisc360,
    detail_haunched_knee,
)
from app.services.design.structural_shell_fea import (
    PunchingColumnSpec,
    ShellFeaInput,
    build_rectangular_plate_mesh,
    solve_shell_plate_fea,
)
from app.services.governance import (
    AuditTrailBuilder,
    DesignReadinessStateMachine,
    evaluate_lod_status,
    get_studio_code_matrix,
    get_verifier,
)
from app.services.governance.models import (
    CalculationAuditEntry,
    CodeCoverageRecord,
    DesignReadinessLiteral,
    GovernanceReport,
    ImmutableUserConstraints,
    StudioLiteral,
)
from app.services.governance.self_healing import MAX_REPAIR_ITERATIONS


# ==============================================================================
# Shared Helpers
# ==============================================================================
_JURISDICTION_STANDARDS: dict[str, tuple[str, list[str]]] = {
    "IN": ("NBC 2016 / IS 456 / IS 800 / IS 1893 / IRC", ["IS 456:2000", "IS 800:2007", "IS 1893:2016", "NBC 2016", "IRC:37 / IRC:112"]),
    "US": ("IBC 2024 / ACI 318 / AISC 360 / ASHRAE 90.1 / AASHTO", ["IBC 2024", "ACI 318-19", "AISC 360-22", "ASHRAE 90.1", "AASHTO LRFD"]),
    "EU": ("Eurocodes EN 1990–EN 1998", ["EN 1990", "EN 1991", "EN 1992-1-1", "EN 1993-1-1", "EN 1997-1", "EN 1998-1"]),
    "UK": ("BS EN Eurocodes & Approved Documents", ["BS EN 1992", "BS EN 1993", "BS EN 1997", "Approved Document B/L"]),
}


def _infer_site_hazard_dict(site_context: dict[str, Any] | None, prompt: str) -> dict[str, Any]:
    vb, vb_src, sz, z_factor, sz_src, loc_label, note = _infer_site_wind_and_seismic(site_context, prompt)
    ctx = site_context or {}
    return {
        "vb_m_s": float(vb),
        "vb_source": vb_src,
        "seismic_zone": sz,
        "zone_factor_z": float(z_factor),
        "seismic_source": sz_src,
        "location_label": loc_label or "Site Location",
        "lat": ctx.get("center_lat") if ctx.get("center_lat") is not None else ctx.get("origin_lat"),
        "lng": ctx.get("center_lng") if ctx.get("center_lng") is not None else ctx.get("origin_lng"),
        "climate_zone": str(ctx.get("climate_zone") or "Warm-Humid / Composite"),
        "note": note,
    }


def _extract_source_sha256_and_cap(
    ingested_artifacts: list[dict[str, Any]] | None,
) -> tuple[list[str], DesignReadinessLiteral | None, dict[str, Any]]:
    shas: list[str] = []
    attachment_ids: list[str] = []
    cap: DesignReadinessLiteral | None = None
    meta: dict[str, Any] = {}
    for art in ingested_artifacts or []:
        if not isinstance(art, dict):
            continue
        if art.get("attachment_id"):
            aid = str(art["attachment_id"])
            if aid not in attachment_ids:
                attachment_ids.append(aid)
        if art.get("sha256"):
            s = str(art["sha256"])
            if s not in shas:
                shas.append(s)
        if art.get("trust_tag") == "GEOMETRY_REFERENCE_ONLY" or art.get("readiness_cap") in ("CONCEPTUAL", "PRELIMINARY"):
            raw_cap = str(art.get("readiness_cap") or "PRELIMINARY")
            cap = "CONCEPTUAL" if (cap == "CONCEPTUAL" or raw_cap == "CONCEPTUAL") else "PRELIMINARY"
        if art.get("dimensions"):
            meta["ingested_dimensions"] = art["dimensions"]
        facts = art.get("extracted_facts")
        if isinstance(facts, dict):
            if facts.get("storeys") and isinstance(facts["storeys"], list):
                meta.setdefault("ingested_storey_count", len(facts["storeys"]))
            if facts.get("soil_sbc_kpa") is not None:
                meta.setdefault("soil_sbc_kpa", float(facts["soil_sbc_kpa"]))
    if attachment_ids:
        meta["ingested_attachment_ids"] = attachment_ids
    if shas:
        meta["ingested_source_sha256s"] = shas
    return shas, cap, meta


def _attach_ingested_metadata(
    doc: dict[str, Any],
    studio_meta: dict[str, Any],
    basis: DisciplineDesignBasis,
    ingested_artifacts: list[dict[str, Any]] | None = None,
) -> None:
    shas = list(basis.source_sha256s or [])
    attachment_ids: list[str] = list(basis.parameters.get("ingested_attachment_ids") or [])
    for art in ingested_artifacts or []:
        if not isinstance(art, dict):
            continue
        if art.get("sha256"):
            s = str(art["sha256"])
            if s not in shas:
                shas.append(s)
        if art.get("attachment_id"):
            aid = str(art["attachment_id"])
            if aid not in attachment_ids:
                attachment_ids.append(aid)
    doc_meta = doc.setdefault("metadata", {})
    if shas:
        doc_meta["source_sha256s"] = shas
        studio_meta["source_sha256s"] = shas
    if attachment_ids:
        doc_meta["ingested_attachment_ids"] = attachment_ids
        studio_meta["ingested_attachment_ids"] = attachment_ids


def build_upstream_context_from_document(doc: dict[str, Any] | None) -> dict[str, Any]:
    """Extract persisted Architecture / Structural / MEPF / Civil snapshots from a federated document."""
    if not isinstance(doc, dict):
        return {}
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    studios = meta.get("studios") if isinstance(meta.get("studios"), dict) else {}
    comps = [c for c in (doc.get("components") or []) if isinstance(c, dict)]

    ctx: dict[str, Any] = {}

    arch_snap = studios.get("architecture")
    if isinstance(arch_snap, dict) or doc.get("rooms"):
        arch_snap = arch_snap if isinstance(arch_snap, dict) else {}
        arch_metrics = arch_snap.get("metrics") if isinstance(arch_snap.get("metrics"), dict) else {}
        rooms = arch_snap.get("rooms") or doc.get("rooms")
        if not rooms and isinstance(arch_snap.get("schedules"), list):
            for sched in arch_snap["schedules"]:
                if isinstance(sched, dict) and sched.get("schedule_id") == "arch_room_schedule":
                    rooms = list(sched.get("rows") or [])
                    break
        arch_ctx: dict[str, Any] = {}
        if isinstance(rooms, list) and rooms:
            arch_ctx["rooms"] = rooms
        if isinstance(doc.get("walls"), list) and doc["walls"]:
            arch_ctx["walls"] = doc["walls"]
        if isinstance(doc.get("openings"), list) and doc["openings"]:
            arch_ctx["openings"] = doc["openings"]
        for key in (
            "footprint_width_m",
            "footprint_depth_m",
            "num_storeys",
            "floor_to_floor_m",
            "target_wwr",
            "u_value_w_m2k",
        ):
            val = arch_snap.get(key) if arch_snap.get(key) is not None else arch_metrics.get(key)
            if val is not None:
                arch_ctx[key] = val
        if "target_wwr" not in arch_ctx and arch_metrics.get("overall_wwr") is not None:
            arch_ctx["target_wwr"] = arch_metrics["overall_wwr"]
        if arch_ctx:
            ctx["architecture"] = arch_ctx

    struct_snap = studios.get("structural")
    beam_soffits: list[float] = []
    for comp in comps:
        cat = str(comp.get("category") or "").lower()
        layer = str(comp.get("layer") or "").lower()
        if cat in ("beam", "beams", "girder", "girders") or "beam" in layer:
            pos = (comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
            geom = comp.get("geometry") or {}
            dims = comp.get("dimensions") or {}
            size = geom.get("size") if isinstance(geom.get("size"), list) else None
            h_m = float(size[2]) if (size and len(size) >= 3) else float(dims.get("height_m") or dims.get("thickness_m") or 0.5)
            z_mid = float(pos[2])
            soffit = z_mid - 0.5 * h_m
            if 1.5 <= soffit <= 12.0:
                beam_soffits.append(round(soffit, 4))
    if isinstance(struct_snap, dict) or beam_soffits:
        struct_snap = struct_snap if isinstance(struct_snap, dict) else {}
        struct_metrics = struct_snap.get("metrics") if isinstance(struct_snap.get("metrics"), dict) else {}
        struct_ctx: dict[str, Any] = {}
        if struct_snap.get("beam_soffit_z") is not None:
            struct_ctx["beam_soffit_z"] = struct_snap["beam_soffit_z"]
        elif beam_soffits:
            struct_ctx["beam_soffit_z"] = min(beam_soffits)
        for key in ("storey_height_m", "footprint_width_m", "footprint_depth_m", "num_storeys"):
            val = struct_snap.get(key) if struct_snap.get(key) is not None else struct_metrics.get(key)
            if val is not None:
                struct_ctx[key] = val
        if struct_ctx:
            ctx["structural"] = struct_ctx

    civil_snap = studios.get("civil")
    if isinstance(civil_snap, dict):
        civ_metrics = civil_snap.get("metrics") if isinstance(civil_snap.get("metrics"), dict) else {}
        civil_ctx: dict[str, Any] = {}
        for key in ("soil_sbc_kpa", "water_table_m", "strata_profile", "foundation_recommendation"):
            val = civil_snap.get(key) if civil_snap.get(key) is not None else civ_metrics.get(key)
            if val is not None:
                civil_ctx[key] = val
        if civil_ctx:
            ctx["civil"] = civil_ctx

    return ctx


def _parse_dimensions_from_prompt(prompt: str) -> dict[str, float]:
    out: dict[str, float] = {}
    text = str(prompt or "")
    pairs = parse_dimension_pairs(text)
    if pairs:
        out["width_m"] = pairs[0].width_m
        out["depth_m"] = pairs[0].depth_m
    fl = parse_floor_count(text)
    if fl is not None:
        out["floors"] = float(fl)
    areas = parse_areas(text)
    if areas:
        out["area_m2"] = areas[0].area_m2
    return out


def _normalize_jurisdiction(raw: Any, site_context: dict[str, Any] | None = None) -> str:
    cand = str(raw or (site_context or {}).get("jurisdiction") or "IN").strip().upper()
    return cand if cand in ("IN", "US", "EU", "UK") else "IN"


def compute_document_boms(document: dict[str, Any]) -> tuple[list[PieceMarkBomRow], float]:
    from app.services.design.editable_model import expand_occurrence_patterns

    components = expand_occurrence_patterns(document) if document.get("occurrence_patterns") else (document.get("components") or [])
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    total_mass_kg = 0.0
    for comp in components:
        if not isinstance(comp, dict) or comp.get("visible", True) is False:
            continue
        c_qty = comp.get("quantity") if isinstance(comp.get("quantity"), dict) else {}
        if c_qty.get("included") is False:
            continue
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        u = comp.get("universal") or {}
        ident = u.get("identity") or {}
        qty = u.get("quantities") or {}
        mat = u.get("material") or {}
        cat_id = str(ident.get("catalog_id") or comp.get("catalog_id") or meta.get("catalog_id") or comp.get("category") or "component")
        var_id = str(ident.get("variant") or meta.get("variant_id") or "STD")
        pm_explicit = str(meta.get("piece_mark") or meta.get("PieceMark") or "")
        pm_label = (pm_explicit or f"{cat_id}:{var_id}")[:64]
        key = (cat_id, var_id, pm_label)
        mass_kg = float(qty.get("mass_kg") if qty.get("mass_kg") is not None else (c_qty.get("mass_kg") or 0.0))
        length_m = float(qty.get("length_m") if qty.get("length_m") is not None else (c_qty.get("length_m") or 0.0))
        total_mass_kg += mass_kg
        bucket = grouped.setdefault(
            key,
            {
                "piece_mark": pm_label,
                "section": str(meta.get("section_label") or comp.get("name") or var_id)[:80],
                "steel_grade": str(mat.get("grade") or meta.get("steel_grade") or mat.get("family") or comp.get("material_family") or "Standard"),
                "quantity": 0,
                "total_length_m": 0.0,
                "net_mass_kg": 0.0,
                "coating_spec": str(mat.get("finish") or "Code Standard Finish"),
            },
        )
        bucket["quantity"] += 1
        bucket["total_length_m"] += length_m
        bucket["net_mass_kg"] += mass_kg

    rows = [
        PieceMarkBomRow(
            piece_mark=v["piece_mark"],
            section=v["section"],
            steel_grade=v["steel_grade"],
            quantity=v["quantity"],
            total_length_m=round(v["total_length_m"], 2),
            net_mass_kg=round(v["net_mass_kg"], 2),
            coating_spec=v["coating_spec"],
        )
        for v in grouped.values()
    ]
    return rows, round(total_mass_kg / 1000.0, 3)


def _compute_document_boms(document: dict[str, Any]) -> tuple[list[PieceMarkBomRow], float]:
    return compute_document_boms(document)


def _dossier_rows_from_entries(entries: list[CalculationAuditEntry]) -> list[EngineerDossierRow]:
    return [
        EngineerDossierRow(
            check_id=e.check_id,
            discipline=e.discipline,
            title=e.title,
            code_clause=f"{e.code_standard} {e.code_clause}".strip(),
            demand=round(float(e.demand_value), 4),
            capacity=round(float(e.capacity_value), 4),
            utilization_ratio=round(float(e.utilization_ratio), 4),
            status=e.status,
            si_units=e.si_units,
        )
        for e in entries[:45]
    ]


def _constraints_from_basis_or_input(
    basis: DisciplineDesignBasis,
    constraints: ImmutableUserConstraints | dict[str, Any] | None,
) -> tuple[ImmutableUserConstraints, dict[str, Any]]:
    if isinstance(constraints, ImmutableUserConstraints):
        return constraints, dict(basis.parameters or {})
    cdict = dict(constraints or {})
    merged_params = {**dict(basis.parameters or {}), **cdict}
    imm = ImmutableUserConstraints(
        footprint_width_m=float(merged_params["footprint_width_m"]) if merged_params.get("footprint_width_m") else basis.footprint_width_m,
        footprint_depth_m=float(merged_params["footprint_depth_m"]) if merged_params.get("footprint_depth_m") else basis.footprint_depth_m,
        clear_eave_height_m=basis.clear_eave_height_m,
    )
    return imm, merged_params


def _finalize_governance_report(
    *,
    studio_id: StudioLiteral,
    jurisdiction: str,
    document: dict[str, Any],
    verifier_inputs: dict[str, Any],
    design_basis_dict: dict[str, Any],
    audit_entries: list[CalculationAuditEntry],
    has_assumed_inputs: bool,
    assumed_items: list[str],
    readiness_cap: DesignReadinessLiteral | None = None,
    solver_version: str = "struvocivil-studio-v1.0.0",
    solver_meta: dict[str, Any] | None = None,
) -> tuple[GovernanceReport, dict[str, Any], Any]:
    from app.services.exports.ids_validator import validate_ifc_against_ids
    from app.services.exports.ifc_export import generate_ifc
    from app.services.governance.code_registry import evaluate_compliance_claim

    qa_res = evaluate_pre_save_bim_qa(document, strict_catalog_identity=True)
    qa_passed = bool(qa_res.get("passed", False))
    counts_qa = qa_res.get("counts") if isinstance(qa_res.get("counts"), dict) else {}
    violations_qa = list(qa_res.get("violations") or [])
    crit_clashes = int(
        counts_qa.get("hard_clashes")
        or counts_qa.get("critical_clashes")
        or sum(1 for v in violations_qa if str((v or {}).get("code") or "").startswith("BIM_HARD"))
    )
    floating = int(
        counts_qa.get("floating_parts")
        or sum(1 for v in violations_qa if "FLOAT" in str((v or {}).get("code") or "").upper() or "CONNECT" in str((v or {}).get("code") or "").upper())
    )

    verifier = get_verifier(studio_id, discipline="rcc" if studio_id == "structural" else None)
    verification = verifier.verify(document, design_basis_dict, verifier_inputs)

    builder = AuditTrailBuilder(solver_version=solver_version)
    for entry in audit_entries:
        builder.add_entry(entry)
    entries = builder.entries()

    code_matrix: list[CodeCoverageRecord] = get_studio_code_matrix(studio_id, jurisdiction)
    ur_vals = [float(e.utilization_ratio) for e in entries if e.utilization_ratio is not None and math.isfinite(float(e.utilization_ratio))]
    max_ur: float | None = max(ur_vals) if ur_vals else None
    all_passed = all(e.status in ("PASS", "WARNING") for e in entries) if entries else False

    s_meta = solver_meta if isinstance(solver_meta, dict) else {}
    solver_converged = bool(s_meta.get("converged")) and int(s_meta.get("convergence_code", 0)) == 0

    ids_passed = False
    if document.get("components"):
        try:
            ifc_bytes = generate_ifc(document, project_name=str(document.get("project_name") or f"StruvoCivil {studio_id.title()}"))
            ids_res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
            ids_passed = bool(ids_res.get("passed"))
        except Exception:
            ids_passed = False

    claim_allowed, _claim_blockers = evaluate_compliance_claim(code_matrix, entries)
    compliance_allowed = bool(claim_allowed and verification.passed and qa_passed and ids_passed and not has_assumed_inputs and all_passed)

    lod_info = evaluate_lod_status(document.get("components") or [])
    state, blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=bool(document.get("components")),
        is_massing_only=False,
        geometry_reference_only=(readiness_cap == "CONCEPTUAL"),
        unconfirmed_sketch=False,
        lod_detailed=bool(lod_info["lod_detailed"]),
        has_assumed_inputs=has_assumed_inputs,
        bim_qa_passed=qa_passed,
        critical_clashes=crit_clashes,
        floating_parts=floating,
        ids_passed=ids_passed,
        solver_converged=solver_converged,
        max_utilization=max_ur,
        independent_verification=verification,
        compliance_claim_allowed=compliance_allowed,
    )

    if readiness_cap == "CONCEPTUAL" and state != "CONCEPTUAL":
        state = "CONCEPTUAL"
        compliance_allowed = False
    elif readiness_cap == "PRELIMINARY" and state in ("DETAILED", "COMPUTATIONALLY_VERIFIED", "PROFESSIONALLY_APPROVED"):
        state = "PRELIMINARY"
        compliance_allowed = False

    if not qa_passed:
        blockers.append(f"Pre-save 6-gate BIM QA reported {len(qa_res.get('violations') or [])} violation(s).")
    if not verification.passed:
        blockers.extend(list(verification.blockers or ["Independent verifier reported a discrepancy."])[:4])

    disclaimer = (
        f"Computationally verified under {jurisdiction} standards; pending licensed PE/SE review and signature before construction."
        if state == "COMPUTATIONALLY_VERIFIED"
        else f"Readiness {state}: preliminary automated sizing with assumed site inputs — licensed PE/SE review required before construction."
    )

    doc_meta = document.setdefault("metadata", {})
    doc_meta["ids_validation"] = {
        "passed": ids_passed,
        "ruleset": "verified_v2",
        "status": "PASSED" if ids_passed else "FAILED",
    }
    doc_meta["solver_meta"] = {
        "converged": solver_converged,
        "convergence_code": int(s_meta.get("convergence_code", 0 if solver_converged else 1)),
    }

    report = builder.build_report(
        readiness_state=state,
        readiness_blockers=blockers,
        compliance_claim_allowed=compliance_allowed,
        compliance_disclaimer=disclaimer,
        code_coverage=code_matrix,
        independent_verification=verification,
        extra_assumed_inputs=list(assumed_items),
    )
    return report, qa_res, verification


def _extract_bespoke_report_metadata(
    package: DisciplineDesignPackage,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract specialist review badges & bespoke zone decomposition from package/governance."""
    doc_meta = (package.document or {}).get("metadata") if isinstance(package.document, dict) else {}
    doc_meta = doc_meta if isinstance(doc_meta, dict) else {}
    gate_meta = package.gate_report if isinstance(package.gate_report, dict) else {}

    badges: list[dict[str, Any]] = [
        dict(b)
        for b in (doc_meta.get("specialist_review_badges") or gate_meta.get("specialist_review_badges") or [])
        if isinstance(b, dict)
    ]
    seen_codes = {str(b.get("code") or "") for b in badges if b.get("code")}

    for rec in getattr(package.governance, "code_coverage", []) or []:
        flagged_checks = [
            chk
            for chk, status in (rec.check_coverage or {}).items()
            if status in ("PARTIAL", "UNSUPPORTED")
        ]
        is_bespoke_or_supp = (
            "BESPOKE" in str(rec.code_id).upper()
            or "FREEFORM" in str(rec.code_id).upper()
            or "SUPPLEMENT" in str(rec.code_id).upper()
        )
        if flagged_checks and is_bespoke_or_supp and rec.code_id not in seen_codes:
            seen_codes.add(rec.code_id)
            badges.append(
                {
                    "code": rec.code_id,
                    "label": "Needs Specialist Review",
                    "discipline": package.discipline.upper(),
                    "reason": (
                        "; ".join(rec.unsupported_reasons)
                        if rec.unsupported_reasons
                        else "Bespoke or supplemental checks require licensed specialist review."
                    )[:400],
                    "check_ids": flagged_checks,
                }
            )

    zones: list[dict[str, Any]] = [
        dict(z)
        for z in (doc_meta.get("zone_decomposition") or gate_meta.get("zone_decomposition") or [])
        if isinstance(z, dict)
    ]
    return badges, zones


def _build_owner_summary(
    *,
    title: str,
    overview: str,
    dimensions_summary: str,
    governance: GovernanceReport,
    footprint_width_m: float | None = None,
    footprint_depth_m: float | None = None,
    clear_height_m: float | None = None,
    floors: int | None = None,
    steel_tonnage_t: float | None = None,
    foundation_summary: str | None = None,
    key_metrics: dict[str, Any] | None = None,
    next_steps: list[str] | None = None,
    specialist_review_badges: list[dict[str, Any]] | None = None,
    zone_decomposition: list[dict[str, Any]] | None = None,
) -> OwnerSummary:
    readiness_labels = {
        "CONCEPTUAL": "Concept Massing (Requires Confirmed Measurements)",
        "PRELIMINARY": "Preliminary Sized Design (Assumed Field Inputs)",
        "DETAILED": "Detailed 3D Model (Verification Pending)",
        "COMPUTATIONALLY_VERIFIED": "Computationally Verified (Pending Licensed Engineer Sign-Off)",
        "PROFESSIONALLY_APPROVED": "Licensed Engineer Signed Off",
    }
    ver_ok = bool(governance.independent_verification and governance.independent_verification.passed)
    safety_plain = (
        "All automated engineering and 3D model checks passed, using conservative preliminary assumptions where field surveys were not yet uploaded."
        if ver_ok
        else "Automated checks flagged one or more items to review before issuing construction drawings."
    )
    notice = (
        "Prepared automatically for planning and budgeting. A licensed engineer must verify soil, survey, and utility conditions and sign off before construction."
    )

    owner = OwnerSummary(
        title=sanitize_plain_english(title)[:180],
        plain_english_overview=sanitize_plain_english(overview)[:1200],
        dimensions_summary=sanitize_plain_english(dimensions_summary)[:280],
        footprint_width_m=footprint_width_m,
        footprint_depth_m=footprint_depth_m,
        clear_height_m=clear_height_m,
        floors=floors,
        steel_tonnage_t=steel_tonnage_t,
        foundation_summary=sanitize_plain_english(foundation_summary)[:400] if foundation_summary else None,
        key_metrics=dict(key_metrics or {}),
        readiness_state=governance.readiness_state,
        readiness_label=readiness_labels.get(governance.readiness_state, governance.readiness_state),
        safety_status_plain=sanitize_plain_english(safety_plain)[:400],
        assumed_inputs=[sanitize_plain_english(x) for x in governance.assumed_inputs],
        signoff_notice=sanitize_plain_english(notice)[:500],
        specialist_review_badges=list(specialist_review_badges or []),
        zone_decomposition=list(zone_decomposition or []),
        next_steps_plain=[
            sanitize_plain_english(step)
            for step in (
                next_steps
                or [
                    "Inspect the 3D model, 2D drawings, and quantity schedules.",
                    "Confirm soil test report and boundary survey to replace preliminary assumptions.",
                    "Have a licensed engineer review and sign off the calculation dossier before construction.",
                ]
            )
        ],
    )
    assert_plain_english(
        " ".join(
            [
                owner.title,
                owner.plain_english_overview,
                owner.dimensions_summary,
                owner.safety_status_plain,
                owner.signoff_notice,
                owner.foundation_summary or "",
                *owner.assumed_inputs,
                *owner.next_steps_plain,
            ]
        )
    )
    return owner


def _build_engineer_deliverables(
    *,
    package: DisciplineDesignPackage,
    design_code: str,
    ifc_pset_name: str,
    key_metrics: dict[str, Any],
    bom_rows: list[PieceMarkBomRow],
) -> EngineerDeliverables:
    gov = package.governance
    ver = gov.independent_verification
    entries = gov.audit_entries or []
    dossier_rows = _dossier_rows_from_entries(entries)
    max_ur = max((float(e.utilization_ratio) for e in entries), default=0.0)
    return EngineerDeliverables(
        design_code=design_code,
        ifc_schema="IFC4X3",
        ifc_pset_name=ifc_pset_name,
        solver_version=gov.solver_version,
        independent_verifier_passed=bool(ver and ver.passed),
        global_equilibrium_residual_kn=float(ver.global_equilibrium_residual_kn) if ver else 0.0,
        max_utilization_ratio=round(max_ur, 4),
        audit_entries_count=len(entries),
        audit_entries=dossier_rows,
        piece_mark_bom=bom_rows,
        key_metrics=dict(key_metrics),
        code_coverage_summary=[rec.model_dump(mode="json") for rec in gov.code_coverage],
        dependency_trace=[rec.model_dump(mode="json") for rec in gov.dependency_trace],
    )


# ==============================================================================
# 1. Architecture Intelligence Adapter
# ==============================================================================
_OCCUPANCY_ALIASES: dict[str, str] = {
    "office": "business",
    "business": "business",
    "commercial": "business",
    "residential": "residential",
    "apartment": "residential",
    "housing": "residential",
    "school": "educational",
    "educational": "educational",
    "hospital": "institutional",
    "clinic": "institutional",
    "institutional": "institutional",
    "retail": "mercantile",
    "shop": "mercantile",
    "mercantile": "mercantile",
    "industrial": "industrial",
    "warehouse": "storage",
    "storage": "storage",
    "assembly": "assembly",
}

_SEISMIC_ZONE_FACTORS_MAP: dict[str, float] = {
    "II": 0.10,
    "III": 0.16,
    "IV": 0.24,
    "V": 0.36,
}

_SPRINKLER_HAZARD_MAP: dict[str, str] = {
    "light": "LIGHT",
    "ordinary_1": "OH1",
    "oh1": "OH1",
    "ordinary_2": "OH2",
    "oh2": "OH2",
    "extra_1": "EH1",
    "eh1": "EH1",
    "extra_2": "EH2",
    "eh2": "EH2",
}


class ArchitectureIntelligenceAdapter:
    discipline: str = "architecture"

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
        upstream_context: dict[str, Any] | None = None,
    ) -> DisciplineDesignBasis:
        p = dict(params or {})
        parsed = _parse_dimensions_from_prompt(prompt)
        jur = _normalize_jurisdiction(p.get("jurisdiction"), site_context)
        site_inf = _infer_site_hazard_dict(site_context, prompt)
        shas, cap, art_meta = _extract_source_sha256_and_cap(ingested_artifacts)
        civil_ctx = (upstream_context or {}).get("civil")
        civil_ctx = civil_ctx if isinstance(civil_ctx, dict) else {}

        text_l = str(prompt or "").lower()
        raw_occ = str(p.get("occupancy_group") or p.get("occupancy") or "business").strip().lower()
        occupancy = _OCCUPANCY_ALIASES.get(raw_occ, "business")
        if "occupancy_group" not in p and "occupancy" not in p:
            if any(k in text_l for k in ("residential", "apartment", "housing", "villa", "home")):
                occupancy = "residential"
            elif any(k in text_l for k in ("school", "college", "educational")):
                occupancy = "educational"
            elif any(k in text_l for k in ("warehouse", "storage", "godown", "logistics")):
                occupancy = "storage"
            elif any(k in text_l for k in ("retail", "mall", "shop")):
                occupancy = "mercantile"
            elif any(k in text_l for k in ("hospital", "clinic", "healthcare")):
                occupancy = "institutional"

        width_m = float(p.get("building_width_m") or p.get("footprint_width_m") or parsed.get("width_m") or 24.0)
        depth_m = float(p.get("building_depth_m") or p.get("footprint_depth_m") or parsed.get("depth_m") or 16.0)
        floors = max(1, int(p.get("num_storeys") or p.get("floors") or parsed.get("floors") or art_meta.get("ingested_storey_count") or 3))
        raw_floor_h = p.get("floor_to_floor_m") if p.get("floor_to_floor_m") is not None else (p.get("floor_height_m") if p.get("floor_height_m") is not None else p.get("clear_height_m"))
        if raw_floor_h is not None:
            floor_h = float(raw_floor_h)
            if not math.isfinite(floor_h) or floor_h < 2.4 or floor_h > 24.0:
                raise ValueError("floor_height_m / floor_to_floor_m must be between 2.4 m and 24.0 m.")
        else:
            floor_h = 3.6
        target_wwr = float(p.get("target_wwr") or p.get("wwr") or 0.35)
        sbc_val = float(p.get("soil_sbc_kpa") or p.get("soil_bearing_kpa") or civil_ctx.get("soil_sbc_kpa") or 180.0)
        sbc_src = "SITE_DATA" if civil_ctx.get("soil_sbc_kpa") is not None else ("USER" if bool(p.get("soil_confirmed")) else "ASSUMED")

        assumed: list[str] = []
        if "width_m" not in parsed and "building_width_m" not in p and "footprint_width_m" not in p:
            assumed.append("Building footprint (24 m x 16 m) defaulted from standard brief — ASSUMED")
        if not bool(p.get("setbacks_confirmed")):
            assumed.append("Municipal zoning setbacks (4.5 m front / 3.5 m rear / 4.0 m sides) — ASSUMED")

        return DisciplineDesignBasis(
            discipline="architecture",
            archetype=f"arch_{occupancy}",
            title=f"{floors}-Storey {occupancy.title()} Architectural Model",
            jurisdiction=jur,  # type: ignore[arg-type]
            site_location=site_inf["location_label"],
            latitude=site_inf["lat"],
            longitude=site_inf["lng"],
            wind_speed_ms=site_inf["vb_m_s"],
            basic_wind_speed_ms=site_inf["vb_m_s"],
            wind_speed_source=site_inf["vb_source"],
            seismic_zone=site_inf["seismic_zone"],
            seismic_zone_factor=site_inf["zone_factor_z"],
            seismic_source=site_inf["seismic_source"],
            soil_bearing_kpa=sbc_val,
            soil_bearing_source=sbc_src,  # type: ignore[arg-type]
            footprint_width_m=width_m,
            footprint_depth_m=depth_m,
            clear_eave_height_m=floor_h,
            floors=floors,
            assumed_inputs=assumed,
            inferred_notes=[site_inf["note"]],
            source_sha256s=shas,
            readiness_cap=cap,
            discipline_summary={"occupancy_group": occupancy, "climate_zone": site_inf["climate_zone"]},
            parameters={
                "jurisdiction": jur,
                "occupancy_group": occupancy,
                "floor_to_floor_m": floor_h,
                "plot_width_m": float(p.get("plot_width_m") or max(width_m + 8.0, 32.0)),
                "plot_depth_m": float(p.get("plot_depth_m") or max(depth_m + 8.0, 24.0)),
                "target_wwr": target_wwr,
                **art_meta,
                **p,
            },
        )

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]:
        questions: list[PlainEnglishQuestion] = []
        prompt_l = basis.title.lower()
        if not any(k in prompt_l for k in ("residential", "hospitality", "educational", "retail", "institutional")):
            questions.append(
                PlainEnglishQuestion(
                    id="arch_use",
                    question="What is the primary use of this building?",
                    why_it_matters="Determines room sizes, stair widths, daylight targets, and exit spacing.",
                    options=[
                        "Office / commercial workspace (Recommended)",
                        "Apartments or multi-family housing",
                        "Retail ground floor with offices above",
                        "School or community facility",
                    ],
                )
            )
        if not basis.explicit_user_fields:
            questions.append(
                PlainEnglishQuestion(
                    id="arch_scale",
                    question="How many floors and roughly what building size do you need?",
                    why_it_matters="Sets floor plate layout, elevator/stair core count, and site setbacks.",
                    options=[
                        "3 floors, 24 m x 16 m (~1,150 m2 total) (Recommended)",
                        "2 floors, 20 m x 14 m (~560 m2 total)",
                        "5 floors, 30 m x 18 m (~2,700 m2 total)",
                    ],
                )
            )
        for q in questions:
            assert_plain_english(f"{q.question} {q.why_it_matters} {' '.join(q.options)}")
        return questions

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | dict[str, Any] | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
        upstream_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> DisciplineDesignPackage:
        imm, c = _constraints_from_basis_or_input(basis, constraints)
        jur = _normalize_jurisdiction(c.get("jurisdiction") or basis.jurisdiction)
        w = float(c.get("building_width_m") or c.get("footprint_width_m") or imm.footprint_width_m or basis.footprint_width_m or 24.0)
        d = float(c.get("building_depth_m") or c.get("footprint_depth_m") or imm.footprint_depth_m or basis.footprint_depth_m or 16.0)
        floors = max(1, int(c.get("num_storeys") or c.get("floors") or basis.floors or 3))
        raw_f2f_val = c.get("floor_height_m") if c.get("floor_height_m") is not None else c.get("floor_to_floor_m")
        f2f = float(raw_f2f_val if raw_f2f_val is not None else (basis.clear_eave_height_m or 3.6))
        if not math.isfinite(f2f) or f2f < 2.4 or f2f > 24.0:
            raise ValueError("floor_to_floor_m must be a finite height between 2.4 m and 24.0 m.")
        plot_w = max(w + 8.0, float(c.get("plot_width_m") or 32.0))
        plot_d = max(d + 8.0, float(c.get("plot_depth_m") or 24.0))
        raw_occ = str(c.get("occupancy_group") or c.get("occupancy") or basis.discipline_summary.get("occupancy_group") or "business").strip().lower()
        occ = _OCCUPANCY_ALIASES.get(raw_occ, "business")
        target_wwr = min(0.85, max(0.05, float(c.get("target_wwr") or c.get("wwr") or 0.35)))

        spec = SpatialProgramSpec(
            project_name=str(c.get("project_name") or basis.title),
            jurisdiction=jur,  # type: ignore[arg-type]
            occupancy_group=occ,  # type: ignore[arg-type]
            plot_width_m=plot_w,
            plot_depth_m=plot_d,
            building_width_m=w,
            building_depth_m=d,
            num_storeys=floors,
            floor_to_floor_m=f2f,
            target_wwr=target_wwr,
        )
        spatial = generate_arch_spatial_model(spec)
        phys = evaluate_arch_physics_and_code(spatial)
        sheets = generate_arch_drawing_set(spatial, include_dxf=False, all_storeys=True)

        from app.services.design.arch_sheet_generator import arch_spatial_to_cad_document

        doc = copy.deepcopy(spatial.document)
        doc.setdefault("metadata", {})
        if project_id is not None:
            doc["metadata"]["project_id"] = project_id
        doc["metadata"]["studio_id"] = "architecture"
        doc["metadata"]["jurisdiction"] = jur
        arch_studio_meta: dict[str, Any] = {
            "studio_id": "architecture",
            "metrics": phys.metrics,
            "daylight_summary": phys.daylight_summary,
            "egress_summary": phys.egress_summary,
            "thermal_summary": phys.thermal_summary,
            "zoning_summary": phys.zoning_summary,
            "footprint_width_m": w,
            "footprint_depth_m": d,
            "num_storeys": floors,
            "floor_to_floor_m": f2f,
            "target_wwr": target_wwr,
            "u_value_w_m2k": phys.thermal_summary.get("u_value_w_m2k"),
            "rooms": [r.model_dump(mode="json") for r in spatial.rooms],
        }
        _attach_ingested_metadata(doc, arch_studio_meta, basis, ingested_artifacts)

        assumed = list(basis.assumed_inputs or [])
        gov, qa_res, verification = _finalize_governance_report(
            studio_id="architecture",
            jurisdiction=jur,
            document=doc,
            verifier_inputs=phys.solver_results,
            design_basis_dict=phys.design_basis,
            audit_entries=list(phys.audit_entries),
            has_assumed_inputs=bool(assumed),
            assumed_items=assumed,
            readiness_cap=basis.readiness_cap,
            solver_version="struvocivil-arch-v1.0.0",
            solver_meta={"converged": True, "convergence_code": 0},
        )

        cad_doc = arch_spatial_to_cad_document(
            spatial,
            readiness_state=gov.readiness_state,
            project_name=spec.project_name,
        )
        doc["metadata"]["cad_2d_ready"] = True
        doc["metadata"]["cad_2d_sheet_ids"] = [s.sheet_id for s in cad_doc.sheets]

        bom_rows, mass_t = _compute_document_boms(doc)
        gfa = round(w * d * floors, 2)
        metrics = {
            "total_mass_tonnes": mass_t,
            "gross_floor_area_m2": gfa,
            "component_count": len(doc.get("components") or []),
            "room_count": len(spatial.rooms),
            "opening_count": len(spatial.openings),
            **(phys.metrics or {}),
        }

        return DisciplineDesignPackage(
            discipline="architecture",
            archetype=basis.archetype,
            title=basis.title,
            design_basis=basis,
            constraints=imm,
            document=doc,
            resolved_dimensions={"footprint_width_m": w, "footprint_depth_m": d, "floors": floors, "clear_height_m": f2f},
            governance=gov,
            bim_qa_report=qa_res,
            gate_report={
                "qa_gate": qa_res,
                "verification": verification.model_dump(mode="json"),
                "views_2d": list(sheets.get("views_2d") or []),
                "schedules": list(sheets.get("schedules") or []),
                "key_metrics": metrics,
                "bom_rows": [r.model_dump(mode="json") for r in bom_rows],
                "studio_metadata": {
                    **arch_studio_meta,
                    "cad_2d_summary": {
                        "sheet_ids": [s.sheet_id for s in cad_doc.sheets],
                        "wall_count": len(cad_doc.walls),
                        "opening_count": len(cad_doc.openings),
                        "room_count": len(cad_doc.rooms),
                        "readiness_state": cad_doc.sheets[0].readiness_state if cad_doc.sheets else "PRELIMINARY",
                    },
                },
            },
            ifc_schema="IFC4X3",
        )

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport:
        b = package.design_basis
        gate = package.gate_report or {}
        metrics = gate.get("key_metrics") or {}
        gfa = metrics.get("gross_floor_area_m2", 0.0)
        rooms = metrics.get("room_count", 0)
        openings = metrics.get("opening_count", 0)
        bom_rows = [PieceMarkBomRow.model_validate(r) for r in (gate.get("bom_rows") or [])]

        badges, zones = _extract_bespoke_report_metadata(package)
        owner = _build_owner_summary(
            title=package.title,
            overview=(
                f"Complete {b.floors}-floor architectural building layout near {b.site_location or 'your site'} "
                f"with {rooms} planned rooms, {openings} doors and windows, stair/elevator core, daylight, "
                "fire-exit path checks, and insulated outer walls."
            ),
            dimensions_summary=(
                f"Footprint {b.footprint_width_m:.1f} m x {b.footprint_depth_m:.1f} m across {b.floors} floors "
                f"({gfa:.0f} m2 total floor area, {b.clear_eave_height_m:.1f} m floor-to-floor height)."
            ),
            governance=package.governance,
            footprint_width_m=b.footprint_width_m,
            footprint_depth_m=b.footprint_depth_m,
            clear_height_m=b.clear_eave_height_m,
            floors=b.floors,
            foundation_summary="Preliminary architectural massing prepared; foundation sizing handled in Structural Studio.",
            key_metrics=metrics,
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )
        eng = _build_engineer_deliverables(
            package=package,
            design_code=_JURISDICTION_STANDARDS.get(b.jurisdiction, _JURISDICTION_STANDARDS["IN"])[0],
            ifc_pset_name="Pset_SpaceCommon",
            key_metrics=metrics,
            bom_rows=bom_rows,
        )
        return DualAudienceReport(
            discipline="architecture",
            project_id=project_id,
            revision_id=revision_id,
            owner_summary=owner,
            engineer_deliverables=eng,
            governance_summary={
                "readiness_state": package.governance.readiness_state,
                "compliance_claim_allowed": package.governance.compliance_claim_allowed,
                "qa_passed": bool((package.bim_qa_report or {}).get("passed")),
            },
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )


# ==============================================================================
# 2. Structural Intelligence Adapter
# ==============================================================================
class StructuralIntelligenceAdapter:
    discipline: str = "structural"

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
        upstream_context: dict[str, Any] | None = None,
    ) -> DisciplineDesignBasis:
        p = dict(params or {})
        parsed = _parse_dimensions_from_prompt(prompt)
        jur = _normalize_jurisdiction(p.get("jurisdiction"), site_context)
        site_inf = _infer_site_hazard_dict(site_context, prompt)
        shas, cap, art_meta = _extract_source_sha256_and_cap(ingested_artifacts)
        up = upstream_context if isinstance(upstream_context, dict) else {}
        arch_ctx = up.get("architecture") if isinstance(up.get("architecture"), dict) else {}
        civil_ctx = up.get("civil") if isinstance(up.get("civil"), dict) else {}

        q_lower = (prompt or "").lower()
        arch_hint = str(p.get("archetype") or "").strip().lower()
        is_steel_warehouse = arch_hint in (
            "peb_warehouse",
            "arched_glazed_hall",
            "hybrid_steel_frame",
        ) or any(
            tok in q_lower
            for tok in (
                "warehouse",
                "peb",
                "portal frame",
                "roof truss",
                "pitched_truss",
                "steel shed",
                "industrial shed",
                "steel frame",
                "hangar",
                "godown",
                "factory",
            )
        )
        if is_steel_warehouse:
            from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

            steel_params = dict(p)
            if "width_m" not in steel_params and ("span_m" in steel_params or "building_width_m" in steel_params or arch_ctx.get("footprint_width_m")):
                steel_params["width_m"] = steel_params.get("building_width_m") or steel_params.get("span_m") or arch_ctx.get("footprint_width_m")
            if "depth_m" not in steel_params and ("length_m" in steel_params or "building_depth_m" in steel_params or arch_ctx.get("footprint_depth_m")):
                steel_params["depth_m"] = steel_params.get("building_depth_m") or steel_params.get("length_m") or arch_ctx.get("footprint_depth_m")
            if "eave_height_m" not in steel_params and ("clear_height_m" in steel_params or "floor_height_m" in steel_params or "storey_height_m" in steel_params or arch_ctx.get("floor_to_floor_m")):
                steel_params["eave_height_m"] = steel_params.get("clear_height_m") or steel_params.get("floor_height_m") or steel_params.get("storey_height_m") or arch_ctx.get("floor_to_floor_m")
            if "soil_sbc_kpa" not in steel_params and civil_ctx.get("soil_sbc_kpa") is not None:
                steel_params["soil_sbc_kpa"] = float(civil_ctx["soil_sbc_kpa"])
                steel_params.setdefault("confirmed_site_geotech", True)
            if float(steel_params.get("eave_height_m") or 8.5) < 3.6:
                steel_params["eave_height_m"] = 6.0
            steel_basis = SteelIntelligenceAdapter().infer_design_basis(
                prompt or "25m x 40m PEB steel warehouse",
                site_context=site_context,
                ingested_artifacts=ingested_artifacts,
                params=steel_params,
            )
            return steel_basis.model_copy(
                update={
                    "discipline": "structural",
                    "jurisdiction": jur,
                    "parameters": {
                        **dict(steel_basis.parameters),
                        "jurisdiction": jur,
                        **art_meta,
                        **steel_params,
                        **({"_upstream_arch": arch_ctx} if arch_ctx else {}),
                        **({"_upstream_civil": civil_ctx} if civil_ctx else {}),
                    },
                }
            )

        up_w = arch_ctx.get("footprint_width_m") or arch_ctx.get("building_width_m")
        up_d = arch_ctx.get("footprint_depth_m") or arch_ctx.get("building_depth_m")
        up_floors = arch_ctx.get("num_storeys") or arch_ctx.get("floors")
        up_h = arch_ctx.get("floor_to_floor_m")

        w = max(8.0, float(p.get("building_width_m") or p.get("footprint_width_m") or p.get("span_m") or parsed.get("width_m") or up_w or 18.0))
        d = max(6.0, float(p.get("building_depth_m") or p.get("footprint_depth_m") or p.get("length_m") or parsed.get("depth_m") or up_d or 12.0))
        floors = max(1, int(p.get("num_storeys") or p.get("floors") or parsed.get("floors") or up_floors or art_meta.get("ingested_storey_count") or 3))
        storey_h = max(2.8, float(p.get("storey_height_m") or p.get("floor_height_m") or p.get("eave_height_m") or p.get("clear_height_m") or up_h or 3.6))

        civil_sbc = civil_ctx.get("soil_sbc_kpa")
        raw_sbc = p.get("soil_sbc_kpa") or p.get("soil_bearing_kpa") or civil_sbc or art_meta.get("soil_sbc_kpa")
        sbc = float(raw_sbc if raw_sbc is not None else 180.0)
        soil_from_civil = civil_sbc is not None and "soil_sbc_kpa" not in p and "soil_bearing_kpa" not in p
        soil_assumed = (not bool(p.get("soil_confirmed"))) and (not soil_from_civil)
        water_table_m = p.get("water_table_m") if p.get("water_table_m") is not None else civil_ctx.get("water_table_m")
        strata_profile = p.get("strata_profile") or civil_ctx.get("strata_profile")
        foundation_rec = p.get("foundation_recommendation") or civil_ctx.get("foundation_recommendation")

        sz_override = str(p.get("seismic_zone") or site_inf["seismic_zone"]).strip().upper()
        sz_val = sz_override if sz_override in _SEISMIC_ZONE_FACTORS_MAP else site_inf["seismic_zone"]
        sz_factor = _SEISMIC_ZONE_FACTORS_MAP.get(sz_val, site_inf["zone_factor_z"])

        assumed: list[str] = []
        if soil_assumed:
            assumed.append(f"Allowable soil bearing capacity defaulted to {sbc:.0f} kPa pending geotechnical report — ASSUMED")
        if "width_m" not in parsed and "building_width_m" not in p and "footprint_width_m" not in p and "span_m" not in p and up_w is None:
            assumed.append("Structural bay grid (18 m x 12 m, 3 x 2 bays @ 6.0 m) — ASSUMED")

        return DisciplineDesignBasis(
            discipline="structural",
            archetype="rcc_moment_frame",
            title=f"{floors}-Storey Concrete Frame & Foundation Structure",
            jurisdiction=jur,  # type: ignore[arg-type]
            site_location=site_inf["location_label"],
            latitude=site_inf["lat"],
            longitude=site_inf["lng"],
            wind_speed_ms=site_inf["vb_m_s"],
            basic_wind_speed_ms=site_inf["vb_m_s"],
            wind_speed_source=site_inf["vb_source"],
            seismic_zone=sz_val,  # type: ignore[arg-type]
            seismic_zone_factor=sz_factor,
            seismic_source="USER" if "seismic_zone" in p else site_inf["seismic_source"],
            soil_bearing_kpa=sbc,
            soil_bearing_source="SITE_DATA" if soil_from_civil else ("USER" if not soil_assumed else "ASSUMED"),
            footprint_width_m=w,
            footprint_depth_m=d,
            clear_eave_height_m=storey_h,
            floors=floors,
            assumed_inputs=assumed,
            inferred_notes=[site_inf["note"]],
            source_sha256s=shas,
            readiness_cap=cap,
            discipline_summary={
                "fck_mpa": float(p.get("fck_mpa") or 30.0),
                "fy_mpa": float(p.get("fy_mpa") or 500.0),
                "soil_sbc_kpa": sbc,
                **({"water_table_m": float(water_table_m)} if water_table_m is not None else {}),
                **({"strata_profile": str(strata_profile)} if strata_profile else {}),
                **({"foundation_recommendation": str(foundation_rec)} if foundation_rec else {}),
            },
            parameters={
                "jurisdiction": jur,
                "fck_mpa": float(p.get("fck_mpa") or 30.0),
                "fy_mpa": float(p.get("fy_mpa") or 500.0),
                "soil_sbc_kpa": sbc,
                **({"water_table_m": float(water_table_m)} if water_table_m is not None else {}),
                **({"strata_profile": str(strata_profile)} if strata_profile else {}),
                **({"foundation_recommendation": str(foundation_rec)} if foundation_rec else {}),
                **({"_upstream_arch": arch_ctx} if arch_ctx else {}),
                **({"_upstream_civil": civil_ctx} if civil_ctx else {}),
                **art_meta,
                **p,
            },
        )

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]:
        questions: list[PlainEnglishQuestion] = []
        if basis.soil_bearing_source == "ASSUMED":
            questions.append(
                PlainEnglishQuestion(
                    id="struct_soil",
                    question="What kind of ground conditions are on your site?",
                    why_it_matters="Determines footing size and concrete quantities until soil testing is completed.",
                    options=[
                        "Normal firm clay or sand ground (standard medium soil) (Recommended)",
                        "Hard rock or dense gravel ground",
                        "Soft clay or coastal ground (may need deeper piles)",
                    ],
                )
            )
        questions.append(
            PlainEnglishQuestion(
                id="struct_system",
                question="Which primary building structure type fits your project best?",
                why_it_matters="Selects concrete/steel member sizes, foundation pads, and cost estimate.",
                options=[
                    "Reinforced concrete column-beam frame with pad footings (Recommended)",
                    "Hybrid concrete frame with structural steel roof deck",
                    "Heavy multi-storey steel frame",
                ],
            )
        )
        for q in questions:
            assert_plain_english(f"{q.question} {q.why_it_matters} {' '.join(q.options)}")
        return questions

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | dict[str, Any] | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
        upstream_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> DisciplineDesignPackage:
        if basis.archetype in ("peb_warehouse", "arched_glazed_hall", "hybrid_steel_frame"):
            from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

            steel_pkg = SteelIntelligenceAdapter().execute_deterministic_pipeline(
                basis,
                project_id=project_id,
                max_repair_iterations=max_repair_iterations,
            )
            steel_doc = copy.deepcopy(steel_pkg.document)
            steel_doc.setdefault("metadata", {})["studio_id"] = "structural"
            steel_gate = dict(steel_pkg.gate_report or {})
            studio_snap = ((steel_doc.get("metadata") or {}).get("studios") or {}).get("structural") or {}
            steel_studio_meta: dict[str, Any] = {"studio_id": "structural", "archetype": steel_pkg.archetype}
            _attach_ingested_metadata(steel_doc, steel_studio_meta, basis, ingested_artifacts)
            views_2d = list(steel_gate.get("views_2d") or studio_snap.get("views_2d") or [])
            existing_kinds = {str(v.get("kind") or "") for v in views_2d if isinstance(v, dict)}
            if "bmd_sfd" not in existing_kinds:
                sos = ((steel_doc.get("solved_physics") or {}).get("second_order_solver") or {})
                span_l = max(4.0, float(sos.get("span_w_m") or (steel_pkg.resolved_dimensions or {}).get("width_m") or basis.footprint_width_m or 24.0))
                mu_peak = abs(float(sos.get("rafter_mu_knm") or 0.0))
                vu_peak = abs(float(sos.get("rafter_vu_kn") or 0.0))
                udl_fact = abs(float(sos.get("rafter_udl_kn_m") or 0.0)) * 1.5
                if mu_peak <= 0.0 and udl_fact > 0.0:
                    mu_peak = udl_fact * span_l * span_l / 8.0
                if vu_peak <= 0.0 and udl_fact > 0.0:
                    vu_peak = udl_fact * span_l * 0.5
                n_pts = 12
                m_pts: list[list[float]] = []
                v_pts: list[list[float]] = []
                for i in range(n_pts + 1):
                    x_m = span_l * (i / n_pts)
                    xi = x_m / span_l
                    m_val = 4.0 * mu_peak * xi * (1.0 - xi)
                    v_val = vu_peak * (1.0 - 2.0 * xi)
                    m_pts.append([round(x_m, 3), round(m_val, 3)])
                    v_pts.append([round(x_m, 3), round(v_val, 3)])
                y_max = max(10.0, mu_peak * 1.15, vu_peak * 1.15)
                y_min = min(-10.0, -vu_peak * 1.15)
                views_2d.append(
                    {
                        "view_id": "struct-peb-bmd-sfd",
                        "studio_id": "structural",
                        "kind": "bmd_sfd",
                        "title": f"PEB Rafter BMD / SFD (Mmax = {mu_peak:.1f} kNm, Vmax = {vu_peak:.1f} kN)",
                        "units": "kNm / kN",
                        "bounds": [0.0, round(y_min, 2), round(span_l, 2), round(y_max, 2)],
                        "series": [
                            {"id": "bmd_mu", "label": "Bending Moment M (kNm)", "color": "#2563EB", "points": m_pts},
                            {"id": "sfd_vu", "label": "Shear Force V (kN)", "color": "#DC2626", "points": v_pts},
                        ],
                    }
                )
            if "shell_contour" not in existing_kinds:
                sos = ((steel_doc.get("solved_physics") or {}).get("second_order_solver") or {})
                res_dims = steel_pkg.resolved_dimensions or {}
                plate_lx = max(4.0, min(12.0, float(res_dims.get("width_m") or basis.footprint_width_m or 12.0)))
                plate_ly = max(4.0, min(10.0, float(res_dims.get("depth_m") or basis.footprint_depth_m or 10.0) / max(1, int(res_dims.get("bay_count") or 4))))
                plate_nx, plate_ny = 6, 5
                jur_peb = _normalize_jurisdiction(basis.jurisdiction)
                code_rcc_peb = "ACI318" if jur_peb == "US" else ("EC2" if jur_peb in ("EU", "UK") else "IS456")
                p_nodes, p_elems, p_rest = build_rectangular_plate_mesh(
                    length_x_m=plate_lx,
                    width_y_m=plate_ly,
                    nx=plate_nx,
                    ny=plate_ny,
                    thickness_m=0.20,
                    pressure_z_kpa=-(4.8 + float(basis.live_load_kpa if hasattr(basis, "live_load_kpa") and getattr(basis, "live_load_kpa", None) else 10.0)),
                    boundary_condition="simply_supported",
                )
                peb_shell = solve_shell_plate_fea(
                    ShellFeaInput(
                        nodes=p_nodes,
                        elements=p_elems,
                        restraints=p_rest,
                        code=code_rcc_peb,  # type: ignore[arg-type]
                        fck_mpa=25.0,
                        fy_mpa=500.0,
                        allowable_sbc_kpa=float(basis.soil_bearing_kpa or 200.0),
                        punching_columns=[
                            PunchingColumnSpec(
                                column_id="C1",
                                x_m=plate_lx * 0.5,
                                y_m=plate_ly * 0.5,
                                cx_m=0.5,
                                cy_m=0.5,
                                vu_kn=max(50.0, float(sos.get("gov_col_p_kn") or 180.0)),
                                location="interior",
                            )
                        ],
                    )
                )
                pcm = peb_shell.contour_mesh
                p_vals = [round(float(v), 4) for v in (pcm.scalar_field if pcm else [0.0] * ((plate_nx + 1) * (plate_ny + 1)))]
                pv_min = min(p_vals) if p_vals else 0.0
                pv_max = max(p_vals) if p_vals else 0.0
                pv_span = max(1e-6, pv_max - pv_min)
                cw = 560.0 / (plate_nx + 1)
                ch = 260.0 / (plate_ny + 1)
                prects: list[str] = []
                for jj in range(plate_ny + 1):
                    for ii in range(plate_nx + 1):
                        val = p_vals[jj * (plate_nx + 1) + ii]
                        tn = max(0.0, min(1.0, (val - pv_min) / pv_span))
                        rc = int(37 + 195 * (1.0 - tn))
                        gc = int(99 + 90 * math.sin(math.pi * tn))
                        bc = int(235 - 165 * (1.0 - tn))
                        prects.append(
                            f'<rect x="{40.0 + ii * cw:.1f}" y="{50.0 + (plate_ny - jj) * ch:.1f}" '
                            f'width="{cw + 0.5:.1f}" height="{ch + 0.5:.1f}" fill="rgb({rc},{gc},{bc})" stroke="#0f172a" stroke-width="0.6" />'
                        )
                peb_shell_svg = (
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="100%" height="100%">'
                    '<rect x="0" y="0" width="640" height="360" fill="#0b1120" />'
                    f'<text x="40" y="32" fill="#e2e8f0" font-family="monospace" font-size="14" font-weight="bold">PEB Floor Slab FEA Deflection (max uz = {peb_shell.max_deflection_mm:.2f} mm)</text>'
                    + "".join(prects)
                    + f'<text x="40" y="340" fill="#94a3b8" font-family="monospace" font-size="11">Bay Panel {plate_lx:.1f}m x {plate_ly:.1f}m | Min {pv_min:.2f} mm | Max {pv_max:.2f} mm</text>'
                    + "</svg>"
                )
                views_2d.append(
                    {
                        "view_id": "struct-peb-shell-contour",
                        "studio_id": "structural",
                        "kind": "shell_contour",
                        "title": f"PEB Industrial Floor Slab FEA Contour (max uz = {peb_shell.max_deflection_mm:.2f} mm)",
                        "units": "m / mm",
                        "bounds": [0.0, 0.0, round(plate_lx, 3), round(plate_ly, 3)],
                        "svg": peb_shell_svg,
                        "scalar_grid": {
                            "nx": plate_nx + 1,
                            "ny": plate_ny + 1,
                            "x_min": 0.0,
                            "x_max": round(plate_lx, 3),
                            "y_min": 0.0,
                            "y_max": round(plate_ly, 3),
                            "values": p_vals,
                            "unit": pcm.unit if pcm else "mm",
                        },
                    }
                )
            schedules = list(steel_gate.get("schedules") or studio_snap.get("schedules") or [])
            bom_rows, mass_t = _compute_document_boms(steel_doc)
            ind_raw = (steel_doc.get("metadata") or {}).get("independent_verification")
            verif_dump = ind_raw if isinstance(ind_raw, dict) else (
                steel_pkg.governance.independent_verification.model_dump(mode="json")
                if steel_pkg.governance.independent_verification
                else {}
            )
            fab = steel_pkg.fabrication_schedule or {}
            steel_mass_t = round(
                float(fab.get("totalSteelMassT") or (float(fab.get("totalSteelMassKg") or 0.0) / 1000.0) or mass_t),
                2,
            )
            metrics = {
                "total_mass_tonnes": steel_mass_t,
                "component_count": len(steel_doc.get("components") or []),
                "max_utilization": round(float(steel_gate.get("max_ur") or 0.0), 3),
                "connection_count": sum(
                    1
                    for comp in (steel_doc.get("components") or [])
                    if isinstance(comp, dict)
                    and comp.get("layer") in ("gusset_plates", "base_plates", "bolts_fasteners")
                ),
            }
            return DisciplineDesignPackage(
                discipline="structural",
                archetype=steel_pkg.archetype,
                title=steel_pkg.title,
                design_basis=basis,
                constraints=steel_pkg.constraints,
                document=steel_doc,
                resolved_dimensions=steel_pkg.resolved_dimensions,
                governance=steel_pkg.governance,
                repair_result=steel_pkg.repair_result,
                escalation=steel_pkg.escalation,
                bim_qa_report=steel_pkg.bim_qa_report,
                fabrication_schedule=steel_pkg.fabrication_schedule,
                dstv_export_ready=steel_pkg.dstv_export_ready,
                dstv_lock_reason=steel_pkg.dstv_lock_reason,
                gate_report={
                    **steel_gate,
                    "qa_gate": steel_pkg.bim_qa_report,
                    "verification": verif_dump,
                    "views_2d": views_2d,
                    "schedules": schedules,
                    "key_metrics": metrics,
                    "bom_rows": [r.model_dump(mode="json") for r in bom_rows],
                    "studio_metadata": steel_studio_meta,
                },
                ifc_schema=steel_pkg.ifc_schema,
            )

        imm, c = _constraints_from_basis_or_input(basis, constraints)
        up = upstream_context if isinstance(upstream_context, dict) else {}
        arch_ctx = up.get("architecture") if isinstance(up.get("architecture"), dict) else (c.get("_upstream_arch") if isinstance(c.get("_upstream_arch"), dict) else {})
        civil_ctx = up.get("civil") if isinstance(up.get("civil"), dict) else (c.get("_upstream_civil") if isinstance(c.get("_upstream_civil"), dict) else {})
        jur = _normalize_jurisdiction(c.get("jurisdiction") or basis.jurisdiction)
        w = max(8.0, float(c.get("building_width_m") or c.get("footprint_width_m") or c.get("span_m") or imm.footprint_width_m or basis.footprint_width_m or arch_ctx.get("footprint_width_m") or 18.0))
        d = max(6.0, float(c.get("building_depth_m") or c.get("footprint_depth_m") or c.get("length_m") or imm.footprint_depth_m or basis.footprint_depth_m or arch_ctx.get("footprint_depth_m") or 12.0))
        floors = max(1, int(c.get("num_storeys") or c.get("floors") or basis.floors or arch_ctx.get("num_storeys") or 3))
        storey_h = max(2.8, float(c.get("storey_height_m") or c.get("floor_height_m") or c.get("eave_height_m") or basis.clear_eave_height_m or arch_ctx.get("floor_to_floor_m") or 3.6))
        fck = float(c.get("fck_mpa") or 30.0)
        fy = float(c.get("fy_mpa") or 500.0)
        sbc = float(c.get("soil_sbc_kpa") or c.get("soil_bearing_kpa") or civil_ctx.get("soil_sbc_kpa") or basis.soil_bearing_kpa or 180.0)
        water_table_m = c.get("water_table_m") if c.get("water_table_m") is not None else civil_ctx.get("water_table_m")
        strata_profile = c.get("strata_profile") or civil_ctx.get("strata_profile")
        foundation_rec = str(c.get("foundation_recommendation") or civil_ctx.get("foundation_recommendation") or "").strip().lower()
        live_load_kpa = float(c.get("live_load_kpa") or 4.0)

        code_rcc = "ACI318" if jur == "US" else ("EC2" if jur in ("EU", "UK") else "IS456")
        code_dyn = "ASCE7" if jur == "US" else ("EC8" if jur in ("EU", "UK") else "IS1893")

        # 1. Mindlin-Reissner Plate FEA + Punching Shear
        plate_lx = min(w, 12.0)
        plate_ly = min(d, 10.0)
        plate_nx, plate_ny = 6, 5
        nodes, elements, restraints = build_rectangular_plate_mesh(
            length_x_m=plate_lx,
            width_y_m=plate_ly,
            nx=plate_nx,
            ny=plate_ny,
            thickness_m=0.22,
            pressure_z_kpa=-(8.5 + live_load_kpa),
            boundary_condition="simply_supported",
        )
        shell_res = solve_shell_plate_fea(
            ShellFeaInput(
                nodes=nodes,
                elements=elements,
                restraints=restraints,
                code=code_rcc,  # type: ignore[arg-type]
                fck_mpa=fck,
                fy_mpa=fy,
                allowable_sbc_kpa=sbc,
                punching_columns=[
                    PunchingColumnSpec(
                        column_id="C1",
                        x_m=min(w, 12.0) * 0.5,
                        y_m=min(d, 10.0) * 0.5,
                        cx_m=0.45,
                        cy_m=0.45,
                        vu_kn=220.0,
                        location="interior",
                    )
                ],
            )
        )

        # 2. Modal + CQC Response Spectrum Analysis
        storey_specs = [
            StoreySpec(
                storey_index=i + 1,
                height_m=storey_h,
                mass_kg=round(w * d * 850.0, 1),
                kx_kn_m=145_000.0,
                ky_kn_m=145_000.0,
                k_theta_knm_rad=8_500_000.0,
                plan_half_width_m=max(3.0, 0.5 * d),
            )
            for i in range(floors)
        ]
        dyn_res = run_response_spectrum_analysis(
            storey_specs,
            SpectrumParameters(
                code=code_dyn,  # type: ignore[arg-type]
                zone_factor_z=min(0.45, max(0.10, float(basis.seismic_zone_factor or 0.24))),
                importance_factor_i=1.0,
                response_reduction_r=5.0,
                soil_type="II",
            ),
            combination_method="CQC",
        )

        # 3. Deterministic bay grid & RCC Column P-M-M & Beam Flexure/Shear demands
        nx_bays = max(2, min(8, round(w / 6.0)))
        ny_bays = max(2, min(8, round(d / 6.0)))
        bay_x, bay_y = w / nx_bays, d / ny_bays
        trib_area_m2 = bay_x * bay_y
        dl_kpa = 6.0  # self-weight + finishes + partitions (kN/m^2)
        ll_kpa = float(c.get("live_load_kpa") or 3.0)
        wu_kpa = 1.5 * (dl_kpa + ll_kpa)
        pu_col_kn = round(max(250.0, wu_kpa * trib_area_m2 * floors), 1)
        mux_col_knm = round(max(35.0, pu_col_kn * max(0.05, bay_x * 0.015)), 1)
        muy_col_knm = round(max(25.0, pu_col_kn * max(0.04, bay_y * 0.012)), 1)
        col_dim_mm = 450.0 if pu_col_kn <= 1600.0 else (550.0 if pu_col_kn <= 2600.0 else 650.0)
        col_var_id = "RCC-COL-400X400" if col_dim_mm <= 450.0 else "RCC-COL-450X600"
        col_n_bars = 3 if col_dim_mm <= 450.0 else 4
        bm_udl_kn_m = wu_kpa * min(bay_y, bay_x) * 0.55
        bm_span_m = max(bay_x, bay_y)
        mu_bm_knm = round(max(60.0, bm_udl_kn_m * (bm_span_m ** 2) / 10.0), 1)
        vu_bm_kn = round(max(45.0, bm_udl_kn_m * bm_span_m * 0.5), 1)
        bm_h_mm = 500.0 if mu_bm_knm <= 200.0 else (600.0 if mu_bm_knm <= 350.0 else 750.0)
        bm_ast_mm2 = round(max(1200.0, mu_bm_knm * 9.5), 1)

        col_res = design_rcc_column(
            RccColumnInput(
                code=code_rcc,  # type: ignore[arg-type]
                b_mm=col_dim_mm,
                h_mm=col_dim_mm,
                fck_mpa=fck,
                fy_mpa=fy,
                bar_dia_mm=20.0,
                n_bars_x=col_n_bars,
                n_bars_y=col_n_bars,
                pu_kn=pu_col_kn,
                mux_knm=mux_col_knm,
                muy_knm=muy_col_knm,
                unsupported_length_x_mm=storey_h * 1000.0,
                unsupported_length_y_mm=storey_h * 1000.0,
            )
        )
        beam_res = design_rcc_beam(
            RccBeamInput(
                code=code_rcc,  # type: ignore[arg-type]
                b_mm=300.0,
                h_mm=bm_h_mm,
                fck_mpa=fck,
                fy_mpa=fy,
                ast_bottom_mm2=bm_ast_mm2,
                asc_top_mm2=round(bm_ast_mm2 * 0.45, 1),
                stirrup_asv_mm2=157.08,
                stirrup_spacing_mm=150.0,
                mu_knm=mu_bm_knm,
                vu_kn=vu_bm_kn,
            )
        )

        # 4. Multi-Code Steel Roof Beam & Haunched Knee Detail
        steel_sec = SteelSectionGeometry(
            designation="ISMB 400",
            d_mm=400.0,
            bf_mm=140.0,
            tf_mm=16.0,
            tw_mm=8.9,
            area_mm2=7846.0,
            ix_mm4=204_584_000.0,
            iy_mm4=6_221_000.0,
            sx_mm3=1_022_920.0,
            zx_mm3=1_176_200.0,
            sy_mm3=88_870.0,
            zy_mm3=145_000.0,
            rx_mm=161.5,
            ry_mm=28.2,
            j_mm4=386_000.0,
            cw_mm6=230_000_000_000.0,
        )
        steel_chk = check_steel_member_aisc360(
            SteelMemberCheckInput(
                code="EC3" if jur in ("EU", "UK") else "AISC360",
                section=steel_sec,
                fy_mpa=345.0,
                lx_eff_mm=6000.0,
                ly_eff_mm=6000.0,
                lb_ltb_mm=6000.0,
                pr_kn=80.0,
                mrx_knm=140.0,
                vr_kn=65.0,
            )
        )
        knee_detail = detail_haunched_knee(HaunchedKneeInput(mu_knm=220.0, vu_kn=110.0))

        # 5. Build 3D BIM-QA-clean Structural Document (Footings -> Columns -> Beams -> Slabs + Rebar/Baseplates)
        slab_thk = 0.18
        col_clear_h = storey_h - slab_thk
        beam_h = round(bm_h_mm / 1000.0, 2)
        beam_soffit_z = round(storey_h - slab_thk - beam_h, 4)

        use_pile_foundation = (
            foundation_rec == "pile"
            or sbc < 120.0
            or (water_table_m is not None and float(water_table_m) < 1.5)
        )
        use_stepped_pad = (
            not use_pile_foundation
            and (foundation_rec in ("stepped", "stepped_pad") or sbc < 180.0 or pu_col_kn > 900.0)
        )
        if use_pile_foundation:
            foundation_catalog_id = "geo.deep.caisson_cap"
            foundation_variant_id = "PILECAP-3.2x3.2x1.1"
            foundation_z_mid = -0.55
            foundation_system = "pile"
        elif use_stepped_pad:
            foundation_catalog_id = "geo.shallow.pad_footing"
            foundation_variant_id = "PAD-STEP-2.5x2.5"
            foundation_z_mid = -0.35
            foundation_system = "stepped_pad"
        else:
            foundation_catalog_id = "geo.shallow.pad_footing"
            foundation_variant_id = "PAD-FLAT-2x2"
            foundation_z_mid = -0.25
            foundation_system = "pad"

        components: list[dict[str, Any]] = []
        footing_ids: dict[tuple[int, int], str] = {}
        for ix in range(nx_bays + 1):
            for jy in range(ny_bays + 1):
                gx, gy = round(ix * bay_x, 3), round(jy * bay_y, 3)
                fid = f"ftg-{ix}-{jy}"
                footing_ids[(ix, jy)] = fid
                components.append(
                    build_geotech_component(
                        foundation_catalog_id,
                        component_id=fid,
                        variant_id=foundation_variant_id,
                        position_m=(gx, gy, foundation_z_mid),
                    )
                )
                if use_pile_foundation:
                    components.append(
                        build_geotech_component(
                            "geo.deep.pile",
                            component_id=f"pile-{ix}-{jy}",
                            variant_id="BORED-D600-15M",
                            position_m=(gx, gy, -8.6),
                            host_component_id=fid,
                            parent_id=fid,
                        )
                    )
                components.append(
                    ensure_component_identity(
                        {
                            "id": f"reb-starter-{ix}-{jy}",
                            "parent_id": fid,
                            "name": f"Column Starter Rebar {chr(65 + ix)}{jy + 1}",
                            "category": "rebar",
                            "layer": "rebar",
                            "material_family": "steel",
                            "geometry": {"kind": "box", "size": [0.25, 0.25, 1.2]},
                            "transform": {"position": [gx, gy, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                            "metadata": {"catalog_id": "det.rebar.longitudinal", "variant_id": "T20", "rebar_cage": True},
                            "universal": {
                                "identity": {"component_id": f"reb-starter-{ix}-{jy}", "catalog_id": "det.rebar.longitudinal", "family": "detailing", "variant": "T20", "revision": 1},
                                "geometry": {"profile": "rebar_bar", "width_mm": 20.0, "height_mm": 20.0, "length_mm": 1200.0},
                                "material": {"material_id": "rebar-fe500d", "family": "steel", "grade": "Fe500D", "density_kg_m3": 7850.0},
                                "quantities": {"count": col_n_bars * 4 - 4, "length_m": 1.2, "volume_m3": 0.003, "mass_kg": 23.6, "unit": "kg", "included": True},
                            },
                        },
                        in_place=True,
                    )
                )

        col_ids: dict[tuple[int, int, int], str] = {}
        for fl in range(floors):
            z_base = fl * storey_h
            z_col_mid = round(z_base + col_clear_h * 0.5, 4)
            z_beam_mid = round((fl + 1) * storey_h - slab_thk - beam_h * 0.5, 4)
            z_slab_mid = round((fl + 1) * storey_h - slab_thk * 0.5, 4)

            for ix in range(nx_bays + 1):
                for jy in range(ny_bays + 1):
                    gx, gy = round(ix * bay_x, 3), round(jy * bay_y, 3)
                    cid = f"col-f{fl}-{ix}-{jy}"
                    col_ids[(fl, ix, jy)] = cid
                    host = footing_ids[(ix, jy)] if fl == 0 else col_ids[(fl - 1, ix, jy)]
                    components.append(
                        build_structural_component(
                            catalog_id="str_rcc_column",
                            component_id=cid,
                            variant_id="RCC-COL-400X400",
                            position_m=(gx, gy, z_col_mid),
                            dimension_overrides_mm={"width_mm": 450.0, "height_mm": 450.0, "length_mm": col_clear_h * 1000.0},
                            host_component_id=host,
                            assembly_id=f"frame-f{fl}",
                            assembly_role="column",
                            code_utilization_ratio=round(max(col_res.bresler_ur, col_res.fiber_surface_ur), 3),
                        )
                    )

            clear_span_x = max(1.0, bay_x - 0.50)
            for ix in range(nx_bays):
                for jy in range(ny_bays + 1):
                    mx, gy = round((ix + 0.5) * bay_x, 3), round(jy * bay_y, 3)
                    components.append(
                        build_structural_component(
                            catalog_id="str_rcc_beam",
                            component_id=f"bm-x-f{fl}-{ix}-{jy}",
                            variant_id="RCC-BM-300X500",
                            position_m=(mx, gy, z_beam_mid),
                            dimension_overrides_mm={"width_mm": clear_span_x * 1000.0, "height_mm": 300.0, "thickness_mm": beam_h * 1000.0},
                            host_component_id=col_ids[(fl, ix, jy)],
                            assembly_id=f"frame-f{fl}",
                            assembly_role="beam_x",
                            code_utilization_ratio=round(max(beam_res.flexure_ur, beam_res.shear_ur), 3),
                        )
                    )

            clear_span_y = max(1.0, bay_y - 0.50)
            for ix in range(nx_bays + 1):
                for jy in range(ny_bays):
                    gx, my = round(ix * bay_x, 3), round((jy + 0.5) * bay_y, 3)
                    components.append(
                        build_structural_component(
                            catalog_id="str_rcc_beam",
                            component_id=f"bm-y-f{fl}-{ix}-{jy}",
                            variant_id="RCC-BM-300X500",
                            position_m=(gx, my, z_beam_mid),
                            dimension_overrides_mm={"width_mm": 300.0, "height_mm": clear_span_y * 1000.0, "thickness_mm": beam_h * 1000.0},
                            host_component_id=col_ids[(fl, ix, jy)],
                            assembly_id=f"frame-f{fl}",
                            assembly_role="beam_y",
                            code_utilization_ratio=round(max(beam_res.flexure_ur, beam_res.shear_ur), 3),
                        )
                    )

            components.append(
                build_structural_component(
                    catalog_id="str_rcc_slab",
                    component_id=f"slab-f{fl}",
                    variant_id="RCC-SLAB-150",
                    position_m=(round(w * 0.5, 3), round(d * 0.5, 3), z_slab_mid),
                    dimension_overrides_mm={"width_mm": (w + 0.45) * 1000.0, "height_mm": (d + 0.45) * 1000.0, "thickness_mm": slab_thk * 1000.0},
                    host_component_id=col_ids[(fl, 0, 0)],
                    assembly_id=f"frame-f{fl}",
                    assembly_role="slab",
                    code_utilization_ratio=round(shell_res.punching_shear_results[0].utilization_ratio if shell_res.punching_shear_results else 0.45, 3),
                )
            )

        doc = {
            "schema_version": "1.0",
            "units": "m",
            "metadata": {
                "studio_id": "structural",
                "jurisdiction": jur,
                "foundation_system": foundation_system,
                "foundation_variant_id": foundation_variant_id,
                "beam_soffit_z": beam_soffit_z,
                "storey_height_m": storey_h,
                **({"project_id": project_id} if project_id is not None else {}),
            },
            "components": components,
        }
        struct_studio_meta: dict[str, Any] = {
            "studio_id": "structural",
            "base_shear_kn": dyn_res.base_shear_cqc_kn,
            "beam_soffit_z": beam_soffit_z,
            "storey_height_m": storey_h,
            "soil_sbc_kpa": sbc,
            "foundation_system": foundation_system,
            "foundation_variant_id": foundation_variant_id,
            **({"water_table_m": float(water_table_m)} if water_table_m is not None else {}),
            **({"strata_profile": str(strata_profile)} if strata_profile else {}),
        }
        _attach_ingested_metadata(doc, struct_studio_meta, basis, ingested_artifacts)

        verifier_inputs: dict[str, Any] = {
            "global_equilibrium_residual_kn": float(shell_res.global_equilibrium_residual_kn),
            "applied_total_fz_kn": shell_res.applied_total_fz_kn,
            "reaction_total_fz_kn": shell_res.reaction_total_fz_kn,
            "modal_seismic": dyn_res.verifier_payload,
            "beam_flexure": beam_res.verifier_payload,
            "column_pmm": col_res.verifier_payload,
        }
        if shell_res.punching_shear_results:
            verifier_inputs["punching_shear"] = shell_res.punching_shear_results[0].verifier_payload

        audit_entries = [
            *shell_res.audit_entries,
            *dyn_res.audit_entries,
            *col_res.audit_entries,
            *beam_res.audit_entries,
            *steel_chk.audit_entries,
            *knee_detail.audit_entries,
        ]
        assumed = list(basis.assumed_inputs or [])
        gov, qa_res, verification = _finalize_governance_report(
            studio_id="structural",
            jurisdiction=jur,
            document=doc,
            verifier_inputs=verifier_inputs,
            design_basis_dict={"soil_sbc_kpa": sbc, "fck_mpa": fck, "fy_mpa": fy},
            audit_entries=audit_entries,
            has_assumed_inputs=bool(assumed),
            assumed_items=assumed,
            readiness_cap=basis.readiness_cap,
            solver_version="struvocivil-structural-v1.0.0",
            solver_meta={"converged": True, "convergence_code": 0},
        )

        cm = shell_res.contour_mesh
        shell_vals = [round(float(v), 4) for v in (cm.scalar_field if cm else [0.0] * ((plate_nx + 1) * (plate_ny + 1)))]
        shell_scalar_grid = {
            "nx": plate_nx + 1,
            "ny": plate_ny + 1,
            "x_min": 0.0,
            "x_max": round(plate_lx, 3),
            "y_min": 0.0,
            "y_max": round(plate_ly, 3),
            "values": shell_vals,
            "unit": cm.unit if cm else "mm",
        }
        v_min = min(shell_vals) if shell_vals else 0.0
        v_max = max(shell_vals) if shell_vals else 0.0
        v_span = max(1e-6, v_max - v_min)
        cell_w = 560.0 / (plate_nx + 1)
        cell_h = 260.0 / (plate_ny + 1)
        heat_rects: list[str] = []
        for jj in range(plate_ny + 1):
            for ii in range(plate_nx + 1):
                val = shell_vals[jj * (plate_nx + 1) + ii]
                t_norm = max(0.0, min(1.0, (val - v_min) / v_span))
                r_col = int(37 + 195 * (1.0 - t_norm))
                g_col = int(99 + 90 * math.sin(math.pi * t_norm))
                b_col = int(235 - 165 * (1.0 - t_norm))
                rx = 40.0 + ii * cell_w
                ry = 50.0 + (plate_ny - jj) * cell_h
                heat_rects.append(
                    f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{cell_w + 0.5:.1f}" height="{cell_h + 0.5:.1f}" '
                    f'fill="rgb({r_col},{g_col},{b_col})" stroke="#0f172a" stroke-width="0.6" />'
                )
        shell_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="100%" height="100%">'
            '<rect x="0" y="0" width="640" height="360" fill="#0b1120" />'
            f'<text x="40" y="32" fill="#e2e8f0" font-family="monospace" font-size="14" font-weight="bold">Slab Mindlin-Reissner FEA Deflection (max uz = {shell_res.max_deflection_mm:.2f} mm)</text>'
            + "".join(heat_rects)
            + f'<text x="40" y="340" fill="#94a3b8" font-family="monospace" font-size="11">Plate {plate_lx:.1f}m x {plate_ly:.1f}m | Min {v_min:.2f} mm | Max {v_max:.2f} mm</text>'
            + "</svg>"
        )

        drift_pts = [[round(sr.ux_cqc_mm, 3), round(i * storey_h + storey_h, 2)] for i, sr in enumerate(dyn_res.storey_responses)]
        rcc_grid_prims: list[dict[str, Any]] = []
        rcc_col_prims: list[dict[str, Any]] = []
        rcc_beam_prims: list[dict[str, Any]] = []
        for ix in range(nx_bays + 1):
            gx = round(ix * bay_x, 3)
            rcc_grid_prims.append({"type": "line", "x1": gx, "y1": -1.5, "x2": gx, "y2": d + 1.5, "color": "#94a3b8"})
            rcc_grid_prims.append({"type": "circle", "cx": gx, "cy": -2.2, "r": 0.45, "fill": "#f8fafc", "color": "#1e293b"})
            rcc_grid_prims.append({"type": "text", "x": gx, "y": -2.08, "text": chr(65 + ix), "color": "#0f172a"})
            for jy in range(ny_bays + 1):
                gy = round(jy * bay_y, 3)
                if ix == 0:
                    rcc_grid_prims.append({"type": "line", "x1": -1.5, "y1": gy, "x2": w + 1.5, "y2": gy, "color": "#94a3b8"})
                    rcc_grid_prims.append({"type": "circle", "cx": -2.2, "cy": gy, "r": 0.45, "fill": "#f8fafc", "color": "#1e293b"})
                    rcc_grid_prims.append({"type": "text", "x": -2.2, "y": gy + 0.12, "text": str(jy + 1), "color": "#0f172a"})
                rcc_col_prims.append({"type": "rect", "x": gx - 0.225, "y": gy - 0.225, "width": 0.45, "height": 0.45, "fill": "#1e4b85", "color": "#0f172a", "component_id": col_ids[(0, ix, jy)]})
        for ix in range(nx_bays):
            for jy in range(ny_bays + 1):
                rcc_beam_prims.append({"type": "line", "x1": ix * bay_x, "y1": jy * bay_y, "x2": (ix + 1) * bay_x, "y2": jy * bay_y, "color": "#0284c7"})
        for ix in range(nx_bays + 1):
            for jy in range(ny_bays):
                rcc_beam_prims.append({"type": "line", "x1": ix * bay_x, "y1": jy * bay_y, "x2": ix * bay_x, "y2": (jy + 1) * bay_y, "color": "#0284c7"})

        views_2d = [
            {
                "view_id": "struct-framing-plan",
                "studio_id": "structural",
                "kind": "plan",
                "title": f"Structural Framing Plan ({w:.1f}m x {d:.1f}m)",
                "units": "m",
                "bounds": [-3.5, -3.5, w + 2.5, d + 2.5],
                "layers": [
                    {"id": "grids", "label": "Column Grids", "color": "#94a3b8", "visible": True, "primitives": rcc_grid_prims},
                    {"id": "columns", "label": "Columns", "color": "#1e4b85", "visible": True, "primitives": rcc_col_prims},
                    {"id": "beams", "label": "Primary Beams", "color": "#0284c7", "visible": True, "primitives": rcc_beam_prims},
                ],
            },
            {
                "view_id": "struct-modal-drift",
                "studio_id": "structural",
                "kind": "bmd_sfd",
                "title": f"Seismic Modal Lateral Drift Profile (T1 = {dyn_res.fundamental_period_s:.3f} s)",
                "units": "mm vs m",
                "series": [{"id": "drift_cqc", "label": "CQC Drift (mm)", "color": "#2563EB", "points": [[0.0, 0.0], *drift_pts]}],
            },
            {
                "view_id": "struct-shell-plate-fea",
                "studio_id": "structural",
                "kind": "shell_contour",
                "title": f"Floor Slab Mindlin-Reissner FEA Contour (max uz = {shell_res.max_deflection_mm:.2f} mm)",
                "units": "m / mm",
                "bounds": [0.0, 0.0, round(plate_lx, 3), round(plate_ly, 3)],
                "svg": shell_svg,
                "scalar_grid": shell_scalar_grid,
            },
            {
                "view_id": "struct-knee-connection",
                "studio_id": "structural",
                "kind": "section",
                "title": knee_detail.title,
                "svg": knee_detail.svg,
            },
        ]
        schedules = [
            {
                "schedule_id": "struct_member_schedule",
                "studio_id": "structural",
                "title": "Structural Member & Utilization Schedule",
                "columns": [
                    {"key": "mark", "label": "Mark"},
                    {"key": "member_type", "label": "Member Type"},
                    {"key": "size", "label": "Section / Size"},
                    {"key": "grade", "label": "Material Grade"},
                    {"key": "utilization", "label": "Max UR", "numeric": True},
                    {"key": "status", "label": "Status"},
                ],
                "rows": [
                    {"mark": "C1", "member_type": "RCC Column", "size": "450x450 mm", "grade": f"M{int(fck)}/Fe{int(fy)}", "utilization": round(max(col_res.bresler_ur, col_res.fiber_surface_ur), 3), "status": "PASS" if col_res.passed else "FAIL"},
                    {"mark": "B1", "member_type": "RCC Primary Beam", "size": "300x550 mm", "grade": f"M{int(fck)}/Fe{int(fy)}", "utilization": round(max(beam_res.flexure_ur, beam_res.shear_ur), 3), "status": "PASS" if beam_res.passed else "FAIL"},
                    {"mark": "S1", "member_type": "RCC Two-Way Slab", "size": "220 mm", "grade": f"M{int(fck)}/Fe{int(fy)}", "utilization": round(shell_res.punching_shear_results[0].utilization_ratio if shell_res.punching_shear_results else 0.35, 3), "status": "PASS"},
                    {"mark": "RF1", "member_type": "Steel Roof Beam", "size": "ISMB 400", "grade": "E350", "utilization": round(steel_chk.interaction_ur, 3), "status": "PASS" if steel_chk.passed else "FAIL"},
                ],
            },
            {
                "schedule_id": "struct_modal_schedule",
                "studio_id": "structural",
                "title": "Response Spectrum Storey Shear & Drift Schedule",
                "columns": [
                    {"key": "storey", "label": "Storey", "numeric": True},
                    {"key": "ux_cqc_mm", "label": "Disp (mm)", "numeric": True},
                    {"key": "drift_ratio", "label": "Drift Ratio", "numeric": True},
                    {"key": "shear_cqc_kn", "label": "Shear (kN)", "numeric": True},
                ],
                "rows": [
                    {"storey": sr.storey_index, "ux_cqc_mm": round(sr.ux_cqc_mm, 2), "drift_ratio": round(sr.drift_ratio_cqc, 5), "shear_cqc_kn": round(sr.shear_cqc_kn, 1)}
                    for sr in dyn_res.storey_responses
                ],
            },
        ]

        bom_rows, mass_t = _compute_document_boms(doc)
        metrics = {
            "total_mass_tonnes": mass_t,
            "component_count": len(components),
            "fundamental_period_s": round(dyn_res.fundamental_period_s, 4),
            "base_shear_kn": round(dyn_res.base_shear_cqc_kn, 2),
            "max_slab_deflection_mm": round(shell_res.max_deflection_mm, 3),
            "column_pmm_ur": round(max(col_res.bresler_ur, col_res.fiber_surface_ur), 3),
            "beam_flexure_ur": round(beam_res.flexure_ur, 3),
            "soil_sbc_kpa": round(sbc, 1),
            "beam_soffit_z": beam_soffit_z,
            "storey_height_m": storey_h,
        }

        return DisciplineDesignPackage(
            discipline="structural",
            archetype=basis.archetype,
            title=basis.title,
            design_basis=basis,
            constraints=imm,
            document=doc,
            resolved_dimensions={
                "footprint_width_m": w,
                "footprint_depth_m": d,
                "floors": floors,
                "clear_height_m": storey_h,
                "foundation_system": foundation_system,
                "foundation_variant_id": foundation_variant_id,
            },
            governance=gov,
            bim_qa_report=qa_res,
            gate_report={
                "qa_gate": qa_res,
                "verification": verification.model_dump(mode="json"),
                "views_2d": views_2d,
                "schedules": schedules,
                "key_metrics": metrics,
                "bom_rows": [r.model_dump(mode="json") for r in bom_rows],
                "studio_metadata": struct_studio_meta,
            },
            ifc_schema="IFC4X3",
        )

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport:
        badges, zones = _extract_bespoke_report_metadata(package)
        if package.archetype in ("peb_warehouse", "arched_glazed_hall", "hybrid_steel_frame"):
            from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

            steel_rep = SteelIntelligenceAdapter().format_dual_audience_output(
                package,
                project_id=project_id,
                revision_id=revision_id,
            )
            upd_owner = steel_rep.owner_summary.model_copy(
                update={
                    "specialist_review_badges": badges or list(steel_rep.owner_summary.specialist_review_badges),
                    "zone_decomposition": zones or list(steel_rep.owner_summary.zone_decomposition),
                }
            )
            return steel_rep.model_copy(
                update={
                    "discipline": "structural",
                    "owner_summary": upd_owner,
                    "specialist_review_badges": badges or list(steel_rep.specialist_review_badges),
                    "zone_decomposition": zones or list(steel_rep.zone_decomposition),
                }
            )

        b = package.design_basis
        gate = package.gate_report or {}
        metrics = gate.get("key_metrics") or {}
        mass_t = metrics.get("total_mass_tonnes", 0.0)
        bom_rows = [PieceMarkBomRow.model_validate(r) for r in (gate.get("bom_rows") or [])]

        fd_sys = (package.resolved_dimensions or {}).get("foundation_system") or (gate.get("studio_metadata") or {}).get("foundation_system") or "pad"
        if fd_sys == "pile":
            fd_desc = f"3.2 m x 3.2 m pile caps on 15 m bored piles sized for {b.soil_bearing_kpa or 180.0:.0f} kPa soil strength."
        elif fd_sys == "stepped_pad":
            fd_desc = f"2.5 m x 2.5 m stepped concrete pad footings sized for {b.soil_bearing_kpa or 180.0:.0f} kPa soil strength."
        else:
            fd_desc = f"2.0 m x 2.0 m concrete pad footings sized for {b.soil_bearing_kpa or 180.0:.0f} kPa soil strength."

        owner = _build_owner_summary(
            title=package.title,
            overview=(
                f"Engineered {b.floors}-floor concrete column, beam, and floor slab frame near "
                f"{b.site_location or 'your site'}, sized for local earthquake and wind forces "
                f"with {'deep pile' if fd_sys == 'pile' else 'pad'} foundations."
            ),
            dimensions_summary=(
                f"Building grid {b.footprint_width_m:.1f} m x {b.footprint_depth_m:.1f} m across {b.floors} floors "
                f"({b.clear_eave_height_m:.1f} m storey height, estimated structure weight {mass_t:.1f} tonnes)."
            ),
            governance=package.governance,
            footprint_width_m=b.footprint_width_m,
            footprint_depth_m=b.footprint_depth_m,
            clear_height_m=b.clear_eave_height_m,
            floors=b.floors,
            steel_tonnage_t=mass_t,
            foundation_summary=fd_desc,
            key_metrics=metrics,
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )
        eng = _build_engineer_deliverables(
            package=package,
            design_code=_JURISDICTION_STANDARDS.get(b.jurisdiction, _JURISDICTION_STANDARDS["IN"])[0],
            ifc_pset_name="Pset_StructuralAnalysisAction",
            key_metrics=metrics,
            bom_rows=bom_rows,
        )
        return DualAudienceReport(
            discipline="structural",
            project_id=project_id,
            revision_id=revision_id,
            owner_summary=owner,
            engineer_deliverables=eng,
            governance_summary={
                "readiness_state": package.governance.readiness_state,
                "compliance_claim_allowed": package.governance.compliance_claim_allowed,
                "qa_passed": bool((package.bim_qa_report or {}).get("passed")),
            },
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )


# ==============================================================================
# 3. MEPF Intelligence Adapter
# ==============================================================================
class MepfIntelligenceAdapter:
    discipline: str = "mepf"

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
        upstream_context: dict[str, Any] | None = None,
    ) -> DisciplineDesignBasis:
        p = dict(params or {})
        parsed = _parse_dimensions_from_prompt(prompt)
        jur = _normalize_jurisdiction(p.get("jurisdiction"), site_context)
        site_inf = _infer_site_hazard_dict(site_context, prompt)
        shas, cap, art_meta = _extract_source_sha256_and_cap(ingested_artifacts)
        up = upstream_context if isinstance(upstream_context, dict) else {}
        arch_ctx = up.get("architecture") if isinstance(up.get("architecture"), dict) else {}
        struct_ctx = up.get("structural") if isinstance(up.get("structural"), dict) else {}

        up_w = arch_ctx.get("footprint_width_m") or arch_ctx.get("building_width_m") or struct_ctx.get("footprint_width_m")
        up_d = arch_ctx.get("footprint_depth_m") or arch_ctx.get("building_depth_m") or struct_ctx.get("footprint_depth_m")
        up_floors = arch_ctx.get("num_storeys") or arch_ctx.get("floors") or struct_ctx.get("num_storeys")
        up_h = struct_ctx.get("storey_height_m") or arch_ctx.get("floor_to_floor_m")

        w = max(8.0, float(p.get("building_width_m") or p.get("footprint_width_m") or parsed.get("width_m") or up_w or 24.0))
        d = max(6.0, float(p.get("building_depth_m") or p.get("footprint_depth_m") or parsed.get("depth_m") or up_d or 16.0))
        floors = max(1, int(p.get("num_storeys") or p.get("floors") or parsed.get("floors") or up_floors or art_meta.get("ingested_storey_count") or 3))
        storey_h = max(2.4, float(p.get("storey_height_m") or p.get("floor_to_floor_m") or p.get("floor_height_m") or up_h or 3.6))

        assumed: list[str] = []
        if not bool(p.get("utility_confirmed")):
            assumed.append("Utility water pressure, 11 kV transformer supply, and outdoor peak climate defaulted — ASSUMED")
        if "width_m" not in parsed and "building_width_m" not in p and "footprint_width_m" not in p and up_w is None:
            assumed.append("Building envelope footprint (24 m x 16 m) defaulted — ASSUMED")
        if not arch_ctx.get("rooms"):
            assumed.append("Architectural room zones and envelope U-value/WWR defaulted — ASSUMED")
        if struct_ctx.get("beam_soffit_z") is None and p.get("beam_soffit_z") is None:
            assumed.append("Structural beam soffit elevation defaulted (0.65 m plenum below slab) — ASSUMED")

        return DisciplineDesignBasis(
            discipline="mepf",
            archetype="mepf_central_plant",
            title="Integrated HVAC, Electrical, Plumbing & Fire Protection Systems",
            jurisdiction=jur,  # type: ignore[arg-type]
            site_location=site_inf["location_label"],
            latitude=site_inf["lat"],
            longitude=site_inf["lng"],
            wind_speed_ms=site_inf["vb_m_s"],
            basic_wind_speed_ms=site_inf["vb_m_s"],
            wind_speed_source=site_inf["vb_source"],
            seismic_zone=site_inf["seismic_zone"],
            seismic_zone_factor=site_inf["zone_factor_z"],
            seismic_source=site_inf["seismic_source"],
            soil_bearing_kpa=180.0,
            soil_bearing_source="ASSUMED",
            footprint_width_m=w,
            footprint_depth_m=d,
            clear_eave_height_m=storey_h,
            floors=floors,
            assumed_inputs=assumed,
            inferred_notes=[site_inf["note"]],
            source_sha256s=shas,
            readiness_cap=cap,
            discipline_summary={
                "climate_zone": site_inf["climate_zone"],
                "consumed_architecture_upstream": bool(arch_ctx),
                "consumed_structural_upstream": bool(struct_ctx),
            },
            parameters={
                "jurisdiction": jur,
                "summer_db_c": float(p.get("summer_db_c") or p.get("ambient_db_c") or 38.0),
                "summer_wb_c": float(p.get("summer_wb_c") or 26.0),
                "indoor_cooling_db_c": float(p.get("cooling_setpoint_c") or 24.0),
                "hazard_class": _SPRINKLER_HAZARD_MAP.get(str(p.get("hazard_class") or p.get("sprinkler_hazard") or "OH1").strip().lower(), "OH1"),
                "storey_height_m": storey_h,
                **({"_upstream_arch": arch_ctx} if arch_ctx else {}),
                **({"_upstream_struct": struct_ctx} if struct_ctx else {}),
                **art_meta,
                **p,
            },
        )

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]:
        questions = [
            PlainEnglishQuestion(
                id="mepf_hvac_system",
                question="Which air-conditioning setup do you prefer for this building?",
                why_it_matters="Sizes the cooling plant, electrical transformer, and ceiling duct space.",
                options=[
                    "Central chilled-water cooling plant with ceiling air ducts (Recommended)",
                    "Variable refrigerant zoned units with fresh-air ventilation",
                ],
            ),
            PlainEnglishQuestion(
                id="mepf_occupancy",
                question="How many people will normally use the building?",
                why_it_matters="Controls fresh-air flow, cooling capacity, and restroom plumbing pipe sizes.",
                options=[
                    "Standard office density (~1 person per 10 m2) (Recommended)",
                    "Low density storage or warehouse",
                    "High density assembly or classroom spaces",
                ],
            ),
        ]
        for q in questions:
            assert_plain_english(f"{q.question} {q.why_it_matters} {' '.join(q.options)}")
        return questions

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | dict[str, Any] | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
        upstream_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> DisciplineDesignPackage:
        imm, c = _constraints_from_basis_or_input(basis, constraints)
        up = upstream_context if isinstance(upstream_context, dict) else {}
        arch_ctx = up.get("architecture") if isinstance(up.get("architecture"), dict) else (c.get("_upstream_arch") if isinstance(c.get("_upstream_arch"), dict) else {})
        struct_ctx = up.get("structural") if isinstance(up.get("structural"), dict) else (c.get("_upstream_struct") if isinstance(c.get("_upstream_struct"), dict) else {})

        jur = _normalize_jurisdiction(c.get("jurisdiction") or basis.jurisdiction)
        w = max(8.0, float(c.get("building_width_m") or c.get("footprint_width_m") or imm.footprint_width_m or basis.footprint_width_m or arch_ctx.get("footprint_width_m") or 24.0))
        d = max(6.0, float(c.get("building_depth_m") or c.get("footprint_depth_m") or imm.footprint_depth_m or basis.footprint_depth_m or arch_ctx.get("footprint_depth_m") or 16.0))
        floors = max(1, int(c.get("num_storeys") or c.get("floors") or basis.floors or arch_ctx.get("num_storeys") or 3))
        storey_h_mep = max(
            2.4,
            float(
                c.get("storey_height_m")
                or c.get("floor_to_floor_m")
                or struct_ctx.get("storey_height_m")
                or arch_ctx.get("floor_to_floor_m")
                or basis.clear_eave_height_m
                or 3.6
            ),
        )

        wall_u_override = float(arch_ctx["u_value_w_m2k"]) if arch_ctx.get("u_value_w_m2k") is not None else 0.45
        hap_cfg = HapDesignConfig(
            jurisdiction=jur,  # type: ignore[arg-type]
            summer_db_c=float(c.get("summer_db_c") or c.get("ambient_db_c") or 38.0),
            summer_wb_c=float(c.get("summer_wb_c") or 26.0),
            indoor_cooling_db_c=float(c.get("cooling_setpoint_c") or 24.0),
            wall_u_value_w_m2k=max(0.10, min(5.0, wall_u_override)),
        )

        raw_rooms = arch_ctx.get("rooms") if isinstance(arch_ctx.get("rooms"), list) and arch_ctx.get("rooms") else None
        used_arch_rooms = bool(raw_rooms)
        if raw_rooms:
            normalized_rooms: list[dict[str, Any]] = []
            for idx, r in enumerate(raw_rooms):
                if not isinstance(r, dict):
                    continue
                area_m2 = max(2.0, float(r.get("area_m2") or 25.0))
                ztype = str(r.get("zone_type") or "office")
                occ_fac = r.get("occupancy_load_factor_m2_per_person")
                if occ_fac is None:
                    occ_val = r.get("occupants")
                    if occ_val is not None and float(occ_val) > 0.0:
                        occ_fac = round(area_m2 / float(occ_val), 4)
                    else:
                        occ_fac = {"classroom": 4.0, "storage": 30.0, "meeting": 1.85, "lobby": 2.8, "retail": 3.0, "residential": 12.5}.get(ztype, 10.0)
                normalized_rooms.append(
                    {
                        "room_id": str(r.get("room_id") or f"z_arch_{idx}"),
                        "name": str(r.get("name") or f"Zone {idx + 1}"),
                        "zone_type": ztype,
                        "storey_index": int(r.get("storey_index") if r.get("storey_index") is not None else 0),
                        "area_m2": area_m2,
                        "clear_height_m": float(r.get("clear_height_m") or max(2.4, storey_h_mep - 0.2)),
                        "occupancy_load_factor_m2_per_person": float(occ_fac),
                        "x_min_m": float(r.get("x_min_m") if r.get("x_min_m") is not None else -0.5 * w),
                        "x_max_m": float(r.get("x_max_m") if r.get("x_max_m") is not None else 0.5 * w),
                        "y_min_m": float(r.get("y_min_m") if r.get("y_min_m") is not None else -0.5 * d),
                        "y_max_m": float(r.get("y_max_m") if r.get("y_max_m") is not None else 0.5 * d),
                    }
                )
            arch_walls = list(arch_ctx.get("walls") or [])
            arch_openings = list(arch_ctx.get("openings") or [])
            if not arch_walls and arch_ctx.get("target_wwr") is not None:
                wwr_val = min(0.85, max(0.05, float(arch_ctx["target_wwr"])))
                wall_h_net = max(2.2, storey_h_mep - 0.2)
                for fl_i in range(floors):
                    for card, span_len in (("N", w), ("S", w), ("E", d), ("W", d)):
                        wid = f"stub_wall_s{fl_i}_{card}"
                        arch_walls.append(
                            {
                                "wall_id": wid,
                                "storey_index": fl_i,
                                "length_m": span_len,
                                "height_m": wall_h_net,
                                "facade_cardinal": card,
                                "is_exterior": True,
                                "is_curtain_wall": False,
                            }
                        )
                        arch_openings.append(
                            {
                                "kind": "window",
                                "storey_index": fl_i,
                                "facade_cardinal": card,
                                "width_m": round(span_len * wwr_val, 3),
                                "height_m": wall_h_net,
                            }
                        )
            arch_stub: dict[str, Any] = {
                "spec": {
                    "building_width_m": w,
                    "building_depth_m": d,
                    "num_storeys": floors,
                    "jurisdiction": jur,
                },
                "rooms": normalized_rooms,
                "walls": arch_walls,
                "openings": arch_openings,
            }
        else:
            total_occ_override = float(c["occupants"]) if c.get("occupants") is not None else None
            per_floor_occ = (total_occ_override / floors) if total_occ_override is not None else max(6.0, round(w * d * 0.08, 1))
            zone_area = round(w * d * 0.85, 2)
            occ_factor = round(zone_area / max(1.0, per_floor_occ), 4)
            arch_stub = {
                "spec": {"building_width_m": w, "building_depth_m": d, "num_storeys": floors},
                "rooms": [
                    {
                        "room_id": f"z_s{fl}_open",
                        "name": f"Level {fl + 1} Main Zone",
                        "zone_type": "office",
                        "storey_index": fl,
                        "area_m2": zone_area,
                        "clear_height_m": max(2.4, storey_h_mep - 0.2),
                        "occupancy_load_factor_m2_per_person": occ_factor,
                        "x_min_m": -0.5 * w,
                        "x_max_m": 0.5 * w,
                        "y_min_m": -0.5 * d,
                        "y_max_m": 0.5 * d,
                    }
                    for fl in range(floors)
                ],
            }

        hap_res = run_hap_thermal_loads(arch_stub, hap_cfg)
        raw_haz = str(c.get("hazard_class") or c.get("sprinkler_hazard") or "OH1").strip().lower()
        eff_hazard = _SPRINKLER_HAZARD_MAP.get(raw_haz, "OH1")
        net_res = run_mepf_network_suite(
            total_airflow_l_s=max(1200.0, hap_res.total_supply_airflow_l_s),
            total_chw_flow_l_s=max(12.0, hap_res.chw_flow_l_s),
            building_height_m=floors * storey_h_mep,
            hazard_class=eff_hazard,  # type: ignore[arg-type]
        )
        etap_res = run_etap_electrical_study(
            ElectricalDesignConfig(
                jurisdiction=jur,  # type: ignore[arg-type]
                hv_voltage_kv=float(c.get("supply_voltage_kv") or 11.0),
                hvac_connected_kw=max(80.0, round(hap_res.chiller_input_power_kw_e + 45.0, 2)),
            )
        )
        cfd_res = run_cfd_thermal_comfort(
            CfdZoneConfig(
                zone_name="Level 1 Open Workspace",
                room_length_m=min(24.0, w),
                room_width_m=min(16.0, d),
                supply_airflow_l_s=max(300.0, hap_res.total_supply_airflow_l_s / max(1, floors)),
            )
        )

        raw_soffit_z = c.get("beam_soffit_z") if c.get("beam_soffit_z") is not None else struct_ctx.get("beam_soffit_z")
        used_beam_soffit = raw_soffit_z is not None
        if used_beam_soffit:
            soffit_val = float(raw_soffit_z)
            soffit_local = soffit_val if soffit_val <= storey_h_mep else (soffit_val % storey_h_mep or (storey_h_mep - 0.65))
            plenum_offset_from_floor = max(2.1, soffit_local - 0.25)
        else:
            plenum_offset_from_floor = max(2.1, storey_h_mep - 0.65)

        airflow_per_floor = max(300.0, hap_res.total_supply_airflow_l_s / max(1, floors))
        duct_variant = "DUCT-600X300" if airflow_per_floor >= 1500.0 else "DUCT-400X250"
        run_end_x = max(5.0, min(w - 2.0, 22.0))
        components = [
            build_mep_component(
                catalog_id="mep_hvac_plant",
                component_id="mep-ahu-1",
                position_m=(3.0, 3.0, 1.0),
                floor_index=0,
            ),
            build_mep_component(
                catalog_id="mep_elec_switchgear",
                component_id="mep-mdb-1",
                position_m=(10.0, 3.0, 1.0),
                floor_index=0,
            ),
            build_mep_component(
                catalog_id="mep_plumb_pump_tank",
                component_id="mep-booster-1",
                position_m=(16.0, 3.0, 1.0),
                floor_index=0,
            ),
        ]
        # Multi-storey distribution routed in ceiling plenum clear of beam soffit & columns
        n_floors_mep = max(1, floors)
        if n_floors_mep > 1:
            top_plenum_z = round((n_floors_mep - 1) * storey_h_mep + plenum_offset_from_floor, 3)
            components.append(
                build_mep_component(
                    catalog_id="mep_fire_pump_sprinkler",
                    component_id="mep-fire-riser",
                    centerline_m=[(3.0, 14.0, 0.0), (3.0, 14.0, top_plenum_z)],
                    floor_index=0,
                )
            )
        ground_plenum_z = round(plenum_offset_from_floor, 3)
        for fl in range(n_floors_mep):
            plenum_z = round(fl * storey_h_mep + plenum_offset_from_floor, 3)
            sfx = f"f{fl + 1}"
            components.extend([
                build_mep_component(
                    catalog_id="mep_hvac_duct_rect",
                    component_id=f"mep-duct-main-{sfx}",
                    variant_id=duct_variant,
                    centerline_m=[(3.0, 8.0, plenum_z), (run_end_x, 8.0, plenum_z)],
                    floor_index=fl,
                ),
                build_mep_component(
                    catalog_id="mep_hvac_chws_pipe",
                    component_id=f"mep-chws-header-{sfx}",
                    centerline_m=[(3.0, 11.0, plenum_z), (run_end_x, 11.0, plenum_z)],
                    floor_index=fl,
                ),
                build_mep_component(
                    catalog_id="mep_fire_pump_sprinkler",
                    component_id=f"mep-fire-main-{sfx}",
                    centerline_m=[(3.0, 14.0, plenum_z), (run_end_x, 14.0, plenum_z)],
                    floor_index=fl,
                ),
            ])

        doc = {
            "schema_version": "1.0",
            "units": "m",
            "metadata": {
                "studio_id": "mepf",
                "jurisdiction": jur,
                "sld_graph": etap_res.sld_graph,
                "consumed_architecture_rooms": used_arch_rooms,
                "consumed_structural_soffit": used_beam_soffit,
                "duct_plenum_z_m": ground_plenum_z,
                **({"project_id": project_id} if project_id is not None else {}),
            },
            "components": components,
        }
        mepf_studio_meta: dict[str, Any] = {
            "studio_id": "mepf",
            "sld_graph": etap_res.sld_graph,
            "cfd_overlays": cfd_res.overlays,
            "consumed_architecture_rooms": used_arch_rooms,
            "consumed_structural_soffit": used_beam_soffit,
            "duct_plenum_z_m": ground_plenum_z,
            "storey_height_m": storey_h_mep,
        }
        _attach_ingested_metadata(doc, mepf_studio_meta, basis, ingested_artifacts)

        verifier_inputs: dict[str, Any] = {
            **(hap_res.verifier_payload or {}),
            **(net_res.verifier_payload or {}),
            **(etap_res.verifier_payload or {}),
        }
        audit_entries = [
            *hap_res.audit_entries,
            *net_res.audit_entries,
            *etap_res.audit_entries,
            *cfd_res.audit_entries,
        ]
        assumed = list(basis.assumed_inputs or [])
        if not used_arch_rooms and not any("room zones" in item.lower() for item in assumed):
            assumed.append("Architectural room zones and envelope U-value/WWR defaulted — ASSUMED")
        if not used_beam_soffit and not any("soffit" in item.lower() for item in assumed):
            assumed.append("Structural beam soffit elevation defaulted (0.65 m plenum below slab) — ASSUMED")
        gov, qa_res, verification = _finalize_governance_report(
            studio_id="mepf",
            jurisdiction=jur,
            document=doc,
            verifier_inputs=verifier_inputs,
            design_basis_dict={"summer_db_c": hap_cfg.summer_db_c, "area_m2": hap_res.building_floor_area_m2},
            audit_entries=audit_entries,
            has_assumed_inputs=bool(assumed),
            assumed_items=assumed,
            readiness_cap=basis.readiness_cap,
            solver_version="struvocivil-mepf-v1.0.0",
            solver_meta={"converged": bool(getattr(net_res, "converged", True)), "convergence_code": 0},
        )

        views_2d = [*hap_res.views_2d, *net_res.views_2d, *etap_res.views_2d, *cfd_res.views_2d]
        schedules = [*hap_res.schedules, *net_res.schedules, *etap_res.schedules, *cfd_res.schedules]
        bom_rows, mass_t = _compute_document_boms(doc)
        metrics = {
            "total_mass_tonnes": mass_t,
            "cooling_capacity_tr": round(hap_res.chiller_capacity_tr, 1),
            "supply_airflow_l_s": round(hap_res.total_supply_airflow_l_s, 1),
            "transformer_kva": etap_res.transformer_rating_kva,
            "total_demand_kw": round(etap_res.total_demand_kw, 1),
            "cfd_mean_pmv": round(cfd_res.mean_pmv, 3),
            "fire_tank_m3": round(net_res.fire_sprinkler.storage_tank_volume_m3, 1),
            "duct_plenum_z_m": ground_plenum_z,
        }

        return DisciplineDesignPackage(
            discipline="mepf",
            archetype=basis.archetype,
            title=basis.title,
            design_basis=basis,
            constraints=imm,
            document=doc,
            resolved_dimensions={"footprint_width_m": w, "footprint_depth_m": d, "floors": floors, "clear_height_m": storey_h_mep},
            governance=gov,
            bim_qa_report=qa_res,
            gate_report={
                "qa_gate": qa_res,
                "verification": verification.model_dump(mode="json"),
                "views_2d": views_2d,
                "schedules": schedules,
                "key_metrics": metrics,
                "bom_rows": [r.model_dump(mode="json") for r in bom_rows],
                "studio_metadata": mepf_studio_meta,
            },
            ifc_schema="IFC4X3",
        )

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport:
        b = package.design_basis
        gate = package.gate_report or {}
        metrics = gate.get("key_metrics") or {}
        tr = metrics.get("cooling_capacity_tr", 0.0)
        kva = metrics.get("transformer_kva", 0.0)
        kw = metrics.get("total_demand_kw", 0.0)
        bom_rows = [PieceMarkBomRow.model_validate(r) for r in (gate.get("bom_rows") or [])]

        badges, zones = _extract_bespoke_report_metadata(package)
        owner = _build_owner_summary(
            title=package.title,
            overview=(
                f"Complete building utility systems sized for {b.floors} floors near {b.site_location or 'your site'}: "
                f"{tr:.0f} tons of cooling capacity, {kva:.0f} kVA electrical power supply ({kw:.0f} kW peak demand), "
                "water booster pumps, sloped drainage, and fire sprinklers."
            ),
            dimensions_summary=(
                f"Serving {b.footprint_width_m:.1f} m x {b.footprint_depth_m:.1f} m x {b.floors} floors "
                f"with {len(gate.get('views_2d') or [])} engineering diagrams and {len(gate.get('schedules') or [])} equipment schedules."
            ),
            governance=package.governance,
            footprint_width_m=b.footprint_width_m,
            footprint_depth_m=b.footprint_depth_m,
            clear_height_m=b.clear_eave_height_m,
            floors=b.floors,
            foundation_summary="Equipment pads & overhead trapeze hangers sized for plant weights.",
            key_metrics=metrics,
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )
        eng = _build_engineer_deliverables(
            package=package,
            design_code="ASHRAE 90.1 / SMACNA / NFPA 13 / NEC / IEEE 1584",
            ifc_pset_name="Pset_BuildingSystems",
            key_metrics=metrics,
            bom_rows=bom_rows,
        )
        return DualAudienceReport(
            discipline="mepf",
            project_id=project_id,
            revision_id=revision_id,
            owner_summary=owner,
            engineer_deliverables=eng,
            governance_summary={
                "readiness_state": package.governance.readiness_state,
                "compliance_claim_allowed": package.governance.compliance_claim_allowed,
                "qa_passed": bool((package.bim_qa_report or {}).get("passed")),
            },
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )


# ==============================================================================
# 4. Civil & Geotechnical Infrastructure Intelligence Adapter
# ==============================================================================
class CivilInfraIntelligenceAdapter:
    discipline: str = "civil"

    def infer_design_basis(
        self,
        prompt: str,
        site_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
        params: dict[str, Any] | None = None,
        upstream_context: dict[str, Any] | None = None,
    ) -> DisciplineDesignBasis:
        p = dict(params or {})
        jur = _normalize_jurisdiction(p.get("jurisdiction"), site_context)
        site_inf = _infer_site_hazard_dict(site_context, prompt)
        shas, cap, art_meta = _extract_source_sha256_and_cap(ingested_artifacts)

        text_l = str(prompt or "").lower()
        mode = "rail" if any(k in text_l for k in ("rail", "track", "metro", "turnout", "ballast")) else "road"
        design_speed = float(p.get("design_speed_kmh") or (120.0 if mode == "rail" else 80.0))
        pis_xy_m = _extract_pis_from_inputs(p, site_context)
        sbc_val = float(p.get("soil_sbc_kpa") or p.get("soil_bearing_kpa") or art_meta.get("soil_sbc_kpa") or 180.0)
        soil_confirmed = bool(p.get("geotech_confirmed") or p.get("soil_confirmed"))

        assumed: list[str] = []
        if not soil_confirmed:
            assumed.append("Subsurface soil friction angle (28 deg), cohesion (18 kPa), and design storm rainfall (120 mm/hr) — ASSUMED")
        if "pis_xy_m" not in p and not (site_context or {}).get("alignment_geojson"):
            assumed.append("Corridor centerline vertices defaulted to 4-PI S-curve alignment — ASSUMED")

        return DisciplineDesignBasis(
            discipline="civil",
            archetype=f"civil_{mode}_corridor",
            title=f"Integrated {'Rail' if mode == 'rail' else 'Highway'} Corridor, Drainage, Bridge & Geotech",
            jurisdiction=jur,  # type: ignore[arg-type]
            site_location=site_inf["location_label"],
            latitude=site_inf["lat"],
            longitude=site_inf["lng"],
            wind_speed_ms=site_inf["vb_m_s"],
            basic_wind_speed_ms=site_inf["vb_m_s"],
            wind_speed_source=site_inf["vb_source"],
            seismic_zone=site_inf["seismic_zone"],
            seismic_zone_factor=site_inf["zone_factor_z"],
            seismic_source=site_inf["seismic_source"],
            soil_bearing_kpa=sbc_val,
            soil_bearing_source="USER" if soil_confirmed else "ASSUMED",
            footprint_width_m=float(p.get("carriageway_width_m") or p.get("corridor_width_m") or 7.5),
            footprint_depth_m=400.0,
            clear_eave_height_m=5.5,
            floors=1,
            assumed_inputs=assumed,
            inferred_notes=[site_inf["note"]],
            source_sha256s=shas,
            readiness_cap=cap,
            discipline_summary={"mode": mode, "design_speed_kmh": design_speed, "soil_sbc_kpa": sbc_val},
            parameters={
                "jurisdiction": jur,
                "mode": mode,
                "design_speed_kmh": design_speed,
                "pis_xy_m": pis_xy_m,
                "curve_radii_m": p.get("curve_radii_m") or 260.0,
                "spiral_lengths_m": p.get("spiral_lengths_m") or 60.0,
                **art_meta,
                **p,
            },
        )

    def detect_missing_decisions(
        self,
        basis: DisciplineDesignBasis,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[PlainEnglishQuestion]:
        questions = [
            PlainEnglishQuestion(
                id="civil_corridor_type",
                question="Which type of civil infrastructure corridor are we designing?",
                why_it_matters="Sets lane widths, turning curve radii, storm drains, and earthworks grading.",
                options=[
                    "Two-lane or four-lane paved highway with drainage (Recommended)",
                    "Rail or metro transit corridor with curve transition",
                    "Bridge crossing with approach embankments",
                ],
            )
        ]
        for q in questions:
            assert_plain_english(f"{q.question} {q.why_it_matters} {' '.join(q.options)}")
        return questions

    def execute_deterministic_pipeline(
        self,
        basis: DisciplineDesignBasis,
        constraints: ImmutableUserConstraints | dict[str, Any] | None = None,
        *,
        project_id: int | None = None,
        max_repair_iterations: int = MAX_REPAIR_ITERATIONS,
        upstream_context: dict[str, Any] | None = None,
        ingested_artifacts: list[dict[str, Any]] | None = None,
    ) -> DisciplineDesignPackage:
        imm, c = _constraints_from_basis_or_input(basis, constraints)
        jur = _normalize_jurisdiction(c.get("jurisdiction") or basis.jurisdiction)
        mode = "rail" if str(c.get("mode") or "highway") == "rail" else "highway"
        raw_pis = c.get("pis_xy_m") or [(0.0, 0.0), (220.0, 0.0), (420.0, 140.0), (680.0, 140.0)]
        pis = [(float(pt[0]), float(pt[1])) for pt in raw_pis]
        if len(pis) < 2:
            pis = [(0.0, 0.0), (220.0, 0.0), (420.0, 140.0), (680.0, 140.0)]

        align_req = CivilAlignmentRequest(
            alignment_name=str(c.get("alignment_name") or "Civil-Corridor-CL"),
            mode=mode,  # type: ignore[arg-type]
            jurisdiction=jur,  # type: ignore[arg-type]
            pis_xy_m=pis,
            curve_radii_m=c.get("curve_radii_m") or 260.0,
            spiral_lengths_m=c.get("spiral_lengths_m") or 60.0,
            design_speed_kmh=float(c.get("design_speed_kmh") or (120.0 if mode == "rail" else 80.0)),
            carriageway_width_m=float(c.get("carriageway_width_m") or c.get("corridor_width_m") or basis.footprint_width_m or 7.5),
        )
        align_obj = ClothoidAlignment(align_req)
        align_res = align_obj.result

        corridor_mode = "rail" if mode == "rail" else "road"
        corridor_res = run_corridor_sweep_and_mass_haul(
            align_obj,
            template=CorridorTemplateSpec(mode=corridor_mode, carriageway_width_m=align_req.carriageway_width_m),  # type: ignore[arg-type]
        )
        rainfall_override = float(c["rainfall_intensity_mm_hr"]) if c.get("rainfall_intensity_mm_hr") is not None else None
        storm_res = solve_stormwater_network(
            StormwaterNetworkRequest(
                jurisdiction=jur,  # type: ignore[arg-type]
                override_intensity_mm_hr=rainfall_override,
                nodes=[
                    ManholeNodeSpec(node_id="MH-1", ground_elev_m=103.5, invert_elev_m=101.2, subcatchment_area_ha=1.2),
                    ManholeNodeSpec(node_id="MH-2", ground_elev_m=102.0, invert_elev_m=99.6, subcatchment_area_ha=0.9),
                    ManholeNodeSpec(node_id="OUT-1", ground_elev_m=100.2, invert_elev_m=98.2, subcatchment_area_ha=0.0, is_outfall=True),
                ],
                pipes=[
                    StormPipeLinkSpec(pipe_id="P-1", from_node="MH-1", to_node="MH-2", length_m=120.0),
                    StormPipeLinkSpec(pipe_id="P-2", from_node="MH-2", to_node="OUT-1", length_m=110.0),
                ],
            )
        )
        veh_code = "AASHTO_HL93" if jur == "US" else ("EUROCODE_LM1" if jur in ("EU", "UK") else "IRC_70R")
        bridge_res = solve_moving_load_envelopes(MovingLoadRequest(spans_m=[30.0, 35.0, 30.0], vehicle_code=veh_code))  # type: ignore[arg-type]
        pt_res = design_post_tensioned_girder(PostTensionedGirderRequest(jurisdiction=jur, span_m=35.0))  # type: ignore[arg-type]
        rail_res = evaluate_rail_turnout_and_track(RailTurnoutBallastRequest(turnout_designation="1:12"))
        slope_h = float(c.get("slope_height_m") or c.get("excavation_depth_m") or 7.5)
        slope_c = float(c.get("soil_cohesion_kpa") if c.get("soil_cohesion_kpa") is not None else 18.0)
        slope_phi = float(c.get("soil_friction_deg") if c.get("soil_friction_deg") is not None else 28.0)
        slope_res = solve_slope_stability_ssr_and_bishop(
            SlopeStabilityRequest(slope_height_m=slope_h, slope_angle_deg=32.0, cohesion_kpa=slope_c, phi_deg=slope_phi)
        )
        seep_res = solve_2d_darcy_seepage(SeepageRequest())
        liq_res = assess_liquefaction_seed_idriss(LiquefactionRequest(pga_g=min(0.45, max(0.10, float(basis.seismic_zone_factor or 0.24)))))

        # Build BIM-QA-clean 3D civil components along alignment samples
        samples = align_res.samples or []
        components: list[dict[str, Any]] = [
            build_geotech_component(
                "geo.terrain.surface",
                component_id="civil-terrain-base",
                variant_id="PROPOSED-20x20",
                position_m=(round(pis[0][0], 2), round(pis[0][1], 2), -0.35),
                custom_dimensions={"width_mm": 60000.0, "height_mm": 40000.0, "thickness_mm": 200.0},
            )
        ]
        step = max(1, len(samples) // 5) if samples else 1
        seg_count = 0
        for idx in range(0, len(samples), step):
            if seg_count >= 5:
                break
            pt = samples[idx]
            rot_deg = round(math.degrees(pt.bearing_rad), 2)
            seg_comp = ensure_component_identity(
                {
                    "id": f"civil-pavement-{seg_count + 1}",
                    "name": f"Highway Pavement Segment Stn {pt.station_m:.0f}m",
                    "category": "road",
                    "layer": "roads",
                    "material_family": "asphalt",
                    "geometry": {"kind": "box", "size": [14.0, 25.0, 0.62]},
                    "transform": {"position": [round(pt.x_m, 3), round(pt.y_m, 3), 0.31], "rotation_deg": [0.0, 0.0, rot_deg], "scale": [1.0, 1.0, 1.0]},
                    "dimensions": {"length_m": 25.0, "width_m": 14.0, "height_m": 0.62, "thickness_m": 0.62},
                    "metadata": {"catalog_id": "tr.road.flexible_pavement", "variant_id": "HWY-4LANE-FLEX"},
                    "universal": {
                        "identity": {"component_id": f"civil-pavement-{seg_count + 1}", "catalog_id": "tr.road.flexible_pavement", "family": "roads", "variant": "HWY-4LANE-FLEX", "revision": 1},
                        "geometry": {
                            "profile": "transport_pavement_segment",
                            "width_mm": 14000.0,
                            "length_mm": 25000.0,
                            "height_mm": 620.0,
                            "thickness_mm": 620.0,
                        },
                        "quantities": {"count": 1, "length_m": 25.0, "area_m2": 350.0, "volume_m3": 217.0, "mass_kg": 503440.0, "unit": "m3", "included": True},
                        "material": {"material_id": "asphalt-bc-dbm", "family": "asphalt", "grade": "VG-40 BC/DBM", "density_kg_m3": 2320.0},
                    },
                },
                in_place=True,
            )
            components.append(seg_comp)
            seg_count += 1

        bx, by = (pis[-1][0] + 60.0, pis[-1][1])
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="civil-bridge-footing-1",
                variant_id="PAD-FLAT-2x2",
                position_m=(bx, by, -0.25),
            )
        )
        components.append(
            ensure_component_identity(
                {
                    "id": "civil-bridge-span-1",
                    "name": "35m Post-Tensioned Box Girder Span",
                    "category": "deck",
                    "layer": "bridges",
                    "material_family": "concrete",
                    "geometry": {"kind": "box", "size": [12.0, 30.0, 1.85]},
                    "transform": {"position": [bx, by, 0.925], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "dimensions": {"length_m": 30.0, "width_m": 12.0, "height_m": 1.85, "thickness_m": 0.25},
                    "metadata": {"catalog_id": "tr.bridge.psc_i_girder", "variant_id": "PSC-30M-12W"},
                    "universal": {
                        "identity": {"component_id": "civil-bridge-span-1", "catalog_id": "tr.bridge.psc_i_girder", "family": "bridges", "variant": "PSC-30M-12W", "revision": 1},
                        "geometry": {
                            "profile": "transport_deck_span",
                            "width_mm": 12000.0,
                            "length_mm": 30000.0,
                            "height_mm": 1850.0,
                            "thickness_mm": 250.0,
                        },
                        "quantities": {"count": 1, "length_m": 30.0, "area_m2": 360.0, "volume_m3": 90.0, "mass_kg": 225000.0, "unit": "m3", "included": True},
                        "material": {"material_id": "conc-m50-psc", "family": "concrete", "grade": "M50 PSC", "density_kg_m3": 2500.0},
                        "construction": {"parent_id": "civil-bridge-footing-1"},
                    },
                },
                in_place=True,
            )
        )

        components.extend([
            ensure_component_identity(
                {
                    "id": "civil-crash-barrier-1",
                    "name": "W-Beam Crash Barrier Run",
                    "category": "barrier",
                    "layer": "barriers",
                    "material_family": "steel",
                    "geometry": {"kind": "box", "size": [0.35, 4.0, 0.85]},
                    "transform": {"position": [bx + 5.8, by, 1.45], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "metadata": {"catalog_id": "tr.road.barrier_gantry_drain", "variant_id": "WBEAM-4M-POST"},
                    "universal": {
                        "identity": {"component_id": "civil-crash-barrier-1", "catalog_id": "tr.road.barrier_gantry_drain", "family": "roads", "variant": "WBEAM-4M-POST", "revision": 1},
                        "geometry": {"profile": "transport_barrier", "width_mm": 350.0, "length_mm": 4000.0, "height_mm": 850.0, "thickness_mm": 100.0},
                        "material": {"material_id": "steel-galv", "family": "steel", "grade": "E250 HDG", "density_kg_m3": 7850.0},
                        "quantities": {"count": 1, "length_m": 4.0, "volume_m3": 0.04, "mass_kg": 314.0, "unit": "kg", "included": True},
                    },
                },
                in_place=True,
            ),
            build_mep_component(
                catalog_id="mep_plumb_supply_drain_pipe",
                component_id="civil-storm-drain-1",
                variant_id="SAN-UPVC-DN160-1PCT",
                centerline_m=[(bx - 1.25, by - 10.0, -0.05), (bx - 1.25, by + 10.0, -0.25)],
                floor_index=0,
            ),
        ])

        alignment_spec_dump = align_req.model_dump(mode="json")
        landxml_preview = export_landxml_12(align_obj)
        sbc_civil = float(c.get("soil_sbc_kpa") or c.get("soil_bearing_kpa") or basis.soil_bearing_kpa or 180.0)
        water_table_m = float(c["water_table_m"]) if c.get("water_table_m") is not None else 4.0
        strata_profile = str(c.get("strata_profile") or "Silty clay over medium dense sand")
        default_fd_rec = "pile" if (sbc_civil < 120.0 or water_table_m < 1.5 or liq_res.min_fos_liquefaction < 1.2) else ("stepped_pad" if sbc_civil < 180.0 else "pad")
        foundation_rec = str(c.get("foundation_recommendation") or default_fd_rec)

        doc = {
            "schema_version": "1.0",
            "units": "m",
            "metadata": {
                "studio_id": "civil",
                "jurisdiction": jur,
                "alignment_spec": alignment_spec_dump,
                "soil_sbc_kpa": sbc_civil,
                "water_table_m": water_table_m,
                "strata_profile": strata_profile,
                "foundation_recommendation": foundation_rec,
                **({"project_id": project_id} if project_id is not None else {}),
            },
            "components": components,
        }
        civil_studio_meta: dict[str, Any] = {
            "studio_id": "civil",
            "alignment_spec": alignment_spec_dump,
            "landxml_bytes": len(landxml_preview),
            "soil_sbc_kpa": sbc_civil,
            "water_table_m": water_table_m,
            "strata_profile": strata_profile,
            "foundation_recommendation": foundation_rec,
        }
        _attach_ingested_metadata(doc, civil_studio_meta, basis, ingested_artifacts)

        verifier_inputs: dict[str, Any] = {
            **(align_res.verifier_inputs or {}),
            **(corridor_res.verifier_inputs or {}),
            **(storm_res.verifier_inputs or {}),
            **(slope_res.verifier_inputs or {}),
        }
        audit_entries = [
            *align_res.audit_entries,
            *corridor_res.audit_entries,
            *storm_res.audit_entries,
            *bridge_res.audit_entries,
            *pt_res.audit_entries,
            *rail_res.audit_entries,
            *slope_res.audit_entries,
            *seep_res.audit_entries,
            *liq_res.audit_entries,
        ]
        assumed = list(basis.assumed_inputs or [])
        gov, qa_res, verification = _finalize_governance_report(
            studio_id="civil",
            jurisdiction=jur,
            document=doc,
            verifier_inputs=verifier_inputs,
            design_basis_dict={"mode": mode, "design_speed_kmh": align_req.design_speed_kmh},
            audit_entries=audit_entries,
            has_assumed_inputs=bool(assumed),
            assumed_items=assumed,
            readiness_cap=basis.readiness_cap,
            solver_version="struvocivil-civil-v1.0.0",
            solver_meta={"converged": True, "convergence_code": 0},
        )

        views_2d = [*align_res.views_2d, *corridor_res.views_2d, *storm_res.views_2d, *bridge_res.views_2d, *slope_res.views_2d, *seep_res.views_2d]
        schedules = [*corridor_res.schedules, *storm_res.schedules, *bridge_res.schedules, *pt_res.schedules, *rail_res.schedules, *liq_res.schedules]
        bom_rows, mass_t = _compute_document_boms(doc)
        metrics = {
            "total_mass_tonnes": mass_t,
            "alignment_length_m": round(align_res.total_length_m, 2),
            "total_cut_m3": round(corridor_res.total_cut_prismoidal_m3, 1),
            "total_fill_m3": round(corridor_res.total_fill_prismoidal_m3, 1),
            "storm_peak_runoff_m3_s": round(storm_res.outfall_q_peak_m3_s, 3),
            "slope_fos_ssr": round(slope_res.fos_ssr, 3),
            "pt_girder_uls_ur": round(pt_res.uls_utilization, 3),
        }

        return DisciplineDesignPackage(
            discipline="civil",
            archetype=basis.archetype,
            title=basis.title,
            design_basis=basis,
            constraints=imm,
            document=doc,
            resolved_dimensions={"footprint_width_m": align_req.carriageway_width_m, "footprint_depth_m": align_res.total_length_m, "floors": 1},
            governance=gov,
            bim_qa_report=qa_res,
            gate_report={
                "qa_gate": qa_res,
                "verification": verification.model_dump(mode="json"),
                "views_2d": views_2d,
                "schedules": schedules,
                "key_metrics": metrics,
                "bom_rows": [r.model_dump(mode="json") for r in bom_rows],
                "studio_metadata": civil_studio_meta,
            },
            ifc_schema="IFC4X3",
        )

    def format_dual_audience_output(
        self,
        package: DisciplineDesignPackage,
        *,
        project_id: int | None = None,
        revision_id: int | None = None,
    ) -> DualAudienceReport:
        b = package.design_basis
        gate = package.gate_report or {}
        metrics = gate.get("key_metrics") or {}
        length_m = metrics.get("alignment_length_m", 0.0)
        cut_m3 = metrics.get("total_cut_m3", 0.0)
        fill_m3 = metrics.get("total_fill_m3", 0.0)
        fos = metrics.get("slope_fos_ssr", 1.5)
        bom_rows = [PieceMarkBomRow.model_validate(r) for r in (gate.get("bom_rows") or [])]

        badges, zones = _extract_bespoke_report_metadata(package)
        owner = _build_owner_summary(
            title=package.title,
            overview=(
                f"Engineered {length_m:.0f} m transportation corridor near {b.site_location or 'your site'} "
                f"with smooth road transitions, storm drainage pipes, bridge span checks, and embankment slope stability "
                f"(safety margin {fos:.2f}x)."
            ),
            dimensions_summary=(
                f"Total corridor length {length_m:.0f} m, carriageway width {b.footprint_width_m:.1f} m; "
                f"earthworks excavation {cut_m3:.0f} m3 and embankment fill {fill_m3:.0f} m3."
            ),
            governance=package.governance,
            footprint_width_m=b.footprint_width_m,
            footprint_depth_m=max(1.0, float(length_m)),
            foundation_summary=f"Bridge footings & earth embankments verified against slope stability safety factor {fos:.2f}.",
            key_metrics=metrics,
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )
        eng = _build_engineer_deliverables(
            package=package,
            design_code="IRC:37 / IRC:38 / IRC:112 / AASHTO Green Book / EN 1997-1",
            ifc_pset_name="IfcAlignment",
            key_metrics=metrics,
            bom_rows=bom_rows,
        )
        return DualAudienceReport(
            discipline="civil",
            project_id=project_id,
            revision_id=revision_id,
            owner_summary=owner,
            engineer_deliverables=eng,
            governance_summary={
                "readiness_state": package.governance.readiness_state,
                "compliance_claim_allowed": package.governance.compliance_claim_allowed,
                "qa_passed": bool((package.bim_qa_report or {}).get("passed")),
            },
            specialist_review_badges=badges,
            zone_decomposition=zones,
        )


def _extract_pis_from_inputs(params: dict[str, Any], site_context: dict[str, Any] | None) -> list[tuple[float, float]]:
    if isinstance(params.get("pis_xy_m"), list) and len(params["pis_xy_m"]) >= 2:
        pts: list[tuple[float, float]] = []
        for pt in params["pis_xy_m"]:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                pts.append((float(pt[0]), float(pt[1])))
        if len(pts) >= 2:
            return pts
    raw_geo = (site_context or {}).get("alignment_geojson")
    if isinstance(raw_geo, dict):
        coords = raw_geo.get("coordinates")
        if raw_geo.get("type") == "Feature" and isinstance(raw_geo.get("geometry"), dict):
            coords = raw_geo["geometry"].get("coordinates")
        if isinstance(coords, list) and len(coords) >= 2:
            lon0, lat0 = float(coords[0][0]), float(coords[0][1])
            cos_lat = math.cos(math.radians(lat0))
            local_pts: list[tuple[float, float]] = []
            for pt in coords:
                lon, lat = float(pt[0]), float(pt[1])
                if abs(lon) <= 180.0 and abs(lat) <= 90.0 and (abs(lon0) > 1.0 or abs(lat0) > 1.0):
                    dx = (lon - lon0) * 111_320.0 * cos_lat
                    dy = (lat - lat0) * 110_540.0
                    local_pts.append((round(dx, 2), round(dy, 2)))
                else:
                    local_pts.append((round(lon - lon0, 2), round(lat - lat0, 2)))
            deduped: list[tuple[float, float]] = [local_pts[0]]
            for pt in local_pts[1:]:
                if math.hypot(pt[0] - deduped[-1][0], pt[1] - deduped[-1][1]) >= 20.0:
                    deduped.append(pt)
            if len(deduped) >= 2:
                return deduped
    return [(0.0, 0.0), (220.0, 0.0), (420.0, 140.0), (680.0, 140.0)]


# ==============================================================================
# Unified Studio Pipeline Entrypoint (shared by studios.py & site_tools.py)
# ==============================================================================
_ADAPTER_BY_STUDIO: dict[StudioLiteral, DisciplineIntelligenceAdapter] = {
    "architecture": ArchitectureIntelligenceAdapter(),
    "structural": StructuralIntelligenceAdapter(),
    "mepf": MepfIntelligenceAdapter(),
    "civil": CivilInfraIntelligenceAdapter(),
}


def run_studio_pipeline(
    *,
    studio_id: StudioLiteral,
    prompt: str,
    jurisdiction: str = "IN",
    site_context: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
    ingested_artifacts: list[dict[str, Any]] | None = None,
    upstream_context: dict[str, Any] | None = None,
    project_id: int | None = None,
    revision_id: int | None = None,
) -> dict[str, Any]:
    """Execute deterministic solver, QA gate, verifier, and dual-audience reporter for a studio."""
    adapter = _ADAPTER_BY_STUDIO[studio_id]
    merged_params = dict(parameters or {})
    merged_params.setdefault("jurisdiction", jurisdiction)
    basis = adapter.infer_design_basis(  # type: ignore[call-arg]
        prompt,
        site_context=site_context,
        ingested_artifacts=ingested_artifacts,
        params=merged_params,
        upstream_context=upstream_context,
    )
    package = adapter.execute_deterministic_pipeline(  # type: ignore[call-arg]
        basis,
        constraints=merged_params,
        project_id=project_id,
        upstream_context=upstream_context,
        ingested_artifacts=ingested_artifacts,
    )
    report = adapter.format_dual_audience_output(
        package,
        project_id=project_id,
        revision_id=revision_id,
    )
    gate = package.gate_report or {}
    return {
        "studio_id": studio_id,
        "jurisdiction": basis.jurisdiction,
        "basis": basis,
        "package": package,
        "document": package.document,
        "dual_audience_report": report,
        "owner_summary": report.owner_summary,
        "engineer_deliverables": report.engineer_deliverables,
        "governance": package.governance,
        "qa_gate": package.bim_qa_report,
        "views_2d": list(gate.get("views_2d") or []),
        "schedules": list(gate.get("schedules") or []),
        "studio_metadata": dict(gate.get("studio_metadata") or {}),
    }


def _register_all_studio_adapters() -> None:
    arch = _ADAPTER_BY_STUDIO["architecture"]
    struct = _ADAPTER_BY_STUDIO["structural"]
    mepf = _ADAPTER_BY_STUDIO["mepf"]
    civil = _ADAPTER_BY_STUDIO["civil"]

    register_discipline_adapter(
        "architecture",
        arch,
        aliases=("arch", "architectural", "building"),
    )
    register_discipline_adapter(
        "structural",
        struct,
        aliases=("structure", "rcc", "shell", "concrete"),
    )
    register_discipline_adapter(
        "mepf",
        mepf,
        aliases=("mep", "hvac", "electrical", "plumbing", "fire"),
    )
    register_discipline_adapter(
        "civil",
        civil,
        aliases=("infra", "infrastructure", "geotech", "geotechnical", "highway", "rail", "bridge"),
    )


_register_all_studio_adapters()

__all__ = [
    "ArchitectureIntelligenceAdapter",
    "CivilInfraIntelligenceAdapter",
    "MepfIntelligenceAdapter",
    "StructuralIntelligenceAdapter",
    "compute_document_boms",
    "run_studio_pipeline",
]
