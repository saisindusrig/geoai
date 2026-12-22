/**
 * Universal 2D CAD Document Kernel (Client-Side Mirror of backend/app/services/cad_kernel).
 *
 * Implements exact IEEE-754 float64 SI-metre geometry & bulge math, OSNAP,
 * Ortho/Polar tracking, injection-free AutoCAD/CADCraft command-line alias parsing,
 * CTB plot-style pen resolution, 2D code checks (ADA / Egress), and optimistic
 * preview state with dirty tracking and ghost proposal overlays.
 */

export const LINEAR_TOL_M = 1e-6;
export const ANGLE_TOL_RAD = 1e-9;
export const ADA_TURNING_RADIUS_M = 0.75; // 1500 mm diameter turning circle

export type CoordSystem = "y_up" | "y_down";
export type PaperSize = "A0" | "A1" | "A2" | "A3" | "A4";
export type Orientation = "landscape" | "portrait";
export type ViewKind = "plan" | "section" | "elevation" | "detail" | "sheet_set";
export type CDEState = "WIP" | "Shared" | "Submitted" | "Published" | "Archived";
export type DimensionKind = "aligned" | "linear" | "angular" | "radius" | "radial" | "diameter";
export type OpeningKind = "door" | "window" | "opening";
export type ConstraintKind =
  | "coincident"
  | "horizontal"
  | "vertical"
  | "parallel"
  | "perpendicular"
  | "distance"
  | "angle"
  | "radius"
  | "equal_length"
  | "tangent"
  | "fix";

export type Point2D = [number, number];

export interface PolyVertex2D {
  x: number;
  y: number;
  bulge?: number;
}

export interface LayerDef {
  id: string;
  name: string;
  aci_color?: number;
  color_hex?: string;
  linetype?: string;
  lineweight_mm?: number;
  frozen?: boolean;
  locked?: boolean;
  plottable?: boolean;
}

export interface WallLayerSpec {
  name: string;
  thickness_m: number;
  priority: number;
  material_family?: string;
  wraps_at_openings?: boolean;
}

export interface EntityBase {
  entity_id: string;
  dxf_handle?: string | null;
  kind: string;
  layer: string;
  sheet_id?: string | null;
  color_hex?: string | null;
  linetype?: string | null;
  lineweight_mm?: number | null;
  annotative_scales?: string[];
  xdata?: Record<string, unknown>;
}

export interface Line2D extends EntityBase {
  kind: "line";
  start: Point2D;
  end: Point2D;
}

export interface Arc2D extends EntityBase {
  kind: "arc";
  center: Point2D;
  radius_m: number;
  start_deg: number;
  end_deg: number;
}

export interface Circle2D extends EntityBase {
  kind: "circle";
  center: Point2D;
  radius_m: number;
}

export interface Ellipse2D extends EntityBase {
  kind: "ellipse";
  center: Point2D;
  major_axis: Point2D;
  ratio: number;
  start_param?: number;
  end_param?: number;
}

export interface Polyline2D extends EntityBase {
  kind: "polyline";
  vertices: PolyVertex2D[];
  closed?: boolean;
}

export interface BSpline2D extends EntityBase {
  kind: "bspline";
  control_points: Point2D[];
  degree?: number;
  knots?: number[] | null;
  weights?: number[] | null;
  closed?: boolean;
}

export interface Hatch2D extends EntityBase {
  kind: "hatch";
  pattern?: string;
  scale?: number;
  angle_deg?: number;
  outer_loop: Point2D[];
  islands?: Point2D[][];
  associated_entity_ids?: string[];
}

export interface Text2D extends EntityBase {
  kind: "text";
  position: Point2D;
  text: string;
  height_m?: number;
  rotation_deg?: number;
  anchor?: "start" | "middle" | "end";
}

export interface MText2D extends EntityBase {
  kind: "mtext";
  position: Point2D;
  text: string;
  height_m?: number;
  width_m?: number;
  rotation_deg?: number;
  anchor?: "start" | "middle" | "end";
}

export interface BlockInsert extends EntityBase {
  kind: "block_insert";
  block_name: string;
  insert: Point2D;
  scale_x?: number;
  scale_y?: number;
  rotation_deg?: number;
  attributes?: Record<string, string>;
}

export interface Dimension2D extends EntityBase {
  kind: "dimension";
  dim_kind: DimensionKind;
  p1: Point2D;
  p2: Point2D;
  p3?: Point2D | null;
  offset_m?: number;
  arrow_style?: string;
  override_text?: string | null;
  measured_value?: number | null;
  label_text?: string | null;
  associated_entity_ids?: string[];
}

export interface Leader2D extends EntityBase {
  kind: "leader";
  points: Point2D[];
  text: string;
  arrow_style?: string;
}

export interface RevisionCloud2D extends EntityBase {
  kind: "revision_cloud";
  vertices: Point2D[];
  arc_chord_m?: number;
  revision_tag?: string;
}

export interface DetailCallout2D extends EntityBase {
  kind: "detail_callout";
  center: Point2D;
  radius_m: number;
  callout_id: string;
  target_sheet_id?: string | null;
  target_scale?: string;
}

export interface SectionCutMarker2D extends EntityBase {
  kind: "section_cut_marker";
  start: Point2D;
  end: Point2D;
  section_label: string;
  view_direction?: "left" | "right";
}

export interface UnderlayRef2D extends EntityBase {
  kind: "underlay";
  underlay_id: string;
  source_kind: "pdf" | "image" | "dxf";
  source_ref: string;
  origin_xy?: Point2D;
  scale?: number;
  rotation_deg?: number;
  opacity?: number;
  calibration_pts_src?: Point2D[];
  calibration_pts_dst?: Point2D[];
  clip_polygon?: Point2D[] | null;
}

export type CadEntity =
  | Line2D
  | Arc2D
  | Circle2D
  | Ellipse2D
  | Polyline2D
  | BSpline2D
  | Hatch2D
  | Text2D
  | MText2D
  | BlockInsert
  | Dimension2D
  | Leader2D
  | RevisionCloud2D
  | DetailCallout2D
  | SectionCutMarker2D
  | UnderlayRef2D;

export interface Wall2D extends EntityBase {
  kind: "wall";
  start: Point2D;
  end: Point2D;
  thickness_m: number;
  height_m?: number;
  bulge?: number;
  storey_id?: string;
  storey_index?: number;
  is_exterior?: boolean;
  material?: string;
  assembly_id?: string;
  wall_layers?: WallLayerSpec[];
}

export interface Opening2D extends EntityBase {
  kind: "opening";
  opening_kind: OpeningKind;
  host_wall_id: string;
  offset_m: number;
  offset_reference?: "midpoint" | "start";
  width_m: number;
  height_m?: number;
  sill_height_m?: number;
  swing_side?: "left" | "right";
  swing_inward?: boolean;
  accessible?: boolean;
  is_exit?: boolean;
  tag?: string;
}

export interface RoomZone2D extends EntityBase {
  kind: "room";
  room_id: string;
  name: string;
  zone_type?: string;
  storey_id?: string;
  storey_index?: number;
  polygon_xy: Point2D[];
  area_m2: number;
  perimeter_m: number;
  tag?: string;
  wall_ids?: string[];
  ada_turning_circle_ok?: boolean | null;
  ada_circle_center?: Point2D | null;
}

export interface CadConstraint {
  constraint_id: string;
  kind: ConstraintKind;
  entity_ids: string[];
  anchor_indices?: number[];
  target_value?: number | null;
  active?: boolean;
}

export interface CadSheetSpec {
  sheet_id: string;
  title: string;
  view_kind?: ViewKind;
  storey_index?: number;
  paper_size: PaperSize;
  orientation?: Orientation;
  scale_label: string;
  plot_style?: string;
  frozen?: boolean;
  viewport_bounds?: [number, number, number, number] | null;
  title_block?: Record<string, unknown>;
  suitability_code?: string;
  cde_state?: CDEState;
  readiness_state?: string;
}

export interface CadXrefSpec {
  xref_id: string;
  mode: "overlay" | "attach" | "bind";
  source_kind: string;
  source_ref_id: string;
  pinned_sha256: string;
  offset_xy?: Point2D;
  rotation_deg?: number;
  scale?: number;
  layer_overrides?: Record<string, unknown>;
}

export interface PlotStyleEntry {
  aci_color: number;
  plot_color_hex: string;
  lineweight_mm?: number | null;
  screening_pct?: number;
}

export interface PlotStyleTableV1 {
  table_id: string;
  name: string;
  description?: string;
  default_screening_pct?: number;
  entries: Record<number, PlotStyleEntry>;
}

export interface BlockDef {
  name: string;
  base_point?: Point2D;
  entities?: Record<string, unknown>[];
  attdefs?: Record<string, unknown>[];
}

