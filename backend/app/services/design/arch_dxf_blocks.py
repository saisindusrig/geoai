"""ISO 13567 layers, parametric CAD blocks/ATTDEFs, _ARCHTICK dimensions, and island hatches.

Provides reusable DXF entity builders via ``ezdxf`` as well as deterministic 2D
vector primitives shared by ReportLab PDF and SVG architectural plotters.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

import ezdxf
from ezdxf import const as ezconst

# ---------------------------------------------------------------------------
# ISO 13567 Layer Standards (Architecture & BIM Coordination)
# ---------------------------------------------------------------------------

ISO_13567_LAYERS: dict[str, dict[str, Any]] = {
    "0": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.25,
        "plot": True,
        "description": "Default CAD kernel layer",
    },
    "A-WALL-FULL": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.35,
        "plot": True,
        "description": "Full-height loadbearing & exterior walls (ISO 13567)",
    },
    "A-WALL-INTR": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.25,
        "plot": True,
        "description": "Interior partition walls (ISO 13567)",
    },
    "A-WALL-PATT": {
        "color": 8,
        "linetype": "Continuous",
        "lineweight_mm": 0.13,
        "plot": True,
        "description": "Wall core poché and section cut hatching",
    },
    "A-DOOR": {
        "color": 3,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "Doors, frames, swing arcs, and door tags",
    },
    "A-WIND": {
        "color": 4,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "Windows, mullions, sills, and window tags",
    },
    "A-PLUMB-FIXT": {
        "color": 6,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "Sanitary & plumbing fixtures (WC, basins, sinks)",
    },
    "A-EQPM": {
        "color": 6,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "Fixed architectural & MEP equipment blocks",
    },
    "A-ANNO-DIMS": {
        "color": 1,
        "linetype": "Continuous",
        "lineweight_mm": 0.13,
        "plot": True,
        "description": "Dimension strings, leaders, and architectural ticks",
    },
    "A-ANNO-TEXT": {
        "color": 2,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "General notes, room names, and tag attributes",
    },
    "A-ANNO-TTLB": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.35,
        "plot": True,
        "description": "ISO 5457 borders, ISO 7200 title block & ISO 19650 stamps",
    },
    "A-AREA-ROOM": {
        "color": 5,
        "linetype": "DASHED",
        "lineweight_mm": 0.13,
        "plot": True,
        "description": "Room zone boundaries and gross/net area loops",
    },
    "A-GRID": {
        "color": 8,
        "linetype": "CENTER",
        "lineweight_mm": 0.13,
        "plot": True,
        "description": "Structural/architectural grid lines and axis bubbles",
    },
    "A-REVCLOUD": {
        "color": 1,
        "linetype": "Continuous",
        "lineweight_mm": 0.25,
        "plot": True,
        "description": "Revision clouds and revision delta triangles",
    },
    "A-MARKUP": {
        "color": 1,
        "linetype": "Continuous",
        "lineweight_mm": 0.18,
        "plot": True,
        "description": "Non-destructive review markups and coordination callouts",
    },
    "A-SECT-LINE": {
        "color": 6,
        "linetype": "DASHDOT",
        "lineweight_mm": 0.35,
        "plot": True,
        "description": "Section cut lines, directional flags, and references",
    },
    "A-DETL-CALL": {
        "color": 6,
        "linetype": "DASHED",
        "lineweight_mm": 0.25,
        "plot": True,
        "description": "Large-scale (e.g. 1:20) detail callout zones and references",
    },
    "A-XREF": {
        "color": 9,
        "linetype": "Continuous",
        "lineweight_mm": 0.13,
        "plot": True,
        "description": "Screened external reference / site underlay geometry",
    },
    "A-ELEV": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.25,
        "plot": True,
        "description": "Building elevation profiles and facade lines",
    },
    "A-SECT": {
        "color": 7,
        "linetype": "Continuous",
        "lineweight_mm": 0.35,
        "plot": True,
        "description": "Building cross-section cut profiles",
    },
}

_DXF_LINETYPES: dict[str, tuple[str, list[float]]] = {
    "DASHED": ("Dashed __ __ __ __", [0.6, 0.4, -0.2]),
    "CENTER": ("Center ____ _ ____ _", [1.0, 0.6, -0.15, 0.1, -0.15]),
    "DASHDOT": ("Dash dot ___ . ___ .", [0.9, 0.5, -0.15, 0.1, -0.15]),
    "PHANTOM": ("Phantom ____ _ _ ____", [1.2, 0.6, -0.15, 0.1, -0.15, 0.1, -0.15]),
    "HIDDEN": ("Hidden _ _ _ _", [0.4, 0.25, -0.15]),
}


def _mm_to_dxf_lw(lineweight_mm: float) -> int:
    """Convert millimetres to DXF lineweight integer (hundredths of a mm)."""
    return max(5, min(211, int(round(float(lineweight_mm) * 100.0))))


def ensure_iso_13567_linetypes(doc: ezdxf.document.Drawing) -> None:
    """Register standard ISO line types in the DXF drawing if missing."""
    for name, (desc, pattern) in _DXF_LINETYPES.items():
        if name not in doc.linetypes:
            try:
                doc.linetypes.add(name=name, pattern=pattern, description=desc)
            except Exception:
                # Fallback if drawing version handles standard linetypes differently
                pass


def ensure_iso_13567_layers(
    doc: ezdxf.document.Drawing,
    *,
    extra_layers: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Ensure all ISO 13567 architectural layers exist on ``doc``."""
    ensure_iso_13567_linetypes(doc)
    combined = dict(ISO_13567_LAYERS)
    if extra_layers:
        combined.update(extra_layers)

    created_or_verified: list[str] = []
    for name, spec in combined.items():
        color = int(spec.get("color", 7))
        lt = str(spec.get("linetype", "Continuous"))
        if lt != "Continuous" and lt not in doc.linetypes:
            lt = "Continuous"
        lw = _mm_to_dxf_lw(float(spec.get("lineweight_mm", 0.25)))
        plot_flag = bool(spec.get("plot", True))

        if name in doc.layers:
            layer = doc.layers.get(name)
        else:
            layer = doc.layers.add(name=name)
        layer.color = color
        layer.dxf.linetype = lt
        try:
            layer.dxf.lineweight = lw
        except Exception:
            pass
        try:
            layer.dxf.plot = 1 if plot_flag else 0
        except Exception:
            pass
        created_or_verified.append(name)
    return created_or_verified


