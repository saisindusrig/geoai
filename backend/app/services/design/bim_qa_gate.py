"""Pre-Save BIM QA Gate & Physical Validation Firewall.

Enforces 6 deterministic quality gates before any generated or edited 3D model
can be published as a saved revision or GLB/IFC artifact:
  1. Strict Catalog Identity (`identity_and_catalog`)
  2. Structural Load-Path Connectivity (`structural_connectivity`)
  3. Multi-Discipline BIM Clashes (`bim_clashes`)
  4. Code-Profiled Rebar Validation (`rebar_validation`)
  5. 4D Sequencing & Temporary Works (`4d_sequencing`)
  6. Unverified Evidence & False-Pass Prevention (`evidence_and_false_pass`)
"""

from __future__ import annotations

from collections import deque
from typing import Any

from app.domain.routing_errors import GeneratorExecutionError
from app.services.design.bbs_and_clash import check_internal_rebar_clearances
from app.services.design.bim_coordination import (
    _SpatialProxy,
    _build_spatial_proxy,
    exact_proxy_gap_m,
    run_bim_clash_detection,
)
from app.services.design.catalog_identity import (
    get_catalog_entry_summary,
    get_supported_ocp_profiles,
    is_placeholder_catalog_id,
    is_registered_catalog_id,
)
from app.services.design.construction_stage_checker import check_construction_stage_feasibility
from app.services.design.editable_model import expand_occurrence_patterns


class BimQaGateError(GeneratorExecutionError):
    """Raised when a model fails the Pre-Save BIM QA Gate."""

    def __init__(self, report: dict[str, Any]) -> None:
        summary = report.get("summary") or "Model failed Pre-Save BIM QA Gate."
        super().__init__(summary, details=report)
        self.report = report


def _check_component_identity(
    comp: dict[str, Any],
    idx: int,
    *,
    exempt_cad_mesh: bool = False,
    exempt_conceptual_platform: bool = False,
    exempt_legacy_component_ids: frozenset[str] | set[str] = frozenset(),
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    cid_str = str(comp.get("id") or comp.get("name") or f"components[{idx}]")
    geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
    kind = str(geom.get("kind") or comp.get("kind") or "").lower()
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_ident = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}

    # Always reject explicit null identity/catalog_id or placeholder/unregistered catalog_id values
    if "identity" in comp and comp["identity"] is None:
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "IDENTITY_NULL",
            "message": f"{cid_str}: explicit `identity: null` is forbidden.",
        })
        return violations

    if "catalog_id" in comp and comp["catalog_id"] is None:
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "CATALOG_ID_NULL",
            "message": f"{cid_str}: explicit `catalog_id: null` is forbidden.",
        })
        return violations

    ident = comp.get("identity")
    top_cat = comp.get("catalog_id")
    ident_cat = ident.get("catalog_id") if isinstance(ident, dict) else None
    u_cat = u_ident.get("catalog_id") if u_ident else None
    meta_cat = meta.get("catalog_id")

    for label_src, cand in (
        ("catalog_id", top_cat),
        ("identity.catalog_id", ident_cat),
        ("universal.identity.catalog_id", u_cat),
        ("metadata.catalog_id", meta_cat),
    ):
        if isinstance(cand, str) and cand.strip():
            if is_placeholder_catalog_id(cand):
                violations.append({
                    "gate": "identity_and_catalog",
                    "component_id": cid_str,
                    "code": "PLACEHOLDER_CATALOG_ID",
                    "message": f"{cid_str}: placeholder {label_src} '{cand}' is forbidden.",
                })
            elif not is_registered_catalog_id(cand):
                violations.append({
                    "gate": "identity_and_catalog",
                    "component_id": cid_str,
                    "code": "UNREGISTERED_CATALOG_ID",
                    "message": f"{cid_str}: unregistered {label_src} '{cand}'.",
                })

    if isinstance(top_cat, str) and isinstance(ident_cat, str) and top_cat.strip() != ident_cat.strip():
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "CATALOG_ID_MISMATCH",
            "message": f"{cid_str}: top-level catalog_id '{top_cat}' != identity.catalog_id '{ident_cat}'.",
        })

    is_supervised_conceptual = (
        meta.get("source") == "assistant_supervised_primitive"
        and meta.get("engineering") == "UNVERIFIED_GEOMETRY_ONLY"
        and (comp.get("quantity") or {}).get("included") is False
    )
    is_legacy_preserved = (
        cid_str in exempt_legacy_component_ids
        and "identity" not in comp
        and "catalog_id" not in comp
    )
    is_exempt = (
        (exempt_cad_mesh and kind == "cad_mesh")
        or (
            exempt_conceptual_platform
            and (meta.get("engineering_status") == "conceptual_unverified" or is_supervised_conceptual)
        )
        or is_legacy_preserved
    )
    if is_exempt:
        return violations

    if not isinstance(ident, dict) or not str(ident.get("component_id") or "").strip():
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "MISSING_IDENTITY",
            "message": f"{cid_str}: missing valid non-null top-level `identity` object.",
        })
        return violations

    if not isinstance(top_cat, str) or not is_registered_catalog_id(top_cat):
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "MISSING_REGISTERED_CATALOG_ID",
            "message": f"{cid_str}: missing registered top-level `catalog_id` (got {top_cat!r}).",
        })

    if not isinstance(ident_cat, str) or not is_registered_catalog_id(ident_cat):
        violations.append({
            "gate": "identity_and_catalog",
            "component_id": cid_str,
            "code": "MISSING_IDENTITY_CATALOG_ID",
            "message": f"{cid_str}: missing registered `identity.catalog_id` (got {ident_cat!r}).",
        })

    if isinstance(top_cat, str) and is_registered_catalog_id(top_cat):
        entry = get_catalog_entry_summary(top_cat) or {}
        registered_variants = entry.get("variants") or ()
        if registered_variants:
            for v_src, v_val in (
                ("identity.variant", ident.get("variant")),
                ("universal.identity.variant", u_ident.get("variant")),
                ("metadata.variant_id", meta.get("variant_id")),
            ):
                if isinstance(v_val, str) and v_val.strip() and v_val.strip() not in registered_variants:
                    violations.append({
                        "gate": "identity_and_catalog",
                        "component_id": cid_str,
                        "code": "UNREGISTERED_VARIANT_ID",
                        "message": f"{cid_str}: unregistered {v_src} '{v_val}' for catalog '{top_cat}'.",
                    })
                    break

    u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else None
    if u_geom and isinstance(u_geom.get("profile"), str) and u_geom["profile"].strip():
        raw_profile = u_geom["profile"].strip()
        try:
            from app.domain.universal_component import resolve_effective_profile
            eff_profile = resolve_effective_profile(
                raw_profile,
                str(top_cat or ident_cat or ""),
                str(ident.get("variant") or u_ident.get("variant") or ""),
            )
        except Exception:
            eff_profile = raw_profile
        if eff_profile not in get_supported_ocp_profiles():
            violations.append({
                "gate": "identity_and_catalog",
                "component_id": cid_str,
                "code": "UNSUPPORTED_OCP_PROFILE",
                "message": f"{cid_str}: universal.geometry.profile '{raw_profile}' (resolved '{eff_profile}') is not supported by OCP native catalog.",
            })

    return violations


