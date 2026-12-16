"""End-to-end mathematical precision & 124-item CAD mesh verification for Plans 01-10."""

from __future__ import annotations

import math

import numpy as np

from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_bar_cut_length_m,
    compute_fastener_stress_metrics,
    compute_hardware_volume_and_mass,
    compute_structural_section_properties,
    resolve_effective_profile,
)
from app.services.design.arch_catalog import build_arch_component, list_arch_catalog
from app.services.design.cad_geometry_engine import build_cad_universal_mesh
from app.services.design.geotech_catalog import build_geotech_catalog, build_geotech_component
from app.services.design.hardware_catalog import build_hardware_catalog, build_hardware_component
from app.services.design.mep_catalog import build_mep_component, list_mep_catalog
from app.services.design.rebar_catalog import build_detailing_catalog, build_detailing_component
from app.services.design.special_infra_catalog import build_special_infra_catalog
from app.services.design.structural_catalog import build_structural_component, list_structural_catalog
from app.services.design.temp_works_catalog import build_temp_works_catalog
from app.services.design.transport_catalog import build_transport_catalog
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _obj_from_template(item: dict, var: dict) -> dict:
    univ = var["universal_template"]
    g = univ["geometry"]
    sx = max(0.05, float(g.get("width_mm") or g.get("outer_diameter_mm") or 1000.0) / 1000.0)
    sy = max(0.05, float(g.get("length_mm") or g.get("width_mm") or 1000.0) / 1000.0)
    sz = max(0.05, float(g.get("height_mm") or g.get("thickness_mm") or 1000.0) / 1000.0)
    return {
        "id": f"test_{item['catalog_id']}_{var['variant_id']}",
        "kind": "box",
        "category": item.get("category", "structure"),
        "center": [0.0, 0.0, 0.0],
        "size": [sx, sy, sz],
        "rotation_deg": [0.0, 0.0, 0.0],
        "material": {"name": item["material"].get("grade", "Std"), "color": item["appearance"]["color"]},
        "universal": univ,
    }


def _build_sample_objects() -> list[tuple[str, str, dict]]:
    out: list[tuple[str, str, dict]] = []
    for entry in build_hardware_catalog():
        vid = entry["variants"][0]["variant_id"]
        out.append(("hardware", entry["catalog_id"], build_hardware_component(entry["catalog_id"], component_id=f"c_{entry['catalog_id']}", variant_id=vid)))
    for entry in build_detailing_catalog():
        for var in entry["variants"]:
            out.append(("detailing", f"{entry['catalog_id']}::{var['variant_id']}", build_detailing_component(entry["catalog_id"], component_id=f"c_{entry['catalog_id']}_{var['variant_id']}", variant_id=var["variant_id"])))
    for entry in build_geotech_catalog():
        for var in entry["variants"]:
            out.append(("geotech", f"{entry['catalog_id']}::{var['variant_id']}", build_geotech_component(entry["catalog_id"], component_id=f"c_{entry['catalog_id']}_{var['variant_id']}", variant_id=var["variant_id"])))
    for entry in list_structural_catalog()["items"]:
        for var in entry["variants"]:
            out.append(("structural", f"{entry['catalog_id']}::{var['variant_id']}", build_structural_component(catalog_id=entry["catalog_id"], component_id=f"c_{entry['catalog_id']}_{var['variant_id']}", variant_id=var["variant_id"])))
    for entry in list_arch_catalog()["items"]:
        vid = entry["variants"][0]["variant_id"]
        out.append(("arch", entry["catalog_id"], build_arch_component(catalog_id=entry["catalog_id"], component_id=f"c_{entry['catalog_id']}", variant_id=vid)))
    for entry in list_mep_catalog()["items"]:
        vid = entry["variants"][0]["variant_id"]
        out.append(("mep", entry["catalog_id"], build_mep_component(catalog_id=entry["catalog_id"], component_id=f"c_{entry['catalog_id']}", variant_id=vid)))
    for entry in build_transport_catalog()["items"]:
        out.append(("transport", entry["catalog_id"], _obj_from_template(entry, entry["variants"][0])))
    for entry in build_special_infra_catalog()["items"]:
        out.append(("special_infra", entry["catalog_id"], _obj_from_template(entry, entry["variants"][0])))
    for entry in build_temp_works_catalog()["items"]:
        for var in entry["variants"]:
            out.append(("temp_works", f"{entry['catalog_id']}::{var['variant_id']}", _obj_from_template(entry, var)))
    return out


