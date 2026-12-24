"""Strict Pydantic v2 schemas and 2D sheet verifier for the Universal CAD Document Kernel."""

from __future__ import annotations

import math
import re
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.cad_kernel.identity import new_entity_id
from app.services.governance.models import DesignReadinessLiteral, StudioLiteral

LINEAR_TOL_M = 1e-6

CoordSystemLiteral = Literal["y_up", "y_down"]
PaperSizeLiteral = Literal["A0", "A1", "A2", "A3", "A4"]
OrientationLiteral = Literal["landscape", "portrait"]
ViewKindLiteral = Literal["plan", "section", "elevation", "detail", "sheet_set"]
CDEStateLiteral = Literal["WIP", "Shared", "Submitted", "Published", "Archived"]
DimensionKindLiteral = Literal["linear", "aligned", "angular", "radial", "diameter"]
OpeningKindLiteral = Literal["door", "window", "opening"]
ConstraintKindLiteral = Literal[
    "coincident",
    "horizontal",
    "vertical",
    "parallel",
    "perpendicular",
    "distance",
    "angle",
    "radius",
    "equal_length",
    "tangent",
    "fix",
]

_SCALE_RE = re.compile(r"^1:(\d+)$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_VALID_SUITABILITY_RE = re.compile(r"^(?:S[0-5]|A[1-9]\d*|CR)$")

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]


def _validate_finite_nested(value: Any, path: str = "") -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            loc = path or "value"
            raise ValueError(f"Non-finite float value {value!r} is forbidden at '{loc}'.")
        return value
    if isinstance(value, dict):
        for k, v in value.items():
            sub_path = f"{path}.{k}" if path else str(k)
            _validate_finite_nested(v, sub_path)
        return value
    if isinstance(value, (list, tuple, set, frozenset)):
        for idx, item in enumerate(value):
            sub_path = f"{path}[{idx}]"
            _validate_finite_nested(item, sub_path)
        return value
    return value


