"""Deterministic ASCII CNC DSTV (Deutscher Stahlbau-Verband, 7th Ed.) .nc1 Exporter.

Generates deterministic IEEE-754 float64 .nc1 shop fabrication files per LOD 400
piece mark (and deterministic .zip bundles for multi-piece assemblies), gated by
Math-to-BIM Gate 1 equilibrium traceability (UR_max <= 1.0, unlocked).
"""

from __future__ import annotations

import hashlib
import io
import math
import re
import zipfile
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.design.editable_model import expand_occurrence_patterns
from app.services.design.steel_constants import (
    STEEL_RHO_KG_M3,
    bolt_clearance_hole_mm,
)
from app.services.design.steel_sections_catalog import SteelSectionProfile, get_section

DstvFaceLiteral = Literal["v", "o", "u", "h"]
DstvYRefLiteral = Literal["o", "u", "s"]
DstvCodeProfileLiteral = Literal["I", "U", "L", "RO", "M", "B"]

_SAFE_ASCII_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("×", "x"),
    ("Ø", "D"),
    ("ø", "d"),
    ("°", "deg"),
    ("—", "-"),
    ("–", "-"),
    ("·", "*"),
    ("≥", ">="),
    ("≤", "<="),
)


def _to_ascii(value: Any, fallback: str = "") -> str:
    txt = str(value if value is not None else fallback)
    for src, dst in _SAFE_ASCII_REPLACEMENTS:
        txt = txt.replace(src, dst)
    cleaned = txt.encode("ascii", errors="ignore").decode("ascii").strip()
    return cleaned or fallback


def _safe_filename_token(piece_mark: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", _to_ascii(piece_mark, "PART")).strip("_.")
    return cleaned or "PART"


def _f64(val: Any, default: float = 0.0) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(num):
        raise ValueError(f"DSTV numeric value must be finite IEEE-754 float64, got {val!r}")
    return num


class DstvStrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class DstvContourVertex(DstvStrictModel):
    face: DstvFaceLiteral = "v"
    x_mm: float
    y_ref: DstvYRefLiteral = "u"
    y_mm: float
    radius_mm: float = 0.0

    @field_validator("x_mm", "y_mm", "radius_mm")
    @classmethod
    def _check_finite(cls, v: float) -> float:
        val = float(v)
        if not math.isfinite(val):
            raise ValueError("Contour coordinates and radii must be finite float64.")
        return val


class DstvHoleSpec(DstvStrictModel):
    face: DstvFaceLiteral = "v"
    x_mm: float
    y_ref: DstvYRefLiteral = "o"
    y_mm: float
    diameter_mm: float = Field(gt=0.0)
    depth_mm: float = Field(default=0.0, ge=0.0)

    @field_validator("x_mm", "y_mm", "diameter_mm", "depth_mm")
    @classmethod
    def _check_finite(cls, v: float) -> float:
        val = float(v)
        if not math.isfinite(val):
            raise ValueError("Hole coordinates and dimensions must be finite float64.")
        return val


class DstvScribeSpec(DstvStrictModel):
    face: DstvFaceLiteral = "v"
    x_mm: float = Field(ge=0.0)
    y_ref: DstvYRefLiteral = "u"
    y_mm: float
    angle_deg: float = 0.0
    text_height_mm: int = Field(default=12, ge=4, le=80)
    text: str = Field(min_length=1)

    @field_validator("x_mm", "y_mm", "angle_deg")
    @classmethod
    def _check_finite(cls, v: float) -> float:
        val = float(v)
        if not math.isfinite(val):
            raise ValueError("Scribe parameters must be finite float64.")
        return val


class DstvPartSpec(DstvStrictModel):
    order_id: str = Field(min_length=1)
    drawing_id: str = Field(min_length=1)
    phase: str = Field(min_length=1)
    piece_mark: str = Field(min_length=1)
    steel_grade: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)
    profile_name: str = Field(min_length=1)
    code_profile: DstvCodeProfileLiteral
    length_mm: float = Field(gt=0.0)
    height_mm: float = Field(gt=0.0)
    flange_width_mm: float = Field(gt=0.0)
    flange_thickness_mm: float = Field(ge=0.0)
    web_thickness_mm: float = Field(gt=0.0)
    root_radius_mm: float = Field(default=0.0, ge=0.0)
    weight_kg_per_m: float = Field(gt=0.0)
    surface_m2_per_m: float = Field(gt=0.0)
    web_start_cut_deg: float = 0.0
    web_end_cut_deg: float = 0.0
    flange_start_cut_deg: float = 0.0
    flange_end_cut_deg: float = 0.0
    text_lines: tuple[str, str, str, str] = ("", "", "", "")
    outer_contour: list[DstvContourVertex] = Field(min_length=4)
    inner_contours: list[list[DstvContourVertex]] = Field(default_factory=list)
    holes: list[DstvHoleSpec] = Field(default_factory=list)
    scribes: list[DstvScribeSpec] = Field(default_factory=list)

    @field_validator(
        "length_mm",
        "height_mm",
        "flange_width_mm",
        "flange_thickness_mm",
        "web_thickness_mm",
        "root_radius_mm",
        "weight_kg_per_m",
        "surface_m2_per_m",
        "web_start_cut_deg",
        "web_end_cut_deg",
        "flange_start_cut_deg",
        "flange_end_cut_deg",
    )
    @classmethod
    def _check_finite(cls, v: float) -> float:
        val = float(v)
        if not math.isfinite(val):
            raise ValueError("DSTV header scalar fields must be finite float64.")
        return val


class DstvGate1Status(DstvStrictModel):
    unlocked: bool
    reasons: list[str] = Field(default_factory=list)
    locked_piece_marks: list[str] = Field(default_factory=list)
    max_ur: float | None = None


class DstvExportLockedError(ValueError):
    """Raised when Math-to-BIM Gate 1 locks CNC DSTV export (UR_max > 1.0 or locked)."""

    def __init__(
        self,
        message: str,
        *,
        reasons: list[str] | None = None,
        locked_piece_marks: list[str] | None = None,
        max_ur: float | None = None,
    ) -> None:
        super().__init__(message)
        self.reasons = list(reasons or [])
        self.locked_piece_marks = list(locked_piece_marks or [])
        self.max_ur = max_ur


class DstvPieceMarkNotFoundError(KeyError):
    """Raised when a requested piece_mark does not exist in the model document."""


def _signed_area_2d(pts: list[tuple[float, float]]) -> float:
    """Compute exact IEEE-754 float64 shoelace signed area (>0 CCW, <0 CW)."""
    if len(pts) < 3:
        return 0.0
    area2 = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        area2 += x0 * y1 - x1 * y0
    if abs(pts[0][0] - pts[-1][0]) > 1e-9 or abs(pts[0][1] - pts[-1][1]) > 1e-9:
        x0, y0 = pts[-1]
        x1, y1 = pts[0]
        area2 += x0 * y1 - x1 * y0
    return 0.5 * area2


def _ensure_ccw_contour(verts: list[DstvContourVertex]) -> list[DstvContourVertex]:
    """Ensure AK outer contour is closed and strictly wound Counter-Clockwise (CCW)."""
    pts = [(v.x_mm, v.y_mm) for v in verts]
    if abs(pts[0][0] - pts[-1][0]) > 1e-6 or abs(pts[0][1] - pts[-1][1]) > 1e-6:
        verts = [*verts, verts[0].model_copy(update={"radius_mm": 0.0})]
        pts = [(v.x_mm, v.y_mm) for v in verts]
    area = _signed_area_2d(pts)
    if area < 0.0:
        # Reverse interior vertices while preserving closing vertex and arc start placement
        rev = list(reversed(verts[:-1]))
        rev.append(rev[0].model_copy(update={"radius_mm": 0.0}))
        return rev
    return verts