# ---------------------------------------------------------------------------
# Architectural Dimension Style & _ARCHTICK Block
# ---------------------------------------------------------------------------


def ensure_arch_tick_block(doc: ezdxf.document.Drawing, name: str = "_ARCHTICK") -> str:
    """Create the canonical DXF ``_ARCHTICK`` diagonal slash block (unit size = 1.0)."""
    if name in doc.blocks:
        return name
    blk = doc.blocks.new(name=name)
    blk.add_lwpolyline([(-0.5, -0.5), (0.5, 0.5)], dxfattribs={"layer": "0", "lineweight": 35})
    return name


def ensure_arch_dimstyle(
    doc: ezdxf.document.Drawing,
    name: str = "STRUVO_ARCH",
    *,
    tick_size: float = 0.14,
    text_height: float = 0.18,
    unit_scale: float = 1000.0,
    decimal_places: int = 0,
) -> str:
    """Create or update an ISO-style architectural dimension style using ``_ARCHTICK``."""
    tick_name = ensure_arch_tick_block(doc, "_ARCHTICK")
    if name in doc.dimstyles:
        ds = doc.dimstyles.get(name)
    else:
        ds = doc.dimstyles.new(name=name)

    ds.dxf.dimblk = tick_name
    ds.dxf.dimblk1 = tick_name
    ds.dxf.dimblk2 = tick_name
    ds.dxf.dimasz = float(tick_size)
    ds.dxf.dimtxt = float(text_height)
    ds.dxf.dimexo = float(tick_size) * 0.75
    ds.dxf.dimexe = float(tick_size) * 1.1
    ds.dxf.dimgap = float(text_height) * 0.35
    ds.dxf.dimlfac = float(unit_scale)
    ds.dxf.dimdec = int(decimal_places)
    ds.dxf.dimtad = 1  # text above dim line
    ds.dxf.dimtih = 0  # text aligned with dim line
    ds.dxf.dimtoh = 0
    ds.dxf.dimclrd = 1
    ds.dxf.dimclre = 1
    ds.dxf.dimclrt = 2
    return name