def test_all_124_catalog_items_generate_finite_cad_meshes() -> None:
    samples = _build_sample_objects()
    assert len(samples) >= 124
    for domain, label, obj in samples:
        mesh_hi = build_cad_universal_mesh(obj, sections=16, detailed=True)
        assert mesh_hi is not None, f"Missing detailed CAD mesh for {domain}:{label}"
        assert len(mesh_hi.vertices) >= 4
        assert len(mesh_hi.faces) >= 4
        assert np.all(np.isfinite(mesh_hi.vertices))

        mesh_lo = build_cad_universal_mesh(obj, sections=10, detailed=False)
        assert mesh_lo is not None, f"Missing simplified CAD mesh for {domain}:{label}"
        assert len(mesh_lo.faces) >= 4
        assert np.all(np.isfinite(mesh_lo.vertices))


def test_iso_fastener_stress_and_structural_fillet_math() -> None:
    m20 = compute_fastener_stress_metrics(UniversalGeometryMeta(profile="hex_bolt", diameter_mm=20.0))
    assert math.isclose(m20["pitch_mm"], 2.5, abs_tol=1e-6)
    assert math.isclose(m20["tensile_stress_area_mm2"], 244.8, abs_tol=1.0)

    filleted = compute_structural_section_properties(
        UniversalGeometryMeta(
            profile="i_section",
            height_mm=300.0,
            flange_width_mm=150.0,
            web_thickness_mm=7.1,
            flange_thickness_mm=10.7,
            root_radius_mm=15.0,
        )
    )
    unfilleted = compute_structural_section_properties(
        UniversalGeometryMeta(
            profile="i_section",
            height_mm=300.0,
            flange_width_mm=150.0,
            web_thickness_mm=7.1,
            flange_thickness_mm=10.7,
            root_radius_mm=0.0,
        )
    )
    assert filleted["A_m2"] > unfilleted["A_m2"]
    assert filleted["J_m4"] > unfilleted["J_m4"]

    assert resolve_effective_profile("tapered_peb", "str_steel_peb_tapered", "CELLULAR-520") == "castellated_beam"
    assert resolve_effective_profile("generic_box", "tw.formwork.mivan_wall_panel", "mivan-wall-1200x2400") == "formwork_panel"
    assert compute_bar_cut_length_m(UniversalGeometryMeta(profile="rebar_bar", diameter_mm=16.0, length_mm=2000.0)) > 1.99
    _, _, _, mass_pipe = compute_hardware_volume_and_mass(
        UniversalGeometryMeta(profile="mep_pipe", nominal_dia_mm=150.0, wall_thickness_mm=7.1, length_mm=3000.0, flange_count=2),
        7850.0,
    )
    assert mass_pipe > 70.0


def test_glb_ifc_dxf_export_with_cad_precision_objects() -> None:
    spc_cat = build_special_infra_catalog()["items"]
    cooling = next(it for it in spc_cat if it["catalog_id"] == "si.ind.chimney_cooling_tower")
    objs = [
        build_hardware_component("hw.bolt.hsfg_hex", component_id="c_bolt", variant_id="M20x80-8.8"),
        build_structural_component(catalog_id="str_steel_peb_tapered", component_id="c_cast", variant_id="CELLULAR-520"),
        build_structural_component(catalog_id="str_steel_i_section", component_id="c_ismb", variant_id="ISMB-300"),
        build_detailing_component("det.rebar.spiral_helical", component_id="c_spiral", variant_id="H10-1200-s120"),
        _obj_from_template(cooling, cooling["variants"][0]),
    ]
    spec = {
        "schema_version": 2,
        "structure_type": "universal_precision_test",
        "objects": objs,
        "metadata": {"project_name": "Universal Precision QA"},
    }
    glb_bytes = generate_glb(spec)
    assert glb_bytes[:4] == b"glTF" and len(glb_bytes) > 5000

    ifc_doc = {
        "components": [
            {
                **o,
                "name": o.get("id", "Component"),
                "category": o.get("category", "structure"),
                "geometry": {"kind": o.get("kind", "box"), "size": o.get("size", [0.4, 0.4, 0.4])},
                "transform": {"position": o.get("center", [0.0, 0.0, 0.0]), "rotation_deg": o.get("rotation_deg", [0.0, 0.0, 0.0]), "scale": [1.0, 1.0, 1.0]},
            }
            for o in objs
        ],
        "metadata": {"project_name": "Universal Precision QA"},
    }
    ifc_bytes = generate_ifc(ifc_doc)
    ifc_txt = ifc_bytes.decode("utf-8")
    assert "IFCISHAPEPROFILEDEF" in ifc_txt
    assert "TensileStressAreaMm2" in ifc_txt
    assert "MomentOfInertiaYM4" in ifc_txt

    dxf_bytes = generate_dxf(spec, include_ga_sheet=False)
    dxf_txt = dxf_bytes.decode("utf-8")
    assert "3DFACE" in dxf_txt
    assert dxf_txt.strip().endswith("EOF")
