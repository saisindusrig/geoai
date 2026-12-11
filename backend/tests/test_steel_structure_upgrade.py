"""Tests for civil-engineering-grade LOD 400 structural steel archetypes, connections, and fabrication audit."""

from __future__ import annotations

from app.services.design.layer_taxonomy import LAYER_SPECS
from app.services.design.steel_fabrication import (
    check_steel_connections_and_load_path,
    generate_steel_fabrication_schedule,
    has_structural_steel,
)
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec


def _compile(archetype: str, **dim_overrides):
    project_type = "bridge" if archetype.startswith("bridge_") else "building"
    spec = UniversalStructuralSpec(
        project_type=project_type,
        archetype=archetype,
        dimensions=dim_overrides,
        layers={"include_rebar_detail": True, "include_outer_finishes": True},
    )
    return compile_universal_design(spec)["geometry_spec"]


def test_steel_layer_taxonomy_entries():
    assert "bolts_fasteners" in LAYER_SPECS
    assert "shear_studs" in LAYER_SPECS
    assert "grout_pad" in LAYER_SPECS
    assert LAYER_SPECS["bolts_fasteners"].tier == "internal_structural_detail"
    assert LAYER_SPECS["shear_studs"].tier == "internal_structural_detail"
    assert LAYER_SPECS["grout_pad"].tier == "subsurface_foundation"


def test_building_steel_frame_lod400():
    compiled = _compile("building_steel_frame", floors=4, width_m=24.0, depth_m=18.0, floor_height_m=4.0)
    objs = compiled["objects"]
    assert has_structural_steel(objs)

    i_cols = [o for o in objs if o["name"].startswith("col_f") and (o.get("metadata") or {}).get("steel_profile") == "I_SECTION"]
    i_beams = [o for o in objs if o["name"].startswith(("beam_x_f", "beam_y_f")) and (o.get("metadata") or {}).get("steel_profile") == "I_SECTION"]
    assert len(i_cols) >= 16
    assert len(i_beams) >= 16
    # Verify true 12-point extruded polygon
    assert i_cols[0]["kind"] == "extrusion"
    assert len(i_cols[0]["footprint_xy"]) == 12

    # Baseplates, grout pads, anchor bolts, end-plates, HSFG bolts, continuity plates, shear studs, X-bracing
    layers = {o["layer"] for o in objs}
    for required in ("base_plates", "grout_pad", "bolts_fasteners", "gusset_plates", "shear_studs", "bracing"):
        assert required in layers, f"Missing layer {required}"

    fab = generate_steel_fabrication_schedule(objs)
    assert fab["totalSteelMassT"] > 10.0
    assert fab["baseplateCount"] >= 9
    assert fab["fasteners"]["hsfgBoltsGr109"] > 0
    assert fab["fasteners"]["anchorBolts"] >= 54
    assert fab["fasteners"]["compositeShearStuds19mm"] > 0

    audit = check_steel_connections_and_load_path(objs)
    assert audit["passed"] is True
    assert audit["checkedGroundColumns"] >= 9
    assert audit["maxBaseplateGapMm"] <= 1.0


def test_industrial_truss_shed_lod400_with_crane():
    compiled = _compile("industrial_truss_shed", width_m=36.0, depth_m=20.0, floor_height_m=8.5, bay_count_x=5)
    objs = compiled["objects"]
    assert has_structural_steel(objs)

    portal_cols = [o for o in objs if o["name"].startswith("portal_col_")]
    assert len(portal_cols) >= 10
    assert all((o.get("metadata") or {}).get("steel_profile") == "I_SECTION" for o in portal_cols)

    # C-channel purlins, eave struts, wall girts
    c_channels = [o for o in objs if (o.get("metadata") or {}).get("steel_profile") == "C_CHANNEL"]
    assert len(c_channels) >= 11
    assert c_channels[0]["kind"] == "extrusion"
    assert len(c_channels[0]["footprint_xy"]) == 8

    # Welded eave haunches, ridge gussets, crane runway I-beams & corbels
    haunches = [o for o in objs if (o.get("metadata") or {}).get("welded_eave_haunch")]
    ridge_gussets = [o for o in objs if o["name"].startswith("gusset_ridge_")]
    crane_beams = [o for o in objs if (o.get("metadata") or {}).get("crane_runway")]
    crane_corbels = [o for o in objs if (o.get("metadata") or {}).get("crane_corbel")]
    assert len(haunches) >= 10
    assert len(ridge_gussets) >= 5
    assert len(crane_beams) == 2
    assert len(crane_corbels) >= 10

    fab = generate_steel_fabrication_schedule(objs)
    assert fab["eaveHaunchCount"] >= 10
    assert fab["fasteners"]["hsfgBoltsGr109"] > 0
    assert fab["fasteners"]["anchorBolts"] >= 60

    audit = check_steel_connections_and_load_path(objs)
    assert audit["passed"] is True
    assert audit["maxBaseplateGapMm"] <= 1.0


