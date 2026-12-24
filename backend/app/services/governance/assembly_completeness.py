"""Deterministic Assembly Completeness Evaluation for LOD 400 & Fabrication Readiness.

Frozen interface shared across governance readiness (`readiness.py`) and
LOD/4D sequencing (`lod_sequencing_reality.py`).
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AssemblyCompletenessReport(BaseModel):
    """Strict assembly completeness result (frozen interface)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    passed: bool
    checked_assemblies: int = 0
    missing_roles: list[dict[str, Any]] = Field(default_factory=list)
    count_mismatches: list[dict[str, Any]] = Field(default_factory=list)
    missing_fasteners_or_ports: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


def _component_meta(comp: dict[str, Any]) -> dict[str, Any]:
    m = comp.get("metadata")
    return m if isinstance(m, dict) else {}


def _component_universal(comp: dict[str, Any]) -> dict[str, Any]:
    u = comp.get("universal")
    return u if isinstance(u, dict) else {}


def _infer_role(comp: dict[str, Any]) -> str:
    u = _component_universal(comp)
    con = u.get("construction") if isinstance(u.get("construction"), dict) else {}
    m = _component_meta(comp)
    explicit = con.get("assembly_role") or m.get("assembly_role") or comp.get("assembly_role")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip().lower()
    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    cid = str(comp.get("catalog_id") or (comp.get("identity") or {}).get("catalog_id") or "").strip().lower()
    hay = f"{cat} {cid}"
    if any(k in hay for k in ("anchor", "anchor_bolt")):
        return "anchor"
    if any(k in hay for k in ("bolt", "fastener", "hsfg", "screw")):
        return "bolt"
    if "stud" in hay or "shear_stud" in hay:
        return "shear_stud"
    if "weld" in hay:
        return "weld"
    if any(k in hay for k in ("baseplate", "base_plate")):
        return "base_plate"
    if any(k in hay for k in ("end_plate", "endplate", "gusset", "splice", "stiffener", "plate")):
        return "plate"
    if any(k in hay for k in ("rebar", "stirrup", "tendon", "pt_duct")):
        return "rebar"
    if any(k in hay for k in ("duct", "pipe", "cable", "conduit", "chiller", "ahu", "panel", "sprinkler", "mep")):
        return "mepf"
    if any(k in hay for k in ("footing", "pile", "raft", "foundation", "pedestal")):
        return "foundation"
    if any(k in hay for k in ("freeform_shell", "curved_shell", "dome_shell", "hypar_shell", "thin_shell")):
        return "freeform_shell"
    if any(k in hay for k in ("diagrid", "arch_rib", "cantilever", "cable_stay", "helical_ramp")):
        return "primary_frame"
    if any(k in hay for k in ("col", "pier")):
        return "column"
    if any(k in hay for k in ("beam", "rafter", "girder", "truss")):
        return "beam"
    return cat or "component"


def _component_has_fastener_evidence(comp: dict[str, Any]) -> bool:
    role = _infer_role(comp)
    if role in ("bolt", "anchor", "shear_stud", "weld"):
        return True
    m = _component_meta(comp)
    u = _component_universal(comp)
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
    if any(
        m.get(k)
        for k in (
            "hsfg_bolt_group",
            "anchor_bolt_group",
            "composite_shear_studs",
            "connection_clearance",
            "welds",
        )
    ):
        return True
    bolt_cnt = m.get("bolt_count") if m.get("bolt_count") is not None else u_geom.get("bolt_count")
    if isinstance(bolt_cnt, (int, float)) and not isinstance(bolt_cnt, bool) and float(bolt_cnt) > 0:
        return True
    stud_cnt = m.get("stud_count")
    if isinstance(stud_cnt, (int, float)) and not isinstance(stud_cnt, bool) and float(stud_cnt) > 0:
        return True
    return False


