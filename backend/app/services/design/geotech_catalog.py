"""Terrain, Geotechnical & Foundation Universal Catalog (Plan 03 §3.1-3.4).

Covers Collection 3 (COMP-C03-001 through COMP-C03-004):
  - Georeferenced terrain surfaces, soil/rock strata cutaway blocks, groundwater & excavations
  - Shallow foundations: isolated (flat/stepped/sloped), combined, strap, strip, raft, ring, grillage
  - Deep foundations: driven/bored/helical/micropiles, caissons/wells, pile caps, diaphragm/secant walls
  - Retaining & ground improvement: gravity, cantilever, counterfort, MSE, gabion, sheet-pile, drains
"""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
    resolve_effective_profile,
)

GEOTECH_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "terrain_earthworks", "label": "Terrain, Strata & Earthworks", "discipline": "GEO"},
    {"id": "shallow_foundations", "label": "Shallow Foundations", "discipline": "GEO"},
    {"id": "deep_foundations", "label": "Deep Foundations & Caissons", "discipline": "GEO"},
    {"id": "retaining_ground_improvement", "label": "Retaining & Ground Improvement", "discipline": "GEO"},
)


def _gv(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    d: float | None = None,
    length: float | None = None,
    od: float | None = None,
    id_mm: float | None = None,
    tw: float | None = None,
    th: float | None = None,
    stem_t: float | None = None,
    embed: float | None = None,
    soil_type: str | None = None,
    grade: str = "M30 Concrete",
    yield_mpa: float | None = 30.0,
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "diameter_mm": d,
        "length_mm": length,
        "outer_diameter_mm": od,
        "inner_diameter_mm": id_mm,
        "top_width_mm": tw,
        "top_height_mm": th,
        "stem_thickness_mm": stem_t,
        "embedment_m": embed,
        "stratum_soil_type": soil_type,
        "grade": grade,
        "yield_strength_mpa": yield_mpa,
    }


def _gentry(
    catalog_id: str,
    name: str,
    family: str,
    profile: str,
    standards: list[str],
    variants: list[dict[str, Any]],
    *,
    material_id: str = "concrete-m30",
    material_family: str = "concrete",
    material_standard: str = "IS 456 / ACI 318",
    density: float = 2450.0,
    finish: str = "Cast-in-place substructure concrete",
    color: str = "#8C9AAB",
    roughness: float = 0.85,
    metalness: float = 0.0,
    ifc_entity: str = "IfcFooting",
    ifc_predefined_type: str = "PAD_FOOTING",
    uniformat_code: str = "A1010",
    uniclass_code: str = "Ss_20_05",
    layer: str = "footings",
    structural_tier: str = "subsurface_foundation",
    installation_stage: str = "substructure_foundations",
    included_in_qty: bool = True,
) -> dict[str, Any]:
    return {
        "catalog_id": catalog_id,
        "name": name,
        "family": family,
        "profile": profile,
        "standards": standards,
        "variants": variants,
        "material": {
            "material_id": material_id,
            "family": material_family,
            "standard": material_standard,
            "density_kg_m3": density,
            "finish": finish,
        },
        "appearance": {"color": color, "roughness": roughness, "metalness": metalness, "finish": finish},
        "ifc_entity": ifc_entity,
        "ifc_predefined_type": ifc_predefined_type,
        "uniformat_code": uniformat_code,
        "uniclass_code": uniclass_code,
        "compatible_interfaces": ["soil_stratum", "terrain_surface", "concrete_host"],
        "layer": layer,
        "structural_tier": structural_tier,
        "installation_stage": installation_stage,
        "included_in_qty": included_in_qty,
    }