def _ensure_cw_contour(verts: list[DstvContourVertex]) -> list[DstvContourVertex]:
    """Ensure IK inner cutout contour is closed and strictly wound Clockwise (CW)."""
    pts = [(v.x_mm, v.y_mm) for v in verts]
    if abs(pts[0][0] - pts[-1][0]) > 1e-6 or abs(pts[0][1] - pts[-1][1]) > 1e-6:
        verts = [*verts, verts[0].model_copy(update={"radius_mm": 0.0})]
        pts = [(v.x_mm, v.y_mm) for v in verts]
    area = _signed_area_2d(pts)
    if area > 0.0:
        rev = list(reversed(verts[:-1]))
        rev.append(rev[0].model_copy(update={"radius_mm": 0.0}))
        return rev
    return verts


def _comp_meta(comp: dict[str, Any]) -> dict[str, Any]:
    m = comp.get("metadata")
    if isinstance(m, dict):
        return m
    g = comp.get("geometry")
    if isinstance(g, dict) and isinstance(g.get("metadata"), dict):
        return g["metadata"]
    return {}


def _is_steel_fab_component(comp: dict[str, Any]) -> bool:
    if not comp.get("visible", True):
        return False
    meta = _comp_meta(comp)
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    mat_fam = str(comp.get("material_family") or "").lower()
    name = str(comp.get("name") or comp.get("id") or "").lower()

    # Fasteners, grout pads, cladding sheets, glazing, rebar, concrete foundations are NOT DSTV beam/plate parts
    if any(
        tok in cat
        for tok in (
            "bolt",
            "fastener",
            "shear_stud",
            "stud",
            "grout",
            "rebar",
            "footing",
            "pedestal",
            "pile",
            "blinding",
            "slab",
            "deck",
            "cladding",
            "glazing",
            "roof",
            "gutter",
            "downpipe",
            "stair",
            "railing",
        )
    ):
        return False
    if any(tok in name for tok in ("anchor_bolt", "hsfg", "shear_stud", "grout_pad", "weld")):
        return False
    if meta.get("steel_profile") in ("I_SECTION", "C_CHANNEL", "L_ANGLE", "CHS", "RHS", "SHS", "Z_PURLIN", "PLATE"):
        return True
    if any(
        meta.get(k)
        for k in (
            "column_baseplate",
            "welded_eave_haunch",
            "plate_girder_stiffener",
            "field_splice_plate",
            "cross_frame_gusset",
            "crane_runway",
            "crane_corbel",
            "steel_plate_kg",
            "piece_mark",
        )
    ):
        return True
    if cat in ("steel", "beams", "columns", "girders", "trusses", "bracing", "base_plates", "gusset_plates", "stiffeners"):
        return mat_fam in ("", "steel")
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else None
    if u:
        u_mat = (u.get("material") or {}).get("family", "")
        u_prof = str((u.get("geometry") or {}).get("profile") or "")
        if str(u_mat).lower() == "steel" and u_prof not in (
            "hex_bolt",
            "tc_bolt",
            "anchor_bolt",
            "socket_screw",
            "threaded_rod",
            "screw",
            "anchor",
            "shear_stud",
            "washer",
        ):
            return True
    return False


def evaluate_dstv_gate1_status(
    document: dict[str, Any],
    *,
    piece_mark: str | None = None,
) -> DstvGate1Status:
    """Inspect document Gate 1 / UR_max / gate1_locked / piece-mark utilization ratios."""
    reasons: list[str] = []
    locked_marks: set[str] = set()
    max_ur: float | None = None

    def _track_ur(val: Any) -> float | None:
        nonlocal max_ur
        if val is None or isinstance(val, bool):
            return None
        try:
            u = float(val)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(u):
            reasons.append("Non-finite utilization ratio encountered in Gate 1 check.")
            return None
        max_ur = u if max_ur is None else max(max_ur, u)
        return u

    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    if doc_meta.get("gate1_locked") is True or doc_meta.get("cnc_locked") is True or doc_meta.get("dstv_locked") is True:
        reasons.append("Document metadata flags CNC DSTV export locked by Gate 1.")

    for key in ("UR_max", "ur_max", "utilization_ratio"):
        u = _track_ur(doc_meta.get(key))
        if u is not None and u > 1.0 + 1e-9:
            reasons.append(f"Document {key}={u:.3f} exceeds 1.000 (Gate 1 lock).")

    for g_key in ("gate1", "math_to_bim_gate1"):
        g_obj = doc_meta.get(g_key)
        if isinstance(g_obj, dict):
            if g_obj.get("locked") is True or g_obj.get("passed") is False:
                reasons.append(f"Document metadata.{g_key} failed/locked Gate 1.")
            u = _track_ur(g_obj.get("UR_max") if g_obj.get("UR_max") is not None else g_obj.get("ur_max"))
            if u is not None and u > 1.0 + 1e-9:
                reasons.append(f"Document metadata.{g_key}.UR_max={u:.3f} > 1.000.")

    gates_obj = doc_meta.get("math_to_bim_gates")
    if isinstance(gates_obj, dict):
        if gates_obj.get("cnc_locked") is True or gates_obj.get("gate1_passed") is False:
            reasons.append("Math-to-BIM Gate 1 blocked CNC DSTV export.")
        g1 = gates_obj.get("gate1")
        if isinstance(g1, dict) and (g1.get("passed") is False or g1.get("locked") is True):
            reasons.append("Math-to-BIM gate1 status is failed/locked.")

    comps = (
        expand_occurrence_patterns(document)
        if isinstance(document, dict) and document.get("occurrence_patterns")
        else list(document.get("components") or document.get("objects") or [])
    )
    steel_comps = [c for c in comps if isinstance(c, dict) and _is_steel_fab_component(c)]
    steel_traceable_count = 0

    for comp in steel_comps:
        meta = _comp_meta(comp)
        pm = _to_ascii(
            meta.get("piece_mark")
            or meta.get("PieceMark")
            or ((comp.get("universal") or {}).get("construction") or {}).get("piece_mark")
            or comp.get("name")
            or comp.get("id")
            or "UNKNOWN"
        )
        comp_matches_filter = piece_mark is None or pm.upper() == _to_ascii(piece_mark).upper()

        if meta.get("gate1_locked") is True or meta.get("cnc_locked") is True or meta.get("dstv_locked") is True:
            locked_marks.add(pm)
            if comp_matches_filter:
                reasons.append(f"Piece mark '{pm}' is locked by Gate 1.")

        mtb = meta.get("math_to_bim")
        if isinstance(mtb, dict):
            steel_traceable_count += 1
            if mtb.get("gate1_locked") is True or mtb.get("cnc_locked") is True:
                locked_marks.add(pm)
                reasons.append(f"Piece mark '{pm}' math_to_bim Gate 1 is locked.")
            u = _track_ur(
                mtb.get("UR_max")
                if mtb.get("UR_max") is not None
                else (mtb.get("ur_max") if mtb.get("ur_max") is not None else mtb.get("utilization_ratio"))
            )
            if u is not None and u > 1.0 + 1e-9:
                locked_marks.add(pm)
                reasons.append(f"Piece mark '{pm}' has UR_max={u:.3f} > 1.000 (Gate 1 lock).")

        for k in ("UR_max", "ur_max", "utilization_ratio", "utilization"):
            if meta.get(k) is not None:
                steel_traceable_count += 1
                u = _track_ur(meta.get(k))
                if u is not None and u > 1.0 + 1e-9:
                    locked_marks.add(pm)
                    reasons.append(f"Piece mark '{pm}' has {k}={u:.3f} > 1.000 (Gate 1 lock).")

        u_bim = ((comp.get("universal") or {}).get("bim") or {}).get("properties") or {}
        if u_bim.get("CodeUtilizationRatio") is not None:
            steel_traceable_count += 1
            u = _track_ur(u_bim.get("CodeUtilizationRatio"))
            if u is not None and u > 1.0 + 1e-9:
                locked_marks.add(pm)
                reasons.append(f"Piece mark '{pm}' CodeUtilizationRatio={u:.3f} > 1.000.")

    if doc_meta.get("steel_governance") is True and steel_comps and steel_traceable_count == 0:
        reasons.append("Steel governance mode is active, but steel members lack Gate 1 math_to_bim traceability.")

    return DstvGate1Status(
        unlocked=len(reasons) == 0,
        reasons=reasons,
        locked_piece_marks=sorted(locked_marks),
        max_ur=max_ur,
    )


