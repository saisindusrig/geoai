"""Master Structure 0->100% Progressive Layer Build & Workspace Persistence Pipeline."""

from __future__ import annotations

from copy import deepcopy
import re
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.engineering_constants import (
    RCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
)
from app.db.models import DesignScenario, ModelRevision, QuantityEstimate, SiteAnalysis
from app.domain.routing_errors import MissingGeometryOrCrsError
from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent, ValidatedDesignBasis
from app.domain.universal_component import UniversalComponentProperties, compute_hardware_volume_and_mass
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
)
from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.catalog_identity import ensure_component_identity, resolve_catalog_identity
from app.services.design.editable_model import document_to_geometry_spec, validate_document
from app.services.design.layer_taxonomy import classify_layer
from app.services.design.semantic_intent import build_semantic_design_spec

CATEGORY_TO_PROJECT_TYPE: dict[int, str] = {
    1: "building",
    2: "building",
    3: "building",
    4: "building",
    5: "building",
    6: "bridge",
    7: "road",
    8: "railway",
    9: "tunnel",
    10: "road",
    11: "dam",
    12: "wastewater",
    13: "retaining_wall",
    14: "substation",
    15: "retaining_wall",
    16: "building",
    17: "building",
}

STAGE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "stage_index": 0,
        "progress_pct": 0,
        "tier_key": "cleared_site",
        "title": "Stage 0 · Site Setup & Design Brief",
        "lod_range": "LOD 100",
        "engineering_focus": "Parse project brief, jurisdiction codes, site coordinates & design envelope",
        "install_day": 1,
    },
    {
        "stage_index": 1,
        "progress_pct": 22,
        "tier_key": "subsurface_foundation",
        "title": "Layer 1 · Subsurface & Foundations",
        "lod_range": "LOD 100 → 200",
        "engineering_focus": "Geotechnical bearing stratum, excavation/grading, piles, footings, abutments & plinths",
        "install_day": 10,
    },
    {
        "stage_index": 2,
        "progress_pct": 48,
        "tier_key": "primary_structural_core",
        "title": "Layer 2 · Primary Structural Core",
        "lod_range": "LOD 300",
        "engineering_focus": "Load-bearing columns, piers, girders, arches, shear walls, trusses & dam/tunnel shells",
        "install_day": 25,
    },
    {
        "stage_index": 3,
        "progress_pct": 68,
        "tier_key": "internal_structural_detail",
        "title": "Layer 3 · Internal Reinforcement & Hardware",
        "lod_range": "LOD 350",
        "engineering_focus": "Rebar cages, PT ducts, anchor bolts, base plates, gussets & shear connectors",
        "install_day": 36,
    },
    {
        "stage_index": 4,
        "progress_pct": 86,
        "tier_key": "decks_slabs",
        "title": "Layer 4 · Decks, Slabs & Circulation",
        "lod_range": "LOD 350",
        "engineering_focus": "Structural floor slabs, bridge decks, cantilevers, ramps, stairs & expansion joints",
        "install_day": 48,
    },
    {
        "stage_index": 5,
        "progress_pct": 100,
        "tier_key": "outer_envelope_finishes",
        "title": "Layer 5 · Outer Envelope, MEPF & Finishes",
        "lod_range": "LOD 350 → 400",
        "engineering_focus": "Facade glazing, cladding, barriers, lighting, MEPF networks, BOQ & code audit",
        "install_day": 65,
    },
)

_TIER_STAGE_INDEX: dict[str, int] = {
    s["tier_key"]: int(s["stage_index"]) for s in STAGE_DEFINITIONS if s["stage_index"] > 0
}


def classify_component_tier(comp: dict[str, Any]) -> str:
    """Map any generated component into one of the 5 StruvoCivil engineering tiers."""
    cat = str(comp.get("category") or "").lower()
    name = str(comp.get("name") or "").lower()
    existing_tier = str(comp.get("structural_tier") or "")
    text = f"{cat} {name}"

    if any(k in text for k in ("rebar", "pt_duct", "tendon", "stirrup", "gusset", "bolt", "fastener", "anchor", "shear_stud", "base_plate", "coupler", "bearing_pad")):
        return "internal_structural_detail"
    if any(k in text for k in ("excav", "grading", "blinding", "pile", "footing", "raft", "plinth", "abutment", "wingwall", "foundation", "retaining", "caisson", "cutoff", "subgrade")):
        return "subsurface_foundation"
    if any(k in text for k in ("deck", "slab", "stair", "ramp", "cantilever", "expansion_joint", "runway", "apron", "spillway")):
        return "decks_slabs"
    if any(k in text for k in ("wall", "curtain", "cladding", "glazing", "window", "door", "roof", "asphalt", "pavement", "barrier", "railing", "lighting", "marking", "mep", "duct", "pipe", "hvac", "solar", "ohe", "sensor", "finish", "parapet")):
        return "outer_envelope_finishes"

    if existing_tier in _TIER_STAGE_INDEX:
        return existing_tier
    layer_info = classify_layer(cat)
    if layer_info.tier in _TIER_STAGE_INDEX:
        return layer_info.tier
    return "primary_structural_core"


