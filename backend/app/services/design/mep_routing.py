"""Connected MEPF Service Network Routing, Building Synthesis & Coordination Engine (Plan 06 §6.6).

Manages connected service networks with typed ports, system identifiers, elevation bands,
manual waypoint rerouting, equipment maintenance clearance audits, and integration with
StruvoCivil's 3D SAT clash detection (`run_bim_clash_detection`).
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.domain.universal_component import UniversalGeometryMeta, compute_hardware_volume_and_mass
from app.services.design.bim_coordination import run_bim_clash_detection
from app.services.design.mep_catalog import build_mep_component


class BuildingMepfSpec(BaseModel):
    assembly_id: str = "mepf-bldg-1"
    width_m: float = Field(default=16.0, gt=6.0, le=50.0)
    depth_m: float = Field(default=12.0, gt=6.0, le=40.0)
    floors: int = Field(default=2, ge=1, le=10)
    floor_height_m: float = Field(default=3.6, ge=2.8, le=6.0)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    include_solar_bess: bool = True
    include_smart_shm: bool = True


def _segment_runs_from_polyline(
    *,
    catalog_id: str,
    base_id: str,
    variant_id: str,
    name: str,
    waypoints: list[tuple[float, float, float]],
    system_id: str,
    floor_index: int,
    assembly_id: str,
    assembly_role: str,
    ports: list[dict[str, Any]] | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a routed polyline MEPF component aligned cleanly for clash detection & 3D sweeps."""
    return build_mep_component(
        catalog_id=catalog_id,
        component_id=base_id,
        variant_id=variant_id,
        name=name,
        centerline_m=[(round(p[0], 4), round(p[1], 4), round(p[2], 4)) for p in waypoints],
        system_id=system_id,
        ports=ports,
        floor_index=floor_index,
        assembly_id=assembly_id,
        assembly_role=assembly_role,
        extras=extras,
    )


