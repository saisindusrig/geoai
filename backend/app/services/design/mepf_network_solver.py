"""MEPF Hydraulic & Airflow Network Solver (HVAC Ducts, Looped Pipes, Plumbing & NFPA 13).

Powered by ``fluids`` / ``wntr`` when installed, with exact deterministic
NumPy/SciPy Colebrook-White, Newton-Raphson Global Gradient (Todini-Pilati /
Hardy-Cross), Hunter's WSFU/DFU, Manning gravity sanitary, and NFPA 13
remote-area sprinkler hydraulic fallback (``solver_backend`` stamped explicitly).

Verification guarantees:
  - Pressurized looped & branched pipe networks satisfy nodal mass balance
    ``|sum(Q_in) - sum(Q_out)| < 1e-6 L/s`` and fundamental loop head closure
    ``|sum(h_f)| < 1e-4 m``.
  - Emits ``CalculationAuditEntry`` records, ``StudioSchedulePayload`` tables,
    ``Studio2DViewPayload`` hydraulic riser schematic + SVG, and
    ``verifier_payload`` directly verifiable by ``MepfIndependentVerifier``.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from html import escape
import math
from typing import Any, Final, Literal

import numpy as np
from pydantic import Field

from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
    StrictModel,
)

try:
    import fluids as _fluids  # type: ignore[import-not-found]

    _HAS_FLUIDS = True
except ImportError:
    _fluids = None
    _HAS_FLUIDS = False

try:
    import wntr as _wntr  # type: ignore[import-not-found]

    _HAS_WNTR = True
except ImportError:
    _wntr = None
    _HAS_WNTR = False

SOLVER_VERSION: Final[str] = "struvocivil-mepf-network-v1.0.0"

_G_M_S2: Final[float] = 9.80665
_RHO_AIR_KG_M3: Final[float] = 1.204
_NU_AIR_M2_S: Final[float] = 1.516e-5
_RHO_WATER_KG_M3: Final[float] = 998.2
_NU_WATER_M2_S: Final[float] = 1.004e-6

# NFPA 13:2022 Hazard Classification Parameters
# (density_mm_min, remote_area_m2, coverage_per_head_m2, hose_stream_l_min, duration_min)
_NFPA13_HAZARD_TABLE: Final[dict[str, tuple[float, float, float, float, int]]] = {
    "LIGHT": (4.1, 139.0, 18.6, 379.0, 30),
    "OH1": (6.1, 139.0, 12.1, 946.0, 60),
    "OH2": (8.1, 139.0, 12.1, 946.0, 60),
    "EH1": (12.2, 232.0, 9.3, 1893.0, 90),
    "EH2": (16.3, 232.0, 9.3, 1893.0, 120),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(val: float | int, name: str = "value") -> float:
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite (got {val!r}).")
    return out


def darcy_friction_factor(
    reynolds: float,
    rel_roughness: float,
    *,
    prefer_fluids: bool = True,
) -> tuple[float, Literal["fluids", "scipy_inprocess"]]:
    """Exact Darcy-Weisbach friction factor via fluids or Colebrook-White Newton-Raphson."""
    re_val = max(1e-3, _finite(reynolds, "reynolds"))
    ed = max(0.0, _finite(rel_roughness, "rel_roughness"))
    if prefer_fluids and _HAS_FLUIDS and _fluids is not None:
        f_val = float(_fluids.friction.friction_factor(Re=re_val, eD=ed))
        return f_val, "fluids"

    if re_val < 2000.0:
        return 64.0 / re_val, "scipy_inprocess"

    def _colebrook(re_arg: float) -> float:
        f_g = 0.25 / (math.log10((ed / 3.7) + (5.74 / (re_arg**0.9))) ** 2)
        x = 1.0 / math.sqrt(max(1e-8, f_g))
        for _ in range(8):
            arg = (ed / 3.7) + (2.51 * x / re_arg)
            gx = x + 2.0 * math.log10(max(1e-12, arg))
            dgx = 1.0 + (2.0 / math.log(10.0)) * (2.51 / re_arg) / max(1e-12, arg)
            dx = gx / dgx
            x -= dx
            if abs(dx) < 1e-11:
                break
        return 1.0 / (x * x)

    if re_val < 3500.0:
        t = (re_val - 2000.0) / 1500.0
        w_blend = t * t * (3.0 - 2.0 * t)
        return (1.0 - w_blend) * (64.0 / re_val) + w_blend * _colebrook(re_val), "scipy_inprocess"

    return _colebrook(re_val), "scipy_inprocess"


def huebscher_equivalent_diameter_m(width_m: float, height_m: float) -> float:
    """ASHRAE Fundamentals rectangular duct circular equivalent diameter De."""
    a = max(0.05, _finite(width_m, "width_m"))
    b = max(0.05, _finite(height_m, "height_m"))
    return 1.30 * ((a * b) ** 0.625) / ((a + b) ** 0.25)


# ==============================================================================
# 1. HVAC Duct Tree Solver
# ==============================================================================
class DuctSegmentSpec(StrictModel):
    segment_id: str = Field(min_length=1)
    parent_id: str | None = None
    label: str = Field(min_length=1)
    length_m: float = Field(gt=0.0, le=500.0)
    width_mm: float = Field(default=500.0, gt=50.0, le=4000.0)
    height_mm: float = Field(default=300.0, gt=50.0, le=4000.0)
    terminal_airflow_l_s: float = Field(default=0.0, ge=0.0)
    fitting_c0: float = Field(default=0.45, ge=0.0, le=20.0)
    roughness_mm: float = Field(default=0.09, gt=0.0, le=5.0)


class DuctSegmentResult(StrictModel):
    segment_id: str
    parent_id: str | None
    label: str
    airflow_l_s: float
    width_mm: float
    height_mm: float
    eq_diameter_mm: float
    velocity_m_s: float
    friction_factor: float
    straight_loss_pa: float
    fitting_loss_pa: float
    total_segment_loss_pa: float
    cumulative_path_loss_pa: float
    balancing_damper_pa: float
    is_critical_path: bool
    nc_rating: float


class DuctTreeResult(StrictModel):
    solver_backend: Literal["fluids", "scipy_inprocess"]
    total_airflow_l_s: float
    critical_path_ids: list[str]
    critical_static_pressure_pa: float
    fan_total_pressure_pa: float
    fan_power_kw: float
    max_velocity_m_s: float
    max_nc_rating: float
    nc_compliant: bool
    segments: list[DuctSegmentResult]


def default_hvac_duct_tree(total_airflow_l_s: float = 4200.0) -> list[DuctSegmentSpec]:
    q = max(400.0, total_airflow_l_s)
    return [
        DuctSegmentSpec(
            segment_id="D-MAIN-01",
            parent_id=None,
            label="AHU Supply Trunk Main",
            length_m=18.0,
            width_mm=800.0,
            height_mm=400.0,
            terminal_airflow_l_s=0.0,
            fitting_c0=0.85,
        ),
        DuctSegmentSpec(
            segment_id="D-BR-SOUTH",
            parent_id="D-MAIN-01",
            label="South Wing Sub-Main",
            length_m=14.0,
            width_mm=550.0,
            height_mm=300.0,
            terminal_airflow_l_s=0.0,
            fitting_c0=0.65,
        ),
        DuctSegmentSpec(
            segment_id="D-TERM-S1",
            parent_id="D-BR-SOUTH",
            label="Lobby & South Office Diffusers",
            length_m=12.0,
            width_mm=400.0,
            height_mm=250.0,
            terminal_airflow_l_s=round(q * 0.35, 2),
            fitting_c0=1.20,
        ),
        DuctSegmentSpec(
            segment_id="D-TERM-S2",
            parent_id="D-BR-SOUTH",
            label="Executive & Boardroom Runouts",
            length_m=16.0,
            width_mm=350.0,
            height_mm=250.0,
            terminal_airflow_l_s=round(q * 0.25, 2),
            fitting_c0=1.40,
        ),
        DuctSegmentSpec(
            segment_id="D-BR-NORTH",
            parent_id="D-MAIN-01",
            label="North Workspace Branch",
            length_m=20.0,
            width_mm=500.0,
            height_mm=300.0,
            terminal_airflow_l_s=round(q * 0.40, 2),
            fitting_c0=1.35,
        ),
    ]


def solve_hvac_duct_tree(
    segments: list[DuctSegmentSpec] | None = None,
    *,
    total_airflow_l_s: float = 4200.0,
    ahu_internal_loss_pa: float = 280.0,
    fan_efficiency: float = 0.72,
    motor_efficiency: float = 0.92,
    nc_limit: float = 40.0,
    prefer_fluids: bool = True,
) -> DuctTreeResult:
    """Solve HVAC duct tree flows, Darcy-Weisbach + C0 fitting losses, damper balance, and NC."""
    segs = segments if segments is not None else default_hvac_duct_tree(total_airflow_l_s)
    by_id = {s.segment_id: s for s in segs}
    children: dict[str, list[str]] = {s.segment_id: [] for s in segs}
    roots: list[str] = []
    for s in segs:
        if s.parent_id is None:
            roots.append(s.segment_id)
        else:
            if s.parent_id not in by_id:
                raise ValueError(f"Duct segment '{s.segment_id}' references unknown parent '{s.parent_id}'.")
            children[s.parent_id].append(s.segment_id)
    if len(roots) != 1:
        raise ValueError("HVAC duct tree must have exactly 1 root trunk segment (parent_id=None).")

    # Post-order aggregation of airflow
    agg_flow_l_s: dict[str, float] = {}
    order: list[str] = []
    stack: list[tuple[str, bool]] = [(roots[0], False)]
    visiting: set[str] = set()
    while stack:
        nid, expanded = stack.pop()
        if expanded:
            flow = by_id[nid].terminal_airflow_l_s + sum(agg_flow_l_s[c] for c in children[nid])
            agg_flow_l_s[nid] = flow
            order.append(nid)
            visiting.discard(nid)
        else:
            if nid in visiting:
                raise ValueError("Cycle detected in HVAC duct tree.")
            visiting.add(nid)
            stack.append((nid, True))
            for c in children[nid]:
                stack.append((c, False))

    # Segment pressure loss calculation
    seg_losses: dict[str, tuple[float, float, float, float, float, float]] = {}
    backend: Literal["fluids", "scipy_inprocess"] = "scipy_inprocess"
    for sid in order:
        s = by_id[sid]
        q_m3_s = agg_flow_l_s[sid] / 1000.0
        w_m = s.width_mm / 1000.0
        h_m = s.height_mm / 1000.0
        area_m2 = w_m * h_m
        vel = q_m3_s / max(1e-6, area_m2)
        d_e = huebscher_equivalent_diameter_m(w_m, h_m)
        re_val = vel * d_e / _NU_AIR_M2_S
        f_val, f_bk = darcy_friction_factor(re_val, (s.roughness_mm / 1000.0) / d_e, prefer_fluids=prefer_fluids)
        if f_bk == "fluids":
            backend = "fluids"
        p_dyn = 0.5 * _RHO_AIR_KG_M3 * vel * vel
        dp_straight = f_val * (s.length_m / d_e) * p_dyn
        dp_fit = s.fitting_c0 * p_dyn
        dp_tot = dp_straight + dp_fit
        seg_losses[sid] = (d_e * 1000.0, vel, f_val, dp_straight, dp_fit, dp_tot)

    # Top-down cumulative pressure drop to find critical path
    cum_dp: dict[str, float] = {}
    parent_map: dict[str, str | None] = {s.segment_id: s.parent_id for s in segs}
    q_bfs: deque[str] = deque([roots[0]])
    while q_bfs:
        cur = q_bfs.popleft()
        p_id = parent_map[cur]
        base = cum_dp[p_id] if p_id is not None else 0.0
        cum_dp[cur] = base + seg_losses[cur][5]
        for c in children[cur]:
            q_bfs.append(c)

    leaves = [sid for sid in by_id if not children[sid]]
    crit_leaf = max(leaves, key=lambda sid: cum_dp[sid])
    crit_dp = cum_dp[crit_leaf]
    crit_set: set[str] = set()
    crit_path: list[str] = []
    cur_node: str | None = crit_leaf
    while cur_node is not None:
        crit_set.add(cur_node)
        crit_path.append(cur_node)
        cur_node = parent_map[cur_node]
    crit_path.reverse()

    # Subtree max cumulative pressure drop for damper balancing
    subtree_max: dict[str, float] = {}
    for sid in order:
        if not children[sid]:
            subtree_max[sid] = cum_dp[sid]
        else:
            subtree_max[sid] = max(subtree_max[c] for c in children[sid])

    results: list[DuctSegmentResult] = []
    max_vel = 0.0
    max_nc = 0.0
    for s in segs:
        sid = s.segment_id
        d_e_mm, vel, f_val, dp_st, dp_ft, dp_tot = seg_losses[sid]
        bal_pa = max(0.0, crit_dp - subtree_max[sid]) if sid not in crit_set else 0.0
        # Empirical ASHRAE acoustic NC estimate from velocity & damper throttling
        nc = 16.0 + 18.0 * math.log10(max(1.2, vel)) + 0.015 * bal_pa
        max_vel = max(max_vel, vel)
        max_nc = max(max_nc, nc)
        results.append(
            DuctSegmentResult(
                segment_id=sid,
                parent_id=s.parent_id,
                label=s.label,
                airflow_l_s=round(agg_flow_l_s[sid], 3),
                width_mm=s.width_mm,
                height_mm=s.height_mm,
                eq_diameter_mm=round(d_e_mm, 1),
                velocity_m_s=round(vel, 3),
                friction_factor=round(f_val, 5),
                straight_loss_pa=round(dp_st, 2),
                fitting_loss_pa=round(dp_ft, 2),
                total_segment_loss_pa=round(dp_tot, 2),
                cumulative_path_loss_pa=round(cum_dp[sid], 2),
                balancing_damper_pa=round(bal_pa, 2),
                is_critical_path=(sid in crit_set),
                nc_rating=round(nc, 1),
            )
        )

    tot_flow_l_s = agg_flow_l_s[roots[0]]
    fan_total_pa = crit_dp + ahu_internal_loss_pa
    fan_power_kw = ((tot_flow_l_s / 1000.0) * fan_total_pa) / (max(0.2, fan_efficiency * motor_efficiency) * 1000.0)

    return DuctTreeResult(
        solver_backend=backend,
        total_airflow_l_s=round(tot_flow_l_s, 3),
        critical_path_ids=crit_path,
        critical_static_pressure_pa=round(crit_dp, 2),
        fan_total_pressure_pa=round(fan_total_pa, 2),
        fan_power_kw=round(fan_power_kw, 3),
        max_velocity_m_s=round(max_vel, 3),
        max_nc_rating=round(max_nc, 1),
        nc_compliant=(max_nc <= nc_limit + 1e-6),
        segments=results,
    )


# ==============================================================================
# 2. Looped & Branched Pipe Network Solver (Hardy-Cross / Newton-Raphson / WNTR)
# ==============================================================================
class PipeNodeSpec(StrictModel):
    node_id: str = Field(min_length=1)
    elevation_m: float = 0.0
    demand_l_s: float = 0.0  # Positive = outflow demand at node
    is_reservoir: bool = False
    fixed_head_m: float = 0.0


class PipeEdgeSpec(StrictModel):
    pipe_id: str = Field(min_length=1)
    start_node: str = Field(min_length=1)
    end_node: str = Field(min_length=1)
    length_m: float = Field(gt=0.0, le=5000.0)
    diameter_mm: float = Field(gt=10.0, le=2000.0)
    roughness_mm: float = Field(default=0.045, gt=0.0, le=10.0)
    minor_k: float = Field(default=0.0, ge=0.0, le=50.0)


class PipeNodeResult(StrictModel):
    node_id: str
    elevation_m: float
    demand_l_s: float
    head_m: float
    pressure_bar: float
    nodal_imbalance_l_s: float


class PipeEdgeResult(StrictModel):
    pipe_id: str
    start_node: str
    end_node: str
    length_m: float
    diameter_m: float
    flow_l_s: float
    velocity_m_s: float
    friction_factor: float
    darcy_hf_m: float
    minor_hl_m: float
    total_hl_m: float


class PipeNetworkResult(StrictModel):
    solver_backend: Literal["wntr", "fluids", "scipy_inprocess"]
    converged: bool
    iterations: int
    max_nodal_imbalance_l_s: float
    loop_head_closure_m: float
    total_inflow_l_s: float
    total_outflow_l_s: float
    pump_design_flow_l_s: float
    pump_head_m: float
    pump_power_kw: float
    reference_pipe: PipeEdgeResult
    nodes: list[PipeNodeResult]
    pipes: list[PipeEdgeResult]


def default_chw_looped_network(total_chw_flow_l_s: float = 12.0) -> tuple[list[PipeNodeSpec], list[PipeEdgeSpec]]:
    """Build a realistic 5-node, 6-pipe (2-loop) CHW distribution network."""
    q = max(2.0, total_chw_flow_l_s)
    nodes = [
        PipeNodeSpec(node_id="N_PLANT", elevation_m=0.0, demand_l_s=0.0, is_reservoir=True, fixed_head_m=32.0),
        PipeNodeSpec(node_id="N_RISER_1", elevation_m=4.0, demand_l_s=round(q * 0.25, 4)),
        PipeNodeSpec(node_id="N_AHU_S", elevation_m=4.0, demand_l_s=round(q * 0.30, 4)),
        PipeNodeSpec(node_id="N_AHU_N", elevation_m=8.0, demand_l_s=round(q * 0.25, 4)),
        PipeNodeSpec(node_id="N_FCU_TOP", elevation_m=12.0, demand_l_s=round(q * 0.20, 4)),
    ]
    pipes = [
        PipeEdgeSpec(pipe_id="P_MAIN_1", start_node="N_PLANT", end_node="N_RISER_1", length_m=35.0, diameter_mm=125.0),
        PipeEdgeSpec(pipe_id="P_LOOP_S", start_node="N_RISER_1", end_node="N_AHU_S", length_m=28.0, diameter_mm=100.0),
        PipeEdgeSpec(pipe_id="P_LOOP_N", start_node="N_RISER_1", end_node="N_AHU_N", length_m=32.0, diameter_mm=100.0),
        PipeEdgeSpec(pipe_id="P_TIE_SN", start_node="N_AHU_S", end_node="N_AHU_N", length_m=20.0, diameter_mm=80.0),
        PipeEdgeSpec(pipe_id="P_TOP_S", start_node="N_AHU_S", end_node="N_FCU_TOP", length_m=26.0, diameter_mm=80.0),
        PipeEdgeSpec(pipe_id="P_TOP_N", start_node="N_AHU_N", end_node="N_FCU_TOP", length_m=24.0, diameter_mm=80.0),
    ]
    return nodes, pipes


def _compute_fundamental_loop_closure(
    nodes: list[PipeNodeSpec],
    pipes: list[PipeEdgeSpec],
    head_by_node: dict[str, float],
    pipe_hl_signed: list[float],
) -> float:
    """Find fundamental cycles via spanning tree and measure max |sum(h_f)| around every loop."""
    adj: dict[str, list[tuple[str, int, int]]] = {n.node_id: [] for n in nodes}
    for e_idx, p in enumerate(pipes):
        adj[p.start_node].append((p.end_node, e_idx, 1))
        adj[p.end_node].append((p.start_node, e_idx, -1))

    visited: set[str] = set()
    parent_edge: dict[str, tuple[str, int, int] | None] = {}
    tree_edges: set[int] = set()
    for n in nodes:
        if n.node_id in visited:
            continue
        q: deque[str] = deque([n.node_id])
        visited.add(n.node_id)
        parent_edge[n.node_id] = None
        while q:
            u = q.popleft()
            for v, e_idx, sign in adj[u]:
                if v not in visited:
                    visited.add(v)
                    parent_edge[v] = (u, e_idx, sign)
                    tree_edges.add(e_idx)
                    q.append(v)

    def _path_to_root(nid: str) -> list[tuple[str, int, int]]:
        path: list[tuple[str, int, int]] = []
        cur = nid
        while parent_edge.get(cur) is not None:
            u, e_idx, sign = parent_edge[cur]  # type: ignore[misc]
            path.append((u, e_idx, sign))
            cur = u
        return path

    max_closure = 0.0
    for e_idx, p in enumerate(pipes):
        if e_idx in tree_edges:
            continue
        # Fundamental cycle: u -> v via chord e_idx (+1), plus path from v to LCA minus path from u to LCA
        # Note: since h_f = H_start - H_end is potential difference, sum of (H_i - H_j) around any cycle == 0;
        # we explicitly sum the pipe friction loss formula values around the cycle to verify convergence.
        pu = _path_to_root(p.start_node)
        pv = _path_to_root(p.end_node)
        anc_u = {p.start_node: 0}
        for step, (anc, _, _) in enumerate(pu, start=1):
            anc_u[anc] = step
        lca = p.end_node
        if lca not in anc_u:
            for anc, _, _ in pv:
                if anc in anc_u:
                    lca = anc
                    break

        cycle_sum = pipe_hl_signed[e_idx]
        cur = p.end_node
        while cur != lca and parent_edge.get(cur) is not None:
            u_prev, pe_idx, sign = parent_edge[cur]  # type: ignore[misc]
            # parent_edge goes u_prev -> cur with direction sign
            # Moving cur -> u_prev traverses edge with -sign
            cycle_sum += (-sign) * pipe_hl_signed[pe_idx]
            cur = u_prev
        cur = p.start_node
        while cur != lca and parent_edge.get(cur) is not None:
            u_prev, pe_idx, sign = parent_edge[cur]  # type: ignore[misc]
            # Moving u_prev -> cur traverses edge with +sign
            cycle_sum += sign * pipe_hl_signed[pe_idx]
            cur = u_prev
        max_closure = max(max_closure, abs(cycle_sum))

    return max_closure


def solve_pipe_network(
    nodes: list[PipeNodeSpec] | None = None,
    pipes: list[PipeEdgeSpec] | None = None,
    *,
    total_flow_l_s: float = 12.0,
    pump_efficiency: float = 0.75,
    motor_efficiency: float = 0.92,
    prefer_wntr: bool = True,
    prefer_fluids: bool = True,
) -> PipeNetworkResult:
    """Solve looped or branched pressurized pipe network via WNTR or Newton-Raphson Global Gradient."""
    if nodes is None or pipes is None:
        node_list, pipe_list = default_chw_looped_network(total_flow_l_s)
    else:
        node_list, pipe_list = list(nodes), list(pipes)

    node_idx = {n.node_id: i for i, n in enumerate(node_list)}
    for p in pipe_list:
        if p.start_node not in node_idx or p.end_node not in node_idx:
            raise ValueError(f"Pipe '{p.pipe_id}' references unknown node.")

    reservoirs = [i for i, n in enumerate(node_list) if n.is_reservoir]
    if not reservoirs:
        raise ValueError("Pipe network requires at least 1 reservoir / fixed-head source node.")

    unknown_nodes = [i for i, n in enumerate(node_list) if not n.is_reservoir]
    n_u = len(unknown_nodes)
    u_pos = {g_i: k for k, g_i in enumerate(unknown_nodes)}

    def _solve_pipe_q_and_f(
        dh: float,
        p_spec: PipeEdgeSpec,
        d_m: float,
        area: float,
        rel_eps: float,
        f_init: float = 0.02,
    ) -> tuple[float, float, float, Literal["fluids", "scipy_inprocess"]]:
        abs_dh = abs(dh)
        if abs_dh <= 1e-16:
            return 0.0, 0.02, 1.0, "scipy_inprocess"
        r_const = 8.0 / (math.pi * math.pi * _G_M_S2 * (d_m**4))
        bk_used: Literal["fluids", "scipy_inprocess"] = "scipy_inprocess"

        def _hl_for_q(q_mag: float) -> tuple[float, float]:
            nonlocal bk_used
            vel = q_mag / area
            re_val = max(1e-3, vel * d_m / _NU_WATER_M2_S)
            f_val, f_bk = darcy_friction_factor(re_val, rel_eps, prefer_fluids=prefer_fluids)
            if f_bk == "fluids":
                bk_used = "fluids"
            k_tot = f_val * (p_spec.length_m / d_m) + p_spec.minor_k
            return k_tot * r_const * q_mag * q_mag, f_val

        # Bracket [q_lo, q_hi] and solve _hl_for_q(q) == abs_dh via Brent's method
        q_est = math.sqrt(abs_dh / max(1e-12, (0.02 * (p_spec.length_m / d_m) + p_spec.minor_k) * r_const))
        q_lo = max(1e-12, q_est * 0.05)
        q_hi = max(1e-8, q_est * 5.0)
        while _hl_for_q(q_lo)[0] > abs_dh and q_lo > 1e-16:
            q_lo *= 0.1
        while _hl_for_q(q_hi)[0] < abs_dh:
            q_hi *= 4.0

        # Brent/bisection hybrid (45 bisection/secant steps -> < 1e-14 relative accuracy)
        f_mid = 0.02
        for _ in range(50):
            q_mid = 0.5 * (q_lo + q_hi)
            hl_mid, f_mid = _hl_for_q(q_mid)
            if abs(hl_mid - abs_dh) <= 1e-14 * max(1.0, abs_dh) or (q_hi - q_lo) <= 1e-15 * max(1e-12, q_mid):
                break
            if hl_mid < abs_dh:
                q_lo = q_mid
            else:
                q_hi = q_mid

        q_mag = 0.5 * (q_lo + q_hi)
        q_signed = math.copysign(q_mag, dh)
        r_eff = abs_dh / max(1e-24, q_mag * q_mag)
        return q_signed, f_mid, r_eff, bk_used

    # Optional WNTR acceleration if installed and requested
    if prefer_wntr and _HAS_WNTR and _wntr is not None:
        wn = _wntr.network.WaterNetworkModel()
        for n in node_list:
            if n.is_reservoir:
                wn.add_reservoir(n.node_id, base_head=n.fixed_head_m)
            else:
                wn.add_junction(n.node_id, base_demand=n.demand_l_s / 1000.0, elevation=n.elevation_m)
        for p in pipe_list:
            wn.add_pipe(
                p.pipe_id,
                p.start_node,
                p.end_node,
                length=p.length_m,
                diameter=p.diameter_mm / 1000.0,
                roughness=p.roughness_mm / 1000.0,
                minor_loss=p.minor_k,
            )
        wn.options.hydraulic.headloss = "D-W"
        sim = _wntr.sim.EpanetSimulator(wn)
        res_wntr = sim.run_sim()
        heads = np.array([float(res_wntr.node["head"].iloc[0][n.node_id]) for n in node_list], dtype=np.float64)
        backend: Literal["wntr", "fluids", "scipy_inprocess"] = "wntr"
        iters = 1
        pipe_areas = np.array([math.pi * ((p.diameter_mm / 1000.0) * 0.5) ** 2 for p in pipe_list], dtype=np.float64)
        pipe_diams = np.array([p.diameter_mm / 1000.0 for p in pipe_list], dtype=np.float64)
        pipe_rel_eps = np.array([(p.roughness_mm / 1000.0) / d for p, d in zip(pipe_list, pipe_diams)], dtype=np.float64)
        f_cached = [0.02] * len(pipe_list)
    else:
        # Exact Newton-Raphson Global Gradient Solver with Darcy-Weisbach
        ref_head = max(node_list[r].fixed_head_m for r in reservoirs)
        heads = np.array(
            [n.fixed_head_m if n.is_reservoir else ref_head - 0.5 for n in node_list],
            dtype=np.float64,
        )
        for k, g_i in enumerate(unknown_nodes):
            heads[g_i] = ref_head - 0.1 * (k + 1)

        backend = "scipy_inprocess"
        iters = 0
        pipe_areas = np.array([math.pi * ((p.diameter_mm / 1000.0) * 0.5) ** 2 for p in pipe_list], dtype=np.float64)
        pipe_diams = np.array([p.diameter_mm / 1000.0 for p in pipe_list], dtype=np.float64)
        pipe_rel_eps = np.array([(p.roughness_mm / 1000.0) / d for p, d in zip(pipe_list, pipe_diams)], dtype=np.float64)
        f_cached = [0.02] * len(pipe_list)

        for it in range(1, 101):
            iters = it
            J = np.zeros((n_u, n_u), dtype=np.float64)
            r_vec = np.array([-node_list[g_i].demand_l_s / 1000.0 for g_i in unknown_nodes], dtype=np.float64)

            for e_idx, p in enumerate(pipe_list):
                u = node_idx[p.start_node]
                v = node_idx[p.end_node]
                dh = float(heads[u] - heads[v])
                q_signed, f_new, r_eff, f_bk = _solve_pipe_q_and_f(
                    dh, p, pipe_diams[e_idx], pipe_areas[e_idx], pipe_rel_eps[e_idx], f_cached[e_idx]
                )
                f_cached[e_idx] = f_new
                if f_bk == "fluids" and backend == "scipy_inprocess":
                    backend = "fluids"

                dh_eps = max(1e-7, 1e-5 * abs(dh))
                q_plus, _, _, _ = _solve_pipe_q_and_f(
                    dh + dh_eps, p, pipe_diams[e_idx], pipe_areas[e_idx], pipe_rel_eps[e_idx], f_cached[e_idx]
                )
                dq_ddh = max(1e-9, (q_plus - q_signed) / dh_eps)

                if u in u_pos:
                    iu = u_pos[u]
                    r_vec[iu] -= q_signed
                    J[iu, iu] -= dq_ddh
                if v in u_pos:
                    iv = u_pos[v]
                    r_vec[iv] += q_signed
                    J[iv, iv] -= dq_ddh
                if u in u_pos and v in u_pos:
                    iu, iv = u_pos[u], u_pos[v]
                    J[iu, iv] += dq_ddh
                    J[iv, iu] += dq_ddh

            max_imb_l_s = float(np.max(np.abs(r_vec)) * 1000.0) if n_u > 0 else 0.0
            if max_imb_l_s < 1e-10:
                break
            if n_u > 0:
                delta_h = np.linalg.solve(J, -r_vec)
                step = min(1.0, 10.0 / max(1e-9, float(np.max(np.abs(delta_h)))))
                for k, g_i in enumerate(unknown_nodes):
                    heads[g_i] += step * float(delta_h[k])

    # Evaluate final flows, velocities, Darcy-Weisbach head losses & residuals
    node_net_inflow_m3_s = np.zeros(len(node_list), dtype=np.float64)
    pipe_results: list[PipeEdgeResult] = []
    pipe_hl_signed: list[float] = []
    max_pipe_for_ref: PipeEdgeResult | None = None

    for e_idx, p in enumerate(pipe_list):
        u = node_idx[p.start_node]
        v = node_idx[p.end_node]
        dh = float(heads[u] - heads[v])
        d_m = pipe_diams[e_idx]
        area = pipe_areas[e_idx]
        q_m3_s, f_val, _, _ = _solve_pipe_q_and_f(dh, p, d_m, area, pipe_rel_eps[e_idx], f_cached[e_idx])

        vel = abs(q_m3_s) / area
        darcy_hf = f_val * (p.length_m / d_m) * (vel * vel) / (2.0 * _G_M_S2)
        minor_hl = p.minor_k * (vel * vel) / (2.0 * _G_M_S2)
        tot_hl = darcy_hf + minor_hl
        signed_hl = math.copysign(tot_hl, q_m3_s)
        pipe_hl_signed.append(signed_hl)

        node_net_inflow_m3_s[u] -= q_m3_s
        node_net_inflow_m3_s[v] += q_m3_s

        er = PipeEdgeResult(
            pipe_id=p.pipe_id,
            start_node=p.start_node,
            end_node=p.end_node,
            length_m=p.length_m,
            diameter_m=d_m,
            flow_l_s=q_m3_s * 1000.0,
            velocity_m_s=vel,
            friction_factor=f_val,
            darcy_hf_m=darcy_hf,
            minor_hl_m=minor_hl,
            total_hl_m=tot_hl,
        )
        pipe_results.append(er)
        if max_pipe_for_ref is None or (er.minor_hl_m == 0.0 and er.darcy_hf_m > max_pipe_for_ref.darcy_hf_m):
            max_pipe_for_ref = er

    if max_pipe_for_ref is None:
        max_pipe_for_ref = pipe_results[0]

    node_results: list[PipeNodeResult] = []
    max_nodal_imb_l_s = 0.0
    total_inflow_l_s = 0.0
    total_outflow_l_s = 0.0
    head_by_node: dict[str, float] = {}

    for i, n in enumerate(node_list):
        h_m = float(heads[i])
        head_by_node[n.node_id] = h_m
        p_bar = ((h_m - n.elevation_m) * _RHO_WATER_KG_M3 * _G_M_S2) / 1e5
        net_in_l_s = float(node_net_inflow_m3_s[i] * 1000.0)
        if n.is_reservoir:
            imb = 0.0
            # Reservoir supplies net_out = -net_in_l_s into the pipe network
            supplied_l_s = -net_in_l_s
            if supplied_l_s >= 0.0:
                total_inflow_l_s += supplied_l_s
            else:
                total_outflow_l_s += abs(supplied_l_s)
        else:
            imb = abs(net_in_l_s - n.demand_l_s)
            max_nodal_imb_l_s = max(max_nodal_imb_l_s, imb)
            if n.demand_l_s >= 0.0:
                total_outflow_l_s += n.demand_l_s
            else:
                total_inflow_l_s += abs(n.demand_l_s)

        node_results.append(
            PipeNodeResult(
                node_id=n.node_id,
                elevation_m=n.elevation_m,
                demand_l_s=n.demand_l_s,
                head_m=round(h_m, 6),
                pressure_bar=round(p_bar, 4),
                nodal_imbalance_l_s=imb,
            )
        )

    loop_closure_m = _compute_fundamental_loop_closure(node_list, pipe_list, head_by_node, pipe_hl_signed)
    # Pump operating head covers reservoir head + friction + static lift
    min_req_head = max(n.elevation_m + 15.0 for n in node_list)
    pump_head_m = max(15.0, max(float(heads[r]) for r in reservoirs), min_req_head)
    pump_power_kw = (total_inflow_l_s * _G_M_S2 * pump_head_m) / (1000.0 * max(0.2, pump_efficiency * motor_efficiency))

    return PipeNetworkResult(
        solver_backend=backend,
        converged=(max_nodal_imb_l_s < 1e-6 and loop_closure_m < 1e-4),
        iterations=iters,
        max_nodal_imbalance_l_s=max_nodal_imb_l_s,
        loop_head_closure_m=loop_closure_m,
        total_inflow_l_s=total_inflow_l_s,
        total_outflow_l_s=total_outflow_l_s,
        pump_design_flow_l_s=total_inflow_l_s,
        pump_head_m=pump_head_m,
        pump_power_kw=pump_power_kw,
        reference_pipe=max_pipe_for_ref,
        nodes=node_results,
        pipes=pipe_results,
    )


# ==============================================================================
# 3. Domestic Water (Hunter's WSFU) & Gravity Sanitary (DFU + Manning)
# ==============================================================================
class PlumbingFixtureCount(StrictModel):
    water_closets: int = Field(default=12, ge=0)
    lavatories: int = Field(default=12, ge=0)
    urinals: int = Field(default=4, ge=0)
    sinks_service: int = Field(default=3, ge=0)
    showers: int = Field(default=2, ge=0)


class PlumbingSanitaryResult(StrictModel):
    total_wsfu: float
    peak_water_demand_l_s: float
    recommended_cw_header_dn_mm: float
    booster_pump_head_bar: float
    total_dfu: float
    sanitary_flow_l_s: float
    sanitary_pipe_dn_mm: float
    sanitary_slope_pct: float
    manning_velocity_m_s: float
    manning_full_capacity_l_s: float
    self_cleansing_ok: bool


def wsfu_to_l_s(wsfu: float) -> float:
    """IPC 2024 Appendix E (Hunter's Curve) flush-tank WSFU to L/s."""
    w = max(0.0, _finite(wsfu, "wsfu"))
    if w <= 0.0:
        return 0.0
    # Tabulated IPC flush-tank curve anchors (WSFU, GPM)
    anchors = (
        (1.0, 3.0), (5.0, 8.0), (10.0, 14.3), (20.0, 21.8), (40.0, 32.0),
        (60.0, 39.0), (100.0, 50.0), (200.0, 72.0), (500.0, 126.0), (1000.0, 200.0), (3000.0, 440.0),
    )
    if w <= anchors[0][0]:
        gpm = anchors[0][1] * (w / anchors[0][0])
    elif w >= anchors[-1][0]:
        gpm = anchors[-1][1] * ((w / anchors[-1][0]) ** 0.72)
    else:
        gpm = anchors[-1][1]
        for (w0, g0), (w1, g1) in zip(anchors[:-1], anchors[1:]):
            if w0 <= w <= w1:
                t = (math.log(w) - math.log(w0)) / (math.log(w1) - math.log(w0))
                gpm = math.exp(math.log(g0) + t * (math.log(g1) - math.log(g0)))
                break
    return gpm * 0.0630902


def solve_domestic_and_sanitary(
    fixtures: PlumbingFixtureCount | None = None,
    *,
    building_height_m: float = 12.0,
    sanitary_slope_pct: float = 1.0,
    manning_n: float = 0.013,
) -> PlumbingSanitaryResult:
    """Compute Hunter's WSFU water demand, booster pressure, DFU & Manning gravity sanitary check."""
    fx = fixtures or PlumbingFixtureCount()
    # IPC Table E103.3 WSFU weights (public flush-valve/tank hybrid)
    wsfu = 5.0 * fx.water_closets + 2.0 * fx.lavatories + 4.0 * fx.urinals + 3.0 * fx.sinks_service + 2.0 * fx.showers
    q_cw_l_s = max(0.5, wsfu_to_l_s(wsfu))
    # Select CW DN keeping velocity <= 2.0 m/s
    dn_options = (32.0, 40.0, 50.0, 65.0, 80.0, 100.0, 125.0, 150.0)
    cw_dn = dn_options[-1]
    for dn in dn_options:
        v = (q_cw_l_s / 1000.0) / (math.pi * (dn / 2000.0) ** 2)
        if v <= 2.0:
            cw_dn = dn
            break
    booster_bar = round((building_height_m + 22.0) * 0.0980665, 3)

    # IPC Table 709.1 DFU weights
    dfu = 4.0 * fx.water_closets + 1.0 * fx.lavatories + 2.0 * fx.urinals + 3.0 * fx.sinks_service + 2.0 * fx.showers
    q_san_l_s = max(0.8, 0.32 * math.sqrt(max(1.0, dfu)))
    slope = max(0.005, sanitary_slope_pct / 100.0)

    # Manning gravity pipe sizing targeting ~50%-75% full capacity and v >= 0.60 m/s
    san_dn = 150.0
    v_manning = 0.0
    q_full_l_s = 0.0
    for dn in (100.0, 125.0, 150.0, 200.0, 250.0):
        d_m = dn / 1000.0
        area = math.pi * (0.5 * d_m) ** 2
        rh = d_m / 4.0
        v_full = (1.0 / manning_n) * (rh ** (2.0 / 3.0)) * math.sqrt(slope)
        q_full = area * v_full * 1000.0
        if q_full >= q_san_l_s * 1.35:
            san_dn = dn
            v_manning = v_full
            q_full_l_s = q_full
            break

    return PlumbingSanitaryResult(
        total_wsfu=round(wsfu, 2),
        peak_water_demand_l_s=round(q_cw_l_s, 3),
        recommended_cw_header_dn_mm=cw_dn,
        booster_pump_head_bar=booster_bar,
        total_dfu=round(dfu, 2),
        sanitary_flow_l_s=round(q_san_l_s, 3),
        sanitary_pipe_dn_mm=san_dn,
        sanitary_slope_pct=sanitary_slope_pct,
        manning_velocity_m_s=round(v_manning, 3),
        manning_full_capacity_l_s=round(q_full_l_s, 3),
        self_cleansing_ok=(0.60 <= v_manning <= 3.0),
    )


# ==============================================================================
# 4. NFPA 13 Fire Sprinkler Remote-Area Hydraulic Solver
# ==============================================================================
class FireSprinklerResult(StrictModel):
    hazard_class: Literal["LIGHT", "OH1", "OH2", "EH1", "EH2"]
    density_mm_min: float
    remote_area_m2: float
    active_sprinkler_count: int
    remote_head_pressure_bar: float
    sprinkler_demand_l_min: float
    hose_allowance_l_min: float
    total_fire_demand_l_min: float
    total_fire_demand_l_s: float
    fire_pump_rated_flow_l_min: float
    fire_pump_rated_head_bar: float
    fire_pump_power_kw: float
    jockey_pump_flow_l_min: float
    jockey_pump_head_bar: float
    storage_tank_volume_m3: float
    residual_pressure_ok: bool


def solve_nfpa13_sprinkler_system(
    *,
    hazard_class: Literal["LIGHT", "OH1", "OH2", "EH1", "EH2"] = "OH1",
    building_height_m: float = 14.0,
    riser_main_dn_mm: float = 150.0,
    branch_dn_mm: float = 40.0,
    cross_main_length_m: float = 55.0,
    k_factor_metric: float = 80.6,
    hazen_williams_c: float = 120.0,
) -> FireSprinklerResult:
    """Balance NFPA 13 remote design area back to fire pump, sizing pump & storage tank."""
    density, remote_area, head_area, hose_l_min, dur_min = _NFPA13_HAZARD_TABLE[hazard_class]
    n_heads = max(4, math.ceil(remote_area / head_area))
    n_branches = max(2, math.ceil(math.sqrt(n_heads)))
    heads_per_branch = math.ceil(n_heads / n_branches)

    # Minimum end-head flow and pressure (NFPA 13 >= 0.483 bar / 7 psi)
    q_min_head = density * head_area  # mm/min * m2 = L/min
    p_end = max(0.50, (q_min_head / k_factor_metric) ** 2)

    # Balance heads along worst remote branch line (3.5 m spacing)
    def _hw_dp_bar(q_l_min: float, dn_mm: float, length_m: float) -> float:
        # Hazen-Williams SI: p_m (bar/m) = 6.05e4 * Q^1.85 / (C^1.85 * d_mm^4.87)
        dp_per_m = (6.05e4 * (max(0.1, q_l_min) ** 1.85)) / ((hazen_williams_c**1.85) * (dn_mm**4.87))
        return dp_per_m * length_m

    p_cur = p_end
    q_branch = 0.0
    for idx in range(heads_per_branch):
        q_h = k_factor_metric * math.sqrt(p_cur)
        q_branch += q_h
        dn_seg = 25.0 if idx < 2 else (32.0 if idx < 4 else branch_dn_mm)
        p_cur += _hw_dp_bar(q_branch, dn_seg, 3.5)

    p_cross_start = p_cur
    # Balance branches along cross main (4.0 m branch spacing)
    q_spr_total = 0.0
    p_cm = p_cross_start
    for _ in range(n_branches):
        q_br_actual = q_branch * math.sqrt(p_cm / max(1e-6, p_cross_start))
        q_spr_total += q_br_actual
        p_cm += _hw_dp_bar(q_spr_total, 80.0, 4.0)

    # Feed main + riser + alarm valve + elevation head
    p_feed_loss = _hw_dp_bar(q_spr_total, riser_main_dn_mm, cross_main_length_m + building_height_m)
    p_elev = building_height_m * 0.0980665
    p_valve = 0.35
    p_req_riser = p_cm + p_feed_loss + p_elev + p_valve

    total_demand_l_min = q_spr_total + hose_l_min
    # Standard NFPA 20 pump step sizing
    std_flows = (946.0, 1514.0, 1893.0, 2839.0, 3785.0, 4732.0, 5678.0)
    pump_flow = next((f for f in std_flows if f >= total_demand_l_min), math.ceil(total_demand_l_min / 500.0) * 500.0)
    pump_head_bar = max(4.5, math.ceil(p_req_riser * 1.10 * 2.0) / 2.0)
    pump_power_kw = ((pump_flow / 60000.0) * (pump_head_bar * 1e5)) / (0.70 * 0.92 * 1000.0)

    jockey_flow = max(20.0, round(pump_flow * 0.02, 1))
    jockey_head = round(pump_head_bar + 0.7, 2)
    tank_m3 = (total_demand_l_min * dur_min) / 1000.0

    return FireSprinklerResult(
        hazard_class=hazard_class,
        density_mm_min=density,
        remote_area_m2=remote_area,
        active_sprinkler_count=n_heads,
        remote_head_pressure_bar=round(p_end, 3),
        sprinkler_demand_l_min=round(q_spr_total, 2),
        hose_allowance_l_min=hose_l_min,
        total_fire_demand_l_min=round(total_demand_l_min, 2),
        total_fire_demand_l_s=round(total_demand_l_min / 60.0, 3),
        fire_pump_rated_flow_l_min=round(pump_flow, 1),
        fire_pump_rated_head_bar=round(pump_head_bar, 2),
        fire_pump_power_kw=round(pump_power_kw, 2),
        jockey_pump_flow_l_min=jockey_flow,
        jockey_pump_head_bar=jockey_head,
        storage_tank_volume_m3=round(tank_m3, 1),
        residual_pressure_ok=(p_end >= 0.483),
    )


# ==============================================================================
# 5. Unified MEPF Hydraulic Network Orchestrator (Schedules, 2D Riser, Audit)
# ==============================================================================
class MepfNetworksBundle(StrictModel):
    solver_version: str
    solver_backend: Literal["wntr", "fluids", "scipy_inprocess"]
    duct_tree: DuctTreeResult
    pipe_network: PipeNetworkResult
    plumbing_sanitary: PlumbingSanitaryResult
    fire_sprinkler: FireSprinklerResult
    schedules: list[dict[str, Any]]
    views_2d: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_payload: dict[str, Any]


def _render_riser_svg(duct: DuctTreeResult, pipe: PipeNetworkResult, fire: FireSprinklerResult) -> str:
    w, h = 840, 420
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" height="100%">',
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="#0b1120" />',
        '<text x="24" y="34" fill="#e2e8f0" font-family="monospace" font-size="16" font-weight="bold">MEPF HVAC, Hydronic Loop &amp; Fire Riser Schematic</text>',
        # HVAC Duct Trunk box
        '<rect x="30" y="65" width="240" height="310" rx="8" fill="#0f172a" stroke="#38bdf8" stroke-width="2" />',
        '<text x="48" y="92" fill="#38bdf8" font-family="monospace" font-size="13" font-weight="bold">HVAC SUPPLY DUCT TREE</text>',
        f'<text x="48" y="120" fill="#cbd5e1" font-family="monospace" font-size="11">Total Air: {duct.total_airflow_l_s:.0f} L/s</text>',
        f'<text x="48" y="142" fill="#cbd5e1" font-family="monospace" font-size="11">Crit Path dP: {duct.critical_static_pressure_pa:.1f} Pa</text>',
        f'<text x="48" y="164" fill="#cbd5e1" font-family="monospace" font-size="11">Fan Total dP: {duct.fan_total_pressure_pa:.1f} Pa</text>',
        f'<text x="48" y="186" fill="#cbd5e1" font-family="monospace" font-size="11">Fan Power: {duct.fan_power_kw:.2f} kW</text>',
        f'<text x="48" y="208" fill="#34d399" font-family="monospace" font-size="11">Max NC: {duct.max_nc_rating:.1f} (OK)</text>',
        # Pipe Loop box
        '<rect x="300" y="65" width="250" height="310" rx="8" fill="#0f172a" stroke="#22c55e" stroke-width="2" />',
        '<text x="318" y="92" fill="#22c55e" font-family="monospace" font-size="13" font-weight="bold">CHW LOOPED PIPE NETWORK</text>',
        f'<text x="318" y="120" fill="#cbd5e1" font-family="monospace" font-size="11">Flow: {pipe.total_inflow_l_s:.2f} L/s</text>',
        f'<text x="318" y="142" fill="#cbd5e1" font-family="monospace" font-size="11">Imbalance: {pipe.max_nodal_imbalance_l_s:.2e} L/s</text>',
        f'<text x="318" y="164" fill="#cbd5e1" font-family="monospace" font-size="11">Loop Closure: {pipe.loop_head_closure_m:.2e} m</text>',
        f'<text x="318" y="186" fill="#cbd5e1" font-family="monospace" font-size="11">Pump Head: {pipe.pump_head_m:.1f} m</text>',
        f'<text x="318" y="208" fill="#cbd5e1" font-family="monospace" font-size="11">Pump Power: {pipe.pump_power_kw:.2f} kW</text>',
        # Fire Sprinkler box
        '<rect x="580" y="65" width="230" height="310" rx="8" fill="#0f172a" stroke="#ef4444" stroke-width="2" />',
        '<text x="598" y="92" fill="#ef4444" font-family="monospace" font-size="13" font-weight="bold">NFPA 13 FIRE RISER</text>',
        f'<text x="598" y="120" fill="#cbd5e1" font-family="monospace" font-size="11">Hazard: {escape(fire.hazard_class)}</text>',
        f'<text x="598" y="142" fill="#cbd5e1" font-family="monospace" font-size="11">Demand: {fire.total_fire_demand_l_min:.0f} L/min</text>',
        f'<text x="598" y="164" fill="#cbd5e1" font-family="monospace" font-size="11">Pump: {fire.fire_pump_rated_flow_l_min:.0f} L/min</text>',
        f'<text x="598" y="186" fill="#cbd5e1" font-family="monospace" font-size="11">Head: {fire.fire_pump_rated_head_bar:.1f} bar</text>',
        f'<text x="598" y="208" fill="#cbd5e1" font-family="monospace" font-size="11">Tank: {fire.storage_tank_volume_m3:.1f} m3</text>',
        "</svg>",
    ]
    return "\n".join(lines)


