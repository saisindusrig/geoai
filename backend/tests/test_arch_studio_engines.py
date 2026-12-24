"""Black-box acceptance & benchmark tests for Milestone M2: Architecture Studio Deterministic Engines.

Validates contracts specified in SPEC.md §5 M2 and §7.2 across:
1. Spatial Program & BIM QA (`arch_spatial_engine.py`, `bim_qa_gate.py`)
2. Freeform CAD & Dual-OCCT Process Isolation (`arch_freeform_cad.py`)
3. Building Physics, Code Compliance & Independent Verifier (`arch_physics_and_code.py`, `multidiscipline_verifiers.py`)
4. 2D Drawing Sheets, SVG, AC1015 DXF & Schedules (`arch_sheet_generator.py`)
"""

from __future__ import annotations

import ast
import io
import math
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from copy import deepcopy
from typing import Any

import ezdxf
import pytest

from app.services.design.arch_freeform_cad import (
    FreeformMeshResult,
    boolean_massing,
    diagrid_freeform_facade,
    loft_profiles,
    revolve_profile,
    sweep_along_spline,
    twisted_tower_shell,
)
from app.services.design.arch_physics_and_code import (
    ArchCodeLimits,
    ArchPhysicsReport,
    evaluate_arch_physics_and_code,
)
from app.services.design.arch_sheet_generator import (
    build_elevation_view,
    build_floor_plan_view,
    build_section_view,
    export_arch_sheets_dxf,
    generate_arch_drawing_set,
    generate_arch_schedules,
)
from app.services.design.arch_spatial_engine import (
    ArchSpatialModel,
    SpatialProgramSpec,
    ThermalLayerSpec,
    WallAssemblySpec,
    generate_arch_spatial_model,
    mutate_arch_spatial_model,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_identity import is_registered_catalog_id
from app.services.governance.models import CalculationAuditEntry
from app.services.governance.multidiscipline_verifiers import ArchitectureIndependentVerifier


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_non_overlapping_and_area_conserved(model: ArchSpatialModel) -> None:
    assert model.metrics["area_balance_residual_m2"] == 0.0
    expected_storey_area = model.spec.building_width_m * model.spec.building_depth_m
    by_storey: dict[int, list[Any]] = {}
    for rm in model.rooms:
        by_storey.setdefault(rm.storey_index, []).append(rm)

    assert len(by_storey) == model.spec.num_storeys
    for s_idx, rooms in by_storey.items():
        area_sum = sum(r.area_m2 for r in rooms)
        assert area_sum == pytest.approx(expected_storey_area, abs=1e-3), f"Storey {s_idx} area mismatch"
        zone_types = {r.zone_type for r in rooms}
        assert "corridor" in zone_types
        assert "core_stair" in zone_types
        assert "core_elevator" in zone_types
        for i in range(len(rooms)):
            a = rooms[i]
            for j in range(i + 1, len(rooms)):
                b = rooms[j]
                ix = max(0.0, min(a.x_max_m, b.x_max_m) - max(a.x_min_m, b.x_min_m))
                iy = max(0.0, min(a.y_max_m, b.y_max_m) - max(a.y_min_m, b.y_min_m))
                assert ix * iy <= 1e-6, f"Overlap between {a.room_id} and {b.room_id}"


def _assert_bim_qa_passes_strict(model: ArchSpatialModel) -> dict[str, Any]:
    for comp in model.components:
        cat_id = comp.get("catalog_id")
        assert isinstance(cat_id, str) and cat_id.startswith("arch_"), f"Unexpected catalog_id: {cat_id!r}"
        assert is_registered_catalog_id(cat_id), f"Unregistered catalog_id: {cat_id!r}"
        assert isinstance(comp.get("identity"), dict) and comp["identity"].get("catalog_id") == cat_id

    qa = evaluate_pre_save_bim_qa(model.document, strict_catalog_identity=True)
    assert qa["passed"] is True, f"BIM QA failed: {qa['summary']} | {qa['violations']}"
    assert qa["release_status"] == "PASS"
    assert qa["counts"]["identity_and_catalog"] == 0
    assert qa["counts"]["bim_clashes"] == 0
    assert qa["counts"]["structural_connectivity"] == 0
    return qa


# ---------------------------------------------------------------------------
# 1. Spatial Program & BIM QA (`arch_spatial_engine.py`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spec_kwargs",
    [
        {"num_storeys": 3, "jurisdiction": "IN", "occupancy_group": "business"},
        {"num_storeys": 4, "jurisdiction": "US", "occupancy_group": "mercantile", "building_width_m": 26.0, "building_depth_m": 18.0},
        {"num_storeys": 2, "jurisdiction": "EU", "occupancy_group": "residential", "curtain_wall_facades": ["S", "E"]},
    ],
)
def test_multi_storey_spatial_layout_conserves_area_and_passes_bim_qa(spec_kwargs: dict[str, Any]):
    model = generate_arch_spatial_model(SpatialProgramSpec(**spec_kwargs))

    assert len(model.storeys) == spec_kwargs["num_storeys"]
    assert model.metrics["num_storeys"] == spec_kwargs["num_storeys"]
    assert model.metrics["component_count"] == len(model.components)

    _assert_non_overlapping_and_area_conserved(model)
    _assert_bim_qa_passes_strict(model)

    # Every hosted opening must reference an existing wall and vice versa
    wall_map = {w.wall_id: w for w in model.walls}
    for op in model.openings:
        assert op.host_wall_id in wall_map
        assert op.opening_id in wall_map[op.host_wall_id].hosted_opening_ids