def generate_coordinated_building_mepf(spec: BuildingMepfSpec) -> dict[str, Any]:
    """Generate coordinated HVAC, Electrical, Plumbing, Fire & Smart/Solar MEPF networks."""
    ox, oy, oz = spec.origin_m
    fh = spec.floor_height_m
    w_m, d_m = spec.width_m, spec.depth_m
    components: list[dict[str, Any]] = []

    # 1. Ground Plant / Electrical / Pump Room Equipment on West Service Bay (zero clearance overlap)
    ahu_id = f"{spec.assembly_id}-ahu-1"
    ahu = build_mep_component(
        catalog_id="mep_hvac_plant",
        component_id=ahu_id,
        variant_id="AHU-12000CFM",
        name="Plant Room AHU-01 (12,000 CFM)",
        position_m=(ox + 1.8, oy + 2.4, oz + 0.9),
        ports=[{"id": "sa_out", "label": "Supply Air Port", "pt_m": [ox + 5.2, oy + 2.4, oz + fh - 0.85]}],
        floor_index=0,
        assembly_id=spec.assembly_id,
        assembly_role="hvac_plant",
    )
    mdb_id = f"{spec.assembly_id}-mdb-1"
    mdb = build_mep_component(
        catalog_id="mep_elec_switchgear",
        component_id=mdb_id,
        variant_id="MDB-2500A-415V",
        name="Main Distribution Board MDB-01 (2500A)",
        position_m=(ox + 1.8, oy + 7.4, oz + 1.1),
        ports=[{"id": "lv_out", "label": "LV Feeder Out", "pt_m": [ox + 4.8, oy + 7.4, oz + fh - 0.28]}],
        floor_index=0,
        assembly_id=spec.assembly_id,
        assembly_role="electrical_mdb",
    )
    booster_id = f"{spec.assembly_id}-pump-cw"
    booster_y = max(oy + 10.6, oy + d_m - 1.2)
    booster = build_mep_component(
        catalog_id="mep_plumb_pump_tank",
        component_id=booster_id,
        variant_id="BOOSTER-VFD-2X10LS",
        name="Domestic Water Booster Pump Skid",
        position_m=(ox + 1.8, booster_y, oz + 0.65),
        ports=[{"id": "cw_out", "label": "CW Supply Riser", "pt_m": [ox + 4.8, booster_y, oz + fh - 1.20]}],
        floor_index=0,
        assembly_id=spec.assembly_id,
        assembly_role="plumbing_booster",
    )
    components.extend([ahu, mdb, booster])

    # 2. Coordinated Multi-Floor Service Trunks separated cleanly in X, Y & Z ceiling bands
    for fl in range(spec.floors):
        z_ceil = oz + (fl + 1) * fh
        corridor_y = oy + d_m * 0.5
        # HVAC Supply Duct trunk starting outside AHU/MDB maintenance zones (x = ox + 5.2)
        hvac_trunk = _segment_runs_from_polyline(
            catalog_id="mep_hvac_duct_rect",
            base_id=f"{spec.assembly_id}-duct-main-L{fl+1}",
            variant_id="DUCT-600X300",
            name=f"HVAC Supply Trunk L{fl+1}",
            waypoints=[
                (ox + 5.2, oy + 2.4, z_ceil - 0.85),
                (ox + 5.2, corridor_y, z_ceil - 0.85),
                (ox + w_m - 1.5, corridor_y, z_ceil - 0.85),
            ],
            system_id="HVAC-SA",
            floor_index=fl,
            assembly_id=spec.assembly_id,
            assembly_role="hvac_trunk",
            ports=[
                {"id": "inlet", "label": "Supply In", "connected_to": ahu_id if fl == 0 else f"{spec.assembly_id}-duct-riser"},
                {"id": "branch_end", "label": "End Cap", "pt_m": [ox + w_m - 1.5, corridor_y, z_ceil - 0.85]},
            ],
        )
        # Electrical Cable Tray offset in Y & higher elevation band
        tray_run = _segment_runs_from_polyline(
            catalog_id="mep_elec_cable_tray",
            base_id=f"{spec.assembly_id}-tray-L{fl+1}",
            variant_id="TRAY-300X75-PERF",
            name=f"Power Cable Tray Corridor L{fl+1}",
            waypoints=[
                (ox + 4.8, oy + 7.4, z_ceil - 0.28),
                (ox + w_m - 1.5, oy + 7.4, z_ceil - 0.28),
            ],
            system_id="ELEC-LV",
            floor_index=fl,
            assembly_id=spec.assembly_id,
            assembly_role="electrical_tray",
            ports=[{"id": "inlet", "label": "MDB Feed", "connected_to": mdb_id}],
        )
        # Fire Sprinkler Distribution Main offset at Y - 1.5m starting cleanly at x = ox + 5.8
        fire_main = _segment_runs_from_polyline(
            catalog_id="mep_fire_pump_sprinkler",
            base_id=f"{spec.assembly_id}-fps-L{fl+1}",
            variant_id="FPS-MAIN-DN100",
            name=f"NFPA Fire Sprinkler Main L{fl+1}",
            waypoints=[
                (ox + 5.8, corridor_y - 1.5, z_ceil - 0.50),
                (ox + w_m - 1.5, corridor_y - 1.5, z_ceil - 0.50),
            ],
            system_id="FIRE-FPS",
            floor_index=fl,
            assembly_id=spec.assembly_id,
            assembly_role="fire_sprinkler",
            ports=[{"id": "inlet", "label": "Fire Riser", "connected_to": f"{spec.assembly_id}-fps-riser"}],
        )
        # Sloped Gravity Sanitary Drain (1.0% slope down toward shaft x = ox + 4.8)
        drain_len = max(3.0, w_m - 6.3)
        z_drain_start = z_ceil - 1.20
        z_drain_end = round(z_drain_start - 0.01 * drain_len, 4)
        san_pipe = _segment_runs_from_polyline(
            catalog_id="mep_plumb_supply_drain_pipe",
            base_id=f"{spec.assembly_id}-san-L{fl+1}",
            variant_id="SAN-UPVC-DN160-1PCT",
            name=f"Sanitary Gravity Drain (1% Slope) L{fl+1}",
            waypoints=[
                (ox + 4.8 + drain_len, booster_y, z_drain_start),
                (ox + 4.8, booster_y, z_drain_end),
            ],
            system_id="PLUMB-SAN",
            floor_index=fl,
            assembly_id=spec.assembly_id,
            assembly_role="plumbing_drain",
            ports=[{"id": "outlet", "label": "Sanitary Stack", "connected_to": booster_id}],
        )
        components.extend([hvac_trunk, tray_run, fire_main, san_pipe])

    # Vertical Service Risers connecting floors outside AHU/MDB envelopes
    top_z = oz + spec.floors * fh - 0.4
    for r_id, cat_id, var_id, sys_id, pt_xy, role in (
        (f"{spec.assembly_id}-duct-riser", "mep_hvac_chws_pipe", "CHWS-DN150-INS", "HVAC-CHWS", (ox + 4.7, oy + 2.4), "hvac_riser"),
        (f"{spec.assembly_id}-fps-riser", "mep_fire_pump_sprinkler", "FPS-RISER-DN150", "FIRE-FPS", (ox + 5.8, oy + d_m * 0.5 - 1.5), "fire_riser"),
    ):
        components.append(
            _segment_runs_from_polyline(
                catalog_id=cat_id,
                base_id=r_id,
                variant_id=var_id,
                name=f"Vertical Service Riser ({sys_id})",
                waypoints=[(pt_xy[0], pt_xy[1], oz + 0.5), (pt_xy[0], pt_xy[1], top_z)],
                system_id=sys_id,
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role=role,
                ports=[{"id": "base", "label": "Plant Header", "connected_to": ahu_id if "HVAC" in sys_id else mdb_id}],
            )
        )

    # 3. Smart Sensors & Rooftop Solar PV / BESS
    if spec.include_smart_shm:
        components.append(
            build_mep_component(
                catalog_id="mep_smart_bms_shm",
                component_id=f"{spec.assembly_id}-bms-1",
                variant_id="BMS-DDC-32IO",
                name="BMS BACnet Main DDC Controller",
                position_m=(ox + 0.4, oy + 5.5, oz + 1.5),
                ports=[{"id": "bacnet_trunk", "label": "BACnet Field Bus", "connected_to": mdb_id}],
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role="bms_controller",
            )
        )
        components.append(
            build_mep_component(
                catalog_id="mep_smart_bms_shm",
                component_id=f"{spec.assembly_id}-shm-1",
                variant_id="SHM-VW-STRAIN",
                name="Structural Health Monitoring Strain/Tilt Sensor",
                position_m=(ox + w_m - 0.5, oy + 0.4, oz + 2.4),
                ports=[{"id": "telemetry", "label": "SHM Telemetry", "connected_to": f"{spec.assembly_id}-bms-1"}],
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role="shm_sensor",
            )
        )
    if spec.include_solar_bess:
        components.append(
            build_mep_component(
                catalog_id="mep_solar_bess_buried",
                component_id=f"{spec.assembly_id}-pv-1",
                variant_id="PV-ARRAY-10KWP",
                name="Rooftop Solar PV Array (10 kWp)",
                position_m=(ox + w_m * 0.5, oy + d_m * 0.5, oz + spec.floors * fh + 0.6),
                ports=[{"id": "ac_tie", "label": "Solar Inverter AC Tie", "connected_to": mdb_id}],
                floor_index=spec.floors - 1,
                assembly_id=spec.assembly_id,
                assembly_role="solar_pv",
            )
        )

    audit = audit_mepf_coordination(components)
    return {
        "assembly_id": spec.assembly_id,
        "system": "coordinated_building_mepf",
        "component_count": len(components),
        "components": components,
        "coordination_audit": audit,
    }


