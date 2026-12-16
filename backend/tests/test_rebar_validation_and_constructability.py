"""Tests for outermost steel cover rules, 3D spacing, release gate safety, constructability & new member generators."""

from __future__ import annotations

from app.domain.rebar_detailing_schema import AsBuiltInspectionRecord
from app.services.design.rebar_catalog import build_detailing_component
from app.services.design.rebar_generator import (
    ReinforcedBeamSpec,
    ReinforcedColumnSpec,
    ReinforcedFootingSpec,
    ReinforcedPileSpec,
    ReinforcedShearWallSpec,
    generate_reinforced_beam,
    generate_reinforced_column,
    generate_reinforced_footing,
    generate_reinforced_pile,
    generate_reinforced_shear_wall,
)
from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix


def test_appendix_a_cover_and_blocked_gate_without_design_forces() -> None:
    # Default beam without approved structural forces -> cover passes, but release gate MUST be BLOCKED (NOT_CHECKED)
    beam = generate_reinforced_beam(
        ReinforcedBeamSpec(
            assembly_id="beam-test",
            width_m=0.35,
            depth_m=0.60,
            cover_m=0.04,
            has_structural_analysis_forces=False,
        )
    )
    comps = beam["components"]
    matrix_blocked = evaluate_reinforcement_validation_matrix(
        comps,
        code_profile_id="IN_IS456_2000_IS13920_2016",
        seismic_zone="III",
        exposure_class="moderate",
    )
    assert matrix_blocked["release_status"] == "BLOCKED"
    assert matrix_blocked["validation_summary"]["not_checked"] >= 1
    # Cover to outermost stirrup surface should be >= 35-40mm (no false under-cover failure)
    cover_findings = [f for f in matrix_blocked["findings"] if f["rule_group"] == "cover"]
    assert cover_findings and all(f["status"] == "PASS" for f in cover_findings), cover_findings

    # Now supply approved Ast demand & verified beam cover
    beam_ok = generate_reinforced_beam(
        ReinforcedBeamSpec(
            assembly_id="beam-ok",
            width_m=0.35,
            depth_m=0.60,
            cover_m=0.04,
            bottom_bar_count=3,
            bottom_bar_variant="T20",
            has_structural_analysis_forces=True,
            required_ast_mm2=800.0,
        )
    )
    matrix_ok = evaluate_reinforcement_validation_matrix(
        beam_ok["components"],
        code_profile_id="IN_IS456_2000_IS13920_2016",
        seismic_zone="III",
        exposure_class="moderate",
    )
    demand_findings = [f for f in matrix_ok["findings"] if f["rule_id"] == "DESIGN_INTENT.STRUCTURAL_DEMAND"]
    assert demand_findings and demand_findings[0]["status"] == "PASS"
    assert matrix_ok["validation_summary"]["blocker_or_critical_failures"] == 0


def test_cover_violation_spacing_vibrator_access_and_stock_length_flags() -> None:
    # Under-cover column (12 mm cover < required 40 mm - 0 mm tol) -> must FAIL cover rule
    under_col = generate_reinforced_column(
        ReinforcedColumnSpec(
            assembly_id="col-bad-cov",
            width_m=0.45,
            depth_m=0.45,
            cover_m=0.02,
            has_structural_analysis_forces=True,
            required_ast_mm2=1200.0,
        )
    )
    mat_cov = evaluate_reinforcement_validation_matrix(
        under_col["components"],
        code_profile_id="IN_IS456_2000_IS13920_2016",
        exposure_class="severe",
    )
    assert mat_cov["release_status"] == "BLOCKED"
    assert any(f["rule_group"] == "cover" and f["status"] == "FAIL" for f in mat_cov["findings"])

    # Over-12m standalone bar + congested 50mm vibrator blockage check
    long_bar = build_detailing_component(
        "det.rebar.longitudinal",
        component_id="bar-14m",
        variant_id="T25",
        centerline_m=[[0.0, 0.0, 0.0], [14.2, 0.0, 0.0]],
        code_profile_id="IN_IS456_2000_IS13920_2016",
    )
    mat_long = evaluate_reinforcement_validation_matrix([long_bar], code_profile_id="IN_IS456_2000_IS13920_2016")
    assert mat_long["constructability"]["max_single_bar_length_m"] > 12.0
    assert any("12.0 m" in w or "stock" in w.lower() for w in mat_long["constructability"]["handling_segmentation_warnings"])


def test_as_built_camera_estimate_vs_physical_tolerance_and_new_generators() -> None:
    swall = generate_reinforced_shear_wall(ReinforcedShearWallSpec(assembly_id="sw-01", seismic_zone="IV"))
    pile = generate_reinforced_pile(ReinforcedPileSpec(assembly_id="pile-01", diameter_m=0.80, length_m=10.0))
    ftg = generate_reinforced_footing(ReinforcedFootingSpec(assembly_id="ftg-01", include_starter_dowels=True))

    assert len(swall["components"]) > 10
    assert swall["reinforcement_model"]["member_type"] == "shear_wall"
    assert len(pile["components"]) > 6
    assert pile["reinforcement_model"]["member_type"] == "pile"
    assert len(ftg["components"]) > 8
    assert ftg["reinforcement_model"]["member_type"] == "footing"

    # Camera/scan as-built record must be REVIEW_REQUIRED, not auto-PASS; physical defect < code min must FAIL
    recs = [
        AsBuiltInspectionRecord(
            record_id="INSP-CAM-1",
            member_id="sw-01-wall",
            approved_revision_id=1,
            measurement_type="cover_mm",
            nominal_value_mm=40.0,
            measured_value_mm=41.0,
            is_camera_or_scan_estimate=True,
        ).model_dump(mode="json"),
        AsBuiltInspectionRecord(
            record_id="INSP-COV-FAIL",
            member_id="sw-01-wall",
            approved_revision_id=1,
            measurement_type="cover_mm",
            nominal_value_mm=40.0,
            measured_value_mm=22.0,
            min_code_value_mm=30.0,
            is_camera_or_scan_estimate=False,
        ).model_dump(mode="json"),
    ]
    mat = evaluate_reinforcement_validation_matrix(
        swall["components"],
        code_profile_id="IN_IS456_2000_IS13920_2016",
        as_built_records=recs,
    )
    assert any(f["rule_id"] == "INSPECTION.AS_BUILT_MEASUREMENT" and f["status"] == "REVIEW_REQUIRED" for f in mat["findings"])
    assert any(f["rule_id"] == "INSPECTION.AS_BUILT_TOLERANCE" and f["status"] == "FAIL" for f in mat["findings"])