export interface CadDocumentV1 {
  schema_version: "cad2d/1";
  units: "m";
  coord_system: CoordSystem;
  linear_tol_m?: number;
  active_sheet_id?: string;
  plot_style_table?: string;
  layers: LayerDef[];
  blocks?: BlockDef[];
  entities: CadEntity[];
  walls?: Wall2D[];
  openings?: Opening2D[];
  rooms?: RoomZone2D[];
  constraints?: CadConstraint[];
  sheets?: CadSheetSpec[];
  xrefs?: CadXrefSpec[];
  underlays?: UnderlayRef2D[];
  plot_styles?: Record<string, PlotStyleTableV1>;
  metadata?: Record<string, unknown>;
}

export type CadCommandOp =
  | { op: "add_line"; entity_id?: string; layer?: string; sheet_id?: string; start: Point2D; end: Point2D }
  | { op: "add_polyline"; entity_id?: string; layer?: string; sheet_id?: string; vertices: PolyVertex2D[]; closed?: boolean }
  | { op: "add_arc"; entity_id?: string; layer?: string; sheet_id?: string; center: Point2D; radius_m: number; start_deg: number; end_deg: number }
  | { op: "add_circle"; entity_id?: string; layer?: string; sheet_id?: string; center: Point2D; radius_m: number }
  | { op: "add_ellipse"; entity_id?: string; layer?: string; sheet_id?: string; center: Point2D; major_axis: Point2D; ratio: number; start_param?: number; end_param?: number }
  | { op: "add_bspline"; entity_id?: string; layer?: string; sheet_id?: string; control_points: Point2D[]; degree?: number }
  | { op: "add_hatch"; entity_id?: string; layer?: string; sheet_id?: string; pattern?: string; scale?: number; angle_deg?: number; outer_loop: Point2D[]; islands?: Point2D[][] }
  | { op: "add_text"; entity_id?: string; layer?: string; sheet_id?: string; position: Point2D; text: string; height_m?: number; rotation_deg?: number; multiline?: boolean; annotative_scales?: string[] }
  | { op: "add_block_insert"; entity_id?: string; layer?: string; sheet_id?: string; block_name: string; insert: Point2D; scale_x?: number; scale_y?: number; rotation_deg?: number; attributes?: Record<string, string> }
  | { op: "add_dimension"; entity_id?: string; layer?: string; sheet_id?: string; dim_kind: DimensionKind; p1: Point2D; p2: Point2D; p3?: Point2D | null; offset_m?: number; arrow_style?: string; override_text?: string | null; associated_entity_ids?: string[] }
  | { op: "add_leader"; entity_id?: string; layer?: string; sheet_id?: string; points: Point2D[]; text: string }
  | { op: "add_revision_cloud"; entity_id?: string; layer?: string; sheet_id?: string; vertices: Point2D[]; arc_chord_m?: number; revision_tag?: string }
  | { op: "add_detail_callout"; entity_id?: string; layer?: string; sheet_id?: string; center: Point2D; radius_m: number; callout_id: string; target_sheet_id?: string; target_scale?: string }
  | { op: "add_section_cut_marker"; entity_id?: string; layer?: string; sheet_id?: string; start: Point2D; end: Point2D; section_label: string; view_direction?: "left" | "right" }
  | { op: "add_wall"; entity_id?: string; layer?: string; sheet_id?: string; storey_index?: number; start: Point2D; end: Point2D; thickness_m: number; height_m?: number; bulge?: number; is_exterior?: boolean; assembly_id?: string; wall_layers?: WallLayerSpec[] }
  | { op: "add_opening"; entity_id?: string; layer?: string; sheet_id?: string; host_wall_id: string; opening_kind: OpeningKind; offset_m: number; width_m: number; height_m?: number; sill_height_m?: number; swing_side?: "left" | "right"; swing_inward?: boolean; accessible?: boolean }
  | { op: "move_entities"; entity_ids: string[]; dx: number; dy: number }
  | { op: "rotate_entities"; entity_ids: string[]; pivot: Point2D; angle_deg: number }
  | { op: "scale_entities"; entity_ids: string[]; pivot: Point2D; factor: number }
  | { op: "mirror_entities"; entity_ids: string[]; axis_p1: Point2D; axis_p2: Point2D; keep_original?: boolean }
  | { op: "offset_entity"; entity_id: string; distance_m: number; side_point: Point2D }
  | { op: "fillet_entities"; entity_id_a: string; entity_id_b: string; radius_m: number }
  | { op: "chamfer_entities"; entity_id_a: string; entity_id_b: string; distance_a: number; distance_b?: number }
  | { op: "trim_entity"; target_id: string; cutting_ids: string[]; pick_point: Point2D }
  | { op: "extend_entity"; target_id: string; boundary_ids: string[]; pick_point: Point2D }
  | { op: "array_entities"; entity_ids: string[]; array_kind: "rectangular" | "polar"; rows?: number; cols?: number; row_spacing_m?: number; col_spacing_m?: number; center?: Point2D; count?: number; total_angle_deg?: number }
  | { op: "set_layer"; layer_id: string; name?: string; color_hex?: string | null; lineweight_mm?: number | null; frozen?: boolean; locked?: boolean }
  | { op: "delete_entities"; entity_ids: string[] }
  | { op: "add_constraint"; constraint: CadConstraint }
  | { op: "solve_constraints" }
  | { op: "parse_command_line"; command_line: string };

export interface CadToolOpEnvelope {
  op: CadCommandOp["op"];
  entity_id?: string;
  entity_ids?: string[];
  layer?: string;
  sheet_id?: string;
  x1?: number;
  y1?: number;
  x2?: number;
  y2?: number;
  cx?: number;
  cy?: number;
  radius_m?: number;
  start_deg?: number;
  end_deg?: number;
  points_xy?: Point2D[];
  bulges?: number[];
  closed?: boolean;
  thickness_m?: number;
  height_m?: number;
  width_m?: number;
  offset_m?: number;
  bulge?: number;
  storey_index?: number;
  is_exterior?: boolean;
  host_wall_id?: string;
  opening_kind?: string;
  dim_kind?: string;
  text?: string;
  block_name?: string;
  dx?: number;
  dy?: number;
  angle_deg?: number;
  factor?: number;
  distance_m?: number;
  constraint_kind?: string;
  target_value?: number;
  command_lines?: string[];
}

