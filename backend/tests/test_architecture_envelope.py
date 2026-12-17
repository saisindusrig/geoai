"""Plan 05 Verification Tests: Architecture, Envelope, Vertical Transport & Parametric Coordination."""

from __future__ import annotations

import math

from fastapi.testclient import TestClient

from app.core.coverage_registry import build_coverage_registry
from app.main import app
from app.services.design.arch_catalog import build_arch_component, list_arch_catalog
from app.services.design.arch_generator import (
    CommercialOfficeSpec,
    ResidentialBuildingSpec,
    generate_commercial_office,
    generate_residential_building,
)
from app.services.design.arch_parametric import (
    audit_vertical_transport_and_egress,
    generate_architectural_schedules,
    sync_openings_and_wall_finishes,
    update_floor_heights_and_envelope,
)
from app.services.design.editable_model import calculate_revision_impact, document_to_geometry_spec
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _wrap_doc(components: list[dict]) -> dict:
    return {
        "schema_version": "1.0",
        "project_id": 5,
        "scenario_id": 5,
        "project_name": "Plan 05 Architectural Verification",
        "project_type": "building",
        "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 900.0, "heading_deg": 0.0},
        "components": [
            {
                "id": c["id"],
                "name": c["name"],
                "category": c["category"],
                "layer_group": c.get("layer") or c.get("layer_group") or c["category"],
                "material_family": c["universal"]["material"]["family"],
                "visible": True,
                "transform": c["transform"],
                "geometry": c.get("geometry") or {
                    "kind": "box",
                    "size": [
                        max(0.05, c["dimensions"]["width_m"]),
                        max(0.05, c["dimensions"]["height_m"]),
                        max(0.05, c["dimensions"]["length_m"]),
                    ],
                },
                "material": c["universal"]["visualization"]["appearance"],
                "quantity": {"unit": c["universal"]["quantities"]["unit"], "value": c["universal"]["quantities"]["area_m2"], "included": True},
                "metadata": c.get("metadata") or {},
                "universal": c["universal"],
            }
            for c in components
        ],
    }


def test_arch_catalog_and_coverage_registry():
    cat = list_arch_catalog()
    assert len(cat["families"]) == 5
    assert cat["count"] == 18
    profiles = {it["profile"] for it in cat["items"]}
    assert {
        "masonry_wall",
        "drywall_partition",
        "curtain_wall",
        "cladding_panel",
        "door_assembly",
        "window_assembly",
        "roof_assembly",
        "floor_finish",
        "railing_guard",
        "elevator_system",
        "fitout_module",
    }.issubset(profiles)

    reg = build_coverage_registry()
    c05 = [e for e in reg["entries"] if e.get("collection_number") == 5]
    assert len(c05) == 7
    assert all(e["implementation_status"] == "implemented_generator" for e in c05)


def test_generate_coordinated_residential_and_commercial_buildings():
    res = generate_residential_building(ResidentialBuildingSpec(assembly_id="res-1", floors=3, floor_height_m=3.2))
    assert res["building_type"] == "residential_building"
    sched = res["schedules"]
    assert sched["summary"]["total_doors"] >= 4
    assert sched["summary"]["total_windows"] >= 6
    assert sched["summary"]["total_floor_finish_sqm"] > 50.0
    assert sched["egress_audit"]["passed"] is True
    assert sched["egress_audit"]["ada_ramp_count"] == 1

    comm = generate_commercial_office(CommercialOfficeSpec(assembly_id="comm-1", floors=4, floor_height_m=3.8))
    c_sched = comm["schedules"]
    assert c_sched["egress_audit"]["passed"] is True
    assert c_sched["egress_audit"]["elevator_count"] >= 3  # 2 elevators + 1 escalator
    assert c_sched["egress_audit"]["fire_exit_door_count"] == 4
    assert c_sched["summary"]["total_net_wall_envelope_sqm"] > 200.0

    # Ensure walls/glazing are not double-counted as structural concrete
    doc = _wrap_doc(res["components"])
    impact = calculate_revision_impact(doc)
    assert impact["quantities"]["concrete_m3"] > 0
    assert impact["layer_quantities"]["roofing_sqm"] > 50.0