def _component_has_port_evidence(comp: dict[str, Any]) -> bool:
    u = _component_universal(comp)
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
    u_conn = u.get("connections") if isinstance(u.get("connections"), dict) else {}
    m = _component_meta(comp)
    ports = u_geom.get("ports") or m.get("ports") or comp.get("ports")
    if isinstance(ports, list) and len(ports) > 0:
        return True
    att = u_conn.get("attachment_points")
    if isinstance(att, list) and len(att) > 0:
        return True
    return False


def _has_nonfinite_coords(comp: dict[str, Any]) -> bool:
    tf = comp.get("transform")
    if isinstance(tf, dict) and isinstance(tf.get("position"), (list, tuple)):
        for v in tf["position"]:
            try:
                if not math.isfinite(float(v)):
                    return True
            except (TypeError, ValueError):
                return True
    u = _component_universal(comp)
    pl = u.get("placement")
    if isinstance(pl, dict) and isinstance(pl.get("position_m"), (list, tuple)):
        for v in pl["position_m"]:
            try:
                if not math.isfinite(float(v)):
                    return True
            except (TypeError, ValueError):
                return True
    return False


def _is_detailing_component(comp: dict[str, Any]) -> bool:
    role = _infer_role(comp)
    if role in ("bolt", "anchor", "shear_stud", "weld", "base_plate", "plate", "rebar"):
        return True
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    cid = str(comp.get("catalog_id") or (comp.get("identity") or {}).get("catalog_id") or "").lower()
    m = _component_meta(comp)
    return (
        cid.startswith(("hw.", "det.", "str_conn_"))
        or any(k in cat for k in ("base_plate", "connection", "bolt", "anchor", "rebar", "stirrup", "mep", "pipe", "duct", "barrier", "drain"))
        or any(m.get(k) for k in ("baseplate", "anchor_bolt", "rebar_cage", "reinforcement_model", "hsfg_bolt_group"))
    )


def _is_primary_structural(comp: dict[str, Any]) -> bool:
    role = _infer_role(comp)
    if role in ("column", "beam", "foundation", "freeform_shell", "primary_frame"):
        return True
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    return any(k in cat for k in ("col", "beam", "slab", "footing", "foundation", "pier", "girder", "deck", "wall", "shell"))


