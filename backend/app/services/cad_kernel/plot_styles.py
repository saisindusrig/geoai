"""CTB Plot Style Tables, ISO 128-20 lineweights, annotative scales, and offline-safe font resolution."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from app.services.cad_kernel.models import PlotStyleEntry, PlotStyleTableV1

ISO_128_20_LINEWEIGHTS_MM: tuple[float, ...] = (0.09, 0.13, 0.18, 0.25, 0.35, 0.50, 0.70)

_SCALE_RE = re.compile(r"^1:(\d+)$")

_BASE_ACI_RGB: dict[int, tuple[int, int, int]] = {
    1: (220, 38, 38),    # Red
    2: (217, 119, 6),    # Yellow / Amber
    3: (22, 163, 74),    # Green
    4: (2, 132, 199),    # Cyan
    5: (37, 99, 235),    # Blue
    6: (147, 51, 234),   # Magenta
    7: (15, 23, 42),     # Black / Slate-900 (Print Light Mode)
    8: (100, 116, 139),  # Dark Gray
    9: (148, 163, 184),  # Light Gray
}

OSIFONT_PATH = (
    Path(__file__).resolve().parents[1]
    / "exports"
    / "assets"
    / "fonts"
    / "Osifont.ttf"
)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def _aci_base_rgb(aci: int) -> tuple[int, int, int]:
    if aci in _BASE_ACI_RGB:
        return _BASE_ACI_RGB[aci]
    # Deterministic fallback palette for ACI 10..255
    r = (aci * 53) % 200 + 20
    g = (aci * 97) % 200 + 20
    b = (aci * 139) % 200 + 20
    return (r, g, b)


def _build_default_ctb_tables() -> dict[str, PlotStyleTableV1]:
    mono_entries = {
        aci: PlotStyleEntry(aci_color=aci, plot_color_hex="#000000", screening_pct=100)
        for aci in range(1, 10)
    }
    gray_entries: dict[int, PlotStyleEntry] = {}
    screened_entries: dict[int, PlotStyleEntry] = {}
    color_entries: dict[int, PlotStyleEntry] = {}

    for aci in range(1, 10):
        r, g, b = _aci_base_rgb(aci)
        lum = int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))
        gray_entries[aci] = PlotStyleEntry(
            aci_color=aci,
            plot_color_hex=_rgb_to_hex(lum, lum, lum),
            screening_pct=100,
        )
        # 50% screened toward white
        sr = int(round(0.5 * r + 0.5 * 255))
        sg = int(round(0.5 * g + 0.5 * 255))
        sb = int(round(0.5 * b + 0.5 * 255))
        screened_entries[aci] = PlotStyleEntry(
            aci_color=aci,
            plot_color_hex=_rgb_to_hex(sr, sg, sb),
            screening_pct=50,
        )
        color_entries[aci] = PlotStyleEntry(
            aci_color=aci,
            plot_color_hex=_rgb_to_hex(r, g, b),
            screening_pct=100,
        )

    return {
        "monochrome.ctb": PlotStyleTableV1(
            table_id="monochrome.ctb",
            name="Monochrome (Black Ink)",
            description="All ACI colors plot pure black (#000000) with ISO 128-20 lineweights.",
            default_screening_pct=100,
            entries=mono_entries,
        ),
        "grayscale.ctb": PlotStyleTableV1(
            table_id="grayscale.ctb",
            name="Grayscale (Luminance)",
            description="Maps ACI colors to ITU-R BT.709 grayscale intensities.",
            default_screening_pct=100,
            entries=gray_entries,
        ),
        "xref-screened-50.ctb": PlotStyleTableV1(
            table_id="xref-screened-50.ctb",
            name="XREF Screened 50%",
            description="50% screened ink intensity for background XREFs and underlays.",
            default_screening_pct=50,
            entries=screened_entries,
        ),
        "presentation-color.ctb": PlotStyleTableV1(
            table_id="presentation-color.ctb",
            name="Presentation Color",
            description="Full StruvoCivil Print-Light-Mode presentation color palette.",
            default_screening_pct=100,
            entries=color_entries,
        ),
    }


BUILTIN_CTB_TABLES: dict[str, PlotStyleTableV1] = _build_default_ctb_tables()


def get_plot_style_table(table_id: str, custom_tables: dict[str, PlotStyleTableV1] | None = None) -> PlotStyleTableV1:
    """Resolve a CTB plot style table by ID, defaulting to monochrome.ctb if unknown."""
    if custom_tables and table_id in custom_tables:
        return custom_tables[table_id]
    return BUILTIN_CTB_TABLES.get(table_id, BUILTIN_CTB_TABLES["monochrome.ctb"])


def resolve_plot_pen(
    aci_color: int,
    lineweight_mm: float = 0.25,
    table_id: str = "monochrome.ctb",
    custom_tables: dict[str, PlotStyleTableV1] | None = None,
) -> dict[str, Any]:
    """Resolve plotted hex color, snapped ISO 128-20 lineweight, and screening percentage."""
    table = get_plot_style_table(table_id, custom_tables)
    entry = table.entries.get(aci_color)
    if entry is None:
        r, g, b = _aci_base_rgb(aci_color)
        if table.table_id == "monochrome.ctb":
            hex_col = "#000000"
        elif table.table_id == "grayscale.ctb":
            lum = int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))
            hex_col = _rgb_to_hex(lum, lum, lum)
        elif table.default_screening_pct < 100:
            f = table.default_screening_pct / 100.0
            hex_col = _rgb_to_hex(
                int(round(f * r + (1.0 - f) * 255)),
                int(round(f * g + (1.0 - f) * 255)),
                int(round(f * b + (1.0 - f) * 255)),
            )
        else:
            hex_col = _rgb_to_hex(r, g, b)
        lw = snap_iso_lineweight_mm(lineweight_mm)
        scr = table.default_screening_pct
    else:
        hex_col = entry.plot_color_hex
        lw = snap_iso_lineweight_mm(entry.lineweight_mm if entry.lineweight_mm is not None else lineweight_mm)
        scr = entry.screening_pct

    return {
        "table_id": table.table_id,
        "aci_color": aci_color,
        "plot_color_hex": hex_col,
        "lineweight_mm": lw,
        "screening_pct": scr,
    }


def snap_iso_lineweight_mm(value_mm: float) -> float:
    """Snap a requested lineweight to the nearest ISO 128-20 standard pen width."""
    v = float(value_mm)
    return min(ISO_128_20_LINEWEIGHTS_MM, key=lambda w: abs(w - v))


def parse_scale_denominator(scale_label: str) -> int:
    """Parse an architectural scale label ('1:20' .. '1:500') into its denominator integer."""
    m = _SCALE_RE.fullmatch(str(scale_label or "1:100").strip())
    if not m:
        raise ValueError(f"Invalid architectural scale label {scale_label!r}.")
    denom = int(m.group(1))
    if denom < 20 or denom > 500:
        raise ValueError(f"Scale denominator {denom} must be in [20, 500].")
    return denom


def resolve_annotative_height_m(
    scale_label: str,
    *,
    paper_height_mm: float = 2.5,
    base_model_height_m: float | None = None,
    annotative_scales: list[str] | None = None,
) -> float:
    """Resolve model-space text height (m) for an annotative entity at scale_label."""
    denom = parse_scale_denominator(scale_label)
    if annotative_scales:
        # Scale paper height to maintain constant paper_height_mm on sheet
        return round((float(paper_height_mm) / 1000.0) * denom, 6)
    if base_model_height_m is not None:
        return float(base_model_height_m)
    return round((float(paper_height_mm) / 1000.0) * denom, 6)


def entity_visible_at_scale(annotative_scales: list[str], scale_label: str) -> bool:
    """Non-annotative entities are always visible; annotative entities filter by supported scales."""
    if not annotative_scales:
        return True
    norm = scale_label.strip()
    return norm in {s.strip() for s in annotative_scales}


def resolve_cad_font(font_path: Path | None = None) -> dict[str, Any]:
    """Locate bundled ISO 3098 Osifont.ttf or gracefully fall back to ReportLab Base-14 Helvetica."""
    candidate = font_path or OSIFONT_PATH
    if candidate.is_file():
        return {
            "font_name": "Osifont",
            "ttf_path": str(candidate),
            "fallback_used": False,
            "is_base14": False,
        }
    return {
        "font_name": "Helvetica",
        "ttf_path": None,
        "fallback_used": True,
        "is_base14": True,
    }


def register_reportlab_cad_font(font_path: Path | None = None) -> dict[str, Any]:
    """Resolve and optionally register Osifont with ReportLab, falling back to Base-14 Helvetica."""
    info = resolve_cad_font(font_path)
    if not info["is_base14"] and info["ttf_path"]:
        try:
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont

            if "Osifont" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("Osifont", info["ttf_path"]))
            return info
        except Exception:
            return {
                "font_name": "Helvetica",
                "ttf_path": None,
                "fallback_used": True,
                "is_base14": True,
            }
    return info
