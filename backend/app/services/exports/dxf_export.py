"""ASCII AutoCAD DXF (AC1015) 3D exporter for StruvoCivil structural geometry."""

from __future__ import annotations

import math
from typing import Any

_LAYER_COLORS = {
    "DECK": 7,
    "GIRDERS": 4,
    "PIERS": 3,
    "PIER_CAPS": 3,
    "ABUTMENTS": 6,
    "WINGWALLS": 6,
    "CABLES": 2,
    "ASPHALT": 8,
    "BARRIERS": 1,
    "RAILINGS": 1,
    "FOOTINGS": 5,
    "PILES": 5,
    "PILE_CAPS": 5,
    "PIPE_DRAIN": 140,
    "DRAINAGE": 140,
}


def _dxf_layer(layer: str) -> str:
    clean = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (layer or "MISC").upper())
    return clean[:31] or "MISC"


def _rot_zyx(px: float, py: float, pz: float, rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[float, float, float]:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # Rz * Ry * Rx
    y1, z1 = py * cx - pz * sx, py * sx + pz * cx
    x1 = px
    x2, z2 = x1 * cy + z1 * sy, -x1 * sy + z1 * cy
    y2 = y1
    x3, y3 = x2 * cz - y2 * sz, x2 * sz + y2 * cz
    return x3, y3, z2


def _write_3dface(out: list[str], layer: str, pts: list[tuple[float, float, float]]) -> None:
    p0, p1, p2, p3 = pts
    out.extend([
        "0", "3DFACE",
        "8", layer,
        "10", f"{p0[0]:.4f}", "20", f"{p0[1]:.4f}", "30", f"{p0[2]:.4f}",
        "11", f"{p1[0]:.4f}", "21", f"{p1[1]:.4f}", "31", f"{p1[2]:.4f}",
        "12", f"{p2[0]:.4f}", "22", f"{p2[1]:.4f}", "32", f"{p2[2]:.4f}",
        "13", f"{p3[0]:.4f}", "23", f"{p3[1]:.4f}", "33", f"{p3[2]:.4f}",
    ])


def _write_line(out: list[str], layer: str, start: tuple[float, float, float], end: tuple[float, float, float]) -> None:
    out.extend([
        "0", "LINE",
        "8", layer,
        "10", f"{start[0]:.4f}", "20", f"{start[1]:.4f}", "30", f"{start[2]:.4f}",
        "11", f"{end[0]:.4f}", "21", f"{end[1]:.4f}", "31", f"{end[2]:.4f}",
    ])


def generate_dxf(geometry_spec: dict[str, Any]) -> bytes:
    """Serialize geometry_spec objects into an AutoCAD-compatible ASCII DXF."""
    objects = geometry_spec.get("objects") or []
    layers = sorted({_dxf_layer(str(o.get("layer") or "MISC")) for o in objects}) or ["0"]

    out: list[str] = [
        "0", "SECTION",
        "2", "HEADER",
        "9", "$ACADVER", "1", "AC1015",
        "9", "$INSUNITS", "70", "6",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "TABLES",
        "0", "TABLE",
        "2", "LAYER",
        "70", str(len(layers)),
    ]
    for lyr in layers:
        color = _LAYER_COLORS.get(lyr, 7)
        out.extend(["0", "LAYER", "2", lyr, "70", "0", "62", str(color), "6", "CONTINUOUS"])
    out.extend(["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"])

    for obj in objects:
        lyr = _dxf_layer(str(obj.get("layer") or "MISC"))
        kind = obj.get("kind", "box")
        if kind in ("box", "extrusion"):
            cx, cy, cz = [float(v) for v in (obj.get("center") or [0, 0, 0])]
            sx, sy, sz = [float(v) for v in (obj.get("size") or [1, 1, 1])]
            rot3 = obj.get("rotation_deg") or [0.0, 0.0, float(obj.get("rotation_z_deg") or 0.0)]
            rx, ry, rz = float(rot3[0]), float(rot3[1]), float(rot3[2])
            hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
            local = [
                (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
            ]
            w = [
                tuple(a + b for a, b in zip((cx, cy, cz), _rot_zyx(lx, ly, lz, rx, ry, rz)))
                for lx, ly, lz in local
            ]
            faces = [
                [w[0], w[1], w[2], w[3]],  # bottom
                [w[4], w[5], w[6], w[7]],  # top
                [w[0], w[1], w[5], w[4]],  # south
                [w[1], w[2], w[6], w[5]],  # east
                [w[2], w[3], w[7], w[6]],  # north
                [w[3], w[0], w[4], w[7]],  # west
            ]
            for f in faces:
                _write_3dface(out, lyr, f)
        elif kind in ("cylinder", "sweep"):
            s = obj.get("start") or [0, 0, 0]
            e = obj.get("end") or [0, 0, 1]
            _write_line(out, lyr, (float(s[0]), float(s[1]), float(s[2])), (float(e[0]), float(e[1]), float(e[2])))

    out.extend(["0", "ENDSEC", "0", "EOF"])
    return ("\n".join(out) + "\n").encode("ascii", errors="replace")
