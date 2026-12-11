"""Phase 2 tests: 5-tier multi-layer 3D compiler, batched internals, GLB export, and BOQ sync."""

from __future__ import annotations

import io
from types import SimpleNamespace

import trimesh

from app.services.calculations.cost import build_line_items
from app.services.design import (
    building_generator,
    flyover_generator,
    pipeline_generator,
    road_generator,
)
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    geometry_spec_to_document,
    validate_document,
)
from app.services.design.layer_taxonomy import TIER_ORDER
from app.services.design.parametric_primitives import polygon_area_xy
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import (
    ALL_ARCHETYPES,
    SpecDimensions,
    UniversalStructuralSpec,
    default_custom_modules_for_prompt,
)
from app.services.exports.gltf_export import generate_glb


def _dummy_project_and_scenario(project_type: str = "bridge"):
    project = SimpleNamespace(
        id=42,
        project_type=project_type,
        origin_lng=77.5946,
        origin_lat=12.9716,
        center_lng=77.5946,
        center_lat=12.9716,
        offset_h_m=0.0,
    )
    scenario = SimpleNamespace(id=7, input_parameters_json={})
    return project, scenario


def test_all_15_archetypes_compile_with_valid_tiers_and_glb():
    for arch in ALL_ARCHETYPES:
        modules = []
        if arch == "custom_parametric":
            modules = default_custom_modules_for_prompt("pedestrian footbridge with canopy", 48.0, 4.5)
        spec = UniversalStructuralSpec(
            archetype=arch,
            foundation_type="pile_group" if "bridge" in arch or arch in ("flyover_viaduct", "water_tank") else ("raft" if "building" in arch else "stepped_footing"),
            dimensions=SpecDimensions(
                length_m=90.0 if "bridge" in arch or "road" in arch or "pipeline" in arch or "flyover" in arch else 30.0,
                width_m=14.0 if "bridge" in arch or "road" in arch or "flyover" in arch else 20.0,
                clearance_m=6.0,
                span_count=3,
                floors=5 if "building" in arch else 1,
                floor_height_m=3.4,
            ),
            custom_modules=modules,
        )
        out = compile_universal_design(spec)
        objs = out["geometry_spec"]["objects"]
        assert len(objs) >= 6, f"{arch} produced too few objects"
        for obj in objs:
            assert obj.get("structural_tier") in TIER_ORDER, f"missing tier on {obj.get('name')}"
            assert obj.get("layer_group"), f"missing layer_group on {obj.get('name')}"
            assert obj.get("material_family"), f"missing material_family on {obj.get('name')}"
        assert out["quantities"]["concrete_m3"] >= 0
        assert len(out["boq_inputs"]) >= 2

        # Verify valid trimesh GLB round-trip with hierarchical tier nodes
        glb_bytes = generate_glb(out["geometry_spec"], quality="final")
        assert len(glb_bytes) > 500
        scene = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
        assert len(scene.geometry) >= 2
        node_names = list(scene.graph.nodes)
        assert any("/" in n for n in node_names)


def test_bridge_box_girder_has_all_5_tiers_and_batched_rebar():
    spec = UniversalStructuralSpec(
        archetype="bridge_box_girder",
        foundation_type="pile_group",
        dimensions=SpecDimensions(length_m=120.0, width_m=14.0, clearance_m=7.5, span_count=4, foundation_depth_m=12.0),
    )
    out = compile_universal_design(spec)
    objs = out["geometry_spec"]["objects"]
    tiers = {o["structural_tier"] for o in objs}
    assert set(TIER_ORDER).issubset(tiers), f"Missing tiers: {set(TIER_ORDER) - tiers}"

    layers = {o["layer"] for o in objs}
    assert {"piles", "pile_caps", "abutments", "piers", "pier_caps", "bearings", "concrete", "rebar_cages", "pt_ducts", "deck", "asphalt", "barriers"}.issubset(layers)

    rebar_objs = [o for o in objs if o["layer"] == "rebar_cages"]
    total_rebar_segments = sum(len((o.get("metadata") or {}).get("batched_segments") or []) for o in rebar_objs)
    assert 1 <= len(rebar_objs) <= 250 and total_rebar_segments > len(rebar_objs) * 8, (
        "Rebar should be batched per structural member/cage assembly, not exploded into thousands of unbatched objects"
    )
    assert all(isinstance((o.get("metadata") or {}).get("batched_segments"), list) and len(o["metadata"]["batched_segments"]) >= 4 for o in rebar_objs)