def check_dstv_gate1_lock(
    document: dict[str, Any],
    *,
    piece_mark: str | None = None,
) -> DstvGate1Status:
    """Enforce Gate 1 lock; raise DstvExportLockedError if UR_max > 1.0 or locked."""
    status = evaluate_dstv_gate1_status(document, piece_mark=piece_mark)
    if not status.unlocked:
        raise DstvExportLockedError(
            "CNC DSTV (.nc1) export blocked by Math-to-BIM Gate 1: " + "; ".join(status.reasons),
            reasons=status.reasons,
            locked_piece_marks=status.locked_piece_marks,
            max_ur=status.max_ur,
        )
    return status


def _lookup_catalog_profile(section_label: str) -> SteelSectionProfile | None:
    if not section_label:
        return None
    try:
        return get_section(section_label)
    except KeyError:
        pass
    compact = re.sub(r"\s+", "", section_label.upper())
    m = re.match(r"^(ISMB|ISHB|ISWB|ISMC)(\d+)", compact)
    if m:
        try:
            return get_section(f"{m.group(1)} {m.group(2)}")
        except KeyError:
            pass
    return None


def _resolve_code_profile(
    comp: dict[str, Any],
    meta: dict[str, Any],
    section_label: str,
    cat_prof: SteelSectionProfile | None,
) -> DstvCodeProfileLiteral:
    explicit = str(meta.get("dstv_code_profile") or "").strip().upper()
    if explicit in ("I", "U", "L", "RO", "M", "B"):
        return explicit  # type: ignore[return-value]
    if cat_prof is not None:
        if cat_prof.family in ("ISMB", "ISHB", "ISWB", "WELDED_I"):
            return "I"
        if cat_prof.family in ("ISMC", "C_GIRT", "Z_PURLIN"):
            return "U"
        if cat_prof.family == "ISA":
            return "L"
        if cat_prof.family == "CHS":
            return "RO"
        if cat_prof.family in ("RHS", "SHS"):
            return "M"

    sp = str(meta.get("steel_profile") or "").upper()
    u_prof = str(((comp.get("universal") or {}).get("geometry") or {}).get("profile") or "").lower()
    lbl_u = section_label.upper()
    if sp == "I_SECTION" or u_prof in ("i_section", "h_section", "plate_girder", "tapered_peb") or any(
        k in lbl_u for k in ("ISMB", "ISHB", "ISWB", "WPG", "PEB")
    ):
        return "I"
    if sp == "C_CHANNEL" or u_prof in ("c_channel", "z_purlin") or "ISMC" in lbl_u:
        return "U"
    if sp == "L_ANGLE" or u_prof == "l_angle" or "ISA" in lbl_u:
        return "L"
    if sp == "CHS" or u_prof == "chs_tube" or "CHS" in lbl_u:
        return "RO"
    if sp in ("RHS", "SHS") or u_prof in ("rhs_tube", "shs_tube") or "RHS" in lbl_u or "SHS" in lbl_u:
        return "M"
    return "B"


def _default_piece_prefix(comp: dict[str, Any], meta: dict[str, Any], code_profile: DstvCodeProfileLiteral) -> str:
    cat = str(comp.get("category") or comp.get("layer") or "").lower()
    name = str(comp.get("name") or comp.get("id") or "").lower()
    if meta.get("column_baseplate") or "baseplate" in name or "base_plate" in cat:
        return "BP"
    if "end_plate" in name or "endplate" in name or meta.get("plate_role") == "END_PLATE":
        return "EP"
    if meta.get("crane_runway") or "crane" in name:
        return "CG"
    if "purlin" in name:
        return "P"
    if "girt" in name:
        return "GT"
    if "rafter" in name:
        return "R"
    if "truss" in name or "chord" in name:
        return "TR"
    if "brac" in name or "bracing" in cat:
        return "BR"
    if "secondary" in name or "joist" in name:
        return "SB"
    if "col" in name or cat == "columns" or meta.get("member_axis") == "Z":
        return "C"
    if code_profile == "B":
        return "PL"
    return "B"


