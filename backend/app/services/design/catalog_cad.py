"""Data-only boundary between editable components and the native CAD workers."""

import hashlib
import json
import math
from copy import deepcopy
from threading import Lock
from collections import OrderedDict
from typing import Any

from app.domain.universal_component import UniversalGeometryMeta, resolve_effective_profile
from app.experimental.cad_worker import run_catalog_worker, WorkerFailure

VERSION = "universal-cad/1"
_cache = OrderedDict()
_cache_lock = Lock()
_MAX_CACHE = 96_000_000


def is_trimesh_fallback_component(component: dict[str, Any] | Any) -> bool:
    """Return True if a component fell back to trimesh_fallback or has worker_brep_valid=False."""
    if not isinstance(component, dict):
        return False
    meta = component.get("metadata") if isinstance(component.get("metadata"), dict) else {}
    diag = component.get("diagnostics") if isinstance(component.get("diagnostics"), dict) else {}
    meta_diag = meta.get("diagnostics") if isinstance(meta.get("diagnostics"), dict) else {}
    u = component.get("universal") if isinstance(component.get("universal"), dict) else {}
    u_cad = u.get("cad") if isinstance(u.get("cad"), dict) else {}
    u_cad_diag = u_cad.get("diagnostics") if isinstance(u_cad.get("diagnostics"), dict) else {}

    for cand in (
        component.get("geometry_backend"),
        meta.get("geometry_backend"),
        u_cad.get("geometry_backend"),
    ):
        if str(cand or "").strip().lower() == "trimesh_fallback":
            return True

    for flag in (
        diag.get("worker_brep_valid"),
        meta.get("worker_brep_valid"),
        meta_diag.get("worker_brep_valid"),
        u_cad.get("worker_brep_valid"),
        u_cad_diag.get("worker_brep_valid"),
    ):
        if flag is False:
            return True

    return False


def stamp_trimesh_fallback_diagnostics(component: dict[str, Any]) -> dict[str, Any]:
    """Stamp diagnostics.worker_brep_valid = False when a component uses trimesh_fallback."""
    if not isinstance(component, dict):
        return component
    if is_trimesh_fallback_component(component):
        component.setdefault("diagnostics", {})["worker_brep_valid"] = False
        if isinstance(component.get("metadata"), dict):
            component["metadata"].setdefault("diagnostics", {})["worker_brep_valid"] = False
        if isinstance(component.get("universal"), dict):
            cad = component["universal"].setdefault("cad", {})
            if isinstance(cad, dict):
                cad.setdefault("geometry_backend", "trimesh_fallback")
                cad.setdefault("diagnostics", {})["worker_brep_valid"] = False
    return component


def _canonicalize_freeform_recipe(recipe_dict: dict[str, Any]) -> dict[str, Any]:
    """Recursively canonicalize float lists/tuples inside freeform_recipe for stable SHA-256 keys."""
    def _norm(val: Any) -> Any:
        if isinstance(val, float):
            return round(val, 9)
        if isinstance(val, (list, tuple)):
            return [_norm(v) for v in val]
        if isinstance(val, dict):
            return {str(k): _norm(v) for k, v in sorted(val.items()) if v is not None}
        return val

    return _norm(recipe_dict)


