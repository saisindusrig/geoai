"""Tests for Real-World Civil Engineering Trust: 3D Direct Stiffness Solver, Multi-Code Checks, True-Profile IFC4, and Auditable PDF Dossier."""

from __future__ import annotations

import math
from types import SimpleNamespace

from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit
from app.services.design.structural_solver import FrameMember, FrameNode, solve_3d_frame
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.pdf_report import build_pdf


def test_cantilever_euler_bernoulli_analytical_benchmark():
    """Verify 3D 12-DOF stiffness solver matches closed-form cantilever deflection PL^3/(3EI) and exact equilibrium."""
    L = 6.0
    E = 2.0e8  # kPa (200 GPa)
    G = 7.7e7  # kPa
    A = 0.015  # m2
    Iy = 0.0004  # m4
    Iz = 0.0002  # m4
    J = 0.0001  # m4
    P = 100.0  # kN downward at tip

    nodes = [
        FrameNode(1, 0.0, 0.0, 0.0, fixed=True),
        FrameNode(2, L, 0.0, 0.0, fixed=False),
    ]
    members = [FrameMember("cantilever_1", 1, 2, "beam", E, G, A, Iy, Iz, J)]
    res = solve_3d_frame(nodes, members, {2: (0.0, 0.0, -P, 0.0, 0.0, 0.0)})

    expected_disp_mm = (P * (L ** 3) / (3.0 * E * Iy)) * 1000.0
    actual_disp_mm = abs(res["displacements"][2]["uz_mm"])
    rel_err = abs(actual_disp_mm - expected_disp_mm) / expected_disp_mm
    assert rel_err < 1e-3, f"Deflection mismatch: {actual_disp_mm} vs {expected_disp_mm}"

    # Exact global equilibrium proof
    eq = res["equilibriumProof"]
    assert eq["verified"] is True
    assert eq["maxResidualKn"] < 1e-6
    assert abs(res["reactions"][1]["Fz_kn"] - P) < 1e-3
    assert abs(abs(res["reactions"][1]["My_knm"]) - P * L) < 1e-2


def test_multi_code_engineering_audit_across_archetypes():
    cases = [
        ("building_steel_frame", "building", {"floors": 4, "width_m": 24.0, "depth_m": 18.0, "floor_height_m": 4.0}, "IS"),
        ("industrial_truss_shed", "building", {"width_m": 36.0, "depth_m": 20.0, "floor_height_m": 8.5, "bay_count_x": 5}, "US"),
        ("building_rcc_frame", "building", {"floors": 5, "width_m": 24.0, "depth_m": 18.0, "floor_height_m": 3.5}, "EUROCODE"),
        ("bridge_box_girder", "bridge", {"length_m": 90.0, "width_m": 14.0, "span_count": 3}, "IS"),
        ("bridge_i_girder", "bridge", {"length_m": 64.0, "width_m": 12.0, "span_count": 2, "girder_count": 4}, "US"),
        ("retaining_wall", "retaining_wall", {"length_m": 40.0, "height_m": 7.0, "width_m": 5.5}, "IS"),
    ]
    for arch, ptype, dims, code in cases:
        spec = UniversalStructuralSpec(
            project_type=ptype,
            archetype=arch,
            dimensions=dims,
            layers={"include_rebar_detail": True, "include_outer_finishes": True},
        )
        objs = compile_universal_design(spec)["geometry_spec"]["objects"]
        cfg = DesignBasisConfig(design_code=code, soil_sbc_kpa=250.0, seismic_zone="III")
        out = run_engineering_code_audit(objs, archetype=arch, dims=dims, config=cfg)

        assert out["overallStatus"] in ("PASS", "WARNING", "FAIL")
        assert len(out["checks"]) >= 3
        for ck in out["checks"]:
            assert ck["codeClause"]
            assert ck["formula"]
            assert ck["substitution"]
            assert ck["provenance"] in ("CODE_COMPUTED", "ASSUMED", "MEASURED_GEOTECH")

        if arch != "retaining_wall":
            assert out["solverSummary"] is not None
            assert out["solverSummary"]["equilibriumProof"]["verified"] is True
            assert out["solverSummary"]["equilibriumProof"]["maxResidualKn"] < 1e-4
        if arch.startswith("bridge_"):
            assert any(ck["id"] == "bridge_scour_depth" for ck in out["checks"])
        if arch in ("building_steel_frame", "industrial_truss_shed"):
            assert any(ck["id"] == "steel_baseplate_bearing" for ck in out["checks"])
            assert out["steelConnectionAudit"]["maxBaseplateGapMm"] <= 1.0
            assert len(out["componentUtilizations"]) > 10