def test_parametric_mutations_update_hosted_openings_and_slabs_and_stay_valid():
    base = generate_arch_spatial_model(
        SpatialProgramSpec(
            num_storeys=3,
            building_width_m=24.0,
            building_depth_m=16.0,
            floor_to_floor_m=3.6,
            roof_type="flat",
            curtain_wall_facades=["S"],
        )
    )

    # 1. move_wall (corridor shift + east facade shift)
    m_corr = mutate_arch_spatial_model(base, "move_wall", {"wall_key": "corridor_center_y_m", "offset_m": 0.6})
    corr_wall_base = next(w for w in base.walls if w.wall_id == "wall_s0_corr_s")
    corr_wall_moved = next(w for w in m_corr.walls if w.wall_id == "wall_s0_corr_s")
    assert corr_wall_moved.start_xy[1] == pytest.approx(corr_wall_base.start_xy[1] + 0.6, abs=1e-4)
    # Hosted door on moved corridor wall moves in Y with the wall
    door_comp_base = next(c for c in base.components if c.get("id") in corr_wall_base.hosted_opening_ids)
    door_comp_moved = next(c for c in m_corr.components if c.get("id") == door_comp_base["id"])
    assert door_comp_moved["transform"]["position"][1] == pytest.approx(corr_wall_moved.start_xy[1], abs=1e-3)
    _assert_non_overlapping_and_area_conserved(m_corr)
    _assert_bim_qa_passes_strict(m_corr)

    # 2. resize_room (lobby width)
    m_room = mutate_arch_spatial_model(m_corr, "resize_room", {"room_id": "rm_s0_lobby", "width_m": 10.5})
    lobby_rm = next(r for r in m_room.rooms if r.room_id == "rm_s0_lobby")
    assert (lobby_rm.x_max_m - lobby_rm.x_min_m) == pytest.approx(10.5, abs=1e-3)
    entry_door_comp = next(c for c in m_room.components if c.get("id") == "door_s0_main_entry")
    assert entry_door_comp["transform"]["position"][0] == pytest.approx(
        0.5 * (lobby_rm.x_min_m + lobby_rm.x_max_m), abs=1e-3
    )
    _assert_non_overlapping_and_area_conserved(m_room)
    _assert_bim_qa_passes_strict(m_room)

    # 3. set_storey_height -> updates slab elevations, wall heights, roof elevation, elevator shaft
    m_height = mutate_arch_spatial_model(m_room, "set_storey_height", {"floor_to_floor_m": 4.2})
    assert m_height.spec.floor_to_floor_m == pytest.approx(4.2)
    assert m_height.metrics["building_height_m"] == pytest.approx(3 * 4.2, abs=1e-4)
    assert m_height.storeys[2].elevation_m == pytest.approx(2 * 4.2, abs=1e-4)
    s2_wall = next(w for w in m_height.walls if w.storey_index == 2)
    assert s2_wall.height_m == pytest.approx(4.2 - m_height.spec.slab_thickness_m, abs=1e-4)
    roof_comp = next(c for c in m_height.components if c.get("id") == "arch_roof_main")
    assert roof_comp["transform"]["position"][2] > 3 * 4.2
    _assert_non_overlapping_and_area_conserved(m_height)
    _assert_bim_qa_passes_strict(m_height)

    # 4. add_curtain_wall on East facade -> converts E walls to arch_curtain_wall & updates WWR
    m_cw = mutate_arch_spatial_model(m_height, "add_curtain_wall", {"facade": "E"})
    east_walls = [w for w in m_cw.walls if w.facade_cardinal == "E"]
    assert east_walls and all(w.is_curtain_wall and w.catalog_id == "arch_curtain_wall" for w in east_walls)
    assert not any(op.kind == "window" and op.facade_cardinal == "E" for op in m_cw.openings)
    assert m_cw.metrics["overall_wwr"] > m_height.metrics["overall_wwr"]
    _assert_bim_qa_passes_strict(m_cw)

    # 5. set_roof_type -> updates roof variant & pitch
    m_roof = mutate_arch_spatial_model(m_cw, "set_roof_type", {"roof_type": "standing_seam", "roof_pitch_deg": 14.0})
    assert m_roof.spec.roof_type == "standing_seam"
    roof_after = next(c for c in m_roof.components if c.get("id") == "arch_roof_main")
    assert roof_after["universal"]["identity"]["variant"] == "ROOF-SEAM-PPGL"
    assert roof_after["metadata"]["variant_id"] == "ROOF-SEAM-PPGL"
    assert roof_after["metadata"]["roof_pitch_deg"] == pytest.approx(14.0)
    _assert_bim_qa_passes_strict(m_roof)