def recipe_for(component):
    u = component.get("universal") or {}
    identity = u.get("identity", {})
    cid = identity.get("catalog_id", "")
    variant = identity.get("variant", "")
    geometry = component.get("geometry") or {}
    tf = component.get("transform") or {}
    origin = (u.get("placement") or {}).get("position_m") or tf.get("position") or [0, 0, 0]
    size = geometry.get("size") or component.get("size") or [1, 1, 1]
    scale = tf.get("scale") or [1, 1, 1]
    if len(size) != 3 or len(scale) != 3 or not all(0 < x <= 1e5 for x in (*size, *scale)):
        raise ValueError("Invalid dimensions or scale")
    if u:
        g = UniversalGeometryMeta.model_validate(u["geometry"]).model_dump(exclude_none=True)
        profile = resolve_effective_profile(g.pop("profile"), cid, variant)
        if profile == "generic_box":
            if cid == "master.tier.internal_structural_detail":
                profile = "anchor_cage"
            elif cid == "site.landscape.entrance_gate":
                profile = "gate"
            elif cid == "site.perimeter.compound_wall":
                profile = "gate_wall"
            elif cid == "master.assembly.part" and u.get("bim", {}).get("ifc_entity") == "IfcRoof":
                profile = "canopy"
        # Reinforcement generators store local paths. MEP routes use project coordinates.
        if "centerline_m" in g and not cid.startswith("det."):
            g["centerline_m"] = [[round(x - y, 10) for x, y in zip(pt, origin)] for pt in g["centerline_m"]]
        if "shell_grid" in g:
            g["shell_grid"] = [
                [[round(x - y, 10) for x, y in zip(pt, origin)] for pt in row] for row in g["shell_grid"]
            ]
        if "hosted_openings" in g:
            g["hosted_openings"] = [
                {k: v for k, v in op.items() if k != "component_id"} for op in g["hosted_openings"]
            ]
        if profile in ("transport_deck_span", "eng_solar_array", "i_section", "hyd_canal_lining") and (
            cid.startswith(("tr.", "si.")) and g.get("thickness_mm") == g.get("width_mm")
        ):
            # Older generated drawings copied the envelope width into thickness.
            from app.services.design.transport_catalog import get_transport_catalog_entry
            from app.services.design.special_infra_catalog import get_special_infra_catalog_entry

            lookup = get_transport_catalog_entry if cid.startswith("tr.") else get_special_infra_catalog_entry
            entry = lookup(cid, variant)
            if entry and g.get("dimension_source") != "custom":
                g["thickness_mm"] = entry["selected_variant"]["geometry"]["thickness_mm"]
        if "freeform_recipe" in g and isinstance(g["freeform_recipe"], dict):
            g["freeform_recipe"] = _canonicalize_freeform_recipe(g["freeform_recipe"])
        for key in (
            "start_pt_m",
            "end_pt_m",
            "analytical_node_i",
            "analytical_node_j",
            "bar_mark",
            "ports",
            "chainage_start_m",
            "chainage_end_m",
            "station_m",
            "floor_index",
            "room_name",
            "bend_events",
            "schedule_dimensions_mm",
            "zone_tag",
            "assembly_order",
            "fabrication_tolerance_mm",
            "placement_tolerance_mm",
            "code_profile_id",
            "design_source_reference",
            "shape_standard",
            "override_approved",
        ):
            g.pop(key, None)
    else:
        profile = geometry.get("kind")
        if profile not in ("box", "extrusion", "cylinder", "sweep"):
            raise ValueError(f"Cannot reconstruct native geometry for {profile}")
        g = geometry
    return {
        "version": VERSION,
        "catalog": cid,
        "variant": variant,
        "profile": profile,
        "dimensions": g,
        "size": size,
        "scale": scale,
        "datum": origin[2] if "elevation_grid" in g else 0,
    }


def recipe_key(recipe):
    return hashlib.sha256(json.dumps(recipe, sort_keys=True, allow_nan=False).encode()).hexdigest()


def native_results(components, detail="detailed"):
    pending, keys, found = {}, [], {}
    for c in components:
        try:
            recipe = recipe_for(c)
            key = detail + recipe_key(recipe)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError(f"{c.get('id')}: {exc}") from exc
        keys.append(key)
        with _cache_lock:
            if key in _cache:
                found[key] = _cache[key][0]
                _cache.move_to_end(key)
            else:
                pending[key] = {"id": c["id"], "recipe": recipe}

    def fetch(batch):
        try:
            data = run_catalog_worker("mesh", {"detail": detail, "items": [pending[k] for k in batch]})
        except WorkerFailure as exc:
            if len(batch) > 1 and str(exc) in ("OUTPUT_LIMIT", "TIMEOUT", "INPUT_LIMIT"):
                at = len(batch) // 2
                fetch(batch[:at])
                fetch(batch[at:])
                return
            raise WorkerFailure(f"{pending[batch[0]]['id']}: {exc}") from exc
        results = json.loads(data)
        if len(results) != len(batch):
            raise ValueError("Incomplete CAD response")
        for key, result in zip(batch, results):
            if result.get("error"):
                raise ValueError(f"{pending[key]['id']}: {result['error']}")
            if result["hash"] != key[len(detail) :]:
                raise ValueError("Stale geometry response")
            found[key] = result
            with _cache_lock:
                mesh = result.get("mesh") or {}
                memory = 4096 + 200 * len(mesh.get("positions", ())) + 184 * len(mesh.get("triangles", ()))
                _cache[key] = (result, memory)
                while sum(v[1] for v in _cache.values()) > _MAX_CACHE or len(_cache) > 512:
                    _cache.popitem(last=False)

    todo = list(pending)
    for i in range(0, len(todo), 32):
        fetch(todo[i : i + 32])
    return [found[k] for k in keys]


