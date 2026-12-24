"""Comprehensive tests for the Wave 1 Universal CAD Document Kernel."""

from __future__ import annotations

import json
import math
from pathlib import Path
import time

import ezdxf
import pytest
from pydantic import ValidationError
from shapely.geometry import LineString, Polygon

from app.services.cad_kernel import (
    BUILTIN_CTB_TABLES,
    ISO_128_20_LINEWEIGHTS_MM,
    XDATA_APPID,
    Arc2D,
    BSpline2D,
    BlockAttrDef,
    BlockDef,
    BlockInsert,
    CadCommandDispatcher,
    CadConstraint,
    CadDocumentV1,
    CadSheetSpec,
    CadToolOpEnvelope,
    Circle2D,
    CommandParseError,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    HandleAllocator,
    Hatch2D,
    Leader2D,
    Line2D,
    MText2D,
    Opening2D,
    PolyVertex2D,
    Polyline2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    SpatialIndex,
    Text2D,
    UnderlayRef2D,
    Wall2D,
    WallLayerSpec,
    arc_points_to_bulge,
    bulge_to_arc,
    chamfer_lines,
    check_ada_turning_circles,
    compute_dimension_measurement,
    compute_egress_travel_paths,
    decode_struvo_xdata,
    detect_rooms_from_walls,
    diff_dxf_against_kernel,
    encode_struvo_xdata,
    entity_visible_at_scale,
    evaluate_bspline,
    evaluate_document_topology,
    export_to_dxf,
    extend_entity,
    fillet_lines,
    import_from_dxf,
    intersect_entities,
    mirror_entity,
    offset_polyline,
    parse_command_line,
    parse_coord_token,
    polar_array,
    recompute_dependents,
    rectangular_array,
    register_reportlab_cad_font,
    resolve_annotative_height_m,
    resolve_cad_font,
    resolve_plot_pen,
    resolve_wall_joins,
    rotate_entity,
    scale_entity,
    snap_iso_lineweight_mm,
    solve_constraints,
    solve_osnap,
    tessellate_bulge_segment,
    trim_entity,
    verify_cad_sheet_geometry,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cad2d_conformance_cases.json"


@pytest.fixture(scope="module")
def conformance_cases() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 1. Models & 2D Verification
# ---------------------------------------------------------------------------


def test_strict_model_forbids_extra_and_non_finite() -> None:
    with pytest.raises(ValidationError):
        Line2D(start=(0.0, 0.0), end=(1.0, 0.0), bogus_extra=123)  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        Line2D(start=(float("nan"), 0.0), end=(1.0, 0.0))

    with pytest.raises(ValidationError):
        CadDocumentV1(metadata={"bad_inf": float("inf")})


def test_verify_cad_sheet_geometry_passes_and_catches_defects() -> None:
    doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23, height_m=3.2),
        ],
        openings=[
            Opening2D(entity_id="d1", host_wall_id="w1", opening_kind="door", offset_m=0.0, width_m=0.9),
        ],
        entities=[
            Line2D(entity_id="l1", start=(0.0, 0.0), end=(3.0, 4.0)),
            Dimension2D(entity_id="dim1", dim_kind="aligned", p1=(0.0, 0.0), p2=(6.0, 0.0)),
        ],
    )
    rep = verify_cad_sheet_geometry(doc)
    assert rep["passed"] is True
    assert rep["errors"] == []

    # Missing opening host wall
    bad_op = CadDocumentV1(
        walls=[Wall2D(entity_id="w1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.2)],
        openings=[Opening2D(entity_id="d1", host_wall_id="missing_wall", width_m=0.9)],
    )
    rep_bad = verify_cad_sheet_geometry(bad_op)
    assert rep_bad["passed"] is False
    assert rep_bad["checks"]["openings"] is False

    # Degenerate zero-length wall & zero-span dimension
    bad_wall = CadDocumentV1(
        walls=[Wall2D(entity_id="w_deg", start=(1.0, 1.0), end=(1.0, 1.0), thickness_m=0.2)],
        entities=[Dimension2D(entity_id="d_deg", dim_kind="aligned", p1=(2.0, 2.0), p2=(2.0, 2.0))],
    )
    rep_deg = verify_cad_sheet_geometry(bad_wall)
    assert rep_deg["passed"] is False
    assert rep_deg["checks"]["walls"] is False
    assert rep_deg["checks"]["dimensions"] is False


# ---------------------------------------------------------------------------
# 2. Identity, Monotonic Handles & STRUVO_CAD2D XDATA
# ---------------------------------------------------------------------------


def test_identity_handle_allocator_and_chunked_xdata() -> None:
    alloc = HandleAllocator()
    assert alloc.allocate() == "100"
    assert alloc.allocate() == "101"
    assert alloc.allocate("1A0") == "1A0"
    assert alloc.allocate() == "1A1"

    long_note = "Architectural cavity wall assembly " * 25
    payload = {
        "entity_id": "wall_001",
        "kind": "wall",
        "dxf_handle": "1A0",
        "thickness_m": 0.30,
        "notes": long_note,
    }
    tags = encode_struvo_xdata(payload)
    for code, val in tags:
        if code == 1000:
            assert len(val) <= 255
    decoded = decode_struvo_xdata(tags)
    assert decoded["entity_id"] == "wall_001"
    assert decoded["kind"] == "wall"
    assert decoded["notes"] == long_note


# ---------------------------------------------------------------------------
# 3. Geometry Kernels, Conformance Bulge Arcs & OSNAP
# ---------------------------------------------------------------------------


def test_conformance_bulge_arcs_and_sagitta(conformance_cases: dict) -> None:
    for case in conformance_cases["bulge_arcs"]:
        p0 = tuple(case["start"])
        p1 = tuple(case["end"])
        bulge = float(case["bulge"])
        exp = case["expected"]

        arc = bulge_to_arc(p0, p1, bulge)
        assert arc.center[0] == pytest.approx(exp["center"][0], abs=1e-6)
        assert arc.center[1] == pytest.approx(exp["center"][1], abs=1e-6)
        assert arc.radius_m == pytest.approx(exp["radius_m"], abs=1e-6)
        assert arc.sweep_deg == pytest.approx(exp["sweep_deg"], abs=1e-6)
        assert arc.arc_length_m == pytest.approx(exp["arc_length_m"], abs=1e-6)

        pts = tessellate_bulge_segment(p0, p1, bulge, max_sagitta_m=exp["max_sagitta_tessellation_m"])
        if "min_tessellated_segments" in exp:
            assert len(pts) - 1 >= exp["min_tessellated_segments"]

        # Verify actual sagitta <= 5 mm on every chord
        for i in range(len(pts) - 1):
            mx = 0.5 * (pts[i][0] + pts[i + 1][0])
            my = 0.5 * (pts[i][1] + pts[i + 1][1])
            sag = arc.radius_m - math.hypot(mx - arc.center[0], my - arc.center[1])
            assert sag <= exp["max_sagitta_tessellation_m"] + 1e-9

        # Check pairwise AABB IoU < 0.88 for F10 duplicate guard
        if "max_pairwise_aabb_iou" in exp:
            for i in range(len(pts) - 2):
                a0, a1 = pts[i], pts[i + 1]
                b0, b1 = pts[i + 1], pts[i + 2]
                ax0, ax1 = min(a0[0], a1[0]) - 0.1, max(a0[0], a1[0]) + 0.1
                ay0, ay1 = min(a0[1], a1[1]) - 0.1, max(a0[1], a1[1]) + 0.1
                bx0, bx1 = min(b0[0], b1[0]) - 0.1, max(b0[0], b1[0]) + 0.1
                by0, by1 = min(b0[1], b1[1]) - 0.1, max(b0[1], b1[1]) + 0.1
                inter = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
                area_a = (ax1 - ax0) * (ay1 - ay0)
                area_b = (bx1 - bx0) * (by1 - by0)
                iou = inter / max(1e-9, area_a + area_b - inter)
                assert iou < exp["max_pairwise_aabb_iou"]

    # Round-trip arc_points_to_bulge
    b_check = arc_points_to_bulge((2.0, 0.0), (0.0, 0.0), (4.0, 0.0), ccw=False)
    assert abs(b_check) == pytest.approx(1.0, abs=1e-6)


def test_geometry_bspline_modify_and_osnap() -> None:
    pts = evaluate_bspline([(0.0, 0.0), (1.0, 3.0), (3.0, 3.0), (4.0, 0.0)], degree=3, num_samples=33)
    assert len(pts) == 33
    assert pts[0] == pytest.approx((0.0, 0.0), abs=1e-6)
    assert pts[-1] == pytest.approx((4.0, 0.0), abs=1e-6)

    l1 = Line2D(entity_id="l1", start=(0.0, 0.0), end=(6.0, 0.0))
    l2 = Line2D(entity_id="l2", start=(3.0, -2.0), end=(3.0, 4.0))
    hits = intersect_entities(l1, l2)
    assert len(hits) == 1
    assert hits[0] == pytest.approx((3.0, 0.0), abs=1e-6)

    # Fillet & chamfer
    fa = Line2D(entity_id="fa", start=(0.0, 0.0), end=(5.0, 0.0))
    fb = Line2D(entity_id="fb", start=(5.0, 0.0), end=(5.0, 5.0))
    ta, tb, arc = fillet_lines(fa, fb, radius_m=1.0)
    assert arc is not None
    assert arc.radius_m == pytest.approx(1.0)
    assert ta.end == pytest.approx((4.0, 0.0), abs=1e-6)
    assert tb.start == pytest.approx((5.0, 1.0), abs=1e-6)

    ca, cb, ch = chamfer_lines(fa, fb, 1.0, 1.5)
    assert ca.end == pytest.approx((4.0, 0.0), abs=1e-6)
    assert cb.start == pytest.approx((5.0, 1.5), abs=1e-6)
    assert ch.start == pytest.approx((4.0, 0.0), abs=1e-6)

    # Trim & extend
    trimmed = trim_entity(l1, [l2], pick_point=(5.0, 0.0))
    assert trimmed.end == pytest.approx((3.0, 0.0), abs=1e-6)

    short_l = Line2D(entity_id="ls", start=(0.0, 1.0), end=(1.0, 1.0))
    extended = extend_entity(short_l, [l2], pick_point=(1.0, 1.0))
    assert extended.end == pytest.approx((3.0, 1.0), abs=1e-6)

    # Offset, rotate, scale, mirror, arrays
    off = offset_polyline([(0.0, 0.0), (4.0, 0.0)], 0.5, side_point=(2.0, 1.0))
    assert off[0][1] == pytest.approx(0.5, abs=1e-6)

    rot = rotate_entity(Line2D(entity_id="lr", start=(1.0, 0.0), end=(2.0, 0.0)), (0.0, 0.0), 90.0)
    assert rot.start == pytest.approx((0.0, 1.0), abs=1e-6)

    scl = scale_entity(Circle2D(entity_id="cs", center=(1.0, 1.0), radius_m=2.0), (0.0, 0.0), 1.5)
    assert scl.center == pytest.approx((1.5, 1.5), abs=1e-6)
    assert scl.radius_m == pytest.approx(3.0, abs=1e-6)

    mir = mirror_entity(Line2D(entity_id="lm", start=(1.0, 2.0), end=(3.0, 4.0)), (0.0, 0.0), (5.0, 0.0))
    assert mir.start == pytest.approx((1.0, -2.0), abs=1e-6)

    rect_arr = rectangular_array([l1], rows=2, cols=3, row_spacing_m=2.0, col_spacing_m=10.0)
    assert len(rect_arr) == 5

    pol_arr = polar_array([l1], center=(0.0, 0.0), count=4, total_angle_deg=360.0)
    assert len(pol_arr) == 3

    # OSNAP solver modes
    c_ent = Circle2D(entity_id="c1", center=(10.0, 10.0), radius_m=2.0)
    txt_ent = Text2D(entity_id="t1", position=(8.0, 8.0), text="N")
    ents = [l1, l2, c_ent, txt_ent]
    assert solve_osnap((0.05, 0.02), ents, modes=["endpoint"]).point == pytest.approx((0.0, 0.0))
    assert solve_osnap((3.02, 0.02), ents, modes=["intersection"]).mode == "intersection"
    assert solve_osnap((1.5, 0.05), [Line2D(entity_id="lx", start=(0.0, 0.0), end=(3.0, 0.0))], modes=["midpoint"]).point == pytest.approx((1.5, 0.0))
    assert solve_osnap((10.05, 10.02), ents, modes=["center"]).point == pytest.approx((10.0, 10.0))
    assert solve_osnap((8.02, 8.01), ents, modes=["node"]).mode == "node"
    perp_hit = solve_osnap((2.0, 0.05), [l1], modes=["perpendicular"], ref_point=(2.0, 5.0))
    assert perp_hit is not None and perp_hit.point == pytest.approx((2.0, 0.0), abs=1e-6)
    assert solve_osnap((1.2, 0.04), [l1], modes=["nearest"]).point == pytest.approx((1.2, 0.0), abs=1e-6)


# ---------------------------------------------------------------------------
# 4. Priority Wall Topology, Room Flood-Fill, ADA & Egress Overlays
# ---------------------------------------------------------------------------


def test_conformance_wall_joins_and_jamb_wrapping(conformance_cases: dict) -> None:
    case1 = conformance_cases["wall_joins"][0]
    walls1 = [Wall2D.model_validate(w) for w in case1["walls"]]
    # Enable jamb wrapping on outer brick leaf and add an opening
    walls1[0].wall_layers[0].wraps_at_openings = True
    op1 = Opening2D(entity_id="d_south", host_wall_id="w_south", opening_kind="door", offset_m=0.0, width_m=1.0)
    res1 = resolve_wall_joins(walls1, openings=[op1])
    assert res1["is_valid"] is True
    assert res1["joined_node_count"] >= 1
    assert res1["jamb_wrap_supported"] is True
    assert "d_south" in res1["jamb_wrapped_openings"]
    # Without opening, L-corner union is clean and valid
    res1_no_op = resolve_wall_joins(walls1)
    assert res1_no_op["is_valid"] is True
    assert 3.15 <= res1_no_op["total_area_m2"] <= 3.35

    # Case 2: T-junction priority cut: interior partition stops at y = 0.15 core face
    case2 = conformance_cases["wall_joins"][1]
    walls2 = [Wall2D.model_validate(w) for w in case2["walls"]]
    res2 = resolve_wall_joins(walls2)
    assert res2["is_valid"] is True
    assert len(res2["t_junctions"]) >= 1
    w_int_geom = res2["per_wall_geometries"]["w_int"]
    assert w_int_geom.bounds[1] == pytest.approx(case2["expected"]["interior_stops_at_core_y_m"], abs=1e-4)
    brick_outer_geom = res2["layer_unions"]["brick_outer"]
    assert brick_outer_geom.bounds[0] == pytest.approx(0.0, abs=1e-4)
    assert brick_outer_geom.bounds[2] == pytest.approx(10.0, abs=1e-4)


def test_room_flood_fill_ada_and_egress_overlays() -> None:
    # 10m x 6m building split at x=6.0 into Room A (6x6, large) and Room B (4x6 -> narrow strip test)
    walls = [
        Wall2D(entity_id="w_s", start=(0.0, 0.0), end=(10.0, 0.0), thickness_m=0.20, is_exterior=True),
        Wall2D(entity_id="w_e", start=(10.0, 0.0), end=(10.0, 6.0), thickness_m=0.20, is_exterior=True),
        Wall2D(entity_id="w_n", start=(10.0, 6.0), end=(0.0, 6.0), thickness_m=0.20, is_exterior=True),
        Wall2D(entity_id="w_w", start=(0.0, 6.0), end=(0.0, 0.0), thickness_m=0.20, is_exterior=True),
        Wall2D(entity_id="w_mid", start=(6.0, 0.0), end=(6.0, 6.0), thickness_m=0.15, is_exterior=False),
        # Narrow closet partition inside Room B (x=8.8..10.0 -> width < 1.5 m!)
        Wall2D(entity_id="w_closet", start=(8.8, 0.0), end=(8.8, 6.0), thickness_m=0.12, is_exterior=False),
    ]
    openings = [
        Opening2D(entity_id="d_exit", host_wall_id="w_s", opening_kind="door", offset_m=-2.0, width_m=1.0, is_exit=True, tag="EX1"),
        Opening2D(entity_id="d_mid", host_wall_id="w_mid", opening_kind="door", offset_m=0.0, width_m=0.9, tag="D2"),
        Opening2D(entity_id="d_cls", host_wall_id="w_closet", opening_kind="door", offset_m=0.0, width_m=0.9, tag="D3"),
    ]
    doc = CadDocumentV1(walls=walls, openings=openings)
    topo = evaluate_document_topology(doc, max_egress_travel_m=45.0)
    assert len(doc.rooms) == 3

    ada_by_room = {r["room_id"]: r for r in topo["ada"]["room_checks"]}
    # Two main rooms fit 1500 mm turning circle, narrow closet (~1.04m clear width) fails
    passed_count = sum(1 for r in ada_by_room.values() if r["passed"])
    failed_count = sum(1 for r in ada_by_room.values() if not r["passed"])
    assert passed_count == 2
    assert failed_count == 1
    assert len(topo["ada"]["door_checks"]) == 3

    # All 3 rooms have finite walkable egress paths through doors to exit d_exit
    egress = topo["egress"]
    assert egress["passed"] is True
    assert len(egress["paths"]) == 3
    for p in egress["paths"]:
        assert p["passed"] is True
        assert 0.5 <= p["travel_distance_m"] <= 20.0
        assert len(p["polyline"]) >= 2


# ---------------------------------------------------------------------------
# 5. Bounded Gauss-Newton Constraint Solver
# ---------------------------------------------------------------------------


def test_conformance_constraints_and_culprits(conformance_cases: dict) -> None:
    # Case 1: Right triangle 3-4-5
    c1 = conformance_cases["constraints"][0]
    doc1 = CadDocumentV1(
        entities=[
            Line2D(entity_id="l1", start=tuple(c1["entities"][0]["start"]), end=tuple(c1["entities"][0]["end"])),
            Line2D(entity_id="l2", start=tuple(c1["entities"][1]["start"]), end=tuple(c1["entities"][1]["end"])),
        ],
        constraints=[CadConstraint.model_validate(c) for c in c1["constraints"]],
    )
    res1 = solve_constraints(doc1)
    assert res1.solved is True
    assert res1.residual_m <= c1["expected"]["max_residual_m"]
    assert res1.dof_remaining == c1["expected"]["dof"]
    assert doc1.entities[0].end == pytest.approx(tuple(c1["expected"]["l1_end"]), abs=1e-6)  # type: ignore[union-attr]
    assert doc1.entities[1].end == pytest.approx(tuple(c1["expected"]["l2_end"]), abs=1e-6)  # type: ignore[union-attr]

    # Case 2: Overconstrained conflicting distances
    c2 = conformance_cases["constraints"][1]
    doc2 = CadDocumentV1(
        entities=[
            Line2D(entity_id="l1", start=tuple(c2["entities"][0]["start"]), end=tuple(c2["entities"][0]["end"])),
        ],
        constraints=[CadConstraint.model_validate(c) for c in c2["constraints"]],
    )
    res2 = solve_constraints(doc2)
    assert res2.solved is False
    assert set(res2.conflict_culprit_ids) == set(c2["expected"]["conflict_culprits"])

    # Case 3: Parallel, equal_length, radius & tangent constraints
    doc3 = CadDocumentV1(
        entities=[
            Line2D(entity_id="la", start=(0.0, 0.0), end=(4.0, 0.0)),
            Line2D(entity_id="lb", start=(0.0, 2.0), end=(3.5, 2.5)),
            Circle2D(entity_id="c_tan", center=(2.0, 1.5), radius_m=1.0),
        ],
        constraints=[
            CadConstraint(constraint_id="fix_a", kind="fix", entity_ids=["la"], anchor_indices=[0, 1]),
            CadConstraint(constraint_id="fix_b0", kind="fix", entity_ids=["lb"], anchor_indices=[0]),
            CadConstraint(constraint_id="par", kind="parallel", entity_ids=["la", "lb"]),
            CadConstraint(constraint_id="eql", kind="equal_length", entity_ids=["la", "lb"]),
            CadConstraint(constraint_id="rad", kind="radius", entity_ids=["c_tan"], target_value=1.0),
            CadConstraint(constraint_id="fix_cr", kind="fix", entity_ids=["c_tan"], anchor_indices=[1]),
            CadConstraint(constraint_id="tan_a", kind="tangent", entity_ids=["la", "c_tan"]),
        ],
    )
    res3 = solve_constraints(doc3)
    assert res3.solved is True
    assert res3.residual_m <= 1e-7
    assert doc3.entities[1].end == pytest.approx((4.0, 2.0), abs=1e-6)  # type: ignore[union-attr]
    assert abs(doc3.entities[2].center[1]) == pytest.approx(1.0, abs=1e-6)  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 6. Associativity DAG & Dimensions
# ---------------------------------------------------------------------------


def test_associativity_and_conformance_dimensions(conformance_cases: dict) -> None:
    for dcase in conformance_cases["dimensions"]:
        dim = Dimension2D(
            entity_id=dcase["case_id"],
            dim_kind=dcase["dim_kind"],
            p1=tuple(dcase["p1"]),
            p2=tuple(dcase["p2"]),
            p3=tuple(dcase["p3"]) if "p3" in dcase else None,
            offset_m=dcase.get("offset_m", 0.6),
            arrow_style=dcase.get("arrow_style", "_ARCHTICK"),
        )
        val, lbl = compute_dimension_measurement(dim)
        if "expected_value_m" in dcase:
            assert val == pytest.approx(dcase["expected_value_m"], abs=1e-6)
        if "expected_value_deg" in dcase:
            assert val == pytest.approx(dcase["expected_value_deg"], abs=1e-6)
        assert lbl == dcase["expected_label"]

    doc = CadDocumentV1(
        walls=[Wall2D(entity_id="w1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.2)],
        entities=[
            Dimension2D(
                entity_id="dim_w1",
                dim_kind="aligned",
                p1=(0.0, 0.0),
                p2=(4.0, 0.0),
                associated_entity_ids=["w1"],
            ),
            Hatch2D(
                entity_id="h_poly",
                outer_loop=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                associated_entity_ids=["poly1"],
            ),
            Polyline2D(
                entity_id="poly1",
                vertices=[
                    PolyVertex2D(x=0.0, y=0.0),
                    PolyVertex2D(x=5.0, y=0.0),
                    PolyVertex2D(x=5.0, y=5.0),
                    PolyVertex2D(x=0.0, y=5.0),
                ],
                closed=True,
            ),
        ],
    )
    doc.walls[0].end = (7.25, 0.0)
    updated = recompute_dependents(doc, {"w1", "poly1"})
    assert "dim_w1" in updated
    assert "h_poly" in updated
    assert doc.entities[0].measured_value == pytest.approx(7.25, abs=1e-6)  # type: ignore[union-attr]
    assert doc.entities[0].label_text == "7.25 m"  # type: ignore[union-attr]
    assert doc.entities[1].outer_loop[1] == (5.0, 0.0)  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 7. STRtree Spatial Index 50,000-Entity Benchmark
# ---------------------------------------------------------------------------


def test_spatial_index_50k_entities_under_10ms_p95() -> None:
    # Build 50,000 Line2D entities across a 500x500 m grid
    entities = [
        Line2D(
            entity_id=f"L_{i}",
            start=((i % 250) * 2.0, (i // 250) * 2.0),
            end=((i % 250) * 2.0 + 1.5, (i // 250) * 2.0 + 1.2),
        )
        for i in range(50_000)
    ]
    idx = SpatialIndex.from_entities(entities)
    assert len(idx) == 50_000

    # Warm up
    _ = idx.query_crossing(20.0, 20.0, 30.0, 30.0)

    latencies_ms: list[float] = []
    for k in range(30):
        ox = (k * 13.0) % 450.0
        oy = (k * 17.0) % 350.0
        t0 = time.perf_counter()
        hits = idx.query_crossing(ox, oy, ox + 12.0, oy + 12.0)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert len(hits) > 0

    latencies_ms.sort()
    p95_ms = latencies_ms[int(0.95 * len(latencies_ms))]
    assert p95_ms < 10.0, f"STRtree p95 latency {p95_ms:.2f} ms exceeded 10 ms budget"

    # Point, window, and nearest checks
    pt_hits = idx.query_point(0.5, 0.4, tolerance_m=0.2)
    assert "L_0" in pt_hits
    win_hits = idx.query_window(-0.1, -0.1, 1.6, 1.3)
    assert "L_0" in win_hits
    # Partial window must match crossing but NOT window
    assert "L_0" in idx.query_crossing(-0.1, -0.1, 0.5, 0.5)
    assert "L_0" not in idx.query_window(-0.1, -0.1, 0.5, 0.5)
    near = idx.nearest(0.0, 0.0)
    assert near is not None and near[0] == "L_0"


# ---------------------------------------------------------------------------
# 8. CTB Plot Styles, Annotative Scales & Offline Helvetica Fallback
# ---------------------------------------------------------------------------


def test_conformance_ctb_styles_and_offline_font_fallback(conformance_cases: dict, tmp_path: Path) -> None:
    assert set(ISO_128_20_LINEWEIGHTS_MM) == {0.09, 0.13, 0.18, 0.25, 0.35, 0.50, 0.70}
    assert snap_iso_lineweight_mm(0.24) == 0.25

    for ctb in conformance_cases["ctb_styles"]:
        tid = ctb["table_id"]
        assert tid in BUILTIN_CTB_TABLES
        pen1 = resolve_plot_pen(1, 0.25, tid)
        pen7 = resolve_plot_pen(7, 0.35, tid)
        assert pen1["screening_pct"] == ctb["screening_pct"]
        if "aci_7_hex" in ctb:
            assert pen7["plot_color_hex"] == ctb["aci_7_hex"]
        if "aci_1_hex" in ctb:
            assert pen1["plot_color_hex"] == ctb["aci_1_hex"]
        if ctb.get("aci_1_is_grayscale"):
            hx = pen1["plot_color_hex"]
            assert hx[1:3] == hx[3:5] == hx[5:7]
        if "aci_4_hex" in ctb:
            assert resolve_plot_pen(4, 0.25, tid)["plot_color_hex"] == ctb["aci_4_hex"]

    # Annotative scale 1:20..1:500
    assert resolve_annotative_height_m("1:100", paper_height_mm=2.5, annotative_scales=["1:100"]) == pytest.approx(0.25)
    assert resolve_annotative_height_m("1:20", paper_height_mm=2.5, annotative_scales=["1:20"]) == pytest.approx(0.05)
    assert entity_visible_at_scale(["1:50", "1:100"], "1:100") is True
    assert entity_visible_at_scale(["1:50", "1:100"], "1:500") is False

    # Graceful offline fallback to Base-14 Helvetica when Osifont.ttf is missing
    missing_font = tmp_path / "Osifont.ttf"
    f_info = resolve_cad_font(missing_font)
    assert f_info["font_name"] == "Helvetica"
    assert f_info["fallback_used"] is True
    assert f_info["is_base14"] is True
    rl_info = register_reportlab_cad_font(missing_font)
    assert rl_info["font_name"] == "Helvetica"


# ---------------------------------------------------------------------------
# 9. Command Parser, F1 Envelope & Atomic Undo/Redo Transactions
# ---------------------------------------------------------------------------


def test_command_parser_coordinates_and_injection_rejection() -> None:
    assert parse_coord_token("3.5,4.2") == pytest.approx((3.5, 4.2))
    assert parse_coord_token("@2.0,-1.0", (3.5, 4.2)) == pytest.approx((5.5, 3.2))
    assert parse_coord_token("@5.0<90", (1.0, 1.0)) == pytest.approx((1.0, 6.0))

    res_l = parse_command_line("L 0,0 @4,0 @0,3")
    assert len(res_l["ops"]) == 2
    assert res_l["ops"][0].op == "add_line"
    assert res_l["ops"][1].end == pytest.approx((4.0, 3.0))

    res_rec = parse_command_line("REC 0,0 5,4")
    assert res_rec["ops"][0].op == "add_polyline"
    assert res_rec["ops"][0].closed is True

    res_w = parse_command_line("W 0,0 @6<0 0.25")
    assert res_w["ops"][0].op == "add_wall"
    assert res_w["ops"][0].thickness_m == pytest.approx(0.25)

    for bad_cmd in [
        "L 0,0 1,1 && rm -rf /",
        "L 0,0 1,1; DROP TABLE",
        "TX 0,0 $(whoami)",
        "UNKNOWN_CMD 1,2",
    ]:
        with pytest.raises(CommandParseError):
            parse_command_line(bad_cmd)


def test_dispatcher_f1_envelope_and_undo_redo() -> None:
    dispatcher = CadCommandDispatcher()
    doc0 = CadDocumentV1()

    envelopes = [
        CadToolOpEnvelope(op="add_wall", entity_id="w_a", x1=0.0, y1=0.0, x2=6.0, y2=0.0, thickness_m=0.23),
        CadToolOpEnvelope(op="add_opening", entity_id="op_a", host_wall_id="w_a", opening_kind="door", offset_m=0.0, width_m=0.9),
        CadToolOpEnvelope(op="add_dimension", entity_id="dim_a", entity_ids=["w_a"], dim_kind="aligned", x1=0.0, y1=0.0, x2=6.0, y2=0.0),
        CadToolOpEnvelope(op="parse_command_line", command_lines=["C 3,3 1.5", 'TX 3,3 "Lobby" 0.25']),
    ]
    res1 = dispatcher.dispatch(doc0, envelopes)
    doc1 = res1.document
    assert len(doc1.walls) == 1
    assert len(doc1.openings) == 1
    assert len(doc1.entities) == 3  # dim_a, circle, text
    assert doc1.walls[0].dxf_handle == "100"

    # Move wall -> associative dimension updates automatically
    res2 = dispatcher.dispatch(doc1, [CadToolOpEnvelope(op="move_entities", entity_ids=["w_a"], dx=2.0, dy=1.0)])
    doc2 = res2.document
    assert doc2.walls[0].start == pytest.approx((2.0, 1.0))
    assert doc2.entities[0].p1 == pytest.approx((2.0, 1.0))  # type: ignore[union-attr]

    # Exact undo back to doc1 and redo back to doc2
    undone = dispatcher.apply_patch(doc2, res2.inverse_patch)
    assert undone.walls[0].start == pytest.approx((0.0, 0.0))
    assert undone.entities[0].p1 == pytest.approx((0.0, 0.0))  # type: ignore[union-attr]

    redone = dispatcher.apply_patch(undone, res2.forward_patch)
    assert redone.walls[0].start == pytest.approx((2.0, 1.0))


# ---------------------------------------------------------------------------
# 10. Lossless ezdxf AC1015 / AC1032 Round-Trip & DXF Diff Bridge
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["AC1015", "AC1032"])
def test_lossless_dxf_roundtrip(version: str) -> None:
    doc = CadDocumentV1(
        blocks=[
            BlockDef(
                name="DOOR_TAG",
                attdefs=[BlockAttrDef(tag="MARK", prompt="Door Mark", default="D01")],
            )
        ],
        walls=[
            Wall2D(
                entity_id="wall_main",
                dxf_handle="100",
                start=(0.0, 0.0),
                end=(6.0, 0.0),
                thickness_m=0.30,
                bulge=0.25,
                wall_layers=[WallLayerSpec(name="core", thickness_m=0.30, priority=10)],
            )
        ],
        openings=[
            Opening2D(
                entity_id="door_1",
                dxf_handle="101",
                host_wall_id="wall_main",
                opening_kind="door",
                offset_m=0.0,
                width_m=0.9,
                tag="D01",
            )
        ],
        rooms=[
            RoomZone2D(
                entity_id="room_1",
                dxf_handle="102",
                room_id="rm_1",
                name="Studio",
                polygon_xy=[(0.0, 0.0), (6.0, 0.0), (6.0, 5.0), (0.0, 5.0)],
                area_m2=30.0,
                perimeter_m=22.0,
                wall_ids=["wall_main"],
            )
        ],
        entities=[
            Line2D(entity_id="ent_l", dxf_handle="103", start=(0.0, 0.0), end=(6.0, 5.0)),
            Polyline2D(
                entity_id="ent_pl",
                dxf_handle="104",
                vertices=[
                    PolyVertex2D(x=0.0, y=0.0, bulge=1.0),
                    PolyVertex2D(x=4.0, y=0.0, bulge=0.0),
                ],
            ),
            Arc2D(entity_id="ent_a", dxf_handle="105", center=(2.0, 2.0), radius_m=1.0, start_deg=0.0, end_deg=90.0),
            Circle2D(entity_id="ent_c", dxf_handle="106", center=(3.0, 3.0), radius_m=0.5),
            Ellipse2D(entity_id="ent_e", dxf_handle="107", center=(4.0, 4.0), major_axis=(1.5, 0.0), ratio=0.5),
            BSpline2D(entity_id="ent_sp", dxf_handle="108", control_points=[(0.0, 0.0), (1.0, 2.0), (3.0, 2.0), (4.0, 0.0)]),
            Hatch2D(
                entity_id="ent_h",
                dxf_handle="109",
                outer_loop=[(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)],
                islands=[[(1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0)]],
            ),
            Text2D(entity_id="ent_t", dxf_handle="10A", position=(1.0, 1.0), text="Living"),
            MText2D(entity_id="ent_mt", dxf_handle="10B", position=(2.0, 2.0), text="Note", annotative_scales=["1:100"]),
            BlockInsert(entity_id="ent_bi", dxf_handle="10C", block_name="DOOR_TAG", insert=(3.0, 0.0), attributes={"MARK": "D01"}),
            Dimension2D(entity_id="ent_dim", dxf_handle="10D", dim_kind="aligned", p1=(0.0, 0.0), p2=(6.0, 0.0)),
            Leader2D(entity_id="ent_ldr", dxf_handle="10E", points=[(1.0, 1.0), (2.0, 2.5)], text="Detail A"),
            RevisionCloud2D(entity_id="ent_rc", dxf_handle="10F", vertices=[(0.0, 0.0), (2.0, 0.0), (2.0, 2.0)]),
            DetailCallout2D(entity_id="ent_dc", dxf_handle="110", center=(3.0, 3.0), radius_m=0.8, callout_id="D1"),
            SectionCutMarker2D(entity_id="ent_sc", dxf_handle="111", start=(0.0, 2.5), end=(6.0, 2.5), section_label="A-A"),
        ],
    )

    dxf_text = export_to_dxf(doc, version=version)  # type: ignore[arg-type]
    assert isinstance(dxf_text, str)
    assert XDATA_APPID in dxf_text

    restored = import_from_dxf(dxf_text)
    assert len(restored.walls) == 1
    assert restored.walls[0].entity_id == "wall_main"
    assert restored.walls[0].dxf_handle == "100"
    assert restored.walls[0].bulge == pytest.approx(0.25)
    assert len(restored.openings) == 1
    assert restored.openings[0].entity_id == "door_1"
    assert len(restored.rooms) == 1
    assert restored.rooms[0].entity_id == "room_1"
    assert [e.entity_id for e in restored.entities] == [e.entity_id for e in doc.entities]
    assert [e.dxf_handle for e in restored.entities] == [e.dxf_handle for e in doc.entities]


def test_diff_dxf_against_kernel_produces_exact_ops() -> None:
    base_doc = CadDocumentV1(
        entities=[
            Line2D(entity_id="l_keep", dxf_handle="100", start=(0.0, 0.0), end=(5.0, 0.0)),
            Line2D(entity_id="l_mod", dxf_handle="101", start=(0.0, 1.0), end=(5.0, 1.0)),
            Line2D(entity_id="l_del", dxf_handle="102", start=(0.0, 2.0), end=(5.0, 2.0)),
        ]
    )
    edited_doc = CadDocumentV1(
        entities=[
            Line2D(entity_id="l_keep", dxf_handle="100", start=(0.0, 0.0), end=(5.0, 0.0)),
            Line2D(entity_id="l_mod", dxf_handle="101", start=(0.0, 1.0), end=(8.0, 1.0)),
            Circle2D(entity_id="c_new", dxf_handle="103", center=(4.0, 4.0), radius_m=1.2),
        ]
    )
    dxf_bytes = export_to_dxf(edited_doc, version="AC1032", as_bytes=True)
    ops = diff_dxf_against_kernel(dxf_bytes, base_doc)
    dispatcher = CadCommandDispatcher()
    synced = dispatcher.dispatch(base_doc, ops).document

    by_id = {e.entity_id: e for e in synced.entities}
    assert set(by_id.keys()) == {"l_keep", "l_mod", "c_new"}
    assert by_id["l_mod"].end == pytest.approx((8.0, 1.0))  # type: ignore[union-attr]
    assert isinstance(by_id["c_new"], Circle2D)
    assert by_id["c_new"].radius_m == pytest.approx(1.2)


def test_spatial_index_from_document_and_f1_envelope_union_free() -> None:
    schema = CadToolOpEnvelope.model_json_schema()
    multi_unions = [
        prop_name
        for prop_name, prop_schema in schema.get("properties", {}).items()
        if len(
            [
                branch
                for branch in prop_schema.get("anyOf", []) + prop_schema.get("oneOf", [])
                if branch.get("type") != "null"
            ]
        )
        > 1
    ]
    assert multi_unions == []

    doc = CadDocumentV1(
        walls=[Wall2D(entity_id="w_doc", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.2)],
        rooms=[
            RoomZone2D(
                entity_id="rm_doc",
                room_id="rm_doc",
                name="Office",
                polygon_xy=[(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)],
                area_m2=20.0,
                perimeter_m=18.0,
            )
        ],
        entities=[Circle2D(entity_id="c_doc", center=(2.5, 2.0), radius_m=0.5)],
    )
    idx_with_rooms = SpatialIndex.from_document(doc, include_rooms=True)
    assert set(idx_with_rooms.query_point(2.5, 2.0, tolerance_m=0.2)) == {"rm_doc", "c_doc"}
    assert "w_doc" in idx_with_rooms.query_crossing(-0.5, -0.5, 5.5, 0.5)

    idx_no_rooms = SpatialIndex.from_document(doc, include_rooms=False)
    assert "rm_doc" not in idx_no_rooms.query_point(2.5, 2.0, tolerance_m=0.2)
    assert "c_doc" in idx_no_rooms.query_point(2.5, 2.0, tolerance_m=0.2)


# ---------------------------------------------------------------------------
# Wave 3: Split Trim, StretchEntitiesOp, Open-Cycle Room Clear, Precision OSNAP,
# Live DXF XDATA Reconciliation, & 3-Way DXF Merge
# ---------------------------------------------------------------------------


def test_wave3_split_middle_trim_and_undo_retains_both_halves() -> None:
    from app.services.cad_kernel.models import TrimEntityOp

    doc = CadDocumentV1(
        entities=[
            Line2D(entity_id="l_target", start=(0.0, 2.0), end=(10.0, 2.0)),
            Line2D(entity_id="cut_a", start=(3.0, 0.0), end=(3.0, 5.0)),
            Line2D(entity_id="cut_b", start=(7.0, 0.0), end=(7.0, 5.0)),
        ]
    )
    dispatcher = CadCommandDispatcher()
    res = dispatcher.dispatch(
        doc,
        [
            TrimEntityOp(
                target_id="l_target",
                cutting_ids=["cut_a", "cut_b"],
                pick_point=(5.0, 2.0),
            )
        ],
    )
    remaining_lines = [
        e for e in res.document.entities
        if isinstance(e, Line2D) and e.entity_id not in ("cut_a", "cut_b")
    ]
    assert len(remaining_lines) == 2
    segs = sorted(((min(l.start[0], l.end[0]), max(l.start[0], l.end[0])) for l in remaining_lines))
    assert segs[0] == pytest.approx((0.0, 3.0), abs=1e-6)
    assert segs[1] == pytest.approx((7.0, 10.0), abs=1e-6)

    undone = dispatcher.apply_patch(res.document, res.inverse_patch)
    restored = [e for e in undone.entities if e.entity_id == "l_target"]
    assert len(restored) == 1
    assert restored[0].start == pytest.approx((0.0, 2.0), abs=1e-6)  # type: ignore[union-attr]
    assert restored[0].end == pytest.approx((10.0, 2.0), abs=1e-6)  # type: ignore[union-attr]


def test_wave3_stretch_entities_op_and_open_wall_clears_rooms() -> None:
    from app.services.cad_kernel.command_parser import parse_command_lines
    from app.services.cad_kernel.models import DeleteEntitiesOp, StretchEntitiesOp
    from app.services.cad_kernel.topology import evaluate_document_topology

    # Verify StretchEntitiesOp in schema and command parser
    enum_ops = CadToolOpEnvelope.model_json_schema()["properties"]["op"]["enum"]
    assert "stretch_entities" in enum_ops
    parsed = parse_command_lines(["S w_north 1.5,0"])
    assert len(parsed) == 1 and parsed[0].op == "stretch_entities"

    # Build a closed 4-wall room -> topology detects 1 room -> delete south wall -> rooms cleared
    doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w_s", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.2),
            Wall2D(entity_id="w_e", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.2),
            Wall2D(entity_id="w_n", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.2),
            Wall2D(entity_id="w_w", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.2),
        ]
    )
    evaluate_document_topology(doc)
    assert len(doc.rooms) == 1

    dispatcher = CadCommandDispatcher()
    stretched = dispatcher.dispatch(
        doc,
        [
            StretchEntitiesOp(
                entity_ids=["w_e", "w_n"],
                dx=2.0,
                dy=0.0,
                window_min=(5.5, -0.5),
                window_max=(6.5, 4.5),
                endpoint_mode="inside_window",
            )
        ],
        refresh_topology=True,
    )
    w_e_after = next(w for w in stretched.document.walls if w.entity_id == "w_e")
    w_n_after = next(w for w in stretched.document.walls if w.entity_id == "w_n")
    assert w_e_after.start == pytest.approx((8.0, 0.0), abs=1e-6)
    assert w_n_after.start == pytest.approx((8.0, 4.0), abs=1e-6)
    assert w_n_after.end == pytest.approx((0.0, 4.0), abs=1e-6)

    # Open the cycle -> stale rooms MUST be cleared (empty)
    opened = dispatcher.dispatch(
        stretched.document,
        [DeleteEntitiesOp(entity_ids=["w_s"])],
        refresh_topology=True,
    )
    assert opened.document.rooms == []


def test_wave3_osnap_precision_arc_spline_and_401_cache() -> None:
    from app.services.cad_kernel.models import Arc2D, BSpline2D

    # Exact 1.037 m endpoint + arc/spline intersection
    ents = [
        Line2D(entity_id="l_prec", start=(0.0, 0.0), end=(1.037, 2.0)),
        Arc2D(entity_id="arc_1", center=(1.037, 2.0), radius_m=1.0, start_deg=0.0, end_deg=180.0),
        BSpline2D(entity_id="spl_1", control_points=[(0.0, 1.0), (1.037, 3.0), (2.0, 1.0)], degree=2),
    ]
    hit = solve_osnap((1.038, 2.001), ents, tolerance_m=0.25)
    assert hit is not None
    assert hit.mode == "endpoint"
    assert hit.point == pytest.approx((1.037, 2.0), abs=1e-6)

    # Populate >400 entities (401) to exercise cached OsnapSpatialIndex path
    bulk = [
        Line2D(entity_id=f"b_{i}", start=(float(i) * 2.0, 0.0), end=(float(i) * 2.0 + 1.037, 1.0))
        for i in range(401)
    ]
    hit1 = solve_osnap((20.0 + 1.037, 1.0), bulk, tolerance_m=0.3, doc_hash="test_401")
    hit2 = solve_osnap((20.0 + 1.037, 1.0), bulk, tolerance_m=0.3, doc_hash="test_401")
    assert hit1 is not None and hit2 is not None
    assert hit1.point == pytest.approx((21.037, 1.0), abs=1e-6)
    assert hit2.point == pytest.approx(hit1.point, abs=1e-9)


def test_wave3_dxf_live_coord_reconciliation_crlf_cp1252_and_assoc_dims() -> None:
    import io
    import ezdxf
    from app.services.cad_kernel.models import Dimension2D

    doc = CadDocumentV1(
        walls=[Wall2D(entity_id="w1", start=(0.0, 1.0), end=(5.0, 1.0), thickness_m=0.2)],
        entities=[
            Line2D(entity_id="ln1", start=(0.0, 1.0), end=(5.0, 1.0)),
            Dimension2D(
                entity_id="dim1",
                p1=(0.0, 1.0),
                p2=(5.0, 1.0),
                offset_m=0.8,
                associated_entity_ids=["ln1"],
            ),
        ],
    )
    dxf_bytes = export_to_dxf(doc, as_bytes=True)
    # Simulate external editor moving ln1 y=1 -> y=3 in DXF geometry (without updating STRUVO_CAD2D XDATA),
    # converting line endings to CRLF and encoding in cp1252
    ez = ezdxf.read(io.StringIO(dxf_bytes.decode("utf-8")))
    for ent in ez.modelspace():
        if ent.dxftype() == "LINE" and abs(float(ent.dxf.start.y) - 1.0) < 1e-3:
            # Check XDATA tag for ln1
            if ent.has_xdata("STRUVO_CAD2D"):
                raw = "".join(t.value for t in ent.get_xdata("STRUVO_CAD2D") if t.code == 1000)
                if '"ln1"' in raw:
                    ent.dxf.start = (0.0, 3.0, 0.0)
                    ent.dxf.end = (5.0, 3.0, 0.0)
    buf = io.StringIO()
    ez.write(buf)
    crlf_cp1252 = buf.getvalue().replace("\r\n", "\n").replace("\n", "\r\n").encode("cp1252", errors="replace")

    restored = import_from_dxf(crlf_cp1252)
    ln1_after = next(e for e in restored.entities if e.entity_id == "ln1")
    dim1_after = next(e for e in restored.entities if e.entity_id == "dim1")
    assert isinstance(ln1_after, Line2D)
    assert ln1_after.start == pytest.approx((0.0, 3.0), abs=1e-4)
    assert ln1_after.end == pytest.approx((5.0, 3.0), abs=1e-4)
    assert isinstance(dim1_after, Dimension2D)
    assert "ln1" in dim1_after.associated_entity_ids


def test_wave3_three_way_dxf_merge_rules_and_strict_contracts() -> None:
    from app.services.cad_kernel.dxf_3way_merge import REFERENCE_IMPORT_LAYER, merge_dxf_three_way
    from app.services.cad_kernel.models import BlockInsert, Opening2D

    base = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w_shared", start=(0.0, 0.0), end=(8.0, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w_win", start=(0.0, 0.0), end=(0.0, 6.0), thickness_m=0.23),
        ],
        openings=[
            Opening2D(entity_id="win_1", host_wall_id="w_win", opening_kind="window", offset_m=2.0, width_m=1.2),
        ],
        entities=[
            BlockInsert(entity_id="stair_core", layer="A-STAIR", block_name="STAIR_CORE", insert=(2.0, 2.0)),
            Line2D(entity_id="uncertain_ln", layer="0", start=(1.0, 1.0), end=(3.0, 1.0)),
        ],
    )
    # Mine moved window on w_win (2.0 -> 3.0), kept stair, and modified w_shared
    mine = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w_shared", start=(0.0, 0.0), end=(9.0, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w_win", start=(0.0, 0.0), end=(0.0, 6.0), thickness_m=0.23),
        ],
        openings=[
            Opening2D(entity_id="win_1", host_wall_id="w_win", opening_kind="window", offset_m=3.0, width_m=1.2),
        ],
        entities=[
            BlockInsert(entity_id="stair_core", layer="A-STAIR", block_name="STAIR_CORE", insert=(2.0, 2.0)),
            Line2D(entity_id="uncertain_ln", layer="0", start=(1.0, 1.0), end=(3.0, 1.0)),
        ],
    )
    # AI: concurrently edited w_shared, added w_ai_new, omitted stair_core, kept win_1 at base,
    # edited uncertain_ln, and added ambiguous reference linework
    ai = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w_shared", start=(0.0, 0.0), end=(10.5, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w_win", start=(0.0, 0.0), end=(0.0, 6.0), thickness_m=0.23),
            Wall2D(entity_id="w_ai_new", start=(8.0, 0.0), end=(8.0, 6.0), thickness_m=0.20),
        ],
        openings=[
            Opening2D(entity_id="win_1", host_wall_id="w_win", opening_kind="window", offset_m=2.0, width_m=1.2),
        ],
        entities=[
            Line2D(entity_id="uncertain_ln", layer="0", start=(1.0, 1.5), end=(3.5, 1.5)),
            Line2D(entity_id="ambig_sketch_1", layer="0", start=(4.0, 4.0), end=(5.0, 5.0)),
        ],
    )

    res = merge_dxf_three_way(
        base,
        mine,
        ai,
        draft_id="drft_wave3_test",
        uncertain_entity_ids={"uncertain_ln"},
        reference_only_entity_ids={"ambig_sketch_1"},
    )
    merged: CadDocumentV1 = res["merged_doc"]
    summary = res["staged_2d_summary"]

    # 1. Unrelated moved window preserved (3.0) AND AI new wall auto-merged
    win_merged = next(o for o in merged.openings if o.entity_id == "win_1")
    assert win_merged.offset_m == pytest.approx(3.0, abs=1e-6)
    assert any(w.entity_id == "w_ai_new" for w in merged.walls)

    # 2. Omitted stair preserved
    assert "stair_core" in summary["preserved_omitted_ids"]
    assert any(e.entity_id == "stair_core" for e in merged.entities)

    # 3. Uncertain item kept dual
    assert "uncertain_ln" in summary["uncertain_dual_kept_ids"]
    assert any(e.entity_id == "uncertain_ln" for e in merged.entities)
    assert any(e.entity_id == "uncertain_ln__ai_uncertain" for e in merged.entities)

    # 4. Ambiguous linework isolated onto A-REF-IMPORT
    assert "ambig_sketch_1" in summary["reference_only_ids"]
    ambig_ent = next(e for e in merged.entities if e.entity_id == "ambig_sketch_1")
    assert ambig_ent.layer == REFERENCE_IMPORT_LAYER

    # 5. Concurrent edit on w_shared emits strict DraftConflictContract + visual diff metadata
    assert len(res["conflicts"]) == 1
    cnf = res["conflicts"][0]
    assert cnf.entity_or_component_id == "w_shared"
    assert tuple(cnf.resolution_options) == ("keep_mine", "use_ai", "keep_both", "manual_merge")
    detail = summary["conflict_details_by_id"][cnf.conflict_id]
    assert detail["element_kind"] == "wall"
    assert len(detail["bbox_world"]) == 4
    assert summary["overlay_diff"]["both_modified"]
    assert set(res["conflict_resolutions"][cnf.conflict_id].keys()) == {"keep_mine", "use_ai", "keep_both", "manual_merge"}