def _sanitized_hex(color: Any, fallback: str = "#64748B") -> str:
    raw = str(color or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", raw):
        return raw.upper()
    return fallback


def _sanitized_vec3(raw: Any, default: list[float], *, min_val: float | None = None, max_val: float | None = None) -> list[float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        vals = list(default)
    else:
        vals = [float(v) if isinstance(v, (int, float)) else float(default[i]) for i, v in enumerate(raw)]
    if min_val is not None:
        vals = [max(min_val, v) for v in vals]
    if max_val is not None:
        vals = [min(max_val, v) for v in vals]
    return [round(v, 4) for v in vals]


def _detail_part(
    comp_id: str,
    name: str,
    category: str,
    tier: str,
    mat_family: str,
    density: float,
    color: str,
    pos: tuple[float, float, float],
    size: tuple[float, float, float],
    lod: int,
) -> dict[str, Any]:
    _tier_profiles = {
        "subsurface_foundation": "structural_footing",
        "internal_structural_detail": "gusset_plate",
        "decks_slabs": "rcc_slab",
        "outer_envelope_finishes": "cladding_panel",
    }
    part_profile = _tier_profiles.get(tier, "rcc_beam")
    resolved_cid, resolved_fam, resolved_vid, _ = resolve_catalog_identity({
        "id": comp_id,
        "name": name,
        "category": category,
        "material_family": mat_family,
        "metadata": {"profile": part_profile},
    })
    eff_variant = resolved_vid if lod <= 200 else f"{resolved_vid}"
    univ = UniversalComponentProperties(
        identity={
            "component_id": comp_id,
            "catalog_id": resolved_cid,
            "family": resolved_fam,
            "variant": eff_variant,
            "revision": 1,
        },
        geometry={
            "profile": part_profile,
            "length_mm": size[0] * 1000.0,
            "width_mm": size[1] * 1000.0,
            "thickness_mm": min(size[1], size[2]) * 1000.0,
            "height_mm": size[2] * 1000.0,
        },
        material={"material_id": f"{mat_family}-std", "family": mat_family, "grade": "Standard", "density_kg_m3": density, "finish": category},  # type: ignore[arg-type]
        placement={"position_m": pos, "rotation_deg": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)},
        connections={"attachment_points": ["base", "top"], "compatible_interfaces": ["structural_frame"]},
        engineering={"standards": ["IBC 2024", "IS 456", "EN 1992"], "source_type": "standard_catalog", "evidence": name, "engineering_status": "characteristic_assembly"},
        quantities={"count": 1, "unit": "ea"},
        bim={"ifc_entity": "IfcFooting" if tier == "subsurface_foundation" else "IfcMechanicalFastener", "requested_lod": lod, "achieved_lod": lod},
        visualization={"appearance": {"color": color, "roughness": 0.55, "metalness": 0.35}},
        construction={"installation_stage": tier},
    )
    lm, am2, vm3, mkg = compute_hardware_volume_and_mass(univ.geometry, density, count=1)
    ud = univ.model_dump()
    ud["quantities"].update({"length_m": lm, "area_m2": am2, "volume_m3": vm3, "mass_kg": mkg})
    out_part = {
        "id": comp_id,
        "parent_id": None,
        "name": name,
        "category": category,
        "structural_tier": tier,
        "layer_group": category,
        "material_family": mat_family,
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [float(size[0]), float(size[1]), float(size[2])]},
        "transform": {"position": [float(pos[0]), float(pos[1]), float(pos[2])], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": category, "color": color, "roughness": 0.55, "metalness": 0.35},
        "quantity": {"included": True},
        "metadata": {"catalog_id": resolved_cid, "variant_id": eff_variant, "profile": part_profile},
        "universal": ud,
    }
    return ensure_component_identity(out_part, in_place=True)


def normalize_components_for_layers(raw_components: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
    """Normalize components for EditableModelDocument validity and assign 5 engineering tiers + LODs."""
    normalized: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    tier_counts: dict[str, int] = {k: 0 for k in _TIER_STAGE_INDEX}

    lod_by_stage = {1: 200, 2: 300, 3: 350, 4: 350, 5: 400}

    for idx, raw in enumerate(raw_components):
        if not isinstance(raw, dict):
            continue
        comp = deepcopy(raw)
        base_id = re.sub(r"[^a-zA-Z0-9._:-]+", "-", str(comp.get("id") or f"comp-{idx + 1}")).strip("-") or f"comp-{idx + 1}"
        cid = base_id
        suffix = 2
        while cid in used_ids:
            cid = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(cid)

        tier = classify_component_tier(comp)
        stage_idx = _TIER_STAGE_INDEX[tier]
        tier_counts[tier] += 1
        lod_tier = lod_by_stage[stage_idx]

        geom = dict(comp.get("geometry") or {})
        kind = str(geom.get("kind") or "box")
        if kind not in ("box", "cylinder", "extrusion"):
            kind = "box"
        if kind == "box":
            geom = {"kind": "box", "size": _sanitized_vec3(geom.get("size"), [1.0, 1.0, 1.0], min_val=0.04)}
        elif kind == "cylinder":
            radius = float(geom.get("radius_m") or 0.35)
            geom = {
                "kind": "cylinder",
                "start": _sanitized_vec3(geom.get("start"), [0.0, 0.0, 0.0]),
                "end": _sanitized_vec3(geom.get("end"), [0.0, 0.0, 1.0]),
                "radius_m": max(0.02, round(radius, 4)),
            }
        else:
            fp = geom.get("footprint_xy")
            if isinstance(fp, list) and len(fp) >= 3:
                geom = {
                    "kind": "extrusion",
                    "footprint_xy": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in fp],
                    "height_m": max(0.05, round(float(geom.get("height_m") or 1.0), 4)),
                    "size": _sanitized_vec3(geom.get("size"), [2.0, 2.0, 1.0], min_val=0.05),
                }
            else:
                geom = {"kind": "box", "size": _sanitized_vec3(geom.get("size"), [2.0, 2.0, 1.0], min_val=0.05)}

        tr = dict(comp.get("transform") or {})
        transform = {
            "position": _sanitized_vec3(tr.get("position"), [0.0, 0.0, 0.0]),
            "rotation_deg": _sanitized_vec3(tr.get("rotation_deg"), [0.0, 0.0, 0.0]),
            "scale": _sanitized_vec3(tr.get("scale"), [1.0, 1.0, 1.0], min_val=0.01, max_val=99.0),
        }

        mat = dict(comp.get("material") or {})
        mat["name"] = str(mat.get("name") or comp.get("category") or "Material")
        mat["color"] = _sanitized_hex(mat.get("color"))

        meta = dict(comp.get("metadata") or {})
        stage_def = STAGE_DEFINITIONS[stage_idx]
        meta["lod_tier"] = lod_tier
        meta["install_day"] = stage_def["install_day"]
        meta["build_stage_index"] = stage_idx

        univ = deepcopy(comp.get("universal")) if isinstance(comp.get("universal"), dict) else None
        if isinstance(univ, dict):
            univ.setdefault("bim", {})
            univ["bim"]["requested_lod"] = max(int(univ["bim"].get("requested_lod") or 200), lod_tier)
            univ["bim"]["achieved_lod"] = max(int(univ["bim"].get("achieved_lod") or 200), lod_tier)
            univ.setdefault("construction", {})
            univ["construction"]["installation_stage"] = tier

        norm_entry = {
            "id": cid,
            "parent_id": None,
            "name": str(comp.get("name") or cid),
            "category": str(comp.get("category") or tier),
            "structural_tier": tier,
            "layer_group": str(comp.get("layer_group") or comp.get("category") or tier),
            "material_family": str(comp.get("material_family") or "concrete"),
            "visible": True,
            "locked": False,
            "geometry": geom,
            "transform": transform,
            "material": mat,
            "quantity": {"included": bool((comp.get("quantity") or {}).get("included", True))},
            "metadata": meta,
            **({"catalog_id": comp["catalog_id"]} if isinstance(comp.get("catalog_id"), str) else {}),
            **({"identity": comp["identity"]} if isinstance(comp.get("identity"), dict) else {}),
            **({"universal": univ} if univ is not None else {}),
        }
        normalized.append(ensure_component_identity(norm_entry, in_place=True))

    # Ensure subsurface_foundation & internal_structural_detail are represented for coherent 0->100% inspection
    if tier_counts["subsurface_foundation"] == 0 and normalized:
        xs = [c["transform"]["position"][0] for c in normalized]
        ys = [c["transform"]["position"][1] for c in normalized]
        cx = round((min(xs) + max(xs)) * 0.5, 2)
        cy = round((min(ys) + max(ys)) * 0.5, 2)
        w = max(6.0, round((max(xs) - min(xs)) + 2.0, 2))
        d = max(6.0, round((max(ys) - min(ys)) + 2.0, 2))
        sub_part = _detail_part(
            "master-foundation-mat",
            f"{label} — Reinforced Foundation Raft & Subgrade Bedding",
            "raft",
            "subsurface_foundation",
            "concrete",
            RCC_DENSITY_KG_M3,
            "#475569",
            (cx, cy, -0.45),
            (w, d, 0.9),
            200,
        )
        normalized.insert(0, sub_part)

    if tier_counts["internal_structural_detail"] == 0 and normalized:
        det_part = _detail_part(
            "master-anchor-rebar-detail",
            f"{label} — Structural Base Plates, Anchor Bolts & Rebar Cage Continuity",
            "rebar_cages",
            "internal_structural_detail",
            "steel",
            STEEL_DENSITY_KG_M3,
            "#F59E0B",
            (0.0, 0.0, 0.15),
            (1.6, 1.6, 0.3),
            350,
        )
        normalized.append(det_part)

    _sequence_heavy_rigging_and_slabs(normalized)
    return normalized


def _sequence_heavy_rigging_and_slabs(components: list[dict[str, Any]]) -> None:
    """Sequence ground slabs, multi-storey floor slabs, and heavy crane-rigged plant items physically.

    Ground slabs cast right after foundations (day 16), elevated decks/slabs progress bottom-up
    by elevation, and heavy equipment beneath overhead slabs/roofs is rigged before those
    overhead barriers are cast/closed so 4D crane access remains unobstructed.
    """
    from app.services.design.construction_stage_checker import (
        _aabb_overlap,
        _comp_aabb,
        _comp_construct,
        _is_enclosing_barrier,
        _is_heavy_or_crane_item,
    )

    if not components:
        return

    aabbs = {str(c.get("id") or i): _comp_aabb(c) for i, c in enumerate(components)}

    def _set_install_day(comp: dict[str, Any], day: float) -> None:
        val = round(float(day), 2)
        meta = comp.setdefault("metadata", {})
        meta["install_day"] = val
        univ = comp.get("universal")
        if isinstance(univ, dict):
            con = univ.get("construction")
            if isinstance(con, dict) and con.get("install_day") is not None:
                con["install_day"] = val

    # 1. Sequence ground slabs early (day 16) and stagger multi-level decks_slabs bottom-up
    elevated_slab_bins: list[float] = []
    for i, comp in enumerate(components):
        if comp.get("structural_tier") != "decks_slabs":
            continue
        cid = str(comp.get("id") or i)
        c_min, c_max = aabbs[cid]
        if c_min[2] <= 0.30 and c_max[2] <= 0.80:
            _set_install_day(comp, 16.0)
        else:
            z_key = round(c_min[2], 1)
            if not any(abs(z_key - ez) <= 0.6 for ez in elevated_slab_bins):
                elevated_slab_bins.append(z_key)
    elevated_slab_bins.sort()

    if len(elevated_slab_bins) > 1:
        for i, comp in enumerate(components):
            if comp.get("structural_tier") != "decks_slabs":
                continue
            cid = str(comp.get("id") or i)
            c_min, c_max = aabbs[cid]
            if c_min[2] <= 0.30 and c_max[2] <= 0.80:
                continue
            z_key = round(c_min[2], 1)
            lvl = min(
                range(len(elevated_slab_bins)),
                key=lambda k: abs(elevated_slab_bins[k] - z_key),
            )
            _set_install_day(comp, min(56.0, 42.0 + lvl * 4.0))

    # 2. Schedule crane-rigged plant items cleanly before any overhead enclosing barrier closes
    for i, comp in enumerate(components):
        cid = str(comp.get("id") or i)
        con = _comp_construct(comp)
        if con.get("is_temporary") or not _is_heavy_or_crane_item(comp, con):
            continue
        inst_raw = con.get("install_day")
        if inst_raw is None:
            continue
        cur_day = float(inst_raw)
        c_min, c_max = aabbs[cid]
        corr_box = con.get("access_corridor_box")
        if isinstance(corr_box, dict) and isinstance(corr_box.get("min"), (list, tuple)) and isinstance(corr_box.get("max"), (list, tuple)):
            acc_min = (float(corr_box["min"][0]), float(corr_box["min"][1]), float(corr_box["min"][2]))
            acc_max = (float(corr_box["max"][0]), float(corr_box["max"][1]), float(corr_box["max"][2]))
        else:
            pad_xy = float(con.get("access_corridor_m") or 0.15)
            lift_h = float(con.get("crane_lift_clearance_m") or 12.0)
            acc_min = (c_min[0] - pad_xy, c_min[1] - pad_xy, c_max[2] + 0.05)
            acc_max = (c_max[0] + pad_xy, c_max[1] + pad_xy, c_max[2] + lift_h)

        earliest_overhead: float | None = None
        supporting_slab_day = 16.0
        for j, ocomp in enumerate(components):
            if i == j:
                continue
            oid = str(ocomp.get("id") or j)
            ocon = _comp_construct(ocomp)
            o_raw = ocon.get("install_day")
            if o_raw is None or ocon.get("is_temporary"):
                continue
            o_day = float(o_raw)
            o_min, o_max = aabbs[oid]
            if not _is_enclosing_barrier(ocomp) and not isinstance(corr_box, dict):
                continue
            if o_max[2] <= c_min[2] + 0.15 and o_min[0] <= c_max[0] and o_max[0] >= c_min[0] and o_min[1] <= c_max[1] and o_max[1] >= c_min[1]:
                supporting_slab_day = max(supporting_slab_day, o_day)
            if _aabb_overlap(acc_min, acc_max, o_min, o_max, tol=0.02):
                if earliest_overhead is None or o_day < earliest_overhead:
                    earliest_overhead = o_day

        if earliest_overhead is not None and earliest_overhead <= cur_day + 1e-6:
            rig_day = max(supporting_slab_day + 1.0, earliest_overhead - 2.0)
            if rig_day >= earliest_overhead:
                rig_day = max(14.0, earliest_overhead - 2.0)
            _set_install_day(comp, rig_day)


def build_0_to_100_stages(components: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
    """Build deterministic 6-step 0% -> 100% progressive construction & LOD timeline."""
    grouped: dict[str, list[dict[str, Any]]] = {k: [] for k in _TIER_STAGE_INDEX}
    for comp in components:
        tier = classify_component_tier(comp)
        grouped.setdefault(tier, []).append(comp)

    stages: list[dict[str, Any]] = []
    cumulative = 0
    for sdef in STAGE_DEFINITIONS:
        tier_key = str(sdef["tier_key"])
        items = grouped.get(tier_key, [])
        cumulative += len(items)
        stages.append(
            {
                "stage_index": sdef["stage_index"],
                "progress_pct": sdef["progress_pct"],
                "tier_key": tier_key,
                "title": sdef["title"],
                "lod_range": sdef["lod_range"],
                "engineering_focus": sdef["engineering_focus"] if sdef["stage_index"] > 0 else f"{label}: {sdef['engineering_focus']}",
                "component_count": len(items),
                "cumulative_components": cumulative,
                "sample_components": [str(it.get("name") or it.get("id")) for it in items[:4]],
            }
        )
    return stages


def _resolve_project_site_context(
    db: Session,
    project: Any,
    soil_bearing_kpa: float | None,
    seismic_zone: str | None,
) -> tuple[dict[str, Any], float | None, str | None]:
    """Pull terrain DEM stats, site bearing, CRS, and seismic constraints from active Project."""
    from app.services.geospatial.terrain import load_project_dem

    pid = getattr(project, "id", None)
    ground_z = float(getattr(project, "offset_h_m", 0.0) or 0.0)
    epsg_val = getattr(project, "engineering_crs_epsg", None)
    ctx: dict[str, Any] = {
        "project_id": pid,
        "origin_lat": getattr(project, "origin_lat", None) or getattr(project, "center_lat", None),
        "origin_lng": getattr(project, "origin_lng", None) or getattr(project, "center_lng", None),
        "ground_elevation_m": ground_z,
        "crs": f"EPSG:{epsg_val}" if epsg_val else "EPSG:4326",
    }
    if pid is not None:
        dem = load_project_dem(int(pid))
        if isinstance(dem, dict):
            ctx["dem_vertical_datum"] = dem.get("vertical_datum") or "UNKNOWN"
            ctx["dem_elevation_unit"] = dem.get("elevation_unit") or "UNKNOWN"
            stats = dem.get("elevation_stats") or dem.get("stats") or {}
            if stats:
                ctx["elevation_stats"] = stats
                if stats.get("min_m") is not None and not ground_z:
                    ctx["ground_elevation_m"] = float(stats["min_m"])
        analysis = (
            db.query(SiteAnalysis)
            .filter(SiteAnalysis.project_id == pid)
            .order_by(SiteAnalysis.id.desc())
            .first()
        )
        if analysis is not None:
            if analysis.elevation_min_m is not None and not ground_z:
                ctx["ground_elevation_m"] = float(analysis.elevation_min_m)
            raw_meta = (analysis.raw_geojson or {}).get("site_constraints") if isinstance(analysis.raw_geojson, dict) else None
            if isinstance(raw_meta, dict):
                if soil_bearing_kpa is None and raw_meta.get("soil_bearing_kpa"):
                    soil_bearing_kpa = float(raw_meta["soil_bearing_kpa"])
                if seismic_zone is None and raw_meta.get("seismic_zone"):
                    seismic_zone = str(raw_meta["seismic_zone"])
    if soil_bearing_kpa is not None:
        ctx["soil_bearing_kpa"] = float(soil_bearing_kpa)
    return ctx, soil_bearing_kpa, seismic_zone


def persist_master_structure_build(
    db: Session,
    project: Any,
    owner_id: int,
    *,
    brief_text: str,
    jurisdiction: str = "IN",
    soil_bearing_kpa: float | None = None,
    wind_speed_ms: float | None = None,
    seismic_zone: str | None = None,
    floors: int | None = None,
    span_m: float | None = None,
    registry_id: str | None = None,
    length_m: float | None = None,
    width_m: float | None = None,
    height_m: float | None = None,
    depth_m: float | None = None,
    foundation_type: str | None = None,
    massing_style: str | None = None,
    roof_style: str | None = None,
    facade_style: str | None = None,
    structural_system: str | None = None,
    include_mepf: bool | None = None,
    idempotency_key: str | None = None,
    pre_persist_doc_transform: Any | None = None,
) -> dict[str, Any]:
    """Orchestrate 1-of-476 Master Structure -> route via UnifiedStructureRouter & finalization_pipeline."""
    from app.services.design.finalization_pipeline import (
        finalize_generated_structure, reserve_generation,
    )
    from app.services.design.unified_router import UnifiedStructureRouter

    site_ctx, soil_bearing_kpa, seismic_zone = _resolve_project_site_context(
        db, project, soil_bearing_kpa, seismic_zone
    )
    valid_jur = jurisdiction if jurisdiction in ("IN", "US", "EU", "UK") else "IN"
    overrides = {
        k: v
        for k, v in {
            "floors": floors,
            "span_m": span_m,
            "span_length_m": span_m,
            "length_m": length_m,
            "width_m": width_m,
            "depth_m": depth_m,
            "height_m": height_m,
            "foundation_type": foundation_type,
            "massing_style": massing_style,
            "roof_style": roof_style,
            "facade_style": facade_style,
            "structural_system": structural_system,
            "include_mepf": include_mepf,
        }.items()
        if v is not None
    }
    sem = build_semantic_design_spec(
        prompt_notes=brief_text,
        overrides=overrides,
        site_constraints=site_ctx,
        project_type=getattr(project, "project_type", None),
        master_registry_id=registry_id,
    )
    effective_registry = registry_id or sem.master_registry_id
    effective_brief = f"{effective_registry} {brief_text}".strip() if effective_registry else brief_text

    # Build canonical dimensions validated cleanly against UnifiedStructureRouter capability
    dim_vals: dict[str, int | float] = {}
    if floors is not None:
        dim_vals["floors"] = int(floors)
    elif "floors" in sem.dimensions and isinstance(sem.dimensions["floors"], int):
        dim_vals["floors"] = int(sem.dimensions["floors"])
    if width_m is not None:
        dim_vals["width_m"] = float(width_m)
    elif "width_m" in sem.dimensions:
        dim_vals["width_m"] = float(sem.dimensions["width_m"])
    if depth_m is not None:
        dim_vals["depth_m"] = float(depth_m)
    elif "depth_m" in sem.dimensions:
        dim_vals["depth_m"] = float(sem.dimensions["depth_m"])
    if span_m is not None:
        dim_vals["span_m"] = float(span_m)
    elif "span_length_m" in sem.dimensions:
        dim_vals["span_m"] = float(sem.dimensions["span_length_m"])
    if height_m is not None:
        dim_vals["height_m"] = float(height_m)

    basis_kwargs: dict[str, Any] = {"jurisdiction": valid_jur}
    if soil_bearing_kpa is not None:
        basis_kwargs["soil_bearing_kpa"] = float(soil_bearing_kpa)
    if wind_speed_ms is not None:
        basis_kwargs["wind_speed_ms"] = float(wind_speed_ms)
    if seismic_zone:
        basis_kwargs["seismic_zone"] = str(seismic_zone)

    router = UnifiedStructureRouter()
    provisional_intent = StructureGenerationIntent(
        master_registry_id=effective_registry,
        brief=effective_brief,
        semantic_profile=sem.semantic_profile.model_dump(mode="json"),
        explicit_requirements=list(sem.explicit_overrides),
        design_basis=ValidatedDesignBasis(**basis_kwargs),
        foundation_type=foundation_type if foundation_type in ("pile_group", "stepped_footing", "raft", "abutment_spread", "strip_footing") else None,
        generation_mode="high_detail",
        execution_mode="sync_revision",
        idempotency_key=idempotency_key,
    )
    resolved_intent, capability = router.resolve_intent(provisional_intent, getattr(project, "project_type", None))

    # Filter dims to capability bounds so strict UnifiedStructureRouter validation succeeds cleanly
    cap_bounds = capability.dimension_bounds
    cap_aliases = dict(capability.aliases)
    filtered_dims: dict[str, int | float] = {}
    for dk, dv in dim_vals.items():
        mapped = cap_aliases.get(dk, dk)
        bound = cap_bounds.get(mapped)
        if bound is None:
            continue
        if bound.integral:
            filtered_dims[dk] = int(dv)
        else:
            filtered_dims[dk] = float(dv)

    # Clear foundation_type on assembly capabilities that reject design_spec/foundation contract in UnifiedStructureRouter
    final_fnd = (
        resolved_intent.foundation_type
        if capability.geometry_mode == "compiler"
        else None
    )
    intent = provisional_intent.model_copy(
        update={
            "capability_id": capability.capability_id,
            "master_registry_id": resolved_intent.master_registry_id,
            "dimensions": DimensionSpecification(
                values=filtered_dims,
                provenance={k: "user_provided" for k in filtered_dims},
            ),
            "foundation_type": final_fnd,
        }
    )

    conceptual_transient_alignment = False
    prep_project: Any = project
    try:
        prepared = router.prepare(prep_project, intent, db=db)
    except MissingGeometryOrCrsError:
        if not capability.requires_alignment or getattr(project, "alignment_geojson", None) is not None:
            raise
        # For conceptual 1-click Master Structure preview without a saved corridor alignment,
        # prepare with an ephemeral linear reference span without mutating project DB fields.
        conceptual_transient_alignment = True
        span_len = max(40.0, float(span_m or length_m or 120.0))
        d_lng = span_len / 111320.0
        base_lng = float(getattr(project, "origin_lng", None) or getattr(project, "center_lng", None) or 77.5946)
        base_lat = float(getattr(project, "origin_lat", None) or getattr(project, "center_lat", None) or 12.9716)
        prep_project = SimpleNamespace(
            id=project.id,
            user_id=project.user_id,
            name=getattr(project, "name", "Project"),
            project_type=getattr(project, "project_type", "unclassified"),
            units=getattr(project, "units", "metric"),
            origin_lng=base_lng,
            origin_lat=base_lat,
            center_lng=base_lng,
            center_lat=base_lat,
            offset_h_m=getattr(project, "offset_h_m", None),
            boundary_geojson=getattr(project, "boundary_geojson", None),
            alignment_geojson={
                "type": "LineString",
                "coordinates": [[base_lng, base_lat], [base_lng + d_lng, base_lat]],
            },
            engineering_crs_epsg=getattr(project, "engineering_crs_epsg", None),
            offset_e_m=getattr(project, "offset_e_m", None),
            offset_n_m=getattr(project, "offset_n_m", None),
        )
        prepared = router.prepare(prep_project, intent, db=db)

    label = str(resolved_intent.subtype or capability.structure_form.replace("_", " ").title())
    cnum = int(capability.category_number or 1)
    scenario_title = f"{label} (0->100% Master Build)"

    # Also build summary review & BOQ diagnostics without writing duplicate DB rows
    req = AssistantDesignRequest(
        brief_text=effective_brief,
        master_registry_id=resolved_intent.master_registry_id or effective_registry,
        jurisdiction=valid_jur,
        soil_bearing_kpa=soil_bearing_kpa,
        wind_speed_ms=wind_speed_ms,
        seismic_zone=seismic_zone,
        floors=floors,
        span_m=span_m,
        length_m=length_m,
        width_m=width_m,
        height_m=height_m,
        site_context=site_ctx,
        crs=site_ctx.get("crs"),
        include_binary_exports=False,
    )
    orch = orchestrate_structure_from_brief(req)
    interp = orch["interpretation"]
    boq = orch.get("boq") or {}
    lod_summary = orch.get("lod_summary") or {}
    review = orch.get("engineering_review") or {}

    row = reserve_generation(db, project, owner_id, prepared, scenario_name=scenario_title)
    build_stages_holder: list[Any] = []
    if row.state == "COMPLETE" and isinstance(row.result_json, dict) and row.result_json.get("model_revision_id"):
        rev = db.get(ModelRevision, row.result_json["model_revision_id"])
        final_res = dict(row.result_json)
        doc = deepcopy(rev.document_json) if rev else {"components": []}
        build_stages = build_0_to_100_stages(normalize_components_for_layers(doc.get("components") or [], label), label)
    else:
        def _enrich_master_doc(raw_doc: dict[str, Any]) -> dict[str, Any]:
            enriched = deepcopy(raw_doc)
            comps = normalize_components_for_layers(enriched.get("components") or [], label)
            stages = build_0_to_100_stages(comps, label)
            build_stages_holder.clear()
            build_stages_holder.append(stages)
            enriched["components"] = comps
            bim_qa = enforce_pre_save_bim_qa(
                enriched,
                strict_catalog_identity=True,
                check_connectivity=True,
                check_clashes=True,
                check_rebar=True,
            )
            enriched.setdefault("metadata", {}).update({
                "cde_state": "WIP",
                "cde_suitability": "S0",
                "cde_locked": False,
                "master_structure_id": resolved_intent.master_registry_id or interp["matched_registry_id"],
                "structure_label": label,
                "category_title": interp["category_title"],
                "build_stages": stages,
                "lod_summary": lod_summary,
                "engineering_review": review,
                "bim_qa_gate": {k: bim_qa[k] for k in ("passed", "counts", "clash_readiness_score", "rebar_release_status", "summary") if k in bim_qa},
                "requirements_report": sem.requirements_report,
                "conceptual_transient_alignment": conceptual_transient_alignment,
            })
            if pre_persist_doc_transform is not None:
                res_doc = pre_persist_doc_transform(enriched)
                if res_doc is not None:
                    enriched = res_doc
            return enriched

        final_res = finalize_generated_structure(db, prep_project, row, pre_persist_doc_transform=_enrich_master_doc)
        rev = db.get(ModelRevision, final_res["model_revision_id"])
        doc = deepcopy(rev.document_json) if rev else {"components": []}
        build_stages = build_stages_holder[0] if build_stages_holder else build_0_to_100_stages(doc.get("components") or [], label)
        scen = db.get(DesignScenario, final_res["scenario_id"])
        if scen is not None:
            scen.design_output_json = {
                **(scen.design_output_json or {}),
                "workflow": "master_build_0_to_100",
                "build_stages": build_stages,
                "lod_summary": lod_summary,
                "requirements_report": sem.requirements_report,
                "conceptual_transient_alignment": conceptual_transient_alignment,
            }
            db.commit()

    return {
        "kind": "master_build_0_to_100",
        "projectId": project.id,
        "scenarioId": final_res["scenario_id"],
        "revisionId": final_res["model_revision_id"],
        "revisionNumber": final_res["revision_number"],
        "capabilityId": capability.capability_id,
        "generationRequestHash": final_res.get("generation_request_hash"),
        "modelUrl": final_res.get("final_glb_url"),
        "masterStructureId": resolved_intent.master_registry_id or interp["matched_registry_id"],
        "structureLabel": label,
        "categoryNumber": cnum,
        "categoryTitle": interp["category_title"],
        "jurisdiction": req.jurisdiction,
        "componentCount": len(doc.get("components") or []),
        "buildStages": build_stages,
        "lodSummary": lod_summary,
        "requirementsReport": sem.requirements_report,
        "boqSummary": {
            "currency": boq.get("currency", "INR"),
            "estimatedCostLocal": boq.get("estimated_cost_local", 0.0),
            "totalVolumeM3": boq.get("total_volume_m3", 0.0),
            "totalMassTons": boq.get("total_mass_tons", 0.0),
        },
        "engineeringReview": {
            "jurisdiction": review.get("jurisdiction"),
            "overallStatus": review.get("overall_status"),
            "missingInputs": review.get("missing_inputs") or [],
            "checksCount": len(review.get("calculations") or []),
            "signoffStatus": (review.get("signoff") or {}).get("status"),
            "conceptualTransientAlignment": conceptual_transient_alignment,
        },
        "progressiveReveal": True,
        "note": "Master Structure built via UnifiedStructureRouter & finalization pipeline across 5 BIM layers (0%->100%) and saved to ModelRevision.",
    }
