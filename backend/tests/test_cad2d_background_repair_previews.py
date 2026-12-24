"""Tests for bounded background 2D CAD checks, non-destructive RepairPreviews, dismissal & SLA."""

from __future__ import annotations

import statistics

import pytest

from app.core.config import settings
from app.services.cad_kernel.cad2d_background_check import (
    apply_repair_preview,
    count_document_segments,
    run_background_checks,
)
from app.services.cad_kernel.models import (
    CadConstraint,
    CadDocumentV1,
    CadSheetSpec,
    Line2D,
    Opening2D,
    RoomZone2D,
    Wall2D,
)
from app.services.cad_kernel.topology import detect_rooms_from_walls


def _base_doc(
    *,
    walls: list[Wall2D] | None = None,
    openings: list[Opening2D] | None = None,
    rooms: list[RoomZone2D] | None = None,
    constraints: list[CadConstraint] | None = None,
    entities: list[Any] | None = None,
) -> CadDocumentV1:
    return CadDocumentV1(
        walls=walls or [],
        openings=openings or [],
        rooms=rooms or [],
        constraints=constraints or [],
        entities=entities or [],
        sheets=[CadSheetSpec(sheet_id="A-101", title="Floor Plan")],
        active_sheet_id="A-101",
    )


def test_5mm_wall_gap_emits_non_destructive_repair_preview_and_closes_room():
    # 5m x 4m room with a 5 mm (0.005 m) gap at wall w4's end
    walls = [
        Wall2D(entity_id="w1", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.2),
        Wall2D(entity_id="w2", start=(5.0, 0.0), end=(5.0, 4.0), thickness_m=0.2),
        Wall2D(entity_id="w3", start=(5.0, 4.0), end=(0.0, 4.0), thickness_m=0.2),
        Wall2D(entity_id="w4", start=(0.0, 4.0), end=(0.0, 0.005), thickness_m=0.2),
    ]
    doc = _base_doc(walls=walls)
    assert detect_rooms_from_walls(doc.walls, snap_tol_m=1e-4) == []

    res = run_background_checks(doc, enabled=True)
    assert res.enabled is True
    assert res.paused is False

    gap_findings = [f for f in res.findings if f.code == "WALL_GAP_ROOM_CLOSURE"]
    assert len(gap_findings) == 1
    finding = gap_findings[0]
    assert finding.repairable is True
    assert finding.dismissed is False
    assert set(finding.affected_entity_ids) == {"w1", "w4"}
    assert finding.repair_preview_id is not None

    preview = next(p for p in res.previews if p.preview_id == finding.repair_preview_id)
    assert preview.finding_id == finding.finding_id
    assert preview.code == "WALL_GAP_ROOM_CLOSURE"
    assert preview.reason
    assert len(preview.effects) >= 1
    assert set(preview.affected_ids) == {"w1", "w4"}
    assert len(preview.before_ops) == 1
    assert len(preview.after_ops) == 1
    assert preview.before_doc is not None
    assert preview.after_doc is not None
    assert preview.applied is False

    # Original document must remain completely untouched
    assert doc.walls[3].end == (0.0, 0.005)
    assert detect_rooms_from_walls(doc.walls, snap_tol_m=1e-4) == []

    # Applying the preview non-destructively closes the room
    repaired = apply_repair_preview(doc, preview)
    assert doc.walls[3].end == (0.0, 0.005)
    closed_rooms = detect_rooms_from_walls(repaired.walls, snap_tol_m=1e-4)
    assert len(closed_rooms) == 1
    assert closed_rooms[0].area_m2 > 15.0


