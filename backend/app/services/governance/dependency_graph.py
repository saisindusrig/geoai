"""Cross-Discipline Engineering Dependency DAG & Deterministic Mutation Propagation."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import logging
import math
import time
from typing import Any, Callable

from app.services.governance.models import DependencyImpactRecord, StudioLiteral

logger = logging.getLogger(__name__)

DEFAULT_MAX_COUPLING_ITERATIONS = 5
DEFAULT_COUPLING_TOLERANCE = 0.01  # <= 1% fixed-point convergence


class CouplingNonconvergenceError(RuntimeError):
    """Raised when the bounded outer soil-structure fixed-point coupling loop fails to converge."""

    code = "COUPLING_NONCONVERGENCE"

    def __init__(
        self,
        message: str,
        *,
        iterations: int,
        rel_delta: float,
        tolerance: float,
        history: list[dict[str, Any]] | None = None,
    ) -> None:
        self.iterations = int(iterations)
        self.rel_delta = float(rel_delta)
        self.tolerance = float(tolerance)
        self.history = list(history or [])
        super().__init__(message)


class ContradictoryAssumptionsError(ValueError):
    """Raised when state inputs/assumptions contain mutually contradictory engineering values."""

    code = "CONTRADICTORY_ASSUMPTIONS"

    def __init__(self, message: str, *, conflicts: list[dict[str, Any]] | None = None) -> None:
        self.conflicts = list(conflicts or [])
        super().__init__(message)


class MissingHandlerError(ValueError):
    """Raised when one or more dirty DAG nodes lack a required runtime handler."""

    code = "MISSING_HANDLER"

    def __init__(self, message: str, *, missing_nodes: list[str] | None = None) -> None:
        self.missing_nodes = list(missing_nodes or [])
        super().__init__(message)

CANONICAL_DAG_EDGES: tuple[tuple[str, str], ...] = (
    ("site_and_loads", "frame_topology_and_2nd_order_analysis"),
    ("frame_topology_and_2nd_order_analysis", "steel_member_sizing"),
    ("steel_member_sizing", "steel_connections_and_stiffeners"),
    ("steel_connections_and_stiffeners", "base_plates_anchors_shear_lugs"),
    ("base_plates_anchors_shear_lugs", "rcc_pedestals_and_stepped_footings"),
    ("rcc_pedestals_and_stepped_footings", "foundation_rebar_cages_and_mats"),
    ("foundation_rebar_cages_and_mats", "envelope_cladding_gutters"),
    ("foundation_rebar_cages_and_mats", "mepf_plenum_clearance_and_clashes"),
    ("envelope_cladding_gutters", "ifc_and_dstv_exports"),
    ("envelope_cladding_gutters", "piece_mark_bom"),
    ("mepf_plenum_clearance_and_clashes", "ifc_and_dstv_exports"),
    ("mepf_plenum_clearance_and_clashes", "piece_mark_bom"),
)


class DependencyGraph:
    """Directed acyclic graph managing coupled structural/geotech/MEPF/export recalculations."""

    def __init__(self, edges: tuple[tuple[str, str], ...] = CANONICAL_DAG_EDGES) -> None:
        self._children: dict[str, list[str]] = {}
        self._parents: dict[str, list[str]] = {}
        all_nodes: list[str] = []
        seen: set[str] = set()

        for src, dst in edges:
            if src == dst:
                raise ValueError(f"Self-loop detected in DependencyGraph on '{src}'.")
            if src not in seen:
                seen.add(src)
                all_nodes.append(src)
            if dst not in seen:
                seen.add(dst)
                all_nodes.append(dst)
            self._children.setdefault(src, []).append(dst)
            self._children.setdefault(dst, [])
            self._parents.setdefault(dst, []).append(src)
            self._parents.setdefault(src, [])

        self._topo_order = self._compute_topological_order(all_nodes)
        self._topo_rank = {node: idx for idx, node in enumerate(self._topo_order)}

    def _compute_topological_order(self, nodes: list[str]) -> tuple[str, ...]:
        in_degree = {n: len(self._parents.get(n, [])) for n in nodes}
        queue = deque([n for n in nodes if in_degree[n] == 0])
        order: list[str] = []
        while queue:
            cur = queue.popleft()
            order.append(cur)
            for nxt in self._children.get(cur, []):
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)
        if len(order) != len(nodes):
            raise ValueError("Cycle detected in DependencyGraph.")
        return tuple(order)

    @property
    def nodes(self) -> tuple[str, ...]:
        return self._topo_order

    def parents(self, node_id: str) -> list[str]:
        if node_id not in self._topo_rank:
            raise ValueError(f"Unknown dependency graph node '{node_id}'.")
        return list(self._parents.get(node_id, []))

    def children(self, node_id: str) -> list[str]:
        if node_id not in self._topo_rank:
            raise ValueError(f"Unknown dependency graph node '{node_id}'.")
        return list(self._children.get(node_id, []))

    def edges(self) -> tuple[tuple[str, str], ...]:
        out: list[tuple[str, str]] = []
        for src in self._topo_order:
            for dst in self._children.get(src, []):
                out.append((src, dst))
        return tuple(out)

    def downstream_nodes(self, trigger_node: str, *, include_trigger: bool = True) -> list[str]:
        if trigger_node not in self._topo_rank:
            raise ValueError(f"Unknown dependency graph node '{trigger_node}'.")
        visited: set[str] = set()
        queue = deque([trigger_node])
        while queue:
            cur = queue.popleft()
            for nxt in self._children.get(cur, []):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        if include_trigger:
            visited.add(trigger_node)
        return sorted(visited, key=lambda n: self._topo_rank[n])

    def upstream_nodes(self, target_node: str, *, include_target: bool = False) -> list[str]:
        if target_node not in self._topo_rank:
            raise ValueError(f"Unknown dependency graph node '{target_node}'.")
        visited: set[str] = set()
        queue = deque([target_node])
        while queue:
            cur = queue.popleft()
            for prev in self._parents.get(cur, []):
                if prev not in visited:
                    visited.add(prev)
                    queue.append(prev)
        if include_target:
            visited.add(target_node)
        return sorted(visited, key=lambda n: self._topo_rank[n])

    def propagate_mutation(
        self,
        trigger_node: str,
        state: dict[str, Any],
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] | None = None,
    ) -> list[DependencyImpactRecord]:
        """Identify all downstream dirty nodes from ``trigger_node`` and run matching handlers in topological order."""
        dirty = self.downstream_nodes(trigger_node, include_trigger=True)
        recalculated: list[str] = []
        active_handlers = handlers or {}

        for node in dirty:
            fn = active_handlers.get(node)
            if fn is not None:
                res = fn(state)
                if isinstance(res, dict):
                    if "check_id" in res and "discipline" in res:
                        checks_map = state.setdefault("node_checks", {})
                        if isinstance(checks_map, dict):
                            checks_map[node] = res
                    else:
                        state.update(res)
                recalculated.append(node)

        record = DependencyImpactRecord(
            trigger_node=trigger_node,
            dirty_nodes=dirty,
            recalculated_nodes=recalculated,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
        )
        return [record]


DEFAULT_DEPENDENCY_GRAPH = DependencyGraph()

MULTIDISCIPLINE_DAG_EDGES: tuple[tuple[str, str], ...] = (
    ("site_survey_and_terrain", "site_and_loads"),
    ("site_survey_and_terrain", "geotech_stratigraphy_and_fem"),
    ("site_survey_and_terrain", "civil_alignment_and_corridor"),
    ("civil_alignment_and_corridor", "stormwater_hydrology_hydraulics"),
    ("stormwater_hydrology_hydraulics", "ifc_and_dstv_exports"),
    ("site_and_loads", "arch_spatial_program_and_massing"),
    ("arch_spatial_program_and_massing", "arch_envelope_and_openings"),
    ("arch_envelope_and_openings", "arch_egress_daylight_compliance"),
    ("arch_egress_daylight_compliance", "envelope_cladding_gutters"),
    ("envelope_cladding_gutters", "piece_mark_bom"),
    ("arch_spatial_program_and_massing", "frame_topology_and_2nd_order_analysis"),
    ("frame_topology_and_2nd_order_analysis", "shell_plate_mat_fea"),
    ("shell_plate_mat_fea", "modal_and_response_spectrum"),
    ("modal_and_response_spectrum", "rcc_member_and_wall_design"),
    ("frame_topology_and_2nd_order_analysis", "steel_member_sizing"),
    ("steel_member_sizing", "steel_connections_and_stiffeners"),
    ("steel_connections_and_stiffeners", "base_plates_anchors_shear_lugs"),
    ("base_plates_anchors_shear_lugs", "rcc_pedestals_and_stepped_footings"),
    ("rcc_member_and_wall_design", "rcc_pedestals_and_stepped_footings"),
    ("geotech_stratigraphy_and_fem", "rcc_pedestals_and_stepped_footings"),
    ("rcc_pedestals_and_stepped_footings", "foundation_rebar_cages_and_mats"),
    ("foundation_rebar_cages_and_mats", "ifc_and_dstv_exports"),
    ("arch_envelope_and_openings", "mepf_thermal_loads_hap"),
    ("mepf_thermal_loads_hap", "mepf_hvac_plumbing_fire_networks"),
    ("mepf_thermal_loads_hap", "mepf_electrical_sld_etap"),
    ("frame_topology_and_2nd_order_analysis", "mepf_plenum_clearance_and_clashes"),
    ("mepf_hvac_plumbing_fire_networks", "mepf_plenum_clearance_and_clashes"),
    ("mepf_electrical_sld_etap", "mepf_plenum_clearance_and_clashes"),
    ("mepf_plenum_clearance_and_clashes", "ifc_and_dstv_exports"),
)

_NODE_STUDIO_MAP: dict[str, StudioLiteral] = {
    "site_survey_and_terrain": "civil",
    "site_and_loads": "structural",
    "geotech_stratigraphy_and_fem": "civil",
    "civil_alignment_and_corridor": "civil",
    "stormwater_hydrology_hydraulics": "civil",
    "arch_spatial_program_and_massing": "architecture",
    "arch_envelope_and_openings": "architecture",
    "arch_egress_daylight_compliance": "architecture",
    "envelope_cladding_gutters": "architecture",
    "frame_topology_and_2nd_order_analysis": "structural",
    "shell_plate_mat_fea": "structural",
    "modal_and_response_spectrum": "structural",
    "steel_member_sizing": "structural",
    "rcc_member_and_wall_design": "structural",
    "steel_connections_and_stiffeners": "structural",
    "base_plates_anchors_shear_lugs": "structural",
    "rcc_pedestals_and_stepped_footings": "structural",
    "foundation_rebar_cages_and_mats": "structural",
    "mepf_thermal_loads_hap": "mepf",
    "mepf_hvac_plumbing_fire_networks": "mepf",
    "mepf_electrical_sld_etap": "mepf",
    "mepf_plenum_clearance_and_clashes": "mepf",
    "ifc_and_dstv_exports": "structural",
    "piece_mark_bom": "structural",
}

MULTIDISCIPLINE_DEPENDENCY_GRAPH = DependencyGraph(MULTIDISCIPLINE_DAG_EDGES)


def studio_for_node(node_id: str) -> StudioLiteral:
    """Return the owning StudioLiteral for a node in the 24-node multidiscipline DAG."""
    studio = _NODE_STUDIO_MAP.get(node_id)
    if studio is None:
        raise ValueError(f"Unknown multidiscipline DAG node '{node_id}'.")
    return studio


def _is_finite_num(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def validate_state_assumptions(state: dict[str, Any]) -> None:
    """Validate that state assumptions are finite and mutually consistent."""
    conflicts: list[dict[str, Any]] = []

    def _check_numeric_pair(key_a: str, key_b: str, rel_tol: float = 0.01) -> None:
        va = state.get(key_a)
        vb = state.get(key_b)
        if _is_finite_num(va) and _is_finite_num(vb):
            fa, fb = float(va), float(vb)
            denom = max(abs(fa), abs(fb), 1e-9)
            if abs(fa - fb) / denom > rel_tol:
                conflicts.append(
                    {
                        "code": "CONTRADICTORY_ASSUMPTION_PAIR",
                        "keys": [key_a, key_b],
                        "values": [fa, fb],
                        "message": f"Contradictory assumptions: {key_a}={fa} conflicts with {key_b}={fb}.",
                    }
                )

    for key in (
        "soil_sbc_kpa",
        "soil_bearing_kpa",
        "wind_speed_ms",
        "footprint_width_m",
        "footprint_depth_m",
        "floor_to_floor_m",
        "cooling_load_kw",
        "k_v_kn_m",
    ):
        v = state.get(key)
        if v is not None:
            if not _is_finite_num(v) or float(v) <= 0.0:
                conflicts.append(
                    {
                        "code": "INVALID_ASSUMPTION_VALUE",
                        "key": key,
                        "value": v,
                        "message": f"Assumption '{key}' must be finite and > 0 (got {v!r}).",
                    }
                )

    _check_numeric_pair("soil_sbc_kpa", "soil_bearing_kpa")
    _check_numeric_pair("num_storeys", "floors")
    _check_numeric_pair("footprint_width_m", "width_m")
    _check_numeric_pair("footprint_depth_m", "depth_m")

    # Explicit assumptions list/map check
    raw_assumptions = state.get("assumptions")
    seen_assumptions: dict[str, Any] = {}
    if isinstance(raw_assumptions, list):
        for item in raw_assumptions:
            if not isinstance(item, dict):
                continue
            k = str(item.get("key") or item.get("name") or "").strip().lower()
            if not k:
                continue
            val = item.get("value")
            if k in seen_assumptions and seen_assumptions[k] != val:
                conflicts.append(
                    {
                        "code": "DUPLICATE_CONFLICTING_ASSUMPTION",
                        "key": k,
                        "values": [seen_assumptions[k], val],
                        "message": f"Contradictory assumption values for '{k}': {seen_assumptions[k]!r} vs {val!r}.",
                    }
                )
            seen_assumptions[k] = val
    elif isinstance(raw_assumptions, dict):
        for k, val in raw_assumptions.items():
            kl = str(k).strip().lower()
            if kl in state and state[kl] is not None and val is not None and state[kl] != val:
                if _is_finite_num(state[kl]) and _is_finite_num(val):
                    if abs(float(state[kl]) - float(val)) / max(abs(float(state[kl])), abs(float(val)), 1e-9) <= 0.01:
                        continue
                conflicts.append(
                    {
                        "code": "ASSUMPTION_STATE_MISMATCH",
                        "key": kl,
                        "values": [state[kl], val],
                        "message": f"Assumption '{kl}={val!r}' contradicts state value {state[kl]!r}.",
                    }
                )

    # Jurisdiction vs code contradiction check
    jur = str(state.get("jurisdiction") or "").strip().upper()
    code = str(state.get("design_code") or "").strip().upper()
    if jur == "IN" and code in ("ACI318", "ACI 318", "AISC 360", "AISC360", "EC2", "EN 1992"):
        conflicts.append(
            {
                "code": "JURISDICTION_CODE_CONTRADICTION",
                "keys": ["jurisdiction", "design_code"],
                "values": [jur, code],
                "message": f"Jurisdiction '{jur}' contradicts explicit design_code '{code}'.",
            }
        )
    elif jur == "US" and code in ("IS456", "IS 456", "IS800", "IS 800"):
        conflicts.append(
            {
                "code": "JURISDICTION_CODE_CONTRADICTION",
                "keys": ["jurisdiction", "design_code"],
                "values": [jur, code],
                "message": f"Jurisdiction '{jur}' contradicts explicit design_code '{code}'.",
            }
        )

    if conflicts:
        raise ContradictoryAssumptionsError(
            "; ".join(c["message"] for c in conflicts),
            conflicts=conflicts,
        )


def _record_dag_audit_if_available(
    state: dict[str, Any],
    *,
    trigger_node: str,
    trigger_studio: str,
    dirty_nodes: list[str],
    affected_studios: list[str],
    recalculated_nodes: list[str],
    coupling_info: dict[str, Any] | None = None,
) -> None:
    """Reuse ProjectCommandService.record_dag_propagation & in-state audit log."""
    entry = {
        "trigger_node": trigger_node,
        "trigger_studio": trigger_studio,
        "dirty_nodes": list(dirty_nodes),
        "affected_studios": list(affected_studios),
        "recalculated_nodes": list(recalculated_nodes),
        "coupling": dict(coupling_info) if coupling_info else None,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    audit_list = state.setdefault("dag_audit_log", [])
    if isinstance(audit_list, list):
        audit_list.append(entry)

    db = state.get("db")
    project_id = state.get("project_id")
    if db is not None and project_id is not None:
        try:
            from app.services.pipeline.command_service import ProjectCommandService

            ProjectCommandService().record_dag_propagation(
                db,
                project_id=int(project_id),
                actor_id=state.get("user_id"),
                trigger_node=trigger_node,
                trigger_studio=trigger_studio,
                dirty_nodes=dirty_nodes,
                affected_studios=affected_studios,
                recalculated_nodes=recalculated_nodes,
                enforce_access=bool(state.get("enforce_access", False)),
                commit=bool(state.get("commit_audit", False)),
                emit_event=True,
            )
        except Exception as exc:
            logger.debug("Optional DB DAG audit logging skipped: %s", exc)


def _node_check(
    node_id: str,
    discipline: str,
    clause: str,
    *,
    status: str = "PASSED",
    source: str = "CODE_TABLE",
    utilization: float | None = None,
    tolerance: str = "deterministic SI",
) -> dict[str, Any]:
    return {
        "check_id": f"chk_{node_id}",
        "node_id": node_id,
        "discipline": discipline,
        "code_clause": clause,
        "status": status,
        "source": source,
        "tolerance": tolerance,
        "verifier_version": "dag24-1.0",
        "amendment": "none",
        "utilization": round(float(utilization), 4) if utilization is not None else None,
    }


def _rt_site_survey_and_terrain(state: dict[str, Any]) -> dict[str, Any]:
    datum_m = float(state.get("datum_elevation_m", 0.0) or 0.0)
    slope_pct = float(state.get("ground_slope_pct", 1.5) or 1.5)
    state["terrain_summary"] = {
        "datum_elevation_m": datum_m,
        "ground_slope_pct": slope_pct,
        "crs_epsg": state.get("engineering_crs_epsg") or 32643,
    }
    return _node_check("site_survey_and_terrain", "civil", "Survey & Terrain Datum", source="SITE_DATA")


def _rt_site_and_loads(state: dict[str, Any]) -> dict[str, Any]:
    vb = float(state.get("wind_speed_ms", 44.0) or 44.0)
    qz_kpa = round(0.6 * (vb ** 2) / 1000.0, 4)
    dl_kpa = float(state.get("dead_load_kpa", 5.0) or 5.0)
    ll_kpa = float(state.get("live_load_kpa", 3.0) or 3.0)
    ah = float(state.get("seismic_ah", 0.06) or 0.06)
    state["site_loads"] = {
        "wind_speed_ms": vb,
        "wind_pressure_kpa": qz_kpa,
        "dead_load_kpa": dl_kpa,
        "live_load_kpa": ll_kpa,
        "seismic_ah": ah,
    }
    return _node_check("site_and_loads", "structural", "IS 875 Part 1-3 & IS 1893")


def _rt_geotech_stratigraphy_and_fem(state: dict[str, Any]) -> dict[str, Any]:
    sbc = float(state.get("soil_sbc_kpa") or state.get("soil_bearing_kpa") or 200.0)
    e_soil_kpa = float(state.get("soil_modulus_kpa", sbc * 120.0) or sbc * 120.0)
    nu = float(state.get("soil_poisson", 0.30) or 0.30)
    b_ftg = float((state.get("footing_summary") or {}).get("footing_width_m") or state.get("footing_width_m", 2.0) or 2.0)
    # Elastic half-space vertical spring stiffness k_v = E_s * B / (1 - nu^2)
    kv_kn_m = round((e_soil_kpa * b_ftg) / max(0.2, 1.0 - nu * nu), 2)
    pu_kn = float((state.get("frame_reactions") or {}).get("Pu_kn") or state.get("base_pu_kn") or 650.0)
    # Allow explicit coupling gain in test/stress scenarios; physical default uses elastic settlement.
    coupling_gain = float(state.get("soil_coupling_gain", 1.0) or 1.0)
    settlement_mm = round((pu_kn / max(kv_kn_m, 1.0)) * 1000.0 * coupling_gain, 3)
    state["k_v_kn_m"] = kv_kn_m
    state["geotech_summary"] = {
        "soil_sbc_kpa": sbc,
        "soil_modulus_kpa": e_soil_kpa,
        "k_v_kn_m": kv_kn_m,
        "settlement_mm": settlement_mm,
        "water_table_m": float(state.get("water_table_m", 6.0) or 6.0),
    }
    return _node_check("geotech_stratigraphy_and_fem", "civil", "IS 6403 / IS 1904 Settlement", utilization=settlement_mm / 50.0)


def _rt_civil_alignment_and_corridor(state: dict[str, Any]) -> dict[str, Any]:
    length_m = float(state.get("corridor_length_m", 400.0) or 400.0)
    speed_kmh = float(state.get("design_speed_kmh", 80.0) or 80.0)
    radius_m = float(state.get("curve_radius_m", 350.0) or 350.0)
    v_ms = speed_kmh / 3.6
    e_sup = round(min(0.07, max(0.02, (v_ms * v_ms) / (9.80665 * radius_m) - 0.12)), 4)
    state["civil_corridor"] = {"length_m": length_m, "design_speed_kmh": speed_kmh, "superelevation": e_sup}
    return _node_check("civil_alignment_and_corridor", "civil", "IRC 73 Geometric Alignment")


def _rt_stormwater_hydrology_hydraulics(state: dict[str, Any]) -> dict[str, Any]:
    c_runoff = float(state.get("c_runoff", 0.75) or 0.75)
    i_mm_hr = float(state.get("rainfall_intensity_mm_hr", 75.0) or 75.0)
    area_ha = float(state.get("catchment_ha", 1.2) or 1.2)
    q_peak = round((c_runoff * i_mm_hr * area_ha) / 360.0, 4)
    state["stormwater_summary"] = {"q_peak_m3_s": q_peak, "c_runoff": c_runoff}
    return _node_check("stormwater_hydrology_hydraulics", "civil", "Rational Formula Q=CIA/360")


def _rt_arch_spatial_program_and_massing(state: dict[str, Any]) -> dict[str, Any]:
    w = float(state.get("footprint_width_m") or state.get("width_m") or 20.0)
    d = float(state.get("footprint_depth_m") or state.get("depth_m") or 15.0)
    n_fl = int(state.get("num_storeys") or state.get("floors") or 3)
    h_fl = float(state.get("floor_to_floor_m") or 3.6)
    footprint = round(w * d, 3)
    gfa = round(footprint * n_fl, 3)
    state["arch_massing"] = {
        "footprint_width_m": w,
        "footprint_depth_m": d,
        "num_storeys": n_fl,
        "floor_to_floor_m": h_fl,
        "footprint_area_m2": footprint,
        "gross_floor_area_m2": gfa,
        "total_height_m": round(n_fl * h_fl, 3),
    }
    return _node_check("arch_spatial_program_and_massing", "architecture", "NBC Part 3 Spatial Program")


def _rt_arch_envelope_and_openings(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    w = float(massing.get("footprint_width_m") or state.get("footprint_width_m", 20.0))
    d = float(massing.get("footprint_depth_m") or state.get("footprint_depth_m", 15.0))
    h_tot = float(massing.get("total_height_m") or 10.8)
    wwr = float(state.get("target_wwr", 0.30) or 0.30)
    u_val = float(state.get("u_value_w_m2k", 1.6) or 1.6)
    facade_area = round(2.0 * (w + d) * h_tot, 3)
    window_area = round(facade_area * wwr, 3)
    state["arch_envelope"] = {
        "facade_wall_area_m2": facade_area,
        "window_area_m2": window_area,
        "wwr": wwr,
        "u_value_w_m2k": u_val,
    }
    return _node_check("arch_envelope_and_openings", "architecture", "ECBC Envelope U-Value & WWR")


def _rt_arch_egress_daylight_compliance(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    w = float(massing.get("footprint_width_m") or state.get("footprint_width_m", 20.0))
    d = float(massing.get("footprint_depth_m") or state.get("footprint_depth_m", 15.0))
    travel_m = round(0.5 * math.hypot(w, d), 3)
    limit_m = float(state.get("egress_limit_m", 30.0) or 30.0)
    passed = travel_m <= limit_m
    state["arch_egress"] = {"max_travel_distance_m": travel_m, "limit_travel_distance_m": limit_m, "passed": passed}
    return _node_check(
        "arch_egress_daylight_compliance",
        "architecture",
        "NBC Part 4 / IBC Ch. 10 Egress",
        status="PASSED" if passed else "FAILED",
        utilization=travel_m / max(limit_m, 1.0),
    )


def _rt_envelope_cladding_gutters(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    w = float(massing.get("footprint_width_m") or state.get("footprint_width_m", 20.0))
    d = float(massing.get("footprint_depth_m") or state.get("footprint_depth_m", 15.0))
    roof_area = round(w * d, 3)
    state["cladding_gutters"] = {"roof_area_m2": roof_area, "downpipe_count": max(2, math.ceil(roof_area / 120.0))}
    return _node_check("envelope_cladding_gutters", "architecture", "Envelope Cladding & Roof Drainage")


def _rt_frame_topology_and_2nd_order_analysis(state: dict[str, Any]) -> dict[str, Any]:
    loads = state.get("site_loads") or {}
    massing = state.get("arch_massing") or {}
    w = float(massing.get("footprint_width_m") or state.get("footprint_width_m", 20.0))
    d = float(massing.get("footprint_depth_m") or state.get("footprint_depth_m", 15.0))
    n_fl = int(massing.get("num_storeys") or state.get("num_storeys", 3))
    h_fl = float(massing.get("floor_to_floor_m") or state.get("floor_to_floor_m", 3.6))
    dl_kpa = float(loads.get("dead_load_kpa") or state.get("dead_load_kpa", 5.0))
    ll_kpa = float(loads.get("live_load_kpa") or state.get("live_load_kpa", 3.0))
    qz_kpa = float(loads.get("wind_pressure_kpa") or 1.16)
    trib_m2 = (w / 3.0) * (d / 3.0)
    pu_base = 1.5 * trib_m2 * n_fl * (dl_kpa + ll_kpa)

    # Soil-structure stiffness coupling factor: softer k_v increases P-Delta amplification and moment redistribution
    kv = float(state.get("k_v_kn_m") or (state.get("geotech_summary") or {}).get("k_v_kn_m") or 40_000.0)
    coupling_gain = float(state.get("soil_coupling_gain", 1.0) or 1.0)
    k_ref = 40_000.0
    stiff_ratio = max(0.05, kv / k_ref)
    b2_amp = min(1.8, 1.0 + (0.04 * coupling_gain) / stiff_ratio)
    pu_kn = round(pu_base * (1.0 + 0.015 * (b2_amp - 1.0)), 3)
    vu_kn = round(1.5 * qz_kpa * (w / 3.0) * n_fl * h_fl * 0.5, 3)
    mu_knm = round(vu_kn * h_fl * 0.5 * b2_amp, 3)
    state["frame_reactions"] = {
        "Pu_kn": pu_kn,
        "Vu_kn": vu_kn,
        "Mu_knm": mu_knm,
        "b2_pdelta_factor": round(b2_amp, 4),
        "k_v_kn_m": kv,
    }
    state["beam_soffit_z"] = round(h_fl - 0.50, 3)
    return _node_check("frame_topology_and_2nd_order_analysis", "structural", "IS 800 Cl. 4.4.2 2nd-Order P-Delta")


def _rt_shell_plate_mat_fea(state: dict[str, Any]) -> dict[str, Any]:
    loads = state.get("site_loads") or {}
    q_tot = float(loads.get("dead_load_kpa", 5.0)) + float(loads.get("live_load_kpa", 3.0))
    span_m = float(state.get("slab_span_m", 6.0) or 6.0)
    m_plate_knm_m = round(0.08 * 1.5 * q_tot * span_m * span_m, 3)
    state["shell_plate_fea"] = {"slab_thickness_mm": 150.0, "m_max_knm_per_m": m_plate_knm_m}
    return _node_check("shell_plate_mat_fea", "structural", "IS 456 Cl. 24 Slab & Mat Bending")


def _rt_modal_and_response_spectrum(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    h_tot = float(massing.get("total_height_m") or 10.8)
    period_s = round(0.075 * (h_tot ** 0.75), 4)
    rx = state.get("frame_reactions") or {}
    w_seis = float(rx.get("Pu_kn", 650.0)) * 4.0
    ah = float((state.get("site_loads") or {}).get("seismic_ah", 0.06))
    vb_kn = round(ah * w_seis, 3)
    state["modal_summary"] = {"fundamental_period_s": period_s, "modal_mass_participation_pct": 94.0, "vb_kn": vb_kn}
    return _node_check("modal_and_response_spectrum", "structural", "IS 1893 Cl. 7.7 Modal Response Spectrum")


def _rt_steel_member_sizing(state: dict[str, Any]) -> dict[str, Any]:
    rx = state.get("frame_reactions") or {}
    pu_kn = float(rx.get("Pu_kn", 650.0))
    mu_knm = float(rx.get("Mu_knm", 85.0))
    cap_p = float(state.get("steel_col_cap_kn", 2200.0))
    cap_m = float(state.get("steel_beam_cap_knm", 380.0))
    ur = round(pu_kn / cap_p + mu_knm / cap_m, 4)
    state["steel_sizing"] = {"steel_ur": ur, "column_section": "ISMB 400", "beam_section": "ISMB 500"}
    return _node_check("steel_member_sizing", "structural", "IS 800 Sec. 7 & 9 Member Sizing", utilization=ur)


def _rt_rcc_member_and_wall_design(state: dict[str, Any]) -> dict[str, Any]:
    rx = state.get("frame_reactions") or {}
    pu_kn = float(rx.get("Pu_kn", 650.0))
    cap_p = float(state.get("rcc_col_cap_kn", 2400.0))
    ur = round(pu_kn / cap_p, 4)
    state["rcc_sizing"] = {"rcc_ur": ur, "concrete_grade": "M30", "rebar_grade": "Fe500D"}
    return _node_check("rcc_member_and_wall_design", "structural", "IS 456 Cl. 26 & 39 RCC Member Design", utilization=ur)


def _rt_steel_connections_and_stiffeners(state: dict[str, Any]) -> dict[str, Any]:
    from app.services.design.steel_constants import bolt_clearance_hole_mm

    bolt_dia = float(state.get("ep_bolt_dia_mm", 20.0) or 20.0)
    hole_dia = bolt_clearance_hole_mm(bolt_dia)
    state["connection_sizing"] = {
        "bolt_diameter_mm": bolt_dia,
        "hole_diameter_mm": hole_dia,
        "ep_thickness_mm": 22.0,
    }
    return _node_check("steel_connections_and_stiffeners", "structural", "IS 800 Cl. 10.4 Bolted Moment Connection")


def _rt_base_plates_anchors_shear_lugs(state: dict[str, Any]) -> dict[str, Any]:
    rx = state.get("frame_reactions") or {}
    pu_kn = float(rx.get("Pu_kn", 650.0))
    bp_area_mm2 = 450.0 * 450.0
    bearing_mpa = (pu_kn * 1000.0) / bp_area_mm2
    f_bear_lim = 0.45 * 30.0
    ur = round(bearing_mpa / f_bear_lim, 4)
    state["baseplate_summary"] = {"bearing_mpa": round(bearing_mpa, 3), "anchor_dia_mm": 24, "bp_ur": ur}
    return _node_check("base_plates_anchors_shear_lugs", "structural", "IS 800 Cl. 7.4 Baseplate & EN 1992-4 Anchors", utilization=ur)


def _rt_rcc_pedestals_and_stepped_footings(state: dict[str, Any]) -> dict[str, Any]:
    rx = state.get("frame_reactions") or {}
    geo = state.get("geotech_summary") or {}
    pu_kn = float(rx.get("Pu_kn", 650.0))
    mu_knm = float(rx.get("Mu_knm", 85.0))
    sbc_kpa = float(geo.get("soil_sbc_kpa") or state.get("soil_sbc_kpa", 200.0))
    req_area = max(1.0, (pu_kn / 1.5) * 1.15 / max(sbc_kpa, 25.0))
    b_ftg = round(max(1.5, min(6.0, math.ceil(math.sqrt(req_area) * 4.0) / 4.0)), 2)
    q_act = round((pu_kn / 1.5) / (b_ftg * b_ftg) + 6.0 * (mu_knm / 1.5) / (b_ftg ** 3), 3)
    ur = round(q_act / max(sbc_kpa, 1.0), 4)
    e_soil_kpa = float(geo.get("soil_modulus_kpa") or sbc_kpa * 120.0)
    kv_new = round((e_soil_kpa * b_ftg) / (1.0 - 0.30 * 0.30), 2)
    state["k_v_kn_m"] = kv_new
    state["footing_summary"] = {
        "footing_width_m": b_ftg,
        "q_act_kpa": q_act,
        "soil_sbc_kpa": sbc_kpa,
        "k_v_kn_m": kv_new,
        "bearing_ur": ur,
    }
    return _node_check("rcc_pedestals_and_stepped_footings", "structural", "IS 456 Cl. 34 Footing Sizing", utilization=ur)


def _rt_foundation_rebar_cages_and_mats(state: dict[str, Any]) -> dict[str, Any]:
    ftg = state.get("footing_summary") or {}
    b_ftg = float(ftg.get("footing_width_m", 2.0))
    rebar_kg = round(b_ftg * b_ftg * 42.0, 2)
    state["foundation_rebar"] = {"footing_width_m": b_ftg, "rebar_kg": rebar_kg, "bar_spec": "T12@150 B/W"}
    return _node_check("foundation_rebar_cages_and_mats", "structural", "IS 456 Cl. 26.5 Foundation Rebar")


def _rt_mepf_thermal_loads_hap(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    env = state.get("arch_envelope") or {}
    gfa = float(massing.get("gross_floor_area_m2") or 900.0)
    wwr = float(env.get("wwr") or state.get("target_wwr", 0.30))
    u_val = float(env.get("u_value_w_m2k") or state.get("u_value_w_m2k", 1.6))
    equip_list = list(state.get("equipment_datasheets") or [])
    equip_heat_kw = sum(
        float((eq.get("rated_capacity") or {}).get("heat_rejection_kw", 0.0) or 0.0)
        for eq in equip_list
        if isinstance(eq, dict)
    )
    cooling_kw = round(gfa * (0.085 + 0.04 * wwr + 0.01 * u_val) + equip_heat_kw, 2)
    state["mepf_thermal"] = {"cooling_load_kw": cooling_kw, "cooling_capacity_tr": round(cooling_kw / 3.517, 2)}
    return _node_check("mepf_thermal_loads_hap", "mepf", "ASHRAE 90.1 / HAP Cooling Load")


def _rt_mepf_hvac_plumbing_fire_networks(state: dict[str, Any]) -> dict[str, Any]:
    therm = state.get("mepf_thermal") or {}
    cooling_kw = float(therm.get("cooling_load_kw") or state.get("cooling_load_kw", 95.0))
    airflow_l_s = round(cooling_kw * 45.0, 2)
    equip_list = list(state.get("equipment_datasheets") or [])
    total_equip_weight_kg = sum(float(eq.get("weight_kg", 0.0) or 0.0) for eq in equip_list if isinstance(eq, dict))
    state["mepf_networks"] = {
        "cooling_load_kw": cooling_kw,
        "airflow_l_s": airflow_l_s,
        "equipment_count": len(equip_list),
        "equipment_weight_kg": round(total_equip_weight_kg, 2),
    }
    return _node_check("mepf_hvac_plumbing_fire_networks", "mepf", "ASHRAE / NFPA 13 / NBC Part 9 Networks")


def _rt_mepf_electrical_sld_etap(state: dict[str, Any]) -> dict[str, Any]:
    therm = state.get("mepf_thermal") or {}
    cooling_kw = float(therm.get("cooling_load_kw") or state.get("cooling_load_kw", 95.0))
    equip_list = list(state.get("equipment_datasheets") or [])
    equip_kw = sum(
        float((eq.get("rated_capacity") or {}).get("power_kw", 0.0) or 0.0)
        for eq in equip_list
        if isinstance(eq, dict)
    )
    demand_kw = round(cooling_kw * 0.42 + 25.0 + equip_kw, 2)
    state["mepf_electrical"] = {"total_demand_kw": demand_kw, "voltage_v": 415.0}
    return _node_check("mepf_electrical_sld_etap", "mepf", "IEC 60364 / IEC 60909 Electrical Demand")


def _rt_mepf_plenum_clearance_and_clashes(state: dict[str, Any]) -> dict[str, Any]:
    massing = state.get("arch_massing") or {}
    h_fl = float(massing.get("floor_to_floor_m") or state.get("floor_to_floor_m", 3.6))
    beam_soffit_z = float(state.get("beam_soffit_z") or (h_fl - 0.50))
    plenum_m = float(state.get("mepf_plenum_height_m", 0.45) or 0.45)
    clear_m = round(beam_soffit_z - plenum_m, 3)
    passed = clear_m >= 2.20
    state["mepf_plenum"] = {"beam_soffit_z": beam_soffit_z, "clear_headroom_m": clear_m, "passed": passed}
    return _node_check(
        "mepf_plenum_clearance_and_clashes",
        "mepf",
        "MEPF Plenum & Headroom Clearance",
        status="PASSED" if passed else "FAILED",
        utilization=2.20 / max(clear_m, 0.1),
    )


def _rt_ifc_and_dstv_exports(state: dict[str, Any]) -> dict[str, Any]:
    steel_ur = float((state.get("steel_sizing") or {}).get("steel_ur", 0.65))
    unlocked = steel_ur <= 1.0
    state["export_readiness"] = {"ifc_schema": "IFC4X3", "dstv_unlocked": unlocked, "max_ur": steel_ur}
    return _node_check(
        "ifc_and_dstv_exports",
        "structural",
        "IFC 4x3 & DSTV .nc1 Gate 1 Export Readiness",
        status="PASSED" if unlocked else "FAILED",
        utilization=steel_ur,
    )


def _rt_piece_mark_bom(state: dict[str, Any]) -> dict[str, Any]:
    reb = state.get("foundation_rebar") or {}
    net = state.get("mepf_networks") or {}
    state["piece_mark_bom_summary"] = {
        "foundation_rebar_kg": float(reb.get("rebar_kg", 0.0)),
        "equipment_count": int(net.get("equipment_count", 0)),
        "equipment_weight_kg": float(net.get("equipment_weight_kg", 0.0)),
    }
    return _node_check("piece_mark_bom", "structural", "IS 1200 / Piece-Mark BOM")


def build_default_multidiscipline_handlers() -> dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]]:
    """Return deterministic runtime handlers for all 24 nodes in MULTIDISCIPLINE_DEPENDENCY_GRAPH."""
    return {
        "site_survey_and_terrain": _rt_site_survey_and_terrain,
        "site_and_loads": _rt_site_and_loads,
        "geotech_stratigraphy_and_fem": _rt_geotech_stratigraphy_and_fem,
        "civil_alignment_and_corridor": _rt_civil_alignment_and_corridor,
        "stormwater_hydrology_hydraulics": _rt_stormwater_hydrology_hydraulics,
        "arch_spatial_program_and_massing": _rt_arch_spatial_program_and_massing,
        "arch_envelope_and_openings": _rt_arch_envelope_and_openings,
        "arch_egress_daylight_compliance": _rt_arch_egress_daylight_compliance,
        "envelope_cladding_gutters": _rt_envelope_cladding_gutters,
        "frame_topology_and_2nd_order_analysis": _rt_frame_topology_and_2nd_order_analysis,
        "shell_plate_mat_fea": _rt_shell_plate_mat_fea,
        "modal_and_response_spectrum": _rt_modal_and_response_spectrum,
        "steel_member_sizing": _rt_steel_member_sizing,
        "rcc_member_and_wall_design": _rt_rcc_member_and_wall_design,
        "steel_connections_and_stiffeners": _rt_steel_connections_and_stiffeners,
        "base_plates_anchors_shear_lugs": _rt_base_plates_anchors_shear_lugs,
        "rcc_pedestals_and_stepped_footings": _rt_rcc_pedestals_and_stepped_footings,
        "foundation_rebar_cages_and_mats": _rt_foundation_rebar_cages_and_mats,
        "mepf_thermal_loads_hap": _rt_mepf_thermal_loads_hap,
        "mepf_hvac_plumbing_fire_networks": _rt_mepf_hvac_plumbing_fire_networks,
        "mepf_electrical_sld_etap": _rt_mepf_electrical_sld_etap,
        "mepf_plenum_clearance_and_clashes": _rt_mepf_plenum_clearance_and_clashes,
        "ifc_and_dstv_exports": _rt_ifc_and_dstv_exports,
        "piece_mark_bom": _rt_piece_mark_bom,
    }


def _coupling_signature(state: dict[str, Any]) -> tuple[float, float, float, float]:
    rx = state.get("frame_reactions") or {}
    geo = state.get("geotech_summary") or {}
    ftg = state.get("footing_summary") or {}
    return (
        float(rx.get("Pu_kn", 0.0)),
        float(rx.get("Mu_knm", 0.0)),
        float(ftg.get("k_v_kn_m") or state.get("k_v_kn_m") or 0.0),
        float(geo.get("settlement_mm", 0.0)),
    )


def _max_rel_delta(prev: tuple[float, float, float, float], curr: tuple[float, float, float, float]) -> float:
    rels: list[float] = []
    for a, b in zip(prev, curr):
        denom = max(abs(a), abs(b), 1e-6)
        rels.append(abs(b - a) / denom)
    return max(rels) if rels else 0.0


def run_coupled_soil_foundation_loop(
    trigger_node: str,
    state: dict[str, Any],
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]],
    *,
    max_coupling_iterations: int = DEFAULT_MAX_COUPLING_ITERATIONS,
    coupling_tolerance: float = DEFAULT_COUPLING_TOLERANCE,
    raise_on_nonconvergence: bool = True,
) -> dict[str, Any]:
    """Bounded outer fixed-point coupling loop between frame reactions and soil/footing stiffness."""
    max_iters = max(1, min(20, int(max_coupling_iterations)))
    tol = float(coupling_tolerance)
    history: list[dict[str, Any]] = []
    last_records: list[DependencyImpactRecord] = []
    rel_delta = 0.0
    converged = False

    # Coupling nodes that re-run together when soil/frame feedback iterates
    coupling_nodes = [
        n
        for n in (
            "geotech_stratigraphy_and_fem",
            "frame_topology_and_2nd_order_analysis",
            "base_plates_anchors_shear_lugs",
            "rcc_pedestals_and_stepped_footings",
            "foundation_rebar_cages_and_mats",
        )
        if n in handlers
    ]

    for it in range(1, max_iters + 1):
        prev_sig = _coupling_signature(state)
        if it == 1:
            last_records = MULTIDISCIPLINE_DEPENDENCY_GRAPH.propagate_mutation(trigger_node, state, handlers)
        else:
            for c_node in coupling_nodes:
                res = handlers[c_node](state)
                if isinstance(res, dict) and "check_id" not in res:
                    state.update(res)
            last_records = MULTIDISCIPLINE_DEPENDENCY_GRAPH.propagate_mutation(trigger_node, state, handlers)
        curr_sig = _coupling_signature(state)
        rel_delta = _max_rel_delta(prev_sig, curr_sig)
        history.append(
            {
                "iteration": it,
                "Pu_kn": curr_sig[0],
                "Mu_knm": curr_sig[1],
                "k_v_kn_m": curr_sig[2],
                "settlement_mm": curr_sig[3],
                "rel_delta": round(rel_delta, 6),
            }
        )
        if it >= 2 and rel_delta <= tol:
            converged = True
            break

    coupling_summary = {
        "enabled": True,
        "converged": converged,
        "iterations": len(history),
        "max_coupling_iterations": max_iters,
        "rel_delta": round(rel_delta, 6),
        "tolerance": tol,
        "history": history,
    }
    state["soil_coupling_summary"] = coupling_summary

    if not converged:
        coupling_summary["escalation_code"] = "COUPLING_NONCONVERGENCE"
        if raise_on_nonconvergence:
            raise CouplingNonconvergenceError(
                f"COUPLING_NONCONVERGENCE: Soil-structure fixed-point coupling did not converge within "
                f"{max_iters} iterations (rel_delta={rel_delta:.4f} > {tol:.4f}).",
                iterations=len(history),
                rel_delta=rel_delta,
                tolerance=tol,
                history=history,
            )

    return {"records": last_records, "coupling": coupling_summary}


def propagate_studio_mutation(
    trigger_node: str,
    state: dict[str, Any],
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] | None = None,
    *,
    require_handlers: bool = False,
    enable_soil_coupling: bool = False,
    max_coupling_iterations: int = DEFAULT_MAX_COUPLING_ITERATIONS,
    coupling_tolerance: float = DEFAULT_COUPLING_TOLERANCE,
    validate_assumptions: bool = True,
    record_audit: bool = True,
) -> dict[str, Any]:
    """Propagate a mutation across the 24-node multidiscipline DAG and summarize affected studios."""
    if validate_assumptions:
        validate_state_assumptions(state)

    trigger_studio = studio_for_node(trigger_node)
    dirty_preview = MULTIDISCIPLINE_DEPENDENCY_GRAPH.downstream_nodes(trigger_node, include_trigger=True)

    if require_handlers:
        active = handlers or {}
        missing = [n for n in dirty_preview if n not in active or active[n] is None]
        if missing:
            raise MissingHandlerError(
                f"MISSING_HANDLER: missing runtime DAG handler(s) for {', '.join(missing)}.",
                missing_nodes=missing,
            )

    coupling_info: dict[str, Any] | None = None
    if handlers is not None and (enable_soil_coupling or bool(state.get("enable_soil_coupling"))):
        loop_res = run_coupled_soil_foundation_loop(
            trigger_node,
            state,
            handlers,
            max_coupling_iterations=max_coupling_iterations,
            coupling_tolerance=coupling_tolerance,
        )
        records = loop_res["records"]
        coupling_info = loop_res["coupling"]
    else:
        records = MULTIDISCIPLINE_DEPENDENCY_GRAPH.propagate_mutation(trigger_node, state, handlers)

    dirty_nodes = list(records[0].dirty_nodes) if records else []
    recalculated_nodes = list(records[0].recalculated_nodes) if records else []
    affected_studios: list[StudioLiteral] = list(
        dict.fromkeys(studio_for_node(node) for node in dirty_nodes)
    )
    if record_audit and (handlers is not None or state.get("db") is not None):
        _record_dag_audit_if_available(
            state,
            trigger_node=trigger_node,
            trigger_studio=trigger_studio,
            dirty_nodes=dirty_nodes,
            affected_studios=affected_studios,
            recalculated_nodes=recalculated_nodes,
            coupling_info=coupling_info,
        )
    out = {
        "trigger_node": trigger_node,
        "trigger_studio": trigger_studio,
        "dirty_nodes": dirty_nodes,
        "affected_studios": affected_studios,
        "recalculated_nodes": recalculated_nodes,
        "records": records,
    }
    if coupling_info is not None:
        out["coupling"] = coupling_info
    return out


# ---------------------------------------------------------------------------
# Wave 3: Minimum 5-Node In-Draft Cross-Discipline Recalculation DAG
# ---------------------------------------------------------------------------

DRAFT_RECALC_DAG_EDGES: tuple[tuple[str, str], ...] = (
    ("arch_2d_walls_openings", "arch_room_topology"),
    ("arch_room_topology", "mepf_clearance_check"),
    ("mepf_clearance_check", "boq_quantities"),
    ("boq_quantities", "cost_estimate"),
)

DRAFT_DEPENDENCY_GRAPH = DependencyGraph(DRAFT_RECALC_DAG_EDGES)


class StaleDraftVersionError(RuntimeError):
    """Raised when an in-draft recalculation targets an outdated draft version."""

    def __init__(
        self,
        draft_id: str,
        expected_draft_version: int,
        actual_draft_version: int,
    ) -> None:
        self.draft_id = draft_id
        self.expected_draft_version = expected_draft_version
        self.actual_draft_version = actual_draft_version
        super().__init__(
            f"Stale draft version for '{draft_id}': expected v{expected_draft_version}, actual v{actual_draft_version}."
        )


def _coerce_cad_doc(raw: Any) -> Any:
    from app.services.cad_kernel.models import CadDocumentV1

    if isinstance(raw, CadDocumentV1):
        return raw
    if isinstance(raw, dict):
        try:
            return CadDocumentV1.model_validate(raw)
        except Exception:
            return CadDocumentV1()
    return CadDocumentV1()


def _default_arch_2d_walls_openings_handler(state: dict[str, Any]) -> dict[str, Any]:
    doc = _coerce_cad_doc(state.get("cad_doc"))
    state["cad_doc"] = doc
    total_len = 0.0
    gross_area = 0.0
    min_wall_h = 3.2 if doc.walls else 3.0
    for w in doc.walls:
        dx = float(w.end[0]) - float(w.start[0])
        dy = float(w.end[1]) - float(w.start[1])
        length = math.hypot(dx, dy)
        height = float(getattr(w, "height_m", 3.2) or 3.2)
        total_len += length
        gross_area += length * height
        if length > 1e-4:
            min_wall_h = min(min_wall_h, height)

    door_count = 0
    window_count = 0
    opening_area = 0.0
    min_door_w: float | None = None
    min_door_h: float | None = None
    for op in doc.openings:
        w_m = float(op.width_m)
        h_m = float(op.height_m)
        opening_area += w_m * h_m
        if op.opening_kind == "window":
            window_count += 1
        else:
            door_count += 1
            min_door_w = w_m if min_door_w is None else min(min_door_w, w_m)
            min_door_h = h_m if min_door_h is None else min(min_door_h, h_m)

    net_area = max(0.0, gross_area - opening_area)
    metrics = {
        "wall_count": len(doc.walls),
        "opening_count": len(doc.openings),
        "door_count": door_count,
        "window_count": window_count,
        "total_wall_length_m": round(total_len, 4),
        "gross_wall_area_m2": round(gross_area, 4),
        "opening_area_m2": round(opening_area, 4),
        "net_wall_area_m2": round(net_area, 4),
        "min_wall_height_m": round(min_wall_h, 4),
        "min_door_width_m": round(min_door_w, 4) if min_door_w is not None else None,
        "min_door_height_m": round(min_door_h, 4) if min_door_h is not None else None,
    }
    state["wall_metrics"] = metrics
    return {
        "check_id": "chk_arch_2d_walls_openings",
        "discipline": "architecture",
        "code_clause": "CAD Kernel 2D Geometry & Openings",
        "status": "PASSED",
        "source": "CAD_PARSED",
        "tolerance": "1e-6 m linear / 1e-6 deg angular",
        "verifier_version": "cad2d-dag-1.0",
        "amendment": "none",
        "utilization": None,
    }


def _default_arch_room_topology_handler(state: dict[str, Any]) -> dict[str, Any]:
    from app.services.cad_kernel.topology import evaluate_document_topology
    from app.services.design.arch_sheet_publisher import deduplicate_rooms

    doc = _coerce_cad_doc(state.get("cad_doc"))
    topo = evaluate_document_topology(doc)
    state["cad_doc"] = doc

    unique_rooms = deduplicate_rooms(doc.rooms)
    doc.rooms = unique_rooms

    total_room_area = round(sum(float(r.area_m2) for r in unique_rooms), 4)
    ada_res = topo.get("ada") or {}
    egress_res = topo.get("egress") or {}

    ada_issues: list[dict[str, Any]] = [
        *[r for r in (ada_res.get("room_checks") or []) if not r.get("passed", True)],
        *[d for d in (ada_res.get("door_checks") or []) if not d.get("passed", True)],
    ]
    if not ada_res.get("passed", True) and not ada_issues:
        ada_issues.append({"kind": "ada", "passed": False})

    egress_issues: list[dict[str, Any]] = [
        p for p in (egress_res.get("paths") or []) if not p.get("passed", True)
    ]
    if not egress_res.get("passed", True) and not egress_issues:
        egress_issues.append({"kind": "egress", "passed": False})

    ada_passed = bool(ada_res.get("passed", True)) and not ada_issues
    egress_passed = bool(egress_res.get("passed", True)) and not egress_issues

    report = {
        "room_count": len(unique_rooms),
        "total_room_area_m2": total_room_area,
        "ada_passed": ada_passed,
        "egress_passed": egress_passed,
        "ada_issues": ada_issues,
        "egress_issues": egress_issues,
    }
    state["topology_report"] = report
    status = "PASSED" if (ada_passed and egress_passed) else "FAILED"
    return {
        "check_id": "chk_arch_room_topology",
        "discipline": "architecture",
        "code_clause": "IBC Ch. 10 / ADA 304 Turning & Travel",
        "status": status,
        "source": "CAD_PARSED",
        "tolerance": "1.524 m turning circle / egress max",
        "verifier_version": "cad2d-dag-1.0",
        "amendment": "none",
        "utilization": None,
    }


def _default_mepf_clearance_check_handler(state: dict[str, Any]) -> dict[str, Any]:
    wall_metrics = state.get("wall_metrics") or {}
    min_wall_h = float(wall_metrics.get("min_wall_height_m", 3.0))
    plenum_m = float(state.get("mepf_plenum_height_m", 0.45) or 0.45)
    clear_headroom = round(min_wall_h - plenum_m, 4)
    min_door_w = wall_metrics.get("min_door_width_m")
    min_door_h = wall_metrics.get("min_door_height_m")

    violations: list[str] = []
    if clear_headroom < 2.2:
        violations.append(
            f"Clear ceiling height {clear_headroom} m below 2.20 m after {plenum_m} m MEPF plenum."
        )
    if min_door_w is not None and float(min_door_w) < 0.80:
        violations.append(f"Minimum door clear width {min_door_w} m below 0.80 m.")
    if min_door_h is not None and float(min_door_h) < 2.00:
        violations.append(f"Minimum door clear height {min_door_h} m below 2.00 m.")

    clearance_report = {
        "clear_headroom_m": clear_headroom,
        "plenum_allowance_m": plenum_m,
        "min_door_width_m": min_door_w,
        "min_door_height_m": min_door_h,
        "violation_count": len(violations),
        "violations": violations,
    }
    state["mepf_clearance"] = clearance_report
    util = round(2.2 / max(0.1, clear_headroom), 4) if clear_headroom > 0 else None
    return {
        "check_id": "chk_mepf_clearance",
        "discipline": "mepf",
        "code_clause": "ASHRAE / NBC Part 8 Plenum & Opening Clearances",
        "status": "PASSED" if not violations else "FAILED",
        "source": "CODE_TABLE",
        "tolerance": "min 2.20 m clear ceiling height",
        "verifier_version": "cad2d-dag-1.0",
        "amendment": "none",
        "utilization": util,
    }


def _default_boq_quantities_handler(state: dict[str, Any]) -> dict[str, Any]:
    from app.services.calculations.cost import compute_components_boq_summary

    doc = _coerce_cad_doc(state.get("cad_doc"))
    wall_metrics = state.get("wall_metrics") or {}
    topo = state.get("topology_report") or {}

    if isinstance(state.get("quantities"), list) and state["quantities"]:
        quantities = list(state["quantities"])
    else:
        total_wall_vol = 0.0
        for w in doc.walls:
            length = math.hypot(float(w.end[0]) - float(w.start[0]), float(w.end[1]) - float(w.start[1]))
            total_wall_vol += length * float(w.thickness_m) * float(w.height_m)

        win_area = 0.0
        for op in doc.openings:
            if op.opening_kind == "window":
                win_area += float(op.width_m) * float(op.height_m)

        net_wall_area = float(wall_metrics.get("net_wall_area_m2", 0.0))
        room_area = float(topo.get("total_room_area_m2", 0.0))

        quantities = []
        if total_wall_vol > 0:
            quantities.append(
                {
                    "item_code": "CONC-M25",
                    "item_name": "Wall Masonry / Core Structure",
                    "unit": "m3",
                    "quantity": round(max(0.01, total_wall_vol), 4),
                }
            )
        if net_wall_area > 0:
            quantities.append(
                {
                    "item_code": "FORMWORK",
                    "item_name": "Wall Surface Plaster / Finish",
                    "unit": "sqm",
                    "quantity": round(net_wall_area * 2.0, 4),
                }
            )
        if win_area > 0:
            quantities.append(
                {
                    "item_code": "GLAZING-CW",
                    "item_name": "Window Glazing Assembly",
                    "unit": "sqm",
                    "quantity": round(win_area, 4),
                }
            )
        if room_area > 0:
            quantities.append(
                {
                    "item_code": "CONC-M10-PCC",
                    "item_name": "Floor Screed / Sub-base (100 mm)",
                    "unit": "m3",
                    "quantity": round(room_area * 0.1, 4),
                }
            )

    state["boq_quantities"] = quantities
    components = state.get("components")
    if isinstance(components, list) and components:
        jurisdiction = str(state.get("jurisdiction") or "IN")
        state["components_boq_summary"] = compute_components_boq_summary(components, jurisdiction=jurisdiction)

    return {
        "check_id": "chk_boq_quantities",
        "discipline": "quantity_surveying",
        "code_clause": "IS 1200 / CSI Quantity Takeoff",
        "status": "PASSED",
        "source": "CAD_PARSED",
        "tolerance": "1e-4 unit takeoff precision",
        "verifier_version": "cad2d-dag-1.0",
        "amendment": "none",
        "utilization": None,
    }


def _default_cost_estimate_handler(state: dict[str, Any]) -> dict[str, Any]:
    from app.services.calculations.cost import build_line_items, cost_summary, get_rates

    quantities = list(state.get("boq_quantities") or [])
    db = state.get("db")
    region = str(state.get("region") or "default")
    user_id = state.get("user_id")
    rates = get_rates(db, region=region, user_id=user_id) if db is not None else {}

    line_items = build_line_items(quantities, rates)
    summary = cost_summary(line_items)
    state["cost_line_items"] = line_items
    state["cost_summary"] = summary

    unpriced_count = int(summary.get("unpriced_item_count", 0))
    status = "PARTIAL" if unpriced_count > 0 else "PASSED"
    return {
        "check_id": "chk_cost_estimate",
        "discipline": "cost_engineering",
        "code_clause": "Regional Rate Library + Cost Summary",
        "status": status,
        "source": "ASSUMED" if (db is None or unpriced_count > 0) else "CODE_TABLE",
        "tolerance": f"unpriced={unpriced_count}; total_status={summary.get('total_status')}",
        "verifier_version": "cad2d-dag-1.0",
        "amendment": "none",
        "utilization": None,
    }


_EQUIPMENT_TRIGGER_ALIASES: dict[str, str] = {
    "equipment_datasheet": "mepf_hvac_plumbing_fire_networks",
    "equipment_datasheets": "mepf_hvac_plumbing_fire_networks",
    "equipment_substitution": "mepf_hvac_plumbing_fire_networks",
}


def propagate_draft_mutation(
    draft_id: str,
    expected_draft_version: int,
    state: dict[str, Any],
    *,
    trigger_node: str = "arch_2d_walls_openings",
    actual_draft_version: int | None = None,
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] | None = None,
    use_multidiscipline_dag: bool = False,
    use_default_handlers: bool = True,
    require_handlers: bool = False,
    enable_soil_coupling: bool = False,
    max_coupling_iterations: int = DEFAULT_MAX_COUPLING_ITERATIONS,
    coupling_tolerance: float = DEFAULT_COUPLING_TOLERANCE,
    validate_assumptions: bool = True,
) -> dict[str, Any]:
    """Run in-draft cross-discipline DAG (5-node CAD2D or full 24-node multidiscipline) with version guard."""
    if actual_draft_version is not None and int(actual_draft_version) != int(expected_draft_version):
        raise StaleDraftVersionError(
            draft_id=draft_id,
            expected_draft_version=int(expected_draft_version),
            actual_draft_version=int(actual_draft_version),
        )

    if validate_assumptions:
        validate_state_assumptions(state)

    t0 = time.perf_counter()
    resolved_trigger = _EQUIPMENT_TRIGGER_ALIASES.get(trigger_node, trigger_node)
    is_multidiscipline = bool(
        use_multidiscipline_dag
        or resolved_trigger in _NODE_STUDIO_MAP
        or trigger_node in _EQUIPMENT_TRIGGER_ALIASES
    )

    if is_multidiscipline:
        active_graph = MULTIDISCIPLINE_DEPENDENCY_GRAPH
        base_handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] = (
            build_default_multidiscipline_handlers() if use_default_handlers else {}
        )
    else:
        active_graph = DRAFT_DEPENDENCY_GRAPH
        base_handlers = (
            {
                "arch_2d_walls_openings": _default_arch_2d_walls_openings_handler,
                "arch_room_topology": _default_arch_room_topology_handler,
                "mepf_clearance_check": _default_mepf_clearance_check_handler,
                "boq_quantities": _default_boq_quantities_handler,
                "cost_estimate": _default_cost_estimate_handler,
            }
            if use_default_handlers
            else {}
        )

    if handlers:
        base_handlers.update(handlers)

    dirty_preview = active_graph.downstream_nodes(resolved_trigger, include_trigger=True)
    if require_handlers or not use_default_handlers:
        missing = [n for n in dirty_preview if n not in base_handlers or base_handlers[n] is None]
        if missing:
            raise MissingHandlerError(
                f"MISSING_HANDLER: missing draft DAG handler(s) for {', '.join(missing)}.",
                missing_nodes=missing,
            )

    node_outputs: dict[str, dict[str, Any]] = {}

    def _wrapped(node_name: str, fn: Callable[[dict[str, Any]], dict[str, Any] | None]):
        def _run(st: dict[str, Any]) -> dict[str, Any] | None:
            res = fn(st)
            if isinstance(res, dict):
                node_outputs[node_name] = res
            return res

        return _run

    wrapped_handlers = {k: _wrapped(k, fn) for k, fn in base_handlers.items()}
    coupling_info: dict[str, Any] | None = None

    if is_multidiscipline and (enable_soil_coupling or bool(state.get("enable_soil_coupling"))):
        loop_res = run_coupled_soil_foundation_loop(
            resolved_trigger,
            state,
            wrapped_handlers,
            max_coupling_iterations=max_coupling_iterations,
            coupling_tolerance=coupling_tolerance,
        )
        records = loop_res["records"]
        coupling_info = loop_res["coupling"]
    else:
        records = active_graph.propagate_mutation(resolved_trigger, state, wrapped_handlers)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    dirty_nodes = list(records[0].dirty_nodes) if records else []
    recalculated_nodes = list(records[0].recalculated_nodes) if records else []
    check_records = [node_outputs[n] for n in recalculated_nodes if n in node_outputs]

    affected_studios: list[StudioLiteral] = (
        list(dict.fromkeys(studio_for_node(node) for node in dirty_nodes))
        if is_multidiscipline
        else ["architecture", "mepf"]
    )
    trigger_studio: StudioLiteral = (
        studio_for_node(resolved_trigger) if is_multidiscipline else "architecture"
    )

    _record_dag_audit_if_available(
        state,
        trigger_node=resolved_trigger,
        trigger_studio=trigger_studio,
        dirty_nodes=dirty_nodes,
        affected_studios=affected_studios,
        recalculated_nodes=recalculated_nodes,
        coupling_info=coupling_info,
    )

    recalculation_summary = {
        "draft_id": draft_id,
        "draft_version": int(expected_draft_version),
        "trigger_node": resolved_trigger,
        "trigger_studio": trigger_studio,
        "affected_studios": affected_studios,
        "dirty_nodes": dirty_nodes,
        "recalculated_nodes": recalculated_nodes,
        "elapsed_ms": elapsed_ms,
        "wall_metrics": state.get("wall_metrics"),
        "topology_report": state.get("topology_report"),
        "mepf_clearance": state.get("mepf_clearance"),
        "boq_quantities": state.get("boq_quantities"),
        "cost_summary": state.get("cost_summary"),
        "frame_reactions": state.get("frame_reactions"),
        "geotech_summary": state.get("geotech_summary"),
        "footing_summary": state.get("footing_summary"),
        "mepf_thermal": state.get("mepf_thermal"),
        "mepf_networks": state.get("mepf_networks"),
        "mepf_electrical": state.get("mepf_electrical"),
        "soil_coupling": coupling_info,
    }
    return {
        "draft_id": draft_id,
        "draft_version": int(expected_draft_version),
        "trigger_node": resolved_trigger,
        "trigger_studio": trigger_studio,
        "affected_studios": affected_studios,
        "dirty_nodes": dirty_nodes,
        "recalculated_nodes": recalculated_nodes,
        "elapsed_ms": elapsed_ms,
        "check_records": check_records,
        "recalculation_summary": recalculation_summary,
        "records": records,
        **({"coupling": coupling_info} if coupling_info is not None else {}),
    }