def reroute_mep_segment(
    document: dict[str, Any],
    *,
    component_id: str,
    new_waypoints: list[tuple[float, float, float]] | None = None,
    dz_offset_m: float = 0.0,
    dy_offset_m: float = 0.0,
) -> dict[str, Any]:
    """Manually reroute an MEP duct/pipe/tray centerline and update lengths, masses & clash audit."""
    components = document.get("components", [])
    target = next((c for c in components if c.get("id") == component_id), None)
    if target is None:
        raise ValueError(f"MEPF component not found: {component_id}")

    u = target.get("universal") or {}
    geom = u.get("geometry") or {}
    cur_pts = geom.get("centerline_m") or []

    if new_waypoints and len(new_waypoints) >= 2:
        pts = [(round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4)) for p in new_waypoints]
    elif len(cur_pts) >= 2:
        pts = [
            (round(float(p[0]), 4), round(float(p[1]) + dy_offset_m, 4), round(float(p[2]) + dz_offset_m, 4))
            for p in cur_pts
        ]
    else:
        raise ValueError("Component has no polyline centerline_m to reroute.")

    geom["centerline_m"] = pts
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    mid = (
        round(0.5 * (min(xs) + max(xs)), 4),
        round(0.5 * (min(ys) + max(ys)), 4),
        round(0.5 * (min(zs) + max(zs)), 4),
    )
    tf = target.setdefault("transform", {})
    tf["position"] = list(mid)
    if u.get("placement"):
        u["placement"]["position_m"] = list(mid)

    # Check actual gravity slope if drainage pipe
    total_horiz = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
    dz = pts[0][2] - pts[-1][2]
    if total_horiz > 0.2 and geom.get("route_slope_pct") is not None:
        geom["route_slope_pct"] = round((dz / total_horiz) * 100.0, 3)

    ug = UniversalGeometryMeta.model_validate(geom)
    density = float((u.get("material") or {}).get("density_kg_m3") or STEEL_DENSITY_KG_M3)
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(ug, density, 1)
    u.setdefault("quantities", {}).update({
        "length_m": length_m,
        "area_m2": area_m2,
        "volume_m3": vol_m3,
        "mass_kg": mass_kg,
    })

    sec_w = max(0.08, float(geom.get("duct_width_mm") or geom.get("nominal_dia_mm") or geom.get("width_mm") or 200.0) / 1000.0)
    sec_h = max(0.08, float(geom.get("duct_height_mm") or geom.get("nominal_dia_mm") or geom.get("height_mm") or 200.0) / 1000.0)
    bbox = [
        round(max(sec_w, max(xs) - min(xs) + sec_w * 0.5), 4),
        round(max(sec_w, max(ys) - min(ys) + sec_w * 0.5), 4),
        round(max(sec_h, max(zs) - min(zs) + sec_h * 0.5), 4),
    ]
    target.setdefault("geometry", {})["size"] = bbox
    target.setdefault("dimensions", {}).update({"length_m": bbox[0], "width_m": bbox[1], "height_m": bbox[2]})

    return {
        "document": document,
        "rerouted_component_id": component_id,
        "new_length_m": length_m,
        "coordination_audit": audit_mepf_coordination(components),
    }


