"""Unit tests for Pillar 3 High-Detail 5-Layer 3D BIM upgrades."""

from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec


def test_box_girder_bridge_generates_5_tiers_draped_pt_and_helical_pile_cages():
    spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_box_girder",
        foundation_type="pile_group",
        dimensions={
            "length_m": 120.0,
            "width_m": 14.0,
            "span_count": 3,
            "span_length_m": 40.0,
            "clearance_m": 7.5,
            "foundation_depth_m": 12.0,
            "piles_per_cap": 6,
            "pile_diameter_m": 1.2,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_lighting": True},
    )
    out = compile_universal_design(spec)
    objs = out["geometry_spec"]["objects"]
    tiers = set(out["derived"]["layer_breakdown"]["tiers_present"])
    assert len(tiers) == 5

    # Every single pile gets a helical pile cage with 75mm cover + starter dowels
    piles = [o for o in objs if o.get("layer") == "piles"]
    helical = [o for o in objs if (o.get("metadata") or {}).get("helical_pile_cage")]
    assert len(helical) == len(piles) and len(helical) >= 12
    assert all(len(o["metadata"]["batched_segments"]) >= 40 for o in helical)

    # Every pier column shaft gets a true circular pier cage; deck, cantilevers, abutments & pier caps get rebar
    pier_cols = [o for o in objs if o.get("layer") == "piers" and o.get("name", "").endswith("_col")]
    circ_cages = [o for o in objs if (o.get("metadata") or {}).get("circular_pier_cage")]
    assert len(circ_cages) == len(pier_cols) and len(circ_cages) >= 2
    assert any(o["name"].startswith("deck_rebar_") for o in objs)
    assert any(o["name"].startswith("pier_cap_rebar_") for o in objs)
    assert any(o["name"].startswith("abutment_rebar_") for o in objs)
    assert any(o["name"].startswith("box_soffit_rebar_") for o in objs)
    assert any(o["name"].startswith("box_web_1_rebar_") for o in objs)

    # Twin-tier parabolic draped PT ducts (Z varies along span)
    pt_ducts = [o for o in objs if o.get("layer") == "pt_ducts"]
    assert len(pt_ducts) >= 8
    z_vals = {round(o["start"][2], 2) for o in pt_ducts} | {round(o["end"][2], 2) for o in pt_ducts}
    assert len(z_vals) >= 3

    # Internal hollow-box mid-span diaphragms
    mid_diaphs = [o for o in objs if o.get("name", "").startswith("box_mid_diaphragm_")]
    assert len(mid_diaphs) >= 2


def test_cable_stayed_bridge_generates_h_frame_struts_anchor_boxes_and_fan_cables():
    spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_cable_stayed",
        foundation_type="pile_group",
        dimensions={
            "length_m": 180.0,
            "width_m": 16.0,
            "span_count": 3,
            "span_length_m": 60.0,
            "clearance_m": 9.0,
            "foundation_depth_m": 15.0,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True},
    )
    out = compile_universal_design(spec)
    objs = out["geometry_spec"]["objects"]
    names = [o["name"] for o in objs]

    assert any(n.startswith("pylon_crossbeam_top_") for n in names)
    assert any(n.startswith("pylon_crossbeam_mid_") for n in names)
    assert any(n.startswith("pylon_anchor_box_") for n in names)
    assert any(n.startswith("stay_deck_anc_") for n in names)
    cables = [o for o in objs if o.get("layer") == "cables"]
    # 2 pylons * 2 legs * 6 cables * 2 directions = 48 fan cables
    assert len(cables) == 48


