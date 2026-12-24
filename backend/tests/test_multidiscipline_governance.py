"""Black-box acceptance tests for Milestone M1: Multidiscipline Governance Kernel.

Validates contracts specified in SPEC.md §3.1, §3.2, §5 M1, and §7.1:
1. 24-node / 29-edge multidiscipline DAG, preservation of CANONICAL_DAG_EDGES &
   DEFAULT_DEPENDENCY_GRAPH, cross-discipline edge presence, and cycle rejection.
2. studio_for_node mapping for all 24 nodes to StudioLiteral and unknown-node errors.
3. propagate_studio_mutation downstream topological flagging & handler execution.
4. get_studio_code_matrix across studios/jurisdictions, 14 original REGISTERED_CODES
   preserved, and evaluate_compliance_claim gating on PARTIAL/UNSUPPORTED/ASSUMED.
5. DesignReadinessStateMachine non-forged transitions and ReadinessViolationError.
6. Four new independent verifiers in VERIFIER_REGISTRY: zero app.services.design.*
   imports, valid payload pass, and failure on >0.5% tampered delta or residual >= 1e-4.
"""

from __future__ import annotations

import ast
import copy
import math
from pathlib import Path
from typing import Any, get_args

import pytest

from app.services.governance import (
    CANONICAL_DAG_EDGES,
    DEFAULT_DEPENDENCY_GRAPH,
    MULTIDISCIPLINE_DAG_EDGES,
    MULTIDISCIPLINE_DEPENDENCY_GRAPH,
    REGISTERED_CODES,
    VERIFIER_REGISTRY,
    ArchitectureIndependentVerifier,
    AuditInputItem,
    CivilGeotechIndependentVerifier,
    CodeCoverageRecord,
    DependencyGraph,
    DependencyImpactRecord,
    DesignReadinessStateMachine,
    IndependentVerificationResult,
    MepfIndependentVerifier,
    ReadinessViolationError,
    RccStructuralIndependentVerifier,
    StudioLiteral,
    evaluate_compliance_claim,
    get_studio_code_matrix,
    get_verifier,
    propagate_studio_mutation,
    studio_for_node,
)

# ---------------------------------------------------------------------------
# 1. 24-Node / 29-Edge Multidiscipline DAG & Backward Compatibility
# ---------------------------------------------------------------------------

EXPECTED_ORIGINAL_STEEL_NODES: frozenset[str] = frozenset(
    {
        "site_and_loads",
        "frame_topology_and_2nd_order_analysis",
        "steel_member_sizing",
        "steel_connections_and_stiffeners",
        "base_plates_anchors_shear_lugs",
        "rcc_pedestals_and_stepped_footings",
        "foundation_rebar_cages_and_mats",
        "envelope_cladding_gutters",
        "mepf_plenum_clearance_and_clashes",
        "ifc_and_dstv_exports",
        "piece_mark_bom",
    }
)

EXPECTED_NODE_STUDIO: dict[str, StudioLiteral] = {
    "site_survey_and_terrain": "civil",
    "site_and_loads": "structural",
    "geotech_stratigraphy_and_fem": "civil",
    "civil_alignment_and_corridor": "civil",
    "stormwater_hydrology_hydraulics": "civil",
    "arch_spatial_program_and_massing": "architecture",
    "arch_envelope_and_openings": "architecture",
    "arch_egress_daylight_compliance": "architecture",
    "envelope_cladding_gutters": "architecture",
    "frame_topology_and_2nd_order_analysis": "structural",
    "shell_plate_mat_fea": "structural",
    "modal_and_response_spectrum": "structural",
    "steel_member_sizing": "structural",
    "rcc_member_and_wall_design": "structural",
    "steel_connections_and_stiffeners": "structural",
    "base_plates_anchors_shear_lugs": "structural",
    "rcc_pedestals_and_stepped_footings": "structural",
    "foundation_rebar_cages_and_mats": "structural",
    "mepf_thermal_loads_hap": "mepf",
    "mepf_hvac_plumbing_fire_networks": "mepf",
    "mepf_electrical_sld_etap": "mepf",
    "mepf_plenum_clearance_and_clashes": "mepf",
    "ifc_and_dstv_exports": "structural",
    "piece_mark_bom": "structural",
}


