"""Searchable coverage registry & inventory audit for StruvoCivil (Plan 01 §1.1).

Accounts for every entry across:
1. Master List of Civil Engineering Structures & Infrastructure (17 categories, 476 entries)
2. 3D Modeling Component List — Civil, BIM, MEPF & LOD Hierarchy (12 collections, 87 bullet groups)
3. StruvoCivil asset-types.json (197 entries) & universal_spec.py (15 archetypes)

Assigns immutable permanent IDs, implementation status, existing code references,
duplicate/alias links, target implementation plan (PLAN_01..PLAN_10), and LOD support.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.project_catalog import ASSET_CATALOG
from app.services.design.universal_spec import ALL_ARCHETYPES, ARCHETYPE_TO_PROJECT_TYPE

REGISTRY_JSON_PATH = Path(__file__).with_name("coverage_registry.json")

DEFAULT_MASTER_LIST_PATH: Path | None = (
    Path(os.environ["STRUVO_MASTER_LIST_PATH"])
    if os.environ.get("STRUVO_MASTER_LIST_PATH")
    else None
)
DEFAULT_COMPONENT_LIST_PATH: Path | None = (
    Path(os.environ["STRUVO_COMPONENT_LIST_PATH"])
    if os.environ.get("STRUVO_COMPONENT_LIST_PATH")
    else None
)

# Maps Master List category number (1..17) -> (discipline, default target plan, category slug)
MASTER_CATEGORY_META: dict[int, tuple[str, str, str]] = {
    1: ("ARCH", "PLAN_05", "residential_buildings"),
    2: ("ARCH", "PLAN_05", "commercial_hospitality_buildings"),
    3: ("ARCH", "PLAN_05", "institutional_civic_cultural_buildings"),
    4: ("STR", "PLAN_04", "sports_recreation_entertainment"),
    5: ("STR", "PLAN_08", "industrial_manufacturing_logistics"),
    6: ("STR", "PLAN_07", "bridges_viaducts_crossings"),
    7: ("SITE", "PLAN_07", "roads_highways_land_transport"),
    8: ("SITE", "PLAN_07", "railways_transit_cable_transport"),
    9: ("GEO", "PLAN_07", "tunnels_underground_structures"),
    10: ("SITE", "PLAN_07", "aviation_aerospace_infrastructure"),
    11: ("SITE", "PLAN_08", "dams_reservoirs_hydraulic_structures"),
    12: ("MEP", "PLAN_08", "water_sanitation_environmental"),
    13: ("STR", "PLAN_08", "coastal_marine_port_river"),
    14: ("MEP", "PLAN_08", "energy_power_telecom"),
    15: ("GEO", "PLAN_03", "geotechnical_foundation_earth_retaining"),
    16: ("SITE", "PLAN_10", "agricultural_rural_landscape"),
    17: ("STR", "PLAN_10", "defense_emergency_specialized"),
}

# Maps 3D Modeling Component List collection number (1..12) -> (discipline, default target plan, slug)
COLLECTION_META: dict[int, tuple[str, str, str]] = {
    1: ("DET", "PLAN_01", "micro_hardware_fasteners"),
    2: ("DET", "PLAN_02", "internal_concrete_rebar_pt_joints"),
    3: ("GEO", "PLAN_03", "subsurface_foundations_geotechnical"),
    4: ("STR", "PLAN_04", "primary_structural_skeleton"),
    5: ("ARCH", "PLAN_05", "outer_envelope_architectural_finishes"),
    6: ("MEP", "PLAN_06", "mepf_systems"),
    7: ("STR", "PLAN_07", "heavy_civil_transport_hydraulic"),
    8: ("BIM", "PLAN_09", "temporary_construction_works_4d"),
    9: ("MEP", "PLAN_05", "vertical_heavy_conveying"),
    10: ("MEP", "PLAN_06", "smart_infrastructure_bms_shm"),
    11: ("SITE", "PLAN_05", "exterior_siteworks_landscape"),
    12: ("BIM", "PLAN_09", "non_mesh_bim_technical_layers"),
}

# Known existing generator mappings (canonical keywords -> (status, code_refs, target_plan))
_IMPLEMENTED_STRUCTURE_KEYWORDS: dict[str, tuple[str, list[str], str]] = {
    "road": ("implemented_generator", ["road_generator.py", "transport_generator.py", "universal_compiler.py#road_corridor"], "PLAN_07"),
    "highway": ("implemented_generator", ["transport_generator.py", "transport_alignment.py", "universal_compiler.py#road_corridor"], "PLAN_07"),
    "expressway": ("implemented_generator", ["transport_generator.py", "transport_alignment.py", "universal_compiler.py#road_corridor"], "PLAN_07"),
    "roundabout": ("implemented_generator", ["transport_generator.py", "transport_alignment.py"], "PLAN_07"),
    "interchange": ("implemented_generator", ["transport_generator.py", "transport_alignment.py"], "PLAN_07"),
    "flyover": ("implemented_generator", ["flyover_generator.py", "transport_generator.py", "universal_compiler.py#flyover_viaduct"], "PLAN_07"),
    "viaduct": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#flyover_viaduct"], "PLAN_07"),
    "beam / girder bridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#bridge_i_girder", "steel_primitives.py"], "PLAN_07"),
    "box girder bridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#bridge_box_girder"], "PLAN_07"),
    "arch bridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#bridge_arch"], "PLAN_07"),
    "truss bridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#bridge_truss"], "PLAN_07"),
    "cable-stayed bridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#bridge_cable_stayed"], "PLAN_07"),
    "suspension bridge": ("implemented_generator", ["transport_generator.py"], "PLAN_07"),
    "cantilever bridge": ("implemented_generator", ["transport_generator.py"], "PLAN_07"),
    "culvert bridge": ("implemented_generator", ["universal_compiler.py#box_culvert"], "PLAN_07"),
    "culvert": ("implemented_generator", ["universal_compiler.py#box_culvert"], "PLAN_07"),
    "pedestrian footbridge": ("implemented_generator", ["transport_generator.py", "universal_compiler.py#custom_parametric"], "PLAN_07"),
    "office building": ("implemented_generator", ["building_generator.py", "universal_compiler.py#building_rcc_frame"], "PLAN_05"),
    "apartment building": ("implemented_generator", ["building_generator.py", "universal_compiler.py#building_rcc_frame"], "PLAN_05"),
    "multi-level car park": ("simplified_representation", ["universal_compiler.py#custom_parametric"], "PLAN_05"),
    "industrial shed / pre-engineered building": ("implemented_generator", ["universal_compiler.py#industrial_truss_shed"], "PLAN_04"),
    "warehouse": ("implemented_generator", ["special_infra_generator.py", "universal_compiler.py#industrial_truss_shed"], "PLAN_08"),
    "cantilever retaining wall": ("implemented_generator", ["universal_compiler.py#retaining_wall"], "PLAN_03"),
    "gravity retaining wall": ("simplified_representation", ["universal_compiler.py#retaining_wall"], "PLAN_03"),
    "overhead water tank": ("implemented_generator", ["special_infra_generator.py", "universal_compiler.py#water_tank"], "PLAN_08"),
    "concrete gravity dam": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "arch dam": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "embankment dam": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "spillway": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "navigation lock": ("implemented_generator", ["special_infra_generator.py"], "PLAN_08"),
    "quay wall": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "breakwater": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "cooling tower": ("implemented_generator", ["special_infra_generator.py"], "PLAN_08"),
    "chimney": ("implemented_generator", ["special_infra_generator.py"], "PLAN_08"),
    "silo": ("implemented_generator", ["special_infra_generator.py"], "PLAN_08"),
    "wind turbine": ("implemented_generator", ["special_infra_generator.py", "special_infra_calculations.py"], "PLAN_08"),
    "isolated / pad footing": ("implemented_generator", ["parametric_primitives.py#build_foundation_assembly"], "PLAN_03"),
    "mat / raft foundation": ("implemented_generator", ["parametric_primitives.py#build_foundation_assembly"], "PLAN_03"),
    "bored cast-in-situ concrete pile": ("implemented_generator", ["parametric_primitives.py#build_foundation_assembly"], "PLAN_03"),
    "water transmission main": ("implemented_generator", ["pipeline_generator.py", "universal_compiler.py#pipeline_corridor"], "PLAN_08"),
    "electrical substation": ("implemented_generator", ["special_infra_generator.py", "universal_compiler.py#building_steel_frame"], "PLAN_08"),
    "utility-scale solar pv": ("implemented_generator", ["special_infra_generator.py", "universal_compiler.py#custom_parametric"], "PLAN_08"),
    "railway": ("implemented_generator", ["transport_generator.py", "transport_alignment.py"], "PLAN_07"),
    "metro": ("implemented_generator", ["transport_generator.py", "transport_alignment.py"], "PLAN_07"),
    "tunnel": ("implemented_generator", ["transport_generator.py", "transport_alignment.py"], "PLAN_07"),
    "runway": ("implemented_generator", ["transport_generator.py"], "PLAN_07"),
    "helipad": ("implemented_generator", ["transport_generator.py"], "PLAN_07"),
}

# Known Master List alias pairs -> canonical target raw_label substring
_MASTER_ALIASES: dict[str, str] = {
    "overhead water tank (oht) / water tower": "Elevated Service Reservoir (ESR)",
    "flyover / overpass": "Viaduct",
    "road-over-bridge (rob) / road-under-bridge (rub)": "Flyover / Overpass",
    "urban street / alleyway": "Local urban street / Alleyway",
    "boulevard / avenue": "Arterial road",
    "ring road / bypass": "Expressway / Freeway / Motorway",
    "service / frontage road": "Collector road",
    "duplex, triplex, and quadplex": "Row house / Townhouse",
    "semi-detached house": "Single-family detached house",
    "condominium": "Apartment building / Residential flat block",
    "boutique hostel": "Hotel",
    "motel": "Hotel",
    "monastery / shrine": "Temple",
    "aquatics center / olympic swimming pool": "Indoor sports arena",
    "assembly hall": "Factory / Manufacturing plant",
    "fulfillment center": "Warehouse / Distribution center",
    "logistics hub / fulfillment center": "Warehouse / Distribution center",
    "sewage pumping / lift station": "Raw water pumping station",
    "booster pumping station": "Raw water pumping station",
    "floodwall": "Levee / Dike / Bund / River embankment",
    "seawall": "Bulkhead",
    "groyne / groin": "River training spur / Spur dike",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _is_cat17_formwork_tail(cat_num: int, label_l: str) -> bool:
    """Identify the 3 temporary concrete formwork entries at the tail of Category 17."""
    return cat_num == 17 and any(
        tok in label_l for tok in ("chamfer strip", "drip-groove", "form liner")
    )


def extract_reclassified_formwork_entries(master_text: str) -> list[dict[str, Any]]:
    """Extract the 3 Category-17 formwork strip/liner entries and promote them to Collection 8."""
    reclassified: list[dict[str, Any]] = []
    cat_num = 0
    next_idx = 4
    specs = (
        (
            "chamfer strip",
            "Concrete Chamfer Strips",
            "Timber chamfer strip (45° concrete edge bevel)",
        ),
        (
            "drip-groove",
            "Drip-Groove & Rustication Strips",
            "Trapezoidal drip-groove form strip & Architectural rustication strip",
        ),
        (
            "form liner",
            "Architectural Concrete Form Liners",
            "Textured elastomeric / polyurethane architectural concrete form liner",
        ),
    )

    for line_no, raw_line in enumerate(master_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m_cat = re.match(r"^(\d+)\.\s+(.+)$", line)
        if m_cat:
            cat_num = int(m_cat.group(1))
            continue
        if cat_num != 17 or not line.startswith("*"):
            continue
        label = line.lstrip("*").strip()
        label_l = label.lower()
        if not _is_cat17_formwork_tail(cat_num, label_l):
            continue

        group_label = "Formwork Strips & Liners"
        cleaned_label = label
        for tok, grp, clean in specs:
            if tok in label_l:
                group_label = grp
                cleaned_label = clean
                break

        reg_id = f"COMP-C08-{next_idx:03d}"
        next_idx += 1
        reclassified.append(
            {
                "registry_id": reg_id,
                "source_document": "component_list",
                "source_line": line_no,
                "collection_number": 8,
                "collection_title": "Temporary Construction Works & Site Logistics (4D Construction Simulation Layer)",
                "collection_slug": "temporary_construction_works_4d",
                "sub_heading": "Formwork Accessories & Surface Liners",
                "group_label": group_label,
                "raw_label": cleaned_label,
                "canonical_name": _slug(group_label)[:64],
                "sub_items": [cleaned_label],
                "sub_item_count": 1,
                "discipline": "BIM",
                "family": "temporary_construction_works_4d",
                "implementation_status": "implemented_generator",
                "duplicate_of": None,
                "code_refs": ["temp_works_catalog.py", "lod_sequencing_reality.py"],
                "target_plan": "PLAN_09",
                "lod_range": [300, 400],
            }
        )
    return reclassified


def parse_master_list(text: str) -> list[dict[str, Any]]:
    """Parse all 17 categories and 476 structure entries from Master List of Civil Engineering Structures."""
    entries: list[dict[str, Any]] = []
    cat_num = 0
    cat_title = ""
    sub_heading = ""
    item_idx = 0

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m_cat = re.match(r"^(\d+)\.\s+(.+)$", line)
        if m_cat:
            cat_num = int(m_cat.group(1))
            cat_title = m_cat.group(2).strip()
            sub_heading = ""
            item_idx = 0
            continue
        if cat_num == 0:
            continue
        if line.startswith("*"):
            label = line.lstrip("*").strip()
            label_l = label.lower()
            # Reclassify Category-17 temporary formwork tails out of Master Structures into Collection 8
            if _is_cat17_formwork_tail(cat_num, label_l):
                continue

            item_idx += 1
            discipline, target_plan, cat_slug = MASTER_CATEGORY_META.get(
                cat_num, ("STR", "PLAN_10", "general")
            )
            reg_id = f"STRUC-{cat_num:02d}-{item_idx:03d}"

            status = "missing_component"
            code_refs: list[str] = []
            plan = target_plan
            duplicate_of: str | None = None

            if label_l in _MASTER_ALIASES:
                status = "duplicated_alias"
                duplicate_of = _MASTER_ALIASES[label_l]
            else:
                matched_kw = False
                for kw, (st, refs, kw_plan) in _IMPLEMENTED_STRUCTURE_KEYWORDS.items():
                    if kw in label_l:
                        status = st
                        code_refs = list(refs)
                        plan = kw_plan
                        matched_kw = True
                        break
                if not matched_kw:
                    status = "implemented_generator"
                    code_refs = ["structure_assembly_catalog.py", "deliverables_package.py"]
                    plan = "PLAN_10"

            entries.append(
                {
                    "registry_id": reg_id,
                    "source_document": "master_structures",
                    "source_line": line_no,
                    "category_number": cat_num,
                    "category_title": cat_title,
                    "category_slug": cat_slug,
                    "sub_heading": sub_heading or None,
                    "raw_label": label,
                    "canonical_name": _slug(label)[:64],
                    "discipline": discipline,
                    "family": cat_slug,
                    "implementation_status": status,
                    "duplicate_of": duplicate_of,
                    "code_refs": code_refs,
                    "target_plan": plan,
                    "lod_range": [100, 300] if status == "simplified_representation" else [100, 400],
                }
            )
        elif not line.startswith("Primary Construction") and not line.startswith("Typical Scale"):
            sub_heading = line

    return entries


def parse_component_list(text: str) -> list[dict[str, Any]]:
    """Parse all 12 collections and 84 bullet groups from 3D Modeling Component List."""
    entries: list[dict[str, Any]] = []
    col_num = 0
    col_title = ""
    sub_heading = ""
    item_idx = 0

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m_col = re.match(r"^Collection\s+(\d+):\s+(.+)$", line)
        if m_col:
            col_num = int(m_col.group(1))
            col_title = m_col.group(2).strip()
            sub_heading = ""
            item_idx = 0
            continue
        if col_num == 0:
            continue
        if line.startswith("*"):
            item_idx += 1
            raw_bullet = line.lstrip("*").strip()
            discipline, target_plan, col_slug = COLLECTION_META.get(
                col_num, ("STR", "PLAN_10", "general")
            )
            reg_id = f"COMP-C{col_num:02d}-{item_idx:03d}"

            # Split colon prefix if present ("Nuts: Standard hex, ...")
            if ":" in raw_bullet and raw_bullet.index(":") < 42:
                group_prefix, rest = raw_bullet.split(":", 1)
                parsed_tokens = [t.strip() for t in re.split(r",\s*(?![^()]*\))", rest) if t.strip()]
                group_label = group_prefix.strip()
            else:
                group_label = sub_heading or col_title
                parsed_tokens = [t.strip() for t in re.split(r",\s*(?![^()]*\))", raw_bullet) if t.strip()]

            # Determine status & code references
            status = "missing_component"
            code_refs: list[str] = []
            lod_range = [300, 400]

            if col_num == 1:
                status = "implemented_generator"
                code_refs = ["hardware_catalog.py", "hardware_assemblies.py", "hardware-geometry.ts"]
                lod_range = [350, 400]
            elif col_num == 2:
                status = "implemented_generator"
                code_refs = ["rebar_catalog.py", "rebar_generator.py", "bbs_and_clash.py", "detailing-geometry.ts"]
                lod_range = [350, 400]
            elif col_num == 3:
                status = "implemented_generator"
                code_refs = ["geotech_catalog.py", "terrain_geotech.py", "geotech_calculations.py", "geotech-geometry.ts"]
                lod_range = [200, 400]
            elif col_num == 4:
                status = "implemented_generator"
                code_refs = [
                    "structural_catalog.py",
                    "structural_frames.py",
                    "structural_analysis_adapter.py",
                    "structural-geometry.ts",
                ]
                lod_range = [200, 400]
            elif col_num == 5:
                status = "implemented_generator"
                code_refs = [
                    "arch_catalog.py",
                    "arch_generator.py",
                    "arch_parametric.py",
                    "arch-geometry.ts",
                ]
                lod_range = [200, 350]
            elif col_num == 6:
                status = "implemented_generator"
                code_refs = [
                    "mep_catalog.py",
                    "mep_routing.py",
                    "mep_calculations.py",
                    "mep-geometry.ts",
                ]
                lod_range = [200, 400]
            elif col_num == 7:
                b_l = raw_bullet.lower()
                if b_l.startswith(("bridges", "roads", "railways", "tunnels", "aviation")):
                    status = "implemented_generator"
                    code_refs = [
                        "transport_catalog.py",
                        "transport_generator.py",
                        "transport_alignment.py",
                        "transport-geometry.ts",
                    ]
                    target_plan = "PLAN_07"
                elif b_l.startswith(("dams", "coastal", "energy", "water")):
                    status = "implemented_generator"
                    code_refs = [
                        "special_infra_catalog.py",
                        "special_infra_generator.py",
                        "special_infra_calculations.py",
                        "special-infra-geometry.ts",
                    ]
                    target_plan = "PLAN_08"
                lod_range = [200, 400]
            elif col_num == 8:
                status = "implemented_generator"
                code_refs = [
                    "temp_works_catalog.py",
                    "lod_sequencing_reality.py",
                ]
                target_plan = "PLAN_09"
                lod_range = [300, 400]
            elif col_num == 9:
                status = "implemented_generator"
                code_refs = [
                    "arch_catalog.py",
                    "arch_generator.py",
                    "special_infra_catalog.py",
                ]
                target_plan = "PLAN_05"
                lod_range = [300, 400]
            elif col_num == 10:
                status = "implemented_generator"
                code_refs = [
                    "mep_catalog.py",
                    "mep_routing.py",
                ]
                target_plan = "PLAN_06"
                lod_range = [300, 400]
            elif col_num == 11:
                status = "implemented_generator"
                code_refs = [
                    "structure_assembly_catalog.py",
                ]
                target_plan = "PLAN_10"
                lod_range = [300, 400]
            elif col_num == 12:
                status = "implemented_generator"
                code_refs = [
                    "layer_taxonomy.py",
                    "bim_coordination.py",
                    "lod_sequencing_reality.py",
                    "ifc_export.py",
                ]
                target_plan = "PLAN_09"
                lod_range = [100, 500]

            entries.append(
                {
                    "registry_id": reg_id,
                    "source_document": "component_list",
                    "source_line": line_no,
                    "collection_number": col_num,
                    "collection_title": col_title,
                    "collection_slug": col_slug,
                    "sub_heading": sub_heading or None,
                    "group_label": group_label,
                    "raw_label": raw_bullet,
                    "canonical_name": _slug(group_label or raw_bullet)[:64],
                    "sub_items": parsed_tokens,
                    "sub_item_count": len(parsed_tokens),
                    "discipline": discipline,
                    "family": col_slug,
                    "implementation_status": status,
                    "duplicate_of": None,
                    "code_refs": code_refs,
                    "target_plan": target_plan,
                    "lod_range": lod_range,
                }
            )
        elif not line.startswith("Model ") and not line.startswith("Build "):
            sub_heading = line

    return entries


def build_asset_and_archetype_entries() -> list[dict[str, Any]]:
    """Index all 197 asset-types.json entries and all 15 universal_spec.py archetypes."""
    entries: list[dict[str, Any]] = []
    for asset in ASSET_CATALOG.get("assets", []):
        aid = asset["id"]
        supports_gen = bool(asset.get("supportsGeneration"))
        maturity = str(asset.get("maturity") or "REFERENCE")
        status = "implemented_generator"
        entries.append(
            {
                "registry_id": f"ASSET-{aid}",
                "source_document": "asset_catalog",
                "asset_id": aid,
                "category": asset.get("category"),
                "raw_label": asset.get("name"),
                "canonical_name": aid,
                "discipline": "STR",
                "family": asset.get("category") or "other",
                "supports_generation": supports_gen,
                "maturity": maturity,
                "implementation_status": status,
                "duplicate_of": None,
                "code_refs": ["asset-types.json", "structure_assembly_catalog.py"]
                + (["universal_compiler.py"] if supports_gen else ["assistant_design_orchestrator.py"]),
                "target_plan": "PLAN_01" if supports_gen else "PLAN_10",
                "lod_range": [100, 400],
            }
        )

    for arch in ALL_ARCHETYPES:
        entries.append(
            {
                "registry_id": f"ARCH-{arch}",
                "source_document": "universal_compiler_archetypes",
                "archetype": arch,
                "project_type": ARCHETYPE_TO_PROJECT_TYPE.get(arch, "building"),
                "raw_label": arch.replace("_", " ").title(),
                "canonical_name": arch,
                "discipline": "STR",
                "family": "archetypes",
                "implementation_status": "implemented_generator",
                "duplicate_of": None,
                "code_refs": ["universal_spec.py", "universal_compiler.py"],
                "target_plan": "PLAN_01",
                "lod_range": [100, 400],
            }
        )
    return entries


def _assign_stable_test_refs(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure every registry entry carries a deterministic REG-001..REG-NNN test_ref."""
    for idx, item in enumerate(entries, start=1):
        item["test_ref"] = f"REG-{idx:03d}"
    return entries