def test_spatial_engine_rejects_invalid_mutations():
    base = generate_arch_spatial_model()
    with pytest.raises(ValueError):
        mutate_arch_spatial_model(base, "set_storey_height", {"floor_to_floor_m": 1.8})
    with pytest.raises(ValueError):
        mutate_arch_spatial_model(base, "add_curtain_wall", {"facade": "NE"})
    with pytest.raises(ValueError):
        mutate_arch_spatial_model(base, "set_roof_type", {"roof_type": "domed"})


# ---------------------------------------------------------------------------
# 2. Freeform CAD & Dual-OCCT Isolation (`arch_freeform_cad.py`)
# ---------------------------------------------------------------------------


def _assert_mesh_matches_analytical_volume(
    res: FreeformMeshResult,
    analytical_vol: float,
    *,
    rel_tol: float = 0.01,
) -> None:
    assert res.is_watertight is True
    assert res.volume_m3 > 0.0
    assert res.surface_area_m2 > 0.0
    assert len(res.vertices) >= 4
    assert len(res.faces) >= 4
    assert len(res.bounds_m) == 6
    tm = res.to_trimesh()
    assert tm.is_watertight is True
    rel_err = abs(res.volume_m3 - analytical_vol) / analytical_vol
    assert rel_err <= rel_tol, f"{res.operation} volume {res.volume_m3:.4f} vs analytical {analytical_vol:.4f} (err={rel_err:.4%})"