def test_rcc_building_generates_drop_panels_spandrels_parapets_and_8bar_rebar():
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_rcc_frame",
        foundation_type="raft",
        dimensions={
            "width_m": 24.0,
            "depth_m": 18.0,
            "floors": 5,
            "floor_height_m": 3.5,
            "bay_spacing_x_m": 6.0,
            "bay_spacing_y_m": 6.0,
            "foundation_depth_m": 3.5,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_shear_core": True},
    )
    out = compile_universal_design(spec)
    objs = out["geometry_spec"]["objects"]
    names = [o["name"] for o in objs]

    assert any(n.startswith("drop_panel_") for n in names)
    assert any(n.startswith("spandrel_south_f") for n in names)
    assert any(n.startswith("roof_parapet_") for n in names)
    assert "roof_penthouse" in names

    # Every RCC column, beam, floor slab, and shear core wall gets internal rebar
    cols = [o for o in objs if o.get("layer") == "columns"]
    col_rebars = [o for o in objs if o.get("name", "").startswith("col_rebar_")]
    assert len(col_rebars) == len(cols) and len(col_rebars) >= 40
    assert all((o.get("metadata") or {}).get("rebar_bar_count") == 8 for o in col_rebars)
    assert all((o.get("metadata") or {}).get("stirrup_rings", 0) >= 5 for o in col_rebars)
    assert any(o["name"].startswith("beam_x_rebar_") for o in objs)
    assert any(o["name"].startswith("beam_y_rebar_") for o in objs)
    assert any(o["name"].startswith("slab_rebar_f") for o in objs)
    assert len([o for o in objs if o["name"].startswith("shear_core_rebar_")]) == 3
    # Ground-floor RCC columns have 90-deg L-bent anchorage legs into raft + 135-deg seismic hooks
    gf_cols = [o for o in col_rebars if o["name"].startswith("col_rebar_f1_")]
    assert gf_cols and all((o["metadata"].get("l_hooks_90") or 0) == 8 for o in gf_cols)
    assert all((o["metadata"].get("seismic_hooks_135") or 0) >= 5 for o in col_rebars)


def test_precision_internal_detailing_hooks_pt_anchorages_manholes_bbs_and_clash():
    from app.services.design.bbs_and_clash import check_internal_rebar_clearances, generate_bar_bending_schedule

    spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_box_girder",
        foundation_type="pile_group",
        dimensions={
            "length_m": 120.0,
            "width_m": 12.0,
            "span_count": 3,
            "span_length_m": 40.0,
            "clearance_m": 6.0,
            "foundation_depth_m": 12.0,
            "piles_per_cap": 6,
            "pile_diameter_m": 1.2,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_lighting": True},
    )
    out = compile_universal_design(spec)
    objs = out["geometry_spec"]["objects"]

    # 1. PT anchorage blocks, bearing plates, trumpet cones & bursting spirals at both ends of both webs (4 total)
    bursting = [o for o in objs if (o.get("metadata") or {}).get("pt_bursting_spiral")]
    bearing_plates = [o for o in objs if (o.get("metadata") or {}).get("pt_bearing_plate")]
    trumpets = [o for o in objs if (o.get("metadata") or {}).get("pt_trumpet")]
    assert len(bursting) == 4
    assert len(bearing_plates) == 4
    assert len(trumpets) == 4

    # 2. Pier-line diaphragms with inspection manhole framing & manhole perimeter trimmer rebar
    manhole_rebars = [o for o in objs if (o.get("metadata") or {}).get("diaphragm_manhole_rebar")]
    manhole_cheeks = [o for o in objs if (o.get("metadata") or {}).get("has_inspection_manhole")]
    assert len(manhole_rebars) >= 2
    assert len(manhole_cheeks) >= 4

    # 3. Clearance & clash checker passes with zero cover violations & zero PT-vs-rebar clashes
    clearance = check_internal_rebar_clearances(objs)
    assert clearance["passed"] is True, f"Clearance failed: {clearance}"
    assert clearance["cover_violations"] == []
    assert clearance["pt_rebar_clashes"] == 0
    assert clearance["seismic_hooks_135"] > 50
    assert clearance["l_hooks_90"] > 100
    assert clearance["pt_bursting_zones"] == 4
    assert clearance["diaphragm_manholes"] >= 2

    # 4. Auto Bar Bending Schedule (BBS) generates structured rows and realistic steel tonnage
    bbs = generate_bar_bending_schedule(objs)
    assert bbs["row_count"] >= 7
    assert bbs["total_weight_tonnes"] > 10.0
    assert bbs["total_bar_segments"] > 2000
    bar_marks = {r["bar_mark"] for r in bbs["rows"]}
    assert "B-PT-01" in bar_marks
    assert "B-DIA-01" in bar_marks
    assert "B-PIL-01" in bar_marks
    assert "B-PIR-01" in bar_marks