def test_true_profile_ifc4_export_for_steel_sections():
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="industrial_truss_shed",
        dimensions={"width_m": 24.0, "depth_m": 16.0, "floor_height_m": 8.0, "bay_count_x": 3},
        layers={"include_rebar_detail": True, "include_outer_finishes": True},
    )
    objs = compile_universal_design(spec)["geometry_spec"]["objects"]
    # Build editable-model-style component dicts carrying footprint_xy & metadata (include extruded steel profiles)
    steel_objs = [o for o in objs if o.get("footprint_xy")][:25]
    assert len(steel_objs) >= 10
    components = []
    for idx, o in enumerate(steel_objs):
        components.append({
            "id": f"c_{idx}",
            "name": o["name"],
            "category": o["layer"],
            "layer_group": o["layer"],
            "material_family": "steel" if o["layer"] in ("steel", "trusses", "beams") else "concrete",
            "transform": {"position": o.get("center", [0, 0, 0]), "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
            "geometry": {
                "kind": o["kind"],
                "size": o.get("size", [0.4, 0.4, 4.0]),
                "height_m": o.get("height_m", 4.0),
                "footprint_xy": o.get("footprint_xy"),
            },
            "metadata": o.get("metadata") or {},
        })
    ifc_bytes = generate_ifc({"components": components, "origin": {"lat": 12.97, "lng": 77.59, "elevation_m": 0.0}}, project_name="Steel Shed Test")
    ifc_text = ifc_bytes.decode("utf-8")
    assert "ISO-10303-21;" in ifc_text
    assert "IFCARBITRARYCLOSEDPROFILEDEF" in ifc_text
    assert "Pset_StruvoCivil_Engineering" in ifc_text


def test_auditable_pdf_dossier_renders_cleanly():
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_steel_frame",
        dimensions={"floors": 3, "width_m": 18.0, "depth_m": 12.0, "floor_height_m": 3.8},
        layers={"include_rebar_detail": True, "include_outer_finishes": True},
    )
    objs = compile_universal_design(spec)["geometry_spec"]["objects"]
    audit = run_engineering_code_audit(objs, archetype="building_steel_frame", dims={"floors": 3, "width_m": 18.0, "depth_m": 12.0, "floor_height_m": 3.8})
    proj = SimpleNamespace(id=99, name="Steel Frame Audit Test", project_type="building", units="metric", location_name="Bengaluru", center_lat=12.97, center_lng=77.59, status="active", accuracy_tier="concept")
    pdf_bytes = build_pdf(proj, None, None, None, engineering_audit=audit)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 4000


def test_cable_stayed_800m_zero_gap_load_path_and_single_screw_fasteners():
    from app.services.design.bim_coordination import run_bim_clash_detection

    spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_cable_stayed",
        foundation_type="pile_group",
        dimensions={
            "length_m": 800.0,
            "width_m": 12.0,
            "clearance_m": 12.0,
            "span_count": 12,
            "span_length_m": 66.0,
            "foundation_depth_m": 12.0,
            "pile_diameter_m": 1.2,
            "piles_per_cap": 6,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_lighting": True},
    )
    compiled = compile_universal_design(spec)
    objs = compiled["geometry_spec"]["objects"]

    # 1. Verify zero underground girders at abutments (ground_z = 0.0)
    girder_objs = [o for o in objs if o.get("layer") == "girders"]
    assert len(girder_objs) > 20
    for g in girder_objs:
        g_depth = float((g.get("metadata") or {}).get("depth_m") or g.get("size", [1, 1, 1.8])[2])
        assert g["center"][2] - g_depth * 0.5 > 0.8, f"Girder {g['name']} dipped too low / underground: center_z={g['center'][2]}"

    # 2. Run full engineering code & 3D load-path audit
    audit = run_engineering_code_audit(
        objs,
        archetype="bridge_cable_stayed",
        dims={"length_m": 800.0, "width_m": 12.0, "span_length_m": 66.0, "girder_count": 3},
    )
    conn_audit = audit["steelConnectionAudit"]
    assert conn_audit is not None
    assert conn_audit["passed"] is True, f"Load-path audit issues: {conn_audit['issues']}"
    assert conn_audit["checkedPierColumns"] >= 4
    assert conn_audit["maxPierCapGapMm"] == 0.0
    assert conn_audit["checkedPylonLegs"] == 4
    assert conn_audit["pylonFoundationVerified"] is True
    assert conn_audit["checkedStayCables"] >= 48
    assert conn_audit["crossingStayCablePairs"] == 0
    assert conn_audit["stayCableAnchorageVerified"] is True

    # 3. Verify itemized single-screw / bolt / stud / wedge-anchorage schedule
    fab = audit["steelFabricationSchedule"]
    assert fab is not None
    assert fab["totalFastenerPieces"] > 3000
    assert fab["fasteners"]["hsfgBoltsGr109"] > 400
    assert fab["fasteners"]["anchorBolts"] > 200
    assert fab["fasteners"]["clampAndCapScrews"] > 200
    assert fab["fasteners"]["stayCableWedgeHeads"] >= 96
    assert fab["fasteners"]["compositeShearStuds19mm"] > 500
    sku_dias = {row["diameterMm"] for row in fab["itemizedFasteners"]}
    for expected_dia in (10, 12, 16, 19, 20, 22, 24, 28, 30, 36, 165):
        assert expected_dia in sku_dias, f"Missing expected fastener diameter {expected_dia}mm in {sku_dias}"

    # 4. Verify 3D multi-discipline BIM clash detection has 0 false-positive clashes
    clash_report = run_bim_clash_detection(objs)
    assert clash_report["clash_count"] == 0, f"Unexpected clashes: {clash_report['clashes'][:5]}"