def _aabb_gap_m(a: _SpatialProxy, b: _SpatialProxy) -> float:
    gx = max(0.0, max(a.aabb_min[0] - b.aabb_max[0], b.aabb_min[0] - a.aabb_max[0]))
    gy = max(0.0, max(a.aabb_min[1] - b.aabb_max[1], b.aabb_min[1] - a.aabb_max[1]))
    gz = max(0.0, max(a.aabb_min[2] - b.aabb_max[2], b.aabb_min[2] - a.aabb_max[2]))
    return (gx * gx + gy * gy + gz * gz) ** 0.5


def _exact_proxy_gap_m(a: _SpatialProxy, b: _SpatialProxy) -> float:
    return exact_proxy_gap_m(a, b)


def _is_connector_det(comp: dict[str, Any], proxy: _SpatialProxy) -> bool:
    if proxy.discipline != "DET":
        return False
    cat = proxy.category.lower()
    name = proxy.name.lower()
    hay = f"{cat} {name}"
    if any(tok in hay for tok in ("rebar", "stirrup", "pt_duct", "tendon", "bolt", "stud")):
        return False
    return any(tok in hay for tok in ("gusset", "end_plate", "endplate", "base_plate", "baseplate", "splice", "stiffener"))


def _is_grounded_root(
    comp: dict[str, Any],
    proxy: _SpatialProxy,
    *,
    has_subsurface_roots: bool,
    min_str_z: float,
    max_foundation_top_z: float | None,
) -> bool:
    cat = proxy.category.lower()
    name = proxy.name.lower()
    hay = f"{cat} {name}"
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}

    if proxy.discipline == "GEO" or proxy.role == "foundation":
        return True
    if any(
        tok in hay
        for tok in (
            "pile_cap",
            "pilecap",
            "abutment",
            "wingwall",
            "slab_on_grade",
            "slab-on-grade",
            "plinth",
            "raft",
            "runway",
            "apron",
            "pavement",
            "ballast",
            "sleeper",
            "subbase",
            "subgrade",
            "submat",
            "rail",
            "tunnel",
            "lining",
            "invert",
            "breakwater",
            "gravity_dam",
            "dam_monolith",
            "monolith",
            "riprap",
            "retaining",
            "seawall",
            "helipad",
        )
    ):
        return True
    if meta.get("support_node_id") or meta.get("grounded_support") or meta.get("foundation_kind"):
        return True

    if proxy.discipline == "STR" and proxy.role in ("column", "wall", "bearing", "cap", "slab"):
        if not has_subsurface_roots and proxy.aabb_min[2] <= min_str_z + 0.40:
            return True
        if (
            has_subsurface_roots
            and max_foundation_top_z is not None
            and proxy.role in ("column", "wall")
            and proxy.aabb_min[2] <= max_foundation_top_z + 0.25
        ):
            return True
    return False