export function newEntityId(prefix = "ent"): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 10)}`;
  }
  return `${prefix}_${Math.random().toString(36).slice(2, 12)}`;
}

export function defaultIso13567Layers(): LayerDef[] {
  return [
    { id: "0", name: "Default", aci_color: 7, color_hex: "#0f172a", linetype: "CONTINUOUS", lineweight_mm: 0.25, frozen: false, locked: false, plottable: true },
    { id: "A-WALL", name: "Exterior Walls", aci_color: 7, color_hex: "#1e293b", linetype: "CONTINUOUS", lineweight_mm: 0.50, frozen: false, locked: false, plottable: true },
    { id: "A-WALL-INTR", name: "Interior Partitions", aci_color: 8, color_hex: "#475569", linetype: "CONTINUOUS", lineweight_mm: 0.35, frozen: false, locked: false, plottable: true },
    { id: "A-WALL-PATT", name: "Wall Hatch & Fills", aci_color: 8, color_hex: "#64748b", linetype: "CONTINUOUS", lineweight_mm: 0.13, frozen: false, locked: false, plottable: true },
    { id: "A-DOOR", name: "Doors & Swings", aci_color: 2, color_hex: "#d97706", linetype: "CONTINUOUS", lineweight_mm: 0.25, frozen: false, locked: false, plottable: true },
    { id: "A-GLAZ", name: "Windows & Glazing", aci_color: 4, color_hex: "#0284c7", linetype: "CONTINUOUS", lineweight_mm: 0.25, frozen: false, locked: false, plottable: true },
    { id: "A-AREA-IDEN", name: "Rooms & Area Zones", aci_color: 3, color_hex: "#16a34a", linetype: "CONTINUOUS", lineweight_mm: 0.18, frozen: false, locked: false, plottable: true },
    { id: "A-DIMS", name: "Dimensions", aci_color: 1, color_hex: "#dc2626", linetype: "CONTINUOUS", lineweight_mm: 0.18, frozen: false, locked: false, plottable: true },
    { id: "A-ANNO-TEXT", name: "Annotations & Text", aci_color: 7, color_hex: "#0f172a", linetype: "CONTINUOUS", lineweight_mm: 0.18, frozen: false, locked: false, plottable: true },
    { id: "A-ANNO-NOTE", name: "Leaders & Notes", aci_color: 7, color_hex: "#334155", linetype: "CONTINUOUS", lineweight_mm: 0.18, frozen: false, locked: false, plottable: true },
    { id: "A-ANNO-SYMB", name: "Section & Detail Symbols", aci_color: 5, color_hex: "#2563eb", linetype: "CONTINUOUS", lineweight_mm: 0.35, frozen: false, locked: false, plottable: true },
    { id: "A-GRID", name: "Structural Grids", aci_color: 8, color_hex: "#64748b", linetype: "CENTER", lineweight_mm: 0.13, frozen: false, locked: false, plottable: true },
    { id: "A-REVCLOUD", name: "Revision Clouds", aci_color: 1, color_hex: "#dc2626", linetype: "CONTINUOUS", lineweight_mm: 0.35, frozen: false, locked: false, plottable: true },
    { id: "A-MARKUP", name: "Review Markups", aci_color: 6, color_hex: "#9333ea", linetype: "CONTINUOUS", lineweight_mm: 0.25, frozen: false, locked: false, plottable: true },
    { id: "A-XREF", name: "External References & Underlays", aci_color: 9, color_hex: "#94a3b8", linetype: "CONTINUOUS", lineweight_mm: 0.13, frozen: false, locked: false, plottable: true },
    { id: "A-CODE-ADA", name: "ADA Turning & Clearances", aci_color: 3, color_hex: "#0f766e", linetype: "DASHED", lineweight_mm: 0.18, frozen: false, locked: false, plottable: true },
    { id: "A-CODE-EGRESS", name: "Egress Travel Paths", aci_color: 1, color_hex: "#ea580c", linetype: "DASHED", lineweight_mm: 0.25, frozen: false, locked: false, plottable: true },
  ];
}

export function defaultSheets(): CadSheetSpec[] {
  return [
    {
      sheet_id: "sheet-plan-0",
      title: "Floor Plan - Level 0",
      view_kind: "plan",
      storey_index: 0,
      paper_size: "A3",
      orientation: "landscape",
      scale_label: "1:100",
      plot_style: "monochrome.ctb",
      frozen: false,
      suitability_code: "S0",
      cde_state: "WIP",
      readiness_state: "PRELIMINARY",
    },
  ];
}

export function createDefaultCadDocument(): CadDocumentV1 {
  return {
    schema_version: "cad2d/1",
    units: "m",
    coord_system: "y_up",
    linear_tol_m: LINEAR_TOL_M,
    active_sheet_id: "sheet-plan-0",
    plot_style_table: "monochrome.ctb",
    layers: defaultIso13567Layers(),
    blocks: [],
    entities: [],
    walls: [],
    openings: [],
    rooms: [],
    constraints: [],
    sheets: defaultSheets(),
    xrefs: [],
    underlays: [],
    plot_styles: {},
    metadata: {},
  };
}

// ---------------------------------------------------------------------------
// Exact IEEE-754 float64 Geometry & Bulge Kernels
// ---------------------------------------------------------------------------

export interface ArcParams {
  center: Point2D;
  radius_m: number;
  start_rad: number;
  end_rad: number;
  sweep_rad: number;
  start_deg: number;
  end_deg: number;
  sweep_deg: number;
  arc_length_m: number;
}

export function dist2D(a: Point2D, b: Point2D): number {
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

export function normalizeAngle0To2Pi(rad: number): number {
  const twoPi = 2.0 * Math.PI;
  const val = ((rad % twoPi) + twoPi) % twoPi;
  return val;
}

export function bulgeToArc(p0: Point2D, p1: Point2D, bulge: number): ArcParams {
  const dx = p1[0] - p0[0];
  const dy = p1[1] - p0[1];
  const chord = Math.hypot(dx, dy);
  if (chord <= LINEAR_TOL_M) {
    throw new Error("Cannot compute bulge arc for coincident endpoints.");
  }
  if (Math.abs(bulge) <= 1e-12) {
    throw new Error("Bulge magnitude is zero; segment is linear.");
  }
  const theta = 4.0 * Math.atan(bulge);
  const mx = 0.5 * (p0[0] + p1[0]);
  const my = 0.5 * (p0[1] + p1[1]);
  const nx = -dy / chord;
  const ny = dx / chord;
  const h = 0.25 * chord * (1.0 / bulge - bulge);
  const cx = mx + h * nx;
  const cy = my + h * ny;
  const radius = Math.hypot(p0[0] - cx, p0[1] - cy);
  const startRad = Math.atan2(p0[1] - cy, p0[0] - cx);
  const endRad = startRad + theta;
  const radToDeg = 180.0 / Math.PI;
  return {
    center: [cx, cy],
    radius_m: radius,
    start_rad: startRad,
    end_rad: endRad,
    sweep_rad: theta,
    start_deg: startRad * radToDeg,
    end_deg: endRad * radToDeg,
    sweep_deg: theta * radToDeg,
    arc_length_m: radius * Math.abs(theta),
  };
}

export function arcToBulge(sweepRad: number): number {
  return Math.tan(0.25 * sweepRad);
}

export function tessellateBulgeSegment(
  p0: Point2D,
  p1: Point2D,
  bulge: number,
  maxSagittaM = 0.005,
): Point2D[] {
  if (dist2D(p0, p1) <= LINEAR_TOL_M) {
    return [[p0[0], p0[1]]];
  }
  if (Math.abs(bulge) <= 1e-12) {
    return [
      [p0[0], p0[1]],
      [p1[0], p1[1]],
    ];
  }
  const arc = bulgeToArc(p0, p1, bulge);
  const r = arc.radius_m;
  const sag = Math.max(1e-6, maxSagittaM);
  const dphiMax = sag >= r ? Math.PI * 0.5 : 2.0 * Math.acos(Math.max(-1.0, Math.min(1.0, 1.0 - sag / r)));
  const nSegs = Math.max(2, Math.ceil(Math.abs(arc.sweep_rad) / Math.max(1e-6, dphiMax)));
  const pts: Point2D[] = [[p0[0], p0[1]]];
  const [cx, cy] = arc.center;
  for (let i = 1; i < nSegs; i++) {
    const t = i / nSegs;
    const ang = arc.start_rad + t * arc.sweep_rad;
    pts.push([cx + r * Math.cos(ang), cy + r * Math.sin(ang)]);
  }
  pts.push([p1[0], p1[1]]);
  return pts;
}

export function tessellateArc(
  center: Point2D,
  radiusM: number,
  startDeg: number,
  endDeg: number,
  maxSagittaM = 0.005,
): Point2D[] {
  const degToRad = Math.PI / 180.0;
  const s = startDeg * degToRad;
  const e = endDeg * degToRad;
  let sweep = normalizeAngle0To2Pi(e - s);
  if (sweep <= ANGLE_TOL_RAD) sweep = 2.0 * Math.PI;
  const sag = Math.max(1e-6, maxSagittaM);
  const dphiMax =
    sag >= radiusM ? Math.PI * 0.5 : 2.0 * Math.acos(Math.max(-1.0, Math.min(1.0, 1.0 - sag / radiusM)));
  const nSegs = Math.max(2, Math.ceil(sweep / Math.max(1e-6, dphiMax)));
  const out: Point2D[] = [];
  for (let i = 0; i <= nSegs; i++) {
    const ang = s + sweep * (i / nSegs);
    out.push([center[0] + radiusM * Math.cos(ang), center[1] + radiusM * Math.sin(ang)]);
  }
  return out;
}

export function tessellatePolyline(
  vertices: readonly PolyVertex2D[],
  closed = false,
  maxSagittaM = 0.005,
): Point2D[] {
  if (vertices.length < 2) {
    return vertices.map((v) => [v.x, v.y]);
  }
  const pts: Point2D[] = [];
  const count = closed ? vertices.length : vertices.length - 1;
  for (let i = 0; i < count; i++) {
    const v0 = vertices[i];
    const v1 = vertices[(i + 1) % vertices.length];
    const segPts = tessellateBulgeSegment([v0.x, v0.y], [v1.x, v1.y], v0.bulge ?? 0, maxSagittaM);
    if (pts.length === 0) pts.push(...segPts);
    else pts.push(...segPts.slice(1));
  }
  return pts;
}

export function computeDimensionMeasurement(dim: Pick<Dimension2D, "dim_kind" | "p1" | "p2" | "p3" | "override_text">): {
  value: number;
  label: string;
} {
  if (dim.dim_kind === "angular" && dim.p3) {
    // Angle at vertex p2 between rays p2->p1 and p2->p3
    const ax = dim.p1[0] - dim.p2[0];
    const ay = dim.p1[1] - dim.p2[1];
    const bx = dim.p3[0] - dim.p2[0];
    const by = dim.p3[1] - dim.p2[1];
    const mag = Math.hypot(ax, ay) * Math.hypot(bx, by);
    let deg = 0;
    if (mag > 1e-12) {
      const cosA = Math.max(-1, Math.min(1, (ax * bx + ay * by) / mag));
      deg = (Math.acos(cosA) * 180) / Math.PI;
    }
    return {
      value: deg,
      label: dim.override_text ?? `${deg.toFixed(1)} deg`,
    };
  }
  const d =
    dim.dim_kind === "linear"
      ? Math.abs(dim.p2[0] - dim.p1[0]) >= Math.abs(dim.p2[1] - dim.p1[1])
        ? Math.abs(dim.p2[0] - dim.p1[0])
        : Math.abs(dim.p2[1] - dim.p1[1])
      : dist2D(dim.p1, dim.p2);
  return {
    value: d,
    label: dim.override_text ?? `${d.toFixed(2)} m`,
  };
}

// ---------------------------------------------------------------------------
// CTB Plot Styles & ISO 128-20 Lineweights (matching plot_styles.py)
// ---------------------------------------------------------------------------

export const ISO_128_20_LINEWEIGHTS_MM = [0.09, 0.13, 0.18, 0.25, 0.35, 0.50, 0.70] as const;

const BASE_ACI_RGB: Record<number, [number, number, number]> = {
  1: [220, 38, 38],
  2: [217, 119, 6],
  3: [22, 163, 74],
  4: [2, 132, 199],
  5: [37, 99, 235],
  6: [147, 51, 234],
  7: [15, 23, 42],
  8: [100, 116, 139],
  9: [148, 163, 184],
};

function rgbToHex(r: number, g: number, b: number): string {
  const clamp = (n: number) => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, "0");
  return `#${clamp(r)}${clamp(g)}${clamp(b)}`;
}