def test_rebar_cages_and_pt_ducts_do_not_double_count_concrete():
    spec = UniversalStructuralSpec(
        archetype="bridge_box_girder",
        foundation_type="pile_group",
        dimensions=SpecDimensions(length_m=90.0, width_m=12.0, clearance_m=6.0, span_count=3),
    )
    out = compile_universal_design(spec)
    project, scenario = _dummy_project_and_scenario("bridge")
    doc_with_internals = geometry_spec_to_document(project, scenario, out["geometry_spec"])

    errors = validate_document(doc_with_internals, project_id=42, scenario_id=7, project_type="bridge")
    assert errors == [], f"Unexpected document validation errors: {errors}"

    impact_with = calculate_revision_impact(doc_with_internals)

    doc_without_internals = {
        **doc_with_internals,
        "components": [c for c in doc_with_internals["components"] if c["category"] not in {"rebar_cages", "pt_ducts", "markings", "expansion_joints"}],
    }
    impact_without = calculate_revision_impact(doc_without_internals)

    assert impact_with["quantities"]["concrete_m3"] == impact_without["quantities"]["concrete_m3"]
    assert impact_with["quantities"]["rebar_kg"] == impact_without["quantities"]["rebar_kg"]
    assert impact_with["quantities"]["cement_bags"] == impact_without["quantities"]["cement_bags"]


def test_extrusion_polygon_volume_and_document_roundtrip():
    fp = [[-4.0, -2.0], [4.0, -2.0], [3.0, 2.0], [-3.0, 2.0]]
    area = polygon_area_xy(fp)
    assert abs(area - 28.0) < 1e-6

    spec = {
        "frame": "local_meters",
        "objects": [
            {
                "name": "tapered_wingwall",
                "layer": "wingwalls",
                "kind": "extrusion",
                "footprint_xy": fp,
                "height_m": 5.0,
                "center": [0.0, 0.0, 2.5],
                "size": [8.0, 4.0, 5.0],
                "structural_tier": "subsurface_foundation",
            }
        ],
    }
    project, scenario = _dummy_project_and_scenario("retaining_wall")
    doc = geometry_spec_to_document(project, scenario, spec)
    assert validate_document(doc, project_id=42, scenario_id=7, project_type="retaining_wall") == []
    impact = calculate_revision_impact(doc)
    assert abs(impact["quantities"]["concrete_m3"] - 140.0) < 1e-3

    roundtrip = document_to_geometry_spec(doc)
    assert roundtrip["objects"][0]["kind"] == "extrusion"
    assert len(generate_glb(roundtrip, quality="final")) > 300


def test_custom_parametric_parking_and_hybrid_assemblies():
    for prompt in ("4-level parking deck with helix ramp", "hybrid truss crossing with retaining approach"):
        modules = default_custom_modules_for_prompt(prompt, 50.0, 24.0)
        spec = UniversalStructuralSpec(
            archetype="custom_parametric",
            foundation_type="stepped_footing",
            dimensions=SpecDimensions(length_m=50.0, width_m=24.0),
            custom_modules=modules,
        )
        out = compile_universal_design(spec)
        assert out["derived"]["module_count"] == len(modules)
        assert out["quantities"]["concrete_m3"] > 0 or out["quantities"]["steel_kg"] > 0


def test_cost_fallback_rates_handle_new_phase2_codes():
    inputs = [
        {"item_code": "CONC-M10-PCC", "item_name": "PCC blinding", "category": "earthwork", "quantity": 25.0, "unit": "m3", "assumption": "test"},
        {"item_code": "CONC-PILE", "item_name": "Piles", "category": "concrete", "quantity": 60.0, "unit": "m3", "assumption": "test"},
        {"item_code": "STEEL-STRUCT", "item_name": "Structural steel", "category": "steel", "quantity": 12000.0, "unit": "kg", "assumption": "test"},
        {"item_code": "GLAZING-CW", "item_name": "Glazing", "category": "finishing", "quantity": 180.0, "unit": "sqm", "assumption": "test"},
        {"item_code": "CLADDING-AL", "item_name": "Cladding", "category": "finishing", "quantity": 120.0, "unit": "sqm", "assumption": "test"},
        {"item_code": "ROOF-SHEET", "item_name": "Roofing", "category": "finishing", "quantity": 400.0, "unit": "sqm", "assumption": "test"},
        {"item_code": "DRAIN-PVC", "item_name": "Drainage", "category": "pipeline", "quantity": 80.0, "unit": "m", "assumption": "test"},
        {"item_code": "LIGHT-POLE", "item_name": "Lighting", "category": "finishing", "quantity": 6.0, "unit": "nos", "assumption": "test"},
    ]
    rows = build_line_items(inputs, {})
    assert len(rows) == len(inputs)
    assert all(r["amount"] > 0 for r in rows)