def test_real_life_outer_civil_details_bridges_and_buildings():
    from app.services.design.bbs_and_clash import check_internal_rebar_clearances

    # 1. Bridge outer civil & load-transfer details
    br_spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_box_girder",
        foundation_type="pile_group",
        dimensions={
            "length_m": 120.0,
            "width_m": 12.0,
            "span_count": 3,
            "span_length_m": 40.0,
            "clearance_m": 6.0,
            "foundation_depth_m": 12.0,
            "piles_per_cap": 6,
            "pile_diameter_m": 1.2,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_lighting": True},
    )
    br_objs = compile_universal_design(br_spec)["geometry_spec"]["objects"]
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("bearing_pedestal")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("seismic_shear_key")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("jacking_pocket")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("modular_expansion_joint")]) == 6
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("approach_transition_slab")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("granular_filter_backfill")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("approach_embankment")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("sloped_trapezoid")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("abutment_dirt_wall")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("approach_slab_corbel")]) == 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("sloped_wingwall")]) == 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("nj_f_shape_barrier")]) >= 10
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("tapered_cantilever")]) >= 10
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("trapezoidal_box_web")]) >= 10
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("sculpted_hammerhead_cap")]) >= 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("chamfered_octagonal_pier")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("pier_cutwater_plinth")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("pier_flared_capital")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("guardrail_post")]) >= 16
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("bearing_masonry_plate")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("bearing_sole_plate")]) >= 4
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("led_luminaire")]) >= 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("abutment_weep_hole")]) == 6
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("scour_protection_apron")]) >= 2
    assert len([o for o in br_objs if (o.get("metadata") or {}).get("deck_scupper")]) >= 10
    assert any(o["name"].endswith("_approach_slab_rebar") for o in br_objs)

    # Confirm zero cover or PT-rebar clashes after adding outer + pedestal + approach slab rebar
    clearance = check_internal_rebar_clearances(br_objs)
    assert clearance["passed"] is True, f"Clearance failed: {clearance}"

    # Verify exact physical load-path contact: bearing top sole plate meets box girder soffit with ZERO air gap (< 0.05m)
    sole_plates = [o for o in br_objs if (o.get("metadata") or {}).get("bearing_sole_plate")]
    soffits = [o for o in br_objs if o.get("name", "").startswith("box_soffit")]
    assert sole_plates and soffits
    import math

    for sp in sole_plates:
        spx, spy, spz = sp["center"]
        is_wedge = bool((sp.get("metadata") or {}).get("tapered_wedge_sole_plate"))
        sp_top = spz + (sp["size"][1] if is_wedge else sp["size"][2]) * 0.5
        nearest_soffit = min(soffits, key=lambda s: abs(s["center"][0] - spx))
        dx = spx - nearest_soffit["center"][0]
        pitch_rad = math.radians((nearest_soffit.get("rotation_deg") or [0.0, 0.0, 0.0])[1])
        soffit_bot = nearest_soffit["center"][2] - dx * math.sin(pitch_rad) - nearest_soffit["size"][2] * 0.5 * math.cos(pitch_rad)
        assert abs(soffit_bot - sp_top) <= 0.05, f"Air gap between bearing sole plate ({sp_top:.3f}) and box soffit ({soffit_bot:.3f}) at x={spx}"

    # Verify ZERO rebar protrusion below hammerhead pier cap wing tips
    pier_cap_rebars = [o for o in br_objs if o.get("name", "").startswith("pier_cap_rebar_")]
    pier_caps = [o for o in br_objs if o.get("name", "").startswith("pier_cap_") and o.get("layer") == "pier_caps"]
    for pcr in pier_cap_rebars:
        segs = pcr["metadata"]["batched_segments"]
        min_bar_z = min(min(s["start"][2], s["end"][2]) for s in segs)
        nearest_cap = min(pier_caps, key=lambda c: abs(c["center"][0] - pcr["center"][0]))
        cap_tip_bot = nearest_cap["center"][2] + 0.42 * 1.35 - 0.68
        assert min_bar_z >= cap_tip_bot + 0.03, f"Pier cap rebar ({min_bar_z:.3f}) protrudes below hammerhead wing tip ({cap_tip_bot:.3f})"

    # 2. Building outer civil details (plinth protection apron + 4 rainwater downpipes)
    bld_spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_rcc_frame",
        foundation_type="raft",
        dimensions={"width_m": 20.0, "depth_m": 16.0, "floors": 4, "floor_height_m": 3.4},
        layers={"include_rebar_detail": True, "include_outer_finishes": True, "include_shear_core": True},
    )
    bld_objs = compile_universal_design(bld_spec)["geometry_spec"]["objects"]
    assert any((o.get("metadata") or {}).get("plinth_protection_apron") for o in bld_objs)
    assert len([o for o in bld_objs if (o.get("metadata") or {}).get("rainwater_downpipe")]) == 4
