"""Gate 2 Challenger Regression Tests (Shard 1: Math, 2nd-Order Solver, Governance, Archetypes & Exports).

Captures reproducible bugs and boundary/differential/invariance invariants discovered during
Gate 2 empirical probing against ORIGINAL_REQUEST.md and SPEC.md.
"""

from __future__ import annotations

import copy
import json
import math
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.security import get_current_user
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.main import app
from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.editable_model import native_geometry_spec
from app.services.design.steel_archetypes import (
    build_arched_glazed_hall,
    build_hybrid_steel_frame,
    build_peb_warehouse,
)
from app.services.design.steel_connections_design import (
    check_extended_end_plate,
    check_moment_base_plate,
    check_pinned_base_plate,
)
from app.services.design.steel_is800_design import (
    check_beam_flexure_shear,
    check_compression_member,
    check_tubular_k_joint_cidect,
)
from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
from app.services.design.steel_sections_catalog import get_section
from app.services.design.structural_solver import FrameMember, FrameNode, solve_3d_frame
from app.services.exports.dstv_export import (
    evaluate_dstv_gate1_status,
    extract_dstv_parts,
    generate_dstv_bundle,
    render_dstv_part,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_semantics import resolve_ifc_schema
from app.services.governance.models import EscalationOption, ImmutableUserConstraints
from app.services.governance.self_healing import BoundedSelfHealingLoop, HARD_CAP_REPAIR_ITERATIONS
from app.services.governance.steel_independent_verifier import SteelIndependentVerifier
from app.services.private_publication import document_digest


# ===========================================================================
# 1. REPRODUCIBLE BUG REGRESSIONS
# ===========================================================================


@pytest.mark.parametrize(
    "builder",
    [
        lambda: build_peb_warehouse(width_m=24.0, depth_m=30.0, include_crane=True),
        lambda: build_arched_glazed_hall(width_m=30.0, depth_m=36.0),
        lambda: build_hybrid_steel_frame(width_m=24.0, depth_m=18.0, floors=3),
    ],
    ids=["peb_warehouse", "arched_glazed_hall", "hybrid_steel_frame"],
)
def test_steel_archetypes_export_directly_to_ifc4x3_ids_and_glb(builder):
    """Bug 1a: Archetype documents must carry valid component ids/geometry/transform for IFC4X3 & GLB exports."""
    doc = builder()
    for idx, comp in enumerate(doc["components"]):
        assert isinstance(comp.get("id"), str) and comp["id"].strip(), (
            f"components[{idx}] ({comp.get('name')}) is missing top-level 'id', crashing sync_host_geometry/exports"
        )
    ifc_bytes = generate_ifc(doc, project_name="SteelArchetypeExport")
    assert b"FILE_SCHEMA(('IFC4X3" in ifc_bytes[:500]
    assert b"Pset_StruvoIS800" in ifc_bytes
    ids_res = validate_ifc_against_ids(ifc_bytes)
    assert ids_res["passed"] is True, ids_res

    glb_bytes = generate_glb(native_geometry_spec(doc), quality="final")
    assert glb_bytes.startswith(b"glTF")


def test_steel_intelligence_package_exports_ifc_and_glb_via_api(client, db_session):
    """Bug 1b: SteelIntelligenceAdapter output saved as ModelRevision must export via /model.ifc and /model.glb without 500."""
    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis("Design a 24m x 30m warehouse in Pune with 10t overhead crane")
    pkg = adapter.execute_deterministic_pipeline(basis)

    user = User(name="Tester", email="steel_reg@struvo.local", password_hash="x", role="admin", plan="admin")
    db_session.add(user)
    db_session.flush()
    proj = Project(name="Steel Export API", project_type="building", user_id=user.id)
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="PEB", input_parameters_json={"archetype": "peb_warehouse"}, status="completed")
    db_session.add(scen)
    db_session.flush()
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json=copy.deepcopy(pkg.document),
        source="design_steel_structure",
        user_id=user.id,
    )
    db_session.add(rev)
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        r_ifc = client.get(f"/api/projects/{proj.id}/exports/model.ifc")
        assert r_ifc.status_code == 200, r_ifc.text
        assert b"Pset_StruvoIS800" in r_ifc.content

        r_glb = client.get(f"/api/projects/{proj.id}/exports/model.glb")
        assert r_glb.status_code == 200, r_glb.text
        assert r_glb.content.startswith(b"glTF")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_moment_base_plate_zero_axial_pure_bending_and_independent_verifier():
    """Bug 2a: Zero axial load Pu=0 with Mu=120 kNm must compute real anchor tension Tu (~209.8 kN) and fail CCD, not 0.0 kN false-pass."""
    res = check_moment_base_plate(pu_kn=0.0, mu_knm=120.0)
    # Moment equilibrium about anchor line: C*(f + Lp/2 - Y/2) = Mu => Y ~= 25.90 mm, Tu = qmax*Y ~= 209.77 kN
    assert res.bearing_length_y_mm > 20.0, f"Expected Y > 20 mm under Mu=120 kNm, got {res.bearing_length_y_mm}"
    assert res.tu_total_kn > 180.0, f"Expected Tu > 180 kN under Mu=120 kNm, got {res.tu_total_kn}"
    assert res.ts_req_mm > 20.0
    assert res.passed is False  # Tu ~= 209.8 kN >> NRd,c ~= 77.1 kN

    # SteelIndependentVerifier must ALSO catch a forged Tu=0.0 claim on Pu=0, Mu=120 kNm
    verif = SteelIndependentVerifier().verify(
        {},
        {},
        {
            "base_plate": {
                "pu_kn": 0.0,
                "mu_knm": 120.0,
                "lp_mm": 650.0,
                "bp_mm": 450.0,
                "fck_mpa": 30.0,
                "f_mm": 260.0,
                "bearing_length_y_mm": 0.0,
                "tu_total_kn": 0.0,
            }
        },
    )
    assert verif.passed is False