function aciBaseRgb(aci: number): [number, number, number] {
  if (BASE_ACI_RGB[aci]) return BASE_ACI_RGB[aci];
  return [(aci * 53) % 200 + 20, (aci * 97) % 200 + 20, (aci * 139) % 200 + 20];
}

export function snapIsoLineweightMm(valueMm: number): number {
  let best: number = ISO_128_20_LINEWEIGHTS_MM[0];
  let bestDiff = Math.abs(valueMm - best);
  for (const w of ISO_128_20_LINEWEIGHTS_MM) {
    const d = Math.abs(valueMm - w);
    if (d < bestDiff) {
      best = w;
      bestDiff = d;
    }
  }
  return best;
}

export function resolvePlotPen(
  aciColor: number,
  lineweightMm = 0.25,
  tableId = "monochrome.ctb",
  darkMode = false,
): { table_id: string; aci_color: number; plot_color_hex: string; lineweight_mm: number; screening_pct: number } {
  const [r, g, b] = aciBaseRgb(aciColor);
  let plotHex: string;
  let screeningPct = 100;

  if (tableId === "monochrome.ctb") {
    plotHex = darkMode ? "#F1F2F4" : "#000000";
  } else if (tableId === "grayscale.ctb") {
    const lum = Math.round(0.2126 * r + 0.7152 * g + 0.0722 * b);
    plotHex = rgbToHex(lum, lum, lum);
  } else if (tableId === "xref-screened-50.ctb") {
    screeningPct = 50;
    const bg = darkMode ? 24 : 255;
    plotHex = rgbToHex(0.5 * r + 0.5 * bg, 0.5 * g + 0.5 * bg, 0.5 * b + 0.5 * bg);
  } else {
    plotHex = aciColor === 7 && darkMode ? "#F1F2F4" : rgbToHex(r, g, b);
  }

  return {
    table_id: tableId,
    aci_color: aciColor,
    plot_color_hex: plotHex,
    lineweight_mm: snapIsoLineweightMm(lineweightMm),
    screening_pct: screeningPct,
  };
}

// ---------------------------------------------------------------------------
// OSNAP & Ortho / Polar Tracking
// ---------------------------------------------------------------------------

export type OsnapMode = "endpoint" | "midpoint" | "center" | "intersection" | "perpendicular" | "nearest";

export interface OsnapHit {
  point: Point2D;
  mode: OsnapMode;
  entity_id: string;
  distance_m: number;
}

export interface OsnapOptions {
  modes?: readonly OsnapMode[];
  toleranceM?: number;
  fromPoint?: Point2D | null;
}

function segmentIntersection(a0: Point2D, a1: Point2D, b0: Point2D, b1: Point2D): Point2D | null {
  const dax = a1[0] - a0[0];
  const day = a1[1] - a0[1];
  const dbx = b1[0] - b0[0];
  const dby = b1[1] - b0[1];
  const denom = dax * dby - day * dbx;
  if (Math.abs(denom) <= 1e-12) return null;
  const dx = b0[0] - a0[0];
  const dy = b0[1] - a0[1];
  const t = (dx * dby - dy * dbx) / denom;
  const u = (dx * day - dy * dax) / denom;
  if (t >= -1e-9 && t <= 1 + 1e-9 && u >= -1e-9 && u <= 1 + 1e-9) {
    return [a0[0] + t * dax, a0[1] + t * day];
  }
  return null;
}

function closestPointOnSegment(p: Point2D, a: Point2D, b: Point2D): { point: Point2D; t: number; dist: number } {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const lenSq = dx * dx + dy * dy;
  if (lenSq <= 1e-16) return { point: [a[0], a[1]], t: 0, dist: dist2D(p, a) };
  const rawT = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / lenSq;
  const t = Math.max(0, Math.min(1, rawT));
  const pt: Point2D = [a[0] + t * dx, a[1] + t * dy];
  return { point: pt, t, dist: dist2D(p, pt) };
}

function extractEntitySegments(doc: CadDocumentV1): Array<{ entity_id: string; a: Point2D; b: Point2D }> {
  const segs: Array<{ entity_id: string; a: Point2D; b: Point2D }> = [];
  for (const w of doc.walls ?? []) {
    const pts = Math.abs(w.bulge ?? 0) > 1e-12 ? tessellateBulgeSegment(w.start, w.end, w.bulge ?? 0, 0.02) : [w.start, w.end];
    for (let i = 0; i < pts.length - 1; i++) {
      segs.push({ entity_id: w.entity_id, a: pts[i], b: pts[i + 1] });
    }
  }
  for (const e of doc.entities) {
    if (e.kind === "line" || e.kind === "section_cut_marker") {
      segs.push({ entity_id: e.entity_id, a: e.start, b: e.end });
    } else if (e.kind === "polyline") {
      const pts = tessellatePolyline(e.vertices, Boolean(e.closed), 0.02);
      for (let i = 0; i < pts.length - 1; i++) {
        segs.push({ entity_id: e.entity_id, a: pts[i], b: pts[i + 1] });
      }
    }
  }
  return segs;
}

export function findBestOsnap(
  cursor: Point2D,
  doc: CadDocumentV1,
  options: OsnapOptions = {},
): OsnapHit | null {
  const modes = new Set<OsnapMode>(
    options.modes ?? ["endpoint", "midpoint", "center", "intersection", "perpendicular", "nearest"],
  );
  const tol = options.toleranceM ?? 0.35;
  const candidates: OsnapHit[] = [];

  const pushHit = (point: Point2D, mode: OsnapMode, entityId: string) => {
    const d = dist2D(cursor, point);
    if (d <= tol) {
      candidates.push({ point, mode, entity_id: entityId, distance_m: d });
    }
  };

  const segments = extractEntitySegments(doc);

  for (const seg of segments) {
    if (modes.has("endpoint")) {
      pushHit(seg.a, "endpoint", seg.entity_id);
      pushHit(seg.b, "endpoint", seg.entity_id);
    }
    if (modes.has("midpoint")) {
      pushHit([0.5 * (seg.a[0] + seg.b[0]), 0.5 * (seg.a[1] + seg.b[1])], "midpoint", seg.entity_id);
    }
    if (modes.has("perpendicular") && options.fromPoint) {
      const dx = seg.b[0] - seg.a[0];
      const dy = seg.b[1] - seg.a[1];
      const lenSq = dx * dx + dy * dy;
      if (lenSq > 1e-12) {
        const t = ((options.fromPoint[0] - seg.a[0]) * dx + (options.fromPoint[1] - seg.a[1]) * dy) / lenSq;
        if (t >= 0 && t <= 1) {
          pushHit([seg.a[0] + t * dx, seg.a[1] + t * dy], "perpendicular", seg.entity_id);
        }
      }
    }
    if (modes.has("nearest")) {
      const cp = closestPointOnSegment(cursor, seg.a, seg.b);
      pushHit(cp.point, "nearest", seg.entity_id);
    }
  }

  if (modes.has("center")) {
    for (const e of doc.entities) {
      if (e.kind === "circle" || e.kind === "arc" || e.kind === "ellipse" || e.kind === "detail_callout") {
        pushHit(e.center, "center", e.entity_id);
      }
    }
    for (const w of doc.walls ?? []) {
      if (Math.abs(w.bulge ?? 0) > 1e-12) {
        try {
          const arc = bulgeToArc(w.start, w.end, w.bulge ?? 0);
          pushHit(arc.center, "center", w.entity_id);
        } catch {
          // ignore degenerate wall
        }
      }
    }
  }

  if (modes.has("intersection") && segments.length <= 400) {
    for (let i = 0; i < segments.length; i++) {
      for (let j = i + 1; j < segments.length; j++) {
        if (segments[i].entity_id === segments[j].entity_id) continue;
        const ix = segmentIntersection(segments[i].a, segments[i].b, segments[j].a, segments[j].b);
        if (ix) pushHit(ix, "intersection", segments[i].entity_id);
      }
    }
  }

  if (candidates.length === 0) return null;

  // Priority order: endpoint/center/intersection > midpoint/perpendicular > nearest
  const modeWeight: Record<OsnapMode, number> = {
    endpoint: 0,
    center: 0.01,
    intersection: 0.01,
    midpoint: 0.02,
    perpendicular: 0.03,
    nearest: 0.08,
  };
  candidates.sort((a, b) => a.distance_m + modeWeight[a.mode] - (b.distance_m + modeWeight[b.mode]));
  return candidates[0];
}