def test_bridge_truss_lod400():
    compiled = _compile("bridge_truss", length_m=72.0, width_m=12.0, span_count=2)
    objs = compiled["objects"]
    assert has_structural_steel(objs)

    chords = [o for o in objs if o["name"].startswith(("truss_bot_chord_", "truss_top_chord_"))]
    floor_beams = [o for o in objs if o["name"].startswith("truss_floor_beam_")]
    stringers = [o for o in objs if o["name"].startswith("truss_stringer_")]
    gussets = [o for o in objs if o["name"].startswith("truss_gusset_")]
    bracing = [o for o in objs if o["layer"] == "bracing"]

    assert len(chords) >= 4
    assert all((o.get("metadata") or {}).get("steel_profile") == "I_SECTION" for o in chords)
    assert len(floor_beams) >= 4
    assert len(stringers) >= 12
    assert len(gussets) >= 16
    assert len(bracing) >= 16

    fab = generate_steel_fabrication_schedule(objs)
    assert fab["totalSteelMassT"] > 20.0
    assert fab["fasteners"]["hsfgBoltsGr109"] > 0
    audit = check_steel_connections_and_load_path(objs)
    assert audit["passed"] is True


def test_bridge_i_girder_lod400():
    compiled = _compile("bridge_i_girder", length_m=64.0, width_m=12.0, span_count=2, girder_count=4)
    objs = compiled["objects"]
    assert has_structural_steel(objs)

    girders = [o for o in objs if o["name"].startswith("girder_") and o["layer"] == "girders"]
    studs = [o for o in objs if o["layer"] == "shear_studs"]
    web_stiff = [o for o in objs if (o.get("metadata") or {}).get("plate_girder_stiffener")]
    bearing_stiff = [o for o in web_stiff if (o.get("metadata") or {}).get("is_bearing_stiffener")]
    xf_braces = [o for o in objs if (o.get("metadata") or {}).get("cross_frame_x_brace")]
    xf_gussets = [o for o in objs if (o.get("metadata") or {}).get("cross_frame_gusset")]
    field_splices = [o for o in objs if (o.get("metadata") or {}).get("field_splice_plate")]

    assert len(girders) >= 4
    assert all((o.get("metadata") or {}).get("steel_profile") == "I_SECTION" for o in girders)
    assert len(studs) >= 8
    assert len(web_stiff) >= 24
    assert len(bearing_stiff) >= 12
    assert len(xf_braces) >= 12
    assert len(xf_gussets) >= 6
    assert len(field_splices) >= 16

    fab = generate_steel_fabrication_schedule(objs)
    assert fab["totalSteelMassT"] > 25.0
    assert fab["fasteners"]["compositeShearStuds19mm"] > 50
    assert fab["fasteners"]["hsfgBoltsGr109"] > 0
    audit = check_steel_connections_and_load_path(objs)
    assert audit["passed"] is True