def add_arch_dimension(
    msp: Any,
    doc: ezdxf.document.Drawing,
    p1: tuple[float, float],
    p2: tuple[float, float],
    *,
    offset_m: float = 0.65,
    layer: str = "A-ANNO-DIMS",
    dimstyle: str = "STRUVO_ARCH",
    text_override: str | None = None,
    unit_scale: float = 1000.0,
) -> Any:
    """Add an aligned architectural dimension with ``_ARCHTICK`` markers."""
    ensure_iso_13567_layers(doc)
    style = ensure_arch_dimstyle(doc, name=dimstyle, unit_scale=unit_scale)
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return None
    nx, ny = -dy / length, dx / length
    base = ((p1[0] + p2[0]) * 0.5 + nx * offset_m, (p1[1] + p2[1]) * 0.5 + ny * offset_m)
    override: dict[str, Any] = {"dimblk": "_ARCHTICK"}
    dim = msp.add_aligned_dim(
        p1=p1,
        p2=p2,
        distance=offset_m,
        dimstyle=style,
        override=override,
        dxfattribs={"layer": layer},
    )
    if text_override is not None:
        dim.dimension.dxf.text = text_override
    try:
        dim.render()
    except Exception:
        # Fallback if ezdxf headless dim render encounters degenerate span
        msp.add_line(p1, (p1[0] + nx * offset_m, p1[1] + ny * offset_m), dxfattribs={"layer": layer})
        msp.add_line(p2, (p2[0] + nx * offset_m, p2[1] + ny * offset_m), dxfattribs={"layer": layer})
        msp.add_line(
            (p1[0] + nx * offset_m, p1[1] + ny * offset_m),
            (p2[0] + nx * offset_m, p2[1] + ny * offset_m),
            dxfattribs={"layer": layer},
        )
        label = text_override or f"{int(round(length * unit_scale))}"
        msp.add_text(label, dxfattribs={"height": 0.16, "layer": "A-ANNO-TEXT", "insert": base})
    return dim


# ---------------------------------------------------------------------------
# Parametric Block + ATTDEF Builders (Doors, Windows, Plumbing, Annotations)
# ---------------------------------------------------------------------------


def _add_attdef(
    blk: Any,
    *,
    tag: str,
    default_text: str,
    prompt: str,
    insert: tuple[float, float],
    height: float = 0.14,
    layer: str = "A-ANNO-TEXT",
) -> Any:
    att = blk.add_attdef(
        tag=tag,
        insert=insert,
        dxfattribs={
            "height": height,
            "layer": layer,
            "prompt": prompt,
        },
    )
    att.dxf.text = default_text
    return att