def _check_assembly_group(
    asm_id: str,
    members: list[dict[str, Any]],
    asm_spec: dict[str, Any],
    *,
    missing_roles: list[dict[str, Any]],
    count_mismatches: list[dict[str, Any]],
    missing_fasteners_or_ports: list[str],
    reasons: list[str],
) -> None:
    role_counts: dict[str, int] = {}
    has_fasteners = False
    requires_fasteners = bool(asm_spec.get("require_fasteners") or asm_spec.get("requires_fasteners"))
    has_ports = False
    requires_ports = bool(asm_spec.get("require_ports") or asm_spec.get("requires_ports"))

    for comp in members:
        if _has_nonfinite_coords(comp):
            cid = str(comp.get("id") or comp.get("name") or asm_id)
            reasons.append(f"Assembly '{asm_id}' component '{cid}' has invalid non-finite coordinates.")
        role = _infer_role(comp)
        u = _component_universal(comp)
        qty = u.get("quantities") if isinstance(u.get("quantities"), dict) else {}
        count_val = qty.get("count")
        inc = int(count_val) if isinstance(count_val, (int, float)) and not isinstance(count_val, bool) and int(count_val) >= 1 else 1
        role_counts[role] = role_counts.get(role, 0) + inc

        m = _component_meta(comp)
        if _component_has_fastener_evidence(comp):
            has_fasteners = True
        if m.get("requires_fasteners") is True or role in ("base_plate", "end_plate"):
            # Baseplate / end-plate assemblies require bolts, anchors, or welds
            if role == "base_plate" and (m.get("column_baseplate") or m.get("requires_fasteners")):
                requires_fasteners = True
        if m.get("requires_ports") is True or m.get("expected_ports"):
            requires_ports = True
        if _component_has_port_evidence(comp):
            has_ports = True

        # Inline per-component expected counts
        exp_bolts = m.get("expected_bolt_count")
        if isinstance(exp_bolts, (int, float)) and not isinstance(exp_bolts, bool):
            actual_bolts = int(m.get("bolt_count") or role_counts.get("bolt", 0) or 0)
            if actual_bolts != int(exp_bolts):
                count_mismatches.append(
                    {
                        "assembly_id": asm_id,
                        "role": "bolt",
                        "expected": int(exp_bolts),
                        "actual": actual_bolts,
                    }
                )

    req_roles = list(asm_spec.get("required_roles") or [])
    roles_field = asm_spec.get("roles")
    if isinstance(roles_field, list):
        req_roles.extend(roles_field)
    for req_role in req_roles:
        rk = str(req_role).strip().lower()
        if rk and role_counts.get(rk, 0) <= 0:
            missing_roles.append(
                {
                    "assembly_id": asm_id,
                    "role": rk,
                    "reason": f"Assembly '{asm_id}' is missing required role '{rk}'.",
                }
            )

    exp_counts: dict[str, Any] = {}
    if isinstance(asm_spec.get("expected_counts"), dict):
        exp_counts.update(asm_spec["expected_counts"])
    if isinstance(roles_field, dict):
        exp_counts.update(roles_field)
    for role_name, expected_n in exp_counts.items():
        rk = str(role_name).strip().lower()
        actual_n = role_counts.get(rk, 0)
        if actual_n <= 0 and int(expected_n) > 0:
            missing_roles.append(
                {
                    "assembly_id": asm_id,
                    "role": rk,
                    "reason": f"Assembly '{asm_id}' is missing required role '{rk}' (expected {int(expected_n)}).",
                }
            )
        if int(actual_n) != int(expected_n):
            count_mismatches.append(
                {
                    "assembly_id": asm_id,
                    "role": rk,
                    "expected": int(expected_n),
                    "actual": int(actual_n),
                }
            )

    if requires_fasteners and not has_fasteners:
        missing_fasteners_or_ports.append(
            f"Assembly '{asm_id}' requires fasteners/anchors/welds, none found."
        )
    if requires_ports and not has_ports:
        missing_fasteners_or_ports.append(
            f"Assembly '{asm_id}' requires MEPF connection ports, none found."
        )