def _check_point2d(pt: Point2D, label: str = "point") -> Point2D:
    x, y = float(pt[0]), float(pt[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"{label} must contain finite IEEE-754 floats.")
    return (x, y)


class StrictModel(BaseModel):
    """Closed Pydantic v2 schema forbidding extra keys and non-finite IEEE-754 floats."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PolyVertex2D(StrictModel):
    x: float
    y: float
    bulge: float = 0.0

    @model_validator(mode="after")
    def _finite(self) -> "PolyVertex2D":
        if not (math.isfinite(self.x) and math.isfinite(self.y) and math.isfinite(self.bulge)):
            raise ValueError("PolyVertex2D coordinates and bulge must be finite.")
        return self


class LayerDef(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    aci_color: int = Field(default=7, ge=1, le=255)
    color_hex: str = Field(default="#0f172a", pattern=r"^#[0-9a-fA-F]{6}$")
    linetype: str = "CONTINUOUS"
    lineweight_mm: float = Field(default=0.25, ge=0.05, le=2.11)
    frozen: bool = False
    locked: bool = False
    plottable: bool = True


class EntityBase(StrictModel):
    entity_id: str = Field(default_factory=lambda: new_entity_id("ent"), min_length=1, max_length=128)
    element_uid: str | None = Field(default=None, max_length=128)
    dxf_handle: str | None = Field(default=None, max_length=32)
    kind: str
    layer: str = Field(default="0", min_length=1, max_length=64)
    sheet_id: str | None = Field(default=None, max_length=128)
    color_hex: str | None = None
    linetype: str | None = None
    lineweight_mm: float | None = Field(default=None, ge=0.05, le=2.11)
    annotative_scales: list[str] = Field(default_factory=list)
    xdata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("color_hex")
    @classmethod
    def _check_color_hex(cls, v: str | None) -> str | None:
        if v is not None and not _HEX_COLOR_RE.fullmatch(v):
            raise ValueError(f"color_hex must be a 6-digit hex color, got {v!r}")
        return v

    @field_validator("xdata", mode="after")
    @classmethod
    def _check_xdata(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_finite_nested(v, "xdata")


class Line2D(EntityBase):
    kind: Literal["line"] = "line"
    start: Point2D
    end: Point2D

    @model_validator(mode="after")
    def _check_pts(self) -> "Line2D":
        self.start = _check_point2d(self.start, "Line2D.start")
        self.end = _check_point2d(self.end, "Line2D.end")
        return self


class Arc2D(EntityBase):
    kind: Literal["arc"] = "arc"
    center: Point2D
    radius_m: float = Field(gt=0.0)
    start_deg: float
    end_deg: float

    @model_validator(mode="after")
    def _check_arc(self) -> "Arc2D":
        self.center = _check_point2d(self.center, "Arc2D.center")
        if not (math.isfinite(self.start_deg) and math.isfinite(self.end_deg)):
            raise ValueError("Arc2D angles must be finite.")
        return self


class Circle2D(EntityBase):
    kind: Literal["circle"] = "circle"
    center: Point2D
    radius_m: float = Field(gt=0.0)

    @model_validator(mode="after")
    def _check_circle(self) -> "Circle2D":
        self.center = _check_point2d(self.center, "Circle2D.center")
        return self


class Ellipse2D(EntityBase):
    kind: Literal["ellipse"] = "ellipse"
    center: Point2D
    major_axis: Point2D
    ratio: float = Field(gt=0.0, le=1.0)
    start_param: float = 0.0
    end_param: float = 2.0 * math.pi

    @model_validator(mode="after")
    def _check_ellipse(self) -> "Ellipse2D":
        self.center = _check_point2d(self.center, "Ellipse2D.center")
        self.major_axis = _check_point2d(self.major_axis, "Ellipse2D.major_axis")
        if math.hypot(self.major_axis[0], self.major_axis[1]) <= LINEAR_TOL_M:
            raise ValueError("Ellipse2D.major_axis must be non-zero.")
        return self


class Polyline2D(EntityBase):
    kind: Literal["polyline"] = "polyline"
    vertices: list[PolyVertex2D] = Field(min_length=2)
    closed: bool = False

    @model_validator(mode="before")
    @classmethod
    def _coerce_points(cls, data: Any) -> Any:
        if isinstance(data, dict) and "vertices" not in data and "points" in data:
            copied = dict(data)
            pts = copied.pop("points")
            if isinstance(pts, list):
                copied["vertices"] = [
                    p if isinstance(p, dict) else {"x": p[0], "y": p[1], "bulge": 0.0}
                    for p in pts
                ]
            return copied
        return data


class BSpline2D(EntityBase):
    kind: Literal["bspline"] = "bspline"
    control_points: list[Point2D] = Field(min_length=2)
    degree: int = Field(default=3, ge=1, le=5)
    knots: list[float] | None = None
    weights: list[float] | None = None
    closed: bool = False

    @model_validator(mode="after")
    def _check_spline(self) -> "BSpline2D":
        self.control_points = [_check_point2d(p, f"BSpline2D.control_points[{i}]") for i, p in enumerate(self.control_points)]
        if self.weights is not None and len(self.weights) != len(self.control_points):
            raise ValueError("BSpline2D.weights length must match control_points.")
        return self


class Hatch2D(EntityBase):
    kind: Literal["hatch"] = "hatch"
    layer: str = Field(default="A-WALL-PATT", min_length=1, max_length=64)
    pattern: str = "ANSI31"
    scale: float = Field(default=1.0, gt=0.0)
    angle_deg: float = 0.0
    outer_loop: list[Point2D] = Field(min_length=3)
    islands: list[list[Point2D]] = Field(default_factory=list)
    associated_entity_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_hatch(self) -> "Hatch2D":
        self.outer_loop = [_check_point2d(p, f"Hatch2D.outer_loop[{i}]") for i, p in enumerate(self.outer_loop)]
        cleaned_islands: list[list[Point2D]] = []
        for idx, island in enumerate(self.islands):
            if len(island) < 3:
                raise ValueError(f"Hatch2D.islands[{idx}] must have at least 3 vertices.")
            cleaned_islands.append([_check_point2d(p, f"Hatch2D.islands[{idx}][{j}]") for j, p in enumerate(island)])
        self.islands = cleaned_islands
        return self


class Text2D(EntityBase):
    kind: Literal["text"] = "text"
    layer: str = Field(default="A-ANNO-TEXT", min_length=1, max_length=64)
    position: Point2D
    text: str
    height_m: float = Field(default=0.25, gt=0.0)
    rotation_deg: float = 0.0
    anchor: Literal["start", "middle", "end"] = "start"

    @model_validator(mode="after")
    def _check_text(self) -> "Text2D":
        self.position = _check_point2d(self.position, "Text2D.position")
        return self


class MText2D(EntityBase):
    kind: Literal["mtext"] = "mtext"
    layer: str = Field(default="A-ANNO-TEXT", min_length=1, max_length=64)
    position: Point2D
    text: str
    height_m: float = Field(default=0.25, gt=0.0)
    width_m: float = Field(default=4.0, gt=0.0)
    rotation_deg: float = 0.0
    anchor: Literal["start", "middle", "end"] = "start"

    @model_validator(mode="after")
    def _check_mtext(self) -> "MText2D":
        self.position = _check_point2d(self.position, "MText2D.position")
        return self


class BlockAttrDef(StrictModel):
    tag: str = Field(min_length=1, max_length=64)
    prompt: str = ""
    default: str = ""
    position: Point2D = (0.0, 0.0)
    height_m: float = Field(default=0.20, gt=0.0)


class BlockDef(StrictModel):
    name: str = Field(min_length=1, max_length=128)
    base_point: Point2D = (0.0, 0.0)
    entities: list[dict[str, Any]] = Field(default_factory=list)
    attdefs: list[BlockAttrDef] = Field(default_factory=list)

    @field_validator("entities", mode="after")
    @classmethod
    def _check_block_entities(cls, v: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return _validate_finite_nested(v, "BlockDef.entities")


class BlockInsert(EntityBase):
    kind: Literal["block_insert"] = "block_insert"
    block_name: str = Field(min_length=1, max_length=128)
    insert: Point2D
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation_deg: float = 0.0
    attributes: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_insert(self) -> "BlockInsert":
        self.insert = _check_point2d(self.insert, "BlockInsert.insert")
        if abs(self.scale_x) <= LINEAR_TOL_M or abs(self.scale_y) <= LINEAR_TOL_M:
            raise ValueError("BlockInsert scale factors must be non-zero.")
        return self


class Dimension2D(EntityBase):
    kind: Literal["dimension"] = "dimension"
    layer: str = Field(default="A-DIMS", min_length=1, max_length=64)
    dim_kind: DimensionKindLiteral = "aligned"
    p1: Point2D
    p2: Point2D
    p3: Point2D | None = None
    offset_m: float = 0.6
    arrow_style: str = "_ARCHTICK"
    override_text: str | None = None
    measured_value: float | None = None
    label_text: str | None = None
    associated_entity_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_dim(self) -> "Dimension2D":
        self.p1 = _check_point2d(self.p1, "Dimension2D.p1")
        self.p2 = _check_point2d(self.p2, "Dimension2D.p2")
        if self.p3 is not None:
            self.p3 = _check_point2d(self.p3, "Dimension2D.p3")
        return self


class Leader2D(EntityBase):
    kind: Literal["leader"] = "leader"
    layer: str = Field(default="A-ANNO-NOTE", min_length=1, max_length=64)
    points: list[Point2D] = Field(min_length=2)
    text: str
    arrow_style: str = "_FILLED"

    @model_validator(mode="after")
    def _check_leader(self) -> "Leader2D":
        self.points = [_check_point2d(p, f"Leader2D.points[{i}]") for i, p in enumerate(self.points)]
        return self


class RevisionCloud2D(EntityBase):
    kind: Literal["revision_cloud"] = "revision_cloud"
    layer: str = Field(default="A-REVCLOUD", min_length=1, max_length=64)
    vertices: list[Point2D] = Field(min_length=3)
    arc_chord_m: float = Field(default=0.5, gt=0.0)
    revision_tag: str = "REV-1"

    @model_validator(mode="after")
    def _check_cloud(self) -> "RevisionCloud2D":
        self.vertices = [_check_point2d(p, f"RevisionCloud2D.vertices[{i}]") for i, p in enumerate(self.vertices)]
        return self


class DetailCallout2D(EntityBase):
    kind: Literal["detail_callout"] = "detail_callout"
    layer: str = Field(default="A-ANNO-SYMB", min_length=1, max_length=64)
    center: Point2D
    radius_m: float = Field(gt=0.0)
    callout_id: str = Field(min_length=1)
    target_sheet_id: str | None = None
    target_scale: str = "1:20"

    @model_validator(mode="after")
    def _check_callout(self) -> "DetailCallout2D":
        self.center = _check_point2d(self.center, "DetailCallout2D.center")
        return self


class SectionCutMarker2D(EntityBase):
    kind: Literal["section_cut_marker"] = "section_cut_marker"
    layer: str = Field(default="A-ANNO-SYMB", min_length=1, max_length=64)
    start: Point2D
    end: Point2D
    section_label: str = "A-A"
    view_direction: Literal["left", "right"] = "left"
    path_points: list[Point2D] = Field(default_factory=list)
    is_curved: bool = False
    pitch_deg: float = Field(default=90.0, ge=5.0, le=175.0)
    azimuth_deg: float | None = Field(default=None, ge=0.0, le=360.0)
    flipped: bool = False
    cut_depth_m: float = Field(default=25.0, gt=0.1, le=500.0)

    @model_validator(mode="after")
    def _check_sec(self) -> "SectionCutMarker2D":
        self.start = _check_point2d(self.start, "SectionCutMarker2D.start")
        self.end = _check_point2d(self.end, "SectionCutMarker2D.end")
        self.path_points = [
            _check_point2d(p, f"SectionCutMarker2D.path_points[{i}]")
            for i, p in enumerate(self.path_points)
        ]
        if not (math.isfinite(self.pitch_deg) and math.isfinite(self.cut_depth_m)):
            raise ValueError("SectionCutMarker2D pitch_deg and cut_depth_m must be finite.")
        if self.azimuth_deg is not None and not math.isfinite(self.azimuth_deg):
            raise ValueError("SectionCutMarker2D.azimuth_deg must be finite.")
        return self


class UnderlayRef2D(EntityBase):
    kind: Literal["underlay"] = "underlay"
    layer: str = Field(default="A-XREF", min_length=1, max_length=64)
    underlay_id: str = Field(default_factory=lambda: new_entity_id("ul"), min_length=1, max_length=128)
    source_kind: Literal["pdf", "image", "dxf"] = "pdf"
    source_ref: str = ""
    origin_xy: Point2D = (0.0, 0.0)
    scale: float = Field(default=1.0, gt=0.0)
    rotation_deg: float = 0.0
    opacity: float = Field(default=0.5, ge=0.0, le=1.0)
    calibration_pts_src: list[Point2D] = Field(default_factory=list)
    calibration_pts_dst: list[Point2D] = Field(default_factory=list)
    clip_polygon: list[Point2D] | None = None

    @model_validator(mode="after")
    def _check_underlay(self) -> "UnderlayRef2D":
        self.origin_xy = _check_point2d(self.origin_xy, "UnderlayRef2D.origin_xy")
        self.calibration_pts_src = [_check_point2d(p, "calibration_pts_src") for p in self.calibration_pts_src]
        self.calibration_pts_dst = [_check_point2d(p, "calibration_pts_dst") for p in self.calibration_pts_dst]
        if len(self.calibration_pts_src) != len(self.calibration_pts_dst):
            raise ValueError("UnderlayRef2D calibration_pts_src and calibration_pts_dst must have equal length.")
        if self.clip_polygon is not None:
            if len(self.clip_polygon) < 3:
                raise ValueError("UnderlayRef2D.clip_polygon must have at least 3 points.")
            self.clip_polygon = [_check_point2d(p, "clip_polygon") for p in self.clip_polygon]
        return self


class WallLayerSpec(StrictModel):
    name: str = Field(min_length=1)
    thickness_m: float = Field(gt=0.0)
    priority: int = Field(ge=1, le=999)
    material_family: str = "masonry"
    wraps_at_openings: bool = False


class Wall2D(EntityBase):
    kind: Literal["wall"] = "wall"
    layer: str = Field(default="A-WALL", min_length=1, max_length=64)
    start: Point2D
    end: Point2D
    thickness_m: float = Field(gt=0.0)
    height_m: float = Field(default=3.2, gt=0.0)
    bulge: float = 0.0
    storey_id: str = "storey-0"
    storey_index: int = Field(default=0, ge=0)
    is_exterior: bool = True
    material: str = "masonry"
    assembly_id: str = "masonry_230"
    wall_layers: list[WallLayerSpec] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _defaults_from_spec(cls, data: Any) -> Any:
        if isinstance(data, dict):
            copied = dict(data)
            if "entity_id" not in copied:
                copied["entity_id"] = new_entity_id("wall")
            if "storey_id" not in copied and "storey_index" in copied:
                copied["storey_id"] = f"storey-{copied['storey_index']}"
            return copied
        return data

    @model_validator(mode="after")
    def _check_wall(self) -> "Wall2D":
        self.start = _check_point2d(self.start, "Wall2D.start")
        self.end = _check_point2d(self.end, "Wall2D.end")
        if not math.isfinite(self.bulge):
            raise ValueError("Wall2D.bulge must be finite.")
        return self


class Opening2D(EntityBase):
    kind: Literal["opening"] = "opening"
    layer: str = Field(default="A-DOOR", min_length=1, max_length=64)
    opening_kind: OpeningKindLiteral = "door"
    host_wall_id: str = Field(min_length=1)
    offset_m: float = 0.0
    offset_reference: Literal["midpoint", "start"] = "midpoint"
    width_m: float = Field(gt=0.0)
    height_m: float = Field(default=2.1, gt=0.0)
    sill_height_m: float = Field(default=0.0, ge=0.0)
    swing_side: Literal["left", "right"] = "left"
    swing_inward: bool = True
    accessible: bool = True
    is_exit: bool = False
    tag: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        copied = dict(data)
        if "entity_id" not in copied:
            copied["entity_id"] = new_entity_id("op")
        if "host_wall_id" not in copied and "wall_id" in copied:
            copied["host_wall_id"] = copied.pop("wall_id")
        if "offset_m" not in copied and "offset_along_m" in copied:
            copied["offset_m"] = copied.pop("offset_along_m")
            copied.setdefault("offset_reference", "start")
        if "sill_height_m" not in copied and "sill_m" in copied:
            copied["sill_height_m"] = copied.pop("sill_m")
        if "swing_side" not in copied and "swing_dir" in copied:
            raw_dir = str(copied.pop("swing_dir") or "left").lower()
            if raw_dir in ("left", "right"):
                copied["swing_side"] = raw_dir
            elif raw_dir in ("in", "inward"):
                copied["swing_inward"] = True
            elif raw_dir in ("out", "outward"):
                copied["swing_inward"] = False
        return copied

    @property
    def wall_id(self) -> str:
        return self.host_wall_id

    @property
    def offset_along_m(self) -> float:
        return self.offset_m

    @property
    def sill_m(self) -> float:
        return self.sill_height_m

    @property
    def swing_dir(self) -> str:
        return self.swing_side


class RoomZone2D(EntityBase):
    kind: Literal["room"] = "room"
    layer: str = Field(default="A-AREA-IDEN", min_length=1, max_length=64)
    room_id: str = Field(default_factory=lambda: new_entity_id("rm"), min_length=1)
    name: str = "Room"
    zone_type: str = "office"
    storey_id: str = "storey-0"
    storey_index: int = Field(default=0, ge=0)
    polygon_xy: list[Point2D] = Field(min_length=3)
    area_m2: float = Field(ge=0.0)
    perimeter_m: float = Field(ge=0.0)
    tag: str = ""
    wall_ids: list[str] = Field(default_factory=list)
    ada_turning_circle_ok: bool | None = None
    ada_circle_center: Point2D | None = None

    @model_validator(mode="after")
    def _check_room(self) -> "RoomZone2D":
        self.polygon_xy = [_check_point2d(p, f"RoomZone2D.polygon_xy[{i}]") for i, p in enumerate(self.polygon_xy)]
        if self.ada_circle_center is not None:
            self.ada_circle_center = _check_point2d(self.ada_circle_center, "RoomZone2D.ada_circle_center")
        return self


class PlotStyleEntry(StrictModel):
    aci_color: int = Field(ge=1, le=255)
    plot_color_hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    lineweight_mm: float | None = Field(default=None, ge=0.05, le=2.11)
    screening_pct: int = Field(default=100, ge=0, le=100)


class PlotStyleTableV1(StrictModel):
    table_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    default_screening_pct: int = Field(default=100, ge=0, le=100)
    entries: dict[int, PlotStyleEntry] = Field(default_factory=dict)


class CadConstraint(StrictModel):
    constraint_id: str = Field(min_length=1, max_length=128)
    kind: ConstraintKindLiteral
    entity_ids: list[str] = Field(min_length=1)
    anchor_indices: list[int] = Field(default_factory=list)
    target_value: float | None = None
    active: bool = True

    @model_validator(mode="before")
    @classmethod
    def _normalize_kind(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("kind") == "fixed":
            copied = dict(data)
            copied["kind"] = "fix"
            return copied
        return data


class CadSheetSpec(StrictModel):
    sheet_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=256)
    view_kind: ViewKindLiteral = "plan"
    storey_index: int = Field(default=0, ge=0)
    paper_size: PaperSizeLiteral = "A3"
    orientation: OrientationLiteral = "landscape"
    scale_label: str = "1:100"
    plot_style: str = "monochrome.ctb"
    frozen: bool = False
    viewport_bounds: tuple[float, float, float, float] | None = None
    title_block: dict[str, Any] = Field(default_factory=dict)
    suitability_code: str = "S0"
    cde_state: CDEStateLiteral = "WIP"
    readiness_state: DesignReadinessLiteral = "PRELIMINARY"

    @model_validator(mode="before")
    @classmethod
    def _accept_ctb_name(cls, data: Any) -> Any:
        if isinstance(data, dict) and "ctb_name" in data:
            copied = dict(data)
            ctb = copied.pop("ctb_name")
            if "plot_style" not in copied and ctb:
                copied["plot_style"] = ctb
            return copied
        return data

    @field_validator("scale_label")
    @classmethod
    def _validate_scale(cls, v: str) -> str:
        m = _SCALE_RE.fullmatch(v.strip())
        if not m:
            raise ValueError(f"Invalid sheet scale_label {v!r}; expected '1:N' with 20 <= N <= 500.")
        denom = int(m.group(1))
        if denom < 20 or denom > 500:
            raise ValueError(f"Sheet scale denominator {denom} out of supported range [20, 500].")
        return f"1:{denom}"

    @field_validator("suitability_code")
    @classmethod
    def _validate_suitability(cls, v: str) -> str:
        norm = v.strip().upper()
        if not _VALID_SUITABILITY_RE.fullmatch(norm):
            raise ValueError(f"Invalid ISO 19650 suitability_code {v!r}.")
        return norm

    @field_validator("title_block", mode="after")
    @classmethod
    def _validate_title_block(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_finite_nested(v, "CadSheetSpec.title_block")

    @property
    def ctb_name(self) -> str:
        return self.plot_style


class CadXrefSpec(StrictModel):
    xref_id: str = Field(min_length=1, max_length=128)
    mode: Literal["overlay", "attach", "bind"] = "overlay"
    source_kind: str = "project_sheet"
    source_ref_id: str = ""
    pinned_sha256: str = ""
    offset_xy: Point2D = (0.0, 0.0)
    rotation_deg: float = 0.0
    scale: float = Field(default=1.0, gt=0.0)
    layer_overrides: dict[str, Any] = Field(default_factory=dict)

    @field_validator("layer_overrides", mode="after")
    @classmethod
    def _check_layer_overrides(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_finite_nested(v, "CadXrefSpec.layer_overrides")


# ---------------------------------------------------------------------------
# Multi-Studio Discipline 2D Entities (Structural, MEPF, Civil)
# ---------------------------------------------------------------------------


class StructuralGrid2D(EntityBase):
    kind: Literal["structural_grid"] = "structural_grid"
    layer: str = Field(default="S-GRID", min_length=1, max_length=64)
    label: str = Field(default="A", min_length=1, max_length=32)
    start: Point2D
    end: Point2D
    bubble_radius_m: float = Field(default=0.35, gt=0.0)

    @model_validator(mode="after")
    def _check_grid(self) -> "StructuralGrid2D":
        self.start = _check_point2d(self.start, "StructuralGrid2D.start")
        self.end = _check_point2d(self.end, "StructuralGrid2D.end")
        return self


class StructuralColumn2D(EntityBase):
    kind: Literal["structural_column"] = "structural_column"
    layer: str = Field(default="S-COLS", min_length=1, max_length=64)
    center: Point2D
    width_m: float = Field(default=0.45, gt=0.0)
    depth_m: float = Field(default=0.45, gt=0.0)
    height_m: float = Field(default=3.6, gt=0.0)
    rotation_deg: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    material: str = "concrete"
    catalog_id: str = Field(default="str_rcc_column", min_length=1, max_length=64)
    variant_id: str = Field(default="RCC-COL-400X400", min_length=1, max_length=64)
    mark: str = ""

    @model_validator(mode="after")
    def _check_col(self) -> "StructuralColumn2D":
        self.center = _check_point2d(self.center, "StructuralColumn2D.center")
        if not math.isfinite(self.rotation_deg):
            raise ValueError("StructuralColumn2D.rotation_deg must be finite.")
        return self


class StructuralBeam2D(EntityBase):
    kind: Literal["structural_beam"] = "structural_beam"
    layer: str = Field(default="S-BEAM", min_length=1, max_length=64)
    start: Point2D
    end: Point2D
    width_m: float = Field(default=0.30, gt=0.0)
    depth_m: float = Field(default=0.50, gt=0.0)
    elevation_m: float = 3.6
    storey_index: int = Field(default=0, ge=0)
    material: str = "concrete"
    catalog_id: str = Field(default="str_rcc_beam", min_length=1, max_length=64)
    variant_id: str = Field(default="RCC-BM-300X500", min_length=1, max_length=64)
    mark: str = ""

    @model_validator(mode="after")
    def _check_beam(self) -> "StructuralBeam2D":
        self.start = _check_point2d(self.start, "StructuralBeam2D.start")
        self.end = _check_point2d(self.end, "StructuralBeam2D.end")
        if not math.isfinite(self.elevation_m):
            raise ValueError("StructuralBeam2D.elevation_m must be finite.")
        return self


class StructuralSlab2D(EntityBase):
    kind: Literal["structural_slab"] = "structural_slab"
    layer: str = Field(default="S-SLAB", min_length=1, max_length=64)
    polygon_xy: list[Point2D] = Field(min_length=3)
    thickness_m: float = Field(default=0.15, gt=0.0)
    elevation_m: float = 3.6
    storey_index: int = Field(default=0, ge=0)
    catalog_id: str = Field(default="str_rcc_slab", min_length=1, max_length=64)
    variant_id: str = Field(default="RCC-SLAB-150", min_length=1, max_length=64)
    mark: str = ""

    @model_validator(mode="after")
    def _check_slab(self) -> "StructuralSlab2D":
        self.polygon_xy = [_check_point2d(p, f"StructuralSlab2D.polygon_xy[{i}]") for i, p in enumerate(self.polygon_xy)]
        if not math.isfinite(self.elevation_m):
            raise ValueError("StructuralSlab2D.elevation_m must be finite.")
        return self


class Footing2D(EntityBase):
    kind: Literal["footing"] = "footing"
    layer: str = Field(default="S-FNDN", min_length=1, max_length=64)
    center: Point2D
    width_m: float = Field(default=2.0, gt=0.0)
    length_m: float = Field(default=2.0, gt=0.0)
    thickness_m: float = Field(default=0.5, gt=0.0)
    embedment_m: float = Field(default=1.5, ge=0.0)
    rotation_deg: float = 0.0
    host_column_id: str | None = Field(default=None, max_length=128)
    catalog_id: str = Field(default="geo.shallow.pad_footing", min_length=1, max_length=64)
    variant_id: str = Field(default="PAD-FLAT-2x2", min_length=1, max_length=64)
    mark: str = ""

    @model_validator(mode="after")
    def _check_footing(self) -> "Footing2D":
        self.center = _check_point2d(self.center, "Footing2D.center")
        if not (math.isfinite(self.embedment_m) and math.isfinite(self.rotation_deg)):
            raise ValueError("Footing2D numeric fields must be finite.")
        return self


class MepfDuctRun2D(EntityBase):
    kind: Literal["mepf_duct_run"] = "mepf_duct_run"
    layer: str = Field(default="M-DUCT", min_length=1, max_length=64)
    points: list[Point2D] = Field(min_length=2)
    width_m: float = Field(default=0.6, gt=0.0)
    height_m: float = Field(default=0.3, gt=0.0)
    elevation_m: float = 2.8
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "HVAC-SA"
    catalog_id: str = Field(default="mep_hvac_duct_rect", min_length=1, max_length=64)
    variant_id: str = Field(default="DUCT-600X300", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_duct(self) -> "MepfDuctRun2D":
        self.points = [_check_point2d(p, f"MepfDuctRun2D.points[{i}]") for i, p in enumerate(self.points)]
        if not math.isfinite(self.elevation_m):
            raise ValueError("MepfDuctRun2D.elevation_m must be finite.")
        return self


class MepfPipeRun2D(EntityBase):
    kind: Literal["mepf_pipe_run"] = "mepf_pipe_run"
    layer: str = Field(default="P-PIPE", min_length=1, max_length=64)
    points: list[Point2D] = Field(min_length=2)
    nominal_dia_mm: float = Field(default=100.0, gt=0.0)
    elevation_m: float = 2.6
    slope_pct: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "PLUMB-CW"
    service: Literal["plumbing", "chws", "fire"] = "plumbing"
    catalog_id: str = Field(default="mep_plumb_supply_drain_pipe", min_length=1, max_length=64)
    variant_id: str = Field(default="CW-PPR-DN100", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_pipe(self) -> "MepfPipeRun2D":
        self.points = [_check_point2d(p, f"MepfPipeRun2D.points[{i}]") for i, p in enumerate(self.points)]
        if not (math.isfinite(self.elevation_m) and math.isfinite(self.slope_pct)):
            raise ValueError("MepfPipeRun2D elevation_m and slope_pct must be finite.")
        return self


class MepfCableTray2D(EntityBase):
    kind: Literal["mepf_cable_tray"] = "mepf_cable_tray"
    layer: str = Field(default="E-TRAY", min_length=1, max_length=64)
    points: list[Point2D] = Field(min_length=2)
    width_m: float = Field(default=0.3, gt=0.0)
    height_m: float = Field(default=0.075, gt=0.0)
    elevation_m: float = 2.9
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "ELEC-LV"
    catalog_id: str = Field(default="mep_elec_cable_tray", min_length=1, max_length=64)
    variant_id: str = Field(default="TRAY-300X75-PERF", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_tray(self) -> "MepfCableTray2D":
        self.points = [_check_point2d(p, f"MepfCableTray2D.points[{i}]") for i, p in enumerate(self.points)]
        if not math.isfinite(self.elevation_m):
            raise ValueError("MepfCableTray2D.elevation_m must be finite.")
        return self


class MepfEquipment2D(EntityBase):
    kind: Literal["mepf_equipment"] = "mepf_equipment"
    layer: str = Field(default="M-EQPM", min_length=1, max_length=64)
    center: Point2D
    width_m: float = Field(default=2.4, gt=0.0)
    depth_m: float = Field(default=1.2, gt=0.0)
    height_m: float = Field(default=1.8, gt=0.0)
    elevation_m: float = 0.0
    rotation_deg: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    discipline_tag: Literal["hvac", "electrical", "plumbing", "fire"] = "hvac"
    catalog_id: str = Field(default="mep_hvac_plant", min_length=1, max_length=64)
    variant_id: str = Field(default="AHU-12000CFM", min_length=1, max_length=64)
    tag: str = ""

    @model_validator(mode="after")
    def _check_eqpm(self) -> "MepfEquipment2D":
        self.center = _check_point2d(self.center, "MepfEquipment2D.center")
        if not (math.isfinite(self.elevation_m) and math.isfinite(self.rotation_deg)):
            raise ValueError("MepfEquipment2D elevation_m and rotation_deg must be finite.")
        return self


class MepfRiser2D(EntityBase):
    kind: Literal["mepf_riser"] = "mepf_riser"
    layer: str = Field(default="M-RISER", min_length=1, max_length=64)
    center: Point2D
    radius_m: float = Field(default=0.25, gt=0.0)
    bottom_z_m: float = 0.0
    top_z_m: float = 10.8
    system_id: str = "HVAC-SA"
    service: Literal["hvac", "electrical", "plumbing", "fire"] = "hvac"
    catalog_id: str = Field(default="mep_hvac_chws_pipe", min_length=1, max_length=64)
    variant_id: str = Field(default="CHWS-DN150-INS", min_length=1, max_length=64)
    tag: str = ""

    @model_validator(mode="after")
    def _check_riser(self) -> "MepfRiser2D":
        self.center = _check_point2d(self.center, "MepfRiser2D.center")
        if not (math.isfinite(self.bottom_z_m) and math.isfinite(self.top_z_m)):
            raise ValueError("MepfRiser2D z bounds must be finite.")
        if self.top_z_m <= self.bottom_z_m:
            raise ValueError("MepfRiser2D.top_z_m must exceed bottom_z_m.")
        return self


class CivilAlignment2D(EntityBase):
    kind: Literal["civil_alignment"] = "civil_alignment"
    layer: str = Field(default="C-ALGN", min_length=1, max_length=64)
    pis_xy_m: list[Point2D] = Field(min_length=2)
    curve_radii_m: list[float] = Field(default_factory=list)
    spiral_lengths_m: list[float] = Field(default_factory=list)
    carriageway_width_m: float = Field(default=7.5, gt=0.0)
    design_speed_kmh: float = Field(default=80.0, gt=0.0)
    mode: Literal["highway", "rail"] = "highway"
    alignment_name: str = "Civil-CL"

    @model_validator(mode="after")
    def _check_alignment(self) -> "CivilAlignment2D":
        self.pis_xy_m = [_check_point2d(p, f"CivilAlignment2D.pis_xy_m[{i}]") for i, p in enumerate(self.pis_xy_m)]
        _validate_finite_nested(self.curve_radii_m, "CivilAlignment2D.curve_radii_m")
        _validate_finite_nested(self.spiral_lengths_m, "CivilAlignment2D.spiral_lengths_m")
        return self


class CivilCorridorEdge2D(EntityBase):
    kind: Literal["civil_corridor_edge"] = "civil_corridor_edge"
    layer: str = Field(default="C-CORR", min_length=1, max_length=64)
    points: list[Point2D] = Field(min_length=2)
    side: Literal["left", "right", "centerline"] = "left"
    offset_m: float = 3.75
    carriageway_width_m: float = Field(default=7.5, gt=0.0)
    elevation_m: float = 0.0
    catalog_id: str = Field(default="tr.road.flexible_pavement", min_length=1, max_length=64)
    variant_id: str = Field(default="HWY-4LANE-FLEX", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_corr(self) -> "CivilCorridorEdge2D":
        self.points = [_check_point2d(p, f"CivilCorridorEdge2D.points[{i}]") for i, p in enumerate(self.points)]
        if not (math.isfinite(self.offset_m) and math.isfinite(self.elevation_m)):
            raise ValueError("CivilCorridorEdge2D offset_m and elevation_m must be finite.")
        return self


class CivilDrainageNode2D(EntityBase):
    kind: Literal["civil_drainage_node"] = "civil_drainage_node"
    layer: str = Field(default="C-DRNG", min_length=1, max_length=64)
    center: Point2D
    diameter_m: float = Field(default=1.2, gt=0.0)
    ground_elev_m: float = 100.0
    invert_elev_m: float = 98.0
    is_outfall: bool = False
    node_name: str = "MH-1"
    catalog_id: str = Field(default="mep_plumb_pump_tank", min_length=1, max_length=64)
    variant_id: str = Field(default="MANHOLE-IC-900", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_drng_node(self) -> "CivilDrainageNode2D":
        self.center = _check_point2d(self.center, "CivilDrainageNode2D.center")
        if not (math.isfinite(self.ground_elev_m) and math.isfinite(self.invert_elev_m)):
            raise ValueError("CivilDrainageNode2D elevations must be finite.")
        return self


class CivilDrainagePipe2D(EntityBase):
    kind: Literal["civil_drainage_pipe"] = "civil_drainage_pipe"
    layer: str = Field(default="C-PIPE", min_length=1, max_length=64)
    start: Point2D
    end: Point2D
    diameter_mm: float = Field(default=450.0, gt=0.0)
    start_invert_m: float = 98.5
    end_invert_m: float = 98.0
    from_node: str = ""
    to_node: str = ""
    catalog_id: str = Field(default="mep_plumb_supply_drain_pipe", min_length=1, max_length=64)
    variant_id: str = Field(default="SAN-UPVC-DN160-1PCT", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_drng_pipe(self) -> "CivilDrainagePipe2D":
        self.start = _check_point2d(self.start, "CivilDrainagePipe2D.start")
        self.end = _check_point2d(self.end, "CivilDrainagePipe2D.end")
        if not (math.isfinite(self.start_invert_m) and math.isfinite(self.end_invert_m)):
            raise ValueError("CivilDrainagePipe2D invert elevations must be finite.")
        return self


class CivilRetainingWall2D(EntityBase):
    kind: Literal["civil_retaining_wall"] = "civil_retaining_wall"
    layer: str = Field(default="C-WALL", min_length=1, max_length=64)
    start: Point2D
    end: Point2D
    height_m: float = Field(default=4.5, gt=0.0)
    stem_thickness_m: float = Field(default=0.45, gt=0.0)
    base_width_m: float = Field(default=2.8, gt=0.0)
    catalog_id: str = Field(default="geo.retaining.wall", min_length=1, max_length=64)
    variant_id: str = Field(default="CANT-H4.5M", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_ret_wall(self) -> "CivilRetainingWall2D":
        self.start = _check_point2d(self.start, "CivilRetainingWall2D.start")
        self.end = _check_point2d(self.end, "CivilRetainingWall2D.end")
        return self


class CivilBorehole2D(EntityBase):
    kind: Literal["civil_borehole"] = "civil_borehole"
    layer: str = Field(default="G-BORE", min_length=1, max_length=64)
    position: Point2D
    borehole_id: str = "BH-1"
    depth_m: float = Field(default=15.0, gt=0.0)
    water_table_m: float | None = None
    soil_sbc_kpa: float | None = Field(default=None, gt=0.0)
    strata_summary: str = ""
    catalog_id: str = Field(default="geo.soil.stratum", min_length=1, max_length=64)
    variant_id: str = Field(default="CLAY-3M", min_length=1, max_length=64)

    @model_validator(mode="after")
    def _check_borehole(self) -> "CivilBorehole2D":
        self.position = _check_point2d(self.position, "CivilBorehole2D.position")
        if self.water_table_m is not None and not math.isfinite(self.water_table_m):
            raise ValueError("CivilBorehole2D.water_table_m must be finite.")
        return self


CadEntity = Annotated[
    Union[
        Line2D,
        Arc2D,
        Circle2D,
        Ellipse2D,
        Polyline2D,
        BSpline2D,
        Hatch2D,
        Text2D,
        MText2D,
        BlockInsert,
        Dimension2D,
        Leader2D,
        RevisionCloud2D,
        DetailCallout2D,
        SectionCutMarker2D,
        UnderlayRef2D,
        StructuralGrid2D,
        StructuralColumn2D,
        StructuralBeam2D,
        StructuralSlab2D,
        Footing2D,
        MepfDuctRun2D,
        MepfPipeRun2D,
        MepfCableTray2D,
        MepfEquipment2D,
        MepfRiser2D,
        CivilAlignment2D,
        CivilCorridorEdge2D,
        CivilDrainageNode2D,
        CivilDrainagePipe2D,
        CivilRetainingWall2D,
        CivilBorehole2D,
    ],
    Field(discriminator="kind"),
]


def default_iso13567_layers() -> list[LayerDef]:
    return [
        LayerDef(id="0", name="Default", aci_color=7, color_hex="#0f172a", lineweight_mm=0.25),
        LayerDef(id="A-WALL", name="Exterior Walls", aci_color=7, color_hex="#1e293b", lineweight_mm=0.50),
        LayerDef(id="A-WALL-INTR", name="Interior Partitions", aci_color=8, color_hex="#475569", lineweight_mm=0.35),
        LayerDef(id="A-WALL-PATT", name="Wall Hatch & Fills", aci_color=8, color_hex="#64748b", lineweight_mm=0.13),
        LayerDef(id="A-DOOR", name="Doors & Swings", aci_color=2, color_hex="#d97706", lineweight_mm=0.25),
        LayerDef(id="A-GLAZ", name="Windows & Glazing", aci_color=4, color_hex="#0284c7", lineweight_mm=0.25),
        LayerDef(id="A-AREA-IDEN", name="Rooms & Area Zones", aci_color=3, color_hex="#16a34a", lineweight_mm=0.18),
        LayerDef(id="A-DIMS", name="Dimensions", aci_color=1, color_hex="#dc2626", lineweight_mm=0.18),
        LayerDef(id="A-ANNO-TEXT", name="Annotations & Text", aci_color=7, color_hex="#0f172a", lineweight_mm=0.18),
        LayerDef(id="A-ANNO-NOTE", name="Leaders & Notes", aci_color=7, color_hex="#334155", lineweight_mm=0.18),
        LayerDef(id="A-ANNO-SYMB", name="Section & Detail Symbols", aci_color=5, color_hex="#2563eb", lineweight_mm=0.35),
        LayerDef(id="A-GRID", name="Structural Grids", aci_color=8, color_hex="#64748b", linetype="CENTER", lineweight_mm=0.13),
        LayerDef(id="A-REVCLOUD", name="Revision Clouds", aci_color=1, color_hex="#dc2626", lineweight_mm=0.35),
        LayerDef(id="A-MARKUP", name="Review Markups", aci_color=6, color_hex="#9333ea", lineweight_mm=0.25),
        LayerDef(id="A-XREF", name="External References & Underlays", aci_color=9, color_hex="#94a3b8", lineweight_mm=0.13),
        LayerDef(id="A-CODE-ADA", name="ADA Turning & Clearances", aci_color=3, color_hex="#0f766e", linetype="DASHED", lineweight_mm=0.18),
        LayerDef(id="A-CODE-EGRESS", name="Egress Travel Paths", aci_color=1, color_hex="#ea580c", linetype="DASHED", lineweight_mm=0.25),
    ]


def default_layers_for_studio(studio_id: StudioLiteral) -> list[LayerDef]:
    """Return ISO 13567 discipline-specific layers for the requested studio."""
    sid = str(studio_id or "architecture").strip().lower()
    if sid == "architecture":
        return default_iso13567_layers()
    if sid == "structural":
        return [
            LayerDef(id="0", name="Default", aci_color=7, color_hex="#0f172a", lineweight_mm=0.25),
            LayerDef(id="S-GRID", name="Structural Grids", aci_color=8, color_hex="#64748b", linetype="CENTER", lineweight_mm=0.13),
            LayerDef(id="S-COLS", name="Structural Columns", aci_color=5, color_hex="#2563eb", lineweight_mm=0.50),
            LayerDef(id="S-BEAM", name="Structural Beams", aci_color=4, color_hex="#0284c7", lineweight_mm=0.35),
            LayerDef(id="S-SLAB", name="Structural Slabs", aci_color=8, color_hex="#475569", lineweight_mm=0.25),
            LayerDef(id="S-FNDN", name="Foundations & Footings", aci_color=3, color_hex="#0f766e", lineweight_mm=0.50),
            LayerDef(id="S-WALL", name="Shear Walls & Cores", aci_color=7, color_hex="#1e293b", lineweight_mm=0.50),
            LayerDef(id="S-BRAC", name="Bracing & Trusses", aci_color=2, color_hex="#d97706", lineweight_mm=0.35),
            LayerDef(id="S-DETL", name="Connections & Details", aci_color=7, color_hex="#334155", lineweight_mm=0.25),
            LayerDef(id="S-REBR", name="Reinforcement & PT", aci_color=1, color_hex="#dc2626", lineweight_mm=0.18),
            LayerDef(id="S-DIMS", name="Dimensions", aci_color=1, color_hex="#dc2626", lineweight_mm=0.18),
            LayerDef(id="S-ANNO-TEXT", name="Annotations & Text", aci_color=7, color_hex="#0f172a", lineweight_mm=0.18),
            LayerDef(id="S-ANNO-NOTE", name="Leaders & Notes", aci_color=7, color_hex="#334155", lineweight_mm=0.18),
            LayerDef(id="S-ANNO-SYMB", name="Section & Detail Symbols", aci_color=5, color_hex="#2563eb", lineweight_mm=0.35),
            LayerDef(id="S-REVCLOUD", name="Revision Clouds", aci_color=1, color_hex="#dc2626", lineweight_mm=0.35),
            LayerDef(id="S-MARKUP", name="Review Markups", aci_color=6, color_hex="#9333ea", lineweight_mm=0.25),
            LayerDef(id="S-XREF", name="External References & Underlays", aci_color=9, color_hex="#94a3b8", lineweight_mm=0.13),
        ]
    if sid == "mepf":
        return [
            LayerDef(id="0", name="Default", aci_color=7, color_hex="#0f172a", lineweight_mm=0.25),
            LayerDef(id="M-DUCT", name="HVAC Ductwork", aci_color=4, color_hex="#0284c7", lineweight_mm=0.35),
            LayerDef(id="M-EQPM", name="HVAC Equipment", aci_color=5, color_hex="#2563eb", lineweight_mm=0.35),
            LayerDef(id="M-PIPE", name="Chilled & Condenser Piping", aci_color=4, color_hex="#0ea5e9", lineweight_mm=0.35),
            LayerDef(id="M-RISER", name="Vertical Risers & Shafts", aci_color=6, color_hex="#7c3aed", lineweight_mm=0.35),
            LayerDef(id="E-TRAY", name="Electrical Cable Trays", aci_color=2, color_hex="#d97706", lineweight_mm=0.35),
            LayerDef(id="E-EQPM", name="Switchgear & Panels", aci_color=2, color_hex="#eab308", lineweight_mm=0.35),
            LayerDef(id="E-COND", name="Conduits & Lighting", aci_color=2, color_hex="#ca8a04", lineweight_mm=0.25),
            LayerDef(id="P-PIPE", name="Plumbing & Drainage Piping", aci_color=3, color_hex="#16a34a", lineweight_mm=0.35),
            LayerDef(id="P-EQPM", name="Plumbing Pumps & Tanks", aci_color=3, color_hex="#15803d", lineweight_mm=0.35),
            LayerDef(id="F-PIPE", name="Fire Protection Piping", aci_color=1, color_hex="#dc2626", lineweight_mm=0.35),
            LayerDef(id="F-EQPM", name="Fire Pumps & Hydrants", aci_color=1, color_hex="#b91c1c", lineweight_mm=0.35),
            LayerDef(id="M-DIMS", name="Dimensions", aci_color=1, color_hex="#dc2626", lineweight_mm=0.18),
            LayerDef(id="M-ANNO-TEXT", name="Annotations & Text", aci_color=7, color_hex="#0f172a", lineweight_mm=0.18),
            LayerDef(id="M-ANNO-NOTE", name="Leaders & Notes", aci_color=7, color_hex="#334155", lineweight_mm=0.18),
            LayerDef(id="M-ANNO-SYMB", name="Section & Detail Symbols", aci_color=5, color_hex="#2563eb", lineweight_mm=0.35),
            LayerDef(id="M-REVCLOUD", name="Revision Clouds", aci_color=1, color_hex="#dc2626", lineweight_mm=0.35),
            LayerDef(id="M-MARKUP", name="Review Markups", aci_color=6, color_hex="#9333ea", lineweight_mm=0.25),
            LayerDef(id="M-XREF", name="External References & Underlays", aci_color=9, color_hex="#94a3b8", lineweight_mm=0.13),
        ]
    if sid == "civil":
        return [
            LayerDef(id="0", name="Default", aci_color=7, color_hex="#0f172a", lineweight_mm=0.25),
            LayerDef(id="C-ALGN", name="Road & Rail Alignments", aci_color=1, color_hex="#dc2626", linetype="CENTER", lineweight_mm=0.35),
            LayerDef(id="C-ROAD", name="Roadway & Pavement", aci_color=8, color_hex="#334155", lineweight_mm=0.35),
            LayerDef(id="C-CORR", name="Corridor Edges & Shoulders", aci_color=4, color_hex="#0284c7", lineweight_mm=0.25),
            LayerDef(id="C-DRNG", name="Stormwater Nodes & Manholes", aci_color=3, color_hex="#0f766e", lineweight_mm=0.35),
            LayerDef(id="C-PIPE", name="Stormwater & Culvert Pipes", aci_color=4, color_hex="#0ea5e9", lineweight_mm=0.35),
            LayerDef(id="C-WALL", name="Retaining Walls & Abutments", aci_color=7, color_hex="#1e293b", lineweight_mm=0.50),
            LayerDef(id="C-TOPO", name="Topography & Contours", aci_color=8, color_hex="#64748b", lineweight_mm=0.13),
            LayerDef(id="G-BORE", name="Geotechnical Boreholes", aci_color=2, color_hex="#d97706", lineweight_mm=0.25),
            LayerDef(id="G-STRATA", name="Subsurface Soil Strata", aci_color=8, color_hex="#78716c", lineweight_mm=0.25),
            LayerDef(id="C-DIMS", name="Dimensions", aci_color=1, color_hex="#dc2626", lineweight_mm=0.18),
            LayerDef(id="C-ANNO-TEXT", name="Annotations & Text", aci_color=7, color_hex="#0f172a", lineweight_mm=0.18),
            LayerDef(id="C-ANNO-NOTE", name="Leaders & Notes", aci_color=7, color_hex="#334155", lineweight_mm=0.18),
            LayerDef(id="C-ANNO-SYMB", name="Section & Detail Symbols", aci_color=5, color_hex="#2563eb", lineweight_mm=0.35),
            LayerDef(id="C-REVCLOUD", name="Revision Clouds", aci_color=1, color_hex="#dc2626", lineweight_mm=0.35),
            LayerDef(id="C-MARKUP", name="Review Markups", aci_color=6, color_hex="#9333ea", lineweight_mm=0.25),
            LayerDef(id="C-XREF", name="External References & Underlays", aci_color=9, color_hex="#94a3b8", lineweight_mm=0.13),
        ]
    raise ValueError(f"Unknown studio_id '{studio_id}'.")


def default_sheets() -> list[CadSheetSpec]:
    return [
        CadSheetSpec(
            sheet_id="sheet-plan-0",
            title="Floor Plan - Level 0",
            view_kind="plan",
            storey_index=0,
            paper_size="A3",
            orientation="landscape",
            scale_label="1:100",
            plot_style="monochrome.ctb",
        )
    ]


def default_sheets_for_studio(studio_id: StudioLiteral) -> list[CadSheetSpec]:
    titles = {
        "architecture": "Floor Plan - Level 0",
        "structural": "Structural Framing Plan - Level 0",
        "mepf": "MEPF Services Coordination Plan - Level 0",
        "civil": "Civil Corridor & Site Plan",
    }
    return [
        CadSheetSpec(
            sheet_id="sheet-plan-0",
            title=titles.get(studio_id, "Floor Plan - Level 0"),
            view_kind="plan",
            storey_index=0,
            paper_size="A3",
            orientation="landscape",
            scale_label="1:100",
            plot_style="monochrome.ctb",
        )
    ]


def _default_origin_enu() -> dict[str, float]:
    return {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0}


class CadDocumentV1(StrictModel):
    schema_version: Literal["cad2d/1"] = "cad2d/1"
    studio_id: StudioLiteral = "architecture"
    project_origin_enu: dict[str, float] = Field(default_factory=_default_origin_enu)
    units: Literal["m"] = "m"
    coord_system: CoordSystemLiteral = "y_up"
    linear_tol_m: float = Field(default=LINEAR_TOL_M, gt=0.0)
    active_sheet_id: str = "sheet-plan-0"
    plot_style_table: str = "monochrome.ctb"
    layers: list[LayerDef] = Field(default_factory=default_iso13567_layers)
    blocks: list[BlockDef] = Field(default_factory=list)
    entities: list[CadEntity] = Field(default_factory=list)
    walls: list[Wall2D] = Field(default_factory=list)
    openings: list[Opening2D] = Field(default_factory=list)
    rooms: list[RoomZone2D] = Field(default_factory=list)
    constraints: list[CadConstraint] = Field(default_factory=list)
    sheets: list[CadSheetSpec] = Field(default_factory=default_sheets)
    xrefs: list[CadXrefSpec] = Field(default_factory=list)
    underlays: list[UnderlayRef2D] = Field(default_factory=list)
    plot_styles: dict[str, PlotStyleTableV1] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _accept_active_ctb_and_studio_defaults(cls, data: Any) -> Any:
        if isinstance(data, dict):
            copied = dict(data)
            if "active_ctb" in copied:
                ctb = copied.pop("active_ctb")
                if "plot_style_table" not in copied and ctb:
                    copied["plot_style_table"] = ctb
            sid = copied.get("studio_id")
            if sid in ("architecture", "structural", "mepf", "civil"):
                if "layers" not in copied or copied["layers"] is None:
                    copied["layers"] = [ly.model_dump() for ly in default_layers_for_studio(sid)]
                if "sheets" not in copied or copied["sheets"] is None:
                    copied["sheets"] = [sh.model_dump() for sh in default_sheets_for_studio(sid)]
            return copied
        return data

    @field_validator("project_origin_enu", mode="after")
    @classmethod
    def _check_origin_finite(cls, v: dict[str, float]) -> dict[str, float]:
        cleaned = _validate_finite_nested(dict(v), "CadDocumentV1.project_origin_enu")
        return {str(k): float(val) for k, val in cleaned.items()}

    @field_validator("metadata", mode="after")
    @classmethod
    def _check_metadata_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _validate_finite_nested(v, "CadDocumentV1.metadata")

    @property
    def active_ctb(self) -> str:
        return self.plot_style_table

    @active_ctb.setter
    def active_ctb(self, value: str) -> None:
        self.plot_style_table = value


# ---------------------------------------------------------------------------
# Discriminated CadCommandOp & Union-Free CadToolOpEnvelope (F1)
# ---------------------------------------------------------------------------
class AddLineOp(StrictModel):
    op: Literal["add_line"] = "add_line"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    start: Point2D
    end: Point2D


class AddPolylineOp(StrictModel):
    op: Literal["add_polyline"] = "add_polyline"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    vertices: list[PolyVertex2D] = Field(min_length=2)
    closed: bool = False


class AddArcOp(StrictModel):
    op: Literal["add_arc"] = "add_arc"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    center: Point2D
    radius_m: float = Field(gt=0.0)
    start_deg: float
    end_deg: float


class AddCircleOp(StrictModel):
    op: Literal["add_circle"] = "add_circle"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    center: Point2D
    radius_m: float = Field(gt=0.0)


class AddEllipseOp(StrictModel):
    op: Literal["add_ellipse"] = "add_ellipse"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    center: Point2D
    major_axis: Point2D
    ratio: float = Field(gt=0.0, le=1.0)
    start_param: float = 0.0
    end_param: float = 2.0 * math.pi


class AddBSplineOp(StrictModel):
    op: Literal["add_bspline"] = "add_bspline"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    control_points: list[Point2D] = Field(min_length=2)
    degree: int = Field(default=3, ge=1, le=5)


class AddHatchOp(StrictModel):
    op: Literal["add_hatch"] = "add_hatch"
    entity_id: str | None = None
    layer: str = "A-WALL-PATT"
    sheet_id: str | None = None
    pattern: str = "ANSI31"
    scale: float = Field(default=1.0, gt=0.0)
    angle_deg: float = 0.0
    outer_loop: list[Point2D] = Field(min_length=3)
    islands: list[list[Point2D]] = Field(default_factory=list)


class AddTextOp(StrictModel):
    op: Literal["add_text"] = "add_text"
    entity_id: str | None = None
    layer: str = "A-ANNO-TEXT"
    sheet_id: str | None = None
    position: Point2D
    text: str
    height_m: float = Field(default=0.25, gt=0.0)
    rotation_deg: float = 0.0
    multiline: bool = False
    annotative_scales: list[str] = Field(default_factory=list)


class AddBlockInsertOp(StrictModel):
    op: Literal["add_block_insert"] = "add_block_insert"
    entity_id: str | None = None
    layer: str = "0"
    sheet_id: str | None = None
    block_name: str = Field(min_length=1)
    insert: Point2D
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation_deg: float = 0.0
    attributes: dict[str, str] = Field(default_factory=dict)


class AddDimensionOp(StrictModel):
    op: Literal["add_dimension"] = "add_dimension"
    entity_id: str | None = None
    layer: str = "A-DIMS"
    sheet_id: str | None = None
    dim_kind: DimensionKindLiteral = "aligned"
    p1: Point2D
    p2: Point2D
    p3: Point2D | None = None
    offset_m: float = 0.6
    arrow_style: str = "_ARCHTICK"
    override_text: str | None = None
    associated_entity_ids: list[str] = Field(default_factory=list)


class AddLeaderOp(StrictModel):
    op: Literal["add_leader"] = "add_leader"
    entity_id: str | None = None
    layer: str = "A-ANNO-NOTE"
    sheet_id: str | None = None
    points: list[Point2D] = Field(min_length=2)
    text: str


class AddRevisionCloudOp(StrictModel):
    op: Literal["add_revision_cloud"] = "add_revision_cloud"
    entity_id: str | None = None
    layer: str = "A-REVCLOUD"
    sheet_id: str | None = None
    vertices: list[Point2D] = Field(min_length=3)
    arc_chord_m: float = Field(default=0.5, gt=0.0)
    revision_tag: str = "REV-1"


class AddDetailCalloutOp(StrictModel):
    op: Literal["add_detail_callout"] = "add_detail_callout"
    entity_id: str | None = None
    layer: str = "A-ANNO-SYMB"
    sheet_id: str | None = None
    center: Point2D
    radius_m: float = Field(gt=0.0)
    callout_id: str
    target_sheet_id: str | None = None
    target_scale: str = "1:20"


class AddSectionCutMarkerOp(StrictModel):
    op: Literal["add_section_cut_marker"] = "add_section_cut_marker"
    entity_id: str | None = None
    layer: str = "A-ANNO-SYMB"
    sheet_id: str | None = None
    start: Point2D
    end: Point2D
    section_label: str = "A-A"
    view_direction: Literal["left", "right"] = "left"
    path_points: list[Point2D] = Field(default_factory=list)
    is_curved: bool = False
    pitch_deg: float = Field(default=90.0, ge=5.0, le=175.0)
    azimuth_deg: float | None = Field(default=None, ge=0.0, le=360.0)
    flipped: bool = False
    cut_depth_m: float = Field(default=25.0, gt=0.1, le=500.0)


class AddWallOp(StrictModel):
    op: Literal["add_wall"] = "add_wall"
    entity_id: str | None = None
    layer: str = "A-WALL"
    sheet_id: str | None = None
    storey_index: int = Field(default=0, ge=0)
    start: Point2D
    end: Point2D
    thickness_m: float = Field(gt=0.0)
    height_m: float = Field(default=3.2, gt=0.0)
    bulge: float = 0.0
    is_exterior: bool = True
    assembly_id: str = "masonry_230"
    wall_layers: list[WallLayerSpec] = Field(default_factory=list)


class AddOpeningOp(StrictModel):
    op: Literal["add_opening"] = "add_opening"
    entity_id: str | None = None
    layer: str = "A-DOOR"
    sheet_id: str | None = None
    host_wall_id: str
    opening_kind: OpeningKindLiteral = "door"
    offset_m: float = 0.0
    width_m: float = Field(gt=0.0)
    height_m: float = Field(default=2.1, gt=0.0)
    sill_height_m: float = Field(default=0.0, ge=0.0)
    swing_side: Literal["left", "right"] = "left"
    swing_inward: bool = True
    accessible: bool = True
    is_exit: bool = False
    tag: str = ""


class MoveEntitiesOp(StrictModel):
    op: Literal["move_entities"] = "move_entities"
    entity_ids: list[str] = Field(min_length=1)
    dx: float
    dy: float


class StretchEntitiesOp(StrictModel):
    op: Literal["stretch_entities"] = "stretch_entities"
    entity_ids: list[str] = Field(min_length=1)
    dx: float
    dy: float
    window_min: Point2D | None = None
    window_max: Point2D | None = None
    endpoint_mode: Literal["all", "start", "end", "inside_window"] = "inside_window"

    @model_validator(mode="after")
    def _check_stretch(self) -> "StretchEntitiesOp":
        if not (math.isfinite(self.dx) and math.isfinite(self.dy)):
            raise ValueError("StretchEntitiesOp dx and dy must be finite.")
        if self.window_min is not None:
            self.window_min = _check_point2d(self.window_min, "StretchEntitiesOp.window_min")
        if self.window_max is not None:
            self.window_max = _check_point2d(self.window_max, "StretchEntitiesOp.window_max")
        return self


class RotateEntitiesOp(StrictModel):
    op: Literal["rotate_entities"] = "rotate_entities"
    entity_ids: list[str] = Field(min_length=1)
    pivot: Point2D
    angle_deg: float


class ScaleEntitiesOp(StrictModel):
    op: Literal["scale_entities"] = "scale_entities"
    entity_ids: list[str] = Field(min_length=1)
    pivot: Point2D
    factor: float = Field(gt=0.0)


class MirrorEntitiesOp(StrictModel):
    op: Literal["mirror_entities"] = "mirror_entities"
    entity_ids: list[str] = Field(min_length=1)
    axis_p1: Point2D
    axis_p2: Point2D
    keep_original: bool = True


class OffsetEntityOp(StrictModel):
    op: Literal["offset_entity"] = "offset_entity"
    entity_id: str
    distance_m: float = Field(gt=0.0)
    side_point: Point2D


class FilletEntitiesOp(StrictModel):
    op: Literal["fillet_entities"] = "fillet_entities"
    entity_id_a: str
    entity_id_b: str
    radius_m: float = Field(ge=0.0)


class ChamferEntitiesOp(StrictModel):
    op: Literal["chamfer_entities"] = "chamfer_entities"
    entity_id_a: str
    entity_id_b: str
    distance_a: float = Field(ge=0.0)
    distance_b: float = Field(ge=0.0)


class TrimEntityOp(StrictModel):
    op: Literal["trim_entity"] = "trim_entity"
    target_id: str
    cutting_ids: list[str] = Field(min_length=1)
    pick_point: Point2D


class ExtendEntityOp(StrictModel):
    op: Literal["extend_entity"] = "extend_entity"
    target_id: str
    boundary_ids: list[str] = Field(min_length=1)
    pick_point: Point2D


class CopyEntitiesOp(StrictModel):
    op: Literal["copy_entities"] = "copy_entities"
    entity_ids: list[str] = Field(min_length=1)
    dx: float
    dy: float


class ArrayEntitiesOp(StrictModel):
    op: Literal["array_entities"] = "array_entities"
    entity_ids: list[str] = Field(min_length=1)
    array_kind: Literal["rectangular", "polar"] = "rectangular"
    rows: int = Field(default=1, ge=1, le=200)
    cols: int = Field(default=1, ge=1, le=200)
    row_spacing_m: float = 1.0
    col_spacing_m: float = 1.0
    center: Point2D = (0.0, 0.0)
    count: int = Field(default=4, ge=2, le=360)
    total_angle_deg: float = 360.0


class DeleteEntitiesOp(StrictModel):
    op: Literal["delete_entities"] = "delete_entities"
    entity_ids: list[str] = Field(min_length=1)


class AddConstraintOp(StrictModel):
    op: Literal["add_constraint"] = "add_constraint"
    constraint: CadConstraint


class SolveConstraintsOp(StrictModel):
    op: Literal["solve_constraints"] = "solve_constraints"


class SetLayerOp(StrictModel):
    op: Literal["set_layer"] = "set_layer"
    layer_id: str = Field(min_length=1, max_length=64)
    name: str | None = None
    color_hex: str | None = None
    lineweight_mm: float | None = Field(default=None, ge=0.05, le=2.11)
    frozen: bool | None = None
    locked: bool | None = None


class ParseCommandLineOp(StrictModel):
    op: Literal["parse_command_line"] = "parse_command_line"
    command_line: str = Field(min_length=1)


class AddStructuralGridOp(StrictModel):
    op: Literal["add_structural_grid"] = "add_structural_grid"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "S-GRID"
    sheet_id: str | None = None
    label: str = "A"
    start: Point2D
    end: Point2D
    bubble_radius_m: float = Field(default=0.35, gt=0.0)


class AddStructuralColumnOp(StrictModel):
    op: Literal["add_structural_column"] = "add_structural_column"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "S-COLS"
    sheet_id: str | None = None
    center: Point2D
    width_m: float = Field(default=0.45, gt=0.0)
    depth_m: float = Field(default=0.45, gt=0.0)
    height_m: float = Field(default=3.6, gt=0.0)
    rotation_deg: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    material: str = "concrete"
    catalog_id: str = "str_rcc_column"
    variant_id: str = "RCC-COL-400X400"
    mark: str = ""


class AddStructuralBeamOp(StrictModel):
    op: Literal["add_structural_beam"] = "add_structural_beam"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "S-BEAM"
    sheet_id: str | None = None
    start: Point2D
    end: Point2D
    width_m: float = Field(default=0.30, gt=0.0)
    depth_m: float = Field(default=0.50, gt=0.0)
    elevation_m: float = 3.6
    storey_index: int = Field(default=0, ge=0)
    material: str = "concrete"
    catalog_id: str = "str_rcc_beam"
    variant_id: str = "RCC-BM-300X500"
    mark: str = ""


class AddStructuralSlabOp(StrictModel):
    op: Literal["add_structural_slab"] = "add_structural_slab"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "S-SLAB"
    sheet_id: str | None = None
    polygon_xy: list[Point2D] = Field(min_length=3)
    thickness_m: float = Field(default=0.15, gt=0.0)
    elevation_m: float = 3.6
    storey_index: int = Field(default=0, ge=0)
    catalog_id: str = "str_rcc_slab"
    variant_id: str = "RCC-SLAB-150"
    mark: str = ""


class AddFootingOp(StrictModel):
    op: Literal["add_footing"] = "add_footing"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "S-FNDN"
    sheet_id: str | None = None
    center: Point2D
    width_m: float = Field(default=2.0, gt=0.0)
    length_m: float = Field(default=2.0, gt=0.0)
    thickness_m: float = Field(default=0.5, gt=0.0)
    embedment_m: float = Field(default=1.5, ge=0.0)
    rotation_deg: float = 0.0
    host_column_id: str | None = None
    catalog_id: str = "geo.shallow.pad_footing"
    variant_id: str = "PAD-FLAT-2x2"
    mark: str = ""


class AddMepfDuctRunOp(StrictModel):
    op: Literal["add_mepf_duct_run"] = "add_mepf_duct_run"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "M-DUCT"
    sheet_id: str | None = None
    points: list[Point2D] = Field(min_length=2)
    width_m: float = Field(default=0.6, gt=0.0)
    height_m: float = Field(default=0.3, gt=0.0)
    elevation_m: float = 2.8
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "HVAC-SA"
    catalog_id: str = "mep_hvac_duct_rect"
    variant_id: str = "DUCT-600X300"


class AddMepfPipeRunOp(StrictModel):
    op: Literal["add_mepf_pipe_run"] = "add_mepf_pipe_run"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "P-PIPE"
    sheet_id: str | None = None
    points: list[Point2D] = Field(min_length=2)
    nominal_dia_mm: float = Field(default=100.0, gt=0.0)
    elevation_m: float = 2.6
    slope_pct: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "PLUMB-CW"
    service: Literal["plumbing", "chws", "fire"] = "plumbing"
    catalog_id: str = "mep_plumb_supply_drain_pipe"
    variant_id: str = "CW-PPR-DN100"


class AddMepfCableTrayOp(StrictModel):
    op: Literal["add_mepf_cable_tray"] = "add_mepf_cable_tray"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "E-TRAY"
    sheet_id: str | None = None
    points: list[Point2D] = Field(min_length=2)
    width_m: float = Field(default=0.3, gt=0.0)
    height_m: float = Field(default=0.075, gt=0.0)
    elevation_m: float = 2.9
    storey_index: int = Field(default=0, ge=0)
    system_id: str = "ELEC-LV"
    catalog_id: str = "mep_elec_cable_tray"
    variant_id: str = "TRAY-300X75-PERF"


class AddMepfEquipmentOp(StrictModel):
    op: Literal["add_mepf_equipment"] = "add_mepf_equipment"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "M-EQPM"
    sheet_id: str | None = None
    center: Point2D
    width_m: float = Field(default=2.4, gt=0.0)
    depth_m: float = Field(default=1.2, gt=0.0)
    height_m: float = Field(default=1.8, gt=0.0)
    elevation_m: float = 0.0
    rotation_deg: float = 0.0
    storey_index: int = Field(default=0, ge=0)
    discipline_tag: Literal["hvac", "electrical", "plumbing", "fire"] = "hvac"
    catalog_id: str = "mep_hvac_plant"
    variant_id: str = "AHU-12000CFM"
    tag: str = ""


class AddMepfRiserOp(StrictModel):
    op: Literal["add_mepf_riser"] = "add_mepf_riser"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "M-RISER"
    sheet_id: str | None = None
    center: Point2D
    radius_m: float = Field(default=0.25, gt=0.0)
    bottom_z_m: float = 0.0
    top_z_m: float = 10.8
    system_id: str = "HVAC-SA"
    service: Literal["hvac", "electrical", "plumbing", "fire"] = "hvac"
    catalog_id: str = "mep_hvac_chws_pipe"
    variant_id: str = "CHWS-DN150-INS"
    tag: str = ""


class AddCivilAlignmentOp(StrictModel):
    op: Literal["add_civil_alignment"] = "add_civil_alignment"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "C-ALGN"
    sheet_id: str | None = None
    pis_xy_m: list[Point2D] = Field(min_length=2)
    curve_radii_m: list[float] = Field(default_factory=list)
    spiral_lengths_m: list[float] = Field(default_factory=list)
    carriageway_width_m: float = Field(default=7.5, gt=0.0)
    design_speed_kmh: float = Field(default=80.0, gt=0.0)
    mode: Literal["highway", "rail"] = "highway"
    alignment_name: str = "Civil-CL"


class AddCivilCorridorEdgeOp(StrictModel):
    op: Literal["add_civil_corridor_edge"] = "add_civil_corridor_edge"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "C-CORR"
    sheet_id: str | None = None
    points: list[Point2D] = Field(min_length=2)
    side: Literal["left", "right", "centerline"] = "left"
    offset_m: float = 3.75
    carriageway_width_m: float = Field(default=7.5, gt=0.0)
    elevation_m: float = 0.0
    catalog_id: str = "tr.road.flexible_pavement"
    variant_id: str = "HWY-4LANE-FLEX"


class AddCivilDrainageNodeOp(StrictModel):
    op: Literal["add_civil_drainage_node"] = "add_civil_drainage_node"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "C-DRNG"
    sheet_id: str | None = None
    center: Point2D
    diameter_m: float = Field(default=1.2, gt=0.0)
    ground_elev_m: float = 100.0
    invert_elev_m: float = 98.0
    is_outfall: bool = False
    node_name: str = "MH-1"
    catalog_id: str = "mep_plumb_pump_tank"
    variant_id: str = "MANHOLE-IC-900"


class AddCivilDrainagePipeOp(StrictModel):
    op: Literal["add_civil_drainage_pipe"] = "add_civil_drainage_pipe"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "C-PIPE"
    sheet_id: str | None = None
    start: Point2D
    end: Point2D
    diameter_mm: float = Field(default=450.0, gt=0.0)
    start_invert_m: float = 98.5
    end_invert_m: float = 98.0
    from_node: str = ""
    to_node: str = ""
    catalog_id: str = "mep_plumb_supply_drain_pipe"
    variant_id: str = "SAN-UPVC-DN160-1PCT"


class AddCivilRetainingWallOp(StrictModel):
    op: Literal["add_civil_retaining_wall"] = "add_civil_retaining_wall"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "C-WALL"
    sheet_id: str | None = None
    start: Point2D
    end: Point2D
    height_m: float = Field(default=4.5, gt=0.0)
    stem_thickness_m: float = Field(default=0.45, gt=0.0)
    base_width_m: float = Field(default=2.8, gt=0.0)
    catalog_id: str = "geo.retaining.wall"
    variant_id: str = "CANT-H4.5M"


class AddCivilBoreholeOp(StrictModel):
    op: Literal["add_civil_borehole"] = "add_civil_borehole"
    entity_id: str | None = None
    element_uid: str | None = None
    layer: str = "G-BORE"
    sheet_id: str | None = None
    position: Point2D
    borehole_id: str = "BH-1"
    depth_m: float = Field(default=15.0, gt=0.0)
    water_table_m: float | None = None
    soil_sbc_kpa: float | None = Field(default=None, gt=0.0)
    strata_summary: str = ""
    catalog_id: str = "geo.soil.stratum"
    variant_id: str = "CLAY-3M"


CadCommandOp = Annotated[
    Union[
        AddLineOp,
        AddPolylineOp,
        AddArcOp,
        AddCircleOp,
        AddEllipseOp,
        AddBSplineOp,
        AddHatchOp,
        AddTextOp,
        AddBlockInsertOp,
        AddDimensionOp,
        AddLeaderOp,
        AddRevisionCloudOp,
        AddDetailCalloutOp,
        AddSectionCutMarkerOp,
        AddWallOp,
        AddOpeningOp,
        AddStructuralGridOp,
        AddStructuralColumnOp,
        AddStructuralBeamOp,
        AddStructuralSlabOp,
        AddFootingOp,
        AddMepfDuctRunOp,
        AddMepfPipeRunOp,
        AddMepfCableTrayOp,
        AddMepfEquipmentOp,
        AddMepfRiserOp,
        AddCivilAlignmentOp,
        AddCivilCorridorEdgeOp,
        AddCivilDrainageNodeOp,
        AddCivilDrainagePipeOp,
        AddCivilRetainingWallOp,
        AddCivilBoreholeOp,
        MoveEntitiesOp,
        StretchEntitiesOp,
        RotateEntitiesOp,
        ScaleEntitiesOp,
        MirrorEntitiesOp,
        OffsetEntityOp,
        FilletEntitiesOp,
        ChamferEntitiesOp,
        TrimEntityOp,
        ExtendEntityOp,
        CopyEntitiesOp,
        ArrayEntitiesOp,
        DeleteEntitiesOp,
        AddConstraintOp,
        SolveConstraintsOp,
        SetLayerOp,
        ParseCommandLineOp,
    ],
    Field(discriminator="op"),
]


ToolEnvelopeOpLiteral = Literal[
    "add_line",
    "add_polyline",
    "add_arc",
    "add_circle",
    "add_ellipse",
    "add_bspline",
    "add_hatch",
    "add_text",
    "add_block_insert",
    "add_dimension",
    "add_leader",
    "add_revision_cloud",
    "add_detail_callout",
    "add_section_cut_marker",
    "add_wall",
    "add_opening",
    "move_entities",
    "stretch_entities",
    "rotate_entities",
    "scale_entities",
    "mirror_entities",
    "offset_entity",
    "fillet_entities",
    "delete_entities",
    "add_constraint",
    "solve_constraints",
    "parse_command_line",
]


class CadToolOpEnvelope(StrictModel):
    """Flat, union-free command envelope for Gemini structured output losslessness (F1)."""

    op: ToolEnvelopeOpLiteral
    entity_id: str | None = None
    entity_ids: list[str] | None = None
    layer: str | None = None
    sheet_id: str | None = None
    x1: float | None = None
    y1: float | None = None
    x2: float | None = None
    y2: float | None = None
    cx: float | None = None
    cy: float | None = None
    radius_m: float | None = None
    start_deg: float | None = None
    end_deg: float | None = None
    points_xy: list[Point2D] | None = None
    bulges: list[float] | None = None
    closed: bool | None = None
    thickness_m: float | None = None
    height_m: float | None = None
    width_m: float | None = None
    offset_m: float | None = None
    bulge: float | None = None
    storey_index: int | None = None
    is_exterior: bool | None = None
    host_wall_id: str | None = None
    opening_kind: str | None = None
    dim_kind: str | None = None
    text: str | None = None
    block_name: str | None = None
    dx: float | None = None
    dy: float | None = None
    window_min: Point2D | None = None
    window_max: Point2D | None = None
    endpoint_mode: Literal["all", "start", "end", "inside_window"] | None = None
    angle_deg: float | None = None
    factor: float | None = None
    distance_m: float | None = None
    constraint_kind: str | None = None
    target_value: float | None = None
    command_lines: list[str] | None = None


# ---------------------------------------------------------------------------
# Strict 2D Sheet & Geometry Verifier
# ---------------------------------------------------------------------------
def verify_cad_sheet_geometry(doc: CadDocumentV1 | dict[str, Any]) -> dict[str, Any]:
    """Verify finite coordinates, positive wall dimensions, valid opening hosts,
    non-degenerate dimensions/entities, and valid ISO sheet bounds.
    """
    errors: list[str] = []
    warnings: list[str] = []

    try:
        parsed = doc if isinstance(doc, CadDocumentV1) else CadDocumentV1.model_validate(doc)
    except Exception as exc:
        return {
            "passed": False,
            "errors": [f"Invalid CadDocumentV1 schema: {exc}"],
            "warnings": [],
            "checks": {
                "finite_coordinates": False,
                "walls": False,
                "openings": False,
                "dimensions": False,
                "sheets": False,
                "entities": False,
            },
            "entity_count": 0,
            "wall_count": 0,
            "opening_count": 0,
            "sheet_count": 0,
        }

    # Check finite coordinates on raw dump
    finite_ok = True
    try:
        _validate_finite_nested(parsed.model_dump(), "doc")
    except ValueError as exc:
        finite_ok = False
        errors.append(str(exc))

    seen_ids: set[str] = set()
    entities_ok = True
    dimensions_ok = True
    for ent in parsed.entities:
        if ent.entity_id in seen_ids:
            entities_ok = False
            errors.append(f"Duplicate entity_id '{ent.entity_id}'.")
        seen_ids.add(ent.entity_id)

        if isinstance(ent, Line2D):
            length = math.hypot(ent.end[0] - ent.start[0], ent.end[1] - ent.start[1])
            if length <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"Line2D '{ent.entity_id}' has zero length ({length:.2e} m).")
        elif isinstance(ent, (Arc2D, Circle2D, DetailCallout2D)):
            if ent.radius_m <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"{ent.kind} '{ent.entity_id}' radius_m must be > {LINEAR_TOL_M}.")
        elif isinstance(ent, Polyline2D):
            total_len = sum(
                math.hypot(
                    ent.vertices[i + 1].x - ent.vertices[i].x,
                    ent.vertices[i + 1].y - ent.vertices[i].y,
                )
                for i in range(len(ent.vertices) - 1)
            )
            if total_len <= LINEAR_TOL_M and not any(abs(v.bulge) > 1e-6 for v in ent.vertices):
                entities_ok = False
                errors.append(f"Polyline2D '{ent.entity_id}' has degenerate zero length.")
        elif isinstance(ent, Hatch2D):
            # Signed shoelace area check
            loop = ent.outer_loop
            area2 = sum(
                loop[i][0] * loop[(i + 1) % len(loop)][1] - loop[(i + 1) % len(loop)][0] * loop[i][1]
                for i in range(len(loop))
            )
            if abs(area2) * 0.5 <= LINEAR_TOL_M * LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"Hatch2D '{ent.entity_id}' has degenerate outer_loop area.")
        elif isinstance(ent, Dimension2D):
            if ent.dim_kind in ("linear", "aligned"):
                d = math.hypot(ent.p2[0] - ent.p1[0], ent.p2[1] - ent.p1[1])
                if d <= LINEAR_TOL_M:
                    dimensions_ok = False
                    errors.append(f"Dimension2D '{ent.entity_id}' has degenerate zero span.")
            elif ent.dim_kind == "angular":
                if ent.p3 is None:
                    dimensions_ok = False
                    errors.append(f"Angular Dimension2D '{ent.entity_id}' requires p3 vertex.")
                else:
                    d1 = math.hypot(ent.p1[0] - ent.p2[0], ent.p1[1] - ent.p2[1])
                    d2 = math.hypot(ent.p3[0] - ent.p2[0], ent.p3[1] - ent.p2[1])
                    if d1 <= LINEAR_TOL_M or d2 <= LINEAR_TOL_M:
                        dimensions_ok = False
                        errors.append(f"Angular Dimension2D '{ent.entity_id}' has degenerate ray.")
            elif ent.dim_kind in ("radial", "diameter"):
                d = math.hypot(ent.p2[0] - ent.p1[0], ent.p2[1] - ent.p1[1])
                if d <= LINEAR_TOL_M:
                    dimensions_ok = False
                    errors.append(f"{ent.dim_kind} Dimension2D '{ent.entity_id}' has zero radius.")
        elif isinstance(ent, SectionCutMarker2D):
            if math.hypot(ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]) <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"SectionCutMarker2D '{ent.entity_id}' has zero length.")
        elif isinstance(ent, (StructuralGrid2D, StructuralBeam2D, CivilDrainagePipe2D, CivilRetainingWall2D)):
            if math.hypot(ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]) <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"{ent.kind} '{ent.entity_id}' has zero span.")
        elif isinstance(ent, (MepfDuctRun2D, MepfPipeRun2D, MepfCableTray2D, CivilCorridorEdge2D)):
            total_len = sum(
                math.hypot(ent.points[i + 1][0] - ent.points[i][0], ent.points[i + 1][1] - ent.points[i][1])
                for i in range(len(ent.points) - 1)
            )
            if total_len <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"{ent.kind} '{ent.entity_id}' has zero length.")
        elif isinstance(ent, StructuralSlab2D):
            poly = ent.polygon_xy
            area2 = sum(
                poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                for i in range(len(poly))
            )
            if abs(area2) * 0.5 <= LINEAR_TOL_M * LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"StructuralSlab2D '{ent.entity_id}' has degenerate polygon area.")
        elif isinstance(ent, CivilAlignment2D):
            total_len = sum(
                math.hypot(ent.pis_xy_m[i + 1][0] - ent.pis_xy_m[i][0], ent.pis_xy_m[i + 1][1] - ent.pis_xy_m[i][1])
                for i in range(len(ent.pis_xy_m) - 1)
            )
            if total_len <= LINEAR_TOL_M:
                entities_ok = False
                errors.append(f"CivilAlignment2D '{ent.entity_id}' has zero length.")

    walls_ok = True
    wall_lengths: dict[str, float] = {}
    for w in parsed.walls:
        if w.entity_id in seen_ids:
            walls_ok = False
            errors.append(f"Duplicate wall entity_id '{w.entity_id}'.")
        seen_ids.add(w.entity_id)
        chord_len = math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1])
        if chord_len <= 1e-4:
            walls_ok = False
            errors.append(f"Wall2D '{w.entity_id}' has degenerate length ({chord_len:.6f} m).")
        if w.thickness_m <= 0.0 or w.height_m <= 0.0:
            walls_ok = False
            errors.append(f"Wall2D '{w.entity_id}' must have positive thickness_m and height_m.")
        if abs(w.bulge) > 1e-12 and chord_len > 1e-4:
            theta = 4.0 * math.atan(abs(w.bulge))
            radius = chord_len / (2.0 * abs(math.sin(theta * 0.5)))
            arc_len = radius * theta
        else:
            arc_len = chord_len
        wall_lengths[w.entity_id] = arc_len
        if w.wall_layers:
            layer_sum = sum(ly.thickness_m for ly in w.wall_layers)
            if abs(layer_sum - w.thickness_m) > 5e-3:
                warnings.append(
                    f"Wall2D '{w.entity_id}' wall_layers thickness sum ({layer_sum:.3f} m) differs from thickness_m ({w.thickness_m:.3f} m)."
                )

    openings_ok = True
    for op in parsed.openings:
        if op.entity_id in seen_ids:
            openings_ok = False
            errors.append(f"Duplicate opening entity_id '{op.entity_id}'.")
        seen_ids.add(op.entity_id)
        if op.host_wall_id not in wall_lengths:
            openings_ok = False
            errors.append(f"Opening2D '{op.entity_id}' references missing host_wall_id '{op.host_wall_id}'.")
            continue
        wlen = wall_lengths[op.host_wall_id]
        if op.width_m > wlen + 1e-3:
            openings_ok = False
            errors.append(
                f"Opening2D '{op.entity_id}' width ({op.width_m:.3f} m) exceeds host wall '{op.host_wall_id}' length ({wlen:.3f} m)."
            )
            continue
        if op.offset_reference == "start":
            if op.offset_m - 0.5 * op.width_m < -1e-3 or op.offset_m + 0.5 * op.width_m > wlen + 1e-3:
                openings_ok = False
                errors.append(
                    f"Opening2D '{op.entity_id}' (offset_m={op.offset_m:.3f}, width={op.width_m:.3f}) falls outside host wall '{op.host_wall_id}' [0, {wlen:.3f}]."
                )
        else:
            if abs(op.offset_m) + 0.5 * op.width_m > 0.5 * wlen + 1e-3:
                openings_ok = False
                errors.append(
                    f"Opening2D '{op.entity_id}' (offset_m={op.offset_m:.3f}, width={op.width_m:.3f}) falls outside host wall '{op.host_wall_id}' [-{0.5 * wlen:.3f}, {0.5 * wlen:.3f}]."
                )

    sheets_ok = True
    if not parsed.sheets:
        sheets_ok = False
        errors.append("Document must define at least one CadSheetSpec.")
    sheet_ids: set[str] = set()
    for sh in parsed.sheets:
        if sh.sheet_id in sheet_ids:
            sheets_ok = False
            errors.append(f"Duplicate sheet_id '{sh.sheet_id}'.")
        sheet_ids.add(sh.sheet_id)
        if sh.viewport_bounds is not None:
            xmin, ymin, xmax, ymax = sh.viewport_bounds
            if xmax <= xmin or ymax <= ymin:
                sheets_ok = False
                errors.append(f"Sheet '{sh.sheet_id}' has invalid viewport_bounds {sh.viewport_bounds}.")
    if parsed.active_sheet_id and sheet_ids and parsed.active_sheet_id not in sheet_ids:
        warnings.append(f"active_sheet_id '{parsed.active_sheet_id}' not found in document.sheets.")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checks": {
            "finite_coordinates": finite_ok,
            "walls": walls_ok,
            "openings": openings_ok,
            "dimensions": dimensions_ok,
            "sheets": sheets_ok,
            "entities": entities_ok,
        },
        "entity_count": len(parsed.entities),
        "wall_count": len(parsed.walls),
        "opening_count": len(parsed.openings),
        "sheet_count": len(parsed.sheets),
    }


class AmbientFinding(StrictModel):
    """Non-destructive proactive 2D CAD finding emitted by background checks."""

    finding_id: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=64)
    severity: Literal["INFO", "WARNING", "BLOCKER"] = "WARNING"
    title: str = Field(min_length=1, max_length=255)
    plain_english_reason: str = Field(min_length=1, max_length=2000)
    affected_entity_ids: list[str] = Field(default_factory=list)
    repairable: bool = False
    dismissed: bool = False
    repair_preview_id: str | None = Field(default=None, max_length=128)
    location_xy: Point2D | None = None

    @model_validator(mode="after")
    def _check_loc(self) -> "AmbientFinding":
        if self.location_xy is not None:
            self.location_xy = _check_point2d(self.location_xy, "AmbientFinding.location_xy")
        return self


class RepairPreview(StrictModel):
    """Non-destructive repair patch preview linked to an ambient 2D CAD finding."""

    preview_id: str = Field(min_length=1, max_length=128)
    finding_id: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=64)
    title: str = Field(default="", max_length=255)
    reason: str = Field(min_length=1, max_length=2000)
    effects: list[str] = Field(default_factory=list)
    affected_ids: list[str] = Field(default_factory=list)
    before_ops: list[dict[str, Any]] = Field(default_factory=list)
    after_ops: list[dict[str, Any]] = Field(default_factory=list)
    before_doc: dict[str, Any] | None = None
    after_doc: dict[str, Any] | None = None
    applied: bool = False

    @field_validator("before_ops", "after_ops", mode="after")
    @classmethod
    def _check_ops_finite(cls, v: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return _validate_finite_nested(v, "RepairPreview.ops")

    @field_validator("before_doc", "after_doc", mode="after")
    @classmethod
    def _check_doc_finite(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        return _validate_finite_nested(v, "RepairPreview.doc")


class AmbientBackgroundCheckResult(StrictModel):
    """Outcome of a bounded, non-destructive background 2D CAD geometry check."""

    enabled: bool = True
    findings: list[AmbientFinding] = Field(default_factory=list)
    previews: list[RepairPreview] = Field(default_factory=list)
    paused: bool = False
    pause_reason: str | None = None
    duration_ms: float = Field(default=0.0, ge=0.0)
    segment_count: int = Field(default=0, ge=0)
    checked_at: str = ""

    @model_validator(mode="after")
    def _check_duration(self) -> "AmbientBackgroundCheckResult":
        if not math.isfinite(self.duration_ms):
            raise ValueError("AmbientBackgroundCheckResult.duration_ms must be finite.")
        return self


class SectionPlaneSpec(StrictModel):
    """Multi-named, oblique, or curved-path section plane specification for 3D-to-2D slicing."""

    section_id: str = Field(default="sec-A-A", min_length=1, max_length=64)
    section_label: str = Field(default="A-A", min_length=1, max_length=32)
    sheet_id: str | None = Field(default=None, max_length=128)
    origin_xyz_m: Point3D = (0.0, 0.0, 0.0)
    azimuth_deg: float = Field(default=0.0, ge=0.0, le=360.0)
    pitch_deg: float = Field(default=90.0, ge=5.0, le=175.0)
    normal_3d: Point3D | None = None
    flipped: bool = False
    cut_depth_m: float = Field(default=25.0, gt=0.1, le=500.0)
    slice_thickness_m: float = Field(default=0.25, gt=0.01, le=10.0)
    path_points_xy: list[Point2D] = Field(default_factory=list)
    is_curved: bool = False
    spline_degree: int = Field(default=3, ge=1, le=5)
    scale_label: str = "1:100"

    @model_validator(mode="after")
    def _check_section_plane(self) -> "SectionPlaneSpec":
        for idx, val in enumerate(self.origin_xyz_m):
            if not math.isfinite(val):
                raise ValueError(f"SectionPlaneSpec.origin_xyz_m[{idx}] must be finite.")
        if self.normal_3d is not None:
            nx, ny, nz = self.normal_3d
            if not (math.isfinite(nx) and math.isfinite(ny) and math.isfinite(nz)):
                raise ValueError("SectionPlaneSpec.normal_3d must contain finite floats.")
            if math.sqrt(nx * nx + ny * ny + nz * nz) <= LINEAR_TOL_M:
                raise ValueError("SectionPlaneSpec.normal_3d must be non-zero.")
        self.path_points_xy = [
            _check_point2d(p, f"SectionPlaneSpec.path_points_xy[{i}]")
            for i, p in enumerate(self.path_points_xy)
        ]
        if not (math.isfinite(self.azimuth_deg) and math.isfinite(self.pitch_deg) and math.isfinite(self.cut_depth_m) and math.isfinite(self.slice_thickness_m)):
            raise ValueError("SectionPlaneSpec numeric fields must be finite.")
        return self


class SectionSliceResult(StrictModel):
    """Deterministic 2D cut-loop, silhouette, datum, and marker output of a 3D section slice."""

    section_id: str = Field(min_length=1, max_length=64)
    section_label: str = Field(min_length=1, max_length=32)
    sheet_id: str = Field(min_length=1, max_length=128)
    plane: SectionPlaneSpec
    marker: SectionCutMarker2D | None = None
    cut_hatches: list[Hatch2D] = Field(default_factory=list)
    cut_polylines: list[Polyline2D] = Field(default_factory=list)
    silhouette_lines: list[Line2D] = Field(default_factory=list)
    curved_splines: list[BSpline2D] = Field(default_factory=list)
    datum_texts: list[Text2D] = Field(default_factory=list)
    sliced_component_ids: list[str] = Field(default_factory=list)
    total_cut_area_m2: float = Field(default=0.0, ge=0.0)
    unfolded_length_m: float = Field(default=0.0, ge=0.0)
    bounds_2d: tuple[float, float, float, float] | None = None