@pytest.mark.parametrize("use_worker", [True, False])
def test_freeform_loft_revolve_sweep_and_twisted_tower_volumes_within_1pct(use_worker: bool):
    # 1. Loft rectangular prism: 12 x 8 x 15 -> exact 1440 m3
    rect_pts = [[-6.0, -4.0], [6.0, -4.0], [6.0, 4.0], [-6.0, 4.0]]
    loft_prism = loft_profiles([rect_pts, rect_pts], heights_m=[0.0, 15.0], use_worker=use_worker)
    _assert_mesh_matches_analytical_volume(loft_prism, 12.0 * 8.0 * 15.0, rel_tol=0.01)

    # 2. Loft regular 96-gon cylinder: pi * R^2 * H
    radius = 5.0
    height = 12.0
    n_sides = 96
    circle_pts = [
        [radius * math.cos(2.0 * math.pi * k / n_sides), radius * math.sin(2.0 * math.pi * k / n_sides)]
        for k in range(n_sides)
    ]
    loft_cyl = loft_profiles([circle_pts, circle_pts], heights_m=[0.0, height], use_worker=use_worker)
    _assert_mesh_matches_analytical_volume(loft_cyl, math.pi * radius**2 * height, rel_tol=0.01)

    # 3. Revolve annular rectangle [r in 2..6, z in 0..10] -> pi * (6^2 - 2^2) * 10
    r_in, r_out, rev_h = 2.0, 6.0, 10.0
    prof_rz = [[r_in, 0.0], [r_out, 0.0], [r_out, rev_h], [r_in, rev_h]]
    rev_res = revolve_profile(prof_rz, angle_deg=360.0, segments=96, axis="z", use_worker=use_worker)
    _assert_mesh_matches_analytical_volume(rev_res, math.pi * (r_out**2 - r_in**2) * rev_h, rel_tol=0.01)

    # 4. Sweep rectangular section along straight and curved 3D splines
    sec_xy = [[-1.5, -1.0], [1.5, -1.0], [1.5, 1.0], [-1.5, 1.0]]
    straight_sweep = sweep_along_spline(
        sec_xy,
        [[0.0, 0.0, 0.0], [0.0, 0.0, 4.0], [0.0, 0.0, 8.0], [0.0, 0.0, 12.0]],
        segments=24,
        twist_deg=0.0,
        use_worker=use_worker,
    )
    _assert_mesh_matches_analytical_volume(straight_sweep, 3.0 * 2.0 * 12.0, rel_tol=0.01)

    curved_sweep = sweep_along_spline(
        sec_xy,
        [[0.0, 0.0, 0.0], [3.0, 0.0, 5.0], [5.0, 2.0, 10.0], [5.0, 6.0, 15.0]],
        segments=32,
        twist_deg=30.0,
        use_worker=use_worker,
    )
    assert curved_sweep.is_watertight is True
    assert curved_sweep.volume_m3 > 0.0

    # 5. Twisted tower shell: Cavalieri's theorem (constant cross-section -> W * D * H; tapered -> A0 * H * (1+s+s^2)/3)
    tw_w, tw_d, tw_h = 20.0, 14.0, 48.0
    tower_const = twisted_tower_shell(
        width_m=tw_w,
        depth_m=tw_d,
        height_m=tw_h,
        total_twist_deg=90.0,
        taper_ratio=1.0,
        storeys=12,
        use_worker=use_worker,
    )
    _assert_mesh_matches_analytical_volume(tower_const, tw_w * tw_d * tw_h, rel_tol=0.01)
    assert len(tower_const.facade_panel_schedule) == 12 * 4

    s = 0.70
    taper_vol = (tw_w * tw_d) * tw_h * (1.0 + s + s * s) / 3.0
    tower_taper = twisted_tower_shell(
        width_m=tw_w,
        depth_m=tw_d,
        height_m=tw_h,
        total_twist_deg=60.0,
        taper_ratio=s,
        storeys=10,
        use_worker=use_worker,
    )
    _assert_mesh_matches_analytical_volume(tower_taper, taper_vol, rel_tol=0.01)


def test_diagrid_and_boolean_massing_and_step_export():
    diagrid = diagrid_freeform_facade(
        base_radius_m=10.0,
        top_radius_m=8.0,
        height_m=24.0,
        u_divisions=10,
        v_divisions=4,
        twist_deg=25.0,
        strut_radius_m=0.14,
    )
    assert diagrid.is_watertight is True
    assert diagrid.volume_m3 > 0.0
    assert len(diagrid.facade_panel_schedule) == 10 * 4
    assert diagrid.geometry_backend == "trimesh_fallback"

    # Boolean difference: 10x10x10 box minus centered cylinder (R=2, H=10) via OCP worker
    box_a = {"kind": "box", "size": [10.0, 10.0, 10.0], "center": [0.0, 0.0, 5.0]}
    cyl_b = {"kind": "cylinder", "radius_m": 2.0, "height_m": 10.0, "center": [0.0, 0.0, 5.0]}
    diff_worker = boolean_massing("difference", box_a, cyl_b, use_worker=True, export_step=True)
    expected_diff_vol = 10.0**3 - math.pi * (2.0**2) * 10.0
    _assert_mesh_matches_analytical_volume(diff_worker, expected_diff_vol, rel_tol=0.01)
    assert diff_worker.geometry_backend in ("ocp_worker", "build123d_worker")
    assert diff_worker.step_base64 is not None and len(diff_worker.step_base64) > 100

    # Boolean union & intersection in worker + fallback
    box_1 = {"kind": "box", "size": [6.0, 6.0, 6.0], "center": [0.0, 0.0, 3.0]}
    box_2 = {"kind": "box", "size": [6.0, 6.0, 6.0], "center": [3.0, 0.0, 3.0]}
    inter_worker = boolean_massing("intersection", box_1, box_2, use_worker=True)
    _assert_mesh_matches_analytical_volume(inter_worker, 3.0 * 6.0 * 6.0, rel_tol=0.01)

    union_worker = boolean_massing("union", box_1, box_2, use_worker=True)
    _assert_mesh_matches_analytical_volume(union_worker, 9.0 * 6.0 * 6.0, rel_tol=0.01)

    diff_fb = boolean_massing("difference", box_a, cyl_b, use_worker=False)
    assert diff_fb.geometry_backend == "trimesh_fallback"
    assert diff_fb.is_watertight is True
    assert diff_fb.volume_m3 > 0.0