def test_moment_base_plate_net_uplift_with_moment_does_not_crash():
    """Bug 2b: Net uplift Pu=-100 kN with Mu=120 kNm (e.g. IS 800 0.9DL+1.5WL) must not raise math domain error."""
    res = check_moment_base_plate(pu_kn=-100.0, mu_knm=120.0)
    # Anchor tension carries uplift + overturning couple (> 100 kN)
    assert math.isfinite(res.tu_total_kn) and res.tu_total_kn > 100.0
    assert math.isfinite(res.ts_req_mm) and res.ts_req_mm > 0.0
    assert res.passed is False


@pytest.mark.parametrize(
    "bad_dict",
    [
        {"x": float("nan")},
        {"x": float("inf")},
        {"x": float("-inf")},
        {"nested": [1.0, float("nan")]},
        {"deep": {"val": float("inf")}},
    ],
)
def test_governance_strict_models_reject_non_finite_in_dict_fields(bad_dict: dict[str, Any]):
    """Bug 3: dict[str, Any] fields on ImmutableUserConstraints and EscalationOption must reject NaN/Inf."""
    with pytest.raises(ValidationError):
        ImmutableUserConstraints(custom_locked_fields=bad_dict)

    with pytest.raises(ValidationError):
        EscalationOption(
            option_id="opt_1",
            title="Option",
            plain_english_explanation="Safe explanation.",
            patch_hint=bad_dict,
        )


@pytest.mark.parametrize("bad_ur", [float("nan"), float("inf"), float("-inf")])
def test_math_to_bim_gate1_locks_non_finite_ur_even_when_completeness_false(bad_ur: float):
    """Bug 4: Non-finite UR_max must lock Gate 1 even when require_completeness=False."""
    doc = {
        "components": [
            {
                "id": "beam-1",
                "layer": "beams",
                "material_family": "steel",
                "metadata": {
                    "steel_profile": "I_SECTION",
                    "math_to_bim": {
                        "governing_limit_state": "IS 800 Cl. 8.2",
                        "demand": [100.0],
                        "resistance": [200.0],
                        "UR_max": bad_ur,
                    },
                },
            }
        ]
    }
    report = evaluate_math_to_bim_gates(doc, require_completeness=False)
    assert report["gate1_locked"] is True
    assert report["gate1_passed"] is False
    assert report["passed"] is False


def test_steel_independent_verifier_rejects_nan_equilibrium_residual():
    """Bug 5: NaN in equilibriumProof.maxResidualKn must not be masked by max(1e-6, nan) == 1e-6."""
    with pytest.raises((ValueError, ValidationError)):
        SteelIndependentVerifier().verify(
            {},
            {},
            {
                "equilibriumProof": {
                    "residualFxKn": 1e-6,
                    "residualFyKn": 0.0,
                    "residualFzKn": 0.0,
                    "maxResidualKn": float("nan"),
                }
            },
        )