def _is_non_loadpath_str_accessory(comp: dict[str, Any], proxy: _SpatialProxy) -> bool:
    """Exclude purely non-primary landscape/signage accessories while checking every structural element."""
    cat = proxy.category.lower()
    name = proxy.name.lower()
    hay = f"{cat} {name}"
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    if proxy.federated or meta.get("non_structural_accessory"):
        return True
    return any(
        tok in hay
        for tok in (
            "signage",
            "marking",
            "pavement_marking",
            "beacon",
            "sensor",
            "shm",
            "mast_arm",
            "luminaire",
        )
    )


def _check_structural_connectivity(
    components: list[dict[str, Any]],
    *,
    gap_tol_m: float = 0.48,
) -> list[dict[str, Any]]:
    node_items: list[tuple[int, dict[str, Any], _SpatialProxy]] = []
    for idx, comp in enumerate(components):
        if not isinstance(comp, dict) or comp.get("visible") is False:
            continue
        p = _build_spatial_proxy(comp, idx)
        if p is None:
            continue
        if p.discipline in ("STR", "GEO") or _is_connector_det(comp, p):
            node_items.append((len(node_items), comp, p))

    str_indices = [
        k
        for k, comp, p in node_items
        if p.discipline == "STR" and not _is_non_loadpath_str_accessory(comp, p)
    ]
    if len(str_indices) <= 1:
        # Single isolated STR element only checked when foundations/GEO exist too
        if not str_indices:
            return []
        has_geo_or_found = any(p.discipline == "GEO" or p.role == "foundation" for _, _, p in node_items)
        if not has_geo_or_found:
            return []

    has_subsurface_roots = any(
        p.discipline == "GEO"
        or p.role == "foundation"
        or any(tok in f"{p.category.lower()} {p.name.lower()}" for tok in ("pile_cap", "pilecap", "abutment", "raft", "invert"))
        for _, _, p in node_items
    )
    min_str_z = min((node_items[k][2].aabb_min[2] for k in str_indices), default=0.0)
    found_tops = [
        p.aabb_max[2]
        for _, _, p in node_items
        if p.role == "foundation" or "pile_cap" in p.category.lower() or "raft" in p.category.lower()
    ]
    max_foundation_top_z = max(found_tops) if found_tops else None

    roots: list[int] = [
        k
        for k, comp, p in node_items
        if _is_grounded_root(
            comp,
            p,
            has_subsurface_roots=has_subsurface_roots,
            min_str_z=min_str_z,
            max_foundation_top_z=max_foundation_top_z,
        )
    ]
    if not roots and str_indices:
        # Fallback: lowest structural supports anchor the load-path check
        low_z = min(node_items[k][2].aabb_min[2] for k in str_indices)
        roots = [k for k in str_indices if node_items[k][2].aabb_min[2] <= low_z + 0.35]

    n = len(node_items)
    adj: list[list[int]] = [[] for _ in range(n)]
    id_to_node_idx: dict[str, int] = {}
    for k, comp, p in node_items:
        id_to_node_idx[p.comp_id] = k
        if comp.get("id"):
            id_to_node_idx[str(comp["id"])] = k

    # Explicit parent/host edges
    for k, comp, _ in node_items:
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        u_conn = univ.get("connections") if isinstance(univ.get("connections"), dict) else {}
        for ref in (
            comp.get("parent_id"),
            meta.get("assembly_parent"),
            meta.get("parent_id"),
            meta.get("host_component_id"),
            u_conn.get("host_component_id"),
        ):
            if isinstance(ref, str) and ref in id_to_node_idx:
                j = id_to_node_idx[ref]
                if j != k:
                    adj[k].append(j)
                    adj[j].append(k)

    # Explicit FEA analytical node-sharing edges (same node_i / node_j)
    node_to_items: dict[int, list[int]] = {}
    for k, _, p in node_items:
        for anode in getattr(p, "analytical_nodes", ()):
            if anode is not None:
                node_to_items.setdefault(anode, []).append(k)
    for group in node_to_items.values():
        if len(group) > 1:
            hub = group[0]
            for other in group[1:]:
                adj[hub].append(other)
                adj[other].append(hub)

    # Sweep-and-prune 3D proximity adjacency
    broad_tol = gap_tol_m + 0.12
    order = sorted(range(n), key=lambda k: node_items[k][2].aabb_min[0])
    for pos_i, idx_a in enumerate(order):
        pa = node_items[idx_a][2]
        max_x = pa.aabb_max[0] + broad_tol
        for pos_j in range(pos_i + 1, n):
            idx_b = order[pos_j]
            pb = node_items[idx_b][2]
            if pb.aabb_min[0] > max_x:
                break
            if _aabb_gap_m(pa, pb) > broad_tol:
                continue
            if _exact_proxy_gap_m(pa, pb) <= gap_tol_m:
                adj[idx_a].append(idx_b)
                adj[idx_b].append(idx_a)

    visited = [False] * n
    q: deque[int] = deque()
    for r in roots:
        if not visited[r]:
            visited[r] = True
            q.append(r)

    while q:
        cur = q.popleft()
        for nxt in adj[cur]:
            if not visited[nxt]:
                visited[nxt] = True
                q.append(nxt)

    violations: list[dict[str, Any]] = []
    for k in str_indices:
        if visited[k]:
            continue
        _, comp, p = node_items[k]
        # Compute nearest gap to any visited/root structural element for diagnostics
        nearest_gap: float | None = None
        for r_idx in range(n):
            if not visited[r_idx]:
                continue
            g = _exact_proxy_gap_m(p, node_items[r_idx][2])
            if nearest_gap is None or g < nearest_gap:
                nearest_gap = g
        violations.append({
            "gate": "structural_connectivity",
            "component_id": p.comp_id,
            "component_name": p.name,
            "role": p.role,
            "z_min_m": round(p.aabb_min[2], 3),
            "nearest_support_gap_m": round(nearest_gap, 3) if nearest_gap is not None else None,
            "code": "FLOATING_DISCONNECTED_MEMBER",
            "message": (
                f"{p.name} ({p.comp_id}, z_min={round(p.aabb_min[2], 3)}m) is disconnected from any grounded "
                f"structural load path (nearest gap={round(nearest_gap, 3) if nearest_gap is not None else '?'}m > {gap_tol_m}m)."
            ),
        })
    return violations