def test_multidiscipline_dag_structure_and_backward_compatibility():
    nodes = MULTIDISCIPLINE_DEPENDENCY_GRAPH.nodes
    edges = MULTIDISCIPLINE_DEPENDENCY_GRAPH.edges()

    assert len(nodes) == 24
    assert len(set(nodes)) == 24
    assert len(edges) == 29
    assert len(MULTIDISCIPLINE_DAG_EDGES) == 29

    # All 11 original CANONICAL_DAG_EDGES nodes preserved
    original_nodes = {n for pair in CANONICAL_DAG_EDGES for n in pair}
    assert original_nodes == EXPECTED_ORIGINAL_STEEL_NODES
    assert original_nodes.issubset(set(nodes))

    # Original CANONICAL_DAG_EDGES (11 nodes, 12 edges) and DEFAULT_DEPENDENCY_GRAPH untouched
    assert len(CANONICAL_DAG_EDGES) == 12
    assert len(DEFAULT_DEPENDENCY_GRAPH.nodes) == 11
    assert len(DEFAULT_DEPENDENCY_GRAPH.edges()) == 12
    assert set(DEFAULT_DEPENDENCY_GRAPH.edges()) == set(CANONICAL_DAG_EDGES)

    # Required cross-discipline link between structural framing and MEPF plenum clashes
    assert (
        "frame_topology_and_2nd_order_analysis",
        "mepf_plenum_clearance_and_clashes",
    ) in edges

    # Single root, two terminal sinks, zero orphans
    roots = [n for n in nodes if not MULTIDISCIPLINE_DEPENDENCY_GRAPH.parents(n)]
    sinks = [n for n in nodes if not MULTIDISCIPLINE_DEPENDENCY_GRAPH.children(n)]
    assert roots == ["site_survey_and_terrain"]
    assert set(sinks) == {"ifc_and_dstv_exports", "piece_mark_bom"}

    # Cycle and self-loop rejection
    with pytest.raises(ValueError):
        DependencyGraph((("a", "b"), ("b", "c"), ("c", "a")))
    with pytest.raises(ValueError):
        DependencyGraph((("a", "a"),))


# ---------------------------------------------------------------------------
# 2. studio_for_node Mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("node_id,expected_studio", sorted(EXPECTED_NODE_STUDIO.items()))
def test_studio_for_node_maps_all_24_nodes(node_id: str, expected_studio: StudioLiteral):
    valid_studios = set(get_args(StudioLiteral))
    assert valid_studios == {"architecture", "structural", "mepf", "civil"}
    studio = studio_for_node(node_id)
    assert studio in valid_studios
    assert studio == expected_studio


@pytest.mark.parametrize("bad_node", ["", "unknown_node", "arch_massing", "steel_design"])
def test_studio_for_node_rejects_unknown_node(bad_node: str):
    with pytest.raises(ValueError):
        studio_for_node(bad_node)


# ---------------------------------------------------------------------------
# 3. Cross-Discipline Mutation Propagation
# ---------------------------------------------------------------------------