def test_zero_and_negative_domain_inputs_raise_value_error_instead_of_zerodiv_or_false_pass():
    """Bug 6: Zero/negative geometry & strength inputs must raise clean ValueError rather than ZeroDivisionError or false PASS."""
    ismb350 = get_section("ISMB 350", "SP6_1964")

    with pytest.raises(ValueError):
        check_compression_member(section=ismb350, pu_kn=100.0, ly_mm=-100.0, lz_mm=1000.0)
    with pytest.raises(ValueError):
        check_beam_flexure_shear(section=ismb350, mu_knm=50.0, vu_kn=10.0, laterally_supported=False, llt_mm=-500.0)
    with pytest.raises(ValueError):
        check_extended_end_plate(mu_knm=100.0, vu_kn=50.0, lv_mm=0.0)
    with pytest.raises(ValueError):
        check_extended_end_plate(mu_knm=100.0, vu_kn=50.0, nt_bolts=0)
    with pytest.raises(ValueError):
        check_extended_end_plate(mu_knm=100.0, vu_kn=50.0, e_mm=0.0)
    with pytest.raises(ValueError):
        check_moment_base_plate(pu_kn=100.0, mu_knm=120.0, fck_mpa=0.0)
    with pytest.raises(ValueError):
        check_pinned_base_plate(
            pu_kn=100.0,
            lp_mm=0.0,
            bp_mm=400.0,
            col_depth_mm=300.0,
            col_width_mm=200.0,
            col_tf_mm=10.0,
            ts_provided_mm=20.0,
        )
    with pytest.raises(ValueError):
        check_tubular_k_joint_cidect(
            d0_mm=200.0,
            t0_mm=8.0,
            fy0_mpa=310.0,
            d1_mm=100.0,
            t1_mm=5.0,
            theta1_deg=0.0,
            n1_kn=50.0,
            d2_mm=100.0,
            t2_mm=5.0,
            theta2_deg=45.0,
            gap_mm=20.0,
        )


# ===========================================================================
# 2. DIFFERENTIAL, INVARIANCE & STRESS REGRESSION GUARDS
# ===========================================================================


def test_timoshenko_cantilever_analytical_differential():
    """Verify exact Timoshenko shear-deformation parity delta = PL^3/(3EI) + PL/(G*As)."""
    L, P, E = 2.0, 100.0, 200e6
    G = E / 2.6
    A, Iy, Iz, J = 0.01, 2.0e-4, 4.0e-4, 1.0e-5
    shear_ratio = 0.45

    res_eb = solve_3d_frame(
        [FrameNode(1, 0, 0, 0, fixed=True), FrameNode(2, L, 0, 0, fixed=False)],
        [FrameMember("b1", 1, 2, "beam", E, G, A, Iy, Iz, J)],
        nodal_loads={2: (0.0, 0.0, -P, 0.0, 0.0, 0.0)},
        timoshenko=False,
    )
    res_tim = solve_3d_frame(
        [FrameNode(1, 0, 0, 0, fixed=True), FrameNode(2, L, 0, 0, fixed=False)],
        [FrameMember("b1", 1, 2, "beam", E, G, A, Iy, Iz, J)],
        nodal_loads={2: (0.0, 0.0, -P, 0.0, 0.0, 0.0)},
        timoshenko=True,
        shear_area_ratio=shear_ratio,
    )
    delta_eb_exact = (P * L**3) / (3.0 * E * Iy) * 1000.0
    delta_tim_exact = delta_eb_exact + (P * L) / (G * A * shear_ratio) * 1000.0
    assert abs(abs(res_eb["displacements"][2]["uz_mm"]) - delta_eb_exact) < 0.005
    assert abs(abs(res_tim["displacements"][2]["uz_mm"]) - delta_tim_exact) < 0.005


