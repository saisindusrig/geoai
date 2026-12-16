"""Temporary Construction Works & Site Logistics Catalog (Plan 09 §9.3, COMP-C08-001..006).

Covers 3 temporary construction families with explicit install & removal day staging:
  1. Formwork & Shuttering (`temp_formwork`, COMP-C08-001, COMP-C08-004..006)
  2. Scaffolding & Access (`temp_scaffolding`, COMP-C08-002)
  3. Site Plant & Earth Support (`temp_site_plant`, COMP-C08-003)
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

TEMP_WORKS_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "temp_formwork", "label": "Formwork & Shuttering", "discipline": "BIM"},
    {"id": "temp_scaffolding", "label": "Scaffolding & Access", "discipline": "BIM"},
    {"id": "temp_site_plant", "label": "Site Plant & Earth Support", "discipline": "BIM"},
)


def _twv(
    variant_id: str,
    label: str,
    *,
    w: float,
    h: float,
    thk: float,
    length: float,
    install_day: int,
    removal_day: int,
    grade: str = "Temp Works Std",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "length_mm": length,
        "install_day": install_day,
        "removal_day": removal_day,
        "grade": grade,
    }


def _mat(mat_id: str, family: str, standard: str, density: float, finish: str) -> dict[str, Any]:
    return {
        "material_id": mat_id,
        "family": family,
        "standard": standard,
        "density_kg_m3": density,
        "finish": finish,
    }


def _app(color: str, roughness: float = 0.55, metalness: float = 0.35, finish: str = "temp_works") -> dict[str, Any]:
    return {"color": color, "roughness": roughness, "metalness": metalness, "finish": finish}


TEMP_WORKS_ITEMS: list[dict[str, Any]] = [
    # 9.3.1 Formwork & Shuttering (COMP-C08-001)
    {
        "catalog_id": "tw.formwork.mivan_wall_panel",
        "family": "temp_formwork",
        "discipline": "BIM",
        "name": "Mivan Aluminum / Steel Wall & Slab Formwork Panel",
        "profile": "cladding_panel",
        "category": "temporary_formwork",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "temporary_works",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "FORMWORK",
        "uniformat_code": "Z10",
        "uniclass_code": "Pr_85_60",
        "coverage_registry_ids": ["COMP-C08-001"],
        "standards": ["ACI 347R", "BS 5975 Falsework"],
        "material": _mat("alu-6061-mivan", "steel", "6061-T6 Aluminum Formwork", 2700.0, "anodized_formwork"),
        "appearance": _app("#F97316", 0.45, 0.55, "orange_formwork"),
        "variants": [
            _twv("MIVAN-2400x600", "Mivan Wall Formwork Panel (2400x600x65mm)", w=600, h=2400, thk=65, length=600, install_day=12, removal_day=26, grade="6061-T6"),
            _twv("H20-ACROW-SLAB", "Timber H20 + Acrow Prop Slab Shuttering Bay (4x4m)", w=4000, h=3200, thk=150, length=4000, install_day=14, removal_day=32, grade="BS 5975"),
        ],
    },
    # 9.3.1b Formwork Accessories & Architectural Surface Liners (COMP-C08-004..006)
    {
        "catalog_id": "tw.formwork.strips_liners",
        "family": "temp_formwork",
        "discipline": "BIM",
        "name": "Concrete Formwork Chamfer Strips, Drip-Grooves & Architectural Liners",
        "profile": "formwork_panel",
        "category": "temporary_formwork",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "temporary_works",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "FORMWORK",
        "uniformat_code": "Z10",
        "uniclass_code": "Pr_85_60",
        "coverage_registry_ids": ["COMP-C08-004", "COMP-C08-005", "COMP-C08-006"],
        "standards": ["ACI 347R", "ACI 303R Architectural Concrete"],
        "material": _mat("pu-elastomer-form", "polymer", "ASTM D2240 Shore 70A Elastomer / PVC", 1250.0, "formwork_liner"),
        "appearance": _app("#FB923C", 0.52, 0.08, "formwork_strip"),
        "variants": [
            _twv("CHAMFER-25x25-3M", "Timber / PVC 45° Concrete Edge Chamfer Strip (25x25x3000mm)", w=25, h=3000, thk=25, length=3000, install_day=12, removal_day=26, grade="45-deg Bevel"),
            _twv("DRIP-TRAP-30x15-3M", "Trapezoidal Drip-Groove & Architectural Rustication Strip (30x15x3000mm)", w=30, h=3000, thk=15, length=3000, install_day=12, removal_day=26, grade="Trapezoidal Reveal"),
            _twv("LINER-PU-1200x2400", "Textured Elastomeric Polyurethane Architectural Form Liner (1200x2400x20mm)", w=1200, h=2400, thk=20, length=1200, install_day=12, removal_day=26, grade="Shore 70A PU"),
        ],
    },
    # 9.3.2 Scaffolding & Access (COMP-C08-002)
    {
        "catalog_id": "tw.scaffold.cuplock_bay",
        "family": "temp_scaffolding",
        "discipline": "BIM",
        "name": "Cuplock / Ringlock Access Scaffold Bay & Safety Catch Fan",
        "profile": "scaffolding_bay",
        "category": "temporary_scaffolding",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "temporary_works",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "SCAFFOLDING",
        "uniformat_code": "Z10",
        "uniclass_code": "Pr_85_50",
        "coverage_registry_ids": ["COMP-C08-002"],
        "standards": ["EN 12811-1", "OSHA 1926 Subpart L"],
        "material": _mat("steel-galv-scaff", "steel", "EN 10219 S355J2H", STEEL_DENSITY_KG_M3, "galvanized_scaffold"),
        "appearance": _app("#FACC15", 0.50, 0.45, "safety_yellow_scaffold"),
        "variants": [
            _twv("SCAFF-CUP-3x1.8", "Cuplock Double Ledger Bay (3.0x1.8x6.0m H)", w=1800, h=6000, thk=180, length=3000, install_day=18, removal_day=75, grade="EN 12811"),
            _twv("CATCH-FAN-PERIM", "Perimeter Safety Catch Fan & Debris Net (4.0m)", w=2200, h=1500, thk=120, length=4000, install_day=20, removal_day=80, grade="HDPE/Galv"),
        ],
    },
    # 9.3.3 Site Plant & Earth Support (COMP-C08-003)
    {
        "catalog_id": "tw.plant.tower_crane_shoring",
        "family": "temp_site_plant",
        "discipline": "BIM",
        "name": "Tower Crane (with Swing Envelope) & Excavation Strut Shoring",
        "profile": "eng_lattice_pylon",
        "category": "temporary_site_plant",
        "structural_tier": "primary_structural_core",
        "layer_group": "temporary_works",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "CONSTRUCTIONEQUIPMENT",
        "uniformat_code": "Z10",
        "uniclass_code": "Pr_85_10",
        "coverage_registry_ids": ["COMP-C08-003"],
        "standards": ["FEM 1.001 Crane", "BS 8004 Earth Support"],
        "material": _mat("steel-s355-crane", "steel", "EN 10025 S355", STEEL_DENSITY_KG_M3, "crane_yellow"),
        "appearance": _app("#EF4444", 0.42, 0.65, "tower_crane_red"),
        "variants": [
            _twv("CRANE-TOWER-42H", "Flat-Top Tower Crane 42m Mast / 50m Jib", w=2200, h=42000, thk=2200, length=50000, install_day=1, removal_day=85, grade="12t/50m"),
            _twv("SHORE-SOLDIER-STRUT", "Soldier Pile + Steel Trench Strut Bracing (6m)", w=600, h=8000, thk=400, length=6000, install_day=1, removal_day=24, grade="S355/HEB300"),
            _twv("BATCH-PLANT-HOARD", "Modular Site Concrete Batching Plant & Wheel-Wash", w=8000, h=11000, thk=8000, length=14000, install_day=1, removal_day=88, grade="60 m3/hr"),
        ],
    },
]


def _expand_variants(raw_item: dict[str, Any]) -> list[dict[str, Any]]:
    expanded: list[dict[str, Any]] = []
    for var in raw_item["variants"]:
        var_id = var["variant_id"]
        geom_kwargs: dict[str, Any] = {
            "profile": resolve_effective_profile(raw_item["profile"], raw_item["catalog_id"], var_id),
            "width_mm": var["width_mm"],
            "height_mm": var["height_mm"],
            "thickness_mm": var["thickness_mm"],
            "length_mm": var["length_mm"],
        }
        mat_block = deepcopy(raw_item["material"])
        mat_block["grade"] = var["grade"]
        inst_d = int(var["install_day"])
        rem_d = int(var["removal_day"])

        univ = UniversalComponentProperties(
            identity={
                "component_id": f"{raw_item['catalog_id']}::{var_id}",
                "catalog_id": raw_item["catalog_id"],
                "family": raw_item["family"],
                "variant": var_id,
                "revision": 1,
            },
            geometry=geom_kwargs,
            material=mat_block,
            placement={"position_m": (0.0, 0.0, 0.0), "rotation_deg": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)},
            connections={"attachment_points": ["site_pad", "form_tie"], "compatible_interfaces": ["temporary_works", "4d_schedule"]},
            engineering={
                "standards": raw_item["standards"],
                "source_type": "standard_catalog",
                "evidence": f"{raw_item['standards'][0]} · {var['label']}",
                "engineering_status": "catalog_preset",
            },
            quantities={"count": 1, "unit": "ea"},
            bim={
                "ifc_entity": raw_item["ifc_entity"],
                "ifc_predefined_type": raw_item["ifc_predefined_type"],
                "requested_lod": 350,
                "achieved_lod": 350,
                "render_resolution": "detailed",
                "uniformat_code": raw_item["uniformat_code"],
                "uniclass_code": raw_item["uniclass_code"],
                "properties": {"variant_label": var["label"], "coverage_registry_ids": raw_item["coverage_registry_ids"]},
            },
            visualization={
                "appearance": raw_item["appearance"],
                "xray_layer": {"structural_tier": raw_item["structural_tier"], "layer_group": raw_item["layer_group"]},
                "detail_zoom_threshold_m": 20.0,
            },
            construction={
                "installation_stage": "temporary_works",
                "assembly_role": raw_item["family"],
                "is_temporary": True,
                "install_day": inst_d,
                "duration_days": max(1, rem_d - inst_d),
                "removal_day": rem_d,
                "predecessor_ids": [],
            },
        )
        length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(
            univ.geometry, mat_block["density_kg_m3"], count=1
        )
        univ_dict = univ.model_dump()
        univ_dict["quantities"].update({"length_m": length_m, "area_m2": area_m2, "volume_m3": vol_m3, "mass_kg": mass_kg})
        expanded.append(
            {
                "variant_id": var_id,
                "label": var["label"],
                "material_family": mat_block["family"],
                "install_day": inst_d,
                "removal_day": rem_d,
                "geometry": geom_kwargs,
                "quantities": univ_dict["quantities"],
                "universal_template": univ_dict,
            }
        )
    return expanded


@lru_cache(maxsize=1)
def build_temp_works_catalog() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in TEMP_WORKS_ITEMS:
        items.append(
            {
                "catalog_id": raw["catalog_id"],
                "family": raw["family"],
                "discipline": raw["discipline"],
                "name": raw["name"],
                "profile": raw["profile"],
                "category": raw["category"],
                "structural_tier": raw["structural_tier"],
                "layer_group": raw["layer_group"],
                "ifc_entity": raw["ifc_entity"],
                "ifc_predefined_type": raw["ifc_predefined_type"],
                "uniformat_code": raw["uniformat_code"],
                "uniclass_code": raw["uniclass_code"],
                "coverage_registry_ids": raw["coverage_registry_ids"],
                "standards": raw["standards"],
                "material": raw["material"],
                "appearance": raw["appearance"],
                "variants": _expand_variants(raw),
            }
        )
    return {
        "schema_version": "1.0.0",
        "plan": "PLAN_09",
        "families": list(TEMP_WORKS_FAMILIES),
        "count": len(items),
        "items": items,
    }


def list_temp_works_catalog(*, family: str | None = None, query: str = "") -> dict[str, Any]:
    cat = build_temp_works_catalog()
    q = query.strip().lower()
    fam = (family or "").strip().lower()
    filtered = [
        it
        for it in cat["items"]
        if (not fam or it["family"].lower() == fam)
        and (not q or q in it["catalog_id"].lower() or q in it["name"].lower() or any(q in v["label"].lower() for v in it["variants"]))
    ]
    return {"families": cat["families"], "total_items": len(filtered), "items": filtered}


def write_temp_works_catalog_json(out_path: str) -> dict[str, Any]:
    data = build_temp_works_catalog()
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return data
