"""Tests for Plan 01 §1.2-1.4 Universal Hardware Library, Assemblies, Export & Persistence."""

from fastapi.testclient import TestClient

from app.main import app
from app.services.design.editable_model import (
    apply_component_patch,
    calculate_revision_impact,
    document_to_geometry_spec,
    geometry_spec_to_document,
    validate_document,
)
from app.services.design.hardware_assemblies import (
    BoltedPlateAssemblySpec,
    HardwareArraySpec,
    generate_bolted_plate_assembly,
    generate_hardware_array,
    regenerate_hardware_assemblies,
    replace_component_variant,
)
from app.services.design.hardware_catalog import (
    HARDWARE_FAMILIES,
    build_hardware_component,
    build_hardware_catalog,
)
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def test_all_seven_hardware_families_present_and_valid():
    catalog = build_hardware_catalog()
    families = {item["family"] for item in catalog}
    assert {f["id"] for f in HARDWARE_FAMILIES}.issubset(families)
    assert len(catalog) == 23
    for item in catalog:
        assert len(item["variants"]) >= 3
        assert item["standards"]


def test_bolted_plate_assembly_manual_edit_save_reopen_and_regenerate():
    import json
    from types import SimpleNamespace

    # 1. Generate a complete 2x2 bolted plate assembly (Plate + 4 Bolts + 8 Washers + 4 Nuts = 17 parts)
    spec = BoltedPlateAssemblySpec(
        assembly_id="asm-test-01",
        plate_variant_id="300x300x16-2x2",
        bolt_variant_id="M20x70-10.9",
        origin_m=(2.0, 3.0, 1.5),
    )
    gen = generate_bolted_plate_assembly(spec)
    assert gen["summary"]["counts"] == {"plate": 1, "bolt": 4, "washer": 8, "nut": 4}
    assert gen["summary"]["total_components"] == 17
    assert gen["summary"]["total_mass_kg"] > 10.0

    doc = {
        "schema_version": 1,
        "project_id": 101,
        "scenario_id": 202,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": gen["components"],
        "metadata": {"source": "manual_edit", "frame": "local_enu_meters"},
    }
    assert validate_document(doc, project_id=101, scenario_id=202, project_type="building") == []

    # 2. Manually modify plate width & position (recording custom source provenance)
    plate = doc["components"][0]
    doc = apply_component_patch(
        doc,
        [
            {
                "component_id": plate["id"],
                "changes": {
                    "transform": {"position": [5.0, 6.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "universal": {
                        **plate["universal"],
                        "geometry": {
                            **plate["universal"]["geometry"],
                            "width_mm": 350.0,
                            "dimension_source": "custom",
                            "modified_from_variant": "300x300x16-2x2",
                        },
                    },
                },
            }
        ],
    )
    assert validate_document(doc, project_id=101, scenario_id=202, project_type="building") == []

    # 3. Round-trip through JSON save/reopen AND geometry_spec conversion preserving identities
    reopened_saved = json.loads(json.dumps(doc))
    assert validate_document(reopened_saved, project_id=101, scenario_id=202, project_type="building") == []
    geom_spec = document_to_geometry_spec(reopened_saved)
    proj_ns = SimpleNamespace(id=101, project_type="building", origin_lng=77.59, center_lng=77.59, origin_lat=12.97, center_lat=12.97, offset_h_m=0.0)
    scen_ns = SimpleNamespace(id=202, input_parameters_json={})
    reopened = geometry_spec_to_document(proj_ns, scen_ns, geom_spec)
    assert len(reopened["components"]) == 17
    assert reopened["components"][0]["id"] == "asm-test-01:plate"
    assert reopened["components"][0]["universal"]["geometry"]["dimension_source"] == "custom"

    # 4. Regenerate assembly after plate edit — stable component IDs, updated bolt coordinates & bumped revision
    regen = regenerate_hardware_assemblies(reopened)
    assert [c["id"] for c in regen["components"]] == [c["id"] for c in gen["components"]]
    assert regen["components"][0]["universal"]["identity"]["revision"] == 2
    first_bolt = next(c for c in regen["components"] if c["id"] == "asm-test-01:bolt-r1c1")
    assert 4.5 < first_bolt["transform"]["position"][0] < 5.0
    assert validate_document(regen, project_id=101, scenario_id=202, project_type="building") == []

    # 5. Verify exact revision impact hardware count & mass summary
    impact = calculate_revision_impact(regen)
    assert impact["layer_quantities"]["hardware_count"] == 17  # plate + 4 bolts + 8 washers + 4 nuts
    assert impact["layer_quantities"]["hardware_mass_kg"] > 10.0
    assert impact["hardware_summary"]["total_count"] == 17
    assert impact["quantities"]["steel_kg"] > 10.0


def test_custom_dimensions_and_variant_replacement_and_array():
    custom_bolt = build_hardware_component(
        "hw.bolt.hsfg_hex",
        component_id="bolt-custom-1",
        variant_id="M20x70-10.9",
        custom_dimensions={"length_mm": 95.0, "diameter_mm": 22.0},
        custom_note="Field replacement longer shank",
    )
    assert custom_bolt["universal"]["geometry"]["dimension_source"] == "custom"
    assert custom_bolt["universal"]["geometry"]["modified_from_variant"] == "M20x70-10.9"
    assert custom_bolt["universal"]["engineering"]["source_type"] == "custom"
    assert custom_bolt["universal"]["engineering"]["engineering_status"] == "custom_dimension_unverified"

    replaced = replace_component_variant(custom_bolt, new_variant_id="M24x90-10.9")
    assert replaced["id"] == "bolt-custom-1"
    assert replaced["universal"]["identity"]["variant"] == "M24x90-10.9"
    assert replaced["universal"]["identity"]["revision"] == 2
    assert replaced["universal"]["geometry"]["dimension_source"] == "standard_catalog"

    arr = generate_hardware_array(
        HardwareArraySpec(
            array_id="arr-studs",
            catalog_id="hw.stud.shear_nelson",
            variant_id="19x125",
            rows=2,
            cols=3,
            spacing_x_m=0.2,
            spacing_y_m=0.15,
        )
    )
    assert len(arr) == 6
    assert len({c["id"] for c in arr}) == 6


def test_glb_and_ifc_export_include_universal_hardware_metadata():
    gen = generate_bolted_plate_assembly(BoltedPlateAssemblySpec(assembly_id="asm-exp"))
    doc = {
        "schema_version": "1.0",
        "project_id": 55,
        "scenario_id": 66,
        "project_name": "Export Joint",
        "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": gen["components"],
        "metadata": {},
    }
    geom_spec = document_to_geometry_spec(doc)
    glb = generate_glb(geom_spec, quality="final")
    assert glb[:4] == b"glTF"
    assert len(glb) > 2000

    ifc_text = generate_ifc(doc).decode("utf-8")
    assert "Pset_StruvoCivil_UniversalComponent" in ifc_text
    assert "IFCMECHANICALFASTENER" in ifc_text
    assert "IFCPLATE" in ifc_text
    assert "hw.bolt.hsfg_hex" in ifc_text


def test_hardware_catalog_api_routes():
    client = TestClient(app)
    resp = client.get("/api/catalog/hardware", params={"family": "bolts_studs"})
    assert resp.status_code == 200
    assert len(resp.json()["items"]) >= 5

    asm_resp = client.post(
        "/api/catalog/hardware/bolted-plate-assembly",
        json={"assembly_id": "asm-api", "plate_variant_id": "300x300x16-2x2", "bolt_variant_id": "M20x70-10.9"},
    )
    assert asm_resp.status_code == 200
    assert asm_resp.json()["summary"]["total_components"] == 17
