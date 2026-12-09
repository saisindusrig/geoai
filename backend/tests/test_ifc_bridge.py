"""Tests for 5-tier IFC4 STEP export and external IFC-to-GLB import round-trip."""

from __future__ import annotations

import base64

from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_to_glb


def _sample_five_tier_document() -> dict:
    return {
        "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 920.0, "heading_deg": 0.0},
        "components": [
            {
                "id": "pile-1",
                "name": "Bored Pile P1",
                "category": "piles",
                "structural_tier": "subsurface_foundation",
                "material_family": "concrete",
                "geometry": {"kind": "cylinder", "start": [0, 0, -12], "end": [0, 0, 0], "radius_m": 0.6},
                "transform": {"position": [0, 0, -6]},
                "visible": True,
            },
            {
                "id": "pier-1",
                "name": "Pier Column C1",
                "category": "columns",
                "structural_tier": "primary_structural_core",
                "material_family": "concrete",
                "geometry": {"kind": "box", "size": [1.8, 1.8, 8.0]},
                "transform": {"position": [0, 0, 4]},
                "visible": True,
            },
            {
                "id": "rebar-1",
                "name": "Pier Rebar Cage",
                "category": "rebar_cages",
                "structural_tier": "internal_structural_detail",
                "material_family": "rebar",
                "geometry": {"kind": "cylinder", "start": [0, 0, 0], "end": [0, 0, 8], "radius_m": 0.7},
                "transform": {"position": [0, 0, 4]},
                "visible": True,
            },
            {
                "id": "deck-1",
                "name": "Bridge Deck Span 1",
                "category": "deck",
                "structural_tier": "decks_slabs",
                "material_family": "concrete",
                "geometry": {"kind": "box", "size": [30.0, 12.0, 1.2]},
                "transform": {"position": [0, 0, 8.6]},
                "visible": True,
            },
            {
                "id": "railing-1",
                "name": "Crash Barrier",
                "category": "railings",
                "structural_tier": "outer_envelope_finishes",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [30.0, 0.4, 1.1]},
                "transform": {"position": [0, 5.8, 9.75]},
                "visible": True,
            },
        ],
    }


def test_ifc4_export_contains_header_georeference_and_all_five_tiers():
    doc = _sample_five_tier_document()
    ifc_bytes = generate_ifc(doc, project_name="Kaveri Bridge", revision_id=42)
    text = ifc_bytes.decode("utf-8")

    assert text.startswith("ISO-10303-21;")
    assert "FILE_SCHEMA(('IFC4'));" in text
    assert text.strip().endswith("END-ISO-10303-21;")

    # Real WGS84 IfcSite coordinates (12.9716 N, 77.5946 E, 920.0 m)
    assert "IFCSITE(" in text
    assert "(12,58,17," in text
    assert "(77,35,40," in text
    assert "920.000" in text

    # Preliminary disclaimer in IfcProject
    assert "IFCPROJECT(" in text
    assert "Preliminary" in text

    # All 5 canonical spatial zones + mapped IFC4 entities + quantity psets
    assert "Subsurface & Foundation" in text
    assert "Primary Structural Core" in text
    assert "Internal Structural Detail" in text
    assert "Decks & Slabs" in text
    assert "Outer Envelope & Civil Finishes" in text

    for entity in ("IFCPILE(", "IFCCOLUMN(", "IFCREINFORCINGBAR(", "IFCSLAB(", "IFCRAILING("):
        assert entity in text
    assert "StruvoCivil_TierProperties" in text
    assert "Pset_QuantityTakeOff" in text


def test_ifc_import_round_trip_produces_valid_glb_and_metadata():
    doc = _sample_five_tier_document()
    ifc_bytes = generate_ifc(doc, project_name="Kaveri Bridge", revision_id=42)
    imported = parse_ifc_to_glb(ifc_bytes, filename="kaveri_bridge.ifc")

    assert imported["filename"] == "kaveri_bridge.ifc"
    assert imported["element_count"] == 5
    types = {el["ifcType"] for el in imported["elements"]}
    assert {"IFCPILE", "IFCCOLUMN", "IFCREINFORCINGBAR", "IFCSLAB", "IFCRAILING"} == types

    # Verify StruvoCivil_TierProperties survived round-trip
    deck_el = next(el for el in imported["elements"] if el["ifcType"] == "IFCSLAB")
    assert deck_el["properties"]["structural_tier"] == "decks_slabs"
    assert deck_el["properties"]["material_family"] == "concrete"

    # Verify GLB binary magic header ('glTF')
    assert imported["glb_data_url"].startswith("data:model/gltf-binary;base64,")
    raw_glb = base64.b64decode(imported["glb_data_url"].split(",", 1)[1])
    assert raw_glb[:4] == b"glTF"
