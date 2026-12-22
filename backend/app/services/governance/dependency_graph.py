"""Cross-Discipline Engineering Dependency DAG & Deterministic Mutation Propagation."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

from app.services.governance.models import DependencyImpactRecord, StudioLiteral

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


def propagate_studio_mutation(
    trigger_node: str,
    state: dict[str, Any],
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] | None = None,
) -> dict[str, Any]:
    """Propagate a mutation across the 24-node multidiscipline DAG and summarize affected studios."""
    trigger_studio = studio_for_node(trigger_node)
    records = MULTIDISCIPLINE_DEPENDENCY_GRAPH.propagate_mutation(trigger_node, state, handlers)
    dirty_nodes = list(records[0].dirty_nodes) if records else []
    recalculated_nodes = list(records[0].recalculated_nodes) if records else []
    affected_studios: list[StudioLiteral] = list(
        dict.fromkeys(studio_for_node(node) for node in dirty_nodes)
    )
    return {
        "trigger_node": trigger_node,
        "trigger_studio": trigger_studio,
        "dirty_nodes": dirty_nodes,
        "affected_studios": affected_studios,
        "recalculated_nodes": recalculated_nodes,
        "records": records,
    }
