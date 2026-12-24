"""Native acceptance tests. Exercise all catalog data, even rarely placed variants."""

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest

from app.domain.universal_component import UniversalGeometryMeta, compute_structural_section_properties
from app.services.design.catalog_cad import (
    export_step,
    native_results,
    recipe_for,
    recipe_key,
    resolved_document,
    sync_host_geometry,
)
from app.services.design.catalog_worker import evaluate
from app.services.design.hardware_catalog import build_hardware_component
from app.services.design.structural_catalog import build_structural_component
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)
from app.services.exports.ifc_export import generate_ifc


def sample():
    return dict(
        project_id=10,
        components=[
            build_hardware_component(
                "hw.plate.structural", component_id="plate", variant_id="400x400x20-3x2", position_m=(1, 2, 3)
            ),
            build_hardware_component(
                "hw.bolt.hsfg_hex", component_id="bolt", variant_id="M20x80-10.9", position_m=(1.12, 2.12, 3)
            ),
            build_structural_component(
                catalog_id="str_steel_i_section",
                component_id="beam",
                variant_id="ISMB-300",
                position_m=(0, 0, 1),
                rotation_deg=(0, 90, 20),
            ),
        ],
    )


def assert_valid(recipe):
    result = evaluate(recipe, "detailed")
    assert result["volume_m3"] > 0
    assert result["surface_area_m2"] > 0
    assert result["hash"] == recipe_key(recipe)
    assert result["mesh_volume_error"] <= 0.005
    assert result["mesh"]["units"] == "m"
    assert result["mesh"]["triangles"]
    assert all(math.isfinite(v) for v in result["centroid_m"] + result["bounds_m"])


def catalogs():
    root = Path(__file__).resolve().parents[1] / "app" / "core"
    return sorted(p for p in root.glob("*catalog.json") if "master" not in p.name)


@pytest.mark.parametrize("path", catalogs(), ids=lambda p: p.stem)
def test_catalog_solids(path):
    assert len(catalogs()) == 9
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    assert items
    for item in items:
        for variant in item["variants"]:
            geometry = {"profile": item["profile"]}
            geometry.update(
                {
                    key: value
                    for key, value in variant.get("geometry", variant).items()
                    if key in UniversalGeometryMeta.model_fields and value is not None
                }
            )
            identity = {"catalog_id": item["catalog_id"], "variant": variant["variant_id"]}
            component = {"universal": {"geometry": geometry, "identity": identity}}
            try:
                assert_valid(recipe_for(component))
            except Exception as exc:
                pytest.fail(f"{identity}: {exc}")


def test_all_master_structure_defaults():
    entries = build_master_structure_catalog()["items"]
    assert len(entries) >= 476
    checked = set()
    for entry in entries:
        components = generate_master_structure(entry["registry_id"])["components"]
        assert components
        sync_host_geometry(components)
        for c in components:
            recipe = recipe_for(c)
            key = recipe_key(recipe)
            if key not in checked:
                try:
                    assert_valid(recipe)
                except Exception as exc:
                    pytest.fail(f"{entry['registry_id']} {c['id']}: {exc}")
                checked.add(key)


def test_plate_bores_scale_section_and_rejection():
    doc = sample()
    plate, _, beam = doc["components"]
    plate["transform"]["scale"] = [2, 1, 1.5]
    before = deepcopy(doc)
    resolved = resolved_document(doc)
    assert doc == before
    u = resolved["components"][0]["universal"]
    radius = u["geometry"]["hole_dia_mm"] / 2000
    volume = 3 * (0.4 * 0.4 - 6 * math.pi * radius**2) * 0.02
    assert u["cad"]["volume_m3"] == pytest.approx(volume, rel=1e-7)
    assert u["quantities"]["mass_kg"] == pytest.approx(volume * u["material"]["density_kg_m3"])
    assert len(u["cad"]["anchors"]) == 12
    analytical = compute_structural_section_properties(
        UniversalGeometryMeta.model_validate(beam["universal"]["geometry"])
    )
    section = resolved["components"][2]["universal"]["cad"]["section"]
    for key, name, accuracy in [
        ("A_m2", "area_m2", 5e-8),
        ("Iy_m4", "iy_m4", 5e-10),
        ("Iz_m4", "iz_m4", 5e-10),
    ]:
        assert section[name] == pytest.approx(analytical[key], abs=accuracy)
    plate["universal"]["geometry"]["pitch_y_mm"] = 250
    with pytest.raises(ValueError, match="plate.*edge"):
        resolved_document(doc)


