"""Canonical Registered Catalog Identity Resolution & Component Stamping.

Ensures every generated, parametric, surgical, or imported component carries a
verifiable top-level `identity` dict and registered `catalog_id` from the
9 Universal Component Library domains (zero `identity: null` or placeholder IDs).
"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from typing import Any

PLACEHOLDER_CATALOG_PREFIXES: tuple[str, ...] = (
    "master.",
    "site.",
    "emg.",
    "placeholder.",
    "placeholder_",
    "generic.",
    "generic_",
    "unknown.",
    "unknown_",
)


@lru_cache(maxsize=1)
def get_catalog_registry_index() -> dict[str, dict[str, Any]]:
    """Return an immutable-like lookup of all registered catalog IDs across all 9 domains."""
    from app.services.design.arch_catalog import list_arch_catalog
    from app.services.design.geotech_catalog import build_geotech_catalog
    from app.services.design.hardware_catalog import build_hardware_catalog
    from app.services.design.mep_catalog import list_mep_catalog
    from app.services.design.rebar_catalog import build_detailing_catalog
    from app.services.design.special_infra_catalog import build_special_infra_catalog
    from app.services.design.structural_catalog import list_structural_catalog
    from app.services.design.temp_works_catalog import build_temp_works_catalog
    from app.services.design.transport_catalog import build_transport_catalog

    domain_sources: tuple[tuple[str, list[dict[str, Any]]], ...] = (
        ("hardware", build_hardware_catalog()),
        ("detailing", build_detailing_catalog()),
        ("geotech", build_geotech_catalog()),
        ("structural", list(list_structural_catalog()["items"])),
        ("arch", list(list_arch_catalog()["items"])),
        ("mep", list(list_mep_catalog()["items"])),
        ("transport", list(build_transport_catalog()["items"])),
        ("special_infra", list(build_special_infra_catalog()["items"])),
        ("temp_works", list(build_temp_works_catalog()["items"])),
    )

    index: dict[str, dict[str, Any]] = {}
    for domain, items in domain_sources:
        for entry in items:
            cid = str(entry.get("catalog_id") or "").strip()
            if not cid:
                continue
            variants = entry.get("variants") or []
            variant_ids = [str(v.get("variant_id") or "").strip() for v in variants if v.get("variant_id")]
            index[cid] = {
                "catalog_id": cid,
                "domain": domain,
                "family": str(entry.get("family") or domain),
                "profile": str(entry.get("profile") or ""),
                "default_variant": variant_ids[0] if variant_ids else "STD",
                "variants": tuple(variant_ids),
                "ifc_entity": str(entry.get("ifc_entity") or ""),
            }
    return index


def is_placeholder_catalog_id(catalog_id: Any) -> bool:
    if not isinstance(catalog_id, str):
        return False
    norm = catalog_id.strip().lower()
    if not norm:
        return False
    return norm.startswith(PLACEHOLDER_CATALOG_PREFIXES)


def is_registered_catalog_id(catalog_id: Any) -> bool:
    if not isinstance(catalog_id, str):
        return False
    cid = catalog_id.strip()
    if not cid or is_placeholder_catalog_id(cid):
        return False
    return cid in get_catalog_registry_index()


def is_registered_variant(catalog_id: Any, variant_id: Any) -> bool:
    if not isinstance(catalog_id, str) or not isinstance(variant_id, str):
        return False
    entry = get_catalog_registry_index().get(catalog_id.strip())
    if not entry:
        return False
    vid = variant_id.strip()
    if not vid:
        return False
    variants = entry.get("variants") or ()
    return vid in variants


@lru_cache(maxsize=1)
def get_supported_ocp_profiles() -> frozenset[str]:
    """Return all native profile names handled by ``native_catalog.CatalogSolid`` and ``catalog_geometry``."""
    import ast
    from pathlib import Path

    design_dir = Path(__file__).resolve().parent
    sources = (
        design_dir / "native_catalog.py",
        design_dir.parents[1] / "domain" / "catalog_geometry.py",
    )
    profiles: set[str] = set()
    for src in sources:
        if not src.exists():
            continue
        tree = ast.parse(src.read_text(encoding="utf-8"), filename=str(src))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            if not (isinstance(node.left, ast.Name) and node.left.id in ("p", "profile")):
                continue
            for op, comp in zip(node.ops, node.comparators):
                if isinstance(op, ast.Eq) and isinstance(comp, ast.Constant) and isinstance(comp.value, str):
                    profiles.add(comp.value)
                elif isinstance(op, ast.In) and isinstance(comp, (ast.Tuple, ast.Set, ast.List)):
                    for elt in comp.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            profiles.add(elt.value)
    return frozenset(profiles)


def get_catalog_entry_summary(catalog_id: str) -> dict[str, Any] | None:
    return get_catalog_registry_index().get(catalog_id.strip())


def _infer_registered_catalog_id(
    comp: dict[str, Any],
    *,
    project_type: str | None = None,
) -> str:
    """Deterministically infer a real registered catalog_id from component metadata/layer/profile."""
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}

    profile = str(
        u_geom.get("profile")
        or meta.get("hardware_profile")
        or meta.get("profile")
        or ""
    ).strip().lower()
    steel_profile = str(meta.get("steel_profile") or "").strip().upper()
    layer = str(comp.get("category") or comp.get("layer") or comp.get("layer_group") or "").strip().lower()
    name = str(comp.get("name") or comp.get("id") or "").strip().lower()
    mat_dict = comp.get("material") if isinstance(comp.get("material"), dict) else {}
    mat_family = str(
        comp.get("material_family")
        or mat_dict.get("family")
        or ((univ.get("material") or {}).get("family") if isinstance(univ.get("material"), dict) else "")
        or ""
    ).strip().lower()
    ptype = str(project_type or "").strip().lower()
    hay = f"{layer} {name} {profile}"

    # 1. Explicit detailing & post-tensioning
    if meta.get("pt_anchorage") or "pt_anchorage" in hay or "anchorage" in name:
        return "det.pt.anchorage"
    if meta.get("pt_tendon") or profile == "pt_tendon" or ("tendon" in name and "duct" not in name):
        return "det.pt.strand_tendon"
    if meta.get("pt_duct") or profile == "pt_duct" or "pt_duct" in layer or ("duct" in name and "hvac" not in hay):
        return "det.pt.duct"
    if meta.get("spiral_cage") or "spiral" in hay or "helical" in hay:
        return "det.rebar.spiral_helical"
    if meta.get("wwf_mesh") or profile == "wwf_mesh" or "mesh" in layer:
        return "det.rebar.wwf_mesh"
    if profile == "bar_chair" or meta.get("bar_chair") or "chair" in name:
        return "det.cover.chair_spacer"
    if meta.get("stirrup") or "stirrup" in hay or "hoop" in name:
        return "det.rebar.stirrup_closed"
    if meta.get("rebar_cage") or isinstance(meta.get("reinforcement_model"), dict) or "rebar" in layer or "rebar" in name or mat_family == "rebar":
        return "det.rebar.longitudinal"

    # 2. Bolts, anchors, studs, splice plates, bearings, joints
    if meta.get("shear_stud_group") or "shear_stud" in hay or "stud" in layer:
        return "hw.stud.shear_nelson"
    if meta.get("anchor_bolt_group") or meta.get("anchor_bolt") or "anchor_bolt" in name or "anchor" in layer:
        return "hw.bolt.anchor_cast_in"
    if meta.get("hsfg_bolt_group") or layer == "bolts_fasteners" or "bolt" in name:
        return "hw.bolt.hsfg_hex"
    if (
        meta.get("moment_end_plate")
        or meta.get("endplate_moment")
        or meta.get("continuity_plate")
        or meta.get("welded_eave_haunch")
        or "endplate" in name
        or "end_plate" in name
        or "moment_conn" in hay
    ):
        return "str_conn_moment_endplate"
    if (
        meta.get("truss_node_gusset")
        or meta.get("cross_frame_gusset")
        or meta.get("field_splice_plate")
        or meta.get("splice_plate")
        or meta.get("floor_beam_clip_plate")
        or meta.get("stay_outrigger_gusset")
        or meta.get("stay_anchor_blister")
        or meta.get("pylon_steel_anchor_box")
        or profile == "gusset_plate"
        or "gusset" in name
        or "splice" in name
    ):
        return "str_conn_gusset_splice"
    if meta.get("modular_expansion_joint") or "expansion_joint" in hay or profile == "expansion_joint":
        return "tr.bridge.expansion_barrier"
    if profile == "bridge_bearing" or meta.get("elastomeric_bearing") or meta.get("pot_ptfe_bearing") or layer == "bearings":
        return "tr.bridge.pier_hammerhead"
    if (
        meta.get("plate_girder_stiffener")
        or meta.get("pylon_inspection_cover")
        or profile == "steel_plate"
    ):
        return "hw.plate.structural"
    if (
        layer in ("base_plates", "grout_pad", "connections", "gusset_plates", "splices")
        or meta.get("baseplate")
        or meta.get("column_baseplate")
        or meta.get("baseplate_stiffener")
        or meta.get("guardrail_baseplate")
        or meta.get("light_pole_baseplate")
        or meta.get("sole_plate")
        or meta.get("bearing_sole_plate")
        or meta.get("bearing_masonry_plate")
        or meta.get("jacking_pocket")
        or profile == "structural_plate"
    ):
        return "str_conn_baseplate"

    # 3. Steel sections
    if steel_profile == "I_SECTION" or profile in ("i_section", "h_section"):
        return "str_steel_i_section"
    if steel_profile == "C_CHANNEL" or profile in ("c_channel", "l_angle", "t_section"):
        return "str_steel_open_section"
    if profile == "z_purlin" or "purlin" in hay or "spaceframe" in hay or profile == "mero_node":
        return "str_steel_purlin_spaceframe"
    if steel_profile == "PEB_TAPERED" or profile in ("tapered_peb", "plate_girder", "castellated_beam") or "plate_girder" in name or "tapered" in name:
        return "str_steel_peb_tapered"
    if profile in ("shs_tube", "rhs_tube", "chs_tube") or meta.get("hollow_section"):
        return "str_steel_hollow_section"

    # 4. Geotechnical, subsurface & excavation
    if layer in ("excavation", "excavation_cut", "earthwork", "earthwork_excavation") or "excavation" in name or profile == "excavation_cut":
        return "geo.earthwork.excavation_fill"
    if layer in ("soil", "blinding", "backfill", "riprap", "scour_protection", "subgrade") or "soil" in name or "blinding" in name or "backfill" in name or "riprap" in name or mat_family in ("earth", "earthwork"):
        return "geo.soil.stratum"
    if "terrain" in hay or profile == "terrain_surface":
        return "geo.terrain.surface"
    if layer in ("piles", "pile") or "pile" in name and "cap" not in name:
        return "geo.deep.pile"
    if layer in ("pile_caps", "caisson", "caissons") or "pile_cap" in name or "pilecap" in name or "caisson" in name:
        return "geo.deep.caisson_cap"
    if layer in ("raft", "ring_foundation") or "raft" in name or "mat" in name or "submat" in name:
        return "geo.shallow.raft_ring_grillage"
    if layer in ("retaining_wall", "retaining_walls", "sheet_pile") or "retaining" in name:
        return "geo.retaining.wall"
    if "abutment" in hay or "wingwall" in hay or layer == "approach_slab":
        return "tr.bridge.abutment_approach"
    if layer in ("foundations", "footing", "footings", "substructure", "subsurface") or "footing" in name or "pedestal" in name or "invert" in name or profile == "structural_footing":
        return "geo.shallow.pad_footing"

    # 5. MEPF & Smart systems
    if "duct" in hay and ("hvac" in hay or "air" in hay or "ahu" in hay or "rect" in hay):
        return "mep_hvac_duct_rect"
    if layer in ("mep_hvac", "hvac") or "ahu" in hay or "chiller" in hay:
        return "mep_hvac_plant"
    if layer in ("mep_electrical", "electrical") or "cable_tray" in hay or "switchgear" in hay or "tray" in hay:
        return "mep_elec_cable_tray"
    if layer in ("mep_fire", "fire") or "sprinkler" in hay or "hydrant" in hay:
        return "mep_fire_pump_sprinkler"
    if layer in ("mep_plumbing", "plumbing") or "drain" in layer:
        return "mep_plumb_supply_drain_pipe" if layer != "drainage" else "tr.road.barrier_gantry_drain"
    if layer in ("drainage",):
        return "tr.road.barrier_gantry_drain"
    if "bms" in hay or "shm" in hay or "sensor" in hay:
        return "mep_smart_bms_shm"

    # 6. Bridges, roads, rail, tunnels, aviation, special infra
    if layer in ("cables", "stays", "cable_stays") or "stay_cable" in name:
        return "tr.bridge.cable_stay_pylon"
    if layer in ("pylons", "pylon") or "pylon" in name:
        return "tr.bridge.cable_stay_pylon"
    if layer in ("piers", "pier", "pier_caps") or "pier" in name:
        return "tr.bridge.pier_hammerhead"
    if layer in ("box_girder",) or "box_girder" in name or "cantilever_segment" in name:
        return "tr.bridge.box_girder"
    if layer in ("girders", "girder") or (ptype in ("bridge", "flyover", "interchange") and "girder" in name):
        return "tr.bridge.psc_i_girder" if mat_family == "concrete" else "str_steel_i_section"
    if layer in ("trusses", "truss"):
        return "str_steel_i_section"
    if layer in ("diaphragms", "cross_frames", "bracing", "brace"):
        return "str_steel_hollow_section"
    if layer in ("barrier", "barriers", "crash_barrier", "median"):
        return "tr.bridge.expansion_barrier" if ptype in ("bridge", "flyover", "interchange") else "tr.road.barrier_gantry_drain"
    if layer in ("lighting", "mast", "poles", "gantry", "signage"):
        return "tr.rail.ohe_mast" if ("ohe" in hay or ptype == "railway") else "tr.road.barrier_gantry_drain"
    if layer in ("asphalt", "pavement", "road", "wearing_coat", "highway"):
        return "tr.road.flexible_pavement"
    if layer in ("rail", "track", "sleeper", "ballast"):
        return "tr.rail.track_ballasted"
    if layer in ("tunnel", "lining", "portal"):
        return "tr.tunnel.tbm_segment_ring"
    if "solar" in hay or "photovoltaic" in hay or "pv" in name.split():
        return "si.eng.solar_pv_tracker"
    if "wind_turbine" in hay or profile == "eng_wind_tower":
        return "si.eng.wind_turbine"
    if profile == "ind_silo_cooling_tower" or "silo" in hay or "cooling_tower" in hay:
        return "si.ind.chimney_cooling_tower"
    if profile == "hyd_stilling_basin" or "spillway" in hay or "basin" in name:
        return "si.hyd.spillway_gate"
    if layer in ("pipes", "pipe", "pipeline", "penstock") or "penstock" in hay:
        return "si.hyd.penstock_surge" if ("penstock" in hay or ptype in ("dam", "dams_hydraulic")) else "mep_plumb_supply_drain_pipe"

    # 7. Timber, long-span shells & freeform bespoke forms
    if profile in (
        "freeform_loft",
        "freeform_revolve",
        "freeform_sweep",
        "freeform_shell",
        "freeform_boolean",
    ):
        if layer in ("glazing", "curtain_wall", "facade") or mat_family in ("glass", "glazing"):
            return "arch_curtain_wall"
        if layer in ("cladding", "louvers"):
            return "arch_cladding_louvers"
        if profile == "freeform_boolean" and layer in ("slab", "slabs", "concrete"):
            return "str_rcc_slab"
        if profile == "freeform_sweep" and mat_family == "timber":
            return "str_timber_glulam"
        return "str_longspan_dome_shell"
    if mat_family == "timber" or layer == "timber":
        return "str_timber_clt_panel" if ("panel" in name or "clt" in name or "deck" in name or "slab" in layer) else "str_timber_glulam"
    if layer in ("shells", "shell", "dome", "canopy"):
        return "str_longspan_tensile_roof" if "tensile" in hay or "ptfe" in hay else "str_longspan_dome_shell"

    # 8. Architectural envelope, walls, openings, railings, finishes
    if layer in ("glazing", "curtain_wall", "facade"):
        return "arch_curtain_wall"
    if layer in ("window", "windows"):
        return "arch_window_assembly"
    if layer in ("door", "doors", "gate"):
        return "arch_door_assembly"
    if layer in ("cladding", "louvers"):
        return "arch_cladding_louvers"
    if layer in ("railing", "railings", "handrail", "guardrail", "ramps", "ramp"):
        return "arch_railing_ada_ramp"
    if layer in ("roof", "roofing", "roof_assembly"):
        return "arch_roofing_waterproof"
    if layer in ("room", "floor_finish", "finishes", "ceiling"):
        return "arch_floor_ceiling_finish"
    if profile == "blast_shield_wall" or layer in ("shear_core", "core", "stair", "stairs"):
        return "str_rcc_core_stair"
    if layer in ("drywall", "partition"):
        return "arch_drywall_partition"
    if layer in ("wall", "walls", "masonry", "masonry_wall", "masonry_walls"):
        return "arch_masonry_cavity_wall"

    # 9. Primary concrete / steel framing
    if layer in ("columns", "column", "posts", "post", "stanchion"):
        return "str_steel_i_section" if mat_family == "steel" else "str_rcc_column"
    if layer in ("beams", "beam", "tie_beam", "tie_beams", "lintel"):
        return "str_steel_i_section" if mat_family == "steel" else "str_rcc_beam"
    if layer in ("deck", "decks", "slab", "slabs", "concrete", "platform"):
        if ptype in ("bridge", "flyover", "interchange") and "deck" in hay:
            return "tr.bridge.psc_i_girder"
        return "str_rcc_slab"

    if mat_family == "steel":
        return "str_steel_i_section"
    if mat_family in ("glass", "glazing"):
        return "arch_curtain_wall"
    if mat_family == "masonry":
        return "arch_masonry_cavity_wall"
    return "str_rcc_slab"


def resolve_catalog_identity(
    comp: dict[str, Any],
    *,
    project_type: str | None = None,
) -> tuple[str, str, str, str]:
    """Return `(catalog_id, family, variant_id, domain)` verified against the 129-SKU catalog."""
    index = get_catalog_registry_index()
    ident = comp.get("identity") if isinstance(comp.get("identity"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_ident = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}

    chosen_cid: str | None = None
    for cand in (
        comp.get("catalog_id"),
        ident.get("catalog_id"),
        u_ident.get("catalog_id"),
        meta.get("catalog_id"),
    ):
        if is_registered_catalog_id(cand):
            chosen_cid = str(cand).strip()
            break

    if chosen_cid is None:
        chosen_cid = _infer_registered_catalog_id(comp, project_type=project_type)

    entry = index.get(chosen_cid) or index["str_rcc_slab"]
    cid = entry["catalog_id"]
    fam = str(ident.get("family") or u_ident.get("family") or entry["family"])
    dom = str(entry["domain"])

    cand_var = str(
        ident.get("variant")
        or u_ident.get("variant")
        or meta.get("variant_id")
        or ""
    ).strip()
    if entry["variants"]:
        vid = cand_var if cand_var in entry["variants"] else entry["default_variant"]
    elif cand_var and not cand_var.upper().startswith("GENERIC"):
        vid = cand_var
    else:
        vid = entry["default_variant"]
    return cid, fam, vid, dom


def ensure_component_identity(
    comp: dict[str, Any],
    *,
    project_type: str | None = None,
    in_place: bool = False,
) -> dict[str, Any]:
    """Ensure a component has non-null top-level `identity` and registered `catalog_id`."""
    out = comp if in_place else deepcopy(comp)
    cid, fam, vid, dom = resolve_catalog_identity(out, project_type=project_type)

    existing_ident = out.get("identity") if isinstance(out.get("identity"), dict) else {}
    comp_id = str(
        existing_ident.get("component_id")
        or out.get("id")
        or out.get("name")
        or cid
    )

    out["catalog_id"] = cid
    out["identity"] = {
        **existing_ident,
        "component_id": comp_id,
        "catalog_id": cid,
        "family": fam,
        "variant": vid,
        "domain": dom,
    }

    meta = out.get("metadata")
    if isinstance(meta, dict):
        if not is_registered_catalog_id(meta.get("catalog_id")):
            meta["catalog_id"] = cid
        if not meta.get("variant_id") or (get_catalog_registry_index().get(cid, {}).get("variants") and not is_registered_variant(cid, meta.get("variant_id"))):
            meta["variant_id"] = vid
    else:
        out["metadata"] = {"catalog_id": cid, "variant_id": vid}

    univ = out.get("universal")
    if isinstance(univ, dict):
        u_id = univ.setdefault("identity", {})
        if not is_registered_catalog_id(u_id.get("catalog_id")):
            u_id["catalog_id"] = cid
        if not u_id.get("variant") or (get_catalog_registry_index().get(cid, {}).get("variants") and not is_registered_variant(cid, u_id.get("variant"))):
            u_id["variant"] = vid
        if not u_id.get("component_id"):
            u_id["component_id"] = comp_id
        if not u_id.get("family"):
            u_id["family"] = fam

    return out


def ensure_document_identities(
    document: dict[str, Any],
    *,
    in_place: bool = False,
) -> dict[str, Any]:
    """Ensure every component in `document['components']` carries valid identity & catalog_id."""
    out = document if in_place else deepcopy(document)
    ptype = out.get("project_type")
    comps = out.get("components")
    if isinstance(comps, list):
        out["components"] = [
            ensure_component_identity(c, project_type=ptype, in_place=in_place)
            if isinstance(c, dict)
            else c
            for c in comps
        ]
    return out