def _check_bim_clashes(components: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    clash_report = run_bim_clash_detection(components)
    violations: list[dict[str, Any]] = []
    for c in clash_report.get("clashes") or []:
        ctype = c.get("clash_type")
        sev = c.get("severity")
        da = c.get("discipline_a")
        db = c.get("discipline_b")
        pair = frozenset((da, db))

        blocking = False
        if ctype == "duplicate" and ("STR" in pair or "MEP" in pair):
            blocking = True
        elif ctype == "hard":
            if sev == "critical":
                blocking = True
            elif sev == "major" and pair in (
                frozenset(("STR", "MEP")),
                frozenset(("DET", "MEP")),
                frozenset(("STR", "ARCH")),
                frozenset(("STR", "STR")),
            ):
                blocking = True

        if blocking:
            violations.append({
                "gate": "bim_clashes",
                "code": f"BIM_{str(ctype).upper()}_{str(sev).upper()}",
                "clash_key": c.get("clash_key"),
                "component_a_id": c.get("component_a_id"),
                "component_b_id": c.get("component_b_id"),
                "severity": sev,
                "penetration_mm": c.get("penetration_mm"),
                "message": c.get("title") or c.get("description"),
            })
    return violations, clash_report


def _check_rebar(components: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    has_rebar = any(
        isinstance(c, dict)
        and (
            str(c.get("category") or c.get("layer") or "").lower() in ("rebar_cages", "pt_ducts")
            or str(c.get("catalog_id") or "").startswith(("det.rebar.", "det.pt."))
            or isinstance((c.get("metadata") or {}).get("reinforcement_model"), dict)
            or isinstance((c.get("metadata") or {}).get("detailing_spec"), dict)
        )
        for c in components
    )
    if not has_rebar:
        return [], None

    audit = check_internal_rebar_clearances(components)
    violations: list[dict[str, Any]] = []

    for key, code in (
        ("cover_violations", "REBAR_COVER_FAIL"),
        ("spacing_violations", "REBAR_SPACING_FAIL"),
        ("bend_violations", "REBAR_BEND_FAIL"),
        ("seismic_violations", "REBAR_SEISMIC_FAIL"),
        ("pt_clash_details", "PT_REBAR_CLASH"),
        ("opening_clashes", "REBAR_OPENING_CLASH"),
    ):
        for msg in audit.get(key) or []:
            violations.append({
                "gate": "rebar_validation",
                "code": code,
                "message": str(msg),
            })

    # Catch any discrete FAIL finding in cover/spacing/seismic/fabrication/coordination not already listed
    seen_msgs = {v["message"] for v in violations}
    for fd in audit.get("findings") or []:
        if fd.get("status") != "FAIL":
            continue
        rgroup = str(fd.get("rule_group") or "").lower()
        if rgroup not in ("cover", "spacing", "seismic", "fabrication", "coordination"):
            continue
        # Only raise matrix cover/spacing/seismic/fabrication failures when universal detailing hosts triggered them
        if rgroup == "cover" or (audit.get("rebar_assemblies_audited", 0) > 0):
            summary = f"{fd.get('rule_id')} ({fd.get('member_id')}): {fd.get('evidence_summary')}"
            if str(fd.get("evidence_summary") or "") not in seen_msgs and summary not in seen_msgs:
                # Skip duplicate report if COVER already passed in audit cover_violations check? No, COVER.MIN_OUTER_SURFACE is authoritative!
                violations.append({
                    "gate": "rebar_validation",
                    "code": str(fd.get("rule_id") or "REBAR_CODE_FAIL"),
                    "member_id": fd.get("member_id"),
                    "message": summary,
                })
                seen_msgs.add(summary)

    return violations, audit


_UNVERIFIED_EVIDENCE_TOKENS = {
    "SOIL_BEARING_CAPACITY",
    "SURVEY_DATUM",
    "SURVEY_ACCURACY",
    "ROAD_TIE_INS",
    "DEMAND_FORCES",
    "GROUNDWATER",
    "UTILITIES",
    "LOCAL_CODE",
}


def _check_4d_sequencing(components: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Gate 5: Validate temporary works 4D sequencing (install_day, duration_days, removal_day, acyclic predecessors)."""
    violations: list[dict[str, Any]] = []
    comp_ids = {str(c.get("id") or "") for c in components if isinstance(c, dict) and c.get("id")}
    pred_map: dict[str, list[str]] = {}
    temp_count = 0

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or f"components[{idx}]")
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        con = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}

        is_temp = bool(comp.get("is_temporary") or con.get("is_temporary"))
        preds_raw = con.get("predecessor_ids") if con.get("predecessor_ids") is not None else comp.get("predecessor_ids")
        preds = [str(p) for p in preds_raw] if isinstance(preds_raw, (list, tuple)) else []
        pred_map[cid] = preds
        for pid in preds:
            if pid == cid:
                violations.append({
                    "gate": "4d_sequencing",
                    "component_id": cid,
                    "code": "SELF_PREDECESSOR_CYCLE",
                    "message": f"Component {cid} lists itself as a 4D predecessor.",
                })
            elif pid not in comp_ids:
                violations.append({
                    "gate": "4d_sequencing",
                    "component_id": cid,
                    "code": "MISSING_4D_PREDECESSOR",
                    "message": f"Component {cid} references unknown 4D predecessor {pid!r}.",
                })

        if not is_temp:
            continue
        temp_count += 1
        install_day = con.get("install_day") if con.get("install_day") is not None else comp.get("install_day")
        duration_days = con.get("duration_days") if con.get("duration_days") is not None else comp.get("duration_days")
        removal_day = con.get("removal_day") if con.get("removal_day") is not None else comp.get("removal_day")

        if install_day is None or float(install_day) < 0:
            violations.append({
                "gate": "4d_sequencing",
                "component_id": cid,
                "code": "TEMP_WORKS_INVALID_INSTALL_DAY",
                "message": f"Temporary works {cid} requires non-negative install_day (got {install_day!r}).",
            })
        if duration_days is not None and float(duration_days) <= 0:
            violations.append({
                "gate": "4d_sequencing",
                "component_id": cid,
                "code": "TEMP_WORKS_INVALID_DURATION",
                "message": f"Temporary works {cid} requires duration_days > 0 (got {duration_days!r}).",
            })
        if removal_day is None or (install_day is not None and float(removal_day) <= float(install_day)):
            violations.append({
                "gate": "4d_sequencing",
                "component_id": cid,
                "code": "TEMP_WORKS_INVALID_REMOVAL_DAY",
                "message": (
                    f"Temporary works {cid} requires removal_day > install_day "
                    f"(install_day={install_day!r}, removal_day={removal_day!r})."
                ),
            })

    # DFS cycle detection on predecessor graph
    visit_state: dict[str, int] = {}

    def _has_cycle(node: str) -> bool:
        st = visit_state.get(node, 0)
        if st == 1:
            return True
        if st == 2:
            return False
        visit_state[node] = 1
        for p in pred_map.get(node, ()):
            if p in pred_map and _has_cycle(p):
                return True
        visit_state[node] = 2
        return False

    for nid in pred_map:
        if visit_state.get(nid, 0) == 0 and _has_cycle(nid):
            violations.append({
                "gate": "4d_sequencing",
                "component_id": nid,
                "code": "PREDECESSOR_CYCLE_DETECTED",
                "message": f"Circular 4D dependency detected involving {nid}.",
            })
            break

    stage_rep = check_construction_stage_feasibility(components)
    for sv in stage_rep.get("violations") or []:
        violations.append(sv)

    schedule_summary: dict[str, Any] = {"temporary_count": temp_count, "total_duration_days": 0}
    if temp_count > 0 or any(pred_map.values()):
        try:
            from app.services.design.lod_sequencing_reality import build_4d_construction_schedule

            sched = build_4d_construction_schedule(components)
            schedule_summary = {
                "temporary_count": temp_count,
                "total_duration_days": sched.get("total_duration_days", 0),
                "critical_path_count": len(sched.get("critical_path_component_ids") or []),
            }
        except Exception as exc:
            violations.append({
                "gate": "4d_sequencing",
                "component_id": None,
                "code": "SCHEDULE_BUILD_FAILED",
                "message": f"4D schedule computation failed: {exc}",
            })
    return violations, schedule_summary


def _check_evidence_and_false_pass(
    document: dict[str, Any],
    components: list[dict[str, Any]],
    rebar_audit: dict[str, Any] | None,
    *,
    require_verified_evidence: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Gate 6: Block false PASS / SIGNED_OFF / READY_FOR_ISSUE when site/demand evidence is unverified."""
    blocking: list[dict[str, Any]] = []
    advisory: list[dict[str, Any]] = []
    unverified_tags: set[str] = set()

    meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    origin = document.get("origin") if isinstance(document.get("origin"), dict) else {}
    site_ctx = document.get("site_context") if isinstance(document.get("site_context"), dict) else {}

    for key_container in (
        document,
        meta,
        meta.get("engineering_brief"),
        document.get("design_brief"),
        document.get("universal_blueprint_verification"),
        meta.get("universal_blueprint_verification"),
    ):
        if not isinstance(key_container, dict):
            continue
        for k in ("missing_evidence", "unknowns", "unknown_evidence"):
            vals = key_container.get(k)
            if isinstance(vals, (list, tuple, set)):
                for item in vals:
                    tok = str(item or "").strip().upper()
                    if tok:
                        unverified_tags.add(tok)
        if str(key_container.get("soil_bearing_source") or "").strip().upper() == "ASSUMED_GEOTECH_DEFAULT":
            unverified_tags.add("SOIL_BEARING_CAPACITY")

    for ev_container in (document.get("engineering_evaluation"), meta.get("engineering_evaluation")):
        if not isinstance(ev_container, dict):
            continue
        dbasis = ev_container.get("design_basis")
        prov = dbasis.get("provenance") if isinstance(dbasis, dict) else None
        if isinstance(prov, dict) and str(prov.get("soil_bearing_kpa") or "").strip().lower() == "missing":
            unverified_tags.add("SOIL_BEARING_CAPACITY")

    for comp in components:
        if not isinstance(comp, dict):
            continue
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        u_eng = univ.get("engineering") if isinstance(univ.get("engineering"), dict) else {}
        u_bim = univ.get("bim") if isinstance(univ.get("bim"), dict) else {}
        u_bim_props = u_bim.get("properties") if isinstance(u_bim.get("properties"), dict) else {}
        c_meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        if isinstance(u_eng, dict):
            for item in u_eng.get("missing_evidence") or []:
                tok = str(item or "").strip().upper()
                if tok:
                    unverified_tags.add(tok)
            if (
                str(u_eng.get("engineering_status") or "").strip().lower() == "assumed_geotech_default"
                or u_bim_props.get("AssumedGeotechDefault")
                or c_meta.get("assumed_geotech_default")
                or u_eng.get("assumed_geotech_default")
                or u_eng.get("ASSUMED_GEOTECH_DEFAULT")
            ):
                unverified_tags.add("SOIL_BEARING_CAPACITY")

    cframe = meta.get("coordinate_frame") if isinstance(meta.get("coordinate_frame"), dict) else {}
    vert = cframe.get("vertical") if isinstance(cframe.get("vertical"), dict) else {}
    if vert.get("kind") == "unknown" or str(origin.get("vertical_datum") or "").lower() == "unknown" or str(site_ctx.get("vertical_datum") or "").lower() == "unknown":
        unverified_tags.add("SURVEY_DATUM")

    not_checked_domains: list[str] = []
    if isinstance(rebar_audit, dict):
        for res in rebar_audit.get("results") or rebar_audit.get("host_results") or []:
            if not isinstance(res, dict):
                continue
            for dom in res.get("domains") or []:
                if isinstance(dom, dict) and str(dom.get("status") or "").upper() == "NOT_CHECKED":
                    not_checked_domains.append(str(dom.get("domain") or dom.get("rule_id") or "rebar_domain"))
        if not_checked_domains:
            unverified_tags.add("DEMAND_FORCES")

    claimed_release = str(
        meta.get("release_status")
        or document.get("release_status")
        or meta.get("signoff_status")
        or ""
    ).strip().upper()
    claimed_cde = str(meta.get("cde_state") or "").strip()
    claims_issue_ready = claimed_release in {"PASS", "SIGNED_OFF", "READY_FOR_ISSUE"} or claimed_cde == "Published"

    if unverified_tags:
        tag_list = sorted(unverified_tags)
        is_blocking = claims_issue_ready or require_verified_evidence
        finding = {
            "gate": "evidence_and_false_pass",
            "code": "FALSE_PASS_BLOCKED" if claims_issue_ready else "UNVERIFIED_EVIDENCE",
            "severity": "critical" if is_blocking else "advisory",
            "unverified_tags": tag_list,
            "message": (
                f"Blocked false {claimed_release or claimed_cde} release: unverified evidence ({', '.join(tag_list)})."
                if claims_issue_ready
                else f"Unverified site/engineering evidence prevents final PASS/SIGNED_OFF: {', '.join(tag_list)}."
            ),
        }
        if is_blocking:
            blocking.append(finding)
            return blocking, advisory, "BLOCKED"
        advisory.append(finding)
        return blocking, advisory, "REVIEW_REQUIRED"

    return blocking, advisory, "PASS"


def evaluate_pre_save_bim_qa(
    document: dict[str, Any],
    *,
    strict_catalog_identity: bool = True,
    check_connectivity: bool = True,
    check_clashes: bool = True,
    check_rebar: bool = True,
    check_4d: bool = True,
    require_verified_evidence: bool = False,
    require_math_to_bim_gates: bool = False,
    exempt_cad_mesh: bool = False,
    exempt_conceptual_platform: bool = False,
    exempt_legacy_component_ids: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate all 6 Pre-Save BIM QA gates on a document or object list without mutating it."""
    if isinstance(document, dict) and document.get("occurrence_patterns"):
        components = expand_occurrence_patterns(document)
    else:
        components = list(document.get("components") or document.get("objects") or [])
    if not components:
        return {
            "passed": False,
            "release_status": "BLOCKED",
            "release_eligible": False,
            "strict_catalog_identity": strict_catalog_identity,
            "floating_parts_count": 0,
            "critical_clash_count": 0,
            "duplicate_id_count": 0,
            "violations": [{"gate": "empty_model", "code": "EMPTY_COMPONENTS", "message": "Model contains zero components."}],
            "counts": {
                "identity_and_catalog": 0,
                "structural_connectivity": 0,
                "bim_clashes": 0,
                "rebar_validation": 0,
                "4d_sequencing": 0,
                "evidence_and_false_pass": 0,
                "math_to_bim_gates": 0,
            },
            "summary": "Pre-Save BIM QA Gate blocked empty model.",
        }

    identity_violations: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_id_count = 0
    known_ids: set[str] = set()
    for comp in components:
        if not isinstance(comp, dict):
            continue
        for cand_id in (
            comp.get("id"),
            (comp.get("identity") or {}).get("component_id") if isinstance(comp.get("identity"), dict) else None,
            (comp.get("metadata") or {}).get("element_uid") if isinstance(comp.get("metadata"), dict) else None,
        ):
            if isinstance(cand_id, str) and cand_id.strip():
                known_ids.add(cand_id.strip())

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        raw_id = comp.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            cid_norm = raw_id.strip()
            if cid_norm in seen_ids:
                duplicate_id_count += 1
                identity_violations.append({
                    "gate": "identity_and_catalog",
                    "component_id": cid_norm,
                    "code": "DUPLICATE_COMPONENT_ID",
                    "message": f"Duplicate component id '{cid_norm}' detected at components[{idx}].",
                })
            else:
                seen_ids.add(cid_norm)

    if strict_catalog_identity:
        for idx, comp in enumerate(components):
            if not isinstance(comp, dict):
                identity_violations.append({
                    "gate": "identity_and_catalog",
                    "component_id": f"components[{idx}]",
                    "code": "INVALID_COMPONENT",
                    "message": f"components[{idx}] must be an object.",
                })
                continue
            identity_violations.extend(
                _check_component_identity(
                    comp,
                    idx,
                    exempt_cad_mesh=exempt_cad_mesh,
                    exempt_conceptual_platform=exempt_conceptual_platform,
                    exempt_legacy_component_ids=exempt_legacy_component_ids or frozenset(),
                )
            )
            # Host / parent referential integrity checks for explicit component references
            univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
            u_conn = univ.get("connections") if isinstance(univ.get("connections"), dict) else {}
            cid_str = str(comp.get("id") or comp.get("name") or f"components[{idx}]")
            host_refs: list[tuple[str, Any]] = [
                ("universal.connections.host_component_id", u_conn.get("host_component_id")),
            ]
            for c_idx, c_spec in enumerate(u_conn.get("constraints") or []):
                if isinstance(c_spec, dict):
                    host_refs.append((f"universal.connections.constraints[{c_idx}].target_component_id", c_spec.get("target_component_id")))
            for ref_field, ref_val in host_refs:
                if isinstance(ref_val, str) and ref_val.strip():
                    rv = ref_val.strip()
                    if rv not in known_ids:
                        identity_violations.append({
                            "gate": "identity_and_catalog",
                            "component_id": cid_str,
                            "code": "MISSING_HOST_REFERENCE",
                            "message": f"{cid_str}: {ref_field} references missing component '{rv}'.",
                        })

    connectivity_violations = _check_structural_connectivity(components) if check_connectivity else []
    clash_violations, clash_report = _check_bim_clashes(components) if check_clashes else ([], {})
    rebar_violations, rebar_audit = _check_rebar(components) if check_rebar else ([], None)
    seq_4d_violations, seq_4d_summary = _check_4d_sequencing(components) if check_4d else ([], {"temporary_count": 0})
    ev_blocking, ev_advisory, ev_release_status = _check_evidence_and_false_pass(
        document,
        components,
        rebar_audit,
        require_verified_evidence=require_verified_evidence,
    )
    from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates

    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    strict_steel_gates = bool(require_math_to_bim_gates or doc_meta.get("steel_governance") is True)
    mtb_report = evaluate_math_to_bim_gates(document, require_completeness=strict_steel_gates)
    mtb_violations = list(mtb_report.get("violations") or [])

    all_violations = [
        *identity_violations,
        *connectivity_violations,
        *clash_violations,
        *rebar_violations,
        *seq_4d_violations,
        *ev_blocking,
        *mtb_violations,
    ]
    counts = {
        "identity_and_catalog": len(identity_violations),
        "structural_connectivity": len(connectivity_violations),
        "bim_clashes": len(clash_violations),
        "rebar_validation": len(rebar_violations),
        "4d_sequencing": len(seq_4d_violations),
        "evidence_and_false_pass": len(ev_blocking),
        "math_to_bim_gates": len(mtb_violations),
    }
    passed = len(all_violations) == 0
    if not passed:
        release_status = "BLOCKED"
    elif ev_release_status != "PASS":
        release_status = ev_release_status
    else:
        release_status = "PASS"

    rebar_release_status = (rebar_audit or {}).get("release_status") if isinstance(rebar_audit, dict) else None
    if passed:
        rebar_clause = f", rebar_release={rebar_release_status}" if rebar_release_status else ""
        summary = (
            f"Pre-Save BIM QA Gate passed ({len(components)} components verified, "
            f"project_release={release_status}{rebar_clause})."
        )
    else:
        non_zero = [f"{k}={v}" for k, v in counts.items() if v > 0]
        first_msg = all_violations[0].get("message") or ""
        summary = f"Pre-Save BIM QA Gate blocked save ({', '.join(non_zero)}): {first_msg}"

    floating_parts_count = len(connectivity_violations)
    critical_clash_count = sum(
        1 for v in clash_violations if str(v.get("severity") or "").lower() == "critical"
    )
    release_eligible = bool(passed and release_status == "PASS")

    return {
        "passed": passed,
        "release_status": release_status,
        "release_eligible": release_eligible,
        "strict_catalog_identity": strict_catalog_identity,
        "component_count": len(components),
        "floating_parts_count": floating_parts_count,
        "critical_clash_count": critical_clash_count,
        "duplicate_id_count": duplicate_id_count,
        "counts": counts,
        "violations": all_violations[:50],
        "advisory_findings": ev_advisory,
        "total_violations": len(all_violations),
        "clash_readiness_score": clash_report.get("readiness_score") if isinstance(clash_report, dict) else None,
        "rebar_release_status": rebar_release_status,
        "sequencing_4d_summary": seq_4d_summary,
        "math_to_bim_report": mtb_report,
        "summary": summary,
    }


def enforce_pre_save_bim_qa(
    document: dict[str, Any],
    *,
    strict_catalog_identity: bool = True,
    check_connectivity: bool = True,
    check_clashes: bool = True,
    check_rebar: bool = True,
    check_4d: bool = True,
    require_verified_evidence: bool = False,
    require_math_to_bim_gates: bool = False,
    exempt_cad_mesh: bool = False,
    exempt_conceptual_platform: bool = False,
    exempt_legacy_component_ids: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Run `evaluate_pre_save_bim_qa` and raise `BimQaGateError` if any blocking defect is found."""
    report = evaluate_pre_save_bim_qa(
        document,
        strict_catalog_identity=strict_catalog_identity,
        check_connectivity=check_connectivity,
        check_clashes=check_clashes,
        check_rebar=check_rebar,
        check_4d=check_4d,
        require_verified_evidence=require_verified_evidence,
        require_math_to_bim_gates=require_math_to_bim_gates,
        exempt_cad_mesh=exempt_cad_mesh,
        exempt_conceptual_platform=exempt_conceptual_platform,
        exempt_legacy_component_ids=exempt_legacy_component_ids,
    )
    if not report["passed"]:
        raise BimQaGateError(report)
    return report


def run_bim_qa_gate(
    doc: dict[str, Any],
    *,
    check_4d: bool = True,
    require_verified_evidence: bool = False,
    require_math_to_bim_gates: bool = False,
) -> dict[str, Any]:
    """Run all 6 BIM QA gates and return structured status for autonomous agents and API callers."""
    report = evaluate_pre_save_bim_qa(
        doc,
        check_4d=check_4d,
        require_verified_evidence=require_verified_evidence,
        require_math_to_bim_gates=require_math_to_bim_gates,
    )
    counts = report.get("counts") or {}
    violations = [
        v if "severity" in v else {**v, "severity": "critical"}
        for v in (report.get("violations") or [])
    ]
    advisory = [
        a if "severity" in a else {**a, "severity": "advisory"}
        for a in (report.get("advisory_findings") or [])
    ]
    doc_meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    include_mtb_gate = bool(
        require_math_to_bim_gates
        or doc_meta.get("steel_governance") is True
        or int(counts.get("math_to_bim_gates", 0)) > 0
    )
    gate_names = [
        "identity_and_catalog",
        "structural_connectivity",
        "bim_clashes",
        "rebar_validation",
        "4d_sequencing",
        "evidence_and_false_pass",
    ]
    if include_mtb_gate:
        gate_names.append("math_to_bim_gates")
    gates: dict[str, dict[str, Any]] = {}
    for gname in gate_names:
        g_viols = [v for v in violations if v.get("gate") == gname]
        g_adv = [a for a in advisory if a.get("gate") == gname]
        if g_viols:
            g_status = "FAIL"
        elif g_adv:
            g_status = "REVIEW_REQUIRED"
        else:
            g_status = "PASS"
        gates[gname] = {
            "status": g_status,
            "violation_count": int(counts.get(gname, len(g_viols))),
            "findings": g_viols + g_adv,
        }

    findings = violations + advisory
    blocked_reasons = [str(v.get("message") or v.get("code") or "") for v in violations]
    return {
        "passed": bool(report["passed"]),
        "release_status": report["release_status"],
        "gates": gates,
        "findings": findings,
        "blocked_reasons": blocked_reasons,
        "counts": counts,
        "component_count": report.get("component_count", 0),
        "summary": report.get("summary", ""),
    }