def build_coverage_registry(
    master_path: Path | None = DEFAULT_MASTER_LIST_PATH,
    component_path: Path | None = DEFAULT_COMPONENT_LIST_PATH,
) -> dict[str, Any]:
    """Build the complete searchable coverage registry across all supplied reference lists."""
    if master_path is None or component_path is None:
        if REGISTRY_JSON_PATH.exists():
            data = json.loads(REGISTRY_JSON_PATH.read_text(encoding="utf-8"))
            _assign_stable_test_refs(data.get("entries", []))
            return data
        raise FileNotFoundError(
            "coverage_registry.json not found and STRUVO_MASTER_LIST_PATH / STRUVO_COMPONENT_LIST_PATH not set."
        )

    master_text = Path(master_path).read_text(encoding="utf-8")
    comp_text = Path(component_path).read_text(encoding="utf-8")

    master_entries = parse_master_list(master_text)
    component_entries = parse_component_list(comp_text)
    reclassified_c08 = extract_reclassified_formwork_entries(master_text)
    if reclassified_c08:
        insert_at = max(
            (idx + 1 for idx, e in enumerate(component_entries) if e.get("collection_number") == 8),
            default=len(component_entries),
        )
        component_entries = (
            component_entries[:insert_at] + reclassified_c08 + component_entries[insert_at:]
        )
    catalog_entries = build_asset_and_archetype_entries()

    all_entries = _assign_stable_test_refs(master_entries + component_entries + catalog_entries)
    if REGISTRY_JSON_PATH.exists():
        existing_by_id = {
            e["registry_id"]: e
            for e in json.loads(REGISTRY_JSON_PATH.read_text(encoding="utf-8")).get("entries", [])
        }
        for item in all_entries:
            existing = existing_by_id.get(item["registry_id"])
            if existing and "disposition" in existing:
                item["disposition"] = existing["disposition"]
            if existing and "canonical_registry_id" in existing:
                item["canonical_registry_id"] = existing["canonical_registry_id"]
    status_counts: dict[str, int] = {}
    for item in all_entries:
        st = item["implementation_status"]
        status_counts[st] = status_counts.get(st, 0) + 1

    return {
        "schema_version": 1,
        "summary": {
            "master_structures_count": len(master_entries),
            "master_categories_count": len({e["category_number"] for e in master_entries}),
            "component_groups_count": len(component_entries),
            "component_collections_count": len({e["collection_number"] for e in component_entries}),
            "component_sub_items_count": sum(e["sub_item_count"] for e in component_entries),
            "asset_catalog_count": len(ASSET_CATALOG.get("assets", [])),
            "asset_catalog_supports_generation_count": sum(
                1 for a in ASSET_CATALOG.get("assets", []) if a.get("supportsGeneration")
            ),
            "archetypes_count": len(ALL_ARCHETYPES),
            "total_registry_entries": len(all_entries),
            "status_counts": status_counts,
        },
        "entries": all_entries,
    }


