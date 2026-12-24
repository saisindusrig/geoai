"""Injection-free AutoCAD / CADCraft command-line alias and coordinate parser."""

from __future__ import annotations

import math
import re
import shlex
from typing import Any, Sequence

from app.services.cad_kernel.models import (
    AddArcOp,
    AddCircleOp,
    AddDimensionOp,
    AddHatchOp,
    AddLineOp,
    AddOpeningOp,
    AddPolylineOp,
    AddTextOp,
    AddWallOp,
    ArrayEntitiesOp,
    CadCommandOp,
    ChamferEntitiesOp,
    CopyEntitiesOp,
    DeleteEntitiesOp,
    ExtendEntityOp,
    FilletEntitiesOp,
    MirrorEntitiesOp,
    MoveEntitiesOp,
    OffsetEntityOp,
    Point2D,
    PolyVertex2D,
    RotateEntitiesOp,
    SetLayerOp,
    StretchEntitiesOp,
    TrimEntityOp,
)

_MAX_COMMAND_LEN = 1024
_FORBIDDEN_PATTERN = re.compile(r"(?:[\x00-\x1f\x7f]|&&|\|\||`|\$\(|;|\b__import__\b|\beval\s*\(|\bexec\s*\()")
_COORD_ABS_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*,\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$")
_COORD_REL_RE = re.compile(r"^\s*@\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*,\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$")
_COORD_POLAR_RE = re.compile(r"^\s*@\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*<\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$")

COMMAND_ALIASES: dict[str, str] = {
    "L": "LINE",
    "LINE": "LINE",
    "PL": "PLINE",
    "PLINE": "PLINE",
    "POLYLINE": "PLINE",
    "A": "ARC",
    "ARC": "ARC",
    "C": "CIRCLE",
    "CIRCLE": "CIRCLE",
    "REC": "RECTANG",
    "RECT": "RECTANG",
    "RECTANG": "RECTANG",
    "RECTANGLE": "RECTANG",
    "W": "WALL",
    "WALL": "WALL",
    "DR": "DOOR",
    "DOOR": "DOOR",
    "WN": "WINDOW",
    "WIN": "WINDOW",
    "WINDOW": "WINDOW",
    "RM": "ROOM",
    "ROOM": "ROOM",
    "DIM": "DIMLINEAR",
    "DIMLINEAR": "DIMLINEAR",
    "DIMALIGNED": "DIMALIGNED",
    "TX": "TEXT",
    "TEXT": "TEXT",
    "H": "HATCH",
    "HATCH": "HATCH",
    "TR": "TRIM",
    "TRIM": "TRIM",
    "EX": "EXTEND",
    "EXTEND": "EXTEND",
    "O": "OFFSET",
    "OFFSET": "OFFSET",
    "F": "FILLET",
    "FILLET": "FILLET",
    "CHA": "CHAMFER",
    "CHAMFER": "CHAMFER",
    "M": "MOVE",
    "MOVE": "MOVE",
    "S": "STRETCH",
    "STRETCH": "STRETCH",
    "CO": "COPY",
    "CP": "COPY",
    "COPY": "COPY",
    "RO": "ROTATE",
    "ROTATE": "ROTATE",
    "MI": "MIRROR",
    "MIRROR": "MIRROR",
    "AR": "ARRAY",
    "ARRAY": "ARRAY",
    "E": "ERASE",
    "DEL": "ERASE",
    "ERASE": "ERASE",
    "LAY": "LAYER",
    "LAYER": "LAYER",
    "U": "UNDO",
    "UNDO": "UNDO",
    "REDO": "REDO",
}


class CommandParseError(ValueError):
    """Raised when a CAD command string is malformed or contains unsafe tokens."""


def parse_coord_token(token: str, last_pt: Point2D = (0.0, 0.0)) -> Point2D:
    """Parse absolute 'x,y', relative '@dx,dy', or polar '@dist<deg' coordinates."""
    s = token.strip()
    m_abs = _COORD_ABS_RE.fullmatch(s)
    if m_abs:
        x, y = float(m_abs.group(1)), float(m_abs.group(2))
        if not (math.isfinite(x) and math.isfinite(y)):
            raise CommandParseError(f"Non-finite coordinate in {token!r}")
        return (x, y)

    m_rel = _COORD_REL_RE.fullmatch(s)
    if m_rel:
        dx, dy = float(m_rel.group(1)), float(m_rel.group(2))
        if not (math.isfinite(dx) and math.isfinite(dy)):
            raise CommandParseError(f"Non-finite relative coordinate in {token!r}")
        return (float(last_pt[0]) + dx, float(last_pt[1]) + dy)

    m_pol = _COORD_POLAR_RE.fullmatch(s)
    if m_pol:
        dist, deg = float(m_pol.group(1)), float(m_pol.group(2))
        if not (math.isfinite(dist) and math.isfinite(deg)):
            raise CommandParseError(f"Non-finite polar coordinate in {token!r}")
        rad = math.radians(deg)
        return (float(last_pt[0]) + dist * math.cos(rad), float(last_pt[1]) + dist * math.sin(rad))

    raise CommandParseError(f"Invalid coordinate token {token!r}; expected 'x,y', '@dx,dy', or '@dist<deg'.")