def test_steel_primitives_reexported_and_persisted_revision_parity():
    from types import SimpleNamespace
    from app.services.design import parametric_primitives as pp
    from app.services.design.editable_model import geometry_spec_to_document

    for fn_name in (
        "build_i_section_member",
        "build_channel_section",
        "build_column_baseplate_assembly",
        "build_beam_column_connection",
        "build_composite_shear_studs",
        "build_truss_node_gusset",
        "build_plate_girder_stiffeners_and_crossframe",
        "build_plate_girder_field_splice",
    ):
        assert hasattr(pp, fn_name), f"{fn_name} must be re-exported from parametric_primitives"

    proj_stub = SimpleNamespace(id=1, project_type="building", origin_lng=77.59, origin_lat=12.97, center_lng=77.59, center_lat=12.97, offset_h_m=0.0)
    scen_stub = SimpleNamespace(id=1, input_parameters_json={})

    # Wide 30m shed purlins spaced at realistic ~1.8m - 2.2m intervals + persisted EditableModelDocument parity
    cases = [
        ("building_steel_frame", dict(width_m=18.0, depth_m=12.0, floors=3, floor_height_m=3.8)),
        ("industrial_truss_shed", dict(width_m=24.0, depth_m=30.0, height_m=8.0)),
        ("bridge_truss", dict(length_m=60.0, width_m=10.5, span_count=2)),
        ("bridge_i_girder", dict(length_m=64.0, width_m=12.0, span_count=2, girder_count=4)),
    ]
    for arch, kw in cases:
        proj_stub.project_type = "bridge" if arch.startswith("bridge_") else "building"
        compiled = _compile(arch, **kw)
        raw_objs = compiled["objects"]
        doc = geometry_spec_to_document(proj_stub, scen_stub, compiled)
        comps = doc["components"]

        assert has_structural_steel(comps) is True
        fab_raw = generate_steel_fabrication_schedule(raw_objs)
        fab_doc = generate_steel_fabrication_schedule(comps)
        assert fab_doc["totalSteelMassKg"] == fab_raw["totalSteelMassKg"]
        assert fab_doc["fasteners"] == fab_raw["fasteners"]

        aud_raw = check_steel_connections_and_load_path(raw_objs)
        aud_doc = check_steel_connections_and_load_path(comps)
        assert aud_doc["passed"] is True
        assert aud_doc["checkedGroundColumns"] == aud_raw["checkedGroundColumns"]
        assert aud_doc["connectionPlateCount"] == aud_raw["connectionPlateCount"]
        assert aud_doc["boltGroupCount"] == aud_raw["boltGroupCount"]
        assert aud_doc["bracingMemberCount"] == aud_raw["bracingMemberCount"]
        assert aud_doc["maxBaseplateGapMm"] <= 2.0

        if arch == "building_steel_frame":
            assert any((o.get("metadata") or {}).get("bracing_gusset") for o in raw_objs)
        if arch == "industrial_truss_shed":
            purlins = [o for o in raw_objs if o["name"].startswith("purlin_")]
            # Across a 30m span (2 x 15m slopes), ~2.0m spacing produces >= 13 purlins
            assert len(purlins) >= 13

    # Verify live editor vertical translation of a persisted ground column triggers COLUMN_BASEPLATE_GAP
    proj_stub.project_type = "building"
    bld_compiled = _compile("building_steel_frame", width_m=18.0, depth_m=12.0, floors=2, floor_height_m=3.8)
    bld_doc = geometry_spec_to_document(proj_stub, scen_stub, bld_compiled)
    for comp in bld_doc["components"]:
        if comp["name"] == "col_f1_0_0":
            comp["transform"]["position"][2] += 0.12  # Lift column 120mm off its baseplate
            break
    shifted_audit = check_steel_connections_and_load_path(bld_doc["components"])
    assert shifted_audit["passed"] is False
    assert any(iss["code"] == "COLUMN_BASEPLATE_GAP" for iss in shifted_audit["issues"])


def test_steel_connection_audit_catches_floating_column():
    fake_items = [
        {
            "name": "col_bp_0_0_baseplate",
            "layer": "base_plates",
            "kind": "box",
            "center": [0.0, 0.0, 0.068],
            "size": [0.6, 0.6, 0.036],
            "metadata": {"column_baseplate": True, "z_top": 0.086},
        },
        {
            "name": "col_f1_0_0",
            "layer": "steel",
            "kind": "extrusion",
            "center": [0.0, 0.0, 2.25],
            "height_m": 4.0,
            "metadata": {"steel_profile": "I_SECTION", "member_axis": "Z", "floor": 1, "z_bottom": 0.25},
        },
    ]
    audit = check_steel_connections_and_load_path(fake_items)
    assert audit["passed"] is False
    assert any(iss["code"] == "COLUMN_BASEPLATE_GAP" for iss in audit["issues"])
    assert audit["maxBaseplateGapMm"] > 150.0
