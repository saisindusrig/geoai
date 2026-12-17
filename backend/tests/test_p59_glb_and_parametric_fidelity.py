"""Checkpoint A Verification Suite — GLB/PBR Fidelity, Mesh Instancing & 6-Assembly Parametric Coexistence.

Verifies every Phase 1 & Phase 2 fix from the Project 59 audit:
1. Native CAD `roof_assembly` uses `shell_grid` (tilted 3D curved zinc roof panels, never flat horizontal shelves).
2. GLB PBR material pass-through (`roofing` metallic zinc, `cladding` opaque, `glazing` translucent BLEND, `rebar` metallic).
3. glTF 2.0 mesh instancing (`meshes < nodes`), watertight welded solids (`>= 95%`), and compact GLB size.
4. Full 6-assembly Feline Biomimetic Cultural Pavilion (`ribbed_arch_shell`, `portal_atrium_ring`,
   `space_frame_skylight`, `cantilever_tail_spine`, `battered_pier_foundation`, `mezzanine_deck`)
   expands symmetrically (tail canopy `±Y` symmetry, same-side skylight framing, elevated/inset ground slab,
   `CHS-250X12` arch ribs, `assembly_role='rebar_cage'`) and passes Pre-Save BIM QA with `bim_clashes == 0`.
5. Disambiguated BIM QA summary (`project_release=...`, `rebar_release=...`) and pad-vs-floor-slab clash detection.
"""

from __future__ import annotations

import json
import struct

import numpy as np
import trimesh