def test_propagate_studio_mutation_from_arch_massing():
    executed: list[str] = []
    state: dict[str, Any] = {"revision": 1}

    def _make_handler(node_name: str):
        def _run(st: dict[str, Any]) -> dict[str, Any]:
            executed.append(node_name)
            return {f"ran_{node_name}": True}

        return _run

    handlers = {
        node: _make_handler(node) for node in MULTIDISCIPLINE_DEPENDENCY_GRAPH.nodes
    }

    result = propagate_studio_mutation(
        "arch_spatial_program_and_massing", state, handlers=handlers
    )

    assert result["trigger_node"] == "arch_spatial_program_and_massing"
    assert result["trigger_studio"] == "architecture"

    dirty_nodes: list[str] = result["dirty_nodes"]
    recalculated: list[str] = result["recalculated_nodes"]
    records: list[DependencyImpactRecord] = result["records"]

    assert len(records) == 1
    assert isinstance(records[0], DependencyImpactRecord)
    assert recalculated == dirty_nodes
    assert executed == dirty_nodes

    # Must affect architecture, structural, and mepf studios (and NOT upstream civil root)
    assert set(result["affected_studios"]) == {"architecture", "structural", "mepf"}
    assert "site_survey_and_terrain" not in dirty_nodes
    assert "site_and_loads" not in dirty_nodes
    assert "civil_alignment_and_corridor" not in dirty_nodes
    assert "stormwater_hydrology_hydraulics" not in dirty_nodes
    assert "geotech_stratigraphy_and_fem" not in dirty_nodes

    expected_downstream = {
        "arch_spatial_program_and_massing",
        "arch_envelope_and_openings",
        "arch_egress_daylight_compliance",
        "envelope_cladding_gutters",
        "frame_topology_and_2nd_order_analysis",
        "shell_plate_mat_fea",
        "modal_and_response_spectrum",
        "rcc_member_and_wall_design",
        "steel_member_sizing",
        "steel_connections_and_stiffeners",
        "base_plates_anchors_shear_lugs",
        "rcc_pedestals_and_stepped_footings",
        "foundation_rebar_cages_and_mats",
        "mepf_thermal_loads_hap",
        "mepf_hvac_plumbing_fire_networks",
        "mepf_electrical_sld_etap",
        "mepf_plenum_clearance_and_clashes",
        "ifc_and_dstv_exports",
        "piece_mark_bom",
    }
    assert set(dirty_nodes) == expected_downstream

    # Verify strict topological order across every edge inside the dirty subgraph
    rank = {node: idx for idx, node in enumerate(dirty_nodes)}
    for src, dst in MULTIDISCIPLINE_DEPENDENCY_GRAPH.edges():
        if src in rank and dst in rank:
            assert rank[src] < rank[dst], f"Edge ({src} -> {dst}) violated topological order"

    # Without handlers, dirty_nodes still flagged and recalculated_nodes is empty
    dry_run = propagate_studio_mutation("arch_spatial_program_and_massing", {})
    assert dry_run["dirty_nodes"] == dirty_nodes
    assert dry_run["recalculated_nodes"] == []


# ---------------------------------------------------------------------------
# 4. Multi-Jurisdiction Code Matrix & Compliance Claim Guard
# ---------------------------------------------------------------------------

ORIGINAL_14_REGISTERED_CODES: frozenset[str] = frozenset(
    {
        "IS_800_2007",
        "IS_2062_2011",
        "IS_808_1989",
        "SP_6_1_1964",
        "IS_1161_2014",
        "IS_4923_1997",
        "IS_801_1975",
        "IS_875_PART_1_3_2015",
        "IS_1893_PART_1_2016",
        "IS_1367_3757_4000",
        "IS_813_816_9595",
        "IS_11384_2022",
        "IS_456_2000",
        "EN_1992_4_CIDECT_ISO_14346",
    }
)


@pytest.mark.parametrize("studio", ["architecture", "structural", "mepf", "civil"])
@pytest.mark.parametrize("jurisdiction", ["IN", "US", "EU"])
def test_get_studio_code_matrix_covers_studios_and_jurisdictions(
    studio: str, jurisdiction: str
):
    records = get_studio_code_matrix(studio, jurisdiction)
    assert len(records) >= 1
    assert all(isinstance(r, CodeCoverageRecord) for r in records)
    assert all(r.check_coverage for r in records)
    # Multi-jurisdiction codes can include INTL alongside the requested region
    assert all(r.jurisdiction in {jurisdiction, "INTL"} for r in records)