def test_dual_occt_isolation_keeps_ocp_out_of_parent_process(monkeypatch: pytest.MonkeyPatch):
    # 1. AST check: zero top-level OCP / build123d imports in arch_freeform_cad.py
    backend_dir = Path(__file__).resolve().parents[1]
    cad_path = backend_dir / "app" / "services" / "design" / "arch_freeform_cad.py"
    tree = ast.parse(cad_path.read_text(encoding="utf-8"))
    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                assert not alias.name.startswith(("OCP", "build123d"))
        elif isinstance(stmt, ast.ImportFrom):
            mod = stmt.module or ""
            assert not mod.startswith(("OCP", "build123d"))

    # 2. Clean subprocess isolation check (independent of earlier pytest imports in this process):
    #    import ifcopenshell + arch_freeform_cad, run loft_profiles(use_worker=True), and verify
    #    neither OCP nor build123d enters sys.modules in the parent process.
    probe = "\n".join(
        [
            "import sys",
            "import ifcopenshell",
            "from app.services.design.arch_freeform_cad import loft_profiles",
            "assert 'OCP' not in sys.modules and 'build123d' not in sys.modules",
            "res = loft_profiles([[[-4.0, -4.0], [4.0, -4.0], [4.0, 4.0], [-4.0, 4.0]], [[-4.0, -4.0], [4.0, -4.0], [4.0, 4.0], [-4.0, 4.0]]], heights_m=[0.0, 8.0], use_worker=True)",
            "assert res.geometry_backend in ('ocp_worker', 'build123d_worker'), res.geometry_backend",
            "assert 'OCP' not in sys.modules and 'build123d' not in sys.modules",
        ]
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess isolation failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"

    # 3. Simulate disabled CAD worker -> clean fallback to trimesh without importing OCP
    monkeypatch.setenv("STRUVO_DISABLE_CAD_WORKER", "1")
    res_fb = twisted_tower_shell(width_m=12.0, depth_m=12.0, height_m=24.0, total_twist_deg=45.0, storeys=6, use_worker=True)
    assert res_fb.geometry_backend == "trimesh_fallback"
    _assert_mesh_matches_analytical_volume(res_fb, 12.0 * 12.0 * 24.0, rel_tol=0.01)


# ---------------------------------------------------------------------------
# 3. Building Physics & Independent Verifier (`arch_physics_and_code.py`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("jurisdiction", ["IN", "US", "EU"])
def test_building_physics_matches_closed_form_equations_and_passes_independent_verifier(jurisdiction: str):
    custom_layers = [
        ThermalLayerSpec(name="Outer Stone Cladding", thickness_m=0.030, k_w_mk=1.80, material="granite"),
        ThermalLayerSpec(name="Mineral Wool Insulation", thickness_m=0.100, k_w_mk=0.038, material="mineral_wool"),
        ThermalLayerSpec(name="AAC Masonry Core", thickness_m=0.200, k_w_mk=0.160, material="aac_block"),
        ThermalLayerSpec(name="Interior Plaster", thickness_m=0.015, k_w_mk=0.510, material="gypsum_plaster"),
    ]
    wall_asm = WallAssemblySpec(
        assembly_id="WALL-TEST-INSULATED",
        layers=custom_layers,
        r_si_m2k_w=0.13,
        r_se_m2k_w=0.04,
    )
    spec = SpatialProgramSpec(
        jurisdiction=jurisdiction,  # type: ignore[arg-type]
        occupancy_group="business",
        plot_width_m=40.0,
        plot_depth_m=30.0,
        building_width_m=24.0,
        building_depth_m=16.0,
        setback_front_m=6.0,
        setback_rear_m=5.0,
        setback_left_m=4.0,
        setback_right_m=4.0,
        num_storeys=3,
        floor_to_floor_m=3.6,
        curtain_wall_facades=["S"],
        target_wwr=0.35,
        glazing_shgc=0.32,
        glazing_vlt=0.68,
        ada_ramp_slope_ratio=1.0 / 12.0,
        wall_assembly=wall_asm,
    )
    model = generate_arch_spatial_model(spec)
    report: ArchPhysicsReport = evaluate_arch_physics_and_code(model)

    assert report.passed is True, f"Physics checks failed ({jurisdiction}): {report.failed_check_ids}"
    assert report.failed_check_ids == []

    # 1. Closed-form U = 1 / (R_si + sum(d_i / k_i) + R_se)
    expected_r = wall_asm.r_si_m2k_w + wall_asm.r_se_m2k_w + sum(ly.thickness_m / ly.k_w_mk for ly in custom_layers)
    expected_u = 1.0 / expected_r
    assert report.thermal_summary["u_value_w_m2k"] == pytest.approx(expected_u, rel=0.005)
    assert report.solver_results["u_value_w_m2k"] == pytest.approx(expected_u, rel=1e-6)

    # 2. FAR & Ground Coverage %
    expected_plot = 40.0 * 30.0
    expected_fp = 24.0 * 16.0
    expected_gfa = expected_fp * 3
    expected_far = expected_gfa / expected_plot
    expected_cov = (expected_fp / expected_plot) * 100.0
    assert report.zoning_summary["far"] == pytest.approx(expected_far, rel=0.005)
    assert report.zoning_summary["ground_coverage_pct"] == pytest.approx(expected_cov, rel=0.005)

    # 3. Egress Travel Distance, Exit Width & ADA 1:12 Ramp
    eg = report.egress_summary
    expected_exit_w = (eg["occupant_load"] * eg["unit_width_mm_per_person"]) / 1000.0
    assert eg["required_exit_width_m"] == pytest.approx(expected_exit_w, rel=0.005)
    assert eg["max_travel_distance_m"] > 0.0
    assert eg["max_travel_distance_m"] <= eg["limit_travel_distance_m"]
    assert eg["ada_ramp_slope"] == pytest.approx(1.0 / 12.0, rel=1e-6)

    # 4. WWR, SHGC & Analytical BRE Daylight Factor DF = (T * A_w * theta * M) / (A * (1 - R^2))
    expected_wwr = report.solver_results["window_area_m2"] / report.solver_results["facade_wall_area_m2"]
    assert report.thermal_summary["overall_wwr"] == pytest.approx(expected_wwr, rel=0.005)
    assert report.thermal_summary["glazing_shgc"] == pytest.approx(0.32, rel=1e-6)

    dl = report.daylight_summary
    expected_df = (
        dl["raw_vlt"] * dl["window_area_m2"] * dl["sky_angle_deg"] * dl["maintenance_factor_m"]
    ) / (dl["interior_surface_area_m2"] * (1.0 - dl["mean_reflectance_r"] ** 2))
    assert dl["daylight_factor_pct"] == pytest.approx(expected_df, rel=0.005)

    # 5. Audit trail completeness
    assert len(report.audit_entries) >= 10
    assert all(isinstance(entry, CalculationAuditEntry) for entry in report.audit_entries)
    check_ids = {e.check_id for e in report.audit_entries}
    assert {
        "arch_far_fsi",
        "arch_ground_coverage_pct",
        "arch_egress_travel_distance",
        "arch_required_exit_width_m",
        "arch_ada_ramp_and_door_access",
        "arch_envelope_u_value",
        "arch_wwr",
        "arch_glazing_shgc",
        "arch_daylight_factor_pct",
    }.issubset(check_ids)

    # 6. Independent verifier cross-check passes cleanly
    verifier = ArchitectureIndependentVerifier()
    ver = verifier.verify(model.document, report.design_basis, report.solver_results)
    assert ver.passed is True, f"Independent verification failed: {ver.blockers}"
    assert ver.global_equilibrium_residual_kn < 1e-4
    assert ver.mass_reconciliation_rel_diff < 0.005
    assert all(d.passed for d in ver.deltas)


def test_physics_code_failure_and_independent_verifier_tamper_detection():
    # High-FAR / poor-U-value design must report failed checks deterministically
    poor_wall = WallAssemblySpec(
        layers=[ThermalLayerSpec(name="Uninsulated Solid Concrete", thickness_m=0.15, k_w_mk=1.60)],
    )
    model = generate_arch_spatial_model(
        SpatialProgramSpec(
            plot_width_m=24.0,
            plot_depth_m=18.0,
            building_width_m=22.0,
            building_depth_m=16.0,
            num_storeys=6,
            glazing_shgc=0.65,
            wall_assembly=poor_wall,
        )
    )
    report = evaluate_arch_physics_and_code(model, limits=ArchCodeLimits(max_far=2.0, max_ground_coverage_pct=55.0))
    assert report.passed is False
    assert {"arch_far_fsi", "arch_ground_coverage_pct", "arch_envelope_u_value", "arch_glazing_shgc"}.issubset(
        set(report.failed_check_ids)
    )

    # Tampering U-value by +5% in solver_results must be caught by ArchitectureIndependentVerifier
    tampered = deepcopy(report.solver_results)
    tampered["u_value_w_m2k"] *= 1.05
    ver = ArchitectureIndependentVerifier().verify(model.document, report.design_basis, tampered)
    assert ver.passed is False
    assert any(d.check_id == "arch_envelope_u_value" and not d.passed for d in ver.deltas)


# ---------------------------------------------------------------------------
# 4. 2D Sheets, SVG, AC1015 DXF & Schedules (`arch_sheet_generator.py`)
# ---------------------------------------------------------------------------


def test_arch_sheet_generator_emits_valid_svg_ac1015_dxf_2d_views_and_schedules():
    model = generate_arch_spatial_model(
        SpatialProgramSpec(
            num_storeys=3,
            building_width_m=24.0,
            building_depth_m=16.0,
            curtain_wall_facades=["S"],
            roof_type="standing_seam",
            roof_pitch_deg=12.0,
        )
    )
    drawing_set = generate_arch_drawing_set(model, include_dxf=True, all_storeys=True)

    assert drawing_set["studio_id"] == "architecture"
    views: list[dict[str, Any]] = drawing_set["views_2d"]
    schedules: list[dict[str, Any]] = drawing_set["schedules"]
    dxf_bytes: bytes = drawing_set["dxf_bytes"]

    # 1. Studio2DViewPayload coverage: 3 floor plans + 1 section + 4 cardinal elevations = 8 views
    assert len(views) == 8
    kinds = {v["kind"] for v in views}
    assert kinds == {"plan", "section", "elevation"}
    assert sum(1 for v in views if v["kind"] == "plan") == 3
    assert sum(1 for v in views if v["kind"] == "section") == 1
    assert sum(1 for v in views if v["kind"] == "elevation") == 4

    expected_view_keys = {
        "view_id",
        "studio_id",
        "kind",
        "title",
        "units",
        "bounds",
        "svg",
        "layers",
        "graph",
        "series",
        "scalar_grid",
    }
    for view in views:
        assert expected_view_keys.issubset(view.keys())
        assert view["studio_id"] == "architecture"
        assert view["units"] == "m"
        assert len(view["bounds"]) == 4
        assert view["bounds"][2] > view["bounds"][0]
        assert view["bounds"][3] > view["bounds"][1]
        assert len(view["layers"]) >= 4

        # Valid XML <svg> string
        svg_str = view["svg"]
        assert isinstance(svg_str, str) and "<svg" in svg_str and "</svg>" in svg_str
        root = ET.fromstring(svg_str)
        assert root.tag.endswith("svg")
        assert "viewBox" in root.attrib

    # Direct single-view builders match drawing set shapes
    assert build_floor_plan_view(model, 0)["kind"] == "plan"
    assert build_section_view(model)["kind"] == "section"
    assert build_elevation_view(model, "N")["kind"] == "elevation"

    # 2. Non-empty AC1015 DXF parseable by ezdxf
    assert isinstance(dxf_bytes, bytes) and len(dxf_bytes) > 500
    dxf_doc = ezdxf.read(io.StringIO(dxf_bytes.decode("ascii")))
    assert dxf_doc.dxfversion == "AC1015"
    assert dxf_doc.header["$INSUNITS"] == 6
    entities = list(dxf_doc.modelspace())
    assert len(entities) > 20
    layers_present = {ent.dxf.layer for ent in entities}
    assert {"A-WALL", "A-DOOR", "A-GLAZ", "A-AREA-IDEN", "A-DIMS"}.issubset(layers_present)

    # Standalone export helper produces identical readable AC1015 DXF
    standalone_dxf = export_arch_sheets_dxf(model)
    assert ezdxf.read(io.StringIO(standalone_dxf.decode("ascii"))).dxfversion == "AC1015"

    # 3. Room, Door, Window, and Wall Assembly Schedules
    assert len(schedules) == 4
    sched_by_id = {s["schedule_id"]: s for s in schedules}
    assert set(sched_by_id.keys()) == {
        "arch_room_schedule",
        "arch_door_schedule",
        "arch_window_schedule",
        "arch_wall_assembly_schedule",
    }
    for sched in schedules:
        assert sched["studio_id"] == "architecture"
        assert len(sched["columns"]) >= 5
        assert len(sched["rows"]) >= 1

    assert len(sched_by_id["arch_room_schedule"]["rows"]) == len(model.rooms)
    total_sched_room_area = sum(r["area_m2"] for r in sched_by_id["arch_room_schedule"]["rows"])
    assert total_sched_room_area == pytest.approx(model.metrics["gross_floor_area_m2"], abs=0.5)

    door_count = sum(1 for op in model.openings if op.kind == "door")
    window_count = sum(1 for op in model.openings if op.kind == "window")
    assert len(sched_by_id["arch_door_schedule"]["rows"]) == door_count
    assert len(sched_by_id["arch_window_schedule"]["rows"]) == window_count
    assert len(sched_by_id["arch_wall_assembly_schedule"]["rows"]) == len(model.walls)

    # Standalone schedule builder matches
    assert len(generate_arch_schedules(model)) == 4

    # Wave 3: Grouped door/window mark summary (e.g. D01×2) & room deduplication
    from app.services.design.arch_sheet_generator import generate_arch_door_summary_schedule
    from app.services.design.arch_sheet_publisher import (
        build_sheet_schedules,
        deduplicate_rooms,
        publish_sheet_batch_zip,
    )
    from app.services.cad_kernel.models import CadDocumentV1, CadSheetSpec, Opening2D, RoomZone2D

    assert "arch_door_summary_schedule" in drawing_set
    door_summary = generate_arch_door_summary_schedule(model)
    assert door_summary["schedule_id"] == "arch_door_summary_schedule"
    assert all("label" in r and "count" in r and "×" in r["label"] for r in door_summary["rows"])

    dup_doc = CadDocumentV1(
        sheets=[CadSheetSpec(sheet_id="A-101", title="Ground Plan", paper_size="A3", scale_label="1:100")],
        openings=[
            Opening2D(entity_id="d1", host_wall_id="w1", opening_kind="door", offset_m=1.0, width_m=1.0, height_m=2.1, tag="D01"),
            Opening2D(entity_id="d2", host_wall_id="w1", opening_kind="door", offset_m=3.0, width_m=1.0, height_m=2.1, tag="D01"),
            Opening2D(entity_id="d3", host_wall_id="w2", opening_kind="door", offset_m=1.0, width_m=0.9, height_m=2.1, tag="D02"),
        ],
        rooms=[
            RoomZone2D(entity_id="r1", room_id="r1", name="Office", polygon_xy=[(0, 0), (4, 0), (4, 4), (0, 4)], area_m2=16.0, perimeter_m=16.0),
            RoomZone2D(entity_id="r2", room_id="r2", name="Office", polygon_xy=[(0, 0), (4, 0), (4, 4), (0, 4)], area_m2=16.0, perimeter_m=16.0),
        ],
    )
    assert len(deduplicate_rooms(dup_doc.rooms)) == 1
    pub_scheds = build_sheet_schedules(dup_doc)
    labels = [r["label"] for r in pub_scheds["door_summary"]]
    assert "D01×2" in labels
    assert "D02×1" in labels
    assert len(pub_scheds["arch_room_schedule"]["rows"]) == 1
    _zip_b, manifest = publish_sheet_batch_zip(dup_doc, project_id=1, revision_id=1, journal_seq=1)
    assert "schedules" in manifest
    assert manifest["schedules"]["door_summary"] == pub_scheds["door_summary"]