def test_wave3_three_way_merge_preserves_hosted_openings_on_wall_updates() -> None:
    from app.services.cad_kernel.dxf_3way_merge import merge_dxf_three_way
    from app.services.cad_kernel.models import Opening2D
    from app.services.cad_kernel.topology import evaluate_document_topology

    base = CadDocumentV1(
        walls=[
            Wall2D(entity_id="wall_s1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="wall_e1", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="wall_n1", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.23, height_m=3.2),
            Wall2D(entity_id="wall_w1", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.23, height_m=3.2),
        ],
        openings=[
            Opening2D(entity_id="door_d01_b", host_wall_id="wall_e1", opening_kind="door", offset_m=0.0, width_m=0.9, height_m=2.1, tag="D01"),
            Opening2D(entity_id="door_d02_a", host_wall_id="wall_w1", opening_kind="door", offset_m=0.0, width_m=1.0, height_m=2.1, tag="D02"),
        ],
    )
    dispatcher = CadCommandDispatcher()
    # Mine stretches north wall y: 4.0 -> 4.5 (modifies wall_e1, wall_n1, wall_w1)
    mine = dispatcher.dispatch(
        base,
        [{
            "op": "stretch_entities",
            "entity_ids": ["wall_e1", "wall_n1", "wall_w1"],
            "dx": 0.0,
            "dy": 0.5,
            "window_min": [-0.5, 3.8],
            "window_max": [6.5, 4.2],
            "endpoint_mode": "inside_window",
        }],
        refresh_topology=True,
    ).document
    # AI stretches north wall y: 4.0 -> 4.2 AND also moves wall_s1 thickness (auto-merge) while keeping doors
    ai = dispatcher.dispatch(
        base,
        [{
            "op": "stretch_entities",
            "entity_ids": ["wall_e1", "wall_n1", "wall_w1"],
            "dx": 0.0,
            "dy": 0.2,
            "window_min": [-0.5, 3.8],
            "window_max": [6.5, 4.2],
            "endpoint_mode": "inside_window",
        }],
        refresh_topology=True,
    ).document
    ai.walls[0].height_m = 3.4  # AI-only edit on wall_s1 (auto-merged)

    res = merge_dxf_three_way(base, mine, ai, draft_id="drft_wall_openings")
    rebuilt_use_ai = list(res["auto_merged_ops"])
    for c in res["conflicts"]:
        rebuilt_use_ai.extend(res["conflict_resolutions"][c.conflict_id]["use_ai"])

    applied_ai = dispatcher.dispatch(mine, rebuilt_use_ai, refresh_topology=True).document
    assert {o.entity_id for o in applied_ai.openings} == {"door_d01_b", "door_d02_a"}
    evaluate_document_topology(ai)
    assert sum(r.area_m2 for r in applied_ai.rooms) == pytest.approx(sum(r.area_m2 for r in ai.rooms), abs=1e-4)

    # Also check manual_merge preserves hosted openings
    rebuilt_manual = list(res["auto_merged_ops"])
    for c in res["conflicts"]:
        rebuilt_manual.extend(res["conflict_resolutions"][c.conflict_id]["manual_merge"])
    applied_manual = dispatcher.dispatch(mine, rebuilt_manual, refresh_topology=True).document
    assert {o.entity_id for o in applied_manual.openings} == {"door_d01_b", "door_d02_a"}

    # Verify staged_2d_summary emits numeric counts + *_ids lists
    s2d = res["staged_2d_summary"]
    assert isinstance(s2d["added"], int)
    assert isinstance(s2d["modified"], int)
    assert isinstance(s2d["removed"], int)
    assert s2d["modified"] == 1
    assert s2d["modified_ids"] == ["wall_s1"]
    assert s2d["added_ids"] == []
    assert s2d["removed_ids"] == []


def test_wave3_dag_topology_reports_ada_egress_failures_and_preserves_adjacent_same_name_rooms() -> None:
    from app.services.cad_kernel.models import Opening2D
    from app.services.governance.dependency_graph import propagate_draft_mutation

    # Two distinct adjacent 6x4 m rooms on storey 0 with identical name "Room" + failing ADA door (0.60m) + missing exit
    doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w_s1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_s2", start=(6.0, 0.0), end=(12.0, 0.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_e", start=(12.0, 0.0), end=(12.0, 4.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_n2", start=(12.0, 4.0), end=(6.0, 4.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_n1", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_w", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.2, is_exterior=True),
            Wall2D(entity_id="w_mid", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.2, is_exterior=False),
        ],
        openings=[
            # Narrow 0.60 m interior door (fails ADA >= 0.85 m) and zero exterior exits (fails egress)
            Opening2D(entity_id="d_narrow", host_wall_id="w_mid", opening_kind="door", offset_m=0.0, width_m=0.60, height_m=2.1),
        ],
        rooms=[
            RoomZone2D(
                entity_id="rm_left",
                room_id="rm_left",
                name="Room",
                storey_index=0,
                polygon_xy=[(0.1, 0.1), (5.9, 0.1), (5.9, 3.9), (0.1, 3.9)],
                area_m2=22.04,
                perimeter_m=19.2,
            ),
            RoomZone2D(
                entity_id="rm_right",
                room_id="rm_right",
                name="Room",
                storey_index=0,
                polygon_xy=[(6.1, 0.1), (11.9, 0.1), (11.9, 3.9), (6.1, 3.9)],
                area_m2=22.04,
                perimeter_m=19.2,
            ),
        ],
    )

    res = propagate_draft_mutation("drft_topo_check", expected_draft_version=1, state={"cad_doc": doc})
    topo_rep = res["recalculation_summary"]["topology_report"]
    # Two distinct adjacent same-name rooms are NOT collapsed!
    assert topo_rep["room_count"] == 2
    assert topo_rep["total_room_area_m2"] > 40.0
    assert topo_rep["ada_passed"] is False
    assert topo_rep["egress_passed"] is False
    assert len(topo_rep["ada_issues"]) >= 1
    assert len(topo_rep["egress_issues"]) >= 1

    topo_chk = next(c for c in res["check_records"] if c["check_id"] == "chk_arch_room_topology")
    assert topo_chk["status"] == "FAILED"