def _parse_float(token: str, label: str = "number") -> float:
    try:
        val = float(token)
    except ValueError as exc:
        raise CommandParseError(f"Invalid {label} {token!r}") from exc
    if not math.isfinite(val):
        raise CommandParseError(f"Non-finite {label} {token!r}")
    return val


def _parse_ids(token: str) -> list[str]:
    ids = [part.strip() for part in token.split(",") if part.strip()]
    if not ids:
        raise CommandParseError("Expected at least one entity ID.")
    for eid in ids:
        if not re.fullmatch(r"[A-Za-z0-9_\-:]+", eid):
            raise CommandParseError(f"Unsafe entity ID token {eid!r}")
    return ids


def parse_command_line(
    command_line: str,
    *,
    last_point: Point2D = (0.0, 0.0),
    active_layer: str = "0",
    active_sheet_id: str | None = None,
) -> dict[str, Any]:
    """Parse a single AutoCAD-style command string safely into CadCommandOp(s) or history action."""
    if not isinstance(command_line, str):
        raise CommandParseError("Command line must be a string.")
    raw = command_line.strip()
    if not raw:
        raise CommandParseError("Command line cannot be empty.")
    if len(raw) > _MAX_COMMAND_LEN:
        raise CommandParseError(f"Command line exceeds max length {_MAX_COMMAND_LEN}.")
    if _FORBIDDEN_PATTERN.search(raw):
        raise CommandParseError("Command line contains forbidden control or shell-injection characters.")

    try:
        tokens = shlex.split(raw)
    except ValueError as exc:
        raise CommandParseError(f"Unbalanced quotes in command line: {exc}") from exc
    if not tokens:
        raise CommandParseError("Empty command.")

    alias_key = tokens[0].upper()
    canonical = COMMAND_ALIASES.get(alias_key)
    if canonical is None:
        raise CommandParseError(f"Unknown CAD command or alias: {tokens[0]!r}")

    args = tokens[1:]
    cur_pt = (float(last_point[0]), float(last_point[1]))
    ops: list[CadCommandOp] = []
    history_action: str | None = None

    if canonical == "UNDO":
        history_action = "undo"
    elif canonical == "REDO":
        history_action = "redo"
    elif canonical == "LINE":
        if len(args) < 2:
            raise CommandParseError("LINE requires at least 2 points: L x1,y1 x2,y2 ...")
        pts: list[Point2D] = []
        for tok in args:
            cur_pt = parse_coord_token(tok, cur_pt)
            pts.append(cur_pt)
        for i in range(len(pts) - 1):
            ops.append(AddLineOp(layer=active_layer, sheet_id=active_sheet_id, start=pts[i], end=pts[i + 1]))
    elif canonical == "PLINE":
        if len(args) < 2:
            raise CommandParseError("PLINE requires at least 2 points: PL x1,y1 x2,y2 ... [C]")
        closed = False
        coord_args = list(args)
        if coord_args[-1].upper() in ("C", "CL", "CLOSE"):
            closed = True
            coord_args.pop()
        if len(coord_args) < 2:
            raise CommandParseError("PLINE requires at least 2 points.")
        verts: list[PolyVertex2D] = []
        for tok in coord_args:
            cur_pt = parse_coord_token(tok, cur_pt)
            verts.append(PolyVertex2D(x=cur_pt[0], y=cur_pt[1], bulge=0.0))
        ops.append(AddPolylineOp(layer=active_layer, sheet_id=active_sheet_id, vertices=verts, closed=closed))
    elif canonical == "RECTANG":
        if len(args) != 2:
            raise CommandParseError("RECTANG requires 2 corner points: REC x1,y1 x2,y2")
        p1 = parse_coord_token(args[0], cur_pt)
        p2 = parse_coord_token(args[1], p1)
        cur_pt = p2
        verts = [
            PolyVertex2D(x=p1[0], y=p1[1]),
            PolyVertex2D(x=p2[0], y=p1[1]),
            PolyVertex2D(x=p2[0], y=p2[1]),
            PolyVertex2D(x=p1[0], y=p2[1]),
        ]
        ops.append(AddPolylineOp(layer=active_layer, sheet_id=active_sheet_id, vertices=verts, closed=True))
    elif canonical == "CIRCLE":
        if len(args) != 2:
            raise CommandParseError("CIRCLE requires center and radius: C cx,cy r")
        center = parse_coord_token(args[0], cur_pt)
        radius = _parse_float(args[1], "radius")
        cur_pt = center
        ops.append(AddCircleOp(layer=active_layer, sheet_id=active_sheet_id, center=center, radius_m=radius))
    elif canonical == "ARC":
        if len(args) != 4:
            raise CommandParseError("ARC requires center radius start_deg end_deg: A cx,cy r a0 a1")
        center = parse_coord_token(args[0], cur_pt)
        radius = _parse_float(args[1], "radius")
        a0 = _parse_float(args[2], "start_deg")
        a1 = _parse_float(args[3], "end_deg")
        cur_pt = center
        ops.append(AddArcOp(layer=active_layer, sheet_id=active_sheet_id, center=center, radius_m=radius, start_deg=a0, end_deg=a1))
    elif canonical == "WALL":
        if len(args) < 2 or len(args) > 4:
            raise CommandParseError("WALL requires start end [thickness_m] [height_m]: W x1,y1 x2,y2 [0.23]")
        p1 = parse_coord_token(args[0], cur_pt)
        p2 = parse_coord_token(args[1], p1)
        cur_pt = p2
        thick = _parse_float(args[2], "thickness_m") if len(args) >= 3 else 0.23
        height = _parse_float(args[3], "height_m") if len(args) >= 4 else 3.2
        layer = "A-WALL" if active_layer == "0" else active_layer
        ops.append(AddWallOp(layer=layer, sheet_id=active_sheet_id, start=p1, end=p2, thickness_m=thick, height_m=height))
    elif canonical in ("DOOR", "WINDOW"):
        if len(args) < 2 or len(args) > 3:
            raise CommandParseError(f"{canonical} requires wall_id offset_m [width_m]")
        wall_id = _parse_ids(args[0])[0]
        off = _parse_float(args[1], "offset_m")
        default_w = 0.9 if canonical == "DOOR" else 1.5
        width = _parse_float(args[2], "width_m") if len(args) >= 3 else default_w
        ops.append(
            AddOpeningOp(
                layer="A-DOOR" if canonical == "DOOR" else "A-GLAZ",
                sheet_id=active_sheet_id,
                host_wall_id=wall_id,
                opening_kind="door" if canonical == "DOOR" else "window",
                offset_m=off,
                width_m=width,
                height_m=2.1 if canonical == "DOOR" else 1.2,
                sill_height_m=0.0 if canonical == "DOOR" else 0.9,
            )
        )
    elif canonical == "ROOM":
        if len(args) < 3:
            raise CommandParseError("ROOM requires at least 3 boundary vertices: RM x1,y1 x2,y2 x3,y3 ...")
        verts = []
        for tok in args:
            cur_pt = parse_coord_token(tok, cur_pt)
            verts.append(PolyVertex2D(x=cur_pt[0], y=cur_pt[1]))
        ops.append(AddPolylineOp(layer="A-AREA-IDEN", sheet_id=active_sheet_id, vertices=verts, closed=True))
    elif canonical in ("DIMLINEAR", "DIMALIGNED"):
        if len(args) < 2 or len(args) > 3:
            raise CommandParseError(f"{canonical} requires p1 p2 [offset_m]")
        p1 = parse_coord_token(args[0], cur_pt)
        p2 = parse_coord_token(args[1], p1)
        cur_pt = p2
        off = _parse_float(args[2], "offset_m") if len(args) >= 3 else 0.6
        ops.append(
            AddDimensionOp(
                layer="A-DIMS",
                sheet_id=active_sheet_id,
                dim_kind="linear" if canonical == "DIMLINEAR" else "aligned",
                p1=p1,
                p2=p2,
                offset_m=off,
            )
        )
    elif canonical == "TEXT":
        if len(args) < 2 or len(args) > 3:
            raise CommandParseError('TEXT requires position "text" [height_m]')
        pos = parse_coord_token(args[0], cur_pt)
        cur_pt = pos
        txt = args[1]
        h = _parse_float(args[2], "height_m") if len(args) >= 3 else 0.25
        ops.append(AddTextOp(layer="A-ANNO-TEXT", sheet_id=active_sheet_id, position=pos, text=txt, height_m=h))
    elif canonical == "HATCH":
        if len(args) < 3:
            raise CommandParseError("HATCH requires at least 3 boundary points: H x1,y1 x2,y2 x3,y3 ...")
        loop: list[Point2D] = []
        for tok in args:
            cur_pt = parse_coord_token(tok, cur_pt)
            loop.append(cur_pt)
        ops.append(AddHatchOp(layer="A-WALL-PATT", sheet_id=active_sheet_id, outer_loop=loop))
    elif canonical == "TRIM":
        if len(args) != 3:
            raise CommandParseError("TRIM requires target_id cutting_id1[,id2] pick_x,pick_y")
        tid = _parse_ids(args[0])[0]
        cids = _parse_ids(args[1])
        pick = parse_coord_token(args[2], cur_pt)
        ops.append(TrimEntityOp(target_id=tid, cutting_ids=cids, pick_point=pick))
    elif canonical == "EXTEND":
        if len(args) != 3:
            raise CommandParseError("EXTEND requires target_id boundary_id1[,id2] pick_x,pick_y")
        tid = _parse_ids(args[0])[0]
        bids = _parse_ids(args[1])
        pick = parse_coord_token(args[2], cur_pt)
        ops.append(ExtendEntityOp(target_id=tid, boundary_ids=bids, pick_point=pick))
    elif canonical == "OFFSET":
        if len(args) != 3:
            raise CommandParseError("OFFSET requires entity_id distance_m side_x,side_y")
        eid = _parse_ids(args[0])[0]
        dist = _parse_float(args[1], "distance_m")
        side_pt = parse_coord_token(args[2], cur_pt)
        ops.append(OffsetEntityOp(entity_id=eid, distance_m=dist, side_point=side_pt))
    elif canonical == "FILLET":
        if len(args) < 2 or len(args) > 3:
            raise CommandParseError("FILLET requires id_a id_b [radius_m]")
        ida = _parse_ids(args[0])[0]
        idb = _parse_ids(args[1])[0]
        rad = _parse_float(args[2], "radius_m") if len(args) >= 3 else 0.0
        ops.append(FilletEntitiesOp(entity_id_a=ida, entity_id_b=idb, radius_m=rad))
    elif canonical == "CHAMFER":
        if len(args) < 3 or len(args) > 4:
            raise CommandParseError("CHAMFER requires id_a id_b dist_a [dist_b]")
        ida = _parse_ids(args[0])[0]
        idb = _parse_ids(args[1])[0]
        da = _parse_float(args[2], "distance_a")
        db = _parse_float(args[3], "distance_b") if len(args) >= 4 else da
        ops.append(ChamferEntitiesOp(entity_id_a=ida, entity_id_b=idb, distance_a=da, distance_b=db))
    elif canonical == "MOVE":
        if len(args) == 2:
            eids = _parse_ids(args[0])
            delta = parse_coord_token(args[1], (0.0, 0.0))
            dx, dy = delta
        elif len(args) == 3:
            eids = _parse_ids(args[0])
            p1 = parse_coord_token(args[1], cur_pt)
            p2 = parse_coord_token(args[2], p1)
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            cur_pt = p2
        else:
            raise CommandParseError("MOVE requires entity_ids dx,dy OR entity_ids base_pt dest_pt")
        ops.append(MoveEntitiesOp(entity_ids=eids, dx=dx, dy=dy))
    elif canonical == "STRETCH":
        if len(args) == 2:
            eids = _parse_ids(args[0])
            dx, dy = parse_coord_token(args[1], (0.0, 0.0))
            ops.append(StretchEntitiesOp(entity_ids=eids, dx=dx, dy=dy))
        elif len(args) == 3:
            eids = _parse_ids(args[0])
            third_up = args[2].strip().lower()
            if third_up in ("all", "start", "end", "inside_window"):
                dx, dy = parse_coord_token(args[1], (0.0, 0.0))
                ops.append(StretchEntitiesOp(entity_ids=eids, dx=dx, dy=dy, endpoint_mode=third_up))  # type: ignore[arg-type]
            else:
                p1 = parse_coord_token(args[1], cur_pt)
                p2 = parse_coord_token(args[2], p1)
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                cur_pt = p2
                ops.append(StretchEntitiesOp(entity_ids=eids, dx=dx, dy=dy))
        elif len(args) == 4:
            eids = _parse_ids(args[0])
            dx, dy = parse_coord_token(args[1], (0.0, 0.0))
            wmin = parse_coord_token(args[2], (0.0, 0.0))
            wmax = parse_coord_token(args[3], (0.0, 0.0))
            ops.append(StretchEntitiesOp(entity_ids=eids, dx=dx, dy=dy, window_min=wmin, window_max=wmax, endpoint_mode="inside_window"))
        else:
            raise CommandParseError("STRETCH requires 'ids dx,dy', 'ids dx,dy mode', 'ids p1 p2', or 'ids dx,dy wx0,wy0 wx1,wy1'")
    elif canonical == "COPY":
        if len(args) == 2:
            eids = _parse_ids(args[0])
            dx, dy = parse_coord_token(args[1], (0.0, 0.0))
        elif len(args) == 3:
            eids = _parse_ids(args[0])
            p1 = parse_coord_token(args[1], cur_pt)
            p2 = parse_coord_token(args[2], p1)
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            cur_pt = p2
        else:
            raise CommandParseError("COPY requires entity_ids dx,dy OR entity_ids base_pt dest_pt")
        ops.append(CopyEntitiesOp(entity_ids=eids, dx=dx, dy=dy))
    elif canonical == "ROTATE":
        if len(args) != 3:
            raise CommandParseError("ROTATE requires entity_ids pivot_x,pivot_y angle_deg")
        eids = _parse_ids(args[0])
        pivot = parse_coord_token(args[1], cur_pt)
        ang = _parse_float(args[2], "angle_deg")
        ops.append(RotateEntitiesOp(entity_ids=eids, pivot=pivot, angle_deg=ang))
    elif canonical == "MIRROR":
        if len(args) != 3:
            raise CommandParseError("MIRROR requires entity_ids p1 p2")
        eids = _parse_ids(args[0])
        p1 = parse_coord_token(args[1], cur_pt)
        p2 = parse_coord_token(args[2], p1)
        ops.append(MirrorEntitiesOp(entity_ids=eids, axis_p1=p1, axis_p2=p2, keep_original=True))
    elif canonical == "ARRAY":
        if len(args) == 5:
            eids = _parse_ids(args[0])
            rows = int(_parse_float(args[1], "rows"))
            cols = int(_parse_float(args[2], "cols"))
            rsp = _parse_float(args[3], "row_spacing_m")
            csp = _parse_float(args[4], "col_spacing_m")
            ops.append(ArrayEntitiesOp(entity_ids=eids, array_kind="rectangular", rows=rows, cols=cols, row_spacing_m=rsp, col_spacing_m=csp))
        elif len(args) == 4:
            eids = _parse_ids(args[0])
            ctr = parse_coord_token(args[1], cur_pt)
            cnt = int(_parse_float(args[2], "count"))
            ang = _parse_float(args[3], "total_angle_deg")
            ops.append(ArrayEntitiesOp(entity_ids=eids, array_kind="polar", center=ctr, count=cnt, total_angle_deg=ang))
        else:
            raise CommandParseError("ARRAY requires 'ids rows cols row_sp col_sp' or 'ids cx,cy count total_deg'")
    elif canonical == "ERASE":
        if len(args) != 1:
            raise CommandParseError("ERASE requires entity_ids: E id1[,id2]")
        eids = _parse_ids(args[0])
        ops.append(DeleteEntitiesOp(entity_ids=eids))
    elif canonical == "LAYER":
        if len(args) < 1 or len(args) > 3:
            raise CommandParseError("LAYER requires layer_id [color_hex] [lineweight_mm]")
        lid = args[0]
        color_hex = args[1] if len(args) >= 2 and re.fullmatch(r"#[0-9a-fA-F]{6}", args[1]) else None
        lw = _parse_float(args[2], "lineweight_mm") if len(args) >= 3 else None
        ops.append(SetLayerOp(layer_id=lid, name=lid, color_hex=color_hex, lineweight_mm=lw))

    return {
        "command": canonical,
        "ops": ops,
        "history_action": history_action,
        "last_point": cur_pt,
    }


def parse_command_lines(
    lines: Sequence[str],
    *,
    last_point: Point2D = (0.0, 0.0),
    active_layer: str = "0",
    active_sheet_id: str | None = None,
) -> list[CadCommandOp]:
    """Parse multiple command lines sequentially, threading last_point across commands."""
    all_ops: list[CadCommandOp] = []
    cur_pt = last_point
    for line in lines:
        if not str(line).strip():
            continue
        res = parse_command_line(
            line,
            last_point=cur_pt,
            active_layer=active_layer,
            active_sheet_id=active_sheet_id,
        )
        cur_pt = res["last_point"]
        all_ops.extend(res["ops"])
    return all_ops
