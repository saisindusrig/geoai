"""End-to-end 6-layer parity verification for all 25 new LOD 350–400 SKUs across 7 domains.

Verifies every new SKU through:
  1. Universal Component Library registration & search (`search_universal_component_library`, `is_registered_catalog_id`)
  2. Instantiation (`instantiate_universal_components`) with non-null `identity`
  3. Native STEP / OCP B-rep solid evaluation (`catalog_worker.evaluate` -> `mesh_volume_error <= 0.005`) & `export_step`
  4. Strict glTF v2 GLB binary mesh export (`generate_glb(..., strict=True)`)
  5. IFC4X3 STEP export (`generate_ifc(..., schema="IFC4X3")`) with domain-accurate IFC entity types
  6. Pre-Save BIM QA Gate (`enforce_pre_save_bim_qa`, `strict_catalog_identity=True`)
"""

from __future__ import annotations

import pytest

from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.catalog_cad import export_step, recipe_for
from app.services.design.catalog_identity import is_registered_catalog_id
from app.services.design.catalog_worker import evaluate
from app.services.design.editable_model import document_to_geometry_spec
from app.services.design.universal_library_bridge import (
    instantiate_universal_components,
    search_universal_component_library,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc

NEW_LOD350_SKUS: tuple[tuple[str, str, str, str], ...] = (
    # 1. Bridges (pot bearing, finger joint, light mast, thrie-beam/pedestrian rail)
    ("tr.bridge.pot_bearing", "POT-FIXED-3000KN", "bridge", "IFCBEARING"),
    ("tr.bridge.modular_finger_joint", "FINGER-160MM-12M", "bridge", "IFCCIVILELEMENT"),
    ("tr.bridge.twin_arm_light_mast", "MAST-TWIN-12M", "bridge", "IFCLIGHTFIXTURE"),
    ("tr.bridge.thrie_pedestrian_rail", "THRIE-BEAM-BRIDGE-4M", "bridge", "IFCRAILING"),
    # 2. Rail, Tunnel & Aviation
    ("tr.rail.turnout_frog", "TURNOUT-1IN12-60E1", "railway", "IFCTRACKELEMENT"),
    ("tr.tunnel.jet_fan_assembly", "JETFAN-DN1120-37KW", "tunnel", "IFCFAN"),
    ("tr.aviation.aerobridge", "PBB-TELESCOPIC-28M", "aviation", "IFCTRANSPORTELEMENT"),
    ("tr.aviation.papi_ils_mast", "PAPI-4UNIT-BAR", "aviation", "IFCSIGN"),
    # 3. Collection 9 Conveying (Elevator, Escalator, EOT Bridge Crane)
    ("arch.conv.traction_elevator", "ELEV-MRL-13P-1000KG", "building", "IFCTRANSPORTELEMENT"),
    ("arch.conv.escalator_truss", "ESC-30DEG-1000MM-4.5M", "building", "IFCTRANSPORTELEMENT"),
    ("si.ind.eot_bridge_crane", "EOT-DG-20T-18M", "industrial", "IFCTRANSPORTELEMENT"),
    # 4. Hydraulic Gates
    ("si.hyd.radial_tainter_gate", "TAINTER-12X10M", "dams_hydraulic", "IFCVALVE"),
    ("si.hyd.vertical_lift_gate", "SLUICE-LIFT-6X8M", "dams_hydraulic", "IFCVALVE"),
    # 5. Marine Fenders & Bollards
    ("si.mar.cone_fender", "CONE-SCN1200-UHMW", "marine", "IFCMARINEPART"),
    ("si.mar.mooring_bollard", "BOLLARD-THEAD-100T", "marine", "IFCMARINEPART"),
    # 6. Granular Arch Hardware & MEP Valves / Fixtures
    ("arch.hw.mortise_closer_hinge", "HARDWARE-CLOSER-EN4", "building", "IFCDISCRETEACCESSORY"),
    ("mep.hvac.vav_diffuser", "DIFFUSER-VAV-600X600", "building", "IFCAIRTERMINAL"),
    ("mep.plumb.gate_check_valve", "VALVE-GATE-DN150-PN16", "building", "IFCVALVE"),
    ("mep.fire.sprinkler_hydrant", "SPRINKLER-PENDANT-K80", "building", "IFCFIRESUPPRESSIONTERMINAL"),
    ("mep.elec.busbar_riser", "BUSBAR-AL-1600A-3M", "building", "IFCCABLECARRIERSEGMENT"),
    # 7. Collection 10-11 SHM / BMS & Exterior Siteworks
    ("mep.shm.sensor_station", "SHM-TILT-ACCEL-NODE", "bridge", "IFCSENSOR"),
    ("arch.site.hydraulic_bollard", "BOLLARD-HYD-K12-275", "building", "IFCFURNISHINGELEMENT"),
    ("arch.site.boom_barrier", "BARRIER-BOOM-6M", "road", "IFCACTUATOR"),
    ("arch.site.street_luminaire", "LUMINAIRE-SOLAR-8M", "road", "IFCLIGHTFIXTURE"),
    ("arch.site.catch_basin_manhole", "MANHOLE-RCC-1200", "road", "IFCDISTRIBUTIONCHAMBERELEMENT"),
)


@pytest.mark.parametrize("catalog_id,variant_id,sys_type,expected_ifc", NEW_LOD350_SKUS)
def test_lod350_sku_full_6_layer_parity(catalog_id, variant_id, sys_type, expected_ifc):
    assert is_registered_catalog_id(catalog_id), f"{catalog_id} not registered"
    sr = search_universal_component_library(query=catalog_id, domain="all", limit=10)
    assert any(it["catalog_id"] == catalog_id for it in sr["items"]), f"{catalog_id} missing from search"

    _dom, _var, comps = instantiate_universal_components(
        catalog_id=catalog_id,
        variant_id=variant_id,
        position_m=(0.0, 0.0, 0.0),
    )
    assert len(comps) == 1
    comp = comps[0]
    assert isinstance(comp.get("identity"), dict) and comp["identity"].get("catalog_id") == catalog_id

    # 1. Native OCP B-Rep + STEP AP242 parity
    recipe = recipe_for(comp)
    native = evaluate(recipe, "detailed")
    assert native["volume_m3"] > 0
    assert native["surface_area_m2"] > 0
    assert native["mesh_volume_error"] <= 0.005

    doc = {
        "project_id": 999,
        "system": sys_type,
        "project_type": sys_type,
        "metadata": {"ifc_schema": "IFC4X3"},
        "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 920.0},
        "components": [comp],
    }
    step_bytes = export_step(doc)
    assert b"ISO-10303-21;" in step_bytes

    # 2. Strict glTF v2 GLB export parity
    gspec = document_to_geometry_spec(doc)
    glb_bytes = generate_glb(gspec, quality="final", strict=True)
    assert glb_bytes[:4] == b"glTF"
    assert len(glb_bytes) > 500

    # 3. IFC4X3 STEP export parity
    ifc_bytes = generate_ifc(doc, schema="IFC4X3")
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    assert "IFC4X3" in ifc_text
    assert expected_ifc in ifc_text, f"Expected {expected_ifc} in IFC output for {catalog_id}"

    # 4. Pre-Save BIM QA Gate (strict identity + zero internal rebar/clash/catalog errors;
    #    isolated standalone fixture skips multi-component load-path connectivity check)
    qa = enforce_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=False,
    )
    assert qa["passed"] is True