def build_door_block(
    doc: ezdxf.document.Drawing,
    *,
    name: str = "ARCH_DOOR_SWING",
    width_m: float = 0.90,
    thickness_m: float = 0.045,
    swing_deg: float = 90.0,
    handedness: str = "left",
) -> str:
    """Create a parametric door block with jambs, leaf, swing arc, and ATTDEFs."""
    if name in doc.blocks:
        return name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=name)
    w = max(0.4, float(width_m))
    t = max(0.03, float(thickness_m))
    sign = 1.0 if str(handedness).lower() != "right" else -1.0
    ang = max(15.0, min(180.0, float(swing_deg)))
    rad = math.radians(ang)

    # Door jambs (unit origin at hinge (0, 0), opening along +X from 0 to w)
    blk.add_lwpolyline([(0.0, -0.05), (0.0, 0.05)], dxfattribs={"layer": "A-DOOR"})
    blk.add_lwpolyline([(w, -0.05), (w, 0.05)], dxfattribs={"layer": "A-DOOR"})

    # Door leaf closed-to-open representation at full swing angle
    end_x = w * math.cos(rad)
    end_y = sign * w * math.sin(rad)
    perp_x = -sign * t * math.sin(rad)
    perp_y = t * math.cos(rad)
    blk.add_lwpolyline(
        [
            (0.0, 0.0),
            (end_x, end_y),
            (end_x + perp_x, end_y + perp_y),
            (perp_x, perp_y),
            (0.0, 0.0),
        ],
        close=True,
        dxfattribs={"layer": "A-DOOR"},
    )

    # Swing arc
    if sign > 0:
        blk.add_arc(
            center=(0.0, 0.0),
            radius=w,
            start_angle=0.0,
            end_angle=ang,
            dxfattribs={"layer": "A-DOOR", "linetype": "DASHED" if "DASHED" in doc.linetypes else "Continuous"},
        )
    else:
        blk.add_arc(
            center=(0.0, 0.0),
            radius=w,
            start_angle=360.0 - ang,
            end_angle=360.0,
            dxfattribs={"layer": "A-DOOR", "linetype": "DASHED" if "DASHED" in doc.linetypes else "Continuous"},
        )

    _add_attdef(
        blk,
        tag="DOOR_TAG",
        default_text="D01",
        prompt="Door Tag",
        insert=(w * 0.42, sign * w * 0.45),
        height=0.14,
    )
    _add_attdef(
        blk,
        tag="WIDTH_MM",
        default_text=str(int(round(w * 1000.0))),
        prompt="Door Width (mm)",
        insert=(w * 0.42, sign * w * 0.25),
        height=0.10,
    )
    _add_attdef(
        blk,
        tag="FIRE_RATING",
        default_text="FD0",
        prompt="Fire Rating",
        insert=(w * 0.42, -sign * 0.16),
        height=0.09,
    )
    return name


def insert_door_block(
    msp: Any,
    doc: ezdxf.document.Drawing,
    *,
    position: tuple[float, float],
    width_m: float = 0.90,
    rotation_deg: float = 0.0,
    tag: str = "D01",
    fire_rating: str = "FD0",
    handedness: str = "left",
    layer: str = "A-DOOR",
) -> Any:
    """Insert a parametric door block with populated ATTRIB values."""
    block_name = f"ARCH_DOOR_{int(round(width_m * 1000))}_{'L' if handedness != 'right' else 'R'}"
    build_door_block(doc, name=block_name, width_m=width_m, handedness=handedness)
    ins = msp.add_blockref(
        block_name,
        position,
        dxfattribs={"rotation": float(rotation_deg), "layer": layer},
    )
    ins.add_auto_attribs(
        {
            "DOOR_TAG": tag,
            "WIDTH_MM": str(int(round(width_m * 1000.0))),
            "FIRE_RATING": fire_rating,
        }
    )
    return ins