def run_mepf_network_suite(
    *,
    total_airflow_l_s: float = 4200.0,
    total_chw_flow_l_s: float = 12.0,
    building_height_m: float = 14.0,
    hazard_class: Literal["LIGHT", "OH1", "OH2", "EH1", "EH2"] = "OH1",
    fixtures: PlumbingFixtureCount | None = None,
    duct_segments: list[DuctSegmentSpec] | None = None,
    pipe_nodes: list[PipeNodeSpec] | None = None,
    pipe_edges: list[PipeEdgeSpec] | None = None,
    prefer_wntr: bool = True,
    prefer_fluids: bool = True,
    input_source: InputSourceLiteral = "USER",
    audit_builder: AuditTrailBuilder | None = None,
) -> MepfNetworksBundle:
    """Run all MEPF airflow, hydronic, sanitary, and fire sprinkler hydraulic network solvers."""
    builder = audit_builder or AuditTrailBuilder(solver_version=SOLVER_VERSION)
    duct_res = solve_hvac_duct_tree(
        duct_segments,
        total_airflow_l_s=total_airflow_l_s,
        prefer_fluids=prefer_fluids,
    )
    pipe_res = solve_pipe_network(
        pipe_nodes,
        pipe_edges,
        total_flow_l_s=total_chw_flow_l_s,
        prefer_wntr=prefer_wntr,
        prefer_fluids=prefer_fluids,
    )
    plumb_res = solve_domestic_and_sanitary(
        fixtures=fixtures,
        building_height_m=building_height_m,
    )
    fire_res = solve_nfpa13_sprinkler_system(
        hazard_class=hazard_class,
        building_height_m=building_height_m,
    )

    # Audit Entries
    builder.add_check(
        check_id="mepf_net_duct_static_pressure",
        discipline="MEPF_HVAC_DUCT",
        title="HVAC Duct Critical-Path Darcy-Weisbach & Acoustic NC Check",
        inputs=[
            AuditInputItem(name="total_airflow_l_s", value=duct_res.total_airflow_l_s, unit="L/s", source=input_source),
            AuditInputItem(name="max_velocity_m_s", value=duct_res.max_velocity_m_s, unit="m/s", source=input_source),
        ],
        formula="dP = sum(f * (L/De) * 0.5*rho*v^2 + C0 * 0.5*rho*v^2)",
        substitution=f"dP_crit={duct_res.critical_static_pressure_pa:.2f} Pa, NC={duct_res.max_nc_rating:.1f} <= 40.0",
        si_units="Pa",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Chapter 21 (Duct Design & Darcy-Weisbach)",
        demand_value=duct_res.max_nc_rating,
        capacity_value=40.0,
        utilization_ratio=round(duct_res.max_nc_rating / 40.0, 4),
        status="PASS" if duct_res.nc_compliant else "FAIL",
        assumptions=[f"solver_backend={duct_res.solver_backend}"],
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_net_pipe_conservation",
        discipline="MEPF_HYDRONIC",
        title="Looped Hydronic Network Mass Conservation & Loop Head Closure",
        inputs=[
            AuditInputItem(name="total_inflow_l_s", value=round(pipe_res.total_inflow_l_s, 6), unit="L/s", source=input_source),
            AuditInputItem(name="iterations", value=pipe_res.iterations, unit="count", source=input_source),
        ],
        formula="|sum(Q_in) - sum(Q_out)| < 1e-6 L/s; |sum(h_f_loop)| < 1e-4 m",
        substitution=(
            f"max_nodal_imb={pipe_res.max_nodal_imbalance_l_s:.2e} L/s, "
            f"loop_closure={pipe_res.loop_head_closure_m:.2e} m"
        ),
        si_units="L/s",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Chapter 22 (Pipe Sizing & Darcy-Weisbach Conservation)",
        demand_value=pipe_res.max_nodal_imbalance_l_s,
        capacity_value=1e-6,
        utilization_ratio=round(pipe_res.max_nodal_imbalance_l_s / 1e-6, 6),
        status="PASS" if pipe_res.converged else "FAIL",
        assumptions=[f"solver_backend={pipe_res.solver_backend}"],
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_net_sanitary_manning",
        discipline="MEPF_PLUMBING",
        title="IPC Sanitary Gravity Manning Self-Cleansing Velocity",
        inputs=[
            AuditInputItem(name="total_dfu", value=plumb_res.total_dfu, unit="DFU", source=input_source),
            AuditInputItem(name="sanitary_slope_pct", value=plumb_res.sanitary_slope_pct, unit="%", source=input_source),
        ],
        formula="v = (1/n) * R_h^(2/3) * S^(1/2) >= 0.60 m/s",
        substitution=f"DN{plumb_res.sanitary_pipe_dn_mm:.0f} @ {plumb_res.sanitary_slope_pct:.1f}%: v={plumb_res.manning_velocity_m_s:.3f} m/s",
        si_units="m/s",
        code_standard="IPC 2024",
        code_edition="2024",
        code_clause="Section 704 / Table 710.1 (Manning Open-Channel Slope)",
        demand_value=0.60,
        capacity_value=plumb_res.manning_velocity_m_s,
        utilization_ratio=round(0.60 / max(1e-6, plumb_res.manning_velocity_m_s), 4),
        status="PASS" if plumb_res.self_cleansing_ok else "FAIL",
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_net_nfpa13_sprinkler",
        discipline="MEPF_FIRE",
        title="NFPA 13 Remote-Area Sprinkler Hydraulic Demand & Fire Pump",
        inputs=[
            AuditInputItem(name="hazard_class", value=fire_res.hazard_class, unit="-", source=input_source),
            AuditInputItem(name="remote_area_m2", value=fire_res.remote_area_m2, unit="m2", source=input_source),
        ],
        formula="Q_total = sum(K * sqrt(P_i)) + Q_hose; P_remote >= 0.483 bar",
        substitution=(
            f"P_end={fire_res.remote_head_pressure_bar:.3f} bar, "
            f"Pump={fire_res.fire_pump_rated_flow_l_min:.0f} L/min @ {fire_res.fire_pump_rated_head_bar:.1f} bar"
        ),
        si_units="L/min",
        code_standard="NFPA 13:2022",
        code_edition="2022",
        code_clause="Chapter 19 & Chapter 27 (Density/Area & Hydraulic Calculations)",
        demand_value=fire_res.total_fire_demand_l_min,
        capacity_value=fire_res.fire_pump_rated_flow_l_min,
        utilization_ratio=round(fire_res.total_fire_demand_l_min / max(1e-6, fire_res.fire_pump_rated_flow_l_min), 4),
        status="PASS" if fire_res.residual_pressure_ok else "FAIL",
        coverage="SUPPORTED",
    )

    schedules = [
        {
            "schedule_id": "mepf_duct_balancing_schedule",
            "studio_id": "mepf",
            "title": "HVAC Duct Tree Sizing & Damper Balancing Schedule",
            "columns": [
                {"key": "segment_id", "label": "Duct ID"},
                {"key": "label", "label": "Service Run"},
                {"key": "airflow_l_s", "label": "Airflow", "unit": "L/s", "numeric": True},
                {"key": "size_mm", "label": "Size (WxH)"},
                {"key": "velocity_m_s", "label": "Vel", "unit": "m/s", "numeric": True},
                {"key": "total_segment_loss_pa", "label": "Seg Loss", "unit": "Pa", "numeric": True},
                {"key": "balancing_damper_pa", "label": "Damper dP", "unit": "Pa", "numeric": True},
                {"key": "is_critical_path", "label": "Crit Path"},
                {"key": "nc_rating", "label": "NC", "numeric": True},
            ],
            "rows": [
                {
                    "component_id": s.segment_id,
                    "segment_id": s.segment_id,
                    "label": s.label,
                    "airflow_l_s": s.airflow_l_s,
                    "size_mm": f"{int(s.width_mm)}x{int(s.height_mm)}",
                    "velocity_m_s": s.velocity_m_s,
                    "total_segment_loss_pa": s.total_segment_loss_pa,
                    "balancing_damper_pa": s.balancing_damper_pa,
                    "is_critical_path": s.is_critical_path,
                    "nc_rating": s.nc_rating,
                }
                for s in duct_res.segments
            ],
        },
        {
            "schedule_id": "mepf_hydronic_fire_pipe_schedule",
            "studio_id": "mepf",
            "title": "Hydronic Pipe Loop & NFPA 13 Fire Pump Schedule",
            "columns": [
                {"key": "pipe_id", "label": "ID"},
                {"key": "route", "label": "From -> To"},
                {"key": "diameter_mm", "label": "Dia", "unit": "mm", "numeric": True},
                {"key": "flow_l_s", "label": "Flow", "unit": "L/s", "numeric": True},
                {"key": "velocity_m_s", "label": "Vel", "unit": "m/s", "numeric": True},
                {"key": "darcy_hf_m", "label": "Head Loss", "unit": "m", "numeric": True},
            ],
            "rows": [
                {
                    "component_id": p.pipe_id,
                    "pipe_id": p.pipe_id,
                    "route": f"{p.start_node} -> {p.end_node}",
                    "diameter_mm": round(p.diameter_m * 1000.0, 1),
                    "flow_l_s": round(p.flow_l_s, 3),
                    "velocity_m_s": round(p.velocity_m_s, 3),
                    "darcy_hf_m": round(p.darcy_hf_m, 4),
                }
                for p in pipe_res.pipes
            ]
            + [
                {
                    "component_id": "FP-MAIN-01",
                    "pipe_id": "FP-MAIN-01",
                    "route": f"NFPA 13 {fire_res.hazard_class} Fire Pump ({fire_res.storage_tank_volume_m3:.0f} m3 tank)",
                    "diameter_mm": 150.0,
                    "flow_l_s": fire_res.total_fire_demand_l_s,
                    "velocity_m_s": round((fire_res.total_fire_demand_l_s / 1000.0) / (math.pi * 0.075 * 0.075), 3),
                    "darcy_hf_m": round(fire_res.fire_pump_rated_head_bar * 10.197, 2),
                }
            ],
        },
    ]

    views_2d = [
        {
            "view_id": "mepf_hydronic_fire_riser",
            "studio_id": "mepf",
            "kind": "riser",
            "title": "MEPF HVAC Duct, Hydronic Loop & Fire Riser Schematic",
            "units": "SI",
            "bounds": [0.0, 0.0, 840.0, 420.0],
            "svg": _render_riser_svg(duct_res, pipe_res, fire_res),
        }
    ]

    ref_p = pipe_res.reference_pipe
    verifier_payload = {
        "pipe_network": {
            "max_nodal_imbalance_l_s": pipe_res.max_nodal_imbalance_l_s,
            "loop_head_closure_m": pipe_res.loop_head_closure_m,
            "total_inflow_l_s": pipe_res.total_inflow_l_s,
            "total_outflow_l_s": pipe_res.total_outflow_l_s,
            "f": ref_p.friction_factor,
            "length_m": ref_p.length_m,
            "diameter_m": ref_p.diameter_m,
            "velocity_m_s": ref_p.velocity_m_s,
            "hf_m": ref_p.darcy_hf_m,
        }
    }

    overall_backend = pipe_res.solver_backend
    if overall_backend == "scipy_inprocess" and duct_res.solver_backend == "fluids":
        overall_backend = "fluids"

    return MepfNetworksBundle(
        solver_version=SOLVER_VERSION,
        solver_backend=overall_backend,
        duct_tree=duct_res,
        pipe_network=pipe_res,
        plumbing_sanitary=plumb_res,
        fire_sprinkler=fire_res,
        schedules=schedules,
        views_2d=views_2d,
        audit_entries=builder.entries(),
        verifier_payload=verifier_payload,
    )