def test_code_registry_preserves_original_14_and_gates_compliance_claims():
    assert ORIGINAL_14_REGISTERED_CODES.issubset(set(REGISTERED_CODES.keys()))

    with pytest.raises(ValueError):
        get_studio_code_matrix("unknown_studio", "IN")
    with pytest.raises(ValueError):
        get_studio_code_matrix("architecture", "MARS")

    verified_input = AuditInputItem(
        name="wind_vb",
        value=44.0,
        unit="m/s",
        source="SITE_DATA",
        source_ref="IS 875-3",
    )
    assumed_input = AuditInputItem(
        name="soil_sbc",
        value=180.0,
        unit="kPa",
        source="ASSUMED",
    )

    supported_rec = CodeCoverageRecord(
        code_id="TEST_FULL",
        jurisdiction="IN",
        standard="Test Standard",
        edition="2025",
        check_coverage={"check_a": "SUPPORTED", "check_b": "SUPPORTED"},
    )
    partial_rec = CodeCoverageRecord(
        code_id="TEST_PARTIAL",
        jurisdiction="US",
        standard="IBC 2024",
        edition="2024",
        check_coverage={"check_a": "SUPPORTED", "check_b": "PARTIAL"},
        unsupported_reasons={"check_b": "Simplified check only"},
    )
    unsupported_rec = CodeCoverageRecord(
        code_id="TEST_UNSUP",
        jurisdiction="EU",
        standard="EN 1998-1",
        edition="2004",
        check_coverage={"check_a": "SUPPORTED", "check_b": "UNSUPPORTED"},
        unsupported_reasons={"check_b": "Pushover deferred"},
    )

    ok_full, blockers_full = evaluate_compliance_claim(
        [supported_rec], governing_inputs=[verified_input]
    )
    assert ok_full is True
    assert blockers_full == []

    ok_partial, blockers_partial = evaluate_compliance_claim(
        [partial_rec], governing_inputs=[verified_input]
    )
    assert ok_partial is False
    assert any("PARTIAL" in b for b in blockers_partial)

    ok_unsup, blockers_unsup = evaluate_compliance_claim(
        [unsupported_rec], governing_inputs=[verified_input]
    )
    assert ok_unsup is False
    assert any("UNSUPPORTED" in b for b in blockers_unsup)

    ok_assumed, blockers_assumed = evaluate_compliance_claim(
        [supported_rec], governing_inputs=[verified_input, assumed_input]
    )
    assert ok_assumed is False
    assert any("ASSUMED" in b for b in blockers_assumed)


# ---------------------------------------------------------------------------
# 5. DesignReadinessStateMachine Non-Forged Readiness Guard
# ---------------------------------------------------------------------------


def test_readiness_state_machine_forbids_automated_professional_approval():
    iv_ok = IndependentVerificationResult(
        verifier_id="rcc-structural-independent-verifier",
        verifier_version="1.0.0",
        passed=True,
        global_equilibrium_residual_kn=1e-7,
        mass_reconciliation_rel_diff=0.0,
        deltas=[],
        blockers=[],
    )

    state_verified, blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=True,
        lod_detailed=True,
        bim_qa_passed=True,
        ids_passed=True,
        solver_converged=True,
        max_utilization=0.82,
        independent_verification=iv_ok,
        compliance_claim_allowed=True,
    )
    assert state_verified == "COMPUTATIONALLY_VERIFIED"
    assert blockers == ["Pending Licensed PE/SE Review"]

    state_detailed, blockers_det = DesignReadinessStateMachine.evaluate(
        has_geometry=True,
        lod_detailed=True,
        bim_qa_passed=True,
        ids_passed=False,
        solver_converged=True,
        max_utilization=0.82,
        independent_verification=None,
    )
    assert state_detailed == "DETAILED"
    assert blockers_det

    state_prelim, _ = DesignReadinessStateMachine.evaluate(
        has_geometry=True,
        has_assumed_inputs=True,
        lod_detailed=True,
        bim_qa_passed=True,
    )
    assert state_prelim == "PRELIMINARY"

    state_concept, _ = DesignReadinessStateMachine.evaluate(
        has_geometry=True,
        is_massing_only=True,
    )
    assert state_concept == "CONCEPTUAL"

    for forged in ("PROFESSIONALLY_APPROVED", "professionally_approved"):
        with pytest.raises(ReadinessViolationError):
            DesignReadinessStateMachine.evaluate(
                has_geometry=True,
                lod_detailed=True,
                bim_qa_passed=True,
                ids_passed=True,
                solver_converged=True,
                max_utilization=0.82,
                independent_verification=iv_ok,
                compliance_claim_allowed=True,
                requested_state=forged,
            )