def test_open_wall_cycle_detected():
    walls = [
        Wall2D(entity_id="w1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.2),
        Wall2D(entity_id="w2", start=(4.0, 0.0), end=(4.0, 3.0), thickness_m=0.2),
        Wall2D(entity_id="w3", start=(4.0, 3.0), end=(1.0, 3.0), thickness_m=0.2),
    ]
    doc = _base_doc(walls=walls)
    res = run_background_checks(doc, enabled=True)
    open_findings = [f for f in res.findings if f.code == "OPEN_WALL_CYCLE"]
    assert len(open_findings) >= 1
    affected = {eid for f in open_findings for eid in f.affected_entity_ids}
    assert {"w1", "w3"} <= affected


def test_orphaned_openings_and_out_of_bounds_repair_previews():
    walls = [
        Wall2D(entity_id="w1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.2),
    ]
    openings = [
        Opening2D(
            entity_id="op_missing_host",
            host_wall_id="wall_deleted",
            opening_kind="door",
            offset_m=0.0,
            width_m=0.9,
        ),
        Opening2D(
            entity_id="op_oob",
            host_wall_id="w1",
            opening_kind="window",
            offset_m=3.8,
            offset_reference="start",
            width_m=1.0,
        ),
    ]
    doc = _base_doc(walls=walls, openings=openings)
    res = run_background_checks(doc, enabled=True)

    orphan_findings = {
        f.affected_entity_ids[0]: f for f in res.findings if f.code == "ORPHANED_OPENING"
    }
    assert set(orphan_findings.keys()) == {"op_missing_host", "op_oob"}
    assert all(f.severity == "BLOCKER" and f.repairable for f in orphan_findings.values())

    # Apply preview for op_oob -> clamps offset inside [0.5, 3.5]
    oob_preview = next(
        p for p in res.previews if p.preview_id == orphan_findings["op_oob"].repair_preview_id
    )
    repaired_oob = apply_repair_preview(doc, oob_preview)
    clamped = next(o for o in repaired_oob.openings if o.entity_id == "op_oob")
    assert clamped.offset_m == pytest.approx(3.5, abs=1e-4)

    # Apply preview for op_missing_host -> removes orphan without touching original doc
    missing_preview = next(
        p for p in res.previews if p.preview_id == orphan_findings["op_missing_host"].repair_preview_id
    )
    repaired_missing = apply_repair_preview(doc, missing_preview)
    assert all(o.entity_id != "op_missing_host" for o in repaired_missing.openings)
    assert len(doc.openings) == 2


def test_ada_1500mm_turning_circle_and_egress_travel_distance():
    # Narrow 1.2 m x 4.0 m corridor fails ADA 1500 mm turning circle; 55 m corridor fails 45 m egress
    walls = [
        Wall2D(entity_id="w_bot", start=(0.0, 0.0), end=(55.0, 0.0), thickness_m=0.2, is_exterior=True),
        Wall2D(entity_id="w_right", start=(55.0, 0.0), end=(55.0, 1.4), thickness_m=0.2, is_exterior=True),
        Wall2D(entity_id="w_top", start=(55.0, 1.4), end=(0.0, 1.4), thickness_m=0.2, is_exterior=True),
        Wall2D(entity_id="w_left", start=(0.0, 1.4), end=(0.0, 0.0), thickness_m=0.2, is_exterior=True),
        # Second room at the far end (50..54.8 m) so rep point is ~52 m from exit door at x=1
        Wall2D(entity_id="w_div", start=(50.0, 0.0), end=(50.0, 1.4), thickness_m=0.2, is_exterior=False),
    ]
    openings = [
        Opening2D(
            entity_id="exit_door",
            host_wall_id="w_bot",
            opening_kind="door",
            offset_m=1.0,
            offset_reference="start",
            width_m=1.0,
            is_exit=True,
        ),
        Opening2D(
            entity_id="div_door",
            host_wall_id="w_div",
            opening_kind="door",
            offset_m=0.7,
            offset_reference="start",
            width_m=0.9,
            is_exit=False,
        ),
    ]
    rooms = [
        RoomZone2D(
            entity_id="rm_hall",
            room_id="rm_hall",
            name="Narrow Hall",
            polygon_xy=[(0.1, 0.1), (49.9, 0.1), (49.9, 1.3), (0.1, 1.3)],
            area_m2=59.76,
            perimeter_m=102.0,
            wall_ids=["w_bot", "w_top", "w_left", "w_div"],
        ),
        RoomZone2D(
            entity_id="rm_far",
            room_id="rm_far",
            name="Far Room",
            polygon_xy=[(50.1, 0.1), (54.9, 0.1), (54.9, 1.3), (50.1, 1.3)],
            area_m2=5.76,
            perimeter_m=12.0,
            wall_ids=["w_bot", "w_right", "w_top", "w_div"],
        ),
    ]
    doc = _base_doc(walls=walls, openings=openings, rooms=rooms)
    res = run_background_checks(doc, enabled=True, max_egress_travel_m=45.0)

    ada_findings = [f for f in res.findings if f.code == "ADA_TURNING_CIRCLE"]
    assert len(ada_findings) == 2

    egress_findings = [f for f in res.findings if f.code == "EGRESS_TRAVEL_DISTANCE"]
    assert len(egress_findings) >= 1
    assert any("Far Room" in f.plain_english_reason for f in egress_findings)


def test_constraint_violation_emits_repair_preview():
    line = Line2D(entity_id="l_horiz", start=(0.0, 0.0), end=(4.0, 0.15))
    con = CadConstraint(
        constraint_id="c_horiz",
        kind="horizontal",
        entity_ids=["l_horiz"],
    )
    doc = _base_doc(entities=[line], constraints=[con])
    res = run_background_checks(doc, enabled=True)

    c_findings = [f for f in res.findings if f.code == "CONSTRAINT_VIOLATION"]
    assert len(c_findings) == 1
    assert c_findings[0].repairable is True
    preview = next(p for p in res.previews if p.preview_id == c_findings[0].repair_preview_id)
    repaired = apply_repair_preview(doc, preview)
    fixed_line = next(e for e in repaired.entities if e.entity_id == "l_horiz")
    assert fixed_line.start[1] == pytest.approx(fixed_line.end[1], abs=1e-5)
    # Original unchanged
    assert doc.entities[0].end == (4.0, 0.15)


def test_respects_config_flag_and_auto_pauses_on_budget(monkeypatch: pytest.MonkeyPatch):
    walls = [
        Wall2D(entity_id="w1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.2),
        Wall2D(entity_id="w2", start=(4.0, 0.005), end=(4.0, 4.0), thickness_m=0.2),
    ]
    doc = _base_doc(walls=walls)

    monkeypatch.setattr(settings, "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED", False)
    disabled_res = run_background_checks(doc)
    assert disabled_res.enabled is False
    assert disabled_res.findings == []
    assert disabled_res.previews == []

    monkeypatch.setattr(settings, "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED", True)
    enabled_res = run_background_checks(doc)
    assert enabled_res.enabled is True
    assert any(f.code == "WALL_GAP_ROOM_CLOSURE" for f in enabled_res.findings)

    # Auto-pause on segment budget exceeded
    paused_seg = run_background_checks(doc, enabled=True, max_segments=1)
    assert paused_seg.paused is True
    assert paused_seg.pause_reason is not None
    assert paused_seg.findings == []

    # Auto-pause on time budget exceeded
    paused_time = run_background_checks(doc, enabled=True, time_budget_ms=0.0)
    assert paused_time.paused is True
    assert paused_time.pause_reason is not None


def test_dismissing_findings_preserves_intentional_openings_and_gaps():
    walls = [
        Wall2D(entity_id="w1", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.2),
        Wall2D(entity_id="w2", start=(5.0, 0.0), end=(5.0, 4.0), thickness_m=0.2),
        Wall2D(entity_id="w3", start=(5.0, 4.0), end=(0.0, 4.0), thickness_m=0.2),
        Wall2D(
            entity_id="w4",
            start=(0.0, 4.0),
            end=(0.0, 0.005),
            thickness_m=0.2,
            xdata={"intentional_expansion_joint": True},
        ),
    ]
    intentional_op = Opening2D(
        entity_id="op_reveal",
        host_wall_id="w1",
        opening_kind="opening",
        offset_m=4.9,
        offset_reference="start",
        width_m=0.5,
    )
    doc = _base_doc(walls=walls, openings=[intentional_op])

    first = run_background_checks(doc, enabled=True)
    gap_f = next(f for f in first.findings if f.code == "WALL_GAP_ROOM_CLOSURE")
    op_f = next(f for f in first.findings if f.code == "ORPHANED_OPENING")

    # Dismiss both findings across re-check
    second = run_background_checks(
        doc,
        enabled=True,
        dismissed_finding_ids={gap_f.finding_id, op_f.finding_id},
    )
    assert second.previews == []
    dismissed_gap = next(f for f in second.findings if f.finding_id == gap_f.finding_id)
    dismissed_op = next(f for f in second.findings if f.finding_id == op_f.finding_id)
    assert dismissed_gap.dismissed is True
    assert dismissed_gap.repair_preview_id is None
    assert dismissed_op.dismissed is True
    assert dismissed_op.repair_preview_id is None

    # Intentional gap and opening coordinates remain completely untouched
    assert doc.walls[3].end == (0.0, 0.005)
    assert doc.openings[0].offset_m == 4.9
    assert doc.openings[0].width_m == 0.5


def test_5000_segment_sla_benchmark():
    # Build 1,250 closed 4-wall cells = 5,000 wall segments
    walls: list[Wall2D] = []
    idx = 0
    for gx in range(50):
        for gy in range(25):
            x0, y0 = gx * 4.0, gy * 4.0
            x1, y1 = x0 + 3.5, y0 + 3.5
            walls.append(Wall2D(entity_id=f"w_{idx}_0", start=(x0, y0), end=(x1, y0), thickness_m=0.2))
            walls.append(Wall2D(entity_id=f"w_{idx}_1", start=(x1, y0), end=(x1, y1), thickness_m=0.2))
            walls.append(Wall2D(entity_id=f"w_{idx}_2", start=(x1, y1), end=(x0, y1), thickness_m=0.2))
            walls.append(Wall2D(entity_id=f"w_{idx}_3", start=(x0, y1), end=(x0, y0), thickness_m=0.2))
            idx += 1

    doc = _base_doc(walls=walls)
    assert count_document_segments(doc) == 5000

    # Warmup
    warm = run_background_checks(doc, enabled=True)
    assert warm.paused is False

    timings_ms: list[float] = []
    for _ in range(9):
        res = run_background_checks(doc, enabled=True)
        assert res.paused is False
        timings_ms.append(res.duration_ms)

    timings_ms.sort()
    median_ms = statistics.median(timings_ms)
    p95_idx = min(len(timings_ms) - 1, int(0.95 * (len(timings_ms) - 1) + 0.5))
    p95_ms = timings_ms[p95_idx]
    assert median_ms <= 250.0, f"Median {median_ms:.2f} ms exceeded 250 ms SLA"
    assert p95_ms <= 500.0, f"p95 {p95_ms:.2f} ms exceeded 500 ms SLA"