def test_parametric_openings_floor_height_resync_and_elevator_clearances():
    wall = build_arch_component(
        catalog_id="arch_masonry_cavity_wall",
        component_id="w-1",
        position_m=(3.0, 0.0, 1.5),
        dimension_overrides_mm={"length_mm": 6000.0, "height_mm": 3000.0},
        floor_index=0,
    )
    win = build_arch_component(
        catalog_id="arch_window_assembly",
        component_id="win-1",
        variant_id="WIN-SLIDE-1800X1400",
        position_m=(3.0, 0.0, 1.6),
        host_component_id="w-1",
        floor_index=0,
    )
    sync1 = sync_openings_and_wall_finishes([wall, win])
    assert sync1["updated_walls"] == 1
    assert sync1["hosted_opening_count"] == 1
    # 6*3 = 18.0 gross - 1.8*1.4 = 2.52 -> 15.48 m2 net
    assert math.isclose(wall["universal"]["geometry"]["net_area_m2"], 15.48, abs_tol=1e-3)

    # Widen window to 3.0m -> net wall must decrease by exactly (3.0 - 1.8) * 1.4 = 1.68 m2
    win["universal"]["geometry"]["opening_width_m"] = 3.0
    sync_openings_and_wall_finishes([wall, win])
    assert math.isclose(wall["universal"]["geometry"]["net_area_m2"], 13.80, abs_tol=1e-3)

    # Test floor height update redistributes commercial curtain wall transoms & shaft height
    comm = generate_commercial_office(CommercialOfficeSpec(assembly_id="comm-fh", floors=3, floor_height_m=3.6, include_structural_frame=False))
    doc = _wrap_doc(comm["components"])
    res_fh = update_floor_heights_and_envelope(doc, new_floor_height_m=4.8, old_floor_height_m=3.6)
    assert res_fh["updated_components"] >= 10
    cws = [c for c in doc["components"] if c["universal"]["geometry"]["profile"] == "curtain_wall"]
    assert all(math.isclose(c["dimensions"]["height_m"], 4.8, abs_tol=0.01) for c in cws)
    assert all(math.isclose(c["universal"]["geometry"]["transom_spacing_m"], 1.2, abs_tol=0.01) for c in cws)
    elev = next(c for c in doc["components"] if c["universal"]["geometry"]["profile"] == "elevator_system" and "ELEV" in c["universal"]["identity"]["variant"])
    # 3 floors * 4.8 + 4.8 headroom = 19.2 m
    assert math.isclose(elev["dimensions"]["height_m"], 19.2, abs_tol=0.05)

    # Check non-compliant elevator headroom flags explicit egress warning
    elev["universal"]["geometry"]["headroom_m"] = 3.2
    audit_fail = audit_vertical_transport_and_egress(doc["components"])
    assert audit_fail["passed"] is False
    assert any("headroom" in msg.lower() for msg in audit_fail["issues"])


def test_arch_glb_ifc_export_and_api_routes():
    res = generate_residential_building(ResidentialBuildingSpec(assembly_id="exp-res", floors=2, floor_height_m=3.2))
    comm = generate_commercial_office(CommercialOfficeSpec(assembly_id="exp-comm", floors=2, floor_height_m=3.8, include_structural_frame=False))
    doc = _wrap_doc(res["components"] + comm["components"])

    glb = generate_glb(document_to_geometry_spec(doc), quality="final")
    assert glb[:4] == b"glTF"
    assert len(glb) > 4000

    ifc_text = generate_ifc(doc).decode("utf-8")
    assert "IFCWALL" in ifc_text
    assert "IFCDOOR" in ifc_text
    assert "IFCWINDOW" in ifc_text
    assert "IFCCURTAINWALL" in ifc_text
    assert "NetAreaM2" in ifc_text
    assert "HeadroomM" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/arch")
    assert r_cat.status_code == 200
    assert r_cat.json()["count"] == 18

    r_gen = client.post("/api/catalog/arch/generate", json={"building_type": "residential", "spec": {"floors": 2}})
    assert r_gen.status_code == 200
    comps = r_gen.json()["components"]
    assert len(comps) > 15

    r_sch = client.post("/api/catalog/arch/schedules", json={"components": comps})
    assert r_sch.status_code == 200
    assert r_sch.json()["summary"]["total_doors"] >= 2

    r_fh = client.post("/api/catalog/arch/update-floor-height", json={"document": _wrap_doc(comps), "new_floor_height_m": 4.0})
    assert r_fh.status_code == 200
    assert r_fh.json()["updated_components"] >= 8