# ---------------------------------------------------------------------------
# 6. Independent Verifiers (Isolation, Valid Pass, Tampered Fail)
# ---------------------------------------------------------------------------


def _valid_arch_payload() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    # U = 1 / (0.13 + 0.04 + 0.20/0.80 + 0.05/0.04) = 1 / 1.67
    r_total = 0.13 + 0.04 + (0.20 / 0.80) + (0.05 / 0.04)
    u_val = 1.0 / r_total
    # Daylight factor DF = (0.75 * 18.0 * 42.0) / (240.0 * (1 - 0.5^2))
    df_val = (0.75 * 18.0 * 42.0) / (240.0 * (1.0 - 0.5 * 0.5))
    doc = {"rooms": [{"id": "r1", "area_m2": 120.0}, {"id": "r2", "area_m2": 80.0}]}
    basis = {"plot_area_m2": 500.0}
    solver = {
        "area_balance_residual_m2": 1e-6,
        "plot_area_m2": 500.0,
        "gross_floor_area_m2": 600.0,
        "far": 1.2,
        "footprint_area_m2": 200.0,
        "ground_coverage_pct": 40.0,
        "thermal_layers": [
            {"thickness_m": 0.20, "k_w_mk": 0.80},
            {"thickness_m": 0.05, "k_w_mk": 0.04},
        ],
        "u_value_w_m2k": u_val,
        "window_area_m2": 18.0,
        "facade_wall_area_m2": 60.0,
        "wwr": 0.30,
        "daylight": {
            "transmittance_t": 0.75,
            "window_area_m2": 18.0,
            "sky_angle_deg": 42.0,
            "interior_surface_area_m2": 240.0,
            "mean_reflectance_r": 0.50,
            "daylight_factor_pct": df_val,
        },
        "egress": {
            "max_travel_distance_m": 22.0,
            "limit_travel_distance_m": 30.0,
            "occupant_load": 150.0,
            "unit_width_mm_per_person": 10.0,
            "required_exit_width_m": 1.5,
        },
        "total_program_area_m2": 200.0,
    }
    return doc, basis, solver


def _valid_rcc_payload() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    # IS 456 beam: xu = (0.87*415*1256)/(0.36*25*300) = 168.006 mm < 0.46*450 = 207 mm
    xu = (0.87 * 415.0 * 1256.0) / (0.36 * 25.0 * 300.0)
    mu_cap = (0.87 * 415.0 * 1256.0 * (450.0 - 0.416 * xu)) / 1e6
    ag, asc = 400.0 * 400.0, 2513.0
    puz = (0.45 * 25.0 * (ag - asc) + 0.75 * 415.0 * asc) / 1000.0
    pu_cap = (0.40 * 25.0 * (ag - asc) + 0.67 * 415.0 * asc) / 1000.0
    bresler_ur = (80.0 / 150.0) ** 1.2 + (40.0 / 120.0) ** 1.2
    doc = {"components": [{"id": "c1", "volume_m3": 12.0}, {"id": "b1", "volume_m3": 8.0}]}
    basis = {"concrete_density_kg_m3": 2500.0}
    solver = {
        "applied_forces_kn": [[0.0, 0.0, -500.0]],
        "support_reactions_kn": [[0.0, 0.0, 250.0], [0.0, 0.0, 250.0]],
        "beam_flexure": {
            "code": "IS456",
            "b_mm": 300.0,
            "d_mm": 450.0,
            "ast_mm2": 1256.0,
            "fck_mpa": 25.0,
            "fy_mpa": 415.0,
            "mu_cap_knm": mu_cap,
        },
        "column_pmm": {
            "code": "IS456",
            "ag_mm2": ag,
            "asc_mm2": asc,
            "fck_mpa": 25.0,
            "fy_mpa": 415.0,
            "puz_kn": puz,
            "pu_cap_kn": pu_cap,
            "mux_knm": 80.0,
            "muy_knm": 40.0,
            "mux1_knm": 150.0,
            "muy1_knm": 120.0,
            "alpha_n": 1.2,
            "bresler_ur": bresler_ur,
        },
        "punching_shear": {
            "vu_kn": 360.0,
            "b0_mm": 1600.0,
            "d_mm": 300.0,
            "vu_stress_mpa": (360.0 * 1000.0) / (1600.0 * 300.0),
            "vc_stress_mpa": 1.25,
        },
        "modal_seismic": {
            "modal_mass_participation_pct": 94.5,
            "ah": 0.06,
            "seismic_weight_kn": 4000.0,
            "vb_kn": 240.0,
        },
        "total_concrete_mass_kg": 50000.0,
    }
    return doc, basis, solver