@pytest.mark.parametrize("drift_key", ["wind", "ltb", "ccd", "shear_lug", "mass"])
def test_independent_verifier_catches_06pct_drift(drift_key: str):
    """Independent verifier must fail whenever primary values drift by 0.6% (> 0.5% tolerance)."""
    base: dict[str, Any] = {
        "equilibriumProof": {"maxResidualKn": 1e-6, "residualFxKn": 1e-6, "residualFyKn": 0.0, "residualFzKn": 0.0},
        "wind": {
            "vb_m_s": 44.0, "k1": 1.0, "k2": 1.02, "k3": 1.0, "k4": 1.0,
            "kd": 0.9, "ka": 0.85, "kc": 0.9, "cpe": -0.9, "cpi": 0.2,
            "pd_kpa": 0.84610944, "wnet_kpa": -0.930720384,
        },
        "ltb": {
            "iy_mm4": 537.7e4, "it_mm4": 32.8e4, "iw_mm6": 1.51e11, "llt_mm": 6000.0,
            "zp_mm3": 889.6e3, "fy_mpa": 250.0, "c1": 1.0, "beta_b": 1.0, "alpha_lt": 0.21,
            "mcr_knm": 99.38, "md_ltb_knm": 75.62,
        },
        "base_plate": {
            "pu_kn": 320.0, "mu_knm": 128.0, "lp_mm": 650.0, "bp_mm": 450.0,
            "fck_mpa": 30.0, "f_mm": 260.0, "bearing_length_y_mm": 46.41,
            "tu_total_kn": 55.92, "hef_mm": 400.0, "ac_n_mm2": 611250.0,
            "ac_n0_mm2": 1440000.0, "psi_sn": 0.8075, "nrd_c_kn": 77.12, "cracked_concrete": True,
        },
        "shear_lug": {
            "v_lug_kn": 165.0, "tg_grout_mm": 40.0, "dlug_mm": 70.0,
            "blug_mm": 250.0, "tlug_mm": 32.0, "fy_mpa": 240.0,
            "mlug_knm": 12.375, "md_lug_knm": 13.9636,
        },
        "bom_mass_kg": 7850.0,
        "net_volume_m3": 1.0,
    }
    verifier = SteelIndependentVerifier()
    assert verifier.verify({}, {}, copy.deepcopy(base)).passed is True

    drifted = copy.deepcopy(base)
    if drift_key == "wind":
        drifted["wind"]["pd_kpa"] *= 1.006
    elif drift_key == "ltb":
        drifted["ltb"]["md_ltb_knm"] *= 1.006
    elif drift_key == "ccd":
        drifted["base_plate"]["nrd_c_kn"] *= 1.006
    elif drift_key == "shear_lug":
        drifted["shear_lug"]["md_lug_knm"] *= 1.006
    elif drift_key == "mass":
        drifted["bom_mass_kg"] *= 1.006

    res = verifier.verify({}, {}, drifted)
    assert res.passed is False