def attach_results(components, results):
    for c, result in zip(components, results, strict=True):
        u = c.get("universal")
        if not u:
            continue
        q = u.setdefault("quantities", {})
        n = q.get("count", 1)
        density = (u.get("material") or {}).get("density_kg_m3")
        if not density or not math.isfinite(density) or density <= 0:
            raise ValueError(f"{c['id']}: missing material density")
        q.update(
            volume_m3=result["volume_m3"] * n,
            mass_kg=result["volume_m3"] * density * n,
            surface_area_m2=result["surface_area_m2"] * n,
        )
        if result.get("length_m") is not None:
            q["length_m"] = result["length_m"]
        u["cad"] = {k: v for k, v in result.items() if k != "mesh"}
        if is_trimesh_fallback_component(c):
            stamp_trimesh_fallback_diagnostics(c)
            u["cad"]["geometry_backend"] = "trimesh_fallback"
            u["cad"].setdefault("diagnostics", {})["worker_brep_valid"] = False
        for snap in (u.get("placement") or {}).get("snap_points", []):
            if snap["id"] in result["anchors"]:
                snap["local_m"] = result["anchors"][snap["id"]]


def resolved_document(document, *, meshes=False):
    from app.services.design.editable_model import expand_occurrence_patterns

    doc = deepcopy(document)
    doc["components"] = expand_occurrence_patterns(doc)
    if "occurrence_patterns" in doc:
        doc["occurrence_patterns"] = []
    sync_host_geometry(doc["components"])
    for c in doc["components"]:
        if is_trimesh_fallback_component(c):
            stamp_trimesh_fallback_diagnostics(c)
    components = [c for c in doc["components"] if c.get("universal")]
    if components:
        results = native_results(components)
        attach_results(components, results)
        if meshes:
            for c, result in zip(components, results):
                c["_native_mesh"] = result["mesh"]
    return doc


def sync_host_geometry(components):
    """Update paired hosts on a working copy, preserving standalone wall cutouts."""
    by_id = {c["id"]: c for c in components}
    linked = {}
    for c in components:
        u = c.get("universal") or {}
        host = (u.get("connections") or {}).get("host_component_id")
        if host in by_id and u["geometry"]["profile"] in ("window_assembly", "door_assembly"):
            linked[host] = by_id[host]
            linked[c["id"]] = c
    if linked:
        from .arch_parametric import sync_openings_and_wall_finishes

        sync_openings_and_wall_finishes(list(linked.values()))


def exchange_transform(component):
    """Convert legacy supervised XYZ Euler placements to the native ZYX frame."""
    transform = component.get("transform") or {}
    if (component.get("metadata") or {}).get("source") != "assistant_supervised_primitive":
        return transform
    from trimesh.transformations import euler_from_matrix, euler_matrix

    angles = transform.get("rotation_deg", (0, 0, 0))
    matrix = euler_matrix(*map(math.radians, angles), axes="rxyz")
    rotation = list(map(math.degrees, euler_from_matrix(matrix, axes="sxyz")))
    return {**transform, "rotation_deg": rotation}


def export_step(document):
    from app.services.design.editable_model import expand_occurrence_patterns

    document = deepcopy(document)
    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    if (
        str(doc_meta.get("geometry_backend") or "").strip().lower() == "trimesh_fallback"
        or doc_meta.get("worker_brep_valid") is False
    ):
        raise ValueError("AP242DIS STEP export blocked: document geometry fell back to trimesh_fallback (worker_brep_valid=False).")

    all_components = expand_occurrence_patterns(document)
    sync_host_geometry(all_components)
    requests = []
    for component in all_components:
        if not component.get("visible", True):
            continue
        if is_trimesh_fallback_component(component):
            stamp_trimesh_fallback_diagnostics(component)
            raise ValueError(
                f"{component.get('id')}: AP242DIS STEP export blocked because component fell back to "
                "trimesh_fallback (diagnostics.worker_brep_valid=False)."
            )
        try:
            recipe = recipe_for(component)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"{component['id']}: {exc}") from exc
        requests.append(
            {
                "recipe": recipe,
                "id": component["id"],
                "name": component.get("name"),
                "transform": exchange_transform(component),
            }
        )
    if not requests:
        raise ValueError("No visible components")
    return run_catalog_worker("step", {"items": requests})