def _extract_dimensions_mm(
    comp: dict[str, Any],
    meta: dict[str, Any],
    code_profile: DstvCodeProfileLiteral,
    cat_prof: SteelSectionProfile | None,
) -> tuple[float, float, float, float, float, float, float, float]:
    """Return (length_mm, height_mm, flange_width_mm, tf_mm, tw_mm, r1_mm, kg_per_m, surface_m2_per_m)."""
    geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
    u_geom = (comp.get("universal") or {}).get("geometry") or {}
    size_m = geom.get("size") if isinstance(geom.get("size"), (list, tuple)) and len(geom["size"]) >= 3 else None

    if geom.get("kind") in ("cylinder", "sweep") and geom.get("start") and geom.get("end"):
        s = geom["start"]
        e = geom["end"]
        length_m = math.sqrt(sum((_f64(e[i]) - _f64(s[i])) ** 2 for i in range(3)))
        length_mm = max(50.0, length_m * 1000.0)
        dia_mm = max(12.0, _f64(geom.get("radius_m"), 0.05) * 2000.0)
    else:
        raw_len_m = meta.get("length_m") or geom.get("height_m") or (u_geom.get("length_mm") / 1000.0 if u_geom.get("length_mm") else None)
        if raw_len_m is not None:
            length_mm = max(20.0, _f64(raw_len_m) * 1000.0)
        elif size_m is not None:
            length_mm = max(20.0, max(_f64(size_m[0]), _f64(size_m[1]), _f64(size_m[2])) * 1000.0)
        else:
            length_mm = 1000.0

    if code_profile == "B":
        # Plate: sort 3 dims -> thickness (smallest), height/width (middle), length (largest)
        if size_m is not None:
            dims_mm = sorted(max(2.0, _f64(d) * 1000.0) for d in size_m)
            tw_mm = _f64(meta.get("thickness_mm") or u_geom.get("thickness_mm"), dims_mm[0])
            height_mm = _f64(meta.get("width_mm") or u_geom.get("width_mm"), dims_mm[1])
            length_mm = _f64(meta.get("length_mm") or u_geom.get("length_mm"), dims_mm[2])
        else:
            tw_mm = max(2.0, _f64(meta.get("thickness_mm") or u_geom.get("thickness_mm"), 20.0))
            height_mm = max(20.0, _f64(meta.get("width_mm") or u_geom.get("width_mm"), 200.0))
        bf_mm = tw_mm
        tf_mm = 0.0
        r1_mm = 0.0
        area_m2 = (height_mm / 1000.0) * (tw_mm / 1000.0)
        weight_kg_m = area_m2 * STEEL_RHO_KG_M3
        surface_m2_m = 2.0 * (height_mm + tw_mm) / 1000.0
        return length_mm, height_mm, bf_mm, tf_mm, tw_mm, r1_mm, weight_kg_m, surface_m2_m

    if cat_prof is not None:
        height_mm = cat_prof.depth_mm
        bf_mm = cat_prof.width_mm
        tf_mm = cat_prof.tf_mm
        tw_mm = cat_prof.tw_mm
        r1_mm = cat_prof.root_radius_mm
        weight_kg_m = cat_prof.mass_kg_m
    else:
        height_mm = max(40.0, _f64(meta.get("depth_m"), 0.0) * 1000.0 or _f64(u_geom.get("height_mm"), 300.0))
        bf_mm = max(30.0, _f64(meta.get("flange_w_m"), 0.0) * 1000.0 or _f64(u_geom.get("flange_width_mm") or u_geom.get("width_mm"), 140.0))
        tw_mm = max(2.0, _f64(meta.get("web_thk_m"), 0.0) * 1000.0 or _f64(u_geom.get("web_thickness_mm"), 7.7))
        tf_mm = max(2.0, _f64(meta.get("flange_thk_m"), 0.0) * 1000.0 or _f64(u_geom.get("flange_thickness_mm"), 13.1))
        r1_mm = max(0.0, _f64(meta.get("root_radius_mm") or u_geom.get("root_radius_mm"), 14.0 if code_profile == "I" else 0.0))
        if meta.get("steel_area_m2"):
            area_m2 = _f64(meta["steel_area_m2"])
        elif code_profile == "RO":
            od_mm = height_mm
            id_mm = max(2.0, od_mm - 2.0 * tw_mm)
            area_m2 = math.pi * ((od_mm / 2000.0) ** 2 - (id_mm / 2000.0) ** 2)
        elif code_profile == "M":
            area_m2 = ((height_mm * bf_mm) - max(0.0, height_mm - 2.0 * tw_mm) * max(0.0, bf_mm - 2.0 * tw_mm)) * 1e-6
        else:
            area_m2 = (2.0 * bf_mm * tf_mm + max(0.0, height_mm - 2.0 * tf_mm) * tw_mm) * 1e-6
        weight_kg_m = max(0.5, area_m2 * STEEL_RHO_KG_M3)

    if code_profile == "RO":
        surface_m2_m = math.pi * height_mm / 1000.0
    elif code_profile == "M":
        surface_m2_m = 2.0 * (height_mm + bf_mm) / 1000.0
    else:
        surface_m2_m = (2.0 * height_mm + 4.0 * bf_mm - 2.0 * tw_mm) / 1000.0
    return length_mm, height_mm, bf_mm, tf_mm, tw_mm, r1_mm, weight_kg_m, max(0.05, surface_m2_m)


def _build_outer_contour(
    length_mm: float,
    height_mm: float,
    meta: dict[str, Any],
) -> list[DstvContourVertex]:
    """Build strictly CCW AK outer contour supporting flange copes (with -R fillet) and plate snipes."""
    copes = meta.get("copes") if isinstance(meta.get("copes"), list) else []
    snipe_mm = _f64(meta.get("corner_snipe_mm") or meta.get("snipe_mm"), 0.0)

    if snipe_mm > 1.0 and snipe_mm < min(length_mm, height_mm) * 0.4:
        s = snipe_mm
        verts = [
            DstvContourVertex(face="v", x_mm=s, y_ref="u", y_mm=0.0, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=length_mm - s, y_ref="u", y_mm=0.0, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=length_mm, y_ref="u", y_mm=s, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=length_mm, y_ref="o", y_mm=height_mm - s, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=length_mm - s, y_ref="o", y_mm=height_mm, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=s, y_ref="o", y_mm=height_mm, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=0.0, y_ref="o", y_mm=height_mm - s, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=0.0, y_ref="u", y_mm=s, radius_mm=0.0),
            DstvContourVertex(face="v", x_mm=s, y_ref="u", y_mm=0.0, radius_mm=0.0),
        ]
        return _ensure_ccw_contour(verts)

    # Check corner copes (top-left, top-right, bottom-left, bottom-right)
    cope_map: dict[tuple[str, str], tuple[float, float, float]] = {}
    for cp in copes:
        if not isinstance(cp, dict):
            continue
        end = str(cp.get("end") or "right").lower()
        flange = str(cp.get("flange") or "top").lower()
        cl = max(10.0, min(length_mm * 0.4, _f64(cp.get("length_mm"), 60.0)))
        cd = max(10.0, min(height_mm * 0.4, _f64(cp.get("depth_mm"), 35.0)))
        cr = max(5.0, _f64(cp.get("radius_mm"), 15.0))
        cope_map[(end, flange)] = (cl, cd, cr)

    verts: list[DstvContourVertex] = []
    # Bottom-left -> Bottom-right
    if ("left", "bottom") in cope_map:
        cl, cd, cr = cope_map[("left", "bottom")]
        verts.append(DstvContourVertex(face="v", x_mm=0.0, y_ref="u", y_mm=cd, radius_mm=0.0))
        verts.append(DstvContourVertex(face="v", x_mm=cl, y_ref="u", y_mm=cd, radius_mm=-cr))
        verts.append(DstvContourVertex(face="v", x_mm=cl, y_ref="u", y_mm=0.0, radius_mm=0.0))
    else:
        verts.append(DstvContourVertex(face="v", x_mm=0.0, y_ref="u", y_mm=0.0, radius_mm=0.0))

    if ("right", "bottom") in cope_map:
        cl, cd, cr = cope_map[("right", "bottom")]
        verts.append(DstvContourVertex(face="v", x_mm=length_mm - cl, y_ref="u", y_mm=0.0, radius_mm=0.0))
        verts.append(DstvContourVertex(face="v", x_mm=length_mm - cl, y_ref="u", y_mm=cd, radius_mm=-cr))
        verts.append(DstvContourVertex(face="v", x_mm=length_mm, y_ref="u", y_mm=cd, radius_mm=0.0))
    else:
        verts.append(DstvContourVertex(face="v", x_mm=length_mm, y_ref="u", y_mm=0.0, radius_mm=0.0))

    # Top-right -> Top-left
    if ("right", "top") in cope_map:
        cl, cd, cr = cope_map[("right", "top")]
        verts.append(DstvContourVertex(face="v", x_mm=length_mm, y_ref="o", y_mm=height_mm - cd, radius_mm=0.0))
        verts.append(DstvContourVertex(face="v", x_mm=length_mm - cl, y_ref="o", y_mm=height_mm - cd, radius_mm=-cr))
        verts.append(DstvContourVertex(face="v", x_mm=length_mm - cl, y_ref="o", y_mm=height_mm, radius_mm=0.0))
    else:
        verts.append(DstvContourVertex(face="v", x_mm=length_mm, y_ref="o", y_mm=height_mm, radius_mm=0.0))

    if ("left", "top") in cope_map:
        cl, cd, cr = cope_map[("left", "top")]
        verts.append(DstvContourVertex(face="v", x_mm=cl, y_ref="o", y_mm=height_mm, radius_mm=0.0))
        verts.append(DstvContourVertex(face="v", x_mm=cl, y_ref="o", y_mm=height_mm - cd, radius_mm=-cr))
        verts.append(DstvContourVertex(face="v", x_mm=0.0, y_ref="o", y_mm=height_mm - cd, radius_mm=0.0))
    else:
        verts.append(DstvContourVertex(face="v", x_mm=0.0, y_ref="o", y_mm=height_mm, radius_mm=0.0))

    verts.append(verts[0].model_copy(update={"radius_mm": 0.0}))
    return _ensure_ccw_contour(verts)


