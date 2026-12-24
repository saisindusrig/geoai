import json
from pathlib import Path
from scripts.export_stage1_contracts import outputs, render


def test_composition_export_is_deterministic_and_current():
    first=outputs()
    assert first==outputs()
    for path,content in first.items():
        assert path.read_text(encoding="utf-8")==content, f"Generated contract drift: {path}"
    schema=json.loads(next(v for k,v in first.items() if k.suffix==".json"))
    assert "composition" in schema["properties"]
    assert {"AssetProposal","PatchProposal","RelationshipInput","ObjectLineage"} <= schema["$defs"].keys()


def test_cad2d_commands_contract_export_and_schema_shapes():
    exported = outputs()
    cad_ts_path = next(p for p in exported if p.name == "cad2d-commands.ts")
    cad_json_path = next(p for p in exported if p.name == "cad2d-commands.schema.json")
    assert cad_ts_path.exists() and cad_json_path.exists()
    cad_ts = exported[cad_ts_path]
    assert "export type Cad2DContracts" in cad_ts
    assert "export type CadDocumentV1" in cad_ts
    assert "export type CadToolOpEnvelope" in cad_ts
    cad_schema = json.loads(exported[cad_json_path])
    assert {"document", "command_op", "tool_op_envelope", "sheet_spec", "constraint", "xref_spec"} <= set(cad_schema["properties"])

    assert render({}) == "unknown"
    assert render({"type": ["array", "null"], "items": {"type": "string"}}) == "(Array<string> | null)"
    assert render({"type": ["object", "null"], "additionalProperties": {"type": "number"}}) == "(Record<string, number> | null)"
    assert render({"type": "array", "prefixItems": [{"type": "number"}, {"type": "number"}, {"type": "string"}]}) == "[number, number, string]"
    assert render({"allOf": [{"$ref": "#/$defs/Base"}, {"type": "object", "properties": {"x": {"type": "number"}}}]}) == '(Base & {\n  "x"?: number;\n})'


def test_cross_hall_hardware_assemblies_zone_prefixed_ids_and_local_overrides():
    from app.domain.universal_component import (
        UniversalComponentProperties,
        adapt_legacy_universal_component,
    )
    from app.services.design.hardware_assemblies import (
        BoltedPlateAssemblySpec,
        generate_bolted_plate_assembly,
        regenerate_hardware_assemblies,
    )

    def _zone_prefix_assembly(zone_id: str, origin_m: tuple[float, float, float]) -> list[dict]:
        asm = generate_bolted_plate_assembly(
            BoltedPlateAssemblySpec(assembly_id="BP-SHARED", origin_m=origin_m)
        )
        prefix = f"{zone_id}__"
        comps = asm["components"]
        id_map = {c["id"]: f"{prefix}{c['id']}" for c in comps}
        for c in comps:
            c["id"] = id_map[c["id"]]
            c["universal"]["identity"]["component_id"] = c["id"]
            c["universal"]["identity"]["occurrence_id"] = c["id"]
            c["universal"]["identity"]["zone_id"] = zone_id
            c["metadata"]["mega_zone_id"] = zone_id
            if c.get("parent_id") in id_map:
                c["parent_id"] = id_map[c["parent_id"]]
            conns = c["universal"].get("connections") or {}
            if conns.get("host_component_id") in id_map:
                conns["host_component_id"] = id_map[conns["host_component_id"]]
            for constraint in conns.get("constraints") or []:
                if constraint.get("target_component_id") in id_map:
                    constraint["target_component_id"] = id_map[constraint["target_component_id"]]
            constr = c["universal"].get("construction") or {}
            if constr.get("parent_id") in id_map:
                constr["parent_id"] = id_map[constr["parent_id"]]
        return comps

    hall_a = _zone_prefix_assembly("hall_a", (0.0, 0.0, 0.0))
    hall_b = _zone_prefix_assembly("hall_b", (24.0, 0.0, 0.0))

    # Apply distinct local_overrides to plates and child fasteners across both halls
    hall_a[0]["metadata"]["local_overrides"] = {"name": "Hall A Custom Plate", "custom_note": "hall-a-plate"}
    hall_a[1]["metadata"]["local_overrides"] = {"locked": True, "custom_note": "hall-a-bolt-torque"}
    hall_b[0]["metadata"]["local_overrides"] = {"name": "Hall B Custom Plate", "custom_note": "hall-b-plate"}
    hall_b[1]["metadata"]["local_overrides"] = {"locked": True, "custom_note": "hall-b-bolt-torque"}

    regen = regenerate_hardware_assemblies({"components": [*hall_a, *hall_b]})
    comps = regen["components"]
    ids = [c["id"] for c in comps]

    # Zero duplicate component IDs across halls, and all IDs remain zone-prefixed
    assert len(ids) == len(set(ids))
    assert len(comps) == len(hall_a) + len(hall_b)
    assert "hall_a__BP-SHARED:plate" in ids
    assert "hall_b__BP-SHARED:plate" in ids
    assert "hall_a__BP-SHARED:bolt-r1c1" in ids
    assert "hall_b__BP-SHARED:bolt-r1c1" in ids

    by_id = {c["id"]: c for c in comps}
    assert by_id["hall_a__BP-SHARED:plate"]["name"] == "Hall A Custom Plate"
    assert by_id["hall_b__BP-SHARED:plate"]["name"] == "Hall B Custom Plate"
    assert by_id["hall_a__BP-SHARED:bolt-r1c1"]["locked"] is True
    assert by_id["hall_a__BP-SHARED:bolt-r1c1"]["universal"]["geometry"]["custom_note"] == "hall-a-bolt-torque"
    assert by_id["hall_b__BP-SHARED:bolt-r1c1"]["universal"]["geometry"]["custom_note"] == "hall-b-bolt-torque"
    assert by_id["hall_a__BP-SHARED:bolt-r1c1"]["parent_id"] == "hall_a__BP-SHARED:plate"
    assert by_id["hall_b__BP-SHARED:bolt-r1c1"]["parent_id"] == "hall_b__BP-SHARED:plate"

    # Verify legacy universal["ifc"] adapter normalizes cleanly into universal["bim"]
    legacy_ifc = {
        "identity": {"component_id": "shim-1", "catalog_id": "str_conn_baseplate", "family": "steel", "variant": "GROUT-BED-NS40"},
        "geometry": {"profile": "steel_plate", "width_mm": 510.0, "height_mm": 510.0, "thickness_mm": 25.0},
        "ifc": {"entity": "IFCDISCRETEACCESSORY", "predefined_type": "SHIM"},
    }
    adapted = adapt_legacy_universal_component(legacy_ifc)
    validated = UniversalComponentProperties.model_validate(adapted)
    assert validated.bim.ifc_entity == "IFCDISCRETEACCESSORY"
    assert validated.bim.ifc_predefined_type == "SHIM"