def _valid_mepf_payload() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    g = 9.80665
    m_dot = 2.408
    q_s = m_dot * 1.006 * 12.0
    q_l = m_dot * 2501.0 * 0.004
    hf = 0.02 * (50.0 / 0.15) * (2.0 ** 2) / (2.0 * g)
    ik = (1.05 * 11.0) / (math.sqrt(3.0) * 0.45)
    cos_phi = 0.85
    sin_phi = math.sqrt(1.0 - cos_phi ** 2)
    vd_pct = (
        math.sqrt(3.0) * 120.0 * (80.0 / 1000.0) * (0.25 * cos_phi + 0.08 * sin_phi) / 415.0
    ) * 100.0
    solver = {
        "hvac_load": {
            "mass_flow_kg_s": m_dot,
            "delta_t_k": 12.0,
            "delta_w_kg_kg": 0.004,
            "q_sensible_kw": q_s,
            "q_latent_kw": q_l,
            "q_total_kw": q_s + q_l,
        },
        "pipe_network": {
            "max_nodal_imbalance_l_s": 1e-6,
            "loop_head_closure_m": 1e-6,
            "total_inflow_l_s": 12.5,
            "total_outflow_l_s": 12.5,
            "f": 0.02,
            "length_m": 50.0,
            "diameter_m": 0.15,
            "velocity_m_s": 2.0,
            "hf_m": hf,
        },
        "electrical": {
            "bus_power_mismatch_pu": 1e-6,
            "u_n_kv": 11.0,
            "z_th_ohm": 0.45,
            "ik_ka": ik,
            "i_a": 120.0,
            "length_m": 80.0,
            "r_ohm_km": 0.25,
            "x_ohm_km": 0.08,
            "cos_phi": cos_phi,
            "u_ll_v": 415.0,
            "vd_pct": vd_pct,
        },
    }
    return {}, {}, solver


def _valid_civil_payload() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    g = 9.80665
    phi_rad = math.radians(30.0)
    tan_phi = math.tan(phi_rad)
    nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
    nc = (nq - 1.0) / tan_phi
    ngamma = 2.0 * (nq + 1.0) * tan_phi
    q_ult = 10.0 * nc + 18.0 * 1.5 * nq + 0.5 * 18.0 * 2.0 * ngamma
    v_prism = (100.0 / 6.0) * (12.0 + 4.0 * 15.0 + 18.0)
    v_ms = 120.0 / 3.6
    cant = (1.676 * v_ms * v_ms) / (g * 600.0)
    solver = {
        "alignment_clothoid": {
            "ls_m": 90.0,
            "radius_m": 600.0,
            "spiral_angle_rad": 90.0 / (2.0 * 600.0),
            "clothoid_a_m": math.sqrt(600.0 * 90.0),
            "design_speed_kmh": 120.0,
            "track_gauge_m": 1.676,
            "cant_m": cant,
        },
        "earthworks": {
            "a1_m2": 12.0,
            "am_m2": 15.0,
            "a2_m2": 18.0,
            "length_m": 100.0,
            "volume_m3": v_prism,
            "total_cut_m3": 1500.0,
            "total_fill_m3": 1100.0,
            "net_earthwork_m3": 400.0,
        },
        "stormwater": {
            "c_runoff": 0.75,
            "i_mm_hr": 80.0,
            "area_ha": 2.4,
            "q_peak_m3_s": (0.75 * 80.0 * 2.4) / 360.0,
            "hgl_m": [101.2, 100.8],
            "egl_m": [101.5, 101.1],
        },
        "geotech": {
            "seepage_flux_residual": 1e-6,
            "c_kpa": 10.0,
            "phi_deg": 30.0,
            "gamma_kn_m3": 18.0,
            "df_m": 1.5,
            "b_m": 2.0,
            "q_ult_kpa": q_ult,
            "fos": 1.8,
            "required_fos": 1.5,
        },
    }
    return {}, {}, solver