def evaluate_assembly_completeness(
    components: list[dict[str, Any]],
    expected_spec: dict[str, Any] | None = None,
) -> AssemblyCompletenessReport:
    """Verify assembly roles, member counts, fasteners/anchors, and MEPF ports."""
    comps = [c for c in (components or []) if isinstance(c, dict)]
    if not comps:
        return AssemblyCompletenessReport(
            passed=False,
            checked_assemblies=0,
            missing_roles=[],
            count_mismatches=[],
            missing_fasteners_or_ports=[],
            reasons=["No components present for assembly completeness check."],
        )

    missing_roles: list[dict[str, Any]] = []
    count_mismatches: list[dict[str, Any]] = []
    missing_fasteners_or_ports: list[str] = []
    reasons: list[str] = []

    spec = expected_spec if isinstance(expected_spec, dict) else {}
    _RESERVED_SPEC_KEYS = {
        "assemblies",
        "required_roles",
        "expected_counts",
        "roles",
        "require_fasteners",
        "requires_fasteners",
        "require_ports",
        "requires_ports",
    }
    if isinstance(spec.get("assemblies"), dict):
        assemblies_spec = dict(spec["assemblies"])
    else:
        assemblies_spec = {
            str(k): v for k, v in spec.items() if k not in _RESERVED_SPEC_KEYS and isinstance(v, dict)
        }

    grouped: dict[str, list[dict[str, Any]]] = {}
    inline_specs: dict[str, dict[str, Any]] = {}

    for comp in comps:
        u = _component_universal(comp)
        con = u.get("construction") if isinstance(u.get("construction"), dict) else {}
        m = _component_meta(comp)
        asm_id = (
            con.get("assembly_id")
            or m.get("assembly_id")
            or comp.get("assembly_id")
            or m.get("piece_mark")
        )
        if isinstance(asm_id, str) and asm_id.strip():
            key = asm_id.strip()
            grouped.setdefault(key, []).append(comp)
            if isinstance(m.get("assembly_spec"), dict):
                merged = dict(inline_specs.get(key) or {})
                merged.update(m["assembly_spec"])
                inline_specs[key] = merged

    checked_assemblies = 0

    # 1. Check all explicit assemblies from expected_spec["assemblies"]
    for exp_asm_id, exp_asm_spec in assemblies_spec.items():
        checked_assemblies += 1
        members = grouped.get(exp_asm_id, [])
        if not members:
            missing_roles.append(
                {
                    "assembly_id": exp_asm_id,
                    "role": "*",
                    "reason": f"Expected assembly '{exp_asm_id}' has zero components.",
                }
            )
            continue
        merged_spec = {**inline_specs.get(exp_asm_id, {}), **(exp_asm_spec if isinstance(exp_asm_spec, dict) else {})}
        _check_assembly_group(
            exp_asm_id,
            members,
            merged_spec,
            missing_roles=missing_roles,
            count_mismatches=count_mismatches,
            missing_fasteners_or_ports=missing_fasteners_or_ports,
            reasons=reasons,
        )

    # 2. Check all remaining grouped assemblies present in components
    global_spec = {
        k: spec[k]
        for k in ("required_roles", "expected_counts", "require_fasteners", "require_ports")
        if k in spec
    }
    for asm_id, members in grouped.items():
        if asm_id in assemblies_spec:
            continue
        checked_assemblies += 1
        merged_spec = {**global_spec, **inline_specs.get(asm_id, {})}
        _check_assembly_group(
            asm_id,
            members,
            merged_spec,
            missing_roles=missing_roles,
            count_mismatches=count_mismatches,
            missing_fasteners_or_ports=missing_fasteners_or_ports,
            reasons=reasons,
        )

    # 3. If no explicit assemblies were grouped, evaluate implicit model completeness
    if checked_assemblies == 0:
        checked_assemblies = 1
        if global_spec:
            _check_assembly_group(
                "__model__",
                comps,
                global_spec,
                missing_roles=missing_roles,
                count_mismatches=count_mismatches,
                missing_fasteners_or_ports=missing_fasteners_or_ports,
                reasons=reasons,
            )
        else:
            has_primary = any(_is_primary_structural(c) for c in comps)
            has_detail = any(_is_detailing_component(c) or _component_has_fastener_evidence(c) for c in comps)
            if has_primary and not has_detail:
                reasons.append(
                    "Primary structural components lack assembly specifications, fasteners, connections, or detailing."
                )
            for comp in comps:
                m = _component_meta(comp)
                cid = str(comp.get("id") or comp.get("name") or "component")
                if _has_nonfinite_coords(comp):
                    reasons.append(f"Component '{cid}' has invalid non-finite coordinates.")
                if (m.get("requires_fasteners") is True) and not _component_has_fastener_evidence(comp):
                    missing_fasteners_or_ports.append(
                        f"Component '{cid}' requires fasteners/anchors, none found."
                    )
                if (m.get("requires_ports") is True or m.get("expected_ports")) and not _component_has_port_evidence(comp):
                    missing_fasteners_or_ports.append(
                        f"Component '{cid}' requires MEPF connection ports, none found."
                    )

    if missing_roles:
        reasons.append(f"{len(missing_roles)} assembly role(s) missing.")
    if count_mismatches:
        reasons.append(f"{len(count_mismatches)} assembly member/fastener count mismatch(es).")
    if missing_fasteners_or_ports:
        reasons.extend(missing_fasteners_or_ports)

    passed = (
        len(missing_roles) == 0
        and len(count_mismatches) == 0
        and len(missing_fasteners_or_ports) == 0
        and len(reasons) == 0
    )
    return AssemblyCompletenessReport(
        passed=passed,
        checked_assemblies=checked_assemblies,
        missing_roles=missing_roles,
        count_mismatches=count_mismatches,
        missing_fasteners_or_ports=missing_fasteners_or_ports,
        reasons=list(dict.fromkeys(reasons)),
    )
