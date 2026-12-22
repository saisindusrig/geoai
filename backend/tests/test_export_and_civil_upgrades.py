"""End-to-end verification tests for GLB ear-clipped extrusions/PBR, IFC4 3D placements/multi-solids/QTO,
2D+3D General Arrangement DXF CAD sheets, and Moving-Load / Wind-Uplift / SPT-N Geotechnical code checks.
"""

from __future__ import annotations

import io
import json
import struct
from types import SimpleNamespace

import pytest
import trimesh

from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit
from app.services.design.editable_model import document_to_geometry_spec, geometry_spec_to_document
from app.services.design.universal_compiler import UniversalStructuralSpec, compile_universal_design
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_to_components, parse_ifc_to_glb


def _compile_bridge_doc():
    spec = UniversalStructuralSpec(
        project_type="bridge",
        archetype="bridge_i_girder",
        dimensions={
            "length_m": 90.0,
            "width_m": 12.0,
            "span_count": 3,
            "span_length_m": 30.0,
            "clearance_m": 7.5,
            "girder_count": 4,
        },
        layers={"include_rebar_detail": True, "include_outer_finishes": True},
    )
    compiled = compile_universal_design(spec)
    proj = SimpleNamespace(
        id=26,
        name="E2E Steel Structure Audit",
        project_type="bridge",
        origin_lat=None,
        origin_lng=None,
        center_lat=12.9716,
        center_lng=77.5946,
        offset_h_m=0.0,
    )
    scen = SimpleNamespace(id=1, input_parameters_json={"design_spec": spec.model_dump()})
    doc = geometry_spec_to_document(proj, scen, compiled["geometry_spec"])
    return compiled["geometry_spec"], doc


def _parse_glb_json(glb_bytes: bytes) -> dict:
    magic, version, _length = struct.unpack_from("<4sII", glb_bytes, 0)
    assert magic == b"glTF"
    assert version == 2
    chunk_len, chunk_type = struct.unpack_from("<II", glb_bytes, 12)
    assert chunk_type == 0x4E4F534A  # JSON
    return json.loads(glb_bytes[20 : 20 + chunk_len].decode("utf-8"))


def test_glb_export_true_earclipped_extrusions_pbr_and_nested_bim_hierarchy():
    _raw_geom, doc = _compile_bridge_doc()
    geom_spec = document_to_geometry_spec(doc)
    glb_bytes = generate_glb(geom_spec, quality="final")
    assert len(glb_bytes) > 50_000

    gltf = _parse_glb_json(glb_bytes)
    # 1. Real glTF 2.0 PBR materials exist (steel metallicFactor >= 0.70)
    materials = gltf.get("materials") or []
    assert len(materials) >= 4
    assert any(
        (m.get("pbrMetallicRoughness") or {}).get("metallicFactor", 0.0) >= 0.70
        for m in materials
    )

    # 2. Nested 5-tier scene graph + per-node BIM extras metadata
    nodes = gltf.get("nodes") or []
    node_names = {n.get("name", "") for n in nodes}
    assert "primary_structural_core" in node_names
    assert "primary_structural_core/girders" in node_names
    girder_nodes = [
        n for n in nodes
        if str(n.get("name", "")).startswith("primary_structural_core/girders/girders-girder-")
    ]
    assert len(girder_nodes) >= 12  # Splice-segmented WPG-1500 girders across 3 spans x 4 lines
    g0_extras = girder_nodes[0].get("extras") or {}
    assert g0_extras.get("structural_tier") == "primary_structural_core"
    assert g0_extras.get("material_family") == "steel"
    assert "WPG-" in str(g0_extras.get("section_label", ""))

    # 3. True 12-point I-girder & hammerhead cap polygon extrusions (72 verts for 12-pt prism, NOT 8-vert box!)
    scene = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
    girder_geoms = [
        scene.geometry[scene.graph.get(node_name)[1]]
        for node_name in scene.graph.nodes_geometry
        if node_name.lower().endswith("/girders-girder-1-1")
    ]
    assert girder_geoms, "Expected girders-girder-1-1 mesh in GLB"
    assert len(girder_geoms[0].vertices) >= 48  # 72+ unmerged flat-shaded vertices (vs 8 or 24 for a box)