def test_multidiscipline_verifiers_have_zero_design_imports():
    verifier_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "services"
        / "governance"
        / "multidiscipline_verifiers.py"
    )
    tree = ast.parse(verifier_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("app.services.design")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("app.services.design")

    assert set(VERIFIER_REGISTRY.keys()) == {
        "architecture",
        "structural_steel",
        "structural_rcc",
        "timber",
        "mepf",
        "civil",
        "special_infra",
    }
    assert isinstance(get_verifier("architecture"), ArchitectureIndependentVerifier)
    assert isinstance(get_verifier("structural", "rcc"), RccStructuralIndependentVerifier)
    assert isinstance(get_verifier("mepf"), MepfIndependentVerifier)
    assert isinstance(get_verifier("civil"), CivilGeotechIndependentVerifier)
    assert get_verifier("timber").verifier_id == "timber-independent-verifier"
    assert get_verifier("special_infra").verifier_id == "special-infra-independent-verifier"


@pytest.mark.parametrize(
    "registry_key,payload_fn,tamper_delta_fn,tamper_residual_fn",
    [
        (
            "architecture",
            _valid_arch_payload,
            lambda s: s.__setitem__("far", s["far"] * 1.02),
            lambda s: s.__setitem__("area_balance_residual_m2", 1e-4),
        ),
        (
            "structural_rcc",
            _valid_rcc_payload,
            lambda s: s["beam_flexure"].__setitem__(
                "mu_cap_knm", s["beam_flexure"]["mu_cap_knm"] * 1.02
            ),
            lambda s: s.__setitem__("support_reactions_kn", [[0.0, 0.0, 250.0], [0.0, 0.0, 249.5]]),
        ),
        (
            "mepf",
            _valid_mepf_payload,
            lambda s: s["hvac_load"].__setitem__(
                "q_sensible_kw", s["hvac_load"]["q_sensible_kw"] * 1.02
            ),
            lambda s: s["pipe_network"].__setitem__("max_nodal_imbalance_l_s", 1e-4),
        ),
        (
            "civil",
            _valid_civil_payload,
            lambda s: s["geotech"].__setitem__(
                "q_ult_kpa", s["geotech"]["q_ult_kpa"] * 1.02
            ),
            lambda s: s["geotech"].__setitem__("seepage_flux_residual", 1e-4),
        ),
    ],
)
def test_multidiscipline_verifiers_pass_valid_and_reject_tampered(
    registry_key: str,
    payload_fn,
    tamper_delta_fn,
    tamper_residual_fn,
):
    verifier = VERIFIER_REGISTRY[registry_key]
    doc, basis, solver = payload_fn()

    res_ok = verifier.verify(doc, basis, copy.deepcopy(solver))
    assert res_ok.passed is True, f"{registry_key} failed valid payload: {res_ok.blockers}"
    assert res_ok.blockers == []
    assert res_ok.global_equilibrium_residual_kn < 1e-4
    assert len(res_ok.deltas) >= 1

    # Inject >0.5% delta tamper -> must fail
    solver_delta = copy.deepcopy(solver)
    tamper_delta_fn(solver_delta)
    res_delta = verifier.verify(doc, basis, solver_delta)
    assert res_delta.passed is False
    assert len(res_delta.blockers) >= 1

    # Inject residual >= 1e-4 -> must fail
    solver_res = copy.deepcopy(solver)
    tamper_residual_fn(solver_res)
    res_residual = verifier.verify(doc, basis, solver_res)
    assert res_residual.passed is False
    assert res_residual.global_equilibrium_residual_kn >= 1e-4
    assert len(res_residual.blockers) >= 1
