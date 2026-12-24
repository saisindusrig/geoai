"""Shared verification helpers for Wave 6 (23 Verified Facilities & 17 Category E2E)."""

from __future__ import annotations

import math
from typing import Any, Callable

from pydantic import ValidationError
import pytest

from app.domain.routing_errors import DimensionOutOfEnvelopeError
from app.domain.universal_component import resolve_effective_profile
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_cad import export_step, recipe_for
from app.services.design.catalog_identity import (
    get_catalog_registry_index,
    get_supported_ocp_profiles,
    is_registered_catalog_id,
    is_registered_variant,
)
from app.services.design.catalog_worker import evaluate as evaluate_ocp_recipe
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.verified_facility_builders import (
    VerifiedFacilityResult,
    VerifiedFacilitySpec,
    get_verified_facility_builder,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.governance.independent_verifier import MAX_EQUILIBRIUM_RESIDUAL_KN


def assert_catalog_and_profile_invariants(components: list[dict[str, Any]]) -> None:
    """Verify every component uses ONLY the 155 native catalog IDs and 151 OCP profiles."""
    reg_idx = get_catalog_registry_index()
    ocp_profiles = get_supported_ocp_profiles()
    assert len(reg_idx) == 155, f"Expected 155 registered catalog IDs, got {len(reg_idx)}"
    assert len(ocp_profiles) == 151, f"Expected 151 OCP profiles, got {len(ocp_profiles)}"
    assert len(components) > 0, "Facility produced zero components"

    for comp in components:
        cid = comp.get("catalog_id")
        ident = comp.get("identity") or {}
        univ = comp.get("universal") or {}
        u_id = univ.get("identity") or {}
        u_geom = univ.get("geometry") or {}

        assert is_registered_catalog_id(cid), f"Component {comp.get('id')} has unregistered catalog_id {cid!r}"
        assert ident.get("catalog_id") == cid, f"Identity catalog_id mismatch on {comp.get('id')}"
        assert u_id.get("catalog_id") == cid, f"Universal identity catalog_id mismatch on {comp.get('id')}"

        variant = u_id.get("variant") or ident.get("variant")
        assert is_registered_variant(cid, variant), (
            f"Component {comp.get('id')} uses unregistered variant {variant!r} for {cid!r}"
        )

        raw_profile = str(u_geom.get("profile") or "")
        eff_profile = resolve_effective_profile(raw_profile, str(cid), str(variant or ""))
        assert eff_profile not in ("", "generic_box", "rectangular_prism"), (
            f"Disallowed fallback profile {eff_profile!r} on {comp.get('id')}"
        )
        assert eff_profile in ocp_profiles, (
            f"Profile {eff_profile!r} on {comp.get('id')} is not in the 151 supported OCP profiles"
        )


def assert_3engine_parity(
    result: VerifiedFacilityResult,
    *,
    check_step: bool = True,
) -> dict[str, Any]:
    """Verify OpenCASCADE (recipe_for + evaluate + STEP), Trimesh GLB, and IFC4X3 + IDS v2."""
    doc = result.document
    components = result.components

    # 1. OpenCASCADE per-unique-recipe evaluation (volume_m3 > 0, mesh_volume_error <= 0.005)
    evaluated_samples: dict[tuple[str, str, str], dict[str, Any]] = {}
    for comp in components:
        u = comp.get("universal") or {}
        u_id = u.get("identity") or {}
        u_geom = u.get("geometry") or {}
        key = (
            str(u_id.get("catalog_id") or ""),
            str(u_id.get("variant") or ""),
            str(u_geom.get("profile") or ""),
        )
        recipe = recipe_for(comp)
        if key not in evaluated_samples:
            eval_res = evaluate_ocp_recipe(recipe, "detailed")
            assert eval_res["volume_m3"] > 0.0, f"OCP volume_m3 <= 0 for {comp.get('id')}"
            assert math.isfinite(eval_res["volume_m3"])
            assert eval_res["mesh_volume_error"] <= 0.005, (
                f"OCP mesh_volume_error {eval_res['mesh_volume_error']:.4f} > 0.005 for {comp.get('id')}"
            )
            evaluated_samples[key] = eval_res

    step_bytes = b""
    if check_step:
        step_bytes = export_step(doc)
        assert b"ISO-10303-21" in step_bytes
        assert b"AP242" in step_bytes and b"MANIFOLD_SOLID_BREP" in step_bytes

    # 2. Trimesh GLB strict generation & binary validation
    glb_bytes = generate_glb(doc, quality="final", strict=True)
    validate_generated_glb(glb_bytes)

    # 3. IFC4X3 export & IDS verified_v2 validation
    ifc_bytes = generate_ifc(doc, schema="IFC4X3")
    assert b"IFC4X3" in ifc_bytes
    ids_res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
    assert ids_res["passed"] is True, (
        f"IFC4X3 IDS verified_v2 failed for {result.registry_id}: {ids_res.get('findings')}"
    )

    return {
        "evaluated_unique_profiles": len(evaluated_samples),
        "step_bytes_len": len(step_bytes),
        "glb_bytes_len": len(glb_bytes),
        "ifc_bytes_len": len(ifc_bytes),
        "ids_result": ids_res,
    }


def verify_facility_end_to_end(
    registry_id: str,
    prompt_or_spec: dict[str, Any] | VerifiedFacilitySpec | None = None,
    *,
    expect_unsupported_claims: bool = True,
    check_step: bool = True,
) -> tuple[VerifiedFacilityResult, dict[str, Any]]:
    """Run full Wave 6 verification contract on any of the 23 verified facility builders."""
    builder = get_verified_facility_builder(registry_id)
    assert builder is not None, f"No verified facility builder registered for {registry_id!r}"

    result = builder(prompt_or_spec)
    assert isinstance(result, VerifiedFacilityResult)
    assert result.registry_id == registry_id

    # 1. Pre-generation assembly completeness
    comp_rep = result.completeness_report
    assert comp_rep.passed is True, f"{registry_id} completeness failed: {comp_rep.reasons}"
    assert comp_rep.missing_roles == []
    assert comp_rep.count_mismatches == []
    assert comp_rep.missing_fasteners_or_ports == []

    # 2. 6-gate Pre-Save BIM QA
    qa = evaluate_pre_save_bim_qa(
        result.document,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
        check_4d=True,
    )
    assert qa["passed"] is True, f"{registry_id} 6-gate BIM QA failed: {qa.get('violations')}"
    assert qa["floating_parts_count"] == 0
    assert qa["critical_clash_count"] == 0
    assert qa["duplicate_id_count"] == 0

    # 3. Strict 155 catalog_id & 146 OCP profile invariants
    assert_catalog_and_profile_invariants(result.components)

    # 4. Independent verifier & equilibrium bounds
    iv = result.independent_verification
    assert iv.passed is True, f"{registry_id} independent verifier failed: {iv.blockers}"
    assert len(iv.deltas) >= 1, f"{registry_id} produced zero independent check deltas"
    assert iv.global_equilibrium_residual_kn <= MAX_EQUILIBRIUM_RESIDUAL_KN
    assert all(d.passed for d in iv.deltas)

    # 5. Honest specialist UNSUPPORTED flags, compliance claim guard, and readiness
    assert result.readiness_state != "PROFESSIONALLY_APPROVED"
    assert result.governance.readiness_state != "PROFESSIONALLY_APPROVED"
    has_unsupported = any(
        cov == "UNSUPPORTED"
        for rec in result.code_coverage
        for cov in rec.check_coverage.values()
    )
    if expect_unsupported_claims:
        assert has_unsupported, f"{registry_id} must flag specialist UNSUPPORTED limitations in code_coverage"
        assert any(rec.unsupported_reasons for rec in result.code_coverage)
        assert result.governance.compliance_claim_allowed is False
    elif has_unsupported or result.governance.assumed_inputs:
        assert result.governance.compliance_claim_allowed is False

    # 6. DualAudienceReport (Owner plain-English + Licensed Engineer Deliverables)
    da = result.dual_audience_report
    assert da.owner_summary.plain_english_overview.strip()
    assert da.owner_summary.signoff_notice.strip()
    assert da.engineer_deliverables.audit_entries_count == len(result.audit_trail)
    assert da.engineer_deliverables.independent_verifier_passed is True
    assert da.engineer_deliverables.code_coverage_summary

    # 7. Finite solver convergence & persisted IDS v2 validation
    assert result.solver_meta.converged is True
    assert result.solver_meta.convergence_code == 0
    assert math.isfinite(result.solver_meta.max_equilibrium_residual_kn)
    assert math.isfinite(result.solver_meta.max_utilization_ratio)
    ids_meta = (result.document.get("metadata") or {}).get("ids_validation") or {}
    assert ids_meta.get("passed") is True, f"{registry_id} metadata.ids_validation.passed is not True: {ids_meta}"
    assert ids_meta.get("ruleset") == "verified_v2"

    # 8. 3-engine parity (OCP + STEP + GLB + IFC4X3 IDS v2)
    parity_stats = assert_3engine_parity(result, check_step=check_step)
    return result, parity_stats


def verify_facility_changed_input(
    registry_id: str,
    base_spec: dict[str, Any] | VerifiedFacilitySpec,
    changed_spec: dict[str, Any] | VerifiedFacilitySpec,
    *,
    invariant_check: Callable[[VerifiedFacilityResult, VerifiedFacilityResult], None] | None = None,
    delta_check: Callable[[VerifiedFacilityResult, VerifiedFacilityResult], None] | None = None,
    check_step: bool = False,
) -> tuple[VerifiedFacilityResult, VerifiedFacilityResult]:
    """Verify deterministic recalculation and invariant preservation on changed inputs."""
    base_res, _ = verify_facility_end_to_end(registry_id, base_spec, check_step=check_step)
    changed_res, _ = verify_facility_end_to_end(registry_id, changed_spec, check_step=check_step)
    if invariant_check is not None:
        invariant_check(base_res, changed_res)
    if delta_check is not None:
        delta_check(base_res, changed_res)
    else:
        assert (
            base_res.cost_summary != changed_res.cost_summary
            or base_res.solved_physics != changed_res.solved_physics
        ), f"{registry_id} changed input did not alter solved physics or cost summary"
    return base_res, changed_res


def verify_facility_fail_closed(
    registry_id: str,
    invalid_spec: dict[str, Any] | VerifiedFacilitySpec,
    *,
    expected_exception: tuple[type[BaseException], ...] = (
        ValueError,
        TypeError,
        ValidationError,
        DimensionOutOfEnvelopeError,
    ),
) -> BaseException:
    """Verify incomplete, contradictory, or out-of-envelope inputs fail closed."""
    builder = get_verified_facility_builder(registry_id)
    assert builder is not None, f"No verified facility builder registered for {registry_id!r}"
    with pytest.raises(expected_exception) as exc_info:
        builder(invalid_spec)
    return exc_info.value
