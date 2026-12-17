"""Black-box acceptance tests for Milestone M3a:
LOD 350-400 Steel Archetypes, Envelope, Integrated Pedestal/Footing/Rebar Mats,
6-Gate Pre-Save BIM QA, Math-to-BIM Gates 1-3, Piece-Mark BOM & Catalog Invariants.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.coverage_registry import load_coverage_registry
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.editable_model import geometry_spec_to_document
from app.services.design.steel_fabrication import (
    check_steel_connections_and_load_path,
    generate_steel_fabrication_schedule,
    has_structural_steel,
)
from app.services.design.steel_primitives import _c_channel_2d, _i_profile_2d


def _stub_project_and_scenario(archetype: str):
    proj = SimpleNamespace(
        id=301,
        project_type="building",
        origin_lng=73.8567,
        origin_lat=18.5204,
        center_lng=73.8567,
        center_lat=18.5204,
        offset_h_m=0.0,
    )
    scen = SimpleNamespace(id=301, input_parameters_json={"archetype": archetype})
    return proj, scen


def _to_qa_document(archetype: str, result: dict[str, Any]) -> dict[str, Any]:
    if "components" in result and isinstance(result["components"], list):
        return result
    spec = result.get("geometry_spec", result)
    proj, scen = _stub_project_and_scenario(archetype)
    doc = geometry_spec_to_document(proj, scen, spec)
    if "metadata" in result and isinstance(result["metadata"], dict):
        doc["metadata"] = {**doc.get("metadata", {}), **result["metadata"]}
    return doc


def _all_items(result: dict[str, Any]) -> list[dict[str, Any]]:
    if "components" in result and isinstance(result["components"], list):
        return result["components"]
    spec = result.get("geometry_spec", result)
    return spec.get("objects") or spec.get("components") or []


def _meta(item: dict[str, Any]) -> dict[str, Any]:
    return item.get("metadata") if isinstance(item.get("metadata"), dict) else {}


def _name_and_meta_text(item: dict[str, Any]) -> str:
    return (
        f"{item.get('name', '')} {item.get('layer', '')} {item.get('category', '')} "
        f"{json.dumps(_meta(item), default=str)}"
    ).lower()


# ---------------------------------------------------------------------------
# 1. All 3 LOD 350-400 Steel Archetypes
# ---------------------------------------------------------------------------


def test_peb_warehouse_archetype_with_envelope_and_eot_crane():
    import app.services.design.steel_archetypes as sa

    gen_fn = next(
        (
            getattr(sa, n)
            for n in (
                "build_peb_warehouse",
                "generate_peb_warehouse",
                "generate_steel_archetype",
            )
            if callable(getattr(sa, n, None))
        ),
        None,
    )
    assert gen_fn is not None, "steel_archetypes.py must expose PEB warehouse generator"

    kw = dict(
        width_m=24.0,
        depth_m=30.0,
        eave_height_m=8.5,
        bay_count=5,
        include_cladding=True,
        include_crane=True,
        crane_capacity_t=10.0,
    )
    res = gen_fn(archetype="peb_warehouse", **kw) if gen_fn.__name__ == "generate_steel_archetype" else gen_fn(**kw)
    items = _all_items(res)
    assert len(items) > 30
    assert has_structural_steel(items)

    texts = [_name_and_meta_text(it) for it in items]
    joined = "\n".join(texts)

    # Tapered portals, haunches & kink stiffeners
    assert any("taper" in t or "portal" in t for t in texts)
    assert any("haunch" in t for t in texts)
    assert any("kink" in t or "stiffener" in t for t in texts)

    # Lapped Z-purlins 150x50x25x2.0, wall C-girts, fly braces, X-bracing
    assert any("purlin" in t and ("150" in t or "z_purlin" in t or "z-purlin" in t) for t in texts)
    assert any("girt" in t for t in texts)
    assert any("fly_brace" in t or "fly brace" in t or "anti_sag" in t or "sag" in t for t in texts)
    assert any("brac" in t or "x_bracing" in t or "x-bracing" in t for t in texts)

    # Standing-seam roof/wall cladding + box gutters & downpipes
    assert any("cladding" in t or "standing_seam" in t or "standing-seam" in t for t in texts)
    assert any("gutter" in t for t in texts)
    assert any("downpipe" in t or "downspout" in t for t in texts)

    # EOT crane runway girder + cap channel + surge girder + corbel
    assert any("crane" in t and ("girder" in t or "runway" in t) for t in texts)
    assert any("cap_channel" in t or "ismc" in t or "surge" in t for t in texts)
    assert any("corbel" in t for t in texts)

    # Integrated foundation & rebar mats
    assert any("baseplate" in t or "base_plate" in t or it.get("layer") == "base_plates" for t, it in zip(texts, items))
    assert any("anchor" in t for t in texts)
    assert any("shear_lug" in t or "shear lug" in t for t in texts)
    assert any("grout" in t for t in texts)
    assert any("pedestal" in t for t in texts)
    assert any("footing" in t for t in texts)
    assert any("pcc" in t or "blinding" in t for t in texts)
    assert "12" in joined and "16" in joined and ("top_mat" in joined or "top mat" in joined or "rebar" in joined)

    # Zero-gap column-to-baseplate load path
    conn_audit = check_steel_connections_and_load_path(items)
    assert conn_audit["passed"] is True
    assert conn_audit["maxBaseplateGapMm"] <= 1.0

    # 6-Gate Pre-Save BIM QA + Math-to-BIM Gates
    qa_doc = _to_qa_document("peb_warehouse", res)
    qa_report = evaluate_pre_save_bim_qa(qa_doc, strict_catalog_identity=True, require_math_to_bim_gates=True)
    assert qa_report["passed"] is True, qa_report
    assert qa_report["release_status"] != "BLOCKED"
    assert qa_report["counts"]["bim_clashes"] == 0
    assert qa_report["counts"]["structural_connectivity"] == 0


def test_arched_glazed_hall_archetype_pins_gussets_and_k_joints():
    import app.services.design.steel_archetypes as sa

    gen_fn = next(
        (
            getattr(sa, n)
            for n in (
                "build_arched_glazed_hall",
                "generate_arched_glazed_hall",
                "generate_steel_archetype",
            )
            if callable(getattr(sa, n, None))
        ),
        None,
    )
    assert gen_fn is not None, "steel_archetypes.py must expose arched glazed hall generator"

    kw = dict(width_m=30.0, depth_m=36.0, crown_height_m=12.0, bay_count=6)
    res = gen_fn(archetype="arched_glazed_hall", **kw) if gen_fn.__name__ == "generate_steel_archetype" else gen_fn(**kw)
    items = _all_items(res)
    assert len(items) > 25
    assert has_structural_steel(items)

    texts = [_name_and_meta_text(it) for it in items]
    assert any("arch" in t for t in texts)
    assert any("pin" in t or "clevis" in t or "hinge" in t for t in texts)
    assert any("gusset" in t for t in texts)
    assert any("k_joint" in t or "k-joint" in t or "chs" in t or "lattice" in t or "truss" in t for t in texts)
    assert any("glaz" in t or "curtain" in t or "glass" in t for t in texts)

    qa_doc = _to_qa_document("arched_glazed_hall", res)
    qa_report = evaluate_pre_save_bim_qa(qa_doc, strict_catalog_identity=True, require_math_to_bim_gates=True)
    assert qa_report["passed"] is True, qa_report
    assert qa_report["release_status"] != "BLOCKED"
    assert qa_report["counts"]["bim_clashes"] == 0
    assert qa_report["counts"]["structural_connectivity"] == 0


def test_hybrid_braced_moment_frame_with_deck_smrf_scbf_and_stairs():
    import app.services.design.steel_archetypes as sa

    gen_fn = next(
        (
            getattr(sa, n)
            for n in (
                "build_hybrid_steel_frame",
                "generate_hybrid_steel_frame",
                "generate_steel_archetype",
            )
            if callable(getattr(sa, n, None))
        ),
        None,
    )
    assert gen_fn is not None, "steel_archetypes.py must expose hybrid braced/moment frame generator"

    kw = dict(width_m=24.0, depth_m=18.0, floors=3, floor_height_m=4.0, include_stairs=True)
    res = gen_fn(archetype="hybrid_steel_frame", **kw) if gen_fn.__name__ == "generate_steel_archetype" else gen_fn(**kw)
    items = _all_items(res)
    assert len(items) > 30
    assert has_structural_steel(items)

    texts = [_name_and_meta_text(it) for it in items]
    assert any("composite" in t or "deck" in t for t in texts)
    assert any("stud" in t for t in texts)
    assert any("end_plate" in t or "end-plate" in t or "rbs" in t or "dogbone" in t for t in texts)
    assert any("continuity" in t or "doubler" in t for t in texts)
    assert any("brac" in t or "chevron" in t or "scbf" in t for t in texts)
    assert any("stair" in t for t in texts)
    assert any("handrail" in t or "railing" in t for t in texts)
    assert any("toe_board" in t or "toe-board" in t or "toeboard" in t for t in texts)

    # Verify stair ergonomics 2R + G in [600, 640] mm if metadata present on stair component
    for it in items:
        m = _meta(it)
        if "riser_mm" in m and "tread_mm" in m:
            erg = 2.0 * float(m["riser_mm"]) + float(m["tread_mm"])
            assert 600.0 <= erg <= 640.0

    qa_doc = _to_qa_document("hybrid_steel_frame", res)
    qa_report = evaluate_pre_save_bim_qa(qa_doc, strict_catalog_identity=True, require_math_to_bim_gates=True)
    assert qa_report["passed"] is True, qa_report
    assert qa_report["release_status"] != "BLOCKED"
    assert qa_report["counts"]["bim_clashes"] == 0
    assert qa_report["counts"]["structural_connectivity"] == 0


# ---------------------------------------------------------------------------
# 2. Integrated Foundation, Pedestal Cage & Top/Bottom Rebar Mats
# ---------------------------------------------------------------------------


def test_steel_column_pedestal_and_stepped_footing_rebar_mats():
    from app.services.design import parametric_primitives as pp

    builder = getattr(pp, "build_steel_column_pedestal_and_stepped_footing", None)
    if builder is None:
        import app.services.design.steel_archetypes as sa
        builder = getattr(sa, "build_steel_column_pedestal_and_stepped_footing", None)
    assert callable(builder), "build_steel_column_pedestal_and_stepped_footing must exist"

    parts = builder(
        name_prefix="col_A1",
        xy=(0.0, 0.0),
        base_z_m=0.0,
    )
    assert isinstance(parts, list) and len(parts) >= 8
    joined = "\n".join(_name_and_meta_text(p) for p in parts)
    assert "baseplate" in joined or "base_plate" in joined
    assert "grout" in joined
    assert "shear_lug" in joined or "shear lug" in joined
    assert "pedestal" in joined
    assert "footing" in joined
    assert "pcc" in joined or "blinding" in joined
    assert "12" in joined and "150" in joined  # 12Ø @ 150 top mat
    assert "16" in joined and "150" in joined  # 16Ø @ 150 bottom mat


# ---------------------------------------------------------------------------
# 3. Math-to-BIM Validation Gates 1-3 & Piece-Mark BOM Reconciliation
# ---------------------------------------------------------------------------


def test_math_to_bim_gates_1_to_3_pass_and_block_violations():
    import app.services.design.steel_math_to_bim_gates as gates

    eval_gates = next(
        (
            getattr(gates, n)
            for n in ("evaluate_math_to_bim_gates", "run_math_to_bim_gates", "validate_steel_math_to_bim")
            if callable(getattr(gates, n, None))
        ),
        None,
    )
    assert eval_gates is not None, "steel_math_to_bim_gates.py must expose gate evaluator"

    # Valid traceable assembly passes Gates 1-3
    vol_mm3 = 6000.0 * 6671.0
    mass_kg = vol_mm3 * 7.85e-6
    valid_doc = {
        "metadata": {"steel_governance": True},
        "components": [
            {
                "id": "rafter-R1",
                "name": "Rafter R-1",
                "layer": "beams",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "rafter-R1", "catalog_id": "str_steel_i_section"},
                "geometry": {"kind": "box", "size": [6.0, 0.14, 0.35]},
                "transform": {"position": [3.0, 0.0, 6.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "metadata": {
                    "steel_profile": "I_SECTION",
                    "piece_mark": "R-1",
                    "net_volume_mm3": vol_mm3,
                    "mass_kg": mass_kg,
                    "cg_xyz_m": [3.0, 0.0, 6.0],
                    "math_to_bim": {
                        "governing_limit_state": "Flexure IS 800 Cl. 8.2.1.2",
                        "demand": [0.0, 114.0, 171.0, 0.0],
                        "resistance": [1516.0, 372.0, 202.18, 10.0],
                        "UR_max": 0.846,
                    },
                    "connection_clearance": {
                        "bolt_diameter_mm": 24.0,
                        "hole_diameter_mm": 26.0,
                        "pitch_mm": 70.0,
                        "edge_distance_mm": 45.0,
                        "wrench_clearance_mm": 125.0,
                        "grip_length_mm": 42.0,
                        "shank_grip_ok": True,
                        "erection_shim_mm": 6.0,
                    },
                },
            }
        ],
    }

    ok_res = eval_gates(valid_doc, require_completeness=True)
    assert ok_res["passed"] is True

    # Gate 1 violation: UR_max > 1.0 MUST fail & block save
    over_ur_doc = json.loads(json.dumps(valid_doc))
    over_ur_doc["components"][0]["metadata"]["math_to_bim"]["UR_max"] = 1.28
    ur_fail = eval_gates(over_ur_doc, require_completeness=True)
    assert ur_fail["passed"] is False

    # Gate 2 violation: bolt pitch < 2.5d, edge < 1.5d0, erection shim < 5 mm
    bad_g2_doc = json.loads(json.dumps(valid_doc))
    bad_g2_doc["components"][0]["metadata"]["connection_clearance"].update(
        {"pitch_mm": 40.0, "edge_distance_mm": 20.0, "erection_shim_mm": 2.0}
    )
    g2_fail = eval_gates(bad_g2_doc, require_completeness=True)
    assert g2_fail["passed"] is False

    # Gate 3 violation: mass mismatch vs 7.85e-6 * V_net
    bad_g3_doc = json.loads(json.dumps(valid_doc))
    bad_g3_doc["components"][0]["metadata"]["mass_kg"] = mass_kg * 1.35
    g3_fail = eval_gates(bad_g3_doc, require_completeness=True)
    assert g3_fail["passed"] is False

    # Gate 1 missing traceability with require_completeness=True MUST fail
    missing_g1_doc = json.loads(json.dumps(valid_doc))
    del missing_g1_doc["components"][0]["metadata"]["math_to_bim"]
    g1_missing = eval_gates(missing_g1_doc, require_completeness=True)
    assert g1_missing["passed"] is False


def test_steel_fabrication_piece_mark_bom_and_legacy_keys():
    import app.services.design.steel_archetypes as sa

    gen_fn = next(
        (
            getattr(sa, n)
            for n in ("build_peb_warehouse", "generate_peb_warehouse", "generate_steel_archetype")
            if callable(getattr(sa, n, None))
        ),
        None,
    )
    assert gen_fn is not None
    kw = dict(width_m=20.0, depth_m=24.0, eave_height_m=7.5, bay_count=4)
    res = gen_fn(archetype="peb_warehouse", **kw) if gen_fn.__name__ == "generate_steel_archetype" else gen_fn(**kw)
    items = _all_items(res)

    fab = generate_steel_fabrication_schedule(items)
    # Legacy keys preserved
    for key in ("totalSteelMassKg", "totalSteelMassT", "fasteners", "itemizedFasteners", "sections"):
        assert key in fab
    assert fab["totalSteelMassKg"] > 0.0
    # Piece-mark BOM reconciliation added
    bom = fab.get("pieceMarkBom") or fab.get("piece_mark_bom") or fab.get("pieceMarks")
    assert isinstance(bom, (list, dict)) and len(bom) > 0


# ---------------------------------------------------------------------------
# 4. Invariants: 775 Registry, 9 Catalogs, 12-pt / 8-pt Defaults
# ---------------------------------------------------------------------------


def test_catalog_and_footprint_invariants_preserved():
    # 775 entries, 0 missing_component
    reg = load_coverage_registry()
    assert reg["summary"]["total_registry_entries"] == 775
    assert sum(1 for e in reg["entries"] if e.get("status") == "missing_component") == 0

    # len(catalogs()) == 9 excluding master_structure_catalog.json
    core_dir = Path(__file__).resolve().parents[1] / "app" / "core"
    catalog_files = [p.name for p in core_dir.glob("*catalog.json") if p.name != "master_structure_catalog.json"]
    assert len(catalog_files) == 9, f"Expected 9 catalog JSONs, found {catalog_files}"

    # Default 12-pt I-profile and 8-pt C-channel footprint_xy lengths intact
    assert len(_i_profile_2d(0.35, 0.14, 0.0081, 0.0142)) == 12
    assert len(_c_channel_2d(0.15, 0.05, 0.002)) == 8
