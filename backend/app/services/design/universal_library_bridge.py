"""Unified search, instantiation, and ModelRevision persistence bridge for the Universal Component Library."""

from __future__ import annotations

import copy
import math
from typing import Any
from uuid import uuid4

from app.core.coverage_registry import search_coverage_registry
from app.db.models import ModelRevision
from app.domain.universal_component import compute_hardware_volume_and_mass
from app.services.design.arch_catalog import build_arch_component, list_arch_catalog
from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.geotech_catalog import build_geotech_component, build_geotech_catalog
from app.services.design.hardware_catalog import build_hardware_component, build_hardware_catalog
from app.services.design.mep_catalog import build_mep_component, list_mep_catalog
from app.services.design.rebar_catalog import build_detailing_catalog, build_detailing_component
from app.services.design.rebar_member_integration import explode_member_cage_to_components
from app.services.design.special_infra_catalog import build_special_infra_catalog
from app.services.design.structural_catalog import build_structural_component, list_structural_catalog
from app.services.design.temp_works_catalog import build_temp_works_catalog
from app.services.design.transport_catalog import build_transport_catalog

ALL_DOMAINS: tuple[str, ...] = (
    "hardware",
    "detailing",
    "geotech",
    "structural",
    "arch",
    "mep",
    "transport",
    "special_infra",
    "temp_works",
)


def _domain_items(domain: str) -> list[dict[str, Any]]:
    if domain == "hardware":
        return build_hardware_catalog()
    if domain == "detailing":
        return build_detailing_catalog()
    if domain == "geotech":
        return build_geotech_catalog()
    if domain == "structural":
        return list(list_structural_catalog()["items"])
    if domain == "arch":
        return list(list_arch_catalog()["items"])
    if domain == "mep":
        return list(list_mep_catalog()["items"])
    if domain == "transport":
        return list(build_transport_catalog()["items"])
    if domain == "special_infra":
        return list(build_special_infra_catalog()["items"])
    if domain == "temp_works":
        return list(build_temp_works_catalog()["items"])
    return []


def search_universal_component_library(
    *,
    query: str = "",
    domain: str = "all",
    limit: int = 20,
) -> dict[str, Any]:
    """Search across all 9 Universal Component Library domains and the 775-entry Coverage Registry."""
    import re

    dom_norm = (domain or "all").strip().lower()
    target_domains = ALL_DOMAINS if dom_norm == "all" else (dom_norm,) if dom_norm in ALL_DOMAINS else ALL_DOMAINS
    stop_words = {"and", "or", "the", "for", "of", "with", "a", "an", "on", "in", "to"}
    raw_tokens = [t for t in re.split(r"[\s,/_-]+", (query or "").strip().lower()) if t]
    tokens = [t for t in raw_tokens if t not in stop_words] or raw_tokens

    exact_matched: list[dict[str, Any]] = []
    partial_scored: list[tuple[int, dict[str, Any]]] = []
    for dom in target_domains:
        for entry in _domain_items(dom):
            variants = entry.get("variants") or []
            item_dict = {
                "domain": dom,
                "catalog_id": entry["catalog_id"],
                "name": entry["name"],
                "family": entry.get("family"),
                "profile": entry.get("profile"),
                "standards": entry.get("standards") or [],
                "ifc_entity": entry.get("ifc_entity"),
                "variant_count": len(variants),
                "variants": [
                    {"variant_id": v.get("variant_id"), "label": v.get("label")}
                    for v in variants[:5]
                ],
            }
            if not tokens:
                exact_matched.append(item_dict)
                continue
            hay = " ".join(
                [
                    dom,
                    str(entry.get("catalog_id") or ""),
                    str(entry.get("name") or ""),
                    str(entry.get("family") or ""),
                    str(entry.get("profile") or ""),
                    " ".join(str(s) for s in (entry.get("standards") or [])),
                    " ".join(f"{v.get('variant_id', '')} {v.get('label', '')}" for v in variants),
                ]
            ).lower()
            hits = sum(1 for tok in tokens if tok in hay)
            if hits == len(tokens):
                exact_matched.append(item_dict)
            elif hits > 0:
                partial_scored.append((hits, item_dict))

    if exact_matched:
        matched = exact_matched
    else:
        partial_scored.sort(key=lambda pair: (-pair[0], pair[1]["catalog_id"]))
        matched = [item for _, item in partial_scored]

    reg_payload = search_coverage_registry(query=query, limit=8) if tokens else {"entries": []}
    reg_matches = list(reg_payload.get("entries") or [])[:8] if isinstance(reg_payload, dict) else list(reg_payload)[:8]
    return {
        "domain": dom_norm,
        "domainsSearched": list(target_domains),
        "totalMatched": len(matched),
        "items": matched[: max(1, min(50, int(limit)))],
        "coverageRegistryMatches": [
            {
                "registry_id": r.get("registry_id"),
                "name": r.get("name") or r.get("raw_label") or r.get("canonical_name"),
                "discipline": r.get("discipline"),
                "source_document": r.get("source_document"),
                "implementation_status": r.get("implementation_status"),
            }
            for r in reg_matches
        ],
    }