def _build_inner_contours(
    length_mm: float,
    height_mm: float,
    meta: dict[str, Any],
) -> list[list[DstvContourVertex]]:
    """Build strictly CW IK inner cutouts (grout vent holes, web openings, rat holes)."""
    cutouts: list[list[DstvContourVertex]] = []

    def _circle_cw(cx: float, cy: float, radius_mm: float) -> list[DstvContourVertex]:
        r = max(5.0, radius_mm)
        # CW 4-quadrant polygon with outgoing clockwise radius (-r)
        verts = [
            DstvContourVertex(face="v", x_mm=cx - r, y_ref="u", y_mm=cy, radius_mm=-r),
            DstvContourVertex(face="v", x_mm=cx, y_ref="u", y_mm=cy + r, radius_mm=-r),
            DstvContourVertex(face="v", x_mm=cx + r, y_ref="u", y_mm=cy, radius_mm=-r),
            DstvContourVertex(face="v", x_mm=cx, y_ref="u", y_mm=cy - r, radius_mm=-r),
            DstvContourVertex(face="v", x_mm=cx - r, y_ref="u", y_mm=cy, radius_mm=0.0),
        ]
        return _ensure_cw_contour(verts)

    vent_dia = _f64(meta.get("grout_vent_hole_mm"), 0.0)
    if vent_dia >= 10.0:
        cutouts.append(_circle_cw(length_mm * 0.5, height_mm * 0.5, vent_dia * 0.5))

    for cut in meta.get("inner_cutouts") or []:
        if not isinstance(cut, dict):
            continue
        if cut.get("diameter_mm"):
            cx = _f64(cut.get("cx_mm"), length_mm * 0.5)
            cy = _f64(cut.get("cy_mm"), height_mm * 0.5)
            cutouts.append(_circle_cw(cx, cy, _f64(cut["diameter_mm"]) * 0.5))
        elif cut.get("width_mm") and cut.get("height_mm"):
            cx = _f64(cut.get("cx_mm"), length_mm * 0.5)
            cy = _f64(cut.get("cy_mm"), height_mm * 0.5)
            hw = max(5.0, _f64(cut["width_mm"]) * 0.5)
            hh = max(5.0, _f64(cut["height_mm"]) * 0.5)
            cr = max(0.0, _f64(cut.get("radius_mm"), 0.0))
            verts = [
                DstvContourVertex(face="v", x_mm=cx - hw, y_ref="u", y_mm=cy - hh, radius_mm=cr),
                DstvContourVertex(face="v", x_mm=cx - hw, y_ref="u", y_mm=cy + hh, radius_mm=cr),
                DstvContourVertex(face="v", x_mm=cx + hw, y_ref="u", y_mm=cy + hh, radius_mm=cr),
                DstvContourVertex(face="v", x_mm=cx + hw, y_ref="u", y_mm=cy - hh, radius_mm=cr),
                DstvContourVertex(face="v", x_mm=cx - hw, y_ref="u", y_mm=cy - hh, radius_mm=0.0),
            ]
            cutouts.append(_ensure_cw_contour(verts))
    return cutouts


def _extract_holes(
    length_mm: float,
    height_mm: float,
    flange_width_mm: float,
    code_profile: DstvCodeProfileLiteral,
    meta: dict[str, Any],
    u_geom: dict[str, Any] | None = None,
) -> list[DstvHoleSpec]:
    holes: list[DstvHoleSpec] = []
    ug = u_geom if isinstance(u_geom, dict) else {}
    raw_holes = meta.get("bolt_holes") or meta.get("holes") or meta.get("dstv_holes")
    if isinstance(raw_holes, list):
        for h in raw_holes:
            if not isinstance(h, dict):
                continue
            face = str(h.get("face") or "v").lower()
            if face not in ("v", "o", "u", "h"):
                face = "v"
            y_ref = str(h.get("y_ref") or ("s" if face in ("o", "u") else "o")).lower()
            if y_ref not in ("o", "u", "s"):
                y_ref = "o"
            dia = _f64(h.get("diameter_mm") or h.get("d0_mm"), 22.0)
            holes.append(
                DstvHoleSpec(
                    face=face,  # type: ignore[arg-type]
                    x_mm=max(0.0, min(length_mm, _f64(h.get("x_mm"), 45.0))),
                    y_ref=y_ref,  # type: ignore[arg-type]
                    y_mm=_f64(h.get("y_mm"), height_mm * 0.5),
                    diameter_mm=max(4.0, dia),
                    depth_mm=max(0.0, _f64(h.get("depth_mm"), 0.0)),
                )
            )
    elif code_profile == "B" and (
        ug.get("hole_rows")
        or meta.get("hole_rows")
        or meta.get("bolt_count")
        or meta.get("column_baseplate")
        or meta.get("connection_clearance")
    ):
        cc = meta.get("connection_clearance") if isinstance(meta.get("connection_clearance"), dict) else {}
        bolt_dia = _f64(cc.get("bolt_diameter_mm") or meta.get("bolt_dia_mm"), 24.0)
        d0 = _f64(
            ug.get("hole_dia_mm") or meta.get("hole_dia_mm") or cc.get("hole_diameter_mm"),
            bolt_clearance_hole_mm(bolt_dia),
        )
        rows_n = int(ug.get("hole_rows") or meta.get("hole_rows") or 0)
        cols_n = int(ug.get("hole_cols") or meta.get("hole_cols") or 0)
        if rows_n >= 1 and cols_n >= 1:
            px = _f64(ug.get("pitch_x_mm") or meta.get("pitch_x_mm") or cc.get("pitch_mm"), 65.0)
            py = _f64(ug.get("pitch_y_mm") or meta.get("pitch_y_mm") or cc.get("pitch_mm"), 65.0)
            # Determine grid orientation consistent with plate length_mm (larger) vs height_mm
            if rows_n > cols_n and length_mm >= height_mm:
                nx, ny = rows_n, cols_n
                dx_p, dy_p = py, px
            else:
                nx, ny = cols_n, rows_n
                dx_p, dy_p = px, py
            span_x = (nx - 1) * dx_p
            span_y = (ny - 1) * dy_p
            if span_x >= length_mm - 20.0:
                dx_p = max(20.0, (length_mm - 60.0) / max(1, nx - 1))
                span_x = (nx - 1) * dx_p
            if span_y >= height_mm - 20.0:
                dy_p = max(20.0, (height_mm - 60.0) / max(1, ny - 1))
                span_y = (ny - 1) * dy_p
            x0 = 0.5 * (length_mm - span_x)
            y0 = 0.5 * (height_mm - span_y)
            xs = [round(x0 + i * dx_p, 3) for i in range(nx)]
            ys = [round(y0 + j * dy_p, 3) for j in range(ny)]
        else:
            edge_mm = max(25.0, min(length_mm * 0.25, _f64(cc.get("edge_distance_mm"), 50.0)))
            edge_y = max(25.0, min(height_mm * 0.25, _f64(cc.get("edge_distance_mm"), 50.0)))
            n_bolts = int(meta.get("bolt_count") or 4)
            if n_bolts >= 8:
                xs = [
                    round(edge_mm + i * (length_mm - 2.0 * edge_mm) / 3.0, 3)
                    for i in range(4)
                ]
                ys = [edge_y, height_mm - edge_y]
            elif n_bolts >= 6:
                xs = [edge_mm, length_mm * 0.5, length_mm - edge_mm]
                ys = [edge_y, height_mm - edge_y]
            else:
                xs = [edge_mm, length_mm - edge_mm]
                ys = [edge_y, height_mm - edge_y]
        for bx in xs:
            for by in ys:
                holes.append(DstvHoleSpec(face="v", x_mm=bx, y_ref="u", y_mm=by, diameter_mm=d0, depth_mm=0.0))
    elif code_profile == "I" and isinstance(meta.get("connection_clearance"), dict):
        cc = meta["connection_clearance"]
        bolt_dia = _f64(cc.get("bolt_diameter_mm"), 20.0)
        d0 = _f64(cc.get("hole_diameter_mm"), bolt_clearance_hole_mm(bolt_dia))
        edge_mm = max(35.0, _f64(cc.get("edge_distance_mm"), 45.0))
        pitch_mm = max(50.0, _f64(cc.get("pitch_mm"), 60.0))
        if length_mm > 2.0 * edge_mm + 20.0 and height_mm > 140.0:
            y_mid = height_mm * 0.5
            for y_pos in (y_mid - pitch_mm, y_mid, y_mid + pitch_mm):
                if 25.0 <= y_pos <= height_mm - 25.0:
                    holes.append(DstvHoleSpec(face="v", x_mm=edge_mm, y_ref="o", y_mm=y_pos, diameter_mm=d0, depth_mm=0.0))
            if flange_width_mm >= 100.0:
                gauge_off = max(25.0, flange_width_mm * 0.25)
                holes.append(DstvHoleSpec(face="o", x_mm=min(length_mm * 0.25, 1450.0), y_ref="s", y_mm=gauge_off, diameter_mm=d0, depth_mm=0.0))
                holes.append(DstvHoleSpec(face="o", x_mm=min(length_mm * 0.25, 1450.0), y_ref="s", y_mm=flange_width_mm - gauge_off, diameter_mm=d0, depth_mm=0.0))

    holes.sort(key=lambda h: (h.face, h.x_mm, h.y_mm, h.diameter_mm))
    return holes