export function applyOrthoOrPolar(
  cursor: Point2D,
  anchor: Point2D | null,
  options: { ortho?: boolean; polar?: boolean; polarStepDeg?: number; snapGridM?: number | null },
): { point: Point2D; angleDeg: number; lengthM: number; trackedAngleDeg: number | null } {
  let pt: Point2D = [cursor[0], cursor[1]];
  if (options.snapGridM && options.snapGridM > 0) {
    const g = options.snapGridM;
    pt = [Math.round(pt[0] / g) * g, Math.round(pt[1] / g) * g];
  }
  if (!anchor) {
    return { point: pt, angleDeg: 0, lengthM: 0, trackedAngleDeg: null };
  }
  const dx = pt[0] - anchor[0];
  const dy = pt[1] - anchor[1];
  const len = Math.hypot(dx, dy);
  if (len <= 1e-9) {
    return { point: anchor, angleDeg: 0, lengthM: 0, trackedAngleDeg: null };
  }
  const rawDeg = (Math.atan2(dy, dx) * 180) / Math.PI;
  if (options.ortho) {
    if (Math.abs(dx) >= Math.abs(dy)) {
      const snapped: Point2D = [anchor[0] + dx, anchor[1]];
      return { point: snapped, angleDeg: dx >= 0 ? 0 : 180, lengthM: Math.abs(dx), trackedAngleDeg: dx >= 0 ? 0 : 180 };
    }
    const snapped: Point2D = [anchor[0], anchor[1] + dy];
    return { point: snapped, angleDeg: dy >= 0 ? 90 : -90, lengthM: Math.abs(dy), trackedAngleDeg: dy >= 0 ? 90 : -90 };
  }
  if (options.polar) {
    const step = options.polarStepDeg ?? 45;
    const nearestDeg = Math.round(rawDeg / step) * step;
    if (Math.abs(rawDeg - nearestDeg) <= 6) {
      const rad = (nearestDeg * Math.PI) / 180;
      const snapped: Point2D = [anchor[0] + len * Math.cos(rad), anchor[1] + len * Math.sin(rad)];
      return { point: snapped, angleDeg: nearestDeg, lengthM: len, trackedAngleDeg: nearestDeg };
    }
  }
  return { point: pt, angleDeg: rawDeg, lengthM: len, trackedAngleDeg: null };
}

// ---------------------------------------------------------------------------
// AutoCAD / CADCraft Injection-Free Command-Line Parser
// ---------------------------------------------------------------------------

export const COMMAND_ALIASES: Record<string, string> = {
  L: "LINE",
  LINE: "LINE",
  PL: "PLINE",
  PLINE: "PLINE",
  POLYLINE: "PLINE",
  A: "ARC",
  ARC: "ARC",
  C: "CIRCLE",
  CIRCLE: "CIRCLE",
  REC: "RECTANG",
  RECT: "RECTANG",
  RECTANG: "RECTANG",
  RECTANGLE: "RECTANG",
  W: "WALL",
  WALL: "WALL",
  DR: "DOOR",
  DOOR: "DOOR",
  WN: "WINDOW",
  WIN: "WINDOW",
  WINDOW: "WINDOW",
  RM: "ROOM",
  ROOM: "ROOM",
  DIM: "DIMLINEAR",
  DIMLINEAR: "DIMLINEAR",
  DIMALIGNED: "DIMALIGNED",
  TX: "TEXT",
  TEXT: "TEXT",
  H: "HATCH",
  HATCH: "HATCH",
  TR: "TRIM",
  TRIM: "TRIM",
  EX: "EXTEND",
  EXTEND: "EXTEND",
  O: "OFFSET",
  OFFSET: "OFFSET",
  F: "FILLET",
  FILLET: "FILLET",
  CHA: "CHAMFER",
  CHAMFER: "CHAMFER",
  M: "MOVE",
  MOVE: "MOVE",
  CO: "COPY",
  CP: "COPY",
  COPY: "COPY",
  RO: "ROTATE",
  ROTATE: "ROTATE",
  MI: "MIRROR",
  MIRROR: "MIRROR",
  AR: "ARRAY",
  ARRAY: "ARRAY",
  E: "ERASE",
  DEL: "ERASE",
  ERASE: "ERASE",
  LAY: "LAYER",
  LAYER: "LAYER",
  U: "UNDO",
  UNDO: "UNDO",
  REDO: "REDO",
};