def test_ifc4_export_3d_rotations_batched_solids_ishape_qto_and_roundtrip():
    _raw_geom, doc = _compile_bridge_doc()
    # Simulate a document whose origin was (0, 0) before site drawing, resolved via project fallback GPS
    doc_zero_origin = dict(doc)
    doc_zero_origin["origin"] = {"lat": 0.0, "lng": 0.0, "elevation_m": 0.0, "heading_deg": 0.0}

    ifc_bytes = generate_ifc(
        doc_zero_origin,
        project_name="Project 26 Steel Bridge",
        revision_id=2,
        fallback_lat=12.9716,
        fallback_lng=77.5946,
    )
    ifc_text = ifc_bytes.decode("utf-8")

    # 1. Georeferenced IFCSITE uses real DMS coordinates (12 deg N, 77 deg E), not (0,0,0,0)
    assert "(12,58," in ifc_text
    assert "(77,35," in ifc_text

    # 2. Parametric IFCISHAPEPROFILEDEF + Arbitrary polygon profiles + Materials + Surface styles
    assert "IFCISHAPEPROFILEDEF(" in ifc_text
    assert "IFCARBITRARYCLOSEDPROFILEDEF(" in ifc_text
    assert "IFCMATERIAL(" in ifc_text
    assert "IFCRELASSOCIATESMATERIAL(" in ifc_text
    assert "IFCSURFACESTYLE(" in ifc_text
    assert "IFCSTYLEDITEM(" in ifc_text

    # 3. Multi-solid rebar cages & fasteners have realistic QTO weights (no 162,569 kg bounding-box bug!)
    glb_parsed = parse_ifc_to_glb(ifc_bytes, filename="project_26.ifc")
    assert glb_parsed["element_count"] == len(doc["components"])

    rebar_elems = [e for e in glb_parsed["elements"] if e["ifcType"] == "IFCREINFORCINGBAR"]
    assert len(rebar_elems) >= 4
    for r_el in rebar_elems:
        wt_kg = float(r_el["properties"]["weight_kg"])
        assert 5.0 < wt_kg < 8000.0, f"Rebar cage weight {wt_kg} kg must be realistic summed bar mass, not solid box"

    girder_elems = [
        e for e in glb_parsed["elements"]
        if e["ifcType"] == "IFCBEAM" and e["name"] == "girder_1_1"
    ]
    assert len(girder_elems) >= 1
    g_wt = float(girder_elems[0]["properties"]["weight_kg"])
    # Splice-segmented or full-span WPG-1500 steel girder (~446 kg/m -> ~2,500-14,000 kg, definitely NOT solid bounding box!)
    assert 500.0 < g_wt < 28000.0

    # 4. Round-trip 3D orientation proof: horizontal girder segment lies horizontally along X (NOT upright in Z!)
    fed_comps = parse_ifc_to_components(ifc_bytes, discipline="STR")
    g_comp = next(c for c in fed_comps if c["name"] == "girder_1_1")
    assert g_comp["geometry"]["kind"] == "extrusion"
    assert g_comp["geometry"]["height_m"] > 2.0
    # Rotation [90, 0, 90] (or equivalent orthonormal decomposition) puts local +Z along world +X!
    rot = g_comp["transform"]["rotation_deg"]
    assert abs(rot[0]) > 45.0 or abs(rot[1]) > 45.0, f"Expected non-vertical 3D rotation on horizontal girder, got {rot}"

    # Verify world Z extent of the entire imported IFC GLB is bridge height (~25m), NOT 30m+ upright girders above deck!
    ifc_glb_b64 = glb_parsed["glb_data_url"].split(",", 1)[1]
    import base64
    ifc_scene = trimesh.load(io.BytesIO(base64.b64decode(ifc_glb_b64)), file_type="glb")
    bounds = ifc_scene.bounds
    x_span = float(bounds[1][0] - bounds[0][0])
    z_max = float(bounds[1][2])
    assert x_span >= 88.0, f"Expected full 90m horizontal bridge length along X, got {x_span}"
    assert z_max < 20.0, f"Expected horizontal girders below RL +20m (not standing 30m upright), got z_max={z_max}"