def _resolve_steel_grade_label(comp: dict[str, Any], meta: dict[str, Any], doc_meta: dict[str, Any]) -> str:
    u_mat = (comp.get("universal") or {}).get("material") or {}
    raw = (
        meta.get("steel_grade")
        or u_mat.get("grade")
        or doc_meta.get("steel_grade")
        or "E250BR"
    )
    txt = _to_ascii(raw, "E250BR").replace(" ", "_")
    if not txt.upper().startswith("IS") and any(txt.upper().startswith(g) for g in ("E250", "E275", "E300", "E350", "E410", "E450")):
        return f"IS2062_{txt}"
    return txt


def extract_dstv_parts(
    document: dict[str, Any],
    *,
    piece_mark: str | None = None,
    project_name: str = "StruvoCivil",
) -> list[DstvPartSpec]:
    """Extract deterministic IEEE-754 float64 DstvPartSpec list from a model document."""
    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    proj_id = document.get("project_id") or _to_ascii(project_name, "PRJ").replace(" ", "-")[:24]
    order_id = _to_ascii(doc_meta.get("order_id") or f"PRJ-{proj_id}", "PRJ-STRUVO")
    drawing_id = _to_ascii(doc_meta.get("drawing_id") or f"DWG-SH-{document.get('scenario_id') or 1}", "DWG-SH-1")
    phase = _to_ascii(doc_meta.get("phase") or doc_meta.get("cde_state") or "PH-1", "PH-1")
    catalog_ed = _to_ascii(doc_meta.get("catalog_edition") or "SP6_1964", "SP6_1964")

    comps = (
        expand_occurrence_patterns(document)
        if isinstance(document, dict) and document.get("occurrence_patterns")
        else list(document.get("components") or document.get("objects") or [])
    )
    steel_comps = [c for c in comps if isinstance(c, dict) and _is_steel_fab_component(c)]
    if not steel_comps:
        raise ValueError("No structural steel fabrication parts found in model document.")

    grouped: dict[str, dict[str, Any]] = {}
    auto_counters: dict[str, int] = {}
    signature_to_mark: dict[tuple[Any, ...], str] = {}

    for comp in steel_comps:
        meta = _comp_meta(comp)
        u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        u_con = u.get("construction") if isinstance(u.get("construction"), dict) else {}
        section_label = _to_ascii(meta.get("section_label") or meta.get("profile") or comp.get("name") or "PLATE", "PLATE")
        cat_prof = _lookup_catalog_profile(section_label)
        code_profile = _resolve_code_profile(comp, meta, section_label, cat_prof)
        (
            length_mm,
            height_mm,
            bf_mm,
            tf_mm,
            tw_mm,
            r1_mm,
            weight_kg_m,
            surface_m2_m,
        ) = _extract_dimensions_mm(comp, meta, code_profile, cat_prof)
        grade_lbl = _resolve_steel_grade_label(comp, meta, doc_meta)
        outer_contour = _build_outer_contour(length_mm, height_mm, meta)
        inner_contours = _build_inner_contours(length_mm, height_mm, meta)
        holes = _extract_holes(length_mm, height_mm, bf_mm, code_profile, meta, u_geom=u.get("geometry"))

        explicit_mark = meta.get("piece_mark") or meta.get("PieceMark") or u_con.get("piece_mark")
        if explicit_mark:
            pm = _to_ascii(explicit_mark)
        else:
            prefix = _default_piece_prefix(comp, meta, code_profile)
            sig = (
                prefix,
                section_label,
                code_profile,
                grade_lbl,
                round(length_mm, 2),
                round(height_mm, 2),
                round(bf_mm, 2),
                round(tw_mm, 2),
                tuple((h.face, round(h.x_mm, 2), round(h.y_mm, 2), round(h.diameter_mm, 2)) for h in holes),
                len(meta.get("copes") or []),
            )
            if sig not in signature_to_mark:
                auto_counters[prefix] = auto_counters.get(prefix, 0) + 1
                signature_to_mark[sig] = f"{prefix}-{auto_counters[prefix]}"
            pm = signature_to_mark[sig]

        if pm in grouped:
            grouped[pm]["quantity"] += 1
            continue

        profile_name = (
            f"PL{int(round(tw_mm))}x{int(round(height_mm))}"
            if code_profile == "B"
            else re.sub(r"\s+", "", section_label)
        )
        web_s = _f64(meta.get("miter_start_deg") or meta.get("web_start_cut_deg"), 0.0)
        web_e = _f64(meta.get("miter_end_deg") or meta.get("web_end_cut_deg"), 0.0)
        flg_s = _f64(meta.get("flange_start_cut_deg"), 0.0)
        flg_e = _f64(meta.get("flange_end_cut_deg"), 0.0)
        mtb = meta.get("math_to_bim") if isinstance(meta.get("math_to_bim"), dict) else {}
        ur_val = mtb.get("UR_max") if mtb.get("UR_max") is not None else meta.get("utilization_ratio")
        ur_str = f"UR={float(ur_val):.3f}" if ur_val is not None else "UR=CHECKED"

        scribe_x = min(120.0, max(10.0, length_mm * 0.15))
        scribe_y = min(40.0, max(10.0, height_mm * 0.20))
        scribe = DstvScribeSpec(
            face="v",
            x_mm=scribe_x,
            y_ref="u",
            y_mm=scribe_y,
            angle_deg=0.0,
            text_height_mm=12,
            text=f"{pm}_{grade_lbl.replace('IS2062_', '')}",
        )

        spec = DstvPartSpec(
            order_id=order_id,
            drawing_id=drawing_id,
            phase=phase,
            piece_mark=pm,
            steel_grade=grade_lbl,
            quantity=1,
            profile_name=profile_name,
            code_profile=code_profile,
            length_mm=length_mm,
            height_mm=height_mm,
            flange_width_mm=bf_mm,
            flange_thickness_mm=tf_mm,
            web_thickness_mm=tw_mm,
            root_radius_mm=r1_mm,
            weight_kg_per_m=weight_kg_m,
            surface_m2_per_m=surface_m2_m,
            web_start_cut_deg=web_s,
            web_end_cut_deg=web_e,
            flange_start_cut_deg=flg_s,
            flange_end_cut_deg=flg_e,
            text_lines=(
                _to_ascii(f"Piece Mark: {pm} ({comp.get('name') or section_label})")[:72],
                _to_ascii(f"Catalog: {meta.get('catalog_edition') or catalog_ed} | {ur_str}")[:72],
                "Engine: StruvoCivil float64",
                _to_ascii(meta.get("code_clause") or mtb.get("governing_limit_state") or "IS 800:2007")[:72],
            ),
            outer_contour=outer_contour,
            inner_contours=inner_contours,
            holes=holes,
            scribes=[scribe],
        )
        grouped[pm] = {"spec": spec, "quantity": 1}

    parts: list[DstvPartSpec] = []
    for pm in sorted(grouped.keys()):
        item = grouped[pm]
        spec = item["spec"].model_copy(update={"quantity": item["quantity"]})
        parts.append(spec)

    if piece_mark is not None:
        target = _to_ascii(piece_mark).upper()
        matched = [p for p in parts if p.piece_mark.upper() == target]
        if not matched:
            raise DstvPieceMarkNotFoundError(f"Piece mark {piece_mark!r} not found in revision.")
        return matched

    return parts