const MAX_COMMAND_LEN = 1024;
const FORBIDDEN_CMD_RE = /(?:[\x00-\x1f\x7f]|&&|\|\||`|\$\(|;|\b__import__\b|\beval\s*\(|\bexec\s*\()/;
const COORD_ABS_RE = /^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*,\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$/;
const COORD_REL_RE = /^\s*@\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*,\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$/;
const COORD_POLAR_RE = /^\s*@\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*<\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$/;

export function parseCoordToken(token: string, lastPt: Point2D = [0, 0]): Point2D {
  const s = token.trim();
  let m = COORD_ABS_RE.exec(s);
  if (m) {
    const x = Number(m[1]);
    const y = Number(m[2]);
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error(`Non-finite coordinate in '${token}'`);
    return [x, y];
  }
  m = COORD_REL_RE.exec(s);
  if (m) {
    const dx = Number(m[1]);
    const dy = Number(m[2]);
    if (!Number.isFinite(dx) || !Number.isFinite(dy)) throw new Error(`Non-finite relative coordinate in '${token}'`);
    return [lastPt[0] + dx, lastPt[1] + dy];
  }
  m = COORD_POLAR_RE.exec(s);
  if (m) {
    const dist = Number(m[1]);
    const deg = Number(m[2]);
    if (!Number.isFinite(dist) || !Number.isFinite(deg)) throw new Error(`Non-finite polar coordinate in '${token}'`);
    const rad = (deg * Math.PI) / 180;
    return [lastPt[0] + dist * Math.cos(rad), lastPt[1] + dist * Math.sin(rad)];
  }
  throw new Error(`Invalid coordinate token '${token}'; expected 'x,y', '@dx,dy', or '@dist<deg'.`);
}

function splitArgsRespectingQuotes(raw: string): string[] {
  const tokens: string[] = [];
  let cur = "";
  let quote: '"' | "'" | null = null;
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else {
        cur += ch;
      }
    } else if (ch === '"' || ch === "'") {
      quote = ch;
    } else if (/\s/.test(ch)) {
      if (cur.length > 0) {
        tokens.push(cur);
        cur = "";
      }
    } else {
      cur += ch;
    }
  }
  if (quote) throw new Error("Unbalanced quotes in command line.");
  if (cur.length > 0) tokens.push(cur);
  return tokens;
}

function parseFiniteFloat(tok: string, label: string): number {
  const val = Number(tok);
  if (!Number.isFinite(val)) throw new Error(`Invalid ${label} '${tok}'`);
  return val;
}

function parseEntityIds(tok: string): string[] {
  const ids = tok
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (ids.length === 0) throw new Error("Expected at least one entity ID.");
  for (const eid of ids) {
    if (!/^[A-Za-z0-9_\-:]+$/.test(eid)) {
      throw new Error(`Unsafe entity ID token '${eid}'`);
    }
  }
  return ids;
}

export interface ParsedCommandResult {
  command: string;
  ops: CadCommandOp[];
  historyAction: "undo" | "redo" | null;
  lastPoint: Point2D;
}

export function parseCommandLine(
  commandLine: string,
  options: { lastPoint?: Point2D; activeLayer?: string; activeSheetId?: string } = {},
): ParsedCommandResult {
  const raw = commandLine.trim();
  if (!raw) throw new Error("Command line cannot be empty.");
  if (raw.length > MAX_COMMAND_LEN) throw new Error(`Command line exceeds max length ${MAX_COMMAND_LEN}.`);
  if (FORBIDDEN_CMD_RE.test(raw)) {
    throw new Error("Command line contains forbidden control or shell-injection characters.");
  }

  const tokens = splitArgsRespectingQuotes(raw);
  if (tokens.length === 0) throw new Error("Empty command.");

  const aliasKey = tokens[0].toUpperCase();
  const canonical = COMMAND_ALIASES[aliasKey];
  if (!canonical) throw new Error(`Unknown CAD command or alias: '${tokens[0]}'`);

  const args = tokens.slice(1);
  let curPt: Point2D = options.lastPoint ? [options.lastPoint[0], options.lastPoint[1]] : [0, 0];
  const activeLayer = options.activeLayer || "0";
  const activeSheetId = options.activeSheetId;
  const ops: CadCommandOp[] = [];
  let historyAction: "undo" | "redo" | null = null;

  if (canonical === "UNDO") {
    historyAction = "undo";
  } else if (canonical === "REDO") {
    historyAction = "redo";
  } else if (canonical === "LINE") {
    if (args.length < 2) throw new Error("LINE requires at least 2 points: L x1,y1 x2,y2 ...");
    const pts: Point2D[] = [];
    for (const tok of args) {
      curPt = parseCoordToken(tok, curPt);
      pts.push(curPt);
    }
    for (let i = 0; i < pts.length - 1; i++) {
      ops.push({ op: "add_line", layer: activeLayer, sheet_id: activeSheetId, start: pts[i], end: pts[i + 1] });
    }
  } else if (canonical === "PLINE") {
    if (args.length < 2) throw new Error("PLINE requires at least 2 points: PL x1,y1 x2,y2 ... [C]");
    let closed = false;
    const coordArgs = [...args];
    if (["C", "CL", "CLOSE"].includes(coordArgs[coordArgs.length - 1].toUpperCase())) {
      closed = true;
      coordArgs.pop();
    }
    if (coordArgs.length < 2) throw new Error("PLINE requires at least 2 points.");
    const vertices: PolyVertex2D[] = coordArgs.map((tok) => {
      curPt = parseCoordToken(tok, curPt);
      return { x: curPt[0], y: curPt[1], bulge: 0 };
    });
    ops.push({ op: "add_polyline", layer: activeLayer, sheet_id: activeSheetId, vertices, closed });
  } else if (canonical === "RECTANG") {
    if (args.length !== 2) throw new Error("RECTANG requires 2 corner points: REC x1,y1 x2,y2");
    const p1 = parseCoordToken(args[0], curPt);
    const p2 = parseCoordToken(args[1], p1);
    curPt = p2;
    ops.push({
      op: "add_polyline",
      layer: activeLayer,
      sheet_id: activeSheetId,
      vertices: [
        { x: p1[0], y: p1[1], bulge: 0 },
        { x: p2[0], y: p1[1], bulge: 0 },
        { x: p2[0], y: p2[1], bulge: 0 },
        { x: p1[0], y: p2[1], bulge: 0 },
      ],
      closed: true,
    });
  } else if (canonical === "CIRCLE") {
    if (args.length !== 2) throw new Error("CIRCLE requires center and radius: C cx,cy r");
    const center = parseCoordToken(args[0], curPt);
    const radius = parseFiniteFloat(args[1], "radius");
    curPt = center;
    ops.push({ op: "add_circle", layer: activeLayer, sheet_id: activeSheetId, center, radius_m: radius });
  } else if (canonical === "ARC") {
    if (args.length !== 4) throw new Error("ARC requires center radius start_deg end_deg: A cx,cy r a0 a1");
    const center = parseCoordToken(args[0], curPt);
    const radius = parseFiniteFloat(args[1], "radius");
    const a0 = parseFiniteFloat(args[2], "start_deg");
    const a1 = parseFiniteFloat(args[3], "end_deg");
    curPt = center;
    ops.push({ op: "add_arc", layer: activeLayer, sheet_id: activeSheetId, center, radius_m: radius, start_deg: a0, end_deg: a1 });
  } else if (canonical === "WALL") {
    if (args.length < 2 || args.length > 4) throw new Error("WALL requires start end [thickness_m] [height_m]: W x1,y1 x2,y2 [0.23]");
    const p1 = parseCoordToken(args[0], curPt);
    const p2 = parseCoordToken(args[1], p1);
    curPt = p2;
    const thickness = args.length >= 3 ? parseFiniteFloat(args[2], "thickness_m") : 0.23;
    const height = args.length >= 4 ? parseFiniteFloat(args[3], "height_m") : 3.2;
    const layer = activeLayer === "0" ? "A-WALL" : activeLayer;
    ops.push({ op: "add_wall", layer, sheet_id: activeSheetId, start: p1, end: p2, thickness_m: thickness, height_m: height });
  } else if (canonical === "DOOR" || canonical === "WINDOW") {
    if (args.length < 2 || args.length > 3) throw new Error(`${canonical} requires wall_id offset_m [width_m]`);
    const wallId = parseEntityIds(args[0])[0];
    const off = parseFiniteFloat(args[1], "offset_m");
    const isDoor = canonical === "DOOR";
    const width = args.length >= 3 ? parseFiniteFloat(args[2], "width_m") : isDoor ? 0.9 : 1.5;
    ops.push({
      op: "add_opening",
      layer: isDoor ? "A-DOOR" : "A-GLAZ",
      sheet_id: activeSheetId,
      host_wall_id: wallId,
      opening_kind: isDoor ? "door" : "window",
      offset_m: off,
      width_m: width,
      height_m: isDoor ? 2.1 : 1.2,
      sill_height_m: isDoor ? 0.0 : 0.9,
    });
  } else if (canonical === "ROOM") {
    if (args.length < 3) throw new Error("ROOM requires at least 3 boundary vertices: RM x1,y1 x2,y2 x3,y3 ...");
    const vertices: PolyVertex2D[] = args.map((tok) => {
      curPt = parseCoordToken(tok, curPt);
      return { x: curPt[0], y: curPt[1], bulge: 0 };
    });
    ops.push({ op: "add_polyline", layer: "A-AREA-IDEN", sheet_id: activeSheetId, vertices, closed: true });
  } else if (canonical === "DIMLINEAR" || canonical === "DIMALIGNED") {
    if (args.length < 2 || args.length > 3) throw new Error(`${canonical} requires p1 p2 [offset_m]`);
    const p1 = parseCoordToken(args[0], curPt);
    const p2 = parseCoordToken(args[1], p1);
    curPt = p2;
    const off = args.length >= 3 ? parseFiniteFloat(args[2], "offset_m") : 0.6;
    ops.push({
      op: "add_dimension",
      layer: "A-DIMS",
      sheet_id: activeSheetId,
      dim_kind: canonical === "DIMLINEAR" ? "linear" : "aligned",
      p1,
      p2,
      offset_m: off,
    });
  } else if (canonical === "TEXT") {
    if (args.length < 2 || args.length > 3) throw new Error('TEXT requires position "text" [height_m]');
    const pos = parseCoordToken(args[0], curPt);
    curPt = pos;
    const h = args.length >= 3 ? parseFiniteFloat(args[2], "height_m") : 0.25;
    ops.push({ op: "add_text", layer: "A-ANNO-TEXT", sheet_id: activeSheetId, position: pos, text: args[1], height_m: h });
  } else if (canonical === "HATCH") {
    if (args.length < 3) throw new Error("HATCH requires at least 3 boundary points: H x1,y1 x2,y2 x3,y3 ...");
    const loop: Point2D[] = args.map((tok) => {
      curPt = parseCoordToken(tok, curPt);
      return curPt;
    });
    ops.push({ op: "add_hatch", layer: "A-WALL-PATT", sheet_id: activeSheetId, outer_loop: loop });
  } else if (canonical === "TRIM") {
    if (args.length !== 3) throw new Error("TRIM requires target_id cutting_id1[,id2] pick_x,pick_y");
    ops.push({ op: "trim_entity", target_id: parseEntityIds(args[0])[0], cutting_ids: parseEntityIds(args[1]), pick_point: parseCoordToken(args[2], curPt) });
  } else if (canonical === "EXTEND") {
    if (args.length !== 3) throw new Error("EXTEND requires target_id boundary_id1[,id2] pick_x,pick_y");
    ops.push({ op: "extend_entity", target_id: parseEntityIds(args[0])[0], boundary_ids: parseEntityIds(args[1]), pick_point: parseCoordToken(args[2], curPt) });
  } else if (canonical === "OFFSET") {
    if (args.length !== 3) throw new Error("OFFSET requires entity_id distance_m side_x,side_y");
    ops.push({
      op: "offset_entity",
      entity_id: parseEntityIds(args[0])[0],
      distance_m: parseFiniteFloat(args[1], "distance_m"),
      side_point: parseCoordToken(args[2], curPt),
    });
  } else if (canonical === "FILLET") {
    if (args.length < 2 || args.length > 3) throw new Error("FILLET requires id_a id_b [radius_m]");
    ops.push({
      op: "fillet_entities",
      entity_id_a: parseEntityIds(args[0])[0],
      entity_id_b: parseEntityIds(args[1])[0],
      radius_m: args.length >= 3 ? parseFiniteFloat(args[2], "radius_m") : 0,
    });
  } else if (canonical === "CHAMFER") {
    if (args.length < 3 || args.length > 4) throw new Error("CHAMFER requires id_a id_b dist_a [dist_b]");
    const da = parseFiniteFloat(args[2], "distance_a");
    const db = args.length >= 4 ? parseFiniteFloat(args[3], "distance_b") : da;
    ops.push({ op: "chamfer_entities", entity_id_a: parseEntityIds(args[0])[0], entity_id_b: parseEntityIds(args[1])[0], distance_a: da, distance_b: db });
  } else if (canonical === "MOVE" || canonical === "COPY") {
    const eids = parseEntityIds(args[0] ?? "");
    let dx = 0;
    let dy = 0;
    if (args.length === 2) {
      const delta = parseCoordToken(args[1], [0, 0]);
      dx = delta[0];
      dy = delta[1];
    } else if (args.length === 3) {
      const p1 = parseCoordToken(args[1], curPt);
      const p2 = parseCoordToken(args[2], p1);
      dx = p2[0] - p1[0];
      dy = p2[1] - p1[1];
      curPt = p2;
    } else {
      throw new Error(`${canonical} requires entity_ids dx,dy OR entity_ids base_pt dest_pt`);
    }
    if (canonical === "MOVE") {
      ops.push({ op: "move_entities", entity_ids: eids, dx, dy });
    } else {
      // Client-side command dispatch sends translate/copy; backend supports copy_entities
      ops.push({ op: "move_entities", entity_ids: eids, dx, dy });
    }
  } else if (canonical === "ROTATE") {
    if (args.length !== 3) throw new Error("ROTATE requires entity_ids pivot_x,pivot_y angle_deg");
    ops.push({
      op: "rotate_entities",
      entity_ids: parseEntityIds(args[0]),
      pivot: parseCoordToken(args[1], curPt),
      angle_deg: parseFiniteFloat(args[2], "angle_deg"),
    });
  } else if (canonical === "MIRROR") {
    if (args.length !== 3) throw new Error("MIRROR requires entity_ids p1 p2");
    const p1 = parseCoordToken(args[1], curPt);
    const p2 = parseCoordToken(args[2], p1);
    ops.push({ op: "mirror_entities", entity_ids: parseEntityIds(args[0]), axis_p1: p1, axis_p2: p2, keep_original: true });
  } else if (canonical === "ARRAY") {
    if (args.length === 5) {
      ops.push({
        op: "array_entities",
        entity_ids: parseEntityIds(args[0]),
        array_kind: "rectangular",
        rows: Math.trunc(parseFiniteFloat(args[1], "rows")),
        cols: Math.trunc(parseFiniteFloat(args[2], "cols")),
        row_spacing_m: parseFiniteFloat(args[3], "row_spacing_m"),
        col_spacing_m: parseFiniteFloat(args[4], "col_spacing_m"),
      });
    } else if (args.length === 4) {
      ops.push({
        op: "array_entities",
        entity_ids: parseEntityIds(args[0]),
        array_kind: "polar",
        center: parseCoordToken(args[1], curPt),
        count: Math.trunc(parseFiniteFloat(args[2], "count")),
        total_angle_deg: parseFiniteFloat(args[3], "total_angle_deg"),
      });
    } else {
      throw new Error("ARRAY requires 'ids rows cols row_sp col_sp' or 'ids cx,cy count total_deg'");
    }
  } else if (canonical === "ERASE") {
    if (args.length !== 1) throw new Error("ERASE requires entity_ids: E id1[,id2]");
    ops.push({ op: "delete_entities", entity_ids: parseEntityIds(args[0]) });
  } else if (canonical === "LAYER") {
    if (args.length < 1 || args.length > 3) throw new Error("LAYER requires layer_id [color_hex] [lineweight_mm]");
    const colorHex = args.length >= 2 && /^#[0-9a-fA-F]{6}$/.test(args[1]) ? args[1] : null;
    const lw = args.length >= 3 ? parseFiniteFloat(args[2], "lineweight_mm") : null;
    ops.push({ op: "set_layer", layer_id: args[0], name: args[0], color_hex: colorHex, lineweight_mm: lw });
  }

  return { command: canonical, ops, historyAction, lastPoint: curPt };
}

// ---------------------------------------------------------------------------
// Optimistic Preview State, Dirty Tracking & Ghost Proposal Overlays
// ---------------------------------------------------------------------------

export interface GhostProposalOverlay {
  proposalId: string;
  label: string;
  ops: CadCommandOp[];
  previewDoc: CadDocumentV1;
  createdAt: string;
}

export interface OptimisticCadState {
  authoritativeDoc: CadDocumentV1;
  previewDoc: CadDocumentV1;
  cadEtag: string;
  journalSeq: number;
  dirty: boolean;
  pendingCommandCount: number;
  ghostProposal: GhostProposalOverlay | null;
}

export function createOptimisticState(
  doc: CadDocumentV1,
  cadEtag = '"cad-0-empty"',
  journalSeq = 0,
): OptimisticCadState {
  const cloned = structuredClone(doc);
  return {
    authoritativeDoc: cloned,
    previewDoc: structuredClone(cloned),
    cadEtag,
    journalSeq,
    dirty: false,
    pendingCommandCount: 0,
    ghostProposal: null,
  };
}

function translatePoint(pt: Point2D, dx: number, dy: number): Point2D {
  return [pt[0] + dx, pt[1] + dy];
}

function rotatePoint(pt: Point2D, pivot: Point2D, angleDeg: number): Point2D {
  const rad = (angleDeg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const rx = pt[0] - pivot[0];
  const ry = pt[1] - pivot[1];
  return [pivot[0] + rx * c - ry * s, pivot[1] + rx * s + ry * c];
}

export function applyOpsLocally(doc: CadDocumentV1, ops: readonly CadCommandOp[]): CadDocumentV1 {
  const next = structuredClone(doc);
  const walls = (next.walls = next.walls ?? []);
  const openings = (next.openings = next.openings ?? []);
  next.rooms = next.rooms ?? [];
  const constraints = (next.constraints = next.constraints ?? []);

  for (const op of ops) {
    switch (op.op) {
      case "add_line":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("ln"),
          kind: "line",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          start: [...op.start],
          end: [...op.end],
        });
        break;
      case "add_polyline":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("pl"),
          kind: "polyline",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          vertices: op.vertices.map((v) => ({ x: v.x, y: v.y, bulge: v.bulge ?? 0 })),
          closed: Boolean(op.closed),
        });
        break;
      case "add_arc":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("arc"),
          kind: "arc",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          center: [...op.center],
          radius_m: op.radius_m,
          start_deg: op.start_deg,
          end_deg: op.end_deg,
        });
        break;
      case "add_circle":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("cir"),
          kind: "circle",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          center: [...op.center],
          radius_m: op.radius_m,
        });
        break;
      case "add_text":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("txt"),
          kind: "text",
          layer: op.layer ?? "A-ANNO-TEXT",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          position: [...op.position],
          text: op.text,
          height_m: op.height_m ?? 0.25,
          rotation_deg: op.rotation_deg ?? 0,
          annotative_scales: op.annotative_scales ?? [],
        });
        break;
      case "add_dimension": {
        const meas = computeDimensionMeasurement(op);
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("dim"),
          kind: "dimension",
          layer: op.layer ?? "A-DIMS",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          dim_kind: op.dim_kind,
          p1: [...op.p1],
          p2: [...op.p2],
          p3: op.p3 ? [...op.p3] : null,
          offset_m: op.offset_m ?? 0.6,
          arrow_style: op.arrow_style ?? "_ARCHTICK",
          override_text: op.override_text ?? null,
          measured_value: meas.value,
          label_text: meas.label,
          associated_entity_ids: op.associated_entity_ids ?? [],
        });
        break;
      }
      case "add_hatch":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("ht"),
          kind: "hatch",
          layer: op.layer ?? "A-WALL-PATT",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          pattern: op.pattern ?? "ANSI31",
          scale: op.scale ?? 1,
          angle_deg: op.angle_deg ?? 0,
          outer_loop: op.outer_loop.map((p) => [...p]),
          islands: (op.islands ?? []).map((isl) => isl.map((p) => [...p])),
        });
        break;
      case "add_leader":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("ldr"),
          kind: "leader",
          layer: op.layer ?? "A-ANNO-NOTE",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          points: op.points.map((p) => [...p]),
          text: op.text,
        });
        break;
      case "add_revision_cloud":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("rc"),
          kind: "revision_cloud",
          layer: op.layer ?? "A-REVCLOUD",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          vertices: op.vertices.map((p) => [...p]),
          arc_chord_m: op.arc_chord_m ?? 0.5,
          revision_tag: op.revision_tag ?? "REV-1",
        });
        break;
      case "add_detail_callout":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("dc"),
          kind: "detail_callout",
          layer: op.layer ?? "A-ANNO-SYMB",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          center: [...op.center],
          radius_m: op.radius_m,
          callout_id: op.callout_id,
          target_sheet_id: op.target_sheet_id ?? null,
          target_scale: op.target_scale ?? "1:20",
        });
        break;
      case "add_section_cut_marker":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("sec"),
          kind: "section_cut_marker",
          layer: op.layer ?? "A-ANNO-SYMB",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          start: [...op.start],
          end: [...op.end],
          section_label: op.section_label,
          view_direction: op.view_direction ?? "left",
        });
        break;
      case "add_wall":
        walls.push({
          entity_id: op.entity_id ?? newEntityId("wall"),
          kind: "wall",
          layer: op.layer ?? "A-WALL",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          storey_index: op.storey_index ?? 0,
          start: [...op.start],
          end: [...op.end],
          thickness_m: op.thickness_m,
          height_m: op.height_m ?? 3.2,
          bulge: op.bulge ?? 0,
          is_exterior: op.is_exterior ?? true,
          assembly_id: op.assembly_id ?? "masonry_230",
          wall_layers: op.wall_layers ?? [],
        });
        break;
      case "add_opening":
        openings.push({
          entity_id: op.entity_id ?? newEntityId("op"),
          kind: "opening",
          layer: op.layer ?? (op.opening_kind === "door" ? "A-DOOR" : "A-GLAZ"),
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          host_wall_id: op.host_wall_id,
          opening_kind: op.opening_kind,
          offset_m: op.offset_m,
          offset_reference: "midpoint",
          width_m: op.width_m,
          height_m: op.height_m ?? (op.opening_kind === "door" ? 2.1 : 1.2),
          sill_height_m: op.sill_height_m ?? (op.opening_kind === "door" ? 0.0 : 0.9),
          swing_side: op.swing_side ?? "left",
          swing_inward: op.swing_inward ?? true,
          accessible: op.accessible ?? true,
        });
        break;
      case "move_entities": {
        const idSet = new Set(op.entity_ids);
        for (const w of walls) {
          if (!idSet.has(w.entity_id)) continue;
          w.start = translatePoint(w.start, op.dx, op.dy);
          w.end = translatePoint(w.end, op.dx, op.dy);
        }
        for (const e of next.entities) {
          if (!idSet.has(e.entity_id)) continue;
          if (e.kind === "line" || e.kind === "section_cut_marker") {
            e.start = translatePoint(e.start, op.dx, op.dy);
            e.end = translatePoint(e.end, op.dx, op.dy);
          } else if (e.kind === "circle" || e.kind === "arc" || e.kind === "ellipse" || e.kind === "detail_callout") {
            e.center = translatePoint(e.center, op.dx, op.dy);
          } else if (e.kind === "polyline") {
            e.vertices = e.vertices.map((v) => ({ ...v, x: v.x + op.dx, y: v.y + op.dy }));
          } else if (e.kind === "text" || e.kind === "mtext") {
            e.position = translatePoint(e.position, op.dx, op.dy);
          } else if (e.kind === "dimension") {
            e.p1 = translatePoint(e.p1, op.dx, op.dy);
            e.p2 = translatePoint(e.p2, op.dx, op.dy);
            if (e.p3) e.p3 = translatePoint(e.p3, op.dx, op.dy);
          }
        }
        break;
      }
      case "rotate_entities": {
        const idSet = new Set(op.entity_ids);
        for (const w of walls) {
          if (!idSet.has(w.entity_id)) continue;
          w.start = rotatePoint(w.start, op.pivot, op.angle_deg);
          w.end = rotatePoint(w.end, op.pivot, op.angle_deg);
        }
        for (const e of next.entities) {
          if (!idSet.has(e.entity_id)) continue;
          if (e.kind === "line" || e.kind === "section_cut_marker") {
            e.start = rotatePoint(e.start, op.pivot, op.angle_deg);
            e.end = rotatePoint(e.end, op.pivot, op.angle_deg);
          } else if (e.kind === "circle" || e.kind === "arc" || e.kind === "detail_callout") {
            e.center = rotatePoint(e.center, op.pivot, op.angle_deg);
          } else if (e.kind === "polyline") {
            e.vertices = e.vertices.map((v) => {
              const [nx, ny] = rotatePoint([v.x, v.y], op.pivot, op.angle_deg);
              return { ...v, x: nx, y: ny };
            });
          }
        }
        break;
      }
      case "delete_entities": {
        const idSet = new Set(op.entity_ids);
        next.entities = next.entities.filter((e) => !idSet.has(e.entity_id));
        next.walls = walls.filter((w) => !idSet.has(w.entity_id));
        next.openings = openings.filter((o) => !idSet.has(o.entity_id) && !idSet.has(o.host_wall_id));
        break;
      }
      case "add_constraint":
        constraints.push(op.constraint);
        break;
      case "set_layer": {
        const existing = next.layers.find((l) => l.id === op.layer_id);
        if (existing) {
          if (op.name !== undefined) existing.name = op.name;
          if (op.color_hex !== undefined && op.color_hex !== null) existing.color_hex = op.color_hex;
          if (op.lineweight_mm !== undefined && op.lineweight_mm !== null) existing.lineweight_mm = op.lineweight_mm;
          if (op.frozen !== undefined) existing.frozen = op.frozen;
          if (op.locked !== undefined) existing.locked = op.locked;
        } else {
          next.layers.push({
            id: op.layer_id,
            name: op.name ?? op.layer_id,
            color_hex: op.color_hex ?? "#0f172a",
            lineweight_mm: op.lineweight_mm ?? 0.25,
            frozen: op.frozen ?? false,
            locked: op.locked ?? false,
          });
        }
        break;
      }
      case "parse_command_line": {
        const parsed = parseCommandLine(op.command_line, { activeSheetId: next.active_sheet_id });
        if (parsed.ops.length > 0) {
          const applied = applyOpsLocally(next, parsed.ops);
          next.entities = applied.entities;
          next.walls = applied.walls;
          next.openings = applied.openings;
          next.constraints = applied.constraints;
          next.layers = applied.layers;
        }
        break;
      }
      default:
        break;
    }
  }
  return next;
}

export function applyOptimisticPreview(
  state: OptimisticCadState,
  ops: readonly CadCommandOp[],
): OptimisticCadState {
  return {
    ...state,
    previewDoc: applyOpsLocally(state.previewDoc, ops),
    dirty: true,
    pendingCommandCount: state.pendingCommandCount + ops.length,
  };
}

export function setGhostProposalPreview(
  state: OptimisticCadState,
  proposalId: string,
  label: string,
  ops: readonly CadCommandOp[],
): OptimisticCadState {
  return {
    ...state,
    ghostProposal: {
      proposalId,
      label,
      ops: [...ops],
      previewDoc: applyOpsLocally(state.previewDoc, ops),
      createdAt: new Date().toISOString(),
    },
  };
}

export function compute2DCodeSummary(doc: CadDocumentV1): {
  adaCircles: Array<{ center: Point2D; radius_m: number; ok: boolean; label: string }>;
  egressPaths: Array<{ points: Point2D[]; length_m: number; ok: boolean }>;
  wallCount: number;
  openingCount: number;
  roomCount: number;
  minDoorWidthM: number | null;
} {
  const walls = doc.walls ?? [];
  const openings = doc.openings ?? [];
  const rooms = doc.rooms ?? [];
  const adaCircles: Array<{ center: Point2D; radius_m: number; ok: boolean; label: string }> = [];

  for (const r of rooms) {
    if (r.ada_circle_center) {
      adaCircles.push({
        center: r.ada_circle_center,
        radius_m: ADA_TURNING_RADIUS_M,
        ok: r.ada_turning_circle_ok !== false,
        label: `${r.name} 1500mm`,
      });
    } else if (r.polygon_xy.length >= 3) {
      let cx = 0;
      let cy = 0;
      for (const p of r.polygon_xy) {
        cx += p[0];
        cy += p[1];
      }
      cx /= r.polygon_xy.length;
      cy /= r.polygon_xy.length;
      adaCircles.push({
        center: [cx, cy],
        radius_m: ADA_TURNING_RADIUS_M,
        ok: r.area_m2 >= Math.PI * ADA_TURNING_RADIUS_M * ADA_TURNING_RADIUS_M,
        label: `${r.name} 1500mm`,
      });
    }
  }

  const doors = openings.filter((o) => o.opening_kind === "door");
  const minDoorWidthM = doors.length > 0 ? Math.min(...doors.map((d) => d.width_m)) : null;

  const egressPaths: Array<{ points: Point2D[]; length_m: number; ok: boolean }> = [];
  if (adaCircles.length > 0 && doors.length > 0) {
    const exitDoor = doors.find((d) => d.is_exit) ?? doors[0];
    const hostWall = walls.find((w) => w.entity_id === exitDoor.host_wall_id);
    if (hostWall) {
      const mx = 0.5 * (hostWall.start[0] + hostWall.end[0]);
      const my = 0.5 * (hostWall.start[1] + hostWall.end[1]);
      const startPt = adaCircles[0].center;
      const len = dist2D(startPt, [mx, my]);
      egressPaths.push({
        points: [startPt, [mx, my]],
        length_m: len,
        ok: len <= 30.0,
      });
    }
  }

  return {
    adaCircles,
    egressPaths,
    wallCount: walls.length,
    openingCount: openings.length,
    roomCount: rooms.length,
    minDoorWidthM,
  };
}