def _build_geotech_items() -> list[dict[str, Any]]:
    return [
        # 1. Terrain & Earthworks (COMP-C03-001)
        _gentry(
            "geo.terrain.surface",
            "Georeferenced Topographic Terrain Mesh",
            "terrain_earthworks",
            "terrain_surface",
            ["OGC EPSG", "IS 1492"],
            [
                _gv("EXISTING-20x20", "Existing Ground DEM Surface (20×20 m)", w=20000, h=20000, thk=200, soil_type="Topsoil", grade="Natural Terrain", yield_mpa=None),
                _gv("PROPOSED-20x20", "Proposed Finished Grade (20×20 m)", w=20000, h=20000, thk=200, soil_type="Compacted Grade", grade="Proposed Grade", yield_mpa=None),
            ],
            material_id="earth-terrain",
            material_family="earthwork",
            material_standard="Survey DEM",
            density=1850.0,
            finish="Surveyed topographic ground",
            color="#6E7F5E",
            roughness=0.94,
            ifc_entity="IfcGeographicElement",
            ifc_predefined_type="TERRAIN",
            layer="grading",
            installation_stage="site_survey",
            included_in_qty=False,
        ),
        _gentry(
            "geo.soil.stratum",
            "Subsurface Soil / Rock Stratum Block & Borehole",
            "terrain_earthworks",
            "soil_stratum",
            ["IS 1892", "ASTM D1586", "BS 5930"],
            [
                _gv("CLAY-3M", "Alluvial Silty Clay Stratum (3.0 m)", w=20000, h=20000, thk=3000, soil_type="Silty Clay (CH/CL)", grade="cu=45 kPa", yield_mpa=None),
                _gv("SAND-5M", "Medium Dense Sand Stratum (5.0 m)", w=20000, h=20000, thk=5000, soil_type="Medium Dense Sand (SP)", grade="phi=33 deg", yield_mpa=None),
                _gv("ROCK-4M", "Weathered Bedrock Stratum (4.0 m)", w=20000, h=20000, thk=4000, soil_type="Weathered Granitic Gneiss", grade="RQD=65%", yield_mpa=None),
            ],
            material_id="earth-strata",
            material_family="earthwork",
            material_standard="IS 1892",
            density=1950.0,
            finish="Stratified subsoil",
            color="#8B6F4E",
            roughness=0.95,
            ifc_entity="IfcGeographicElement",
            ifc_predefined_type="SOIL_STRATUM",
            layer="grading",
            installation_stage="geotech_investigation",
            included_in_qty=False,
        ),
        _gentry(
            "geo.earthwork.excavation_fill",
            "Stepped Excavation Pit / Backfill / Embankment",
            "terrain_earthworks",
            "excavation_cut",
            ["IS 1200 Part 1", "BS 6031"],
            [
                _gv("EXCAV-PIT-3x3", "Stepped Footing Excavation Pit (3.0×3.0×1.8 m)", w=3000, h=3000, thk=1800, embed=1.8, grade="Cut Earthwork", yield_mpa=None),
                _gv("BACKFILL-3x3", "Compacted Engineered Backfill (3.0×3.0×1.2 m)", w=3000, h=3000, thk=1200, grade="95% Proctor Fill", yield_mpa=None),
                _gv("BLINDING-PCC", "PCC Lean Concrete Blinding Bed (M15 · 100 mm)", w=2600, h=2600, thk=100, grade="M15 PCC", yield_mpa=15.0),
            ],
            material_id="earth-excavation",
            material_family="earthwork",
            material_standard="BS 6031",
            density=1850.0,
            finish="Excavation / engineered fill",
            color="#A16207",
            roughness=0.96,
            ifc_entity="IfcGeographicElement",
            ifc_predefined_type="EXCAVATION",
            layer="excavation",
            installation_stage="earthworks",
            included_in_qty=True,
        ),
        # 2. Shallow Foundations (COMP-C03-002)
        _gentry(
            "geo.shallow.pad_footing",
            "Isolated Pad Footing (Flat / Stepped / Sloped)",
            "shallow_foundations",
            "sloped_footing",
            ["IS 456", "ACI 318", "EC2"],
            [
                _gv("PAD-FLAT-2x2", "Flat Pad Footing 2.0×2.0×0.50 m", w=2000, h=2000, thk=500, tw=2000, th=2000, embed=1.5),
                _gv("PAD-STEP-2.5x2.5", "Stepped Pad Footing 2.5×2.5×0.70 m", w=2500, h=2500, thk=700, tw=1200, th=1200, embed=1.8),
                _gv("PAD-SLOPED-2.4x2.4", "Sloped Trapezoidal Footing 2.4×2.4×0.60 m", w=2400, h=2400, thk=600, tw=650, th=650, embed=1.6),
            ],
            ifc_predefined_type="PAD_FOOTING",
            layer="footings",
        ),
        _gentry(
            "geo.shallow.combined_strap_strip",
            "Combined, Strap (Tie-Beam) & Strip Wall Footing",
            "shallow_foundations",
            "concrete_member",
            ["IS 456", "ACI 318"],
            [
                _gv("COMB-4.5x2.0", "Combined Rectangular Footing 4.5×2.0×0.65 m", w=4500, h=2000, thk=650, embed=1.8),
                _gv("STRAP-4.0x0.5", "Strap Cantilever Tie Beam 4.0×0.50×0.75 m", w=4000, h=500, thk=750, embed=1.5),
                _gv("STRIP-8.0x1.2", "Continuous Strip Wall Footing 8.0×1.20×0.45 m", w=8000, h=1200, thk=450, embed=1.2),
            ],
            ifc_predefined_type="STRIP_FOOTING",
            layer="footings",
        ),
        _gentry(
            "geo.shallow.raft_ring_grillage",
            "Thick Raft/Mat, Circular Ring & Steel Grillage Foundation",
            "shallow_foundations",
            "ring_foundation",
            ["IS 2950", "ACI 336", "BS 8004"],
            [
                _gv("RAFT-12x10x0.9", "Reinforced Concrete Raft Slab 12×10×0.9 m", w=12000, h=10000, thk=900, od=12000, id_mm=0, embed=2.2),
                _gv("RING-OD8.0-ID4.8", "Circular Ring Foundation OD 8.0 / ID 4.8 m", od=8000, id_mm=4800, thk=850, embed=2.0),
                _gv("GRILLAGE-3x3", "Steel I-Beam Grillage Encased 3.0×3.0×0.60 m", w=3000, h=3000, thk=600, od=3000, id_mm=0, embed=1.5, grade="Fe410 / M30"),
            ],
            ifc_predefined_type="Footing_Beam",
            layer="footings",
        ),
        # 3. Deep Foundations (COMP-C03-003)
        _gentry(
            "geo.deep.pile",
            "Driven, Bored Cast-in-Situ, Micropile & Helical Pile",
            "deep_foundations",
            "pile",
            ["IS 2911", "FHWA GEC 10", "BS EN 1536"],
            [
                _gv("BORED-D600-15M", "Bored Cast-in-Situ RC Pile Ø600 × 15.0 m", d=600, length=15000, embed=15.0, grade="M35 Concrete"),
                _gv("DRIVEN-SQ400-12M", "Driven Precast RC Pile Ø450 eq × 12.0 m", d=450, length=12000, embed=12.0, grade="M45 Precast"),
                _gv("DRILLED-SHAFT-1200", "Drilled Shaft / Caisson Pier Ø1200 × 20.0 m", d=1200, length=20000, embed=20.0, grade="M40 Concrete"),
                _gv("MICROPILE-D200-10M", "Grouted Micropile Ø200 × 10.0 m", d=200, length=10000, embed=10.0, grade="Grout + API Pipe"),
                _gv("HELICAL-P219-9M", "Helical Screw Pile Ø219 × 9.0 m", d=219, length=9000, embed=9.0, grade="S355 Steel"),
            ],
            color="#64748B",
            ifc_entity="IfcPile",
            ifc_predefined_type="BORED",
            layer="piles",
        ),
        _gentry(
            "geo.deep.caisson_cap",
            "Pile Cap, Connecting Tie Beam & Open Well Caisson",
            "deep_foundations",
            "caisson",
            ["IRC 78", "IS 2911", "AASHTO LRFD"],
            [
                _gv("PILECAP-3.2x3.2x1.1", "4-Pile Cap 3.2×3.2×1.1 m", w=3200, h=3200, thk=1100, d=3200, length=1100, embed=2.0),
                _gv("WELL-CAISSON-D6x14", "Circular Open Well Caisson Ø6.0 × 14.0 m", d=6000, od=6000, id_mm=3800, length=14000, thk=14000, embed=14.0),
                _gv("DIAPHRAGM-6x0.8x18", "Slurry Diaphragm / Secant Wall Panel 6×0.8×18 m", w=6000, h=800, thk=18000, length=18000, embed=18.0),
            ],
            ifc_entity="IfcFooting",
            ifc_predefined_type="PILE_CAP",
            layer="pile_caps",
        ),
        # 4. Retaining & Ground Improvement (COMP-C03-004)
        _gentry(
            "geo.retaining.wall",
            "Gravity, Cantilever, Counterfort, MSE & Gabion Wall",
            "retaining_ground_improvement",
            "retaining_wall",
            ["IS 14458", "FHWA NHI-10-024", "BS 8002"],
            [
                _gv("CANT-H4.5M", "Cantilever Retaining Wall H=4.5 m (Stem+Heel+Key)", w=6000, h=2800, thk=4500, stem_t=400, embed=1.2),
                _gv("GRAV-H3.0M", "Gravity Concrete/Masonry Wall H=3.0 m", w=6000, h=1800, thk=3000, stem_t=900, embed=1.0),
                _gv("COUNTERFORT-H7.0M", "Counterfort Retaining Wall H=7.0 m", w=8000, h=4200, thk=7000, stem_t=450, embed=1.5),
                _gv("MSE-GEOGRID-H6M", "MSE Precast Panel + Geogrid Wall H=6.0 m", w=6000, h=4200, thk=6000, stem_t=200, embed=1.0),
                _gv("GABION-2x1x1", "Gabion Stone Basket Tier (2.0×1.0×1.0 m)", w=2000, h=1000, thk=1000, stem_t=1000, embed=0.5, grade="Galv Mesh + Basalt"),
            ],
            color="#788596",
            ifc_entity="IfcWall",
            ifc_predefined_type="RETAININGWALL",
            layer="retaining_walls",
            structural_tier="subsurface_foundation",
        ),
        _gentry(
            "geo.retaining.sheet_pile_anchor_drain",
            "Sheet-Pile Wall, Tieback Anchor, Stone Column & French Drain",
            "retaining_ground_improvement",
            "sheet_pile_wall",
            ["BS 8004", "FHWA GEC 4", "IS 15284"],
            [
                _gv("AZ18-H10M", "Interlocking Steel Sheet-Pile Wall AZ18 (H=10 m)", w=6000, h=420, thk=10000, d=420, length=10000, grade="S355GP Steel"),
                _gv("TIEBACK-12M", "Prestressed Grouted Tieback Anchor (12.0 m)", d=120, length=12000, grade="7-Wire Strand + Grout"),
                _gv("STONE-COL-D800", "Vibro Stone Column Ground Improvement Ø800×10 m", d=800, length=10000, grade="Compacted Crushed Stone"),
                _gv("FRENCH-DRAIN-6M", "Perforated Subsoil French Drain + Gravel Trench", w=6000, h=500, thk=600, grade="HDPE + 20mm Aggregate"),
            ],
            material_id="steel-sheet-s355",
            material_family="steel",
            density=STEEL_DENSITY_KG_M3,
            color="#475569",
            metalness=0.72,
            roughness=0.38,
            ifc_entity="IfcWall",
            ifc_predefined_type="RETAININGWALL",
            layer="sheet_piling",
        ),
    ]