def test_ifc4_multistorey_building_spatial_breakdown():
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_steel_frame",
        dimensions={"floors": 4, "width_m": 18.0, "depth_m": 12.0, "floor_height_m": 3.6},
        layers={"include_rebar_detail": False, "include_outer_finishes": True},
    )
    compiled = compile_universal_design(spec)
    proj = SimpleNamespace(
        id=30,
        name="4-Storey Steel Office",
        project_type="building",
        origin_lat=19.0760,
        origin_lng=72.8777,
        center_lat=19.0760,
        center_lng=72.8777,
        offset_h_m=12.0,
    )
    scen = SimpleNamespace(id=2, input_parameters_json={"floors": 4, "floor_height_m": 3.6})
    doc = geometry_spec_to_document(proj, scen, compiled["geometry_spec"])
    ifc_text = generate_ifc(doc, project_name="4-Storey Steel Office").decode("utf-8")
    assert ifc_text.count("IFCBUILDINGSTOREY(") >= 6  # Foundation + multi-floor storeys + Roof


def test_dxf_export_3d_extrusions_and_2d_general_arrangement_sheet():
    _raw_geom, doc = _compile_bridge_doc()
    dxf_bytes = generate_dxf(document_to_geometry_spec(doc), project_name="Project 26 Steel Bridge")
    dxf_text = dxf_bytes.decode("ascii")

    assert "GA_PLAN" in dxf_text
    assert "GA_ELEVATION" in dxf_text
    assert "GA_CROSS_SECTION" in dxf_text
    assert "GA_DIMENSIONS" in dxf_text
    assert "GA_TITLE_BLOCK" in dxf_text
    assert "DATUM RL +0.000m" in dxf_text
    assert "OVERALL LENGTH =" in dxf_text
    assert "Ch.0+000.00" in dxf_text
    assert dxf_text.count("\n3DFACE\n") > 500


def test_civil_analysis_moving_load_wind_uplift_spt_geotech_and_id_utilizations():
    # 1. Bridge Moving-Load Vehicle Envelope across IS (IRC 70R), US (HL-93), and EUROCODE (LM1) + SPT-N Pile Check
    _raw_geom, bridge_doc = _compile_bridge_doc()
    bridge_dims = {"length_m": 90.0, "width_m": 12.0, "span_count": 3, "span_length_m": 30.0, "clearance_m": 7.5, "girder_count": 4}
    for code in ("IS", "US", "EUROCODE"):
        res = run_engineering_code_audit(
            bridge_doc["components"],
            archetype="bridge_i_girder",
            dims=bridge_dims,
            config=DesignBasisConfig(
                design_code=code,
                soil_type="dense_sand",
                spt_n_value=38,
                water_table_depth_m=3.5,
            ),
        )
        check_ids = {c["id"] for c in res["checks"]}
        assert "moving_load_envelope" in check_ids
        assert "geotech_pile_settlement" in check_ids
        assert res["geotechSummary"] is not None
        assert res["connectionDesignSummary"] is not None
        # Saved EditableModelComponent IDs (e.g. 'girders-girder-1-1') must be in componentUtilizations for live 3D heatmap
        assert "girders-girder-1-1" in res["componentUtilizations"]

    # 2. Industrial Truss Shed Roof Wind Uplift Suction Check
    shed_spec = UniversalStructuralSpec(
        project_type="building",
        archetype="industrial_truss_shed",
        dimensions={"width_m": 24.0, "depth_m": 18.0, "floor_height_m": 8.0, "bay_count_x": 3},
        layers={"include_rebar_detail": False, "include_outer_finishes": True},
    )
    shed_objs = compile_universal_design(shed_spec)["geometry_spec"]["objects"]
    audit_44 = run_engineering_code_audit(
        shed_objs,
        archetype="industrial_truss_shed",
        dims={"width_m": 24.0, "depth_m": 18.0, "floor_height_m": 8.0, "bay_count_x": 3},
        config=DesignBasisConfig(basic_wind_speed_ms=44.0),
    )
    audit_62 = run_engineering_code_audit(
        shed_objs,
        archetype="industrial_truss_shed",
        dims={"width_m": 24.0, "depth_m": 18.0, "floor_height_m": 8.0, "bay_count_x": 3},
        config=DesignBasisConfig(basic_wind_speed_ms=62.0),
    )
    up_44 = next(c for c in audit_44["checks"] if c["id"] == "wind_uplift_roof")
    up_62 = next(c for c in audit_62["checks"] if c["id"] == "wind_uplift_roof")
    assert up_62["utilization"] > up_44["utilization"]