def test_legacy_generators_route_design_spec_cleanly():
    spec_bridge = UniversalStructuralSpec(archetype="bridge_truss", dimensions=SpecDimensions(length_m=60.0, width_m=11.0, span_count=2)).model_dump(mode="json")
    spec_bldg = UniversalStructuralSpec(archetype="industrial_truss_shed", dimensions=SpecDimensions(length_m=36.0, width_m=18.0, floors=1)).model_dump(mode="json")
    spec_road = UniversalStructuralSpec(archetype="road_corridor", dimensions=SpecDimensions(length_m=80.0, width_m=10.5)).model_dump(mode="json")
    spec_pipe = UniversalStructuralSpec(archetype="pipeline_corridor", dimensions=SpecDimensions(length_m=80.0, width_m=4.0)).model_dump(mode="json")

    assert flyover_generator.generate({"design_spec": spec_bridge}, {})["geometry_spec"]["archetype"] == "bridge_truss"
    assert building_generator.generate({"design_spec": spec_bldg}, {})["geometry_spec"]["archetype"] == "industrial_truss_shed"
    assert road_generator.generate({"design_spec": spec_road}, {})["geometry_spec"]["archetype"] == "road_corridor"
    assert pipeline_generator.generate({"design_spec": spec_pipe}, {})["geometry_spec"]["archetype"] == "pipeline_corridor"