def search_universal_component_library_batch(
    *,
    queries: list[str],
    domain: str = "all",
    limit: int = 8,
) -> dict[str, Any]:
    """Execute up to 8 Universal Component Library queries in one compact batched call."""
    cleaned: list[str] = []
    seen_q: set[str] = set()
    for raw in queries:
        q = str(raw or "").strip()
        if q and q.lower() not in seen_q:
            seen_q.add(q.lower())
            cleaned.append(q)
        if len(cleaned) >= 8:
            break
    if not cleaned:
        return search_universal_component_library(query="", domain=domain, limit=limit)

    per_query_limit = max(1, min(6, int(limit)))
    results_by_query: dict[str, list[dict[str, Any]]] = {}
    unique_items: dict[str, dict[str, Any]] = {}
    for q in cleaned:
        res = search_universal_component_library(query=q, domain=domain, limit=per_query_limit)
        compact_rows: list[dict[str, Any]] = []
        for it in res.get("items") or []:
            vars_trimmed = (it.get("variants") or [])[:4]
            compact_item = {
                "domain": it.get("domain"),
                "catalog_id": it.get("catalog_id"),
                "name": it.get("name"),
                "family": it.get("family"),
                "ifc_entity": it.get("ifc_entity"),
                "variants": vars_trimmed,
            }
            compact_rows.append(
                {
                    "catalog_id": it.get("catalog_id"),
                    "name": it.get("name"),
                    "variant_ids": [v.get("variant_id") for v in vars_trimmed if v.get("variant_id")],
                }
            )
            cid = str(it.get("catalog_id") or "")
            if cid and cid not in unique_items:
                unique_items[cid] = compact_item
        results_by_query[q] = compact_rows

    return {
        "domain": (domain or "all").strip().lower(),
        "batchMode": True,
        "queriesRun": cleaned,
        "totalUnique": len(unique_items),
        "totalMatched": len(unique_items),
        "resultsByQuery": results_by_query,
        "items": list(unique_items.values()),
    }


def _validate_vec3(vec: list[float] | tuple[float, float, float], label: str) -> tuple[float, float, float]:
    if len(vec) != 3:
        raise ValueError(f"{label} must have exactly 3 coordinates")
    out: list[float] = []
    for val in vec:
        fv = float(val)
        if not math.isfinite(fv) or abs(fv) > 100000.0:
            raise ValueError(f"{label} values must be finite and within +-100000 m")
        out.append(fv)
    return (out[0], out[1], out[2])


def _locate_catalog_entry(catalog_id: str) -> tuple[str, dict[str, Any]]:
    cid_norm = (catalog_id or "").strip()
    for dom in ALL_DOMAINS:
        for entry in _domain_items(dom):
            if entry.get("catalog_id") == cid_norm:
                return dom, entry
    suggestions = search_universal_component_library(query=cid_norm.replace(".", " ").replace("_", " "), limit=5)
    hint = ", ".join(it["catalog_id"] for it in suggestions["items"][:5])
    raise ValueError(
        f"Unknown Universal Library catalog_id '{catalog_id}'."
        + (f" Matching IDs: {hint}" if hint else " Call search_universal_library first to get exact catalog_id.")
    )


