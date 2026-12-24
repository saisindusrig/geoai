"""Shared IFC4 / IFC4X3 semantics, CRS projection, facility routing, and Pset builders."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from app.core.engineering_constants import (
    PCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
)
from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_fastener_stress_metrics,
    compute_structural_section_properties,
    resolve_effective_profile,
)

TIER_LABELS: dict[str, str] = {
    "subsurface_foundation": "Subsurface & Foundation",
    "primary_structural_core": "Primary Structural Core",
    "internal_structural_detail": "Internal Structural Detail",
    "decks_slabs": "Decks & Slabs",
    "outer_envelope_finishes": "Outer Envelope & Civil Finishes",
}

MATERIAL_DENSITY_KG_M3: dict[str, float] = {
    "concrete": PCC_DENSITY_KG_M3,
    "steel": STEEL_DENSITY_KG_M3,
    "rebar": STEEL_DENSITY_KG_M3,
    "asphalt": 2300.0,
    "earth": 1800.0,
    "glass": 2500.0,
    "timber": 600.0,
}

MATERIAL_DISPLAY_NAMES: dict[str, str] = {
    "concrete": "Structural Concrete (M35 / M40)",
    "steel": "Structural Steel (E350 / Fe 490)",
    "rebar": "Thermo-Mechanically Treated Rebar (Fe 500D)",
    "asphalt": "Bituminous Asphalt Wearing Course",
    "earth": "Engineered Subgrade / Backfill",
    "glass": "Tempered Architectural Glazing",
    "timber": "Engineered Structural Timber / Glulam",
}

IFC4X3_CIVIL_SYSTEMS: frozenset[str] = frozenset(
    {
        "bridge",
        "flyover",
        "road",
        "highway",
        "railway",
        "rail",
        "tunnel",
        "marine",
        "coastal",
        "dams_hydraulic",
        "aviation",
        "airport",
        "geotechnical",
    }
)


def resolve_ifc_schema(document: dict[str, Any], schema: str = "auto") -> str:
    """Resolve effective schema ('IFC4' or 'IFC4X3') while preserving legacy IFC4 defaults."""
    raw = str(schema or "auto").strip().upper()
    if raw in ("IFC4X3", "IFC4X3_ADD2", "4.3"):
        return "IFC4X3"
    if raw == "IFC4":
        return "IFC4"
    doc_meta = document.get("metadata") or {}
    meta_schema = str(doc_meta.get("ifc_schema") or "").strip().upper()
    if meta_schema in ("IFC4X3", "IFC4X3_ADD2", "4.3"):
        return "IFC4X3"
    if meta_schema == "IFC4":
        return "IFC4"
    if bool(doc_meta.get("steel_governance")) or bool(doc_meta.get("is800_governance")):
        return "IFC4X3"
    return "IFC4"


_SUPPORTED_VERTICAL_DATUMS = {"ellipsoidal", "MSL", "survey", "local", "unknown"}
_SUPPORTED_GEOID_GRIDS = {"EGM96", "EGM2008", "IN_GEOID", "GEOID"}


def _normalize_vertical_datum(raw: Any) -> str:
    txt = str(raw or "").strip()
    low = txt.lower()
    if not low or low == "unknown":
        return "unknown"
    if low in ("ellipsoidal", "wgs84_ellipsoidal", "gps_ellipsoidal", "hae"):
        return "ellipsoidal"
    if low in ("msl", "orthometric", "egm96", "egm2008", "navd88", "gts_msl"):
        return "MSL"
    if low in ("survey", "benchmark", "site_survey"):
        return "survey"
    if low in ("local", "project_local"):
        return "local"
    return txt


def resolve_crs_metadata(
    origin: dict[str, Any] | None = None,
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute Three-Frame CRS (WGS84 -> Projected UTM -> Local ENU) & Indian vertical datum metadata.

    Enforces vertical-datum safety:
    - Tags vertical datum explicitly (ellipsoidal, MSL, survey, local, unknown).
    - Preserves 'unknown' as unverified and NEVER fabricates 0.0 m for missing elevation.
    - Prohibits automatic conversion between ellipsoidal and MSL heights without a supported geoid grid.
    """
    orig = origin or (document or {}).get("origin") or {}
    site_ctx = (document or {}).get("site_context") or {}
    gen_frame = ((document or {}).get("metadata") or {}).get("coordinate_frame") or {}
    gen_vert = gen_frame.get("vertical") if isinstance(gen_frame.get("vertical"), dict) else {}

    lat_raw = orig.get("lat")
    lng_raw = orig.get("lng")
    lat = float(lat_raw) if lat_raw is not None else 0.0
    lng = float(lng_raw) if lng_raw is not None else 0.0
    has_geo = lat_raw is not None and lng_raw is not None and (abs(lat) > 1e-6 or abs(lng) > 1e-6)

    raw_vdatum = orig.get("vertical_datum") or site_ctx.get("vertical_datum") or gen_vert.get("kind")
    vertical_datum = _normalize_vertical_datum(raw_vdatum) if raw_vdatum is not None else "unknown"

    target_vdatum_raw = orig.get("target_vertical_datum") or site_ctx.get("target_vertical_datum")
    geoid_grid = str(orig.get("geoid_grid") or site_ctx.get("geoid_grid") or "").strip().upper() or None
    if target_vdatum_raw is not None:
        target_vdatum = _normalize_vertical_datum(target_vdatum_raw)
        if {vertical_datum, target_vdatum} == {"ellipsoidal", "MSL"} and geoid_grid not in _SUPPORTED_GEOID_GRIDS:
            raise ValueError(
                f"Prohibited vertical datum conversion from {vertical_datum!r} to {target_vdatum!r} "
                "without an attached supported geoid grid (EGM96, EGM2008, IN_GEOID)."
            )

    raw_elev = orig.get("elevation_m")
    if raw_elev is None:
        raw_elev = site_ctx.get("ground_elevation_m")
    if raw_elev is None and gen_vert.get("kind") != "unknown":
        raw_elev = gen_vert.get("elevation_m")

    if raw_elev is None or vertical_datum == "unknown" and orig.get("elevation_m") is None and site_ctx.get("ground_elevation_m") is None:
        elev: float | None = None
        orthogonal_height: float | None = None
        vertical_verified = False
    else:
        elev = float(raw_elev)
        if raw_vdatum is None:
            vertical_datum = "MSL"
        vertical_verified = vertical_datum != "unknown"
        orthogonal_height = round(elev, 3) if vertical_verified else None

    heading_deg = float(orig.get("heading_deg") or 0.0)
    crs_raw = str(orig.get("crs") or site_ctx.get("crs") or "").strip()

    zone = int((lng + 180.0) // 6.0) + 1 if -180.0 <= lng <= 180.0 else 43
    hemi = "N" if lat >= 0.0 else "S"
    default_epsg = (32600 + zone) if lat >= 0.0 else (32700 + zone)

    epsg_match = re.search(r"EPSG\s*:\s*(\d+)", crs_raw, re.IGNORECASE)
    if epsg_match and int(epsg_match.group(1)) != 4326:
        projected_crs = f"EPSG:{epsg_match.group(1)}"
        proj_epsg_num = int(epsg_match.group(1))
        map_proj = "UTM"
    elif has_geo:
        projected_crs = f"EPSG:{default_epsg}"
        proj_epsg_num = default_epsg
        map_proj = "UTM"
    else:
        projected_crs = crs_raw or "EPSG:3857"
        proj_epsg_num = 3857
        map_proj = "LocalGrid"

    eastings = 0.0
    northings = 0.0
    if has_geo:
        try:
            from app.services.geospatial.crs import wgs84_to_project

            ex, ny = wgs84_to_project(lat, lng, proj_epsg_num)
            eastings = round(float(ex), 3)
            northings = round(float(ny), 3)
        except Exception:
            lon0 = (zone - 1) * 6.0 - 180.0 + 3.0
            lat_r = math.radians(lat)
            dlon_r = math.radians(lng - lon0)
            a_wgs = 6378137.0
            eastings = round(500000.0 + a_wgs * math.cos(lat_r) * dlon_r, 3)
            northings = round(a_wgs * lat_r + (0.0 if lat >= 0.0 else 10_000_000.0), 3)

    addr_raw = orig.get("address") or site_ctx.get("address") or {}
    postal_address = {
        "street": str(addr_raw.get("street") or site_ctx.get("address_line") or "").strip(),
        "city": str(addr_raw.get("city") or site_ctx.get("city") or "").strip(),
        "region": str(addr_raw.get("state") or addr_raw.get("region") or site_ctx.get("state") or "").strip(),
        "postal_code": str(addr_raw.get("postal_code") or "").strip(),
        "country": str(addr_raw.get("country") or site_ctx.get("country") or "").strip(),
    }

    head_rad = math.radians(heading_deg)
    return {
        "lat": lat,
        "lng": lng,
        "has_geographic_origin": has_geo,
        "elevation_m": elev,
        "heading_deg": heading_deg,
        "projected_crs": projected_crs,
        "geodetic_datum": "WGS84",
        "vertical_datum": vertical_datum,
        "vertical_verified": vertical_verified,
        "geoid_grid": geoid_grid,
        "map_projection": map_proj,
        "map_zone": f"{zone}{hemi}",
        "eastings": eastings,
        "northings": northings,
        "orthogonal_height": orthogonal_height,
        "x_axis_abscissa": round(math.cos(head_rad), 6),
        "x_axis_ordinate": round(math.sin(head_rad), 6),
        "true_north_x": round(-math.sin(head_rad), 6),
        "true_north_y": round(math.cos(head_rad), 6),
        "postal_address": postal_address,
        "prefer_rigid_operation": str(orig.get("coordinate_operation") or "").strip().lower() == "rigid",
    }


def resolve_facility_spec(document: dict[str, Any], schema: str) -> dict[str, Any]:
    """Select spatial root facility entity (IfcBuilding in IFC4; civil facilities in IFC4X3)."""
    if schema != "IFC4X3":
        return {
            "entity": "IfcBuilding",
            "part_entity": "IfcBuildingStorey",
            "predefined_type": None,
            "object_type": None,
            "usage_type": None,
        }

    sys_kind = str(document.get("system") or document.get("project_type") or "").strip().lower()
    spec = document.get("spec") if isinstance(document.get("spec"), dict) else {}
    comps = document.get("components") or []

    if sys_kind in ("bridge", "flyover"):
        has_stays = any("cable_stay" in str((c.get("universal") or {}).get("geometry", {}).get("profile") or c.get("category") or "") for c in comps)
        form = str(spec.get("bridge_form") or "").lower()
        ptype = "CABLE_STAYED" if (has_stays or "stay" in form) else ("ARCHED" if "arch" in form else "GIRDER")
        return {
            "entity": "IfcBridge",
            "part_entity": "IfcBridgePart",
            "predefined_type": ptype,
            "object_type": None,
            "usage_type": "LONGITUDINAL",
        }
    if sys_kind in ("road", "highway", "aviation", "airport"):
        return {
            "entity": "IfcRoad",
            "part_entity": "IfcRoadPart",
            "predefined_type": "USERDEFINED",
            "object_type": "AIRFIELD" if sys_kind in ("aviation", "airport") else "HIGHWAY",
            "usage_type": "LONGITUDINAL",
        }
    if sys_kind in ("railway", "rail"):
        return {
            "entity": "IfcRailway",
            "part_entity": "IfcRailwayPart",
            "predefined_type": "USERDEFINED",
            "object_type": "RAIL_CORRIDOR",
            "usage_type": "LONGITUDINAL",
        }
    if sys_kind in ("marine", "coastal"):
        return {
            "entity": "IfcMarineFacility",
            "part_entity": "IfcMarinePart",
            "predefined_type": "BREAKWATER",
            "object_type": None,
            "usage_type": "LONGITUDINAL",
        }
    if sys_kind == "tunnel":
        return {
            "entity": "IfcTunnel",
            "part_entity": "IfcFacilityPartCommon",
            "predefined_type": None,
            "object_type": "TUNNEL",
            "usage_type": "LONGITUDINAL",
        }
    if sys_kind in ("dams_hydraulic", "water_treatment", "water", "geotechnical"):
        return {
            "entity": "IfcFacility",
            "part_entity": "IfcFacilityPartCommon",
            "predefined_type": None,
            "object_type": sys_kind.upper(),
            "usage_type": "LONGITUDINAL",
        }
    return {
        "entity": "IfcBuilding",
        "part_entity": "IfcBuildingStorey",
        "predefined_type": None,
        "object_type": None,
        "usage_type": None,
    }


def classify_tier(comp: dict[str, Any]) -> str:
    tier = comp.get("structural_tier")
    if tier in TIER_LABELS:
        return str(tier)
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    if any(
        k in cat
        for k in (
            "rebar",
            "pt_duct",
            "gusset",
            "bolt",
            "fastener",
            "shear_stud",
            "stiffener",
            "base_plate",
            "baseplate",
            "end_plate",
            "endplate",
            "continuity_plate",
            "doubler_plate",
            "splice_plate",
            "shear_lug",
            "shear_key",
            "weld",
            "anchor_bolt",
            "grout",
        )
    ):
        return "internal_structural_detail"
    if any(k in cat for k in ("pile", "footing", "raft", "plinth", "abutment", "wingwall", "blinding", "excav", "found", "grading")):
        return "subsurface_foundation"
    if any(k in cat for k in ("deck", "slab", "stair", "ramp", "cantilever")):
        return "decks_slabs"
    if any(k in cat for k in ("railing", "barrier", "asphalt", "road", "cladding", "glazing", "facade", "roof", "marking", "lighting", "drain", "pipe", "wall")):
        return "outer_envelope_finishes"
    return "primary_structural_core"


def classify_ifc_entity(
    tier: str,
    category: str,
    comp: dict[str, Any] | None = None,
    *,
    schema: str = "IFC4",
) -> str:
    """Map component role/category to IFC4 or IFC4X3 class without breaking legacy entity tests."""
    cat = category.lower()
    if isinstance(comp, dict):
        univ = comp.get("universal")
        if isinstance(univ, dict):
            ifc_raw = str((univ.get("bim") or {}).get("ifc_entity") or "").upper()
            if schema == "IFC4X3":
                if "rail" in cat and "railing" not in cat and "sleeper" not in cat and "turnout" not in cat and ifc_raw != "IFCTRACKELEMENT":
                    return "IFCRAIL"
                if "borehole" in cat:
                    return "IFCBOREHOLE"
                if "stratum" in cat or "subgrade" in cat or "soil" in cat:
                    return "IFCGEOTECHNICALSTRATUM"
                if "pavement" in cat or "asphalt" in cat or "ballast" in cat or "wearing" in cat:
                    return "IFCCOURSE"
            if ifc_raw.startswith("IFC") and len(ifc_raw) > 3:
                if schema == "IFC4X3":
                    ifc_raw = {
                        "IFCWALLSTANDARDCASE": "IFCWALL",
                        "IFCSLABSTANDARDCASE": "IFCSLAB",
                        "IFCBEAMSTANDARDCASE": "IFCBEAM",
                        "IFCCOLUMNSTANDARDCASE": "IFCCOLUMN",
                    }.get(ifc_raw, ifc_raw)
                return ifc_raw

    if schema == "IFC4X3":
        if "rail" in cat and "railing" not in cat and "sleeper" not in cat:
            return "IFCRAIL"
        if "borehole" in cat:
            return "IFCBOREHOLE"
        if "stratum" in cat or "subgrade" in cat:
            return "IFCGEOTECHNICALSTRATUM"
        if "pavement" in cat or "asphalt" in cat or "ballast" in cat:
            return "IFCCOURSE"

    if tier == "subsurface_foundation":
        if "pile_cap" in cat or "footing" in cat or "raft" in cat or "plinth" in cat or "blinding" in cat:
            return "IFCFOOTING"
        if "pile" in cat:
            return "IFCPILE"
        if "abutment" in cat or "wingwall" in cat:
            return "IFCWALL"
        return "IFCFOOTING"
    if tier == "primary_structural_core":
        if "column" in cat or ("pier" in cat and "pier_cap" not in cat):
            return "IFCCOLUMN"
        if "beam" in cat or "girder" in cat or "pier_cap" in cat:
            return "IFCBEAM"
        if "shear" in cat or "core" in cat:
            return "IFCWALL"
        if "bearing" in cat or "expansion_joint" in cat:
            return "IFCBEARING"
        return "IFCMEMBER"
    if tier == "internal_structural_detail":
        if "pt_duct" in cat or "tendon" in cat:
            return "IFCTENDON"
        meta = comp.get("metadata") if isinstance(comp, dict) and isinstance(comp.get("metadata"), dict) else {}
        cname = str(comp.get("name") or "").lower() if isinstance(comp, dict) else ""
        if "weld" in cat or "weld" in cname or meta.get("weld_type") or meta.get("is_weld"):
            return "IFCFASTENER"
        if any(
            tok in cat or tok in cname
            for tok in (
                "plate",
                "gusset",
                "stiffener",
                "shear_lug",
                "shear_key",
                "fin_plate",
                "cleat",
                "haunch",
            )
        ) or meta.get("column_baseplate") or meta.get("plate_role"):
            return "IFCPLATE"
        if any(
            tok in cat or tok in cname
            for tok in ("bolt", "fastener", "shear_stud", "stud", "anchor", "hsfg", "screw")
        ) or meta.get("hsfg_bolt_group") or meta.get("anchor_bolt_group") or meta.get("composite_shear_studs"):
            return "IFCMECHANICALFASTENER"
        if "grout" in cat:
            return "IFCFOOTING"
        return "IFCREINFORCINGBAR"
    if tier == "decks_slabs":
        if "stair" in cat:
            return "IFCSTAIR"
        if "ramp" in cat:
            return "IFCRAMP"
        if "shell" in cat or "dome" in cat or "canopy" in cat:
            return "IFCROOF"
        return "IFCSLAB"
    if "railing" in cat or "barrier" in cat:
        return "IFCRAILING"
    if "curtain" in cat or "glaz" in cat or "cladding" in cat or "facade" in cat:
        return "IFCCURTAINWALL"
    if "roof" in cat or "shell" in cat or "dome" in cat or "canopy" in cat:
        return "IFCROOF"
    if "wall" in cat or "masonry" in cat or "partition" in cat:
        return "IFCWALL"
    return "IFCCOVERING"


def canonical_material_family(comp: dict[str, Any]) -> str:
    """Return canonical lowercase MaterialFamily for IDS v2."""
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_mat = u.get("material") if isinstance(u.get("material"), dict) else {}
    mat = comp.get("material") if isinstance(comp.get("material"), dict) else {}
    raw = str(
        comp.get("material_family")
        or u_mat.get("family")
        or mat.get("family")
        or mat.get("name")
        or ""
    ).strip().lower()
    if raw in ("steel", "rebar", "structural_steel") or "steel" in raw or "rebar" in raw or "iron" in raw:
        return "steel"
    if raw in ("concrete", "rcc", "pcc") or "concrete" in raw or "cement" in raw or "grout" in raw:
        return "concrete"
    if raw in ("timber", "wood", "glulam", "clt") or "timber" in raw or "glulam" in raw or "clt" in raw or "wood" in raw:
        return "timber"
    if raw in ("aluminum", "aluminium") or "alum" in raw:
        return "aluminum"
    if "composite" in raw:
        return "composite"
    if raw in ("masonry", "brick", "aac", "block") or "masonry" in raw or "brick" in raw:
        return "masonry"
    if raw in ("earth", "earthwork", "soil", "clay", "sand", "rock", "gravel", "subgrade") or "soil" in raw or "earth" in raw:
        return "earth"
    return "other"


def canonical_discipline(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> str:
    """Return canonical lowercase Discipline for IDS v2."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_bim = u.get("bim") if isinstance(u.get("bim"), dict) else {}
    u_bim_props = u_bim.get("properties") if isinstance(u_bim.get("properties"), dict) else {}
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
    u_eng = u.get("engineering") if isinstance(u.get("engineering"), dict) else {}
    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    cid = str(comp.get("catalog_id") or (comp.get("identity") or {}).get("catalog_id") or (u.get("identity") or {}).get("catalog_id") or "").strip().lower()
    mat_fam = canonical_material_family(comp)
    raw = str(
        u_bim_props.get("Discipline")
        or comp.get("discipline")
        or meta.get("discipline")
        or u_eng.get("discipline")
        or ""
    ).strip().lower()

    if raw in ("structural_steel", "structural_rcc", "mepf", "civil_alignment", "timber", "architecture", "geotech"):
        return raw
    if raw in ("mep", "hvac", "electrical", "plumbing", "fire"):
        return "mepf"
    if raw in ("arch", "architectural"):
        return "architecture"
    if raw in ("geo", "geotechnical"):
        return "geotech"
    if raw in ("civil", "alignment", "highway", "road", "rail", "railway", "transport"):
        return "civil_alignment"
    if raw in ("timber", "glulam", "clt"):
        return "timber"
    if raw in ("steel", "is800", "aisc", "ec3"):
        return "structural_steel"
    if raw in ("rcc", "concrete"):
        return "structural_rcc"

    hay = f"{cat} {cid}"
    if mat_fam == "timber" or any(k in hay for k in ("timber", "glulam", "clt")):
        return "timber"
    if u_geom.get("service_discipline") or any(k in hay for k in ("mep", "hvac", "duct", "pipe", "cable", "sprinkler", "ahu", "chiller", "electrical", "plumbing")):
        return "mepf"
    if u_geom.get("chainage_start_m") is not None or any(k in hay for k in ("alignment", "road", "highway", "rail", "pavement", "asphalt", "ballast", "sleeper", "runway", "culvert")):
        return "civil_alignment"
    if mat_fam == "earth" or any(k in hay for k in ("borehole", "stratum", "subgrade", "slope", "soil")):
        return "geotech"
    if (
        (
            mat_fam == "steel"
            or is_steel_is800_component(comp, document)
            or any(k in hay for k in ("steel", "ismb", "ismc", "i_section", "purlin", "girt", "truss", "base_plate", "gusset"))
        )
        and "rebar" not in hay
        and "tendon" not in hay
        and "rcc" not in hay
        and mat_fam != "concrete"
    ):
        return "structural_steel"
    if mat_fam == "concrete" or "rebar" in hay or "tendon" in hay or any(k in hay for k in ("footing", "pile", "pier", "slab", "column", "beam", "girder", "foundation", "raft")):
        return "structural_rcc"
    if any(k in hay for k in ("wall", "door", "window", "curtain", "roof", "stair", "ramp", "railing", "covering", "arch", "masonry")):
        return "architecture"
    return "structural_rcc"


def _resolve_component_ur(comp: dict[str, Any]) -> float:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_bim = u.get("bim") if isinstance(u.get("bim"), dict) else {}
    u_bim_props = u_bim.get("properties") if isinstance(u_bim.get("properties"), dict) else {}
    mtb = meta.get("math_to_bim") if isinstance(meta.get("math_to_bim"), dict) else {}
    for cand in (
        u_bim_props.get("CodeUtilizationRatio"),
        mtb.get("UR_max"),
        meta.get("utilization_ratio"),
        meta.get("UR_max"),
        meta.get("utilization"),
    ):
        if cand is not None and not isinstance(cand, bool):
            try:
                val = float(cand)
                if math.isfinite(val) and val >= 0.0:
                    return round(val, 4)
            except (TypeError, ValueError):
                pass
    return 0.0


def build_universal_pset_v2_fields(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build required Pset_StruvoCivil_UniversalComponent v2 properties (always non-empty)."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") if isinstance((document or {}).get("metadata"), dict) else {}
    gov = doc_meta.get("governance") if isinstance(doc_meta.get("governance"), dict) else {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_id = u.get("identity") if isinstance(u.get("identity"), dict) else {}
    u_bim = u.get("bim") if isinstance(u.get("bim"), dict) else {}
    u_eng = u.get("engineering") if isinstance(u.get("engineering"), dict) else {}
    ident = comp.get("identity") if isinstance(comp.get("identity"), dict) else {}

    comp_id = str(comp.get("id") or u_id.get("component_id") or comp.get("name") or "comp-1").strip() or "comp-1"
    cat_id = str(
        comp.get("catalog_id")
        or ident.get("catalog_id")
        or u_id.get("catalog_id")
        or meta.get("catalog_id")
        or comp.get("category")
        or "custom.component"
    ).strip() or "custom.component"
    if cat_id.upper() in ("TBD", "N/A", "NA", "UNKNOWN", "TODO", "NONE", "NULL"):
        cat_id = "custom.component"

    req_lod_raw = u_bim.get("requested_lod") or meta.get("requested_lod") or 300
    ach_lod_raw = u_bim.get("achieved_lod") or meta.get("achieved_lod") or 200
    req_lod = max(100, min(500, int(req_lod_raw)))
    ach_lod = max(100, min(500, int(ach_lod_raw)))

    design_status = str(
        meta.get("readiness_state")
        or gov.get("readiness_state")
        or doc_meta.get("readiness_state")
        or u_eng.get("engineering_status")
        or "PRELIMINARY"
    ).strip() or "PRELIMINARY"
    if design_status.upper() in ("TBD", "N/A", "NA", "UNKNOWN", "TODO", "NONE", "NULL"):
        design_status = "PRELIMINARY"

    return {
        "ComponentId": comp_id,
        "Discipline": canonical_discipline(comp, document),
        "CatalogId": cat_id,
        "MaterialFamily": canonical_material_family(comp),
        "RequestedLOD": req_lod,
        "AchievedLOD": ach_lod,
        "DesignStatus": design_status,
        "CodeUtilizationRatio": _resolve_component_ur(comp),
    }


def build_universal_pset_dict(c: dict[str, Any], document: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build Pset_StruvoCivil_UniversalComponent property map shared across IFC4 & IFC4X3 exporters."""
    u = c.get("universal") or {}
    bim = u.get("bim") or {}
    cad = c.get("cad") or {}
    geom = u.get("geometry") or {}
    u_id = u.get("identity") or {}
    u_eng = u.get("engineering") or {}
    u_qty = u.get("quantities") or {}

    props: dict[str, Any] = dict(bim.get("properties") or {})
    for block in (u_id, u.get("construction"), geom, bim, u_eng):
        for key, value in (block or {}).items():
            if isinstance(value, (str, int, float, bool)):
                props["".join(word.capitalize() for word in key.split("_"))] = value

    v2_fields = build_universal_pset_v2_fields(c, document)
    props.update(
        ComponentId=v2_fields["ComponentId"],
        Discipline=v2_fields["Discipline"],
        CatalogId=v2_fields["CatalogId"],
        MaterialFamily=v2_fields["MaterialFamily"],
        Family=u_id.get("family"),
        Variant=u_id.get("variant"),
        RequestedLOD=v2_fields["RequestedLOD"],
        AchievedLOD=v2_fields["AchievedLOD"],
        DesignStatus=v2_fields["DesignStatus"],
        CodeUtilizationRatio=v2_fields["CodeUtilizationRatio"],
        CatalogEntity=str(bim.get("ifc_entity") or "").upper(),
        GeometryVersion=cad.get("version") or "universal-param/1",
        DimensionSource=cad.get("source") or geom.get("dimension_source"),
        QuantityMethod=cad.get("method") or "parametric",
        Assumptions=" | ".join(cad.get("assumptions") or []),
        MissingEvidence=", ".join(u_eng.get("missing_evidence") or []),
    )
    if u_qty.get("volume_m3") is not None:
        props["AnalyticalVolumeM3"] = round(float(u_qty["volume_m3"]), 6)
    if u_qty.get("mass_kg") is not None:
        props["AnalyticalMassKg"] = round(float(u_qty["mass_kg"]), 4)
    rmodel = (c.get("metadata") or {}).get("reinforcement_model")
    if isinstance(rmodel, dict) and (rmodel.get("bars") or rmodel.get("bar_count")):
        bars_rm = rmodel.get("bars") or []
        bar_cnt = (
            int(rmodel["bar_count"])
            if rmodel.get("bar_count") is not None
            else sum(int(b.get("count") or 1) for b in bars_rm)
        )
        tot_wt = (
            float(rmodel["total_weight_kg"])
            if rmodel.get("total_weight_kg") is not None
            else sum(float(b.get("weight_kg") or 0.0) * int(b.get("count") or 1) for b in bars_rm)
        )
        props["ReinforcementCodeProfile"] = str(rmodel.get("code_profile_id") or "")
        props["ReinforcementBarCount"] = bar_cnt
        props["ReinforcementTotalWeightKg"] = round(tot_wt, 2)

    eff_p = resolve_effective_profile(
        str(geom.get("profile") or cad.get("profile") or ""),
        str(u_id.get("catalog_id") or ""),
        str(u_id.get("variant") or ""),
    )
    if eff_p:
        props["EffectiveProfile"] = eff_p

    if cad.get("section"):
        sec = cad["section"]
        props.update(
            MomentOfInertiaYM4=sec.get("iy_m4"),
            MomentOfInertiaZM4=sec.get("iz_m4"),
            SectionAreaM2=sec.get("area_m2"),
        )
    elif eff_p in (
        "i_section",
        "h_section",
        "plate_girder",
        "castellated_beam",
        "tapered_peb",
        "c_channel",
        "l_angle",
        "t_section",
        "z_purlin",
        "shs_tube",
        "rhs_tube",
        "chs_tube",
        "rcc_beam",
        "rcc_column",
        "glulam_member",
        "clt_panel",
    ):
        sp = compute_structural_section_properties(UniversalGeometryMeta.model_validate({**geom, "profile": eff_p}))
        props.update(
            SectionAreaM2=round(sp["A_m2"], 6),
            MomentOfInertiaYM4=sp["Iy_m4"],
            MomentOfInertiaZM4=sp["Iz_m4"],
            PlasticModulusYM3=sp["Zpy_m3"],
            TorsionalConstantJM4=sp["J_m4"],
        )

    if eff_p in (
        "hex_bolt",
        "tc_bolt",
        "anchor_bolt",
        "socket_screw",
        "threaded_rod",
        "screw",
        "anchor",
    ) and geom.get("diameter_mm"):
        metrics = compute_fastener_stress_metrics(UniversalGeometryMeta.model_validate({**geom, "profile": eff_p}))
        props["ThreadPitchMm"] = metrics["pitch_mm"]
        props["TensileStressAreaMm2"] = metrics["tensile_stress_area_mm2"]
        props["MinorDiameterMm"] = metrics["core_diameter_d3_mm"]

    return props


def resolve_plate_role(comp: dict[str, Any]) -> str:
    """Resolve steel plate semantic role: END_PLATE | GUSSET_PLATE | BASE_PLATE | STIFFENER_PLATE."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    explicit = str(meta.get("plate_role") or meta.get("plate_type") or "").strip().upper()
    if explicit in ("END_PLATE", "GUSSET_PLATE", "BASE_PLATE", "STIFFENER_PLATE"):
        return explicit
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    name = str(comp.get("name") or comp.get("id") or "").lower()
    hay = f"{cat} {name}"
    if meta.get("column_baseplate") or meta.get("bearing_masonry_plate") or "baseplate" in hay or "base_plate" in hay:
        return "BASE_PLATE"
    if "end_plate" in hay or "endplate" in hay or meta.get("moment_end_plate"):
        return "END_PLATE"
    if (
        meta.get("baseplate_stiffener")
        or meta.get("plate_girder_stiffener")
        or meta.get("continuity_plate")
        or meta.get("doubler_plate")
        or meta.get("kink_stiffener")
        or "stiffener" in hay
        or "continuity" in hay
        or "doubler" in hay
    ):
        return "STIFFENER_PLATE"
    return "GUSSET_PLATE"


def resolve_mechanical_fastener_type(comp: dict[str, Any]) -> str:
    """Resolve IFC4/IFC4X3 IfcMechanicalFastenerTypeEnum: BOLT | STUDSHEARCONNECTOR | ANCHORBOLT."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    explicit = str(meta.get("fastener_predefined_type") or meta.get("ifc_predefined_type") or "").strip().upper()
    if explicit in ("BOLT", "STUDSHEARCONNECTOR", "ANCHORBOLT"):
        return explicit
    u_bim = (comp.get("universal") or {}).get("bim") or {}
    u_pre = str(u_bim.get("ifc_predefined_type") or "").strip().upper()
    if u_pre in ("BOLT", "STUDSHEARCONNECTOR", "ANCHORBOLT"):
        return u_pre
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    name = str(comp.get("name") or comp.get("id") or "").lower()
    hay = f"{cat} {name}"
    if meta.get("composite_shear_studs") or "shear_stud" in hay or "stud" in hay:
        return "STUDSHEARCONNECTOR"
    if meta.get("anchor_bolt_group") or "anchor" in hay:
        return "ANCHORBOLT"
    return "BOLT"


def resolve_weld_type(comp: dict[str, Any]) -> str:
    """Resolve steel weld category: SHOP_WELD | SITE_WELD."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    raw = str(meta.get("weld_type") or meta.get("weld_category") or "").strip().upper()
    if raw in ("SHOP_WELD", "SITE_WELD"):
        return raw
    if raw in ("FIELD", "SITE", "FIELD_WELD"):
        return "SITE_WELD"
    hay = f"{comp.get('name', '')} {comp.get('category', '')}".lower()
    if "site" in hay or "field" in hay:
        return "SITE_WELD"
    return "SHOP_WELD"


def is_steel_is800_component(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> bool:
    """Return True when component should carry Pset_StruvoIS800 metadata."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    mat_fam = str(comp.get("material_family") or "").lower()
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    if any(
        meta.get(k) is not None
        for k in (
            "math_to_bim",
            "steel_profile",
            "steel_grade",
            "piece_mark",
            "PieceMark",
            "column_baseplate",
            "hsfg_bolt_group",
            "anchor_bolt_group",
            "composite_shear_studs",
            "weld_type",
        )
    ):
        return True
    if mat_fam == "steel":
        return True
    if cat in ("steel", "base_plates", "gusset_plates", "bolts_fasteners", "shear_studs", "stiffeners"):
        return True
    u_mat = ((comp.get("universal") or {}).get("material") or {}).get("family", "")
    if str(u_mat).lower() == "steel":
        return True
    doc_meta = (document or {}).get("metadata") or {}
    return bool(doc_meta.get("steel_governance")) and mat_fam in ("", "steel")


def _parse_grade_and_subgrade(raw_grade: str) -> tuple[str, str]:
    txt = str(raw_grade or "E250BR").strip()
    cleaned = txt.replace("IS2062_", "").replace("IS 2062 ", "").strip()
    upper = cleaned.upper()
    for z in ("_Z35", "_Z25", "_Z15", "Z35", "Z25", "Z15"):
        if upper.endswith(z):
            upper = upper[: -len(z)].strip("_ ")
            cleaned = cleaned[: len(upper)]
            break
    if upper.startswith("YST"):
        return f"YSt{''.join(c for c in upper if c.isdigit()) or '310'}", "STANDARD"
    if upper in ("SS304L", "SS316L", "DUPLEX2205"):
        return cleaned, "STANDARD"
    for base in ("E450", "E410", "E350W", "E350", "E300", "E275", "E250"):
        if upper.startswith(base):
            sub = upper[len(base) :].lstrip("_- ") or "BR"
            return base, sub
    return cleaned or "E250", "BR"


def _infer_plate_thickness_mm(comp: dict[str, Any], meta: dict[str, Any]) -> float:
    if meta.get("thickness_mm") is not None:
        return float(meta["thickness_mm"])
    u_g = (comp.get("universal") or {}).get("geometry") or {}
    if u_g.get("thickness_mm") is not None:
        return float(u_g["thickness_mm"])
    sz = (comp.get("geometry") or {}).get("size")
    if isinstance(sz, (list, tuple)) and len(sz) >= 3:
        return min(float(sz[0]), float(sz[1]), float(sz[2])) * 1000.0
    return 12.0


def build_struvo_is800_pset_dict(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
    *,
    ifc_entity: str | None = None,
) -> dict[str, Any]:
    """Build Pset_StruvoIS800 property map for IFC4X3 steel members, plates, fasteners & assemblies."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") or {}
    gov = doc_meta.get("governance") if isinstance(doc_meta.get("governance"), dict) else {}
    mtb = meta.get("math_to_bim") if isinstance(meta.get("math_to_bim"), dict) else {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_mat = u.get("material") or {}
    u_bim_props = (u.get("bim") or {}).get("properties") or {}
    u_con = u.get("construction") or {}

    section_lbl = str(meta.get("section_label") or comp.get("name") or "").upper()
    default_ed = "SP6_1964"
    if "CHS" in section_lbl:
        default_ed = "IS1161_2014"
    elif "RHS" in section_lbl or "SHS" in section_lbl:
        default_ed = "IS4923_1997"
    elif "PURLIN" in section_lbl or "Z_" in section_lbl:
        default_ed = "IS801_COLD"
    catalog_edition = str(meta.get("catalog_edition") or doc_meta.get("catalog_edition") or default_ed)

    raw_grade = str(meta.get("steel_grade") or u_mat.get("grade") or doc_meta.get("steel_grade") or "E250BR")
    steel_grade, parsed_sub = _parse_grade_and_subgrade(raw_grade)
    sub_grade = str(meta.get("sub_grade") or doc_meta.get("sub_grade") or parsed_sub or "BR")

    z_qual = meta.get("z_quality_grade") or meta.get("z_quality") or doc_meta.get("z_quality_grade")
    if not z_qual:
        eff_cls = (ifc_entity or "").upper()
        if eff_cls == "IFCPLATE":
            t_mm = _infer_plate_thickness_mm(comp, meta)
            if t_mm >= 40.0:
                z_qual = "Z35"
            elif t_mm >= 25.0:
                z_qual = "Z25"
            else:
                z_qual = "STANDARD"
        else:
            z_qual = "STANDARD"
    z_quality_grade = str(z_qual).upper()
    if z_quality_grade in ("NONE", "N/A", "UNKNOWN", ""):
        z_quality_grade = "STANDARD"

    gov_limit_state = str(
        mtb.get("governing_limit_state")
        or meta.get("governing_limit_state")
        or meta.get("code_clause")
        or "IS 800:2007 Cl. 8.2 / Sec. 7"
    )

    ur_raw = (
        mtb.get("UR_max")
        if mtb.get("UR_max") is not None
        else (
            meta.get("utilization_ratio")
            if meta.get("utilization_ratio") is not None
            else (
                meta.get("utilization")
                if meta.get("utilization") is not None
                else u_bim_props.get("CodeUtilizationRatio")
            )
        )
    )
    utilization_ratio = float(ur_raw) if ur_raw is not None else 0.0
    if not math.isfinite(utilization_ratio) or utilization_ratio < 0.0:
        utilization_ratio = 0.0

    allowed_readiness = {
        "CONCEPTUAL",
        "PRELIMINARY",
        "DETAILED",
        "COMPUTATIONALLY_VERIFIED",
        "PROFESSIONALLY_APPROVED",
    }
    raw_ready = str(
        meta.get("readiness_state")
        or gov.get("readiness_state")
        or doc_meta.get("readiness_state")
        or ("DETAILED" if (mtb or doc_meta.get("steel_governance")) else "PRELIMINARY")
    ).strip().upper()
    readiness_state = raw_ready if raw_ready in allowed_readiness else "DETAILED"

    raw_hash = str(meta.get("audit_hash") or doc_meta.get("audit_hash") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", raw_hash):
        hash_payload = {
            "id": comp.get("id") or comp.get("name"),
            "catalog_edition": catalog_edition,
            "steel_grade": steel_grade,
            "sub_grade": sub_grade,
            "z_quality_grade": z_quality_grade,
            "governing_limit_state": gov_limit_state,
            "utilization_ratio": round(utilization_ratio, 6),
            "readiness_state": readiness_state,
            "solver_version": gov.get("solver_version") or "struvocivil-steel-is800-v2.0.0",
        }
        raw_hash = hashlib.sha256(
            json.dumps(hash_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    design_code = str(
        meta.get("design_code")
        or doc_meta.get("design_code")
        or "IS 800:2007"
    ).strip() or "IS 800:2007"
    sec_profile = str(
        meta.get("section_name")
        or meta.get("section_label")
        or meta.get("steel_profile")
        or ((u.get("geometry") or {}).get("profile"))
        or comp.get("category")
        or "STEEL_SECTION"
    ).strip() or "STEEL_SECTION"
    slenderness_raw = meta.get("slenderness_ratio") or ((u.get("geometry") or {}).get("slenderness_ratio")) or 0.0
    try:
        slenderness = max(0.0, float(slenderness_raw))
    except (TypeError, ValueError):
        slenderness = 0.0
    fab_status = str(meta.get("fabrication_status") or ("READY" if readiness_state in ("DETAILED", "COMPUTATIONALLY_VERIFIED", "PROFESSIONALLY_APPROVED") else "PRELIMINARY")).strip() or "PRELIMINARY"

    props: dict[str, Any] = {
        "DesignCode": design_code,
        "CatalogEdition": catalog_edition,
        "SteelGrade": steel_grade,
        "SubGrade": sub_grade,
        "ZQualityGrade": z_quality_grade,
        "SectionProfile": sec_profile,
        "GoverningLimitState": gov_limit_state,
        "UtilizationRatio": round(utilization_ratio, 4),
        "CodeUtilizationRatio": round(utilization_ratio, 4),
        "SlendernessRatio": round(slenderness, 2),
        "FabricationStatus": fab_status,
        "ReadinessState": readiness_state,
        "AuditHash": raw_hash,
    }

    pm = meta.get("piece_mark") or meta.get("PieceMark") or u_con.get("piece_mark")
    if pm:
        props["PieceMark"] = str(pm)

    eff_cls = (ifc_entity or "").upper()
    if eff_cls == "IFCPLATE":
        props["PlateRole"] = resolve_plate_role(comp)
    elif eff_cls == "IFCMECHANICALFASTENER":
        dia_mm = float(meta.get("bolt_dia_mm") or meta.get("stud_dia_mm") or ((u.get("geometry") or {}).get("diameter_mm")) or 20.0)
        len_mm = float(meta.get("bolt_length_mm") or ((u.get("geometry") or {}).get("length_mm")) or (140.0 if meta.get("composite_shear_studs") else 90.0))
        props["NominalDiameterMm"] = round(dia_mm, 2)
        props["NominalLengthMm"] = round(len_mm, 2)
        props["PropertyClass"] = str(meta.get("bolt_grade") or ("ISO 13918 SD1" if meta.get("composite_shear_studs") else "8.8S"))
        if meta.get("pretension_kn") is not None:
            props["PreloadF0kN"] = round(float(meta["pretension_kn"]), 2)
        props["WasherStack"] = str(meta.get("washer_stack") or ("IS5374_BEVEL" if "ismb" in section_lbl.lower() else "IS6649_FLAT"))
    elif eff_cls == "IFCFASTENER":
        wtype = resolve_weld_type(comp)
        props["WeldCategory"] = wtype
        props["GammaMw"] = 1.25 if wtype == "SHOP_WELD" else 1.50

    return props


def build_struvo_rcc_pset_dict(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Pset_StruvoRCC property map for structural_rcc components."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") or {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_mat = u.get("material") if isinstance(u.get("material"), dict) else {}
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
    rmodel = meta.get("reinforcement_model") if isinstance(meta.get("reinforcement_model"), dict) else {}

    design_code = str(meta.get("design_code") or doc_meta.get("design_code") or "IS 456:2000").strip() or "IS 456:2000"
    concrete_grade = str(meta.get("concrete_grade") or u_mat.get("grade") or doc_meta.get("concrete_grade") or "M30").strip() or "M30"
    rebar_grade = str(meta.get("rebar_grade") or rmodel.get("rebar_grade") or "Fe500D").strip() or "Fe500D"
    cover_mm_raw = meta.get("cover_mm")
    if cover_mm_raw is None and u_geom.get("cover_m") is not None:
        cover_mm_raw = float(u_geom["cover_m"]) * 1000.0
    if cover_mm_raw is None and meta.get("cover_m") is not None:
        cover_mm_raw = float(meta["cover_m"]) * 1000.0
    try:
        clear_cover_mm = max(0.0, float(cover_mm_raw if cover_mm_raw is not None else 40.0))
    except (TypeError, ValueError):
        clear_cover_mm = 40.0
    try:
        rebar_ratio = max(0.0, float(meta.get("rebar_ratio") if meta.get("rebar_ratio") is not None else 0.012))
    except (TypeError, ValueError):
        rebar_ratio = 0.012

    return {
        "DesignCode": design_code,
        "ConcreteGrade": concrete_grade,
        "RebarGrade": rebar_grade,
        "ClearCoverMm": round(clear_cover_mm, 2),
        "RebarRatio": round(rebar_ratio, 5),
        "CodeUtilizationRatio": _resolve_component_ur(comp),
    }


def build_struvo_mepf_pset_dict(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Pset_StruvoMEPF property map for mepf components."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") or {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}

    design_code = str(meta.get("design_code") or doc_meta.get("design_code") or "ASHRAE / NFPA / IEC").strip() or "ASHRAE / NFPA / IEC"
    mepf_sys = str(
        u_geom.get("service_discipline")
        or u_geom.get("system_id")
        or meta.get("system_id")
        or comp.get("category")
        or "HVAC"
    ).strip() or "HVAC"
    try:
        flow_or_load = max(0.0, float(u_geom.get("flow_rate") or meta.get("flow_rate") or meta.get("load_kw") or 0.0))
    except (TypeError, ValueError):
        flow_or_load = 0.0
    try:
        vel_or_drop = max(0.0, float(u_geom.get("velocity_ms") or u_geom.get("voltage_drop_pct") or meta.get("velocity_ms") or 0.0))
    except (TypeError, ValueError):
        vel_or_drop = 0.0
    try:
        clearance_mm = max(0.0, float(meta.get("clearance_mm") if meta.get("clearance_mm") is not None else 50.0))
    except (TypeError, ValueError):
        clearance_mm = 50.0

    return {
        "DesignCode": design_code,
        "MepfSystem": mepf_sys,
        "FlowRateOrLoad": round(flow_or_load, 4),
        "VelocityOrDrop": round(vel_or_drop, 4),
        "ClearanceMm": round(clearance_mm, 2),
        "CodeUtilizationRatio": _resolve_component_ur(comp),
    }


def build_struvo_civil_alignment_pset_dict(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Pset_StruvoCivilAlignment property map for civil_alignment components."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") or {}
    align_meta = doc_meta.get("alignment_spec") if isinstance(doc_meta.get("alignment_spec"), dict) else {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}

    design_code = str(meta.get("design_code") or doc_meta.get("design_code") or "IRC 73 / AASHTO GDHS").strip() or "IRC 73 / AASHTO GDHS"
    try:
        ch_start = float(u_geom.get("chainage_start_m") if u_geom.get("chainage_start_m") is not None else (meta.get("chainage_start_m") or 0.0))
    except (TypeError, ValueError):
        ch_start = 0.0
    try:
        ch_end = float(u_geom.get("chainage_end_m") if u_geom.get("chainage_end_m") is not None else (meta.get("chainage_end_m") or 100.0))
    except (TypeError, ValueError):
        ch_end = 100.0
    try:
        speed = max(0.0, float(meta.get("design_speed_kmh") or align_meta.get("design_speed_kmh") or 80.0))
    except (TypeError, ValueError):
        speed = 80.0
    try:
        super_pct = float(u_geom.get("superelevation_pct") if u_geom.get("superelevation_pct") is not None else (meta.get("superelevation_pct") or 2.5))
    except (TypeError, ValueError):
        super_pct = 2.5

    return {
        "DesignCode": design_code,
        "ChainageStartM": round(ch_start, 3),
        "ChainageEndM": round(ch_end, 3),
        "DesignSpeedKmh": round(speed, 2),
        "SuperelevationPct": round(super_pct, 3),
        "CodeUtilizationRatio": _resolve_component_ur(comp),
    }


def build_struvo_timber_pset_dict(
    comp: dict[str, Any],
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Pset_StruvoTimber property map for timber components."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    doc_meta = (document or {}).get("metadata") or {}
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_mat = u.get("material") if isinstance(u.get("material"), dict) else {}

    design_code = str(meta.get("design_code") or doc_meta.get("design_code") or "EN 1995-1-1 / IS 883").strip() or "EN 1995-1-1 / IS 883"
    timber_grade = str(meta.get("timber_grade") or u_mat.get("grade") or "GL24h").strip() or "GL24h"
    service_class = str(meta.get("service_class") or "SC1").strip() or "SC1"
    try:
        moisture = max(0.0, float(meta.get("moisture_pct") if meta.get("moisture_pct") is not None else 12.0))
    except (TypeError, ValueError):
        moisture = 12.0
    load_dur = str(meta.get("load_duration_class") or "medium_term").strip() or "medium_term"

    return {
        "DesignCode": design_code,
        "TimberGrade": timber_grade,
        "ServiceClass": service_class,
        "MoisturePct": round(moisture, 2),
        "LoadDurationClass": load_dur,
        "CodeUtilizationRatio": _resolve_component_ur(comp),
    }