def test_curved_corridors_smooth_subdivision_and_slopes():
    from app.services.design.alignment_geometry import AlignmentContext

    pts = [(-180.0, 0.0), (0.0, 0.0), (160.0, 120.0)]
    ctx = AlignmentContext(
        mode="alignment",
        length_m=380.0,
        centerline_xy=pts,
        center_lng=77.59,
        center_lat=12.97,
        coords_lnglat=[[77.588, 12.97], [77.59, 12.97], [77.5915, 12.971]],
    )

    bridge_spec = UniversalStructuralSpec(
        archetype="bridge_cable_stayed",
        dimensions=SpecDimensions(length_m=380.0, width_m=14.0, span_count=5, span_length_m=76.0, clearance_m=9.0),
    )
    bridge_out = compile_universal_design(bridge_spec, alignment_ctx=ctx)
    decks = [o for o in bridge_out["geometry_spec"]["objects"] if o["name"].startswith("deck_slab_")]
    assert len(decks) >= 10
    # Entry climbs (+Z along tangent -> negative ry pitch), exit descends (positive ry pitch)
    assert decks[0].get("rotation_deg", [0, 0, 0])[1] < -1.0
    assert decks[-1].get("rotation_deg", [0, 0, 0])[1] > 1.0
    # Entry/exit tie down near ground while mid-span reaches full clearance
    mid_deck = decks[len(decks) // 2]
    assert mid_deck["center"][2] > 9.0
    assert decks[0]["center"][2] < 3.0
    assert decks[-1]["center"][2] < 3.0
    assert len(generate_glb(bridge_out["geometry_spec"], quality="preview")) > 500

    for arch in ("road_corridor", "pipeline_corridor", "retaining_wall"):
        corridor_spec = UniversalStructuralSpec(
            archetype=arch,
            dimensions=SpecDimensions(length_m=380.0, width_m=10.0),
        )
        out = compile_universal_design(corridor_spec, alignment_ctx=ctx)
        objs = out["geometry_spec"]["objects"]
        if arch == "pipeline_corridor":
            pipes = [o for o in objs if o["name"].startswith("main_pipe_")]
            assert len(pipes) >= 6
            assert max(abs(p["end"][1]) for p in pipes) > 50.0
        elif arch == "road_corridor":
            asphalt = [o for o in objs if o["name"].startswith("road_asphalt_")]
            assert len(asphalt) >= 6
        else:
            stems = [o for o in objs if o["name"].startswith("ret_stem_wall_")]
            assert len(stems) >= 6

    multi_modules = default_custom_modules_for_prompt("curved 200m road corridor with box culvert, retaining wall, and 600mm pipeline", 200.0, 10.0)
    multi_spec = UniversalStructuralSpec(archetype="custom_parametric", dimensions=SpecDimensions(length_m=200.0, width_m=10.0), custom_modules=multi_modules)
    multi_out = compile_universal_design(multi_spec, alignment_ctx=ctx)
    multi_names = [o["name"] for o in multi_out["geometry_spec"]["objects"]]
    assert any(n.startswith("civil-road_road_asphalt_") for n in multi_names)
    assert any(n.startswith("civil-culvert_culvert_top_slab_") for n in multi_names)
    assert any(n.startswith("civil-retaining_ret_stem_wall_") for n in multi_names)
    assert any(n.startswith("civil-pipeline_main_pipe_") for n in multi_names)

    from app.services.exports.dxf_export import generate_dxf
    from app.services.exports.profile_svg import generate_profile_svg

    dxf_bytes = generate_dxf(bridge_out["geometry_spec"])
    assert b"AC1015" in dxf_bytes and b"3DFACE" in dxf_bytes and b"EOF" in dxf_bytes
    svg_bytes = generate_profile_svg(bridge_out["geometry_spec"], project_name="Test Bridge")
    assert b"<svg" in svg_bytes and b"Longitudinal Elevation Profile" in svg_bytes


def test_real_world_site_context_and_site_aligned_building_massing():
    from app.services.geospatial.osm_overpass import _ways_to_geojson
    from app.services.assistant.site_intelligence import _classify_features, parcel_metrics_from_geojson

    elements = [
        {"type": "node", "id": 1, "lon": 77.5941, "lat": 12.9753, "tags": {"natural": "tree"}},
        {"type": "way", "id": 2, "geometry": [{"lon": 77.5935, "lat": 12.9750}, {"lon": 77.5948, "lat": 12.9750}], "tags": {"highway": "secondary", "name": "Kasturba Road"}},
        {"type": "way", "id": 3, "geometry": [{"lon": 77.5945, "lat": 12.9755}, {"lon": 77.5947, "lat": 12.9755}, {"lon": 77.5947, "lat": 12.9757}, {"lon": 77.5945, "lat": 12.9757}, {"lon": 77.5945, "lat": 12.9755}], "tags": {"building": "commercial", "building:levels": "4", "name": "Adjacent Block"}},
    ]
    fc = _ways_to_geojson(elements)
    cats = {f["properties"]["category"] for f in fc["features"]}
    assert {"tree", "road", "building"} <= cats

    parcel_poly = {
        "type": "Polygon",
        "coordinates": [[[77.5940, 12.9752], [77.5943, 12.9753], [77.5942, 12.9755], [77.5939, 12.9754], [77.5940, 12.9752]]],
    }
    pm = parcel_metrics_from_geojson(parcel_poly)
    assert pm["areaSqm"] > 200.0
    assert abs(pm["parcelBearingDeg"]) > 1.0

    classified = _classify_features(parcel_poly, fc["features"])
    sc = classified["surroundingContext"]
    assert sc["treesInsideParcel"] == 1
    assert sc["nearestRoads"][0]["name"] == "Kasturba Road"
    assert sc["nearestBuildings"][0]["levels"] == "4"

    for style in ("podium_tower", "l_shape", "courtyard", "pavilion"):
        spec = UniversalStructuralSpec(
            archetype="building_rcc_frame",
            foundation_type="raft",
            dimensions=SpecDimensions(width_m=28.0, depth_m=22.0, floors=6, site_bearing_deg=pm["parcelBearingDeg"], massing_style=style),
        )
        out = compile_universal_design(spec)
        assert out["derived"]["massing_style"] == style
        assert any(abs(o.get("rotation_z_deg", 0.0) - pm["parcelBearingDeg"]) < 0.1 for o in out["geometry_spec"]["objects"] if o["kind"] == "box")
        assert len(generate_glb(out["geometry_spec"], quality="preview")) > 400