from app.domain.universal_blueprint import (
    BlueprintSubsystems,
    ParametricAssemblySpec,
    UniversalStructureBlueprint,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.editable_model import native_geometry_spec
from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.universal_blueprint_compiler import (
    compile_universal_blueprint,
    compiled_blueprint_to_document,
)
from app.services.exports.gltf_export import generate_glb


def _build_full_feline_pavilion_6_assemblies() -> UniversalStructureBlueprint:
    """Complete Feline Biomimetic Cultural Pavilion matching Sheet S-101 (all 6 assemblies)."""
    return UniversalStructureBlueprint(
        title="Feline Biomimetic Cultural Pavilion — Full 6-Assembly S-101",
        concept_summary=(
            "Ovoid parabolic CHS 250x12 ribbed arch shell with standing-seam zinc panels and glazing strips, "
            "front Eye Atrium glazed portal ring, mirrored cat-ear clerestory skylights, cantilevered tail spine "
            "with back-span tie-backs, inclined battered RCC piers on pile caps, and interior mezzanine deck."
        ),
        structural_system="Hybrid 3D Space Frame & Shell",
        design_code="IS 456 / IS 800",
        soil_bearing_kpa=200.0,
        soil_bearing_source="ASSUMED_GEOTECH_DEFAULT",
        wind_speed_m_s=38.0,
        seismic_zone_factor=0.16,
        subsystems=BlueprintSubsystems(
            auto_foundations=True,
            foundation_system="pile_cap",
            uplift_mitigation="tension_piles",
            auto_grade_tie_beams=True,
            auto_connections=True,
            auto_rebar_cages=True,
        ),
        parametric_assemblies=[
            ParametricAssemblySpec(
                id="arch_shell",
                kind="ribbed_arch_shell",
                length_m=14.0,
                width_m=10.5,
                height_m=7.8,
                springing_z_m=0.0,
                plan_shape="ovoid",
                arch_profile="parabolic",
                rib_count=5,
                arch_segments=8,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                include_floor_slab=True,
            ),
            ParametricAssemblySpec(
                id="eye_atrium",
                kind="portal_atrium_ring",
                station_x_m=-8.2,
                width_m=6.4,
                mullion_count=4,
                transom_z_m=2.6,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
            ),
            ParametricAssemblySpec(
                id="battered_piers",
                kind="battered_pier_foundation",
                length_m=14.0,
                width_m=10.5,
                batter_out_m=1.5,
                foundation_kind="pile_cap",
                catalog_id="str_rcc_column",
                variant_id="RCC-COL-400X400",
            ),
            ParametricAssemblySpec(
                id="mezzanine",
                kind="mezzanine_deck",
                elevation_z_m=3.2,
                length_m=6.0,
                width_m=4.6,
                bays_x=2,
                bays_y=2,
            ),
            ParametricAssemblySpec(
                id="ear_skylights",
                kind="space_frame_skylight",
                mirrored_pair=True,
                offset_y_m=1.7,
                base_length_m=2.4,
                base_width_m=1.6,
                base_z_m=6.6,
                apex_z_m=9.5,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
            ),
            ParametricAssemblySpec(
                id="tail_canopy",
                kind="cantilever_tail_spine",
                cantilever_length_m=4.5,
                root_z_m=3.0,
                tip_z_m=3.9,
                root_width_m=2.0,
                tip_width_m=0.55,
                catalog_id="str_steel_hollow_section",
                variant_id="RHS-200X100X6",
            ),
        ],
    )


def test_full_6_assembly_pavilion_parametric_symmetry_and_qa_gate():
    bp = _build_full_feline_pavilion_6_assemblies()
    expanded = expand_parametric_blueprint(bp)
    node_by_id = {n.id: n for n in expanded.nodes}

    # 1. Tail canopy members must be symmetric in Y (no 1-sided anchor_root_b or lo_strut)
    tail_members = [m for m in expanded.members if m.id.startswith("tail_canopy_")]
    assert tail_members
    tail_ys = []
    for m in tail_members:
        tail_ys.append(node_by_id[m.node_i].xyz_m[1])
        tail_ys.append(node_by_id[m.node_j].xyz_m[1])
    assert abs(min(tail_ys) + max(tail_ys)) < 0.05, f"Asymmetric tail canopy Y range: [{min(tail_ys)}, {max(tail_ys)}]"

    # 2. Ear skylight transfer legs must never cross centerline y = 0 or land on mezzanine columns
    for m in expanded.members:
        if m.id.startswith("ear_skylights_L_leg_"):
            yi = node_by_id[m.node_i].xyz_m[1]
            yj = node_by_id[m.node_j].xyz_m[1]
            assert yi <= 0.16 and yj <= 0.16, f"Left ear leg crossed centerline: {m.id} ({yi} -> {yj})"
            assert "mezz" not in m.node_j.lower()
        elif m.id.startswith("ear_skylights_R_leg_"):
            yi = node_by_id[m.node_i].xyz_m[1]
            yj = node_by_id[m.node_j].xyz_m[1]
            assert yi >= -0.16 and yj >= -0.16, f"Right ear leg crossed centerline: {m.id} ({yi} -> {yj})"
            assert "mezz" not in m.node_j.lower()

    # 3. Ground floor slabs must have bottom >= 0.00m (never cutting into footings)
    ground_slabs = [s for s in expanded.surfaces if s.id.startswith("arch_shell_slab_")]
    assert ground_slabs
    for sl in ground_slabs:
        assert sl.grid_xyz_m is not None
        min_z_mid = min(pt[2] for row in sl.grid_xyz_m for pt in row)
        assert min_z_mid - 0.5 * (sl.thickness_mm / 1000.0) >= -1e-4

    # 4. Compile & verify Pre-Save BIM QA Gate passes with 0 clashes and 0 disconnected members
    compiled = compile_universal_blueprint(expanded, include_subsystems=True)
    doc = compiled_blueprint_to_document(expanded, compiled)
    qa = evaluate_pre_save_bim_qa(doc)
    assert qa["counts"]["identity_and_catalog"] == 0, qa["violations"]
    assert qa["counts"]["structural_connectivity"] == 0, qa["violations"]
    assert qa["counts"]["bim_clashes"] == 0, qa["violations"]
    assert qa["counts"]["rebar_validation"] == 0, qa["violations"]
    assert qa["passed"] is True, qa["summary"]
    assert "project_release=" in qa["summary"]
    assert "rebar_release=" in qa["summary"]

    # 5. Rebar cages carry explicit assembly_role="rebar_cage" and metallic PBR
    rebar_comps = [c for c in doc["components"] if c.get("category") == "rebar_cages"]
    assert len(rebar_comps) > 0
    for rc in rebar_comps:
        role_val = (
            (rc.get("universal") or {}).get("construction", {}).get("assembly_role")
            or (rc.get("metadata") or {}).get("assembly_role")
        )
        assert role_val == "rebar_cage"
        assert float((rc.get("material") or {}).get("metalness", 0.0)) >= 0.5


def test_full_6_assembly_glb_curved_roofing_pbr_instancing_and_watertight():
    bp = _build_full_feline_pavilion_6_assemblies()
    expanded = expand_parametric_blueprint(bp)
    compiled = compile_universal_blueprint(expanded, include_subsystems=True)
    doc = compiled_blueprint_to_document(expanded, compiled)

    spec = native_geometry_spec(doc)
    glb_bytes = generate_glb(spec, strict=True)
    validate_generated_glb(glb_bytes)

    clen, _ = struct.unpack_from("<II", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + clen])

    # 1. Mesh instancing is active (significantly fewer unique meshes than scene nodes)
    assert len(gltf["meshes"]) < len(gltf["nodes"]) * 0.70

    # 2. PBR material accuracy: zinc roofing is opaque metallic, cladding is opaque, glazing is translucent BLEND
    mats = {m["name"]: m for m in gltf["materials"]}
    roof_mats = [m for k, m in mats.items() if "roofing" in k]
    assert roof_mats, f"Missing roofing material in {list(mats)}"
    for rm in roof_mats:
        assert rm["alphaMode"] == "OPAQUE"
        assert rm["pbrMetallicRoughness"]["metallicFactor"] >= 0.45

    clad_mats = [m for k, m in mats.items() if "cladding" in k]
    assert clad_mats, f"Missing cladding material in {list(mats)}"
    for cm in clad_mats:
        assert cm["alphaMode"] == "OPAQUE"
        assert cm["pbrMetallicRoughness"]["baseColorFactor"][3] >= 0.99

    glaze_mats = [m for k, m in mats.items() if "glazing" in k]
    assert glaze_mats
    for gm in glaze_mats:
        assert gm["alphaMode"] == "BLEND"
        assert gm["pbrMetallicRoughness"]["baseColorFactor"][3] < 0.7

    # 3. Sloped arch roof zinc panels follow tilted 3D shell_grid (never flat horizontal 12-face boxes)
    scene = trimesh.load(trimesh.util.wrap_as_stream(glb_bytes), file_type="glb", force="scene")
    sloped_roof_nodes = [
        n for n in scene.graph.nodes_geometry
        if "outer_envelope_finishes/roofing/" in n and "arch_shell_panel_" in n and (n.endswith("_1") or n.endswith("_6"))
    ]
    assert sloped_roof_nodes, "Expected sloped standing-seam zinc panels on arch shell"
    for rn in sloped_roof_nodes:
        mat, gname = scene.graph[rn]
        g = scene.geometry[gname]
        pts = trimesh.transformations.transform_points(g.vertices, mat)
        y_span = float(pts[:, 1].max() - pts[:, 1].min())  # glTF Y is vertical height
        assert y_span > 1.0, f"Roof panel {rn} looks flat (vertical span={y_span:.3f}m) instead of sloped shell_grid!"
        assert len(g.faces) > 12

    # 4. Watertight ratio >= 95% across unique solids
    wt_count = sum(1 for g in scene.geometry.values() if g.is_watertight)
    assert wt_count / max(1, len(scene.geometry)) >= 0.95

    # 5. Reasonable GLB footprint even for full 568-component 6-assembly LOD-400 model with rebar cages
    assert len(glb_bytes) < 5_000_000, f"GLB unexpectedly bloated: {len(glb_bytes):,} bytes"