def test_revision_document_sha256_invariant_across_repeated_audits_and_signoffs(client, db_session):
    """ModelRevision.document_json and its SHA-256 digest must remain strictly immutable across audit & signoff calls."""
    from datetime import datetime, timedelta, timezone
    from app.services.governance.license_registry import submit_credential, verify_credential

    peb = build_peb_warehouse(width_m=24.0, depth_m=30.0, include_crane=True)
    doc = {
        "project_id": 1,
        "project_type": "building",
        "metadata": {
            **peb["metadata"],
            "archetype": "peb_warehouse",
            "lod_level": 400,
            "lod_detailed": True,
            "bim_qa": {"passed": True, "release_status": "PASS", "floating_parts": 0},
            "ids_passed": True,
            "ids_validation": {"passed": True, "ruleset": "verified_v2"},
            "solver_meta": {"converged": True, "convergence_code": 0},
            "governance": {
                "readiness_state": "COMPUTATIONALLY_VERIFIED",
                "readiness_blockers": [],
                "compliance_claim_allowed": True,
                "compliance_disclaimer": "Pending licensed engineer sign-off.",
                "assumed_inputs": [],
                "code_coverage": [
                    {
                        "code_id": "IS_800_2007",
                        "jurisdiction": "IN",
                        "standard": "IS 800",
                        "edition": "2007",
                        "amendments": ["Amendment 1"],
                        "catalog_edition": "SP6_1964",
                        "check_coverage": {"flexure": "SUPPORTED"},
                        "unsupported_reasons": {},
                    }
                ],
                "audit_entries": [
                    {
                        "check_id": "peb_rafter_flexure",
                        "discipline": "STEEL",
                        "title": "PEB Rafter Flexure Check",
                        "inputs": [
                            {
                                "name": "design_wind_speed_ms",
                                "value": 44.0,
                                "unit": "m/s",
                                "source": "SITE_DATA",
                            }
                        ],
                        "formula": "Md = beta_b * Zp * fy / gamma_m0",
                        "substitution": "171.0 <= 202.18 kNm",
                        "si_units": "[N, mm, MPa]",
                        "code_standard": "IS 800",
                        "code_edition": "2007",
                        "code_clause": "Cl. 8.2.1.2",
                        "demand_value": 171.0,
                        "capacity_value": 202.18,
                        "utilization_ratio": 0.846,
                        "status": "PASS",
                        "assumptions": [],
                        "coverage": "SUPPORTED",
                        "solver_version": "steel-is800-v1.0.0",
                        "timestamp_utc": "2026-12-23T00:00:00+00:00",
                    }
                ],
                "independent_verification": {
                    "verifier_id": "SteelIndependentVerifier",
                    "verifier_version": "1.0.0",
                    "passed": True,
                    "global_equilibrium_residual_kn": 0.0,
                    "deltas": [
                        {
                            "check_id": "equilibrium_fy",
                            "primary_value": 100.0,
                            "independent_value": 100.0,
                            "rel_diff": 0.0,
                            "tolerance": 0.005,
                            "passed": True,
                        }
                    ],
                    "blockers": [],
                },
                "dependency_trace": [],
                "solver_version": "steel-is800-v1.0.0",
            },
        },
        "components": peb["components"],
    }
    user = User(name="SHA Guard", email="sha_guard@struvo.local", password_hash="x", role="admin", plan="admin")
    verifier_admin = User(name="Registry Verifier", email="reg_ver@struvo.local", password_hash="x", role="admin", plan="admin")
    db_session.add_all([user, verifier_admin])
    db_session.commit()
    user_id = int(user.id)
    verifier_admin_id = int(verifier_admin.id)
    proj = Project(name="SHA Invariance", project_type="building", user_id=user_id)
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="S1", input_parameters_json={"archetype": "peb_warehouse"}, status="completed")
    db_session.add(scen)
    db_session.flush()
    rev = ModelRevision(project_id=proj.id, design_scenario_id=scen.id, revision_number=1, document_json=copy.deepcopy(doc), source="assistant")
    db_session.add(rev)
    db_session.commit()

    cred = submit_credential(
        db_session,
        user_id=user_id,
        license_number="PE-99",
        licensing_authority="IEI India",
        jurisdiction="IS",
        disciplines=["structural"],
        evidence_document_sha256="f" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=365),
    )
    verify_credential(
        db_session,
        credential_id=cred.id,
        admin_user_id=verifier_admin_id,
        verification_method="ADMIN_DOCUMENT_ATTESTATION",
    )
    db_session.commit()

    sha0 = document_digest(rev)
    raw0 = json.dumps(rev.document_json, sort_keys=True)

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        assert client.post(f"/api/projects/{proj.id}/engineering-audit").status_code == 200
        assert client.post(f"/api/projects/{proj.id}/engineering-audit").status_code == 200
        assert client.get(f"/api/projects/{proj.id}/engineering-audit").status_code == 200
        r1 = client.post(
            f"/api/projects/{proj.id}/engineering-signoff",
            json={
                "revision_id": rev.id,
                "document_sha256": sha0,
                "reviewer_name": "Er. Guard",
                "license_id": "PE-99",
                "credential_id": cred.id,
                "confirmed_site_geotech": True,
            },
        )
        assert r1.status_code == 200, r1.text
        r2 = client.post(
            f"/api/projects/{proj.id}/engineering-signoff",
            json={
                "revision_id": rev.id,
                "document_sha256": sha0,
                "reviewer_name": "Er. Guard",
                "license_id": "PE-99",
                "credential_id": cred.id,
                "confirmed_site_geotech": True,
            },
        )
        assert r2.status_code == 200, r2.text
        r_post = client.post(f"/api/projects/{proj.id}/engineering-audit")
        assert r_post.status_code == 200
        assert r_post.json()["readinessState"] == "PROFESSIONALLY_APPROVED"
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    db_session.refresh(rev)
    assert document_digest(rev) == sha0
    assert json.dumps(rev.document_json, sort_keys=True) == raw0