def test_step_native_round_trip(tmp_path):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    doc = sample()
    parts = native_results(doc["components"])
    path = tmp_path / "components.step"
    content = export_step(doc)
    assert b"AP242" in content and b"MANIFOLD_SOLID_BREP" in content
    assert b"CYLINDRICAL_SURFACE" in content
    path.write_bytes(content)
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    assert reader.TransferRoots() > 0
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(reader.OneShape(), props, 1e-7)
    volume = sum(p["volume_m3"] for p in parts)
    assert props.Mass() * 1e-9 == pytest.approx(volume, rel=1e-5)
    expected = sum(c["transform"]["position"][0] * p["volume_m3"] for c, p in zip(doc["components"], parts))
    assert props.CentreOfMass().X() / 1000 == pytest.approx(expected / volume, abs=0.0001)


def test_ifc4_express_and_round_trip(tmp_path):
    import subprocess
    import sys
    from app.services.exports.ifc_import import parse_ifc_to_glb

    document = sample()
    other = deepcopy(document["components"][0])
    other["id"] = "repeated-plate"
    other["universal"]["identity"]["component_id"] = other["id"]
    other["transform"]["position"] = [2, 3, 4]
    document["components"].append(other)
    data = generate_ifc(document, revision_id=12)
    path = tmp_path / "components.ifc"
    path.write_bytes(data)
    assert b"IFC4" in data and b"IFCTRIANGULATEDFACESET" in data and b"IFCISHAPEPROFILEDEF" in data
    assert parse_ifc_to_glb(data)
    # Avoid loading two independent OCCT builds into the same process.
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import ifcopenshell.validate
model = ifcopenshell.open(sys.argv[1])
log = ifcopenshell.validate.json_logger()
ifcopenshell.validate.validate(model,log,express_rules=True)
assert not log.statements, log.statements[:2]
assert len(model.by_type('IfcElementQuantity')) == 4
assert len(model.by_type('IfcRelAssociatesMaterial')) == 4
assert model.by_type("IfcProject")[0].Description == "Revision 12"
""",
            str(path),
        ],
        check=True,
    )


def test_strict_universal_component_legacy_adapter_and_hardware_zone_keying():
    from pydantic import ValidationError
    from app.domain.universal_component import (
        UniversalBim,
        UniversalComponentProperties,
        UniversalIdentity,
        adapt_legacy_universal_component,
        validate_universal_block,
    )
    from app.services.design.editable_model import (
        document_to_geometry_spec,
        normalize_historical_document,
        validate_document,
    )
    from app.services.design.hardware_assemblies import (
        BoltedPlateAssemblySpec,
        generate_bolted_plate_assembly,
        regenerate_hardware_assemblies,
    )

    ident = UniversalIdentity(component_id="col-1", catalog_id="str_steel_i_section", family="steel_structural", variant="ISMB-300")
    assert ident.occurrence_id == "col-1"
    assert ident.type_id == "str_steel_i_section:ISMB-300"
    assert ident.zone_id == "default"
    assert UniversalBim().achieved_lod == 200

    legacy_universal = {
        "identity": {"component_id": "legacy-1", "catalog_id": "str_steel_i_section", "family": "steel", "variant": "ISMB-300"},
        "geometry": {"profile": "i_section", "dimensions_mm": {"h": 300.0, "b": 140.0, "tw": 7.5, "tf": 12.4, "length": 4000.0}, "depth_mm": 300.0},
        "placement": {"position_m": [0.0, 0.0, 2.0], "storey": "L1", "parent_id": "pier-1"},
        "connections": {"parent_id": "pier-1"},
        "engineering": {"design_code": "IS 800:2007", "utilization_ratio": 0.72, "assumed_geotech_default": True},
        "bim": {"ifc_entity": "IfcBeam", "lod": 350, "crs": "EPSG:32643", "usibd_loa": "LOA30", "gcp_rmse_m": 0.012},
        "visualization": {"color": "#38bdf8"},
        "construction": {"phase": "superstructure"},
    }
    with pytest.raises(ValidationError):
        UniversalComponentProperties.model_validate(legacy_universal)

    with pytest.raises(ValidationError):
        UniversalComponentProperties.model_validate({
            "identity": {"component_id": "nan-1", "catalog_id": "str_steel_i_section", "family": "steel", "variant": "ISMB-300"},
            "geometry": {"profile": "i_section", "length_mm": float("nan")},
        })

    adapted = adapt_legacy_universal_component(legacy_universal)
    validated = UniversalComponentProperties.model_validate(adapted)
    assert validated.geometry.height_mm == 300.0
    assert validated.geometry.crs == "EPSG:32643"
    assert validated.bim.requested_lod == 350 and validated.bim.achieved_lod == 350
    assert validated.bim.properties["usibd_loa"] == "LOA30"
    assert validated.bim.properties["gcp_rmse_m"] == 0.012
    assert validated.bim.properties["storey"] == "L1"
    assert validated.bim.properties["CodeUtilizationRatio"] == 0.72
    assert validated.connections.host_component_id == "pier-1"
    assert validated.construction.parent_id == "pier-1"
    assert validated.construction.installation_stage == "superstructure"
    assert "IS 800:2007" in validated.engineering.standards
    assert "SOIL_BEARING_CAPACITY" in validated.engineering.missing_evidence
    assert validated.visualization.appearance["color"] == "#38bdf8"

    legacy_doc = {
        "schema_version": 1,
        "project_id": 1,
        "scenario_id": 2,
        "project_type": "building",
        "components": [
            {
                "id": "legacy-1",
                "name": "Legacy Beam",
                "category": "beams",
                "geometry": {"kind": "box", "size": [4.0, 0.2, 0.3]},
                "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "material": {"name": "Steel", "color": "#38bdf8"},
                "universal": legacy_universal,
            }
        ],
    }
    assert validate_document(legacy_doc, project_id=1, scenario_id=2, project_type="building")
    assert validate_universal_block(legacy_universal, legacy_read=True) == []
    normalized_doc = normalize_historical_document(legacy_doc)
    assert validate_document(normalized_doc, project_id=1, scenario_id=2, project_type="building") == []
    spec = document_to_geometry_spec(legacy_doc)
    assert UniversalComponentProperties.model_validate(spec["objects"][0]["universal"]).bim.properties["storey"] == "L1"

    # Hardware assemblies: zone_id isolation + local_overrides preservation
    asm_a = generate_bolted_plate_assembly(BoltedPlateAssemblySpec(assembly_id="asm-shared", origin_m=(0.0, 0.0, 0.0)))
    asm_b = generate_bolted_plate_assembly(BoltedPlateAssemblySpec(assembly_id="asm-shared", origin_m=(10.0, 0.0, 0.0)))
    for item in asm_a["components"]:
        item["metadata"]["mega_zone_id"] = "zone_a"
        item["universal"]["identity"]["zone_id"] = "zone_a"
    for item in asm_b["components"]:
        item["metadata"]["mega_zone_id"] = "zone_b"
        item["universal"]["identity"]["zone_id"] = "zone_b"
    asm_a["components"][1]["metadata"]["local_overrides"] = {"locked": True, "custom_note": "torque-checked"}
    asm_b["components"][0]["transform"]["position"] = [12.0, 0.0, 0.0]

    regen = regenerate_hardware_assemblies({"components": [*asm_a["components"], *asm_b["components"]]})
    zone_a_bolts = [c for c in regen["components"] if c["metadata"].get("mega_zone_id") == "zone_a" and c["id"] == "asm-shared:bolt-r1c1"]
    zone_b_plates = [c for c in regen["components"] if c["metadata"].get("mega_zone_id") == "zone_b" and c["id"] == "asm-shared:plate"]
    assert len(zone_a_bolts) == 1 and zone_a_bolts[0]["locked"] is True
    assert zone_a_bolts[0]["universal"]["geometry"]["custom_note"] == "torque-checked"
    assert len(zone_b_plates) == 1 and zone_b_plates[0]["transform"]["position"][0] == 12.0
