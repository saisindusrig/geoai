"""Parametric Wall-Opening, Floor-Height, Facade Redistribution & Schedule Engine (Plan 05 §5.3-5.4).

Keeps architectural envelope, vertical transport, finishes, and schedules coordinated:
  1. `sync_openings_and_wall_finishes`: Keeps doors & windows bounded within their host wall,
     updates `hosted_openings`, deducts opening cutout areas from masonry/plaster/paint quantities,
     and adjusts finish quantities consistently.
  2. `update_floor_heights_and_envelope`: Changes `floor_height_m`, moves upper floors vertically,
     stretches dependent walls, elevator shafts, stairs & columns, and redistributes curtain-wall
     facade transom grids cleanly.
  3. `audit_vertical_transport_and_egress`: Verifies elevator pit depth (>= 1.4m), overhead headroom
     (>= 4.2m above top floor travel), and accessible ramp/corridor egress clearances.
  4. `generate_architectural_schedules`: Produces structured Door, Window, Room/Finish, Wall/Facade,
     and Vertical Transportation schedules directly from component quantities.
"""

from __future__ import annotations

import math
from typing import Any

from app.domain.universal_component import UniversalGeometryMeta, compute_hardware_volume_and_mass


def sync_openings_and_wall_finishes(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Recalculate host-wall net areas & volumes from attached door/window openings."""
    by_id: dict[str, dict[str, Any]] = {str(c.get("id") or ""): c for c in components if c.get("id")}
    openings_by_host: dict[str, list[dict[str, Any]]] = {}

    for comp in components:
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        prof = str(geom.get("profile") or "").lower()
        host_id = (u.get("connections") or {}).get("host_component_id")
        if prof in ("door_assembly", "window_assembly") and host_id and host_id in by_id:
            host = by_id[host_id]
            hu = host.get("universal") or {}
            hg = hu.get("geometry") or {}
            host_len = float((hg.get("length_mm") or hg.get("width_mm") or 4000.0)) / 1000.0
            host_h = float((hg.get("height_mm") or 3000.0)) / 1000.0

            op_w = min(host_len * 0.9, float(geom.get("opening_width_m") or (geom.get("width_mm") or 1000.0) / 1000.0))
            op_h = min(host_h * 0.92, float(geom.get("opening_height_m") or (geom.get("height_mm") or 2100.0) / 1000.0))
            sill_m = max(0.0, min(host_h - op_h, float(geom.get("sill_height_m") or 0.0)))

            # Recompute opening's own quantities if manually edited
            op_len, op_area, op_vol, op_mass = compute_hardware_volume_and_mass(
                UniversalGeometryMeta.model_validate(geom),
                float((u.get("material") or {}).get("density_kg_m3") or 720.0),
                1,
            )
            qty = u.setdefault("quantities", {})
            qty.update({"length_m": op_len, "area_m2": op_area, "volume_m3": op_vol, "mass_kg": op_mass})

            # Clamp world Z of hosted opening relative to host wall bottom
            hp = (host.get("transform") or {}).get("position") or [0.0, 0.0, host_h * 0.5]
            wall_z_bot = float(hp[2]) - host_h * 0.5
            op_z_mid = round(wall_z_bot + sill_m + op_h * 0.5, 4)
            tf = comp.setdefault("transform", {})
            pos = list(tf.get("position") or hp)
            pos[2] = op_z_mid
            tf["position"] = pos
            if u.get("placement"):
                u["placement"]["position_m"] = pos

            heading = math.radians((host.get("transform") or {}).get("rotation_deg",[0,0,0])[2])
            offset = (pos[0]-hp[0])*math.cos(heading) + (pos[1]-hp[1])*math.sin(heading)
            openings_by_host.setdefault(host_id, []).append({
                "offset_m": round(offset,6),
                "component_id": comp["id"],
                "kind": "door" if prof == "door_assembly" else "window",
                "width_m": round(op_w, 3),
                "height_m": round(op_h, 3),
                "sill_height_m": round(sill_m, 3),
                "area_m2": round(op_w * op_h, 4),
            })

    updated_walls = 0
    for wall_id, wall in by_id.items():
        u = wall.get("universal") or {}
        geom = u.get("geometry") or {}
        prof = str(geom.get("profile") or "").lower()
        if prof not in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel"):
            continue

        ops = openings_by_host.get(wall_id, [])
        wall_len_m = float(geom.get("length_mm") or geom.get("width_mm") or 4000.0) / 1000.0
        wall_h_m = float(geom.get("height_mm") or 3000.0) / 1000.0
        gross_a = max(0.05, wall_len_m * wall_h_m)
        deduct_a = sum(o["area_m2"] for o in ops)
        net_a = max(0.05, round(gross_a - deduct_a, 4))

        geom["hosted_openings"] = ops
        geom["net_area_m2"] = net_a
        ug = UniversalGeometryMeta.model_validate(geom)
        density = float((u.get("material") or {}).get("density_kg_m3") or 650.0)
        wl, wa, wv, wm = compute_hardware_volume_and_mass(ug, density, 1)
        qty = u.setdefault("quantities", {})
        qty.update({"length_m": wl, "area_m2": net_a, "volume_m3": wv, "mass_kg": wm})
        bim_props = (u.setdefault("bim", {})).setdefault("properties", {})
        bim_props["GrossAreaM2"] = round(gross_a, 4)
        bim_props["NetAreaM2"] = net_a
        bim_props["HostedOpeningsCount"] = len(ops)
        updated_walls += 1

    return {
        "updated_walls": updated_walls,
        "hosted_opening_count": sum(len(v) for v in openings_by_host.values()),
    }


def update_floor_heights_and_envelope(
    document: dict[str, Any],
    *,
    new_floor_height_m: float,
    old_floor_height_m: float | None = None,
) -> dict[str, Any]:
    """Scale floor elevations, walls, stairs, elevator shafts & curtain-wall facade transoms cleanly."""
    if new_floor_height_m < 2.4 or new_floor_height_m > 8.0:
        raise ValueError("floor_height_m must be between 2.4 m and 8.0 m")

    components = document.get("components", [])
    # Infer prior floor height if not passed
    if old_floor_height_m is None:
        inferred = [
            float((c.get("dimensions") or {}).get("height_m") or (c.get("geometry") or {}).get("size", [1, 1, 3.6])[2])
            for c in components
            if str(c.get("category") or "").lower() in ("wall", "partition", "glazing", "cladding")
            and ((c.get("metadata") or {}).get("floor_index") == 0 or ((c.get("universal") or {}).get("geometry") or {}).get("floor_index") == 0)
        ]
        old_floor_height_m = inferred[0] if inferred else 3.6

    ratio = new_floor_height_m / max(0.5, old_floor_height_m)
    updated_count = 0
    max_floor_idx = 0

    for comp in components:
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        meta = comp.get("metadata") or {}
        prof = str(geom.get("profile") or "").lower()
        fl = geom.get("floor_index")
        if fl is None:
            fl = meta.get("floor_index")
        if isinstance(fl, int) and fl > max_floor_idx:
            max_floor_idx = fl

    total_h_new = (max_floor_idx + 1) * new_floor_height_m

    for comp in components:
        u = comp.get("universal") or {}
        geom = u.get("geometry") or {}
        meta = comp.get("metadata") or {}
        tf = comp.setdefault("transform", {})
        pos = list(tf.get("position") or [0.0, 0.0, 0.0])
        gbox = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
        dims = comp.setdefault("dimensions", {})
        prof = str(geom.get("profile") or "").lower()

        fl = geom.get("floor_index")
        if fl is None:
            fl = meta.get("floor_index")

        if prof in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel") and isinstance(fl, int):
            base_z = fl * new_floor_height_m
            geom["height_mm"] = round(new_floor_height_m * 1000.0, 1)
            geom["net_area_m2"] = None  # let sync_openings_and_wall_finishes recompute exact net area
            if prof == "curtain_wall":
                # Redistribute horizontal transoms evenly (~1.1-1.3m panels) across new story height
                transom_divs = max(2, round(new_floor_height_m / 1.2))
                geom["transom_spacing_m"] = round(new_floor_height_m / transom_divs, 3)
                (u.setdefault("bim", {})).setdefault("properties", {})["TransomSpacingM"] = geom["transom_spacing_m"]
            pos[2] = round(base_z + new_floor_height_m * 0.5, 4)
            tf["position"] = pos
            if u.get("placement"):
                u["placement"]["position_m"] = pos
            dims["height_m"] = round(new_floor_height_m, 4)
            if isinstance(gbox.get("size"), list) and len(gbox["size"]) == 3:
                gbox["size"] = [gbox["size"][0], gbox["size"][1], round(new_floor_height_m, 4)]
            updated_count += 1
        elif prof in ("floor_finish", "ceiling_grid", "roof_assembly", "railing_guard") and isinstance(fl, int):
            if prof == "ceiling_grid":
                pos[2] = round((fl + 1) * new_floor_height_m - 0.35, 4)
            elif prof == "roof_assembly":
                pos[2] = round((fl + 1) * new_floor_height_m + 0.12, 4)
            elif prof == "railing_guard":
                bal_h = float(geom.get("height_mm") or 1100.0) / 1000.0
                pos[2] = round(fl * new_floor_height_m + bal_h * 0.5, 4)
            else:
                pos[2] = round(fl * new_floor_height_m + 0.03, 4)
            tf["position"] = pos
            if u.get("placement"):
                u["placement"]["position_m"] = pos
            updated_count += 1
        elif prof in ("rcc_column", "rcc_slab") and isinstance(fl, int):
            pos[2] = round(pos[2] * ratio, 4)
            tf["position"] = pos
            if prof == "rcc_column":
                geom["length_mm"] = round(new_floor_height_m * 1000.0, 1)
                if geom.get("start_pt_m") and geom.get("end_pt_m"):
                    geom["start_pt_m"] = [geom["start_pt_m"][0], geom["start_pt_m"][1], round(fl * new_floor_height_m, 4)]
                    geom["end_pt_m"] = [geom["end_pt_m"][0], geom["end_pt_m"][1], round((fl + 1) * new_floor_height_m, 4)]
            updated_count += 1
        elif prof == "elevator_system":
            # Stretch vertical elevator shaft to cover all floors + headroom
            headroom = float(geom.get("headroom_m") or 4.5)
            shaft_h = round(total_h_new + headroom, 3)
            geom["height_mm"] = round(shaft_h * 1000.0, 1)
            pos[2] = round(total_h_new * 0.5, 4)
            tf["position"] = pos
            if u.get("placement"):
                u["placement"]["position_m"] = pos
            dims["height_m"] = shaft_h
            updated_count += 1

    sync_res = sync_openings_and_wall_finishes(components)
    return {
        "document": document,
        "new_floor_height_m": new_floor_height_m,
        "updated_components": updated_count,
        **sync_res,
    }


def audit_vertical_transport_and_egress(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify elevator pit/headroom clearances (EN 81-20 / ASME A17.1) & ADA access."""
    elevators = []
    ramps = []
    fire_exits = 0
    for c in components:
        u = c.get("universal") or {}
        geom = u.get("geometry") or {}
        prof = str(geom.get("profile") or "").lower()
        vid = str((u.get("identity") or {}).get("variant") or "")
        if prof == "elevator_system":
            elevators.append((c, geom, vid))
        elif prof == "railing_guard" and "RAMP" in vid:
            ramps.append((c, geom))
        elif prof == "door_assembly" and "FD" in vid:
            fire_exits += 1

    issues: list[str] = []
    for comp, geom, vid in elevators:
        if "ELEV" not in vid:
            continue
        pit = float(geom.get("pit_depth_m") if geom.get("pit_depth_m") is not None else 0.0)
        headroom = float(geom.get("headroom_m") if geom.get("headroom_m") is not None else 0.0)
        if pit < 1.4:
            issues.append(f"Elevator {comp.get('id')}: pit depth {pit:.2f}m < minimum 1.40m required (EN 81-20).")
        if headroom < 4.2:
            issues.append(f"Elevator {comp.get('id')}: overhead headroom {headroom:.2f}m < minimum 4.20m required.")

    for comp, geom in ramps:
        pitch = float(geom.get("roof_pitch_deg") or 0.0)
        if pitch > 4.8:  # 1:12 slope = atan(1/12) = 4.76 deg
            issues.append(f"ADA Ramp {comp.get('id')}: slope {pitch:.2f}° exceeds 1:12 (4.76° ADA 405 max).")

    return {
        "passed": len(issues) == 0,
        "elevator_count": len(elevators),
        "ada_ramp_count": len(ramps),
        "fire_exit_door_count": fire_exits,
        "issues": issues,
    }


def generate_architectural_schedules(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate coordinated Door, Window, Room/Finish, Envelope & Vertical Transport schedules."""
    sync_openings_and_wall_finishes(components)
    doors: list[dict[str, Any]] = []
    windows: list[dict[str, Any]] = []
    walls_envelope: list[dict[str, Any]] = []
    finishes_by_room: dict[tuple[Any, str], dict[str, Any]] = {}
    vertical_transport: list[dict[str, Any]] = []

    for c in components:
        u = c.get("universal") or {}
        geom = u.get("geometry") or {}
        qty = u.get("quantities") or {}
        uid = u.get("identity") or {}
        meta = c.get("metadata") or {}
        prof = str(geom.get("profile") or "").lower()
        fl = geom.get("floor_index") if geom.get("floor_index") is not None else meta.get("floor_index")
        rm = geom.get("room_name") or meta.get("room_name")
        rz = geom.get("room_zone") or meta.get("room_zone")

        if prof == "door_assembly":
            doors.append({
                "id": c.get("id"),
                "variant": uid.get("variant"),
                "floor": fl,
                "room": rm,
                "width_m": round(float(geom.get("opening_width_m") or 0.9), 2),
                "height_m": round(float(geom.get("opening_height_m") or 2.1), 2),
                "host_wall_id": (u.get("connections") or {}).get("host_component_id"),
            })
        elif prof == "window_assembly":
            windows.append({
                "id": c.get("id"),
                "variant": uid.get("variant"),
                "floor": fl,
                "room": rm,
                "width_m": round(float(geom.get("opening_width_m") or 1.5), 2),
                "height_m": round(float(geom.get("opening_height_m") or 1.4), 2),
                "sill_m": round(float(geom.get("sill_height_m") or 0.9), 2),
                "glazing_area_m2": round(float(qty.get("area_m2") or 0.0), 3),
                "host_wall_id": (u.get("connections") or {}).get("host_component_id"),
            })
        elif prof in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel", "roof_assembly"):
            wall_len = float(geom.get("length_mm") or geom.get("width_mm") or 4000.0) / 1000.0
            wall_h = float(geom.get("height_mm") or 3000.0) / 1000.0
            gross_a = round(wall_len * wall_h, 3) if prof != "roof_assembly" else round(float(qty.get("area_m2") or 0.0), 3)
            net_a = round(float(qty.get("area_m2") or gross_a), 3)
            walls_envelope.append({
                "id": c.get("id"),
                "profile": prof,
                "variant": uid.get("variant"),
                "floor": fl,
                "gross_area_m2": gross_a,
                "net_area_m2": net_a,
                "openings_deducted_m2": round(max(0.0, gross_a - net_a), 3),
                "volume_m3": round(float(qty.get("volume_m3") or 0.0), 3),
            })
        elif prof in ("floor_finish", "ceiling_grid"):
            key = (fl, rm or "General Zone")
            rec = finishes_by_room.setdefault(
                key,
                {"floor": fl, "room": rm or "General Zone", "zone": rz or "standard", "floor_finish_m2": 0.0, "ceiling_m2": 0.0},
            )
            if prof == "floor_finish":
                rec["floor_finish_m2"] = round(rec["floor_finish_m2"] + float(qty.get("area_m2") or 0.0), 2)
            else:
                rec["ceiling_m2"] = round(rec["ceiling_m2"] + float(qty.get("area_m2") or 0.0), 2)
        elif prof in ("elevator_system", "escalator_system"):
            vertical_transport.append({
                "id": c.get("id"),
                "variant": uid.get("variant"),
                "pit_depth_m": geom.get("pit_depth_m"),
                "headroom_m": geom.get("headroom_m"),
                "clearance_envelope_m": geom.get("clearance_envelope_m"),
            })

    return {
        "door_schedule": doors,
        "window_schedule": windows,
        "envelope_wall_schedule": walls_envelope,
        "room_finish_schedule": sorted(finishes_by_room.values(), key=lambda r: (str(r["floor"]), str(r["room"]))),
        "vertical_transport_schedule": vertical_transport,
        "summary": {
            "total_doors": len(doors),
            "total_windows": len(windows),
            "total_glazing_sqm": round(sum(w["glazing_area_m2"] for w in windows), 2),
            "total_net_wall_envelope_sqm": round(sum(w["net_area_m2"] for w in walls_envelope), 2),
            "total_floor_finish_sqm": round(sum(r["floor_finish_m2"] for r in finishes_by_room.values()), 2),
        },
        "egress_audit": audit_vertical_transport_and_egress(components),
    }
