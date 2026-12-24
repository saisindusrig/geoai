"""W4-M4 Tests: 4D Construction-Stage Feasibility (PREMATURE_SHORE_REMOVAL vs OBSTRUCTED_ACCESS)."""

from __future__ import annotations

from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.construction_stage_checker import check_construction_stage_feasibility
from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix
from app.services.design.structural_frames import (
    LongSpanSpec,
    PebShedSpec,
    RccFrameSpec,
    generate_rcc_building_frame,
    generate_steel_peb_shed,
    generate_timber_long_span_roof,
)


def _base_column(cid: str = "col-1", install_day: float = 1.0) -> dict:
    return {
        "id": cid,
        "name": f"RCC Column {cid}",
        "category": "columns",
        "layer": "columns",
        "catalog_id": "str_rcc_column",
        "visible": True,
        "geometry": {"kind": "box", "size": [0.45, 0.45, 3.6]},
        "transform": {"position": [0.0, 0.0, 1.8], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30", "family": "concrete", "color": "#94a3b8"},
        "universal": {
            "identity": {"component_id": cid, "catalog_id": "str_rcc_column", "family": "rcc_column", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "rcc_column", "width_mm": 450.0, "height_mm": 450.0, "length_mm": 3600.0},
            "material": {"family": "concrete", "grade": "M30", "density_kg_m3": 2500.0},
            "construction": {"install_day": install_day, "duration_days": 3.0},
        },
    }


def _elevated_slab(sid: str = "slab-L1", install_day: float = 5.0, cure_days: float = 14.0) -> dict:
    return {
        "id": sid,
        "name": "Elevated RCC Slab L1",
        "category": "slabs",
        "layer": "slabs",
        "catalog_id": "str_rcc_slab",
        "visible": True,
        "geometry": {"kind": "box", "size": [6.0, 6.0, 0.2]},
        "transform": {"position": [3.0, 3.0, 3.6], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30", "family": "concrete", "color": "#cbd5e1"},
        "universal": {
            "identity": {"component_id": sid, "catalog_id": "str_rcc_slab", "family": "rcc_slab", "variant": "RCC-SLAB-150"},
            "geometry": {"profile": "rcc_slab", "width_mm": 6000.0, "height_mm": 6000.0, "thickness_mm": 200.0},
            "material": {"family": "concrete", "grade": "M30", "density_kg_m3": 2500.0},
            "construction": {"install_day": install_day, "duration_days": 2.0, "cure_days": cure_days},
        },
    }


def _temp_shoring(tid: str = "shore-L1", install_day: float = 4.0, removal_day: float = 10.0, supports: list[str] | None = None) -> dict:
    return {
        "id": tid,
        "name": "Temporary Slab Shoring L1",
        "category": "shoring",
        "layer": "temporary_works",
        "catalog_id": "str_rcc_column",
        "visible": True,
        "geometry": {"kind": "box", "size": [0.25, 0.25, 3.4]},
        "transform": {"position": [3.0, 3.0, 1.7], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Steel Prop", "family": "steel", "color": "#f59e0b"},
        "universal": {
            "identity": {"component_id": tid, "catalog_id": "str_rcc_column", "family": "rcc_column", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "rcc_column", "width_mm": 250.0, "height_mm": 250.0, "length_mm": 3400.0},
            "material": {"family": "steel", "grade": "E250", "density_kg_m3": 7850.0},
            "construction": {
                "is_temporary": True,
                "temporary_role": "shoring",
                "install_day": install_day,
                "duration_days": removal_day - install_day,
                "removal_day": removal_day,
                "supports_component_ids": supports or ["slab-L1"],
            },
        },
    }


def test_premature_shore_removal_distinct_failure():
    # Slab poured on day 5 with 14-day cure -> ready day 19; shore removed on day 10 -> PREMATURE_SHORE_REMOVAL
    doc = {
        "schema_version": 1,
        "project_id": 1,
        "project_type": "building",
        "components": [
            _base_column("col-1", install_day=1.0),
            _elevated_slab("slab-L1", install_day=5.0, cure_days=14.0),
            _temp_shoring("shore-L1", install_day=4.0, removal_day=10.0, supports=["slab-L1"]),
        ],
    }
    res = check_construction_stage_feasibility(doc)
    assert res["passed"] is False
    codes = {v["code"] for v in res["violations"]}
    assert "PREMATURE_SHORE_REMOVAL" in codes
    assert "OBSTRUCTED_ACCESS" not in codes

    qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=False, check_connectivity=False, check_clashes=False, check_rebar=False, check_4d=True)
    assert qa["passed"] is False
    assert any(v["code"] == "PREMATURE_SHORE_REMOVAL" for v in qa["violations"])

    # Fixing shore removal to day 20 (>= 5 + 14) passes cleanly
    doc_ok = {
        "schema_version": 1,
        "project_id": 1,
        "project_type": "building",
        "components": [
            _base_column("col-1", install_day=1.0),
            _elevated_slab("slab-L1", install_day=5.0, cure_days=14.0),
            _temp_shoring("shore-L1", install_day=4.0, removal_day=20.0, supports=["slab-L1"]),
        ],
    }
    assert check_construction_stage_feasibility(doc_ok)["passed"] is True


def test_obstructed_access_distinct_failure():
    # Roof slab installed on day 6 BEFORE heavy chiller (day 12) beneath it -> OBSTRUCTED_ACCESS
    roof_slab = _elevated_slab("roof-slab", install_day=6.0, cure_days=14.0)
    roof_slab["transform"]["position"] = [3.0, 3.0, 4.5]
    chiller = {
        "id": "chiller-L1",
        "name": "Heavy Centrifugal Chiller",
        "category": "hvac",
        "layer": "hvac_equipment",
        "catalog_id": "mep_hvac_plant",
        "visible": True,
        "geometry": {"kind": "box", "size": [2.2, 4.0, 2.0]},
        "transform": {"position": [3.0, 3.0, 1.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Steel", "family": "steel", "color": "#0284c7"},
        "universal": {
            "identity": {"component_id": "chiller-L1", "catalog_id": "mep_hvac_plant", "family": "mep_hvac", "variant": "CHILLER-500TR"},
            "geometry": {"profile": "mep_equipment", "width_mm": 2200.0, "thickness_mm": 4000.0, "height_mm": 2000.0},
            "material": {"family": "steel", "grade": "SMACNA", "density_kg_m3": 2800.0},
            "quantities": {"mass_kg": 4200.0},
            "construction": {"install_day": 12.0, "duration_days": 2.0, "requires_crane_access": True},
        },
    }
    doc = {
        "schema_version": 1,
        "project_id": 1,
        "project_type": "building",
        "components": [_base_column("col-1", install_day=1.0), roof_slab, chiller],
    }
    res = check_construction_stage_feasibility(doc)
    assert res["passed"] is False
    codes = {v["code"] for v in res["violations"]}
    assert "OBSTRUCTED_ACCESS" in codes
    assert "PREMATURE_SHORE_REMOVAL" not in codes

    qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=False, check_connectivity=False, check_clashes=False, check_rebar=False, check_4d=True)
    assert qa["passed"] is False
    assert any(v["code"] == "OBSTRUCTED_ACCESS" for v in qa["violations"])

    # Installing chiller on day 4 BEFORE roof slab (day 6) resolves obstruction
    chiller_ok = dict(chiller)
    chiller_ok["universal"] = {
        **chiller["universal"],
        "construction": {"install_day": 4.0, "duration_days": 1.0, "requires_crane_access": True},
    }
    doc_ok = {
        "schema_version": 1,
        "project_id": 1,
        "project_type": "building",
        "components": [_base_column("col-1", install_day=1.0), roof_slab, chiller_ok],
    }
    assert check_construction_stage_feasibility(doc_ok)["passed"] is True


def test_rebar_validation_stage_curing_and_structural_frames_4d_sequences():
    # Rebar engine detects PREMATURE_SHORE_REMOVAL on shored concrete slabs
    items = [
        _elevated_slab("slab-L1", install_day=5.0, cure_days=14.0),
        _temp_shoring("shore-L1", install_day=4.0, removal_day=8.0, supports=["slab-L1"]),
    ]
    reb_rep = evaluate_reinforcement_validation_matrix(items)
    assert reb_rep["release_status"] == "BLOCKED"
    assert any(f["rule_id"] == "CONSTRUCTABILITY.PREMATURE_SHORE_REMOVAL" and f["status"] == "FAIL" for f in reb_rep["findings"])

    # Structural frames emit valid 4D erection sequences passing Gate 5
    for res in (
        generate_rcc_building_frame(RccFrameSpec(assembly_id="rcc-4d")),
        generate_steel_peb_shed(PebShedSpec(assembly_id="peb-4d")),
        generate_timber_long_span_roof(LongSpanSpec(assembly_id="tim-4d")),
    ):
        assert "erection_sequence" in res
        assert len(res["erection_sequence"]["stages"]) == 4
        doc = {"schema_version": 1, "project_id": 1, "project_type": "building", "components": res["components"]}
        qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=False, check_4d=True)
        assert qa["counts"]["4d_sequencing"] == 0, qa["violations"]


def test_steel_math_to_bim_gates_surfaces_premature_shore_and_obstructed_access():
    from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates

    shore_fail_doc = {
        "schema_version": 1,
        "components": [
            _base_column("col-1", install_day=1.0),
            _elevated_slab("slab-L1", install_day=5.0, cure_days=14.0),
            _temp_shoring("shore-L1", install_day=4.0, removal_day=10.0, supports=["slab-L1"]),
        ],
    }
    g_shore = evaluate_math_to_bim_gates(shore_fail_doc)
    assert g_shore["passed"] is False
    assert any(v["code"] == "PREMATURE_SHORE_REMOVAL" for v in g_shore["violations"])

    roof_slab = _elevated_slab("roof-slab", install_day=6.0, cure_days=14.0)
    roof_slab["transform"]["position"] = [3.0, 3.0, 4.5]
    chiller = {
        "id": "chiller-L1",
        "name": "Heavy Centrifugal Chiller",
        "category": "hvac",
        "layer": "hvac_equipment",
        "catalog_id": "mep_hvac_plant",
        "visible": True,
        "geometry": {"kind": "box", "size": [2.2, 4.0, 2.0]},
        "transform": {"position": [3.0, 3.0, 1.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            "identity": {"component_id": "chiller-L1", "catalog_id": "mep_hvac_plant", "family": "mep_hvac", "variant": "CHILLER-500TR"},
            "geometry": {"profile": "mep_equipment", "width_mm": 2200.0, "thickness_mm": 4000.0, "height_mm": 2000.0},
            "construction": {"install_day": 12.0, "duration_days": 2.0, "requires_crane_access": True},
        },
    }
    obstruct_doc = {"schema_version": 1, "components": [_base_column("col-1", install_day=1.0), roof_slab, chiller]}
    g_obs = evaluate_math_to_bim_gates(obstruct_doc)
    assert g_obs["passed"] is False
    assert any(v["code"] == "OBSTRUCTED_ACCESS" for v in g_obs["violations"])