def test_dstv_edge_cases_and_api_422_locks(client, db_session):
    """Verify DSTV special-char sanitization, missing Gate 1 lock, UR_max=1.0001 lock, and IFC4 vs IFC4X3 switching."""
    user = User(name="DSTV", email="dstv_edge@struvo.local", password_hash="x", role="admin", plan="admin")
    db_session.add(user)
    db_session.flush()
    proj = Project(name="DSTV Edge", project_type="building", user_id=user.id)
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="S1", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.flush()

    special_doc = {
        "project_id": proj.id,
        "metadata": {"steel_governance": True, "catalog_edition": "SP6_1964"},
        "components": [
            {
                "id": "c1",
                "name": "Beam × Ø24 — Main",
                "category": "beams",
                "layer": "beams",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.14, 6.0, 0.35]},
                "metadata": {
                    "steel_profile": "I_SECTION",
                    "section_label": "ISMB 350",
                    "piece_mark": "../../BAD*MARK—Ø1_" + "X" * 90,
                    "length_m": 6.0,
                    "math_to_bim": {"governing_limit_state": "IS 800 Cl. 8.2", "demand": [100.0], "resistance": [200.0], "UR_max": 0.5},
                },
            }
        ],
    }
    parts = extract_dstv_parts(special_doc)
    nc1 = render_dstv_part(parts[0])
    assert nc1.isascii() and nc1.startswith("ST\n") and nc1.strip().endswith("EN")
    _data, _mt, fname = generate_dstv_bundle(special_doc, piece_mark=parts[0].piece_mark)
    assert ".." not in fname and "/" not in fname and "\\" not in fname

    no_g1_doc = {
        "project_id": proj.id,
        "metadata": {"steel_governance": True},
        "components": [
            {
                "id": "c2",
                "name": "ISMB 350",
                "category": "beams",
                "layer": "beams",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.14, 6.0, 0.35]},
                "metadata": {"steel_profile": "I_SECTION", "section_label": "ISMB 350", "piece_mark": "B-1"},
            }
        ],
    }
    over_doc = copy.deepcopy(no_g1_doc)
    over_doc["components"][0]["metadata"]["math_to_bim"] = {
        "governing_limit_state": "IS 800 Cl. 8.2",
        "demand": [200.02],
        "resistance": [200.0],
        "UR_max": 1.0001,
    }
    rev_no_g1 = ModelRevision(project_id=proj.id, design_scenario_id=scen.id, revision_number=1, document_json=no_g1_doc, source="assistant")
    rev_over = ModelRevision(project_id=proj.id, design_scenario_id=scen.id, revision_number=2, document_json=over_doc, source="assistant")
    db_session.add_all([rev_no_g1, rev_over])
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        assert client.get(f"/api/projects/{proj.id}/exports/model.nc1?revision_id={rev_no_g1.id}").status_code == 422
        assert client.get(f"/api/projects/{proj.id}/exports/model.nc1?revision_id={rev_over.id}").status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert resolve_ifc_schema({"components": []}) == "IFC4"
    assert resolve_ifc_schema({"metadata": {"steel_governance": True}, "components": []}) == "IFC4X3"
    assert resolve_ifc_schema({"metadata": {"steel_governance": True}, "components": []}, schema="IFC4") == "IFC4"


def test_extreme_40m_20t_crane_peb_and_bounded_self_healing_escalation():
    """Verify 40m + 20t crane PEB passes 6-Gate BIM QA and impossible constraints escalate deterministically."""
    peb_40 = build_peb_warehouse(
        width_m=40.0,
        depth_m=48.0,
        eave_height_m=10.5,
        bay_count=6,
        include_cladding=True,
        include_crane=True,
        crane_capacity_t=20.0,
    )
    qa = evaluate_pre_save_bim_qa(
        {"project_type": "building", "metadata": {**peb_40["metadata"], "archetype": "peb_warehouse"}, "components": peb_40["components"]},
        require_math_to_bim_gates=True,
    )
    assert qa["passed"] is True, qa["summary"]
    assert qa["counts"]["bim_clashes"] == 0
    assert qa["counts"]["structural_connectivity"] == 0

    loop = BoundedSelfHealingLoop(max_iterations=99)
    assert loop.max_iterations == HARD_CAP_REPAIR_ITERATIONS
    res = loop.run(
        initial_state={"footprint_width_m": 40.0, "clear_eave_height_m": 12.0, "crane_capacity_t": 20.0, "ur": 1.6},
        evaluate_fn=lambda st: [{"check_id": "rafter_ltb", "status": "FAIL", "message": f"UR={st['ur']}"}],
        repair_fn=lambda st, _f, _step: {**st, "footprint_width_m": 32.0},
        constraints=ImmutableUserConstraints(footprint_width_m=40.0, clear_eave_height_m=12.0, crane_capacity_t=20.0),
    )
    assert res.converged is False
    assert res.escalation is not None and res.escalation.escalated is True
    assert len(res.escalation.safe_options) >= 2