def _expand_mep_segments_for_clash(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand polyline ducts/pipes into straight segment capsules for exact 3D SAT clash checks."""
    expanded: list[dict[str, Any]] = []
    for c in components:
        u = c.get("universal") or {}
        geom = u.get("geometry") or {}
        pts = geom.get("centerline_m")
        prof = str(geom.get("profile") or "").lower()
        if isinstance(pts, list) and len(pts) >= 2 and prof.startswith("mep_"):
            rad = max(
                0.04,
                0.5 * float(geom.get("nominal_dia_mm") or geom.get("duct_height_mm") or geom.get("height_mm") or 120.0) / 1000.0,
            )
            for idx in range(len(pts) - 1):
                p0, p1 = pts[idx], pts[idx + 1]
                if math.dist(p0, p1) < 0.02:
                    continue
                expanded.append({
                    "id": str(c.get("id")),
                    "name": c.get("name"),
                    "category": c.get("category") or "piping",
                    "layer_group": "mepf_services",
                    "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "geometry": {"kind": "cylinder", "start": p0, "end": p1, "radius_m": rad},
                })
        else:
            expanded.append(c)
    return expanded


_PLANT_SUPPLY_ROLES = {"hvac_plant", "electrical_main", "plumbing_booster", "plant", "supply", "substation", "pump_skid"}


def verify_mepf_graph_reachability(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify end-to-end BFS reachability from plant/supply root nodes to MEPF branches and terminals."""
    by_id: dict[str, dict[str, Any]] = {}
    mep_ids: set[str] = set()
    adj: dict[str, set[str]] = {}
    incoming_targets: set[str] = set()
    has_outgoing_link: set[str] = set()
    dangling_connections: list[dict[str, str]] = []

    for c in components:
        cid = str(c.get("id") or "")
        if not cid:
            continue
        by_id[cid] = c
        u = c.get("universal") or {}
        u_id = u.get("identity") or {}
        geom = u.get("geometry") or {}
        cat_id = str(u_id.get("catalog_id") or "")
        prof = str(geom.get("profile") or "")
        cat = str(c.get("category") or "").lower()
        is_mep = (
            cat_id.startswith("mep_")
            or bool(geom.get("system_id"))
            or bool(geom.get("ports"))
            or prof.startswith("mep_")
            or any(k in cat for k in ("mep", "hvac", "duct", "pipe", "cable_tray", "sprinkler", "plumb", "bms", "shm"))
        )
        if is_mep:
            mep_ids.add(cid)
            adj.setdefault(cid, set())

    for cid in sorted(mep_ids):
        c = by_id[cid]
        geom = (c.get("universal") or {}).get("geometry") or {}
        for p in geom.get("ports") or []:
            if not isinstance(p, dict):
                continue
            target = p.get("connected_to")
            if target:
                tid = str(target)
                has_outgoing_link.add(cid)
                if tid in by_id:
                    adj.setdefault(cid, set()).add(tid)
                    adj.setdefault(tid, set()).add(cid)
                    incoming_targets.add(tid)
                else:
                    dangling_connections.append(
                        {
                            "component_id": cid,
                            "port_id": str(p.get("id") or ""),
                            "missing_target_id": tid,
                            "reason": f"Port {p.get('id') or '?'} on {cid} targets missing node {tid}",
                        }
                    )

    plant_roots: set[str] = set()
    for cid in sorted(mep_ids):
        con = (by_id[cid].get("universal") or {}).get("construction") or {}
        role = str(con.get("assembly_role") or "").strip().lower()
        if role in _PLANT_SUPPLY_ROLES:
            plant_roots.add(cid)
        elif cid in incoming_targets and cid not in has_outgoing_link:
            plant_roots.add(cid)

    reachable: set[str] = set()
    q: deque[str] = deque(sorted(plant_roots))
    for r in plant_roots:
        reachable.add(r)
    while q:
        cur = q.popleft()
        for nxt in sorted(adj.get(cur, ())):
            if nxt not in reachable:
                reachable.add(nxt)
                q.append(nxt)

    disconnected_branches: list[dict[str, str]] = []
    if plant_roots:
        for cid in sorted(mep_ids):
            if cid not in reachable:
                disconnected_branches.append(
                    {
                        "component_id": cid,
                        "reason": f"MEPF node {cid} is unreachable from plant/supply roots {sorted(plant_roots)}",
                    }
                )
    elif mep_ids and dangling_connections:
        for d in dangling_connections:
            disconnected_branches.append({"component_id": d["component_id"], "reason": d["reason"]})

    passed = (len(dangling_connections) == 0) and (len(disconnected_branches) == 0)
    return {
        "passed": passed,
        "plant_root_ids": sorted(plant_roots),
        "mep_node_count": len(mep_ids),
        "reachable_count": len(reachable),
        "reachable_ids": sorted(reachable),
        "disconnected_branches": disconnected_branches,
        "dangling_connections": dangling_connections,
    }


def audit_mepf_coordination(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Run integrated 3D BIM clash detection + maintenance clearance + drainage slope + port audits."""
    proxy_list = _expand_mep_segments_for_clash(components)
    clash_report = run_bim_clash_detection(proxy_list, hard_tolerance_mm=10.0, clearance_mm=30.0)

    # Check Equipment Maintenance Clearance Envelopes (vs all non-self physical items)
    clearance_breaches: list[dict[str, Any]] = []
    slope_warnings: list[str] = []
    connected_ports = 0
    equipment_nodes = []

    for c in components:
        u = c.get("universal") or {}
        geom = u.get("geometry") or {}
        pts = geom.get("ports") or []
        for p in pts:
            if isinstance(p, dict) and p.get("connected_to"):
                connected_ports += 1
        # Check gravity drain slope
        if str(geom.get("system_id") or "") == "PLUMB-SAN" and geom.get("route_slope_pct") is not None:
            if float(geom["route_slope_pct"]) < 0.5:
                slope_warnings.append(f"{c.get('id')}: sanitary slope {geom['route_slope_pct']}% < minimum 0.5% self-cleansing grade.")

        mc = geom.get("maintenance_clearance_m")
        if isinstance(mc, (list, tuple)) and len(mc) >= 3:
            equipment_nodes.append((c, geom, [float(mc[0]), float(mc[1]), float(mc[2])]))

    # Build quick lookup of port-connected components per equipment so intentional nozzles don't flag breaches
    connected_to_eq: dict[str, set[str]] = {}
    for c in components:
        c_id = str(c.get("id"))
        for p in ((c.get("universal") or {}).get("geometry") or {}).get("ports") or []:
            if isinstance(p, dict) and p.get("connected_to"):
                connected_to_eq.setdefault(str(p["connected_to"]), set()).add(c_id)

    for eq, eq_geom, mc in equipment_nodes:
        eq_id = str(eq.get("id"))
        ep = (eq.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        eg = (eq.get("geometry") or {}).get("size") or [1.0, 1.0, 1.0]
        # Front/side maintenance envelope (+mc around equipment box)
        min_x = float(ep[0]) - float(eg[0]) * 0.5 - mc[0]
        max_x = float(ep[0]) + float(eg[0]) * 0.5 + mc[0]
        min_y = float(ep[1]) - float(eg[1]) * 0.5 - mc[1]
        max_y = float(ep[1]) + float(eg[1]) * 0.5 + mc[1]
        min_z = float(ep[2]) - float(eg[2]) * 0.5
        max_z = float(ep[2]) + float(eg[2]) * 0.5 + mc[2]

        seen_intruders: set[str] = set()
        for other in proxy_list:
            o_id = str(other.get("id"))
            if o_id == eq_id or o_id in seen_intruders or o_id in connected_to_eq.get(eq_id, ()):
                continue
            og = other.get("geometry") or {}
            if og.get("kind") == "cylinder" and og.get("start") and og.get("end"):
                s0, s1 = og["start"], og["end"]
                r = float(og.get("radius_m") or 0.05)
                omin_x, omax_x = min(s0[0], s1[0]) - r, max(s0[0], s1[0]) + r
                omin_y, omax_y = min(s0[1], s1[1]) - r, max(s0[1], s1[1]) + r
                omin_z, omax_z = min(s0[2], s1[2]) - r, max(s0[2], s1[2]) + r
            else:
                op = (other.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
                sz = og.get("size") or [0.5, 0.5, 0.5]
                omin_x, omax_x = float(op[0]) - float(sz[0]) * 0.5, float(op[0]) + float(sz[0]) * 0.5
                omin_y, omax_y = float(op[1]) - float(sz[1]) * 0.5, float(op[1]) + float(sz[1]) * 0.5
                omin_z, omax_z = float(op[2]) - float(sz[2]) * 0.5, float(op[2]) + float(sz[2]) * 0.5
            if (omin_x < max_x and omax_x > min_x) and (omin_y < max_y and omax_y > min_y) and (omin_z < max_z and omax_z > min_z):
                seen_intruders.add(o_id)
                clearance_breaches.append({
                    "equipment_id": eq_id,
                    "intruding_component_id": o_id,
                    "required_clearance_m": mc,
                    "reason": f"{o_id} encroaches into maintenance access envelope of {eq_id}",
                })

    clashes = clash_report.get("clashes") or []
    hard_or_major = [cl for cl in clashes if cl.get("clash_type") in ("hard", "duplicate")]
    graph_reachability = verify_mepf_graph_reachability(components)
    return {
        "passed": (
            len(hard_or_major) == 0
            and len(clearance_breaches) == 0
            and len(slope_warnings) == 0
            and bool(graph_reachability["passed"])
        ),
        "clash_count": len(clashes),
        "hard_clash_count": len(hard_or_major),
        "clashes": clashes,
        "clearance_breaches": clearance_breaches,
        "slope_warnings": slope_warnings,
        "connected_ports": connected_ports,
        "graph_reachability": graph_reachability,
        "discipline_counts": clash_report.get("discipline_counts", {}),
    }