def _component_from_template(
    domain: str,
    entry: dict[str, Any],
    *,
    component_id: str,
    variant_id: str | None,
    position_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float],
    custom_dimensions: dict[str, Any] | None,
    host_component_id: str | None,
    assembly_id: str | None,
    count: int,
) -> dict[str, Any]:
    variants = entry.get("variants") or []
    var = next((v for v in variants if v.get("variant_id") == variant_id), None) if variant_id else None
    if var is None:
        if not variants:
            raise ValueError(f"Catalog item {entry.get('catalog_id')} defines no variants")
        var = variants[0]
    tpl = copy.deepcopy(var.get("universal_template") or {})
    if not tpl:
        raise ValueError(f"Catalog item {entry.get('catalog_id')} variant {var.get('variant_id')} lacks universal_template")

    u_id = tpl.setdefault("identity", {})
    u_id["component_id"] = component_id
    u_id["revision"] = 1
    u_geom = tpl.setdefault("geometry", {})
    if custom_dimensions:
        for k, v in custom_dimensions.items():
            if v is not None:
                u_geom[k] = v
        u_geom["dimension_source"] = "custom"
    u_place = tpl.setdefault("placement", {})
    u_place["position_m"] = [round(v, 5) for v in position_m]
    u_place["rotation_deg"] = [round(v, 3) for v in rotation_deg]
    u_conn = tpl.setdefault("connections", {})
    if host_component_id:
        u_conn["host_component_id"] = host_component_id
    if assembly_id:
        tpl.setdefault("construction", {})["assembly_id"] = assembly_id

    from app.core.engineering_constants import PCC_DENSITY_KG_M3
    density = float((tpl.get("material") or {}).get("density_kg_m3") or PCC_DENSITY_KG_M3)
    from app.domain.universal_component import UniversalGeometryMeta

    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(
        UniversalGeometryMeta.model_validate(u_geom),
        density,
        count=count,
    )
    u_qty = tpl.setdefault("quantities", {})
    u_qty.update(count=count, length_m=length_m, area_m2=area_m2, volume_m3=vol_m3, mass_kg=mass_kg)

    sx = max(0.05, float(u_geom.get("width_mm") or u_geom.get("outer_diameter_mm") or 1000.0) / 1000.0)
    sy = max(0.05, float(u_geom.get("length_mm") or u_geom.get("width_mm") or 1000.0) / 1000.0)
    sz = max(0.05, float(u_geom.get("height_mm") or u_geom.get("thickness_mm") or 1000.0) / 1000.0)
    mat_meta = entry.get("material") or {}
    app_meta = entry.get("appearance") or {}
    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "parent_id": None,
            "name": f"{entry['name']} ({var['variant_id']})",
            "category": entry.get("default_layer") or entry.get("layer") or entry.get("category") or domain,
            "layer_group": entry.get("family") or domain,
            "material_family": mat_meta.get("family") or "concrete",
            "visible": True,
            "locked": False,
            "geometry": {"kind": "box", "size": [round(sx, 4), round(sy, 4), round(sz, 4)]},
            "transform": {
                "position": [round(v, 5) for v in position_m],
                "rotation_deg": [round(v, 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {
                "name": f"{var.get('grade', mat_meta.get('grade', 'Std'))}",
                "color": app_meta.get("color", "#64748B"),
                "roughness": float(app_meta.get("roughness", 0.55)),
                "metalness": float(app_meta.get("metalness", 0.25)),
            },
            "quantity": {"included": bool(entry.get("included_in_qty", True))},
            "metadata": {
                "source": "assistant_universal_library",
                "domain": domain,
                "catalog_id": entry["catalog_id"],
                "variant_id": var["variant_id"],
            },
            "universal": tpl,
        },
        in_place=True,
    )


def instantiate_universal_components(
    *,
    catalog_id: str,
    variant_id: str | None = None,
    position_m: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    centerline_m: list[list[float]] | list[tuple[float, float, float]] | None = None,
    custom_dimensions: dict[str, Any] | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    bar_mark: str | None = None,
    shape_code: str | None = None,
    cover_m: float | None = None,
    code_profile_id: str | None = None,
    count: int = 1,
    array_count: int = 1,
    array_step_m: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[str, str, list[dict[str, Any]]]:
    """Build 1..24 Universal Component instances using the authoritative domain builders."""
    domain, entry = _locate_catalog_entry(catalog_id)
    base_pos = _validate_vec3(position_m, "position_m")
    rot = _validate_vec3(rotation_deg, "rotation_deg")
    step = _validate_vec3(array_step_m, "array_step_m")
    cl_tuples = [tuple(float(c) for c in pt[:3]) for pt in centerline_m] if centerline_m else None
    n_arr = max(1, min(24, int(array_count)))
    n_qty = max(1, min(500, int(count)))

    built: list[dict[str, Any]] = []
    used_var = variant_id or str((entry.get("variants") or [{}])[0].get("variant_id") or "")
    batch_tag = uuid4().hex[:6]

    for idx in range(n_arr):
        pos_i = (
            round(base_pos[0] + idx * step[0], 5),
            round(base_pos[1] + idx * step[1], 5),
            round(base_pos[2] + idx * step[2], 5),
        )
        cid = f"univ_{catalog_id.replace('.', '_')}_{batch_tag}_{idx + 1}"
        if domain == "hardware":
            comp = build_hardware_component(
                catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                custom_dimensions=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
                count=n_qty,
            )
        elif domain == "detailing":
            comp = build_detailing_component(
                catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                centerline_m=cl_tuples,
                custom_dimensions=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
                bar_mark=bar_mark,
                shape_code=shape_code,
                cover_m=cover_m,
                code_profile_id=code_profile_id,
                count=n_qty,
            )
        elif domain == "geotech":
            comp = build_geotech_component(
                catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                custom_dimensions=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
            )
        elif domain == "structural":
            comp = build_structural_component(
                catalog_id=catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                dimension_overrides_mm=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
            )
        elif domain == "arch":
            comp = build_arch_component(
                catalog_id=catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                dimension_overrides_mm=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
            )
        elif domain == "mep":
            comp = build_mep_component(
                catalog_id=catalog_id,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                centerline_m=cl_tuples,
                dimension_overrides_mm=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
            )
        else:
            comp = _component_from_template(
                domain,
                entry,
                component_id=cid,
                variant_id=variant_id,
                position_m=pos_i,
                rotation_deg=rot,
                custom_dimensions=custom_dimensions,
                host_component_id=host_component_id,
                assembly_id=assembly_id,
                count=n_qty,
            )
        comp.setdefault("metadata", {})["assistant_universal_library"] = True
        used_var = str((comp.get("universal") or {}).get("identity", {}).get("variant") or used_var)
        built.append(comp)

    return domain, used_var, built


def insert_universal_components_into_revision(
    db: Any,
    project: Any,
    rev: ModelRevision,
    *,
    catalog_id: str,
    variant_id: str | None = None,
    position_m: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    centerline_m: list[list[float]] | None = None,
    custom_dimensions: dict[str, Any] | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    bar_mark: str | None = None,
    shape_code: str | None = None,
    cover_m: float | None = None,
    code_profile_id: str | None = None,
    count: int = 1,
    array_count: int = 1,
    array_step_m: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    summary: str = "",
    actor_id: int | None = None,
) -> dict[str, Any]:
    """Instantiate Universal Library component(s) and persist them into a new ModelRevision."""
    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")

    domain, used_var, added = instantiate_universal_components(
        catalog_id=catalog_id,
        variant_id=variant_id,
        position_m=position_m,
        rotation_deg=rotation_deg,
        centerline_m=centerline_m,
        custom_dimensions=custom_dimensions,
        host_component_id=host_component_id,
        assembly_id=assembly_id,
        bar_mark=bar_mark,
        shape_code=shape_code,
        cover_m=cover_m,
        code_profile_id=code_profile_id,
        count=count,
        array_count=array_count,
        array_step_m=array_step_m,
    )

    doc = copy.deepcopy(rev.document_json)
    comps: list[dict[str, Any]] = list(doc.get("components") or [])
    comps.extend(added)
    doc["components"] = comps

    enforce_pre_save_bim_qa(
        {"components": added, "project_type": getattr(project, "project_type", None)},
        strict_catalog_identity=True,
        check_connectivity=False,
        check_clashes=True,
        check_rebar=True,
    )
    enforce_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=False,
        check_clashes=True,
        check_rebar=True,
    )

    meta = doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append(
        {
            "type": "insert_universal_component",
            "domain": domain,
            "catalogId": catalog_id,
            "variantId": used_var,
            "parentRevisionId": rev.id,
            "addedCount": len(added),
            "addedIds": [c["id"] for c in added],
        }
    )
    meta["surgical_patches"] = history[-20:]

    from app.services.pipeline.command_service import ProjectCommandService
    new_rev = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=rev.design_scenario_id,
        actor_id=actor_id,
        document=doc,
        source="manual_edit",
        action="insert_universal_component",
        prompt=summary or None,
        allow_in_collaborative_mode=True,
        normalize_document=True,
        validate_doc=False,
        bim_qa_mode="none",
        qa_bypass_reason="pre_validated_in_universal_library_bridge",
        commit=True,
    ).revision
    db.refresh(new_rev)
    return {
        "kind": "model_updated",
        "operation": "insert_universal_component",
        "domain": domain,
        "catalogId": catalog_id,
        "variantId": used_var,
        "projectId": project.id,
        "scenarioId": rev.design_scenario_id,
        "revisionId": new_rev.id,
        "revisionNumber": new_rev.revision_number,
        "addedCount": len(added),
        "addedComponentIds": [c["id"] for c in added],
        "summary": summary or f"Inserted {len(added)} Universal Library component(s) ({catalog_id} · {used_var}) in revision {new_rev.revision_number}.",
    }