def test_pad_vs_ground_floor_slab_deep_overlap_is_caught_by_qa_gate():
    """Verify bim_coordination catches a ground floor slab deeply cutting into a pad footing."""
    bp = UniversalStructureBlueprint(
        title="Slab-Footing Clash Check",
        concept_summary="Single bay arch with intentionally lowered ground slab colliding into pads.",
        structural_system="Arch Frame",
        design_code="IS 456 / IS 800",
        parametric_assemblies=[
            ParametricAssemblySpec(
                id="arch",
                kind="ribbed_arch_shell",
                length_m=6.0,
                width_m=6.0,
                height_m=4.0,
                rib_count=2,
                arch_segments=4,
                include_x_bracing=False,
                include_floor_slab=True,
            ),
        ],
    )
    expanded = expand_parametric_blueprint(bp)
    compiled = compile_universal_blueprint(expanded, include_subsystems=True)
    doc = compiled_blueprint_to_document(expanded, compiled)

    # Clean elevated ground slab passes with 0 clashes
    qa_clean = evaluate_pre_save_bim_qa(doc)
    assert qa_clean["counts"]["bim_clashes"] == 0, qa_clean["violations"]

    # Intentionally drop the ground slab 150 mm into the pad footings and widen it across pads
    for comp in doc["components"]:
        if comp.get("category") == "slab" and "ground floor" in str(comp.get("name", "")).lower():
            comp["transform"]["position"][2] = -0.10
            comp["geometry"]["size"][1] = 7.0
            comp["geometry"]["size"][2] = 0.25
    qa_clashing = evaluate_pre_save_bim_qa(doc)
    assert qa_clashing["counts"]["bim_clashes"] > 0