def build_window_block(
    doc: ezdxf.document.Drawing,
    *,
    name: str = "ARCH_WINDOW_STD",
    width_m: float = 1.20,
    wall_thickness_m: float = 0.23,
) -> str:
    """Create a parametric window block with frame, glazing lines, sill, and ATTDEFs."""
    if name in doc.blocks:
        return name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=name)
    w = max(0.3, float(width_m))
    wt = max(0.10, float(wall_thickness_m))
    hw = wt * 0.5

    # Outer frame & sills
    blk.add_lwpolyline([(0.0, -hw), (w, -hw), (w, hw), (0.0, hw)], close=True, dxfattribs={"layer": "A-WIND"})
    # Mullions / jambs
    blk.add_lwpolyline([(0.05, -hw), (0.05, hw)], dxfattribs={"layer": "A-WIND"})
    blk.add_lwpolyline([(w - 0.05, -hw), (w - 0.05, hw)], dxfattribs={"layer": "A-WIND"})
    # Double-pane glazing centerlines
    blk.add_line((0.05, -0.015), (w - 0.05, -0.015), dxfattribs={"layer": "A-WIND"})
    blk.add_line((0.05, 0.015), (w - 0.05, 0.015), dxfattribs={"layer": "A-WIND"})

    _add_attdef(
        blk,
        tag="WINDOW_TAG",
        default_text="W01",
        prompt="Window Tag",
        insert=(w * 0.42, hw + 0.14),
        height=0.14,
    )
    _add_attdef(
        blk,
        tag="SIZE_MM",
        default_text=f"{int(round(w * 1000))}x1200",
        prompt="Window Size (mm)",
        insert=(w * 0.35, -hw - 0.20),
        height=0.10,
    )
    return name


def insert_window_block(
    msp: Any,
    doc: ezdxf.document.Drawing,
    *,
    position: tuple[float, float],
    width_m: float = 1.20,
    wall_thickness_m: float = 0.23,
    height_m: float = 1.20,
    rotation_deg: float = 0.0,
    tag: str = "W01",
    layer: str = "A-WIND",
) -> Any:
    """Insert a parametric window block with populated ATTRIB values."""
    block_name = f"ARCH_WIN_{int(round(width_m * 1000))}_{int(round(wall_thickness_m * 1000))}"
    build_window_block(doc, name=block_name, width_m=width_m, wall_thickness_m=wall_thickness_m)
    ins = msp.add_blockref(
        block_name,
        position,
        dxfattribs={"rotation": float(rotation_deg), "layer": layer},
    )
    ins.add_auto_attribs(
        {
            "WINDOW_TAG": tag,
            "SIZE_MM": f"{int(round(width_m * 1000))}x{int(round(height_m * 1000))}",
        }
    )
    return ins