def render_dstv_part(part: DstvPartSpec) -> str:
    """Render a single DstvPartSpec into deterministic ASCII DSTV 7th Edition .nc1 text."""
    lines: list[str] = [
        "ST",
        f"  {_to_ascii(part.order_id, 'PRJ')}",
        f"  {_to_ascii(part.drawing_id, 'DWG')}",
        f"  {_to_ascii(part.phase, 'PH-1')}",
        f"  {_to_ascii(part.piece_mark, 'P-1')}",
        f"  {_to_ascii(part.steel_grade, 'IS2062_E250BR')}",
        f"  {int(part.quantity)}",
        f"  {_to_ascii(part.profile_name, 'PLATE')}",
        f"  {part.code_profile}",
        f"  {part.length_mm:.2f}",
        f"  {part.height_mm:.2f}",
        f"  {part.flange_width_mm:.2f}",
        f"  {part.flange_thickness_mm:.2f}",
        f"  {part.web_thickness_mm:.2f}",
        f"  {part.root_radius_mm:.2f}",
        f"  {part.weight_kg_per_m:.2f}",
        f"  {part.surface_m2_per_m:.2f}",
        f"  {part.web_start_cut_deg:.2f}",
        f"  {part.web_end_cut_deg:.2f}",
        f"  {part.flange_start_cut_deg:.2f}",
        f"  {part.flange_end_cut_deg:.2f}",
        f"  {_to_ascii(part.text_lines[0], '')}",
        f"  {_to_ascii(part.text_lines[1], '')}",
        f"  {_to_ascii(part.text_lines[2], '')}",
        f"  {_to_ascii(part.text_lines[3], '')}",
        "AK",
    ]
    for v in _ensure_ccw_contour(part.outer_contour):
        lines.append(f"  {v.face}  {v.x_mm:8.2f}{v.y_ref}  {v.y_mm:7.2f}  {v.radius_mm:7.2f}")

    for ik in part.inner_contours:
        lines.append("IK")
        for v in _ensure_cw_contour(ik):
            lines.append(f"  {v.face}  {v.x_mm:8.2f}{v.y_ref}  {v.y_mm:7.2f}  {v.radius_mm:7.2f}")

    if part.holes:
        lines.append("BO")
        for h in part.holes:
            lines.append(f"  {h.face}  {h.x_mm:8.2f}{h.y_ref}  {h.y_mm:7.2f}  {h.diameter_mm:7.2f}  {h.depth_mm:7.2f}")

    if part.scribes:
        lines.append("SI")
        for sc in part.scribes:
            lines.append(
                f"  {sc.face}  {sc.x_mm:8.2f}{sc.y_ref}  {sc.y_mm:7.2f}  {sc.angle_deg:5.1f} {sc.text_height_mm}r{_to_ascii(sc.text)}"
            )

    lines.append("EN")
    return ("\n".join(lines) + "\n").encode("ascii").decode("ascii")


def generate_dstv_nc1(
    document: dict[str, Any],
    piece_mark: str,
    *,
    project_name: str = "StruvoCivil",
) -> bytes:
    """Export a single piece mark as deterministic ASCII DSTV .nc1 bytes (Gate 1 enforced)."""
    check_dstv_gate1_lock(document, piece_mark=piece_mark)
    parts = extract_dstv_parts(document, piece_mark=piece_mark, project_name=project_name)
    return render_dstv_part(parts[0]).encode("ascii")


def generate_dstv_zip(
    document: dict[str, Any],
    *,
    project_name: str = "StruvoCivil",
) -> bytes:
    """Export all steel piece marks as a deterministic .zip bundle of .nc1 files (Gate 1 enforced)."""
    check_dstv_gate1_lock(document, piece_mark=None)
    parts = extract_dstv_parts(document, piece_mark=None, project_name=project_name)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        used_names: set[str] = set()
        for idx, part in enumerate(parts, start=1):
            base = _safe_filename_token(part.piece_mark)
            fname = f"{base}.nc1"
            if fname in used_names:
                fname = f"{base}_{idx}.nc1"
            used_names.add(fname)
            zinfo = zipfile.ZipInfo(filename=fname, date_time=(2026, 1, 1, 0, 0, 0))
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zinfo, render_dstv_part(part).encode("ascii"))
    return buf.getvalue()


