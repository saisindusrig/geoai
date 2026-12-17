"""Cross-Discipline Engineering Dependency DAG & Deterministic Mutation Propagation."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

from app.services.governance.models import DependencyImpactRecord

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