def build_plumbing_fixture_block(
    doc: ezdxf.document.Drawing,
    *,
    fixture_type: str = "wc",
    name: str | None = None,
) -> str:
    """Create a parametric plumbing/sanitary fixture block with ATTDEFs."""
    ft = str(fixture_type).strip().lower()
    blk_name = name or f"ARCH_FIXTURE_{ft.upper()}"
    if blk_name in doc.blocks:
        return blk_name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=blk_name)

    if ft == "wc":
        # Tank + elongated bowl centered at back-center (0, 0), projecting +Y
        blk.add_lwpolyline([(-0.22, 0.0), (0.22, 0.0), (0.22, 0.18), (-0.22, 0.18)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_ellipse(center=(0.0, 0.44), major_axis=(0.0, 0.24), ratio=0.72, dxfattribs={"layer": "A-PLUMB-FIXT"})
        tag_default = "WC-1"
    elif ft == "basin":
        blk.add_lwpolyline([(-0.28, 0.0), (0.28, 0.0), (0.28, 0.42), (-0.28, 0.42)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_ellipse(center=(0.0, 0.22), major_axis=(0.20, 0.0), ratio=0.75, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_circle((0.0, 0.18), radius=0.025, dxfattribs={"layer": "A-PLUMB-FIXT"})
        tag_default = "WB-1"
    elif ft == "sink":
        blk.add_lwpolyline([(-0.45, 0.0), (0.45, 0.0), (0.45, 0.55), (-0.45, 0.55)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_lwpolyline([(-0.38, 0.08), (-0.03, 0.08), (-0.03, 0.46), (-0.38, 0.46)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_lwpolyline([(0.03, 0.08), (0.38, 0.08), (0.38, 0.46), (0.03, 0.46)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        tag_default = "SK-1"
    else:
        # Shower / tub tray
        blk.add_lwpolyline([(-0.45, 0.0), (0.45, 0.0), (0.45, 0.90), (-0.45, 0.90)], close=True, dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_line((-0.45, 0.0), (0.45, 0.90), dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_line((0.45, 0.0), (-0.45, 0.90), dxfattribs={"layer": "A-PLUMB-FIXT"})
        blk.add_circle((0.0, 0.45), radius=0.04, dxfattribs={"layer": "A-PLUMB-FIXT"})
        tag_default = "SH-1"

    _add_attdef(
        blk,
        tag="FIXTURE_TAG",
        default_text=tag_default,
        prompt="Fixture Tag",
        insert=(-0.15, -0.18),
        height=0.11,
    )
    _add_attdef(
        blk,
        tag="FIXTURE_TYPE",
        default_text=ft.upper(),
        prompt="Fixture Type",
        insert=(-0.15, -0.32),
        height=0.09,
    )
    return blk_name


def insert_plumbing_fixture_block(
    msp: Any,
    doc: ezdxf.document.Drawing,
    *,
    position: tuple[float, float],
    fixture_type: str = "wc",
    rotation_deg: float = 0.0,
    tag: str | None = None,
    layer: str = "A-PLUMB-FIXT",
) -> Any:
    """Insert a plumbing fixture block with populated ATTRIB values."""
    blk_name = build_plumbing_fixture_block(doc, fixture_type=fixture_type)
    ins = msp.add_blockref(
        blk_name,
        position,
        dxfattribs={"rotation": float(rotation_deg), "layer": layer},
    )
    ft = fixture_type.strip().upper()
    ins.add_auto_attribs(
        {
            "FIXTURE_TAG": tag or f"{ft}-1",
            "FIXTURE_TYPE": ft,
        }
    )
    return ins


def build_north_arrow_block(doc: ezdxf.document.Drawing, *, name: str = "ARCH_NORTH_ARROW") -> str:
    """Create a standard architectural north arrow block with ``ATTDEF``."""
    if name in doc.blocks:
        return name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=name)
    blk.add_circle((0.0, 0.0), radius=0.45, dxfattribs={"layer": "A-ANNO-TEXT"})
    blk.add_lwpolyline([(0.0, 0.45), (-0.18, -0.25), (0.0, -0.10), (0.18, -0.25)], close=True, dxfattribs={"layer": "A-ANNO-TEXT"})
    solid = blk.add_solid([(0.0, 0.45), (-0.18, -0.25), (0.0, -0.10)], dxfattribs={"layer": "A-ANNO-TEXT"})
    _ = solid
    _add_attdef(
        blk,
        tag="NORTH_LABEL",
        default_text="N",
        prompt="North Symbol Label",
        insert=(-0.08, 0.54),
        height=0.20,
    )
    return name


def insert_north_arrow(
    msp: Any,
    doc: ezdxf.document.Drawing,
    *,
    position: tuple[float, float],
    scale: float = 1.0,
    rotation_deg: float = 0.0,
    label: str = "N",
    layer: str = "A-ANNO-TEXT",
) -> Any:
    """Insert the architectural north arrow block."""
    blk_name = build_north_arrow_block(doc)
    ins = msp.add_blockref(
        blk_name,
        position,
        dxfattribs={"xscale": scale, "yscale": scale, "rotation": rotation_deg, "layer": layer},
    )
    ins.add_auto_attribs({"NORTH_LABEL": label})
    return ins


def build_section_cut_block(doc: ezdxf.document.Drawing, *, name: str = "ARCH_SECTION_CUT") -> str:
    """Create a directional section cut head block with ``SECT_ID`` and ``SHEET_REF`` ATTDEFs."""
    if name in doc.blocks:
        return name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=name)
    blk.add_circle((0.0, 0.0), radius=0.35, dxfattribs={"layer": "A-SECT-LINE"})
    blk.add_line((-0.35, 0.0), (0.35, 0.0), dxfattribs={"layer": "A-SECT-LINE"})
    blk.add_lwpolyline([(-0.35, 0.0), (0.0, 0.55), (0.35, 0.0)], dxfattribs={"layer": "A-SECT-LINE"})
    _add_attdef(blk, tag="SECT_ID", default_text="A", prompt="Section ID", insert=(-0.09, 0.07), height=0.18)
    _add_attdef(blk, tag="SHEET_REF", default_text="A-301", prompt="Target Sheet", insert=(-0.22, -0.22), height=0.13)
    return name


def add_section_cut_marker(
    msp: Any,
    doc: ezdxf.document.Drawing,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    section_id: str = "A",
    sheet_ref: str = "A-301",
    layer: str = "A-SECT-LINE",
) -> tuple[Any, Any, Any]:
    """Place a full section cut line and two directional head blocks."""
    ensure_iso_13567_layers(doc)
    blk_name = build_section_cut_block(doc)
    lt = "DASHDOT" if "DASHDOT" in doc.linetypes else "Continuous"
    cut_line = msp.add_line(start, end, dxfattribs={"layer": layer, "linetype": lt})
    ang = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))

    h1 = msp.add_blockref(blk_name, start, dxfattribs={"rotation": ang, "layer": layer})
    h1.add_auto_attribs({"SECT_ID": section_id, "SHEET_REF": sheet_ref})

    h2 = msp.add_blockref(blk_name, end, dxfattribs={"rotation": ang, "layer": layer})
    h2.add_auto_attribs({"SECT_ID": section_id, "SHEET_REF": sheet_ref})
    return cut_line, h1, h2


def build_detail_callout_block(doc: ezdxf.document.Drawing, *, name: str = "ARCH_DETAIL_CALLOUT") -> str:
    """Create a 1:20 detail callout tag block with ``DETAIL_ID``, ``SHEET_REF``, and ``SCALE_LABEL``."""
    if name in doc.blocks:
        return name
    ensure_iso_13567_layers(doc)
    blk = doc.blocks.new(name=name)
    blk.add_circle((0.0, 0.0), radius=0.40, dxfattribs={"layer": "A-DETL-CALL"})
    blk.add_line((-0.40, 0.0), (0.40, 0.0), dxfattribs={"layer": "A-DETL-CALL"})
    _add_attdef(blk, tag="DETAIL_ID", default_text="D1", prompt="Detail ID", insert=(-0.12, 0.08), height=0.16)
    _add_attdef(blk, tag="SHEET_REF", default_text="A-501", prompt="Detail Sheet", insert=(-0.24, -0.22), height=0.12)
    _add_attdef(blk, tag="SCALE_LABEL", default_text="1:20", prompt="Detail Scale", insert=(0.48, -0.06), height=0.12)
    return name


def add_detail_callout(
    msp: Any,
    doc: ezdxf.document.Drawing,
    *,
    center: tuple[float, float],
    zone_radius_m: float = 0.85,
    tag_offset: tuple[float, float] = (1.3, 1.1),
    detail_id: str = "D1",
    sheet_ref: str = "A-501",
    scale_label: str = "1:20",
    layer: str = "A-DETL-CALL",
) -> tuple[Any, Any, Any]:
    """Draw a dashed detail callout zone, leader, and tag block."""
    ensure_iso_13567_layers(doc)
    blk_name = build_detail_callout_block(doc)
    lt = "DASHED" if "DASHED" in doc.linetypes else "Continuous"
    zone = msp.add_circle(center, radius=zone_radius_m, dxfattribs={"layer": layer, "linetype": lt})
    tag_pos = (center[0] + tag_offset[0], center[1] + tag_offset[1])
    dx, dy = tag_pos[0] - center[0], tag_pos[1] - center[1]
    dist = math.hypot(dx, dy) or 1.0
    p_edge = (center[0] + dx * (zone_radius_m / dist), center[1] + dy * (zone_radius_m / dist))
    leader = msp.add_line(p_edge, tag_pos, dxfattribs={"layer": layer})
    ins = msp.add_blockref(blk_name, tag_pos, dxfattribs={"layer": layer})
    ins.add_auto_attribs(
        {
            "DETAIL_ID": detail_id,
            "SHEET_REF": sheet_ref,
            "SCALE_LABEL": scale_label,
        }
    )
    return zone, leader, ins


# ---------------------------------------------------------------------------
# HATCH with Island Loops
# ---------------------------------------------------------------------------


def add_hatch_with_islands(
    msp: Any,
    outer_loop: Sequence[tuple[float, float]],
    island_loops: Iterable[Sequence[tuple[float, float]]] = (),
    *,
    pattern: str = "ANSI31",
    scale: float = 0.05,
    angle: float = 45.0,
    layer: str = "A-WALL-PATT",
    color: int = 256,
) -> Any:
    """Create a DXF ``HATCH`` entity with an outer boundary and zero or more island loops."""
    if len(outer_loop) < 3:
        raise ValueError("outer_loop requires at least 3 vertices")
    hatch = msp.add_hatch(color=color, dxfattribs={"layer": layer})
    hatch.set_pattern_fill(pattern, scale=float(scale), angle=float(angle))
    hatch.paths.add_polyline_path(
        list(outer_loop),
        is_closed=True,
        flags=ezconst.BOUNDARY_PATH_OUTERMOST,
    )
    for island in island_loops:
        pts = list(island)
        if len(pts) >= 3:
            hatch.paths.add_polyline_path(
                pts,
                is_closed=True,
                flags=ezconst.BOUNDARY_PATH_DEFAULT,
            )
    return hatch


# ---------------------------------------------------------------------------
# Shared Vector Primitives for ReportLab PDF / SVG Sheet Plotters
# ---------------------------------------------------------------------------


def door_swing_primitives(
    position: tuple[float, float],
    width_m: float,
    rotation_deg: float = 0.0,
    handedness: str = "left",
    swing_deg: float = 90.0,
) -> dict[str, Any]:
    """Return 2D world-space segments & arc angles for a parametric door."""
    theta = math.radians(rotation_deg)
    ang = math.radians(swing_deg)
    sign = 1.0 if str(handedness).lower() != "right" else -1.0
    leaf_world_angle = theta + sign * ang
    lx = position[0] + width_m * math.cos(leaf_world_angle)
    ly = position[1] + width_m * math.sin(leaf_world_angle)
    start_deg = rotation_deg if sign > 0 else rotation_deg - swing_deg
    end_deg = rotation_deg + swing_deg if sign > 0 else rotation_deg
    return {
        "hinge": position,
        "leaf_tip": (lx, ly),
        "radius_m": width_m,
        "start_deg": start_deg,
        "end_deg": end_deg,
    }


def north_arrow_primitives(center: tuple[float, float], radius_m: float = 0.45) -> dict[str, Any]:
    """Return vector polygon coordinates for an architectural north arrow."""
    cx, cy = center
    r = radius_m
    return {
        "center": (cx, cy),
        "radius": r,
        "filled_wedge": [(cx, cy + r), (cx - r * 0.38, cy - r * 0.55), (cx, cy - r * 0.22)],
        "outline": [(cx, cy + r), (cx - r * 0.38, cy - r * 0.55), (cx, cy - r * 0.22), (cx + r * 0.38, cy - r * 0.55)],
    }