def explode_rebar_cage_in_revision(
    db: Any,
    project: Any,
    rev: ModelRevision,
    *,
    member_component_id: str,
    actor_id: int | None = None,
) -> dict[str, Any]:
    """Explode a batched member cage into individually inspectable Universal `det.rebar.*` components and save a new ModelRevision."""
    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")

    doc = copy.deepcopy(rev.document_json)
    comps = list(doc.get("components") or [])
    req = member_component_id.strip()
    exact = next((c for c in comps if str(c.get("id") or "") == req or str(c.get("name") or "") == req), None)
    if exact is None:
        cages = [
            f"{c.get('id')} ({c.get('name')})"
            for c in comps
            if isinstance((c.get("metadata") or {}).get("reinforcement_model"), dict)
        ]
        raise ValueError(
            f"Rebar cage '{member_component_id}' not found in revision {rev.id}."
            + (f" Available cages: {', '.join(cages[:10])}" if cages else " No hybrid reinforcement_model cages exist.")
        )

    exploded = explode_member_cage_to_components(doc, str(exact.get("id") or ""))
    if exploded["exploded_count"] == 0:
        return {
            "kind": "model_updated",
            "operation": "explode_rebar_cage",
            "memberComponentId": exploded["member_component_id"],
            "projectId": project.id,
            "scenarioId": rev.design_scenario_id,
            "revisionId": rev.id,
            "revisionNumber": rev.revision_number,
            "addedCount": 0,
            "addedComponentIds": [],
            "summary": f"Rebar cage {exploded['member_component_id']} was already exploded into individual Universal bars in revision {rev.revision_number}.",
        }

    updated_doc = exploded["updated_document"]
    meta = updated_doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append(
        {
            "type": "explode_rebar_cage",
            "memberComponentId": exploded["member_component_id"],
            "parentRevisionId": rev.id,
            "addedCount": exploded["exploded_count"],
        }
    )
    meta["surgical_patches"] = history[-20:]

    from app.services.pipeline.command_service import ProjectCommandService
    new_rev = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=rev.design_scenario_id,
        actor_id=actor_id,
        document=updated_doc,
        source="manual_edit",
        action="explode_rebar_cage",
        allow_in_collaborative_mode=True,
        normalize_document=True,
        validate_doc=False,
        bim_qa_mode="warn",
        commit=True,
    ).revision
    db.refresh(new_rev)
    return {
        "kind": "model_updated",
        "operation": "explode_rebar_cage",
        "memberComponentId": exploded["member_component_id"],
        "projectId": project.id,
        "scenarioId": rev.design_scenario_id,
        "revisionId": new_rev.id,
        "revisionNumber": new_rev.revision_number,
        "addedCount": exploded["exploded_count"],
        "addedComponentIds": [c["id"] for c in exploded["components"][:30]],
        "summary": f"Exploded {exploded['member_component_id']} into {exploded['exploded_count']} individual Universal `det.rebar.*` components in revision {new_rev.revision_number}.",
    }