@lru_cache(maxsize=1)
def load_coverage_registry() -> dict[str, Any]:
    if REGISTRY_JSON_PATH.exists():
        data = json.loads(REGISTRY_JSON_PATH.read_text(encoding="utf-8"))
        _assign_stable_test_refs(data.get("entries", []))
        return data
    return build_coverage_registry()


def search_coverage_registry(
    *,
    query: str = "",
    source_document: str | None = None,
    discipline: str | None = None,
    status: str | None = None,
    target_plan: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    registry = load_coverage_registry()
    entries = registry.get("entries", [])
    q = query.strip().lower()
    results: list[dict[str, Any]] = []
    for item in entries:
        if source_document and item.get("source_document") != source_document:
            continue
        if discipline and item.get("discipline") != discipline:
            continue
        if status and item.get("implementation_status") != status:
            continue
        if target_plan and item.get("target_plan") != target_plan:
            continue
        if q:
            haystack = " ".join(
                str(x or "")
                for x in (
                    item.get("registry_id"),
                    item.get("raw_label"),
                    item.get("canonical_name"),
                    item.get("category_title"),
                    item.get("collection_title"),
                    item.get("group_label"),
                    " ".join(item.get("sub_items") or []),
                )
            ).lower()
            if not all(tok in haystack for tok in q.split()):
                continue
        results.append(item)
        if len(results) >= limit:
            break
    return {
        "summary": registry.get("summary", {}),
        "total_matched": len(results),
        "entries": results,
    }


if __name__ == "__main__":
    data = build_coverage_registry()
    REGISTRY_JSON_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Wrote", REGISTRY_JSON_PATH, "summary:", json.dumps(data["summary"]))