@lru_cache(maxsize=1)
def build_geotech_catalog() -> list[dict[str, Any]]:
    return _build_geotech_items()


@lru_cache(maxsize=1)
def get_geotech_catalog_map() -> dict[str, dict[str, Any]]:
    return {item["catalog_id"]: item for item in build_geotech_catalog()}


def _find_variant(entry: dict[str, Any], variant_id: str | None) -> dict[str, Any]:
    if variant_id:
        for v in entry["variants"]:
            if v["variant_id"] == variant_id:
                return v
    return entry["variants"][0]


def _geotech_bbox_m(profile: str, geom: dict[str, Any]) -> list[float]:
    if profile in ("pile", "helical_pile", "micropile", "caisson", "ground_anchor", "stone_column") or (
        not geom.get("width_mm") and (geom.get("diameter_mm") or geom.get("outer_diameter_mm"))
    ):
        d_m = max(0.1, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 600.0) / 1000.0)
        l_m = max(0.3, float(geom.get("length_mm") or geom.get("thickness_mm") or 12000.0) / 1000.0)
        return [round(d_m, 4), round(d_m, 4), round(l_m, 4)]
    if profile == "ring_foundation":
        od_m = max(0.5, float(geom.get("outer_diameter_mm") or 8000.0) / 1000.0)
        t_m = max(0.15, float(geom.get("thickness_mm") or 800.0) / 1000.0)
        return [round(od_m, 4), round(od_m, 4), round(t_m, 4)]
    w_m = max(0.1, float(geom.get("width_mm") or 2000.0) / 1000.0)
    h_m = max(0.1, float(geom.get("height_mm") or 2000.0) / 1000.0)
    t_m = max(0.05, float(geom.get("thickness_mm") or geom.get("length_mm") or 500.0) / 1000.0)
    return [round(w_m, 4), round(h_m, 4), round(t_m, 4)]


