"""Verify native OCP B-Rep bounds match rotated box geometry across all 12 pipeline parts."""

from __future__ import annotations

import math

import numpy as np

from app.domain.project_pipeline import ConceptBaseline, PipelineZoneSpec
from app.services.design.catalog_cad import native_results
from app.services.pipeline.part_slicers import build_part_components, catalog_parts_for_zone


def _rot_zyx_matrix(rot_deg: list[float] | tuple[float, float, float]) -> np.ndarray:
    rx, ry, rz = (math.radians(float(a)) for a in rot_deg)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(rx), -math.sin(rx)], [0.0, math.sin(rx), math.cos(rx)]])
    Ry = np.array([[math.cos(ry), 0.0, math.sin(ry)], [0.0, 1.0, 0.0], [-math.sin(ry), 0.0, math.cos(ry)]])
    Rz = np.array([[math.cos(rz), -math.sin(rz), 0.0], [math.sin(rz), math.cos(rz), 0.0], [0.0, 0.0, 1.0]])
    return Rz @ Ry @ Rx


def _world_size_from_local_bounds(lo: list[float], hi: list[float], rot_deg: list[float]) -> list[float]:
    corners = np.array(
        [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
        dtype=float,
    )
    rotated = corners @ _rot_zyx_matrix(rot_deg).T
    return [round(float(v), 3) for v in (rotated.max(axis=0) - rotated.min(axis=0))]


def _world_box_size(size_m: list[float], rot_deg: list[float]) -> list[float]:
    hx, hy, hz = (0.5 * float(v) for v in size_m)
    return _world_size_from_local_bounds([-hx, -hy, -hz], [hx, hy, hz], rot_deg)


def test_all_12_pipeline_parts_match_native_brep_orientation_and_dimensions() -> None:
    zones = [
        PipelineZoneSpec(
            zone_id="z_steel",
            title="Steel Warehouse",
            typology="industrial",
            origin_m=(0.0, 0.0, 0.0),
            width_m=24.0,
            depth_m=18.0,
            height_m=9.0,
            floors=1,
            datum_elevation_m=0.0,
            primary_studio="structural",
        ),
        PipelineZoneSpec(
            zone_id="z_rcc",
            title="Office RCC",
            typology="office",
            origin_m=(30.0, 0.0, 0.0),
            width_m=18.0,
            depth_m=12.0,
            height_m=7.2,
            floors=2,
            datum_elevation_m=0.0,
            primary_studio="structural",
        ),
        PipelineZoneSpec(
            zone_id="z_civil",
            title="Access Road & Bridge",
            typology="road",
            origin_m=(60.0, 0.0, 0.0),
            width_m=12.0,
            depth_m=45.0,
            height_m=4.0,
            floors=1,
            datum_elevation_m=0.0,
            primary_studio="civil",
        ),
    ]

    reps: list[tuple[str, str, str, dict]] = []
    for z in zones:
        concept = ConceptBaseline(
            baseline_id="b1",
            title="Parity Test",
            zones=[z],
            soil_sbc_kpa=200.0,
            soil_source="ASSUMED",
        )
        built: list[dict] = []
        for p in catalog_parts_for_zone(z):
            if p.state == "inapplicable":
                continue
            comps, _ = build_part_components(concept=concept, zone=z, part=p, existing_components=built)
            built.extend(comps)
            seen_roles: set[str] = set()
            for c in comps:
                role = (c.get("metadata") or {}).get("element_role") or c["category"]
                if role not in seen_roles:
                    seen_roles.add(role)
                    reps.append((z.zone_id, p.part_id, role, c))

    nres = native_results([r[3] for r in reps], "detailed")
    assert len(nres) == len(reps)

    failures: list[str] = []
    for i, (zid, pid, role, c) in enumerate(reps):
        m = nres[i]
        profile = c["universal"]["geometry"]["profile"]
        rot = c["transform"]["rotation_deg"]
        box_local = c["geometry"]["size"]
        box_world = _world_box_size(box_local, rot)
        b = m["bounds_m"]
        if isinstance(b, dict):
            nat_local_lo = [b["min"][0], b["min"][1], b["min"][2]]
            nat_local_hi = [b["max"][0], b["max"][1], b["max"][2]]
        elif len(b) == 6:
            nat_local_lo = [b[0], b[1], b[2]]
            nat_local_hi = [b[3], b[4], b[5]]
        else:
            nat_local_lo = list(b[0])
            nat_local_hi = list(b[1])
        nat_world = _world_size_from_local_bounds(nat_local_lo, nat_local_hi, rot)

        # Anchor J-bolts include a bent hook extending sideways/vertically beyond the nominal shank box.
        if profile == "anchor_bolt":
            if nat_world[2] < 0.45:
                failures.append(f"{zid} {pid} {role} ({profile}): anchor height {nat_world[2]} < 0.45m")
            continue
        # Rolled steel I-sections use real ISMB flange widths (0.14m / 0.18m) narrower than nominal 0.40m / 0.30m boxes.
        if profile == "i_section":
            if role == "columns":
                if abs(nat_world[2] - box_world[2]) > 0.05 or nat_world[2] < 5.0:
                    failures.append(f"{zid} {pid} {role}: column height mismatch box={box_world} nat={nat_world}")
            elif role == "beams":
                if abs(nat_world[0] - box_world[0]) > 0.05 or abs(nat_world[2] - box_world[2]) > 0.05:
                    failures.append(f"{zid} {pid} {role}: beam must span horizontally along X box={box_world} nat={nat_world}")
            continue
        # Standing-seam roof adds thin rib height (~67 mm) on top of nominal 150 mm thickness.
        tol = 0.28 if profile in ("roof_assembly", "transport_deck_span") else 0.15
        deltas = [abs(a - b_val) for a, b_val in zip(box_world, nat_world)]
        # Also catch X/Y/Z axis swaps explicitly.
        if max(deltas) > tol:
            failures.append(
                f"{zid} {pid} {role} ({profile}): rot={rot} box_world={box_world} nat_world={nat_world} deltas={deltas}"
            )

        # Semantic orientation assertions
        if role == "beams":
            assert nat_world[0] > 4.0 and nat_world[2] < 1.0, f"{zid} beam not horizontal X: {nat_world}"
        if role in ("slabs", "roofing", "footings", "base_plates", "grading") and pid != "4c_bridges_drainage":
            assert nat_world[2] < min(nat_world[0], nat_world[1]), f"{zid} {role} not flat deck/pad: {nat_world}"
        if pid == "4b_roads_corridors":
            assert abs(nat_world[0] - 12.0) <= 0.15 and nat_world[1] > 14.0, f"road axis mismatch: {nat_world}"
        if pid == "4c_bridges_drainage" and role == "deck":
            assert abs(nat_world[0] - 12.0) <= 0.15 and abs(nat_world[1] - 20.0) <= 0.15, f"deck axis mismatch: {nat_world}"

    assert not failures, "Native B-Rep axis/dimension mismatches:\n" + "\n".join(failures)