def verify_dstv_hole_parity(
    document: dict[str, Any],
    *,
    piece_mark: str | None = None,
) -> dict[str, Any]:
    """Verify .nc1 BO hole count, diameter (0.0 mm delta), and in-bounds coordinates against BIM plates."""
    comps = (
        expand_occurrence_patterns(document)
        if isinstance(document, dict) and document.get("occurrence_patterns")
        else list(document.get("components") or document.get("objects") or [])
    )
    parts = extract_dstv_parts(document, piece_mark=piece_mark)
    part_by_mark = {p.piece_mark: p for p in parts}
    mismatches: list[dict[str, Any]] = []
    checked = 0

    for comp in comps:
        if not isinstance(comp, dict) or not _is_steel_fab_component(comp):
            continue
        meta = _comp_meta(comp)
        u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        ug = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
        u_con = u.get("construction") if isinstance(u.get("construction"), dict) else {}
        pm = _to_ascii(meta.get("piece_mark") or meta.get("PieceMark") or u_con.get("piece_mark") or "")
        if not pm or pm not in part_by_mark:
            continue
        part = part_by_mark[pm]
        nc1_txt = render_dstv_part(part)
        # Parse BO block lines from rendered .nc1 text
        bo_holes: list[tuple[str, float, float, float]] = []
        in_bo = False
        for line in nc1_txt.splitlines():
            s = line.strip()
            if s == "BO":
                in_bo = True
                continue
            if in_bo and s in ("SI", "EN", "AK", "IK", "SC"):
                in_bo = False
                continue
            if in_bo and s:
                toks = s.split()
                if len(toks) >= 4:
                    face = toks[0]
                    x_str = toks[1].rstrip("ous")
                    y_val = float(toks[2])
                    d_val = float(toks[3])
                    bo_holes.append((face, float(x_str), y_val, d_val))

        checked += 1
        # Check in-bounds coordinates
        for face, hx, hy, hd in bo_holes:
            if hx < -1e-6 or hx > part.length_mm + 1e-6 or hy < -1e-6 or hy > max(part.height_mm, part.flange_width_mm) + 1e-6:
                mismatches.append(
                    {
                        "piece_mark": pm,
                        "code": "DSTV_HOLE_OUT_OF_BOUNDS",
                        "message": f"{pm}: BO hole ({hx}, {hy}) outside part bounds ({part.length_mm} x {part.height_mm} mm).",
                    }
                )

        # Check expected count & exact diameter when specified
        exp_count: int | None = None
        if isinstance(meta.get("bolt_holes"), list):
            exp_count = len(meta["bolt_holes"])
        elif ug.get("hole_rows") and ug.get("hole_cols"):
            exp_count = int(ug["hole_rows"]) * int(ug["hole_cols"])
        elif meta.get("bolt_count") and part.code_profile == "B":
            exp_count = int(meta["bolt_count"])

        if exp_count is not None and len(bo_holes) != exp_count:
            mismatches.append(
                {
                    "piece_mark": pm,
                    "code": "DSTV_HOLE_COUNT_MISMATCH",
                    "message": f"{pm}: expected {exp_count} BO holes, rendered {len(bo_holes)} in .nc1.",
                }
            )

        cc = meta.get("connection_clearance") if isinstance(meta.get("connection_clearance"), dict) else {}
        exp_d0 = _f64(ug.get("hole_dia_mm") or meta.get("hole_dia_mm") or cc.get("hole_diameter_mm"), 0.0)
        if exp_d0 > 0.0:
            for _face, _hx, _hy, hd in bo_holes:
                if abs(hd - exp_d0) > 1e-3:
                    mismatches.append(
                        {
                            "piece_mark": pm,
                            "code": "DSTV_HOLE_DIAMETER_MISMATCH",
                            "message": f"{pm}: .nc1 hole diameter {hd:.2f} mm != BIM hole {exp_d0:.2f} mm.",
                        }
                    )
                    break

    return {
        "passed": len(mismatches) == 0,
        "checked_parts": checked,
        "mismatches": mismatches,
    }


def parse_dstv_nc1_bytes(raw_bytes: bytes) -> dict[str, Any]:
    """Parse reopened ASCII DSTV .nc1 bytes back into structured header, contours, holes & mass."""
    text = raw_bytes.decode("ascii", errors="strict")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or lines[0] != "ST" or lines[-1] != "EN":
        raise ValueError("DSTV .nc1 missing ST/EN envelope.")
    if len(lines) < 26:
        raise ValueError(f"DSTV .nc1 ST header incomplete ({len(lines)} lines).")
    order_id = lines[1]
    drawing_id = lines[2]
    phase = lines[3]
    piece_mark = lines[4]
    steel_grade = lines[5]
    quantity = int(lines[6])
    profile_name = lines[7]
    code_profile = lines[8]
    length_mm = float(lines[9])
    height_mm = float(lines[10])
    flange_width_mm = float(lines[11])
    flange_thickness_mm = float(lines[12])
    web_thickness_mm = float(lines[13])
    root_radius_mm = float(lines[14])
    weight_kg_per_m = float(lines[15])
    surface_m2_per_m = float(lines[16])
    for val in (
        length_mm,
        height_mm,
        flange_width_mm,
        flange_thickness_mm,
        web_thickness_mm,
        root_radius_mm,
        weight_kg_per_m,
        surface_m2_per_m,
    ):
        if not math.isfinite(val):
            raise ValueError("Non-finite float in reopened DSTV .nc1 header.")

    ak_points: list[tuple[str, float, float, float]] = []
    ik_points: list[tuple[str, float, float, float]] = []
    bo_holes: list[tuple[str, float, float, float, float]] = []
    scribes: list[str] = []
    mode = ""
    for line in lines[25:-1]:
        if line in ("AK", "IK", "BO", "SI", "SC"):
            mode = line
            continue
        toks = line.split()
        if mode == "AK" and len(toks) >= 4:
            x_v = float(toks[1].rstrip("ous"))
            y_v = float(toks[2])
            r_v = float(toks[3])
            if not all(math.isfinite(v) for v in (x_v, y_v, r_v)):
                raise ValueError("Non-finite AK coordinate in DSTV .nc1.")
            ak_points.append((toks[0], x_v, y_v, r_v))
        elif mode == "IK" and len(toks) >= 4:
            x_v = float(toks[1].rstrip("ous"))
            y_v = float(toks[2])
            r_v = float(toks[3])
            if not all(math.isfinite(v) for v in (x_v, y_v, r_v)):
                raise ValueError("Non-finite IK coordinate in DSTV .nc1.")
            ik_points.append((toks[0], x_v, y_v, r_v))
        elif mode == "BO" and len(toks) >= 5:
            x_v = float(toks[1].rstrip("ous"))
            y_v = float(toks[2])
            d_v = float(toks[3])
            dp_v = float(toks[4])
            if not all(math.isfinite(v) for v in (x_v, y_v, d_v, dp_v)):
                raise ValueError("Non-finite BO hole coordinate in DSTV .nc1.")
            bo_holes.append((toks[0], x_v, y_v, d_v, dp_v))
        elif mode == "SI":
            scribes.append(line)

    total_mass_kg = weight_kg_per_m * (length_mm / 1000.0) * quantity
    return {
        "order_id": order_id,
        "drawing_id": drawing_id,
        "phase": phase,
        "piece_mark": piece_mark,
        "steel_grade": steel_grade,
        "quantity": quantity,
        "profile_name": profile_name,
        "code_profile": code_profile,
        "length_mm": length_mm,
        "height_mm": height_mm,
        "weight_kg_per_m": weight_kg_per_m,
        "total_mass_kg": total_mass_kg,
        "ak_points": ak_points,
        "ik_points": ik_points,
        "bo_holes": bo_holes,
        "scribes": scribes,
    }


def parse_dstv_bundle_bytes(raw_bytes: bytes) -> list[dict[str, Any]]:
    """Parse either a single .nc1 byte stream or a .zip bundle of .nc1 files."""
    if raw_bytes.startswith(b"PK\x03\x04"):
        parsed: list[dict[str, Any]] = []
        with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
            for name in sorted(zf.namelist()):
                if name.lower().endswith(".nc1"):
                    item = parse_dstv_nc1_bytes(zf.read(name))
                    item["filename"] = name
                    parsed.append(item)
        return parsed
    item = parse_dstv_nc1_bytes(raw_bytes)
    item["filename"] = f"{_safe_filename_token(item['piece_mark'])}.nc1"
    return [item]


def generate_dstv_bundle(
    document: dict[str, Any],
    *,
    piece_mark: str | None = None,
    project_name: str = "StruvoCivil",
    revision_number: int | None = None,
) -> tuple[bytes, str, str]:
    """Return (payload_bytes, media_type, filename) for single .nc1 or multi-piece .zip bundle."""
    if piece_mark is not None and piece_mark.strip():
        data = generate_dstv_nc1(document, piece_mark.strip(), project_name=project_name)
        fname = f"{_safe_filename_token(piece_mark)}.nc1"
        return data, "text/plain; charset=ascii", fname

    data = generate_dstv_zip(document, project_name=project_name)
    rev_tok = f"_revision_{revision_number}" if revision_number is not None else ""
    proj_id = document.get("project_id") or "model"
    fname = f"project_{proj_id}{rev_tok}_dstv.zip"
    return data, "application/zip", fname