def build_geotech_component(
    catalog_id: str,
    *,
    component_id: str,
    variant_id: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    custom_dimensions: dict[str, Any] | None = None,
    custom_material: dict[str, Any] | None = None,
    crs: str | None = None,
    vertical_datum: str | None = None,
    groundwater_elev_m: float | None = None,
    elevation_grid: list[list[float]] | None = None,
    grid_spacing_m: float | None = None,
    stratum_soil_type: str | None = None,
    embedment_m: float | None = None,
    cut_volume_m3: float | None = None,
    fill_volume_m3: float | None = None,
    terrain_anchored: bool = False,
    missing_evidence: list[str] | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    parent_id: str | None = None,
    name_override: str | None = None,
    layer_override: str | None = None,
    color_override: str | None = None,
    included_override: bool | None = None,
    requested_lod: int = 350,
) -> dict[str, Any]:
    """Build an EditableModelComponent with full 10-domain Universal Component properties for Plan 03."""
    catalog = get_geotech_catalog_map()
    if catalog_id not in catalog:
        raise KeyError(f"Unknown geotech catalog_id: {catalog_id}")
    entry = deepcopy(catalog[catalog_id])
    variant = deepcopy(_find_variant(entry, variant_id))

    dim_keys = (
        "width_mm",
        "height_mm",
        "thickness_mm",
        "diameter_mm",
        "length_mm",
        "outer_diameter_mm",
        "inner_diameter_mm",
        "top_width_mm",
        "top_height_mm",
        "stem_thickness_mm",
        "embedment_m",
    )
    eff_profile = resolve_effective_profile(entry["profile"], catalog_id, variant["variant_id"])
    geom_dict: dict[str, Any] = {
        "profile": eff_profile,
        "dimension_source": "standard_catalog",
        "terrain_anchored": bool(terrain_anchored),
    }
    for k in dim_keys:
        if variant.get(k) is not None:
            geom_dict[k] = variant[k]
    if crs:
        geom_dict["crs"] = crs
    if vertical_datum:
        geom_dict["vertical_datum"] = vertical_datum
    if elevation_grid is not None:
        geom_dict["elevation_grid"] = elevation_grid
    if grid_spacing_m is not None:
        geom_dict["grid_spacing_m"] = float(grid_spacing_m)
    if groundwater_elev_m is not None:
        geom_dict["groundwater_elev_m"] = float(groundwater_elev_m)
    if stratum_soil_type or variant.get("stratum_soil_type"):
        geom_dict["stratum_soil_type"] = stratum_soil_type or variant.get("stratum_soil_type")
    if embedment_m is not None:
        geom_dict["embedment_m"] = float(embedment_m)
    if cut_volume_m3 is not None:
        geom_dict["cut_volume_m3"] = round(float(cut_volume_m3), 4)
    if fill_volume_m3 is not None:
        geom_dict["fill_volume_m3"] = round(float(fill_volume_m3), 4)

    is_custom = False
    if custom_dimensions:
        for k, val in custom_dimensions.items():
            if val is not None and k in dim_keys and variant.get(k) != val:
                geom_dict[k] = val
                is_custom = True
        if is_custom:
            geom_dict["dimension_source"] = "custom"
            geom_dict["modified_from_variant"] = variant["variant_id"]

    mat_dict = deepcopy(entry["material"])
    if variant.get("grade"):
        mat_dict["grade"] = variant["grade"]
    if custom_material:
        for k in ("material_id", "family", "grade", "standard", "density_kg_m3", "finish"):
            if custom_material.get(k) is not None:
                mat_dict[k] = custom_material[k]

    missing_ev = list(missing_evidence or [])
    eng_status = "preliminary_unvalidated" if missing_ev else ("custom_dimension_unverified" if is_custom else "catalog_standard_unverified_project")
    bbox = _geotech_bbox_m(eff_profile, geom_dict)
    layer = layer_override or entry["layer"]
    included = bool(included_override if included_override is not None else entry.get("included_in_qty", True))

    univ = UniversalComponentProperties.model_validate(
        {
            "identity": {
                "component_id": component_id,
                "catalog_id": catalog_id,
                "family": entry["family"],
                "variant": variant["variant_id"],
                "revision": 1,
            },
            "geometry": geom_dict,
            "material": mat_dict,
            "placement": {
                "position_m": [round(float(v), 5) for v in position_m],
                "rotation_deg": [round(float(v), 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
                "snap_points": [
                    {"id": "origin", "label": "Foundation / Terrain Origin", "role": "host_face", "local_m": [0.0, 0.0, 0.0], "normal_local": [0.0, 0.0, 1.0], "interface_type": entry["profile"]}
                ],
            },
            "connections": {
                "attachment_points": ["origin"],
                "host_component_id": host_component_id,
                "compatible_interfaces": entry["compatible_interfaces"],
                "constraints": [],
            },
            "engineering": {
                "yield_strength_mpa": variant.get("yield_strength_mpa"),
                "standards": entry["standards"],
                "source_type": "custom" if is_custom else "standard_catalog",
                "evidence": f"Preliminary — missing: {', '.join(missing_ev)}" if missing_ev else f"Geotech catalog spec ({', '.join(entry['standards'])})",
                "engineering_status": eng_status,
                "missing_evidence": missing_ev,
            },
            "quantities": {
                "count": 1,
                "length_m": 0.0,
                "area_m2": 0.0,
                "volume_m3": 0.0,
                "mass_kg": 0.0,
                "unit": "m3",
                "included": included,
            },
            "bim": {
                "ifc_entity": entry["ifc_entity"],
                "ifc_predefined_type": entry["ifc_predefined_type"],
                "properties": {
                    "Standard": ", ".join(entry["standards"]),
                    "Variant": variant["variant_id"],
                    "Grade": mat_dict["grade"],
                    "CRS": crs or "LOCAL",
                    "VerticalDatum": vertical_datum or "LOCAL",
                },
                "requested_lod": requested_lod,
                "achieved_lod": 350,
                "uniformat_code": entry["uniformat_code"],
                "uniclass_code": entry["uniclass_code"],
            },
            "visualization": {
                "appearance": {**entry["appearance"], "color": color_override or entry["appearance"]["color"]},
                "simplified_proxy": {"kind": "box", "size_m": bbox},
                "xray_layer": {"structural_tier": entry["structural_tier"], "layer_group": "Subsurface & Foundation"},
            },
            "construction": {
                "installation_stage": entry["installation_stage"],
                "assembly_id": assembly_id,
                "assembly_role": assembly_role,
                "parent_id": parent_id,
            },
        }
    )

    length_m, area_m2, volume_m3, mass_kg = compute_hardware_volume_and_mass(
        univ.geometry,
        univ.material.density_kg_m3,
        count=1,
    )
    univ.quantities.length_m = length_m
    univ.quantities.area_m2 = area_m2
    univ.quantities.volume_m3 = volume_m3
    univ.quantities.mass_kg = mass_kg

    geom_spec: dict[str, Any] = {"kind": "box", "size": bbox}
    if (
        entry["profile"] in ("pile", "helical_pile", "micropile", "ground_anchor", "stone_column")
        or (entry["profile"] == "caisson" and variant["variant_id"].startswith("WELL"))
        or (not geom_dict.get("width_mm") and (geom_dict.get("diameter_mm") or geom_dict.get("outer_diameter_mm")))
    ):
        r_m = round(bbox[0] * 0.5, 4)
        hl = round(bbox[2] * 0.5, 4)
        geom_spec = {"kind": "cylinder", "start": [0.0, 0.0, -hl], "end": [0.0, 0.0, hl], "radius_m": r_m}

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "parent_id": parent_id,
            "name": name_override or f"{entry['name']} ({variant['variant_id']})",
            "category": layer,
            "structural_tier": entry["structural_tier"],
            "layer_group": "Subsurface & Foundation",
            "material_family": mat_dict["family"],
            "visible": True,
            "locked": False,
            "geometry": geom_spec,
            "transform": {
                "position": [round(float(v), 5) for v in position_m],
                "rotation_deg": [round(float(v), 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {
                "name": f"{mat_dict['grade']} ({mat_dict['finish']})",
                "color": color_override or entry["appearance"]["color"],
                "roughness": entry["appearance"]["roughness"],
                "metalness": entry["appearance"]["metalness"],
            },
            "quantity": {"included": included},
            "metadata": {
                "source": "universal_geotech_catalog",
                "catalog_id": catalog_id,
                "variant_id": variant["variant_id"],
                "hardware_profile": entry["profile"],
                "assembly_id": assembly_id,
                "assembly_role": assembly_role,
                "terrain_anchored": bool(terrain_anchored),
            },
            "universal": univ.model_dump(mode="json"),
        },
        in_place=True,
    )


def export_geotech_catalog_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "families": list(GEOTECH_FAMILIES),
        "items": build_geotech_catalog(),
    }


if __name__ == "__main__":
    from pathlib import Path

    out_path = Path(__file__).resolve().parents[2] / "core" / "geotech_catalog.json"
    payload = export_geotech_catalog_payload()
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"wrote": str(out_path), "families": len(GEOTECH_FAMILIES), "items": len(payload["items"])}))
