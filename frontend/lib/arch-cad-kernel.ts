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
  path_points?: Point2D[];
  is_curved?: boolean;
  pitch_deg?: number;
  azimuth_deg?: number | null;
  flipped?: boolean;
  cut_depth_m?: number;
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
  | { op: "add_section_cut_marker"; entity_id?: string; layer?: string; sheet_id?: string; start: Point2D; end: Point2D; section_label: string; view_direction?: "left" | "right"; path_points?: Point2D[]; is_curved?: boolean; pitch_deg?: number; azimuth_deg?: number | null; flipped?: boolean; cut_depth_m?: number }
  | { op: "add_wall"; entity_id?: string; layer?: string; sheet_id?: string; storey_index?: number; start: Point2D; end: Point2D; thickness_m: number; height_m?: number; bulge?: number; is_exterior?: boolean; assembly_id?: string; wall_layers?: WallLayerSpec[] }
  | { op: "add_opening"; entity_id?: string; layer?: string; sheet_id?: string; host_wall_id: string; opening_kind: OpeningKind; offset_m: number; width_m: number; height_m?: number; sill_height_m?: number; swing_side?: "left" | "right"; swing_inward?: boolean; accessible?: boolean }
  | { op: "move_entities"; entity_ids: string[]; dx: number; dy: number }
  | {
      op: "stretch_entities";
      entity_ids: string[];
      dx: number;
      dy: number;
      window_min?: Point2D | null;
      window_max?: Point2D | null;
      endpoint_mode?: "all" | "start" | "end" | "inside_window";
    }
  | { op: "copy_entities"; entity_ids: string[]; dx: number; dy: number }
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
  window_min?: Point2D | null;
  window_max?: Point2D | null;
  endpoint_mode?: "all" | "start" | "end" | "inside_window";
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
  if (dim.dim_kind === "radial" || dim.dim_kind === "radius") {
    const val = dist2D(dim.p1, dim.p2);
    return {
      value: val,
      label: dim.override_text ?? `R${val.toFixed(2)} m`,
    };
  }
  if (dim.dim_kind === "diameter") {
    const val = 2 * dist2D(dim.p1, dim.p2);
    return {
      value: val,
      label: dim.override_text ?? `D${val.toFixed(2)} m`,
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
// B-Spline / NURBS & Analytic Intersection Kernels (1:1 w/ geometry.py)
// ---------------------------------------------------------------------------

export function angleInArc(angleRad: number, startDeg: number, endDeg: number, tolRad = 1e-7): boolean {
  const twoPi = 2.0 * Math.PI;
  const a = normalizeAngle0To2Pi(angleRad);
  const s = normalizeAngle0To2Pi((startDeg * Math.PI) / 180.0);
  const e = normalizeAngle0To2Pi((endDeg * Math.PI) / 180.0);
  let sweep = ((e - s) % twoPi + twoPi) % twoPi;
  if (sweep <= tolRad) sweep = twoPi;
  const rel = ((a - s) % twoPi + twoPi) % twoPi;
  return rel <= sweep + tolRad || rel >= twoPi - tolRad;
}

function clampedUniformKnots(nCtrl: number, degree: number): number[] {
  const p = Math.min(degree, nCtrl - 1);
  const nKnots = nCtrl + p + 1;
  const nInternal = nKnots - 2 * (p + 1);
  if (nInternal <= 0) {
    return [...new Array(p + 1).fill(0), ...new Array(p + 1).fill(1)];
  }
  const internal: number[] = [];
  for (let i = 1; i <= nInternal; i++) {
    internal.push(i / (nInternal + 1));
  }
  return [...new Array(p + 1).fill(0), ...internal, ...new Array(p + 1).fill(1)];
}

function deBoor(
  k: number,
  t: number,
  knots: readonly number[],
  ctrl: readonly [number, number, number][],
  p: number,
): [number, number, number] {
  const d: [number, number, number][] = [];
  for (let j = 0; j <= p; j++) {
    d.push([...ctrl[j + k - p]]);
  }
  for (let r = 1; r <= p; r++) {
    for (let j = p; j >= r; j--) {
      const denom = knots[j + 1 + k - r] - knots[j + k - p];
      const alpha = Math.abs(denom) > 1e-12 ? (t - knots[j + k - p]) / denom : 0.0;
      d[j] = [
        (1.0 - alpha) * d[j - 1][0] + alpha * d[j][0],
        (1.0 - alpha) * d[j - 1][1] + alpha * d[j][1],
        (1.0 - alpha) * d[j - 1][2] + alpha * d[j][2],
      ];
    }
  }
  return d[p];
}

export function evaluateBSpline(
  controlPoints: readonly Point2D[],
  degree = 3,
  knots?: readonly number[] | null,
  weights?: readonly number[] | null,
  numSamples = 64,
): Point2D[] {
  const n = controlPoints.length;
  if (n < 2) return controlPoints.map((p) => [p[0], p[1]]);
  const p = Math.max(1, Math.min(Math.trunc(degree), n - 1));
  let knotVec = knots && knots.length === n + p + 1 ? [...knots] : clampedUniformKnots(n, p);
  if (knotVec.length !== n + p + 1) knotVec = clampedUniformKnots(n, p);
  const wVec = weights && weights.length === n ? weights : new Array(n).fill(1.0);
  const homog: [number, number, number][] = controlPoints.map((pt, i) => {
    const w = wVec[i];
    return [pt[0] * w, pt[1] * w, w];
  });
  const tMin = knotVec[p];
  const tMax = knotVec[n];
  const samples = Math.max(2, Math.trunc(numSamples));
  const out: Point2D[] = [];
  for (let i = 0; i < samples; i++) {
    const u = tMin + (tMax - tMin) * (i / (samples - 1));
    let k: number;
    if (i === samples - 1) {
      k = n - 1;
    } else {
      k = p;
      while (k < n - 1 && !(knotVec[k] <= u && u < knotVec[k + 1])) {
        k++;
      }
    }
    const [hx, hy, hwRaw] = deBoor(k, u, knotVec, homog, p);
    const hw = Math.abs(hwRaw) <= 1e-12 ? 1.0 : hwRaw;
    out.push([hx / hw, hy / hw]);
  }
  return out;
}

export function evaluateEllipse(
  center: Point2D,
  majorAxis: Point2D,
  ratio: number,
  startParam = 0,
  endParam = Math.PI * 2,
  numSamples = 64,
): Point2D[] {
  const a = Math.hypot(majorAxis[0], majorAxis[1]);
  if (a <= 1e-12) return [[center[0], center[1]]];
  const r = Math.max(1e-4, Math.min(100, Number.isFinite(ratio) ? ratio : 0.5));
  const ux = majorAxis[0] / a;
  const uy = majorAxis[1] / a;
  const vx = -uy;
  const vy = ux;
  const b = a * r;
  const span = endParam - startParam;
  const steps = Math.max(12, Math.trunc(numSamples));
  const out: Point2D[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = startParam + (span * i) / steps;
    const ct = Math.cos(t);
    const st = Math.sin(t);
    out.push([
      center[0] + a * ct * ux + b * st * vx,
      center[1] + a * ct * uy + b * st * vy,
    ]);
  }
  return out;
}

export function intersectLines(
  a0: Point2D,
  a1: Point2D,
  b0: Point2D,
  b1: Point2D,
  segmentA = true,
  segmentB = true,
  tol = LINEAR_TOL_M,
): Point2D | null {
  const ax = a1[0] - a0[0];
  const ay = a1[1] - a0[1];
  const bx = b1[0] - b0[0];
  const by = b1[1] - b0[1];
  const denom = ax * by - ay * bx;
  if (Math.abs(denom) <= 1e-12) return null;
  const dx = b0[0] - a0[0];
  const dy = b0[1] - a0[1];
  const t = (dx * by - dy * bx) / denom;
  const u = (dx * ay - dy * ax) / denom;
  const epsT = tol / Math.max(1e-9, Math.hypot(ax, ay));
  const epsU = tol / Math.max(1e-9, Math.hypot(bx, by));
  if (segmentA && (t < -epsT || t > 1.0 + epsT)) return null;
  if (segmentB && (u < -epsU || u > 1.0 + epsU)) return null;
  return [a0[0] + t * ax, a0[1] + t * ay];
}

export function intersectLineCircle(
  p0: Point2D,
  p1: Point2D,
  center: Point2D,
  radiusM: number,
  segment = true,
  tol = LINEAR_TOL_M,
): Point2D[] {
  const dx = p1[0] - p0[0];
  const dy = p1[1] - p0[1];
  const fx = p0[0] - center[0];
  const fy = p0[1] - center[1];
  const a = dx * dx + dy * dy;
  if (a <= 1e-15) return [];
  const b = 2.0 * (fx * dx + fy * dy);
  const c = fx * fx + fy * fy - radiusM * radiusM;
  let disc = b * b - 4.0 * a * c;
  if (disc < -tol * a) return [];
  disc = Math.max(0.0, disc);
  const sqrtD = Math.sqrt(disc);
  const tVals = [(-b - sqrtD) / (2.0 * a)];
  if (sqrtD > 1e-12) tVals.push((-b + sqrtD) / (2.0 * a));
  const epsT = tol / Math.max(1e-9, Math.sqrt(a));
  const pts: Point2D[] = [];
  for (const t of tVals) {
    if (segment && (t < -epsT || t > 1.0 + epsT)) continue;
    pts.push([p0[0] + t * dx, p0[1] + t * dy]);
  }
  return pts;
}

export function intersectCircles(
  c1: Point2D,
  r1: number,
  c2: Point2D,
  r2: number,
  tol = LINEAR_TOL_M,
): Point2D[] {
  const dx = c2[0] - c1[0];
  const dy = c2[1] - c1[1];
  const d = Math.hypot(dx, dy);
  if (d <= tol || d > r1 + r2 + tol || d < Math.abs(r1 - r2) - tol) return [];
  const a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d);
  const h2 = Math.max(0.0, r1 * r1 - a * a);
  const h = Math.sqrt(h2);
  const px = c1[0] + (a * dx) / d;
  const py = c1[1] + (a * dy) / d;
  if (h <= tol) return [[px, py]];
  const rx = -dy * (h / d);
  const ry = dx * (h / d);
  return [
    [px + rx, py + ry],
    [px - rx, py - ry],
  ];
}

function getEntitySegmentsForIntersection(ent: CadEntity | Wall2D): Array<[Point2D, Point2D]> {
  if (ent.kind === "line") {
    return [[ent.start, ent.end]];
  }
  if (ent.kind === "section_cut_marker") {
    if (ent.path_points && ent.path_points.length >= 2) {
      const out: Array<[Point2D, Point2D]> = [];
      for (let i = 0; i < ent.path_points.length - 1; i++) {
        out.push([ent.path_points[i], ent.path_points[i + 1]]);
      }
      return out;
    }
    return [[ent.start, ent.end]];
  }
  if (ent.kind === "wall") {
    if (Math.abs(ent.bulge ?? 0) > 1e-12) {
      const pts = tessellateBulgeSegment(ent.start, ent.end, ent.bulge ?? 0, 0.01);
      const out: Array<[Point2D, Point2D]> = [];
      for (let i = 0; i < pts.length - 1; i++) out.push([pts[i], pts[i + 1]]);
      return out;
    }
    return [[ent.start, ent.end]];
  }
  if (ent.kind === "polyline") {
    const pts = tessellatePolyline(ent.vertices, Boolean(ent.closed), 0.01);
    const out: Array<[Point2D, Point2D]> = [];
    for (let i = 0; i < pts.length - 1; i++) out.push([pts[i], pts[i + 1]]);
    return out;
  }
  if (ent.kind === "arc") {
    const pts = tessellateArc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg, 0.01);
    const out: Array<[Point2D, Point2D]> = [];
    for (let i = 0; i < pts.length - 1; i++) out.push([pts[i], pts[i + 1]]);
    return out;
  }
  if (ent.kind === "ellipse") {
    const pts = evaluateEllipse(
      ent.center,
      ent.major_axis,
      ent.ratio,
      ent.start_param ?? 0,
      ent.end_param ?? Math.PI * 2,
      64,
    );
    const out: Array<[Point2D, Point2D]> = [];
    for (let i = 0; i < pts.length - 1; i++) out.push([pts[i], pts[i + 1]]);
    return out;
  }
  if (ent.kind === "bspline") {
    const pts = evaluateBSpline(ent.control_points, ent.degree ?? 3, ent.knots, ent.weights, 64);
    const out: Array<[Point2D, Point2D]> = [];
    for (let i = 0; i < pts.length - 1; i++) out.push([pts[i], pts[i + 1]]);
    return out;
  }
  if (ent.kind === "hatch" && ent.outer_loop.length >= 2) {
    const out: Array<[Point2D, Point2D]> = [];
    for (let i = 0; i < ent.outer_loop.length; i++) {
      out.push([ent.outer_loop[i], ent.outer_loop[(i + 1) % ent.outer_loop.length]]);
    }
    return out;
  }
  return [];
}

export function intersectEntities(entA: CadEntity | Wall2D, entB: CadEntity | Wall2D): Point2D[] {
  const pts: Point2D[] = [];
  const dedupPush = (p: Point2D) => {
    if (pts.every((q) => dist2D(p, q) > 1e-5)) {
      pts.push(p);
    }
  };

  const isLinear = (e: CadEntity | Wall2D): e is Line2D | Wall2D =>
    e.kind === "line" || (e.kind === "wall" && Math.abs(e.bulge ?? 0) <= 1e-12);

  if (isLinear(entA) && isLinear(entB)) {
    const hit = intersectLines(entA.start, entA.end, entB.start, entB.end);
    return hit ? [hit] : [];
  }

  if (isLinear(entA) && (entB.kind === "circle" || entB.kind === "arc")) {
    for (const p of intersectLineCircle(entA.start, entA.end, entB.center, entB.radius_m)) {
      if (
        entB.kind === "circle" ||
        angleInArc(Math.atan2(p[1] - entB.center[1], p[0] - entB.center[0]), entB.start_deg, entB.end_deg)
      ) {
        dedupPush(p);
      }
    }
    return pts;
  }

  if (isLinear(entB) && (entA.kind === "circle" || entA.kind === "arc")) {
    return intersectEntities(entB, entA);
  }

  if ((entA.kind === "circle" || entA.kind === "arc") && (entB.kind === "circle" || entB.kind === "arc")) {
    for (const p of intersectCircles(entA.center, entA.radius_m, entB.center, entB.radius_m)) {
      const okA =
        entA.kind === "circle" ||
        angleInArc(Math.atan2(p[1] - entA.center[1], p[0] - entA.center[0]), entA.start_deg, entA.end_deg);
      const okB =
        entB.kind === "circle" ||
        angleInArc(Math.atan2(p[1] - entB.center[1], p[0] - entB.center[0]), entB.start_deg, entB.end_deg);
      if (okA && okB) dedupPush(p);
    }
    return pts;
  }

  const segsA = getEntitySegmentsForIntersection(entA);
  if (entB.kind === "circle" || entB.kind === "arc") {
    for (const [a0, a1] of segsA) {
      for (const p of intersectLineCircle(a0, a1, entB.center, entB.radius_m)) {
        if (
          entB.kind === "circle" ||
          angleInArc(Math.atan2(p[1] - entB.center[1], p[0] - entB.center[0]), entB.start_deg, entB.end_deg)
        ) {
          dedupPush(p);
        }
      }
    }
    return pts;
  }
  if (entA.kind === "circle" || entA.kind === "arc") {
    return intersectEntities(entB, entA);
  }

  const segsB = getEntitySegmentsForIntersection(entB);
  for (const [a0, a1] of segsA) {
    for (const [b0, b1] of segsB) {
      const hit = intersectLines(a0, a1, b0, b1);
      if (hit) dedupPush(hit);
    }
  }
  return pts;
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

export type OsnapMode =
  | "endpoint"
  | "midpoint"
  | "center"
  | "intersection"
  | "perpendicular"
  | "tangent"
  | "node"
  | "nearest";

export const DEFAULT_OSNAP_MODES: readonly OsnapMode[] = [
  "endpoint",
  "center",
  "intersection",
  "midpoint",
  "node",
  "perpendicular",
  "tangent",
  "nearest",
];

export const OSNAP_MODE_WEIGHT: Record<OsnapMode, number> = {
  endpoint: 0.0,
  center: 0.01,
  intersection: 0.01,
  midpoint: 0.02,
  node: 0.02,
  perpendicular: 0.03,
  tangent: 0.03,
  nearest: 0.08,
};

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

export interface SpatialIndexQueryLike {
  readonly count: number;
  readonly entityIds: readonly string[];
  readonly kinds: Uint32Array;
  queryBoxIndices?: (minX: number, minY: number, maxX: number, maxY: number, encloseOnly?: boolean) => number[];
  queryBox: (minX: number, minY: number, maxX: number, maxY: number, encloseOnly?: boolean) => string[];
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

function fastEntityBoundsOverlap(
  item: CadEntity | Wall2D,
  minX: number,
  minY: number,
  maxX: number,
  maxY: number,
): boolean {
  if (item.kind === "wall") {
    if (Math.abs(item.bulge ?? 0) > 1e-12) return true;
    const x0 = Math.min(item.start[0], item.end[0]);
    const x1 = Math.max(item.start[0], item.end[0]);
    const y0 = Math.min(item.start[1], item.end[1]);
    const y1 = Math.max(item.start[1], item.end[1]);
    return x1 >= minX && x0 <= maxX && y1 >= minY && y0 <= maxY;
  }
  switch (item.kind) {
    case "line":
    case "section_cut_marker": {
      const x0 = Math.min(item.start[0], item.end[0]);
      const x1 = Math.max(item.start[0], item.end[0]);
      const y0 = Math.min(item.start[1], item.end[1]);
      const y1 = Math.max(item.start[1], item.end[1]);
      return x1 >= minX && x0 <= maxX && y1 >= minY && y0 <= maxY;
    }
    case "circle":
    case "arc":
    case "detail_callout":
      return (
        item.center[0] + item.radius_m >= minX &&
        item.center[0] - item.radius_m <= maxX &&
        item.center[1] + item.radius_m >= minY &&
        item.center[1] - item.radius_m <= maxY
      );
    case "ellipse": {
      const r = Math.hypot(item.major_axis[0], item.major_axis[1]);
      return (
        item.center[0] + r >= minX &&
        item.center[0] - r <= maxX &&
        item.center[1] + r >= minY &&
        item.center[1] - r <= maxY
      );
    }
    case "polyline": {
      let bx0 = Infinity;
      let by0 = Infinity;
      let bx1 = -Infinity;
      let by1 = -Infinity;
      for (const v of item.vertices) {
        if (v.x < bx0) bx0 = v.x;
        if (v.y < by0) by0 = v.y;
        if (v.x > bx1) bx1 = v.x;
        if (v.y > by1) by1 = v.y;
      }
      return bx1 >= minX && bx0 <= maxX && by1 >= minY && by0 <= maxY;
    }
    case "bspline": {
      let bx0 = Infinity;
      let by0 = Infinity;
      let bx1 = -Infinity;
      let by1 = -Infinity;
      for (const p of item.control_points) {
        if (p[0] < bx0) bx0 = p[0];
        if (p[1] < by0) by0 = p[1];
        if (p[0] > bx1) bx1 = p[0];
        if (p[1] > by1) by1 = p[1];
      }
      return bx1 >= minX && bx0 <= maxX && by1 >= minY && by0 <= maxY;
    }
    case "text":
    case "mtext":
      return item.position[0] >= minX && item.position[0] <= maxX && item.position[1] >= minY && item.position[1] <= maxY;
    case "block_insert":
      return item.insert[0] >= minX && item.insert[0] <= maxX && item.insert[1] >= minY && item.insert[1] <= maxY;
    default:
      return true;
  }
}

export function findBestOsnap(
  cursor: Point2D,
  doc: CadDocumentV1,
  options: OsnapOptions = {},
  spatialIndex?: SpatialIndexQueryLike | null,
): OsnapHit | null {
  const activeModes = options.modes ?? DEFAULT_OSNAP_MODES;
  const priority = new Map<OsnapMode, number>();
  activeModes.forEach((m, idx) => priority.set(m, idx));

  const tol = Math.max(1e-6, options.toleranceM ?? 0.35);
  const candidates: Array<{ prio: number; hit: OsnapHit }> = [];

  const pushHit = (point: Point2D, mode: OsnapMode, entityId: string) => {
    const prio = priority.get(mode);
    if (prio === undefined) return;
    const d = dist2D(cursor, point);
    if (d <= tol) {
      candidates.push({ prio, hit: { point, mode, entity_id: entityId, distance_m: d } });
    }
  };

  const minX = cursor[0] - tol;
  const minY = cursor[1] - tol;
  const maxX = cursor[0] + tol;
  const maxY = cursor[1] + tol;

  const wallsList = doc.walls ?? [];
  const entitiesList = doc.entities ?? [];
  const candidateItems: Array<CadEntity | Wall2D> = [];

  let usedSpatial = false;
  if (
    spatialIndex &&
    typeof spatialIndex.queryBoxIndices === "function" &&
    spatialIndex.count >= wallsList.length + entitiesList.length
  ) {
    const indices = spatialIndex.queryBoxIndices(minX, minY, maxX, maxY, false);
    let valid = true;
    for (let i = 0; i < indices.length; i++) {
      const idx = indices[i];
      const kindCode = spatialIndex.kinds[idx];
      if (kindCode === 1 && idx < wallsList.length) {
        const w = wallsList[idx];
        if (w.entity_id !== spatialIndex.entityIds[idx]) {
          valid = false;
          break;
        }
        candidateItems.push(w);
      } else if (kindCode === 0) {
        const eIdx = idx - wallsList.length;
        if (eIdx < 0 || eIdx >= entitiesList.length || entitiesList[eIdx].entity_id !== spatialIndex.entityIds[idx]) {
          valid = false;
          break;
        }
        candidateItems.push(entitiesList[eIdx]);
      }
    }
    if (valid) {
      usedSpatial = true;
    } else {
      candidateItems.length = 0;
    }
  }

  if (!usedSpatial) {
    for (let i = 0; i < wallsList.length; i++) {
      const w = wallsList[i];
      if (fastEntityBoundsOverlap(w, minX, minY, maxX, maxY)) {
        candidateItems.push(w);
      }
    }
    for (let i = 0; i < entitiesList.length; i++) {
      const e = entitiesList[i];
      if (fastEntityBoundsOverlap(e, minX, minY, maxX, maxY)) {
        candidateItems.push(e);
      }
    }
  }

  const nearbyForInter: Array<CadEntity | Wall2D> = [];
  const checkSeg = (a: Point2D, b: Point2D, eid: string): number => {
    if (priority.has("perpendicular") && options.fromPoint) {
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const lenSq = dx * dx + dy * dy;
      if (lenSq > 1e-12) {
        const t = ((options.fromPoint[0] - a[0]) * dx + (options.fromPoint[1] - a[1]) * dy) / lenSq;
        if (t >= 0 && t <= 1) {
          pushHit([a[0] + t * dx, a[1] + t * dy], "perpendicular", eid);
        }
      }
    }
    const cp = closestPointOnSegment(cursor, a, b);
    if (priority.has("nearest")) {
      pushHit(cp.point, "nearest", eid);
    }
    return cp.dist;
  };

  for (const item of candidateItems) {
    const eid = item.entity_id;
    if (item.kind === "wall") {
      if (Math.abs(item.bulge ?? 0) > 1e-12) {
        pushHit(item.start, "endpoint", eid);
        pushHit(item.end, "endpoint", eid);
        try {
          const arc = bulgeToArc(item.start, item.end, item.bulge ?? 0);
          pushHit(arc.center, "center", eid);
          const midAng = arc.start_rad + 0.5 * arc.sweep_rad;
          pushHit(
            [arc.center[0] + arc.radius_m * Math.cos(midAng), arc.center[1] + arc.radius_m * Math.sin(midAng)],
            "midpoint",
            eid,
          );
        } catch {
          // ignore degenerate bulge
        }
        const pts = tessellateBulgeSegment(item.start, item.end, item.bulge ?? 0, 0.02);
        let minD = Infinity;
        for (let i = 0; i < pts.length - 1; i++) {
          const d = checkSeg(pts[i], pts[i + 1], eid);
          if (d < minD) minD = d;
        }
        if (minD <= tol) nearbyForInter.push(item);
      } else {
        pushHit(item.start, "endpoint", eid);
        pushHit(item.end, "endpoint", eid);
        pushHit([0.5 * (item.start[0] + item.end[0]), 0.5 * (item.start[1] + item.end[1])], "midpoint", eid);
        if (checkSeg(item.start, item.end, eid) <= tol) {
          nearbyForInter.push(item);
        }
      }
      continue;
    }

    if (item.kind === "line" || item.kind === "section_cut_marker") {
      pushHit(item.start, "endpoint", eid);
      pushHit(item.end, "endpoint", eid);
      pushHit([0.5 * (item.start[0] + item.end[0]), 0.5 * (item.start[1] + item.end[1])], "midpoint", eid);
      if (checkSeg(item.start, item.end, eid) <= tol) {
        nearbyForInter.push(item);
      }
    } else if (item.kind === "polyline") {
      let minD = Infinity;
      const n = item.vertices.length;
      const segCount = item.closed ? n : n - 1;
      for (let i = 0; i < n; i++) {
        const v = item.vertices[i];
        pushHit([v.x, v.y], "endpoint", eid);
      }
      for (let i = 0; i < segCount; i++) {
        const v0 = item.vertices[i];
        const v1 = item.vertices[(i + 1) % n];
        if (Math.abs(v0.bulge ?? 0) > 1e-12) {
          const pts = tessellateBulgeSegment([v0.x, v0.y], [v1.x, v1.y], v0.bulge ?? 0, 0.02);
          for (let k = 0; k < pts.length - 1; k++) {
            const d = checkSeg(pts[k], pts[k + 1], eid);
            if (d < minD) minD = d;
          }
        } else {
          pushHit([0.5 * (v0.x + v1.x), 0.5 * (v0.y + v1.y)], "midpoint", eid);
          const d = checkSeg([v0.x, v0.y], [v1.x, v1.y], eid);
          if (d < minD) minD = d;
        }
      }
      if (minD <= tol) nearbyForInter.push(item);
    } else if (item.kind === "circle" || item.kind === "arc" || item.kind === "detail_callout") {
      pushHit(item.center, "center", eid);
      const dc = dist2D(cursor, item.center);
      if (Math.abs(dc - item.radius_m) <= tol) {
        nearbyForInter.push(item);
        if (dc > 1e-9 && priority.has("nearest")) {
          const ux = (cursor[0] - item.center[0]) / dc;
          const uy = (cursor[1] - item.center[1]) / dc;
          const nearPt: Point2D = [item.center[0] + item.radius_m * ux, item.center[1] + item.radius_m * uy];
          if (item.kind !== "arc" || angleInArc(Math.atan2(uy, ux), item.start_deg, item.end_deg)) {
            pushHit(nearPt, "nearest", eid);
          }
        }
      }
      if (priority.has("tangent") && options.fromPoint && dc > 1e-9) {
        const dFrom = dist2D(options.fromPoint, item.center);
        if (dFrom > item.radius_m + 1e-6) {
          const baseAng = Math.atan2(options.fromPoint[1] - item.center[1], options.fromPoint[0] - item.center[0]);
          const alpha = Math.acos(Math.max(-1, Math.min(1, item.radius_m / dFrom)));
          for (const ang of [baseAng + alpha, baseAng - alpha]) {
            if (item.kind !== "arc" || angleInArc(ang, item.start_deg, item.end_deg)) {
              pushHit(
                [item.center[0] + item.radius_m * Math.cos(ang), item.center[1] + item.radius_m * Math.sin(ang)],
                "tangent",
                eid,
              );
            }
          }
        }
      }
      if (item.kind === "arc") {
        const sRad = (item.start_deg * Math.PI) / 180.0;
        const eRad = (item.end_deg * Math.PI) / 180.0;
        let sweep = ((normalizeAngle0To2Pi(eRad) - normalizeAngle0To2Pi(sRad)) % (2.0 * Math.PI) + 2.0 * Math.PI) % (2.0 * Math.PI);
        if (sweep <= ANGLE_TOL_RAD) sweep = 2.0 * Math.PI;
        const mRad = sRad + 0.5 * sweep;
        pushHit(
          [item.center[0] + item.radius_m * Math.cos(sRad), item.center[1] + item.radius_m * Math.sin(sRad)],
          "endpoint",
          eid,
        );
        pushHit(
          [item.center[0] + item.radius_m * Math.cos(eRad), item.center[1] + item.radius_m * Math.sin(eRad)],
          "endpoint",
          eid,
        );
        pushHit(
          [item.center[0] + item.radius_m * Math.cos(mRad), item.center[1] + item.radius_m * Math.sin(mRad)],
          "midpoint",
          eid,
        );
      }
    } else if (item.kind === "ellipse") {
      pushHit(item.center, "center", eid);
      const startParam = item.start_param ?? 0;
      const endParam = item.end_param ?? Math.PI * 2;
      const isClosed = Math.abs(Math.abs(endParam - startParam) - Math.PI * 2) <= 1e-4;
      const pts = evaluateEllipse(item.center, item.major_axis, item.ratio, startParam, endParam, 72);
      if (pts.length >= 2) {
        if (isClosed) {
          pushHit(pts[0], "endpoint", eid);
          pushHit(pts[Math.floor(pts.length / 4)], "endpoint", eid);
          pushHit(pts[Math.floor(pts.length / 2)], "endpoint", eid);
          pushHit(pts[Math.floor((pts.length * 3) / 4)], "endpoint", eid);
        } else {
          pushHit(pts[0], "endpoint", eid);
          pushHit(pts[pts.length - 1], "endpoint", eid);
          pushHit(pts[Math.floor(pts.length / 2)], "midpoint", eid);
        }
        let minD = Infinity;
        for (let i = 0; i < pts.length - 1; i++) {
          const d = checkSeg(pts[i], pts[i + 1], eid);
          if (d < minD) minD = d;
          if (priority.has("tangent") && options.fromPoint) {
            const tx = pts[i + 1][0] - pts[i][0];
            const ty = pts[i + 1][1] - pts[i][1];
            const tLen = Math.hypot(tx, ty);
            const mid: Point2D = [0.5 * (pts[i][0] + pts[i + 1][0]), 0.5 * (pts[i][1] + pts[i + 1][1])];
            const vx = mid[0] - options.fromPoint[0];
            const vy = mid[1] - options.fromPoint[1];
            const vLen = Math.hypot(vx, vy);
            if (tLen > 1e-9 && vLen > 1e-9) {
              const crossNorm = Math.abs((tx * vy - ty * vx) / (tLen * vLen));
              if (crossNorm <= 0.17) {
                pushHit(mid, "tangent", eid);
              }
            }
          }
        }
        if (minD <= tol) nearbyForInter.push(item);
      }
    } else if (item.kind === "bspline") {
      const pts = evaluateBSpline(item.control_points, item.degree ?? 3, item.knots, item.weights, 64);
      if (pts.length >= 2) {
        pushHit(pts[0], "endpoint", eid);
        pushHit(pts[pts.length - 1], "endpoint", eid);
        pushHit(pts[Math.floor(pts.length / 2)], "midpoint", eid);
        let minD = Infinity;
        for (let i = 0; i < pts.length - 1; i++) {
          const d = checkSeg(pts[i], pts[i + 1], eid);
          if (d < minD) minD = d;
          if (priority.has("tangent") && options.fromPoint) {
            const tx = pts[i + 1][0] - pts[i][0];
            const ty = pts[i + 1][1] - pts[i][1];
            const tLen = Math.hypot(tx, ty);
            const mid: Point2D = [0.5 * (pts[i][0] + pts[i + 1][0]), 0.5 * (pts[i][1] + pts[i + 1][1])];
            const vx = mid[0] - options.fromPoint[0];
            const vy = mid[1] - options.fromPoint[1];
            const vLen = Math.hypot(vx, vy);
            if (tLen > 1e-9 && vLen > 1e-9) {
              const crossNorm = Math.abs((tx * vy - ty * vx) / (tLen * vLen));
              if (crossNorm <= 0.17) {
                pushHit(mid, "tangent", eid);
              }
            }
          }
        }
        if (minD <= tol) nearbyForInter.push(item);
      }
    } else if (item.kind === "text" || item.kind === "mtext") {
      pushHit(item.position, "node", eid);
    } else if (item.kind === "block_insert") {
      pushHit(item.insert, "node", eid);
    }
  }

  if (priority.has("intersection") && nearbyForInter.length >= 2) {
    for (let i = 0; i < nearbyForInter.length; i++) {
      for (let j = i + 1; j < nearbyForInter.length; j++) {
        const ea = nearbyForInter[i];
        const eb = nearbyForInter[j];
        if (ea.entity_id === eb.entity_id) continue;
        for (const pt of intersectEntities(ea, eb)) {
          pushHit(pt, "intersection", `${ea.entity_id}+${eb.entity_id}`);
        }
      }
    }
  }

  if (candidates.length === 0) return null;

  candidates.sort((a, b) => {
    const scoreA = a.hit.distance_m + OSNAP_MODE_WEIGHT[a.hit.mode];
    const scoreB = b.hit.distance_m + OSNAP_MODE_WEIGHT[b.hit.mode];
    const ds = scoreA - scoreB;
    if (Math.abs(ds) > 1e-12) return ds;
    if (a.prio !== b.prio) return a.prio - b.prio;
    const dd = a.hit.distance_m - b.hit.distance_m;
    if (Math.abs(dd) > 1e-12) return dd;
    const dx = a.hit.point[0] - b.hit.point[0];
    if (Math.abs(dx) > 1e-12) return dx;
    const dy = a.hit.point[1] - b.hit.point[1];
    if (Math.abs(dy) > 1e-12) return dy;
    return a.hit.entity_id.localeCompare(b.hit.entity_id);
  });
  return candidates[0].hit;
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
  SPL: "SPLINE",
  SPLINE: "SPLINE",
  EL: "ELLIPSE",
  ELLIPSE: "ELLIPSE",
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
  S: "STRETCH",
  STRETCH: "STRETCH",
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
  } else if (canonical === "SPLINE") {
    if (args.length < 2) throw new Error("SPLINE requires at least 2 control points: SPL x1,y1 x2,y2 ...");
    const control_points: Point2D[] = args.map((tok) => {
      curPt = parseCoordToken(tok, curPt);
      return curPt;
    });
    ops.push({ op: "add_bspline", layer: activeLayer, sheet_id: activeSheetId, control_points, degree: Math.min(3, control_points.length - 1) });
  } else if (canonical === "ELLIPSE") {
    if (args.length < 2 || args.length > 3) {
      throw new Error("ELLIPSE requires center, major_axis endpoint, and optional ratio: EL cx,cy mx,my [ratio]");
    }
    const center = parseCoordToken(args[0], curPt);
    const majPt = parseCoordToken(args[1], center);
    const ratio = args.length >= 3 ? parseFiniteFloat(args[2], "ratio") : 0.5;
    curPt = center;
    ops.push({
      op: "add_ellipse",
      layer: activeLayer,
      sheet_id: activeSheetId,
      center,
      major_axis: [majPt[0] - center[0], majPt[1] - center[1]],
      ratio,
    });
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
      ops.push({ op: "copy_entities", entity_ids: eids, dx, dy });
    }
  } else if (canonical === "STRETCH") {
    if (args.length < 2 || args.length > 6) {
      throw new Error(
        "STRETCH requires entity_ids dx,dy [all|start|end|inside_window [win_min win_max]] OR entity_ids base_pt dest_pt [all|start|end|inside_window [win_min win_max]]",
      );
    }
    const eids = parseEntityIds(args[0] ?? "");
    let dx = 0;
    let dy = 0;
    let endpointMode: "all" | "start" | "end" | "inside_window" = "end";
    let windowMin: Point2D | null = null;
    let windowMax: Point2D | null = null;

    const modeIdx = args.findIndex((tok, i) => {
      if (i === 0) return false;
      const lower = tok.toLowerCase();
      return lower === "all" || lower === "start" || lower === "end" || lower === "inside_window";
    });
    const coordCount = modeIdx >= 0 ? modeIdx : args.length;
    if (modeIdx >= 0) {
      endpointMode = args[modeIdx].toLowerCase() as "all" | "start" | "end" | "inside_window";
      const trailing = args.slice(modeIdx + 1);
      if (trailing.length === 2) {
        windowMin = parseCoordToken(trailing[0], curPt);
        windowMax = parseCoordToken(trailing[1], curPt);
      } else if (trailing.length !== 0) {
        throw new Error("STRETCH optional crossing window requires both win_min and win_max.");
      }
    }
    if (coordCount === 2) {
      const delta = parseCoordToken(args[1], [0, 0]);
      dx = delta[0];
      dy = delta[1];
    } else if (coordCount === 3) {
      const p1 = parseCoordToken(args[1], curPt);
      const p2 = parseCoordToken(args[2], p1);
      dx = p2[0] - p1[0];
      dy = p2[1] - p1[1];
      curPt = p2;
    } else {
      throw new Error("STRETCH requires entity_ids dx,dy OR entity_ids base_pt dest_pt");
    }
    ops.push({
      op: "stretch_entities",
      entity_ids: eids,
      dx,
      dy,
      ...(windowMin ? { window_min: windowMin } : {}),
      ...(windowMax ? { window_max: windowMax } : {}),
      endpoint_mode: endpointMode,
    });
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
  addedIds?: string[];
  modifiedIds?: string[];
  removedIds?: string[];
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

function scalePoint(pt: Point2D, pivot: Point2D, factor: number): Point2D {
  return [pivot[0] + (pt[0] - pivot[0]) * factor, pivot[1] + (pt[1] - pivot[1]) * factor];
}

function mirrorPoint(pt: Point2D, p1: Point2D, p2: Point2D): Point2D {
  const dx = p2[0] - p1[0];
  const dy = p2[1] - p1[1];
  const l2 = dx * dx + dy * dy;
  if (l2 <= 1e-15) return [pt[0], pt[1]];
  const l = Math.sqrt(l2);
  const ux = dx / l;
  const uy = dy / l;
  const vx = pt[0] - p1[0];
  const vy = pt[1] - p1[1];
  const proj = vx * ux + vy * uy;
  const fx = p1[0] + proj * ux;
  const fy = p1[1] + proj * uy;
  return [2 * fx - pt[0], 2 * fy - pt[1]];
}

function mapEntityPoints(
  ent: CadEntity | Wall2D,
  fn: (pt: Point2D) => Point2D,
  extra?: "rotate" | "scale" | "mirror",
  param?: number,
): CadEntity | Wall2D {
  const cloned = structuredClone(ent);
  if (cloned.kind === "line" || cloned.kind === "wall" || cloned.kind === "section_cut_marker") {
    cloned.start = fn(cloned.start);
    cloned.end = fn(cloned.end);
    if (cloned.kind === "section_cut_marker" && cloned.path_points) {
      cloned.path_points = cloned.path_points.map(fn);
    }
    if (cloned.kind === "wall" && extra === "mirror") {
      cloned.bulge = -(cloned.bulge ?? 0);
    }
  } else if (cloned.kind === "arc") {
    if (extra === "mirror") {
      const sPt: Point2D = [
        cloned.center[0] + cloned.radius_m * Math.cos((cloned.start_deg * Math.PI) / 180),
        cloned.center[1] + cloned.radius_m * Math.sin((cloned.start_deg * Math.PI) / 180),
      ];
      const ePt: Point2D = [
        cloned.center[0] + cloned.radius_m * Math.cos((cloned.end_deg * Math.PI) / 180),
        cloned.center[1] + cloned.radius_m * Math.sin((cloned.end_deg * Math.PI) / 180),
      ];
      cloned.center = fn(cloned.center);
      const ms = fn(sPt);
      const me = fn(ePt);
      cloned.start_deg = (Math.atan2(me[1] - cloned.center[1], me[0] - cloned.center[0]) * 180) / Math.PI;
      cloned.end_deg = (Math.atan2(ms[1] - cloned.center[1], ms[0] - cloned.center[0]) * 180) / Math.PI;
    } else {
      cloned.center = fn(cloned.center);
      if (extra === "rotate" && param !== undefined) {
        cloned.start_deg += param;
        cloned.end_deg += param;
      } else if (extra === "scale" && param !== undefined) {
        cloned.radius_m *= param;
      }
    }
  } else if (cloned.kind === "circle" || cloned.kind === "detail_callout") {
    cloned.center = fn(cloned.center);
    if (extra === "scale" && param !== undefined) cloned.radius_m *= param;
  } else if (cloned.kind === "ellipse") {
    cloned.center = fn(cloned.center);
    if (extra === "rotate" && param !== undefined) {
      cloned.major_axis = rotatePoint(cloned.major_axis, [0, 0], param);
    } else if (extra === "scale" && param !== undefined) {
      cloned.major_axis = [cloned.major_axis[0] * param, cloned.major_axis[1] * param];
    }
  } else if (cloned.kind === "polyline") {
    cloned.vertices = cloned.vertices.map((v) => {
      const [nx, ny] = fn([v.x, v.y]);
      return {
        ...v,
        x: nx,
        y: ny,
        bulge: extra === "mirror" ? -(v.bulge ?? 0) : v.bulge,
      };
    });
  } else if (cloned.kind === "bspline") {
    cloned.control_points = cloned.control_points.map(fn);
  } else if (cloned.kind === "hatch") {
    cloned.outer_loop = cloned.outer_loop.map(fn);
    if (cloned.islands) cloned.islands = cloned.islands.map((isl) => isl.map(fn));
  } else if (cloned.kind === "text" || cloned.kind === "mtext") {
    cloned.position = fn(cloned.position);
    if (extra === "rotate" && param !== undefined) cloned.rotation_deg = (cloned.rotation_deg ?? 0) + param;
    else if (extra === "scale" && param !== undefined) cloned.height_m = (cloned.height_m ?? 0.25) * param;
  } else if (cloned.kind === "block_insert") {
    cloned.insert = fn(cloned.insert);
    if (extra === "rotate" && param !== undefined) cloned.rotation_deg = (cloned.rotation_deg ?? 0) + param;
    else if (extra === "scale" && param !== undefined) {
      cloned.scale_x = (cloned.scale_x ?? 1) * param;
      cloned.scale_y = (cloned.scale_y ?? 1) * param;
    }
  } else if (cloned.kind === "dimension") {
    cloned.p1 = fn(cloned.p1);
    cloned.p2 = fn(cloned.p2);
    if (cloned.p3) cloned.p3 = fn(cloned.p3);
    if (extra === "scale" && param !== undefined) cloned.offset_m = (cloned.offset_m ?? 0.6) * param;
  } else if (cloned.kind === "leader") {
    cloned.points = cloned.points.map(fn);
  } else if (cloned.kind === "revision_cloud") {
    cloned.vertices = cloned.vertices.map(fn);
  }
  return cloned;
}

function offsetPolylineLocal(
  points: readonly Point2D[],
  distanceM: number,
  sidePoint?: Point2D | null,
  closed = false,
): Point2D[] {
  if (points.length < 2) return points.map((p) => [p[0], p[1]]);
  const dist = Math.abs(distanceM);
  if (dist <= LINEAR_TOL_M) return points.map((p) => [p[0], p[1]]);

  let sign = 1.0;
  if (sidePoint) {
    let bestD2 = Infinity;
    for (let i = 0; i < (closed ? points.length : points.length - 1); i++) {
      const p0 = points[i];
      const p1 = points[(i + 1) % points.length];
      const dx = p1[0] - p0[0];
      const dy = p1[1] - p0[1];
      const l2 = dx * dx + dy * dy;
      if (l2 <= 1e-12) continue;
      const t = Math.max(0, Math.min(1, ((sidePoint[0] - p0[0]) * dx + (sidePoint[1] - p0[1]) * dy) / l2));
      const px = p0[0] + t * dx;
      const py = p0[1] + t * dy;
      const d2 = (sidePoint[0] - px) ** 2 + (sidePoint[1] - py) ** 2;
      if (d2 < bestD2) {
        bestD2 = d2;
        const cross = dx * (sidePoint[1] - p0[1]) - dy * (sidePoint[0] - p0[0]);
        sign = cross >= 0 ? 1.0 : -1.0;
      }
    }
  }

  const segs: Array<[Point2D, Point2D]> = [];
  const count = closed ? points.length : points.length - 1;
  for (let i = 0; i < count; i++) {
    const p0 = points[i];
    const p1 = points[(i + 1) % points.length];
    const dx = p1[0] - p0[0];
    const dy = p1[1] - p0[1];
    const L = Math.hypot(dx, dy);
    if (L <= LINEAR_TOL_M) continue;
    const nx = (-dy / L) * sign * dist;
    const ny = (dx / L) * sign * dist;
    segs.push([
      [p0[0] + nx, p0[1] + ny],
      [p1[0] + nx, p1[1] + ny],
    ]);
  }
  if (segs.length === 0) return points.map((p) => [p[0], p[1]]);

  const out: Point2D[] = [];
  if (closed && segs.length >= 2) {
    for (let i = 0; i < segs.length; i++) {
      const a = segs[(i - 1 + segs.length) % segs.length];
      const b = segs[i];
      const inter = intersectLines(a[0], a[1], b[0], b[1], false, false);
      if (inter && dist2D(a[1], inter) < 10 * dist) {
        out.push(inter);
      } else {
        out.push(b[0]);
      }
    }
    return out;
  }

  out.push(segs[0][0]);
  for (let i = 0; i < segs.length - 1; i++) {
    const a = segs[i];
    const b = segs[i + 1];
    const inter = intersectLines(a[0], a[1], b[0], b[1], false, false);
    if (inter && dist2D(a[1], inter) < 10 * dist) {
      out.push(inter);
    } else {
      out.push(a[1]);
      out.push(b[0]);
    }
  }
  out.push(segs[segs.length - 1][1]);
  return out;
}

function trimLineToPoint(line: Line2D, corner: Point2D, trimPt: Point2D): Line2D {
  const out = structuredClone(line);
  if (dist2D(line.start, corner) <= dist2D(line.end, corner)) {
    out.start = [...trimPt];
  } else {
    out.end = [...trimPt];
  }
  return out;
}

function filletLinesLocal(
  lineA: Line2D,
  lineB: Line2D,
  radiusM: number,
): [Line2D, Line2D, Arc2D | null] {
  const corner = intersectLines(lineA.start, lineA.end, lineB.start, lineB.end, false, false);
  if (!corner) throw new Error("Cannot fillet parallel or collinear lines.");
  if (radiusM <= LINEAR_TOL_M) {
    return [trimLineToPoint(lineA, corner, corner), trimLineToPoint(lineB, corner, corner), null];
  }
  const farA = dist2D(lineA.end, corner) >= dist2D(lineA.start, corner) ? lineA.end : lineA.start;
  const farB = dist2D(lineB.end, corner) >= dist2D(lineB.start, corner) ? lineB.end : lineB.start;
  const la = Math.max(1e-9, dist2D(corner, farA));
  const lb = Math.max(1e-9, dist2D(corner, farB));
  const ua: Point2D = [(farA[0] - corner[0]) / la, (farA[1] - corner[1]) / la];
  const ub: Point2D = [(farB[0] - corner[0]) / lb, (farB[1] - corner[1]) / lb];
  const cosAng = Math.max(-0.999999, Math.min(0.999999, ua[0] * ub[0] + ua[1] * ub[1]));
  const halfTheta = 0.5 * Math.acos(cosAng);
  const tanDist = radiusM / Math.tan(halfTheta);
  const tA: Point2D = [corner[0] + tanDist * ua[0], corner[1] + tanDist * ua[1]];
  const tB: Point2D = [corner[0] + tanDist * ub[0], corner[1] + tanDist * ub[1]];
  const bisX = ua[0] + ub[0];
  const bisY = ua[1] + ub[1];
  const bisLen = Math.max(1e-9, Math.hypot(bisX, bisY));
  const centerDist = radiusM / Math.sin(halfTheta);
  const center: Point2D = [corner[0] + centerDist * (bisX / bisLen), corner[1] + centerDist * (bisY / bisLen)];
  const angA = (Math.atan2(tA[1] - center[1], tA[0] - center[0]) * 180) / Math.PI;
  const angB = (Math.atan2(tB[1] - center[1], tB[0] - center[0]) * 180) / Math.PI;
  const ccwAB = ((angB - angA) % 360 + 360) % 360;
  const [startDeg, endDeg] = ccwAB <= 180 ? [angA, angB] : [angB, angA];
  const filletArc: Arc2D = {
    entity_id: newEntityId("arc"),
    kind: "arc",
    layer: lineA.layer,
    sheet_id: lineA.sheet_id,
    center,
    radius_m: radiusM,
    start_deg: startDeg,
    end_deg: endDeg,
  };
  return [trimLineToPoint(lineA, corner, tA), trimLineToPoint(lineB, corner, tB), filletArc];
}

function chamferLinesLocal(
  lineA: Line2D,
  lineB: Line2D,
  distA: number,
  distB?: number,
): [Line2D, Line2D, Line2D] {
  const db = distB ?? distA;
  const corner = intersectLines(lineA.start, lineA.end, lineB.start, lineB.end, false, false);
  if (!corner) throw new Error("Cannot chamfer parallel or collinear lines.");
  const farA = dist2D(lineA.end, corner) >= dist2D(lineA.start, corner) ? lineA.end : lineA.start;
  const farB = dist2D(lineB.end, corner) >= dist2D(lineB.start, corner) ? lineB.end : lineB.start;
  const la = Math.max(1e-9, dist2D(corner, farA));
  const lb = Math.max(1e-9, dist2D(corner, farB));
  const ua: Point2D = [(farA[0] - corner[0]) / la, (farA[1] - corner[1]) / la];
  const ub: Point2D = [(farB[0] - corner[0]) / lb, (farB[1] - corner[1]) / lb];
  const pA: Point2D = [corner[0] + distA * ua[0], corner[1] + distA * ua[1]];
  const pB: Point2D = [corner[0] + db * ub[0], corner[1] + db * ub[1]];
  const chamferSeg: Line2D = {
    entity_id: newEntityId("ln"),
    kind: "line",
    layer: lineA.layer,
    sheet_id: lineA.sheet_id,
    start: pA,
    end: pB,
  };
  return [trimLineToPoint(lineA, corner, pA), trimLineToPoint(lineB, corner, pB), chamferSeg];
}

function trimEntityLocal(
  target: CadEntity,
  cutters: readonly (CadEntity | Wall2D)[],
  pickPoint: Point2D,
): CadEntity[] {
  const hits: Point2D[] = [];
  for (const cutter of cutters) {
    if (cutter.entity_id === target.entity_id) continue;
    hits.push(...intersectEntities(target, cutter));
  }
  if (hits.length === 0) return [structuredClone(target)];

  if (target.kind === "line") {
    const dx = target.end[0] - target.start[0];
    const dy = target.end[1] - target.start[1];
    const l2 = dx * dx + dy * dy;
    if (l2 <= 1e-15) return [structuredClone(target)];

    const param = (pt: Point2D) =>
      Math.max(0, Math.min(1, ((pt[0] - target.start[0]) * dx + (pt[1] - target.start[1]) * dy) / l2));

    const rawTs = [0, 1, ...hits.map(param)].sort((a, b) => a - b);
    const ts: number[] = [];
    for (const t of rawTs) {
      if (ts.length === 0 || t - ts[ts.length - 1] > 1e-7) {
        ts.push(t);
      }
    }
    if (ts.length < 2) return [structuredClone(target)];

    const tPick = param(pickPoint);
    let chosenIdx = 0;
    let bestDist = Infinity;
    for (let i = 0; i < ts.length - 1; i++) {
      const mid = 0.5 * (ts[i] + ts[i + 1]);
      const d = Math.abs(tPick - mid);
      if (d < bestDist) {
        bestDist = d;
        chosenIdx = i;
      }
    }

    const ptAt = (t: number): Point2D => [target.start[0] + t * dx, target.start[1] + t * dy];
    if (chosenIdx === 0 && ts.length >= 3) {
      const out = structuredClone(target);
      out.start = ptAt(ts[1]);
      return [out];
    }
    if (chosenIdx === ts.length - 2 && ts.length >= 3) {
      const out = structuredClone(target);
      out.end = ptAt(ts[ts.length - 2]);
      return [out];
    }
    if (ts.length >= 3) {
      // Split middle trim: retain BOTH left [0..t_a] and right [t_b..1] pieces
      const tA = ts[chosenIdx];
      const tB = ts[chosenIdx + 1];
      const left = structuredClone(target);
      left.end = ptAt(tA);
      const right = structuredClone(target);
      right.entity_id = newEntityId("ln");
      right.dxf_handle = null;
      right.start = ptAt(tB);
      return [left, right];
    }
    return [structuredClone(target)];
  }

  if (target.kind === "arc") {
    const sRad = (target.start_deg * Math.PI) / 180;
    const eRad = (target.end_deg * Math.PI) / 180;
    const twoPi = 2 * Math.PI;
    let sweep = ((normalizeAngle0To2Pi(eRad) - normalizeAngle0To2Pi(sRad)) % twoPi + twoPi) % twoPi;
    if (sweep <= ANGLE_TOL_RAD) sweep = twoPi;
    const arcRel = (pt: Point2D) => {
      const ang = Math.atan2(pt[1] - target.center[1], pt[0] - target.center[0]);
      return ((normalizeAngle0To2Pi(ang) - normalizeAngle0To2Pi(sRad)) % twoPi + twoPi) % twoPi;
    };
    const rawRels = [0, sweep, ...hits.map(arcRel).filter((r) => r <= sweep + 1e-6)].sort((a, b) => a - b);
    const rels: number[] = [];
    for (const r of rawRels) {
      if (rels.length === 0 || r - rels[rels.length - 1] > 1e-7) rels.push(r);
    }
    if (rels.length < 3) return [structuredClone(target)];
    const rPick = arcRel(pickPoint);
    let chosenIdx = 0;
    let bestDist = Infinity;
    for (let i = 0; i < rels.length - 1; i++) {
      const d = Math.abs(rPick - 0.5 * (rels[i] + rels[i + 1]));
      if (d < bestDist) {
        bestDist = d;
        chosenIdx = i;
      }
    }
    if (chosenIdx === 0) {
      const out = structuredClone(target);
      out.start_deg = ((sRad + rels[1]) * 180) / Math.PI;
      return [out];
    }
    if (chosenIdx === rels.length - 2) {
      const out = structuredClone(target);
      out.end_deg = ((sRad + rels[rels.length - 2]) * 180) / Math.PI;
      return [out];
    }
    const left = structuredClone(target);
    left.end_deg = ((sRad + rels[chosenIdx]) * 180) / Math.PI;
    const right = structuredClone(target);
    right.entity_id = newEntityId("arc");
    right.dxf_handle = null;
    right.start_deg = ((sRad + rels[chosenIdx + 1]) * 180) / Math.PI;
    return [left, right];
  }

  return [structuredClone(target)];
}

function extendEntityLocal(
  target: CadEntity,
  boundaries: readonly (CadEntity | Wall2D)[],
  pickPoint: Point2D,
): CadEntity {
  if (target.kind !== "line") return structuredClone(target);
  const dx = target.end[0] - target.start[0];
  const dy = target.end[1] - target.start[1];
  const L = Math.hypot(dx, dy);
  if (L <= LINEAR_TOL_M) return structuredClone(target);

  const extendEnd = dist2D(pickPoint, target.end) <= dist2D(pickPoint, target.start);
  const candidates: Array<{ distParam: number; pt: Point2D }> = [];

  for (const bnd of boundaries) {
    if (bnd.entity_id === target.entity_id) continue;
    if (bnd.kind === "circle") {
      for (const hit of intersectLineCircle(target.start, target.end, bnd.center, bnd.radius_m, false)) {
        const t = ((hit[0] - target.start[0]) * dx + (hit[1] - target.start[1]) * dy) / (L * L);
        if (extendEnd && t > 1 + 1e-6) candidates.push({ distParam: t - 1, pt: hit });
        else if (!extendEnd && t < -1e-6) candidates.push({ distParam: -t, pt: hit });
      }
    } else {
      for (const [b0, b1] of getEntitySegmentsForIntersection(bnd)) {
        const hit = intersectLines(target.start, target.end, b0, b1, false, true);
        if (hit) {
          const t = ((hit[0] - target.start[0]) * dx + (hit[1] - target.start[1]) * dy) / (L * L);
          if (extendEnd && t > 1 + 1e-6) candidates.push({ distParam: t - 1, pt: hit });
          else if (!extendEnd && t < -1e-6) candidates.push({ distParam: -t, pt: hit });
        }
      }
    }
  }

  const out = structuredClone(target);
  if (candidates.length > 0) {
    candidates.sort((a, b) => a.distParam - b.distParam);
    if (extendEnd) out.end = candidates[0].pt;
    else out.start = candidates[0].pt;
  }
  return out;
}

function recomputeAssociativeDimensionsLocally(doc: CadDocumentV1, dirtyIds: Set<string>): void {
  if (dirtyIds.size === 0) return;
  const byId = new Map<string, CadEntity | Wall2D>();
  for (const w of doc.walls ?? []) byId.set(w.entity_id, w);
  for (const e of doc.entities) byId.set(e.entity_id, e);

  for (const e of doc.entities) {
    if (e.kind !== "dimension") continue;
    const assoc = e.associated_entity_ids ?? [];
    const touched = dirtyIds.has(e.entity_id) || assoc.some((hid) => dirtyIds.has(hid));
    if (!touched) continue;

    const hosts = assoc.map((hid) => byId.get(hid)).filter((h): h is CadEntity | Wall2D => Boolean(h));
    if (hosts.length === 1) {
      const h = hosts[0];
      if ((h.kind === "line" || h.kind === "wall") && (e.dim_kind === "aligned" || e.dim_kind === "linear")) {
        e.p1 = [...h.start];
        e.p2 = [...h.end];
      } else if (
        (h.kind === "circle" || h.kind === "arc") &&
        (e.dim_kind === "radial" || e.dim_kind === "radius" || e.dim_kind === "diameter")
      ) {
        e.p1 = [...h.center];
        e.p2 = [h.center[0] + h.radius_m, h.center[1]];
      }
    } else if (hosts.length >= 2) {
      const ha = hosts[0];
      const hb = hosts[1];
      if ((ha.kind === "line" || ha.kind === "wall") && (hb.kind === "line" || hb.kind === "wall")) {
        if (e.dim_kind === "angular") {
          e.p1 = [...ha.end];
          e.p2 = [...ha.start];
          e.p3 = [...hb.end];
        } else {
          e.p1 = [...ha.start];
          e.p2 = [...hb.start];
        }
      }
    }

    const meas = computeDimensionMeasurement(e);
    e.measured_value = Number(meas.value.toFixed(6));
    e.label_text = meas.label;
  }
}

export function applyOpsLocally(doc: CadDocumentV1, ops: readonly CadCommandOp[]): CadDocumentV1 {
  const next = structuredClone(doc);
  const walls = (next.walls = next.walls ?? []);
  const openings = (next.openings = next.openings ?? []);
  next.rooms = next.rooms ?? [];
  const constraints = (next.constraints = next.constraints ?? []);
  const dirtyIds = new Set<string>();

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
      case "add_ellipse":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("ell"),
          kind: "ellipse",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          center: [...op.center],
          major_axis: [...op.major_axis],
          ratio: op.ratio,
          start_param: op.start_param ?? 0,
          end_param: op.end_param ?? 2 * Math.PI,
        });
        break;
      case "add_bspline":
        next.entities.push({
          entity_id: op.entity_id ?? newEntityId("spl"),
          kind: "bspline",
          layer: op.layer ?? "0",
          sheet_id: op.sheet_id ?? next.active_sheet_id,
          control_points: op.control_points.map((p) => [...p]),
          degree: op.degree ?? 3,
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
          ...(op.path_points ? { path_points: op.path_points.map((p) => [...p] as Point2D) } : {}),
          ...(op.is_curved !== undefined ? { is_curved: op.is_curved } : {}),
          ...(op.pitch_deg !== undefined ? { pitch_deg: op.pitch_deg } : {}),
          ...(op.azimuth_deg !== undefined ? { azimuth_deg: op.azimuth_deg } : {}),
          ...(op.flipped !== undefined ? { flipped: op.flipped } : {}),
          ...(op.cut_depth_m !== undefined ? { cut_depth_m: op.cut_depth_m } : {}),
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
        for (let i = 0; i < walls.length; i++) {
          if (!idSet.has(walls[i].entity_id)) continue;
          walls[i] = mapEntityPoints(walls[i], (p) => translatePoint(p, op.dx, op.dy)) as Wall2D;
          dirtyIds.add(walls[i].entity_id);
        }
        for (let i = 0; i < next.entities.length; i++) {
          if (!idSet.has(next.entities[i].entity_id)) continue;
          next.entities[i] = mapEntityPoints(next.entities[i], (p) => translatePoint(p, op.dx, op.dy)) as CadEntity;
          dirtyIds.add(next.entities[i].entity_id);
        }
        break;
      }
      case "stretch_entities": {
        const idSet = new Set(op.entity_ids);
        const mode = op.endpoint_mode ?? (op.window_min && op.window_max ? "inside_window" : "end");
        const hasWin = Boolean(op.window_min && op.window_max);
        const wMinX = hasWin ? Math.min(op.window_min![0], op.window_max![0]) : 0;
        const wMaxX = hasWin ? Math.max(op.window_min![0], op.window_max![0]) : 0;
        const wMinY = hasWin ? Math.min(op.window_min![1], op.window_max![1]) : 0;
        const wMaxY = hasWin ? Math.max(op.window_min![1], op.window_max![1]) : 0;
        const inWin = (pt: Point2D) =>
          hasWin && pt[0] >= wMinX - 1e-9 && pt[0] <= wMaxX + 1e-9 && pt[1] >= wMinY - 1e-9 && pt[1] <= wMaxY + 1e-9;

        const stretchVertex = (pt: Point2D, isStart: boolean, isEnd: boolean): Point2D => {
          if (mode === "all") return translatePoint(pt, op.dx, op.dy);
          if (mode === "start") return isStart ? translatePoint(pt, op.dx, op.dy) : pt;
          if (mode === "end") return isEnd ? translatePoint(pt, op.dx, op.dy) : pt;
          return inWin(pt) ? translatePoint(pt, op.dx, op.dy) : pt;
        };

        for (const w of walls) {
          if (!idSet.has(w.entity_id)) continue;
          w.start = stretchVertex(w.start, true, false);
          w.end = stretchVertex(w.end, false, true);
          dirtyIds.add(w.entity_id);
        }
        for (const e of next.entities) {
          if (!idSet.has(e.entity_id)) continue;
          if (e.kind === "line" || e.kind === "section_cut_marker") {
            e.start = stretchVertex(e.start, true, false);
            e.end = stretchVertex(e.end, false, true);
          } else if (e.kind === "polyline") {
            const n = e.vertices.length;
            e.vertices = e.vertices.map((v, idx) => {
              const [nx, ny] = stretchVertex([v.x, v.y], idx === 0, idx === n - 1);
              return { ...v, x: nx, y: ny };
            });
          } else if (e.kind === "bspline") {
            const n = e.control_points.length;
            e.control_points = e.control_points.map((p, idx) => stretchVertex(p, idx === 0, idx === n - 1));
          } else if (e.kind === "dimension") {
            e.p1 = stretchVertex(e.p1, true, false);
            e.p2 = stretchVertex(e.p2, false, true);
            if (e.p3 && mode === "all") e.p3 = translatePoint(e.p3, op.dx, op.dy);
          } else if (e.kind === "leader") {
            const n = e.points.length;
            e.points = e.points.map((p, idx) => stretchVertex(p, idx === 0, idx === n - 1));
          } else if (e.kind === "revision_cloud") {
            const n = e.vertices.length;
            e.vertices = e.vertices.map((p, idx) => stretchVertex(p, idx === 0, idx === n - 1));
          } else if (e.kind === "circle" || e.kind === "arc" || e.kind === "ellipse" || e.kind === "detail_callout") {
            if (mode === "all" || (mode === "inside_window" && inWin(e.center))) {
              e.center = translatePoint(e.center, op.dx, op.dy);
            }
          } else if (e.kind === "text" || e.kind === "mtext") {
            if (mode === "all" || (mode === "inside_window" && inWin(e.position))) {
              e.position = translatePoint(e.position, op.dx, op.dy);
            }
          }
          dirtyIds.add(e.entity_id);
        }
        break;
      }
      case "copy_entities": {
        const idSet = new Set(op.entity_ids);
        for (const w of [...walls]) {
          if (!idSet.has(w.entity_id)) continue;
          const cloned = mapEntityPoints(w, (p) => translatePoint(p, op.dx, op.dy)) as Wall2D;
          cloned.entity_id = newEntityId("wall");
          cloned.dxf_handle = null;
          walls.push(cloned);
        }
        for (const e of [...next.entities]) {
          if (!idSet.has(e.entity_id)) continue;
          const cloned = mapEntityPoints(e, (p) => translatePoint(p, op.dx, op.dy)) as CadEntity;
          cloned.entity_id = newEntityId(e.kind);
          cloned.dxf_handle = null;
          next.entities.push(cloned);
        }
        break;
      }
      case "rotate_entities": {
        const idSet = new Set(op.entity_ids);
        for (let i = 0; i < walls.length; i++) {
          if (!idSet.has(walls[i].entity_id)) continue;
          walls[i] = mapEntityPoints(walls[i], (p) => rotatePoint(p, op.pivot, op.angle_deg), "rotate", op.angle_deg) as Wall2D;
          dirtyIds.add(walls[i].entity_id);
        }
        for (let i = 0; i < next.entities.length; i++) {
          if (!idSet.has(next.entities[i].entity_id)) continue;
          next.entities[i] = mapEntityPoints(
            next.entities[i],
            (p) => rotatePoint(p, op.pivot, op.angle_deg),
            "rotate",
            op.angle_deg,
          ) as CadEntity;
          dirtyIds.add(next.entities[i].entity_id);
        }
        break;
      }
      case "scale_entities": {
        if (op.factor > 0) {
          const idSet = new Set(op.entity_ids);
          for (let i = 0; i < walls.length; i++) {
            if (!idSet.has(walls[i].entity_id)) continue;
            walls[i] = mapEntityPoints(walls[i], (p) => scalePoint(p, op.pivot, op.factor), "scale", op.factor) as Wall2D;
            dirtyIds.add(walls[i].entity_id);
          }
          for (let i = 0; i < next.entities.length; i++) {
            if (!idSet.has(next.entities[i].entity_id)) continue;
            next.entities[i] = mapEntityPoints(
              next.entities[i],
              (p) => scalePoint(p, op.pivot, op.factor),
              "scale",
              op.factor,
            ) as CadEntity;
            dirtyIds.add(next.entities[i].entity_id);
          }
        }
        break;
      }
      case "mirror_entities": {
        const idSet = new Set(op.entity_ids);
        const keep = op.keep_original ?? true;
        for (let i = 0; i < walls.length; i++) {
          if (!idSet.has(walls[i].entity_id)) continue;
          const mirrored = mapEntityPoints(
            walls[i],
            (p) => mirrorPoint(p, op.axis_p1, op.axis_p2),
            "mirror",
          ) as Wall2D;
          if (keep) {
            mirrored.entity_id = newEntityId("wall");
            mirrored.dxf_handle = null;
            walls.push(mirrored);
          } else {
            walls[i] = mirrored;
            dirtyIds.add(walls[i].entity_id);
          }
        }
        const snapshotLen = next.entities.length;
        for (let i = 0; i < snapshotLen; i++) {
          if (!idSet.has(next.entities[i].entity_id)) continue;
          const mirrored = mapEntityPoints(
            next.entities[i],
            (p) => mirrorPoint(p, op.axis_p1, op.axis_p2),
            "mirror",
          ) as CadEntity;
          if (keep) {
            mirrored.entity_id = newEntityId(next.entities[i].kind);
            mirrored.dxf_handle = null;
            next.entities.push(mirrored);
          } else {
            next.entities[i] = mirrored;
            dirtyIds.add(next.entities[i].entity_id);
          }
        }
        break;
      }
      case "array_entities": {
        const idSet = new Set(op.entity_ids);
        const srcWalls = walls.filter((w) => idSet.has(w.entity_id));
        const srcEnts = next.entities.filter((e) => idSet.has(e.entity_id));
        if (op.array_kind === "rectangular") {
          const rows = op.rows ?? 1;
          const cols = op.cols ?? 1;
          const rSp = op.row_spacing_m ?? 1;
          const cSp = op.col_spacing_m ?? 1;
          for (let r = 0; r < rows; r++) {
            for (let c = 0; c < cols; c++) {
              if (r === 0 && c === 0) continue;
              const dx = c * cSp;
              const dy = r * rSp;
              for (const w of srcWalls) {
                const cloned = mapEntityPoints(w, (p) => translatePoint(p, dx, dy)) as Wall2D;
                cloned.entity_id = newEntityId("wall");
                cloned.dxf_handle = null;
                walls.push(cloned);
              }
              for (const e of srcEnts) {
                const cloned = mapEntityPoints(e, (p) => translatePoint(p, dx, dy)) as CadEntity;
                cloned.entity_id = newEntityId(e.kind);
                cloned.dxf_handle = null;
                next.entities.push(cloned);
              }
            }
          }
        } else {
          const count = op.count ?? 2;
          const center = op.center ?? [0, 0];
          const totalDeg = op.total_angle_deg ?? 360;
          if (count >= 2) {
            const step =
              Math.abs(Math.abs(totalDeg) - 360) <= 1e-6 ? totalDeg / count : totalDeg / (count - 1);
            for (let i = 1; i < count; i++) {
              const ang = i * step;
              for (const w of srcWalls) {
                const cloned = mapEntityPoints(w, (p) => rotatePoint(p, center, ang), "rotate", ang) as Wall2D;
                cloned.entity_id = newEntityId("wall");
                cloned.dxf_handle = null;
                walls.push(cloned);
              }
              for (const e of srcEnts) {
                const cloned = mapEntityPoints(e, (p) => rotatePoint(p, center, ang), "rotate", ang) as CadEntity;
                cloned.entity_id = newEntityId(e.kind);
                cloned.dxf_handle = null;
                next.entities.push(cloned);
              }
            }
          }
        }
        break;
      }
      case "offset_entity": {
        const target = next.entities.find((e) => e.entity_id === op.entity_id);
        if (target) {
          if (target.kind === "line") {
            const pts = offsetPolylineLocal([target.start, target.end], op.distance_m, op.side_point, false);
            next.entities.push({
              entity_id: newEntityId("ln"),
              kind: "line",
              layer: target.layer,
              sheet_id: target.sheet_id,
              start: pts[0],
              end: pts[1],
            });
          } else if (target.kind === "polyline") {
            const tess = tessellatePolyline(target.vertices, Boolean(target.closed), 0.01);
            const pts = offsetPolylineLocal(tess, op.distance_m, op.side_point, Boolean(target.closed));
            next.entities.push({
              entity_id: newEntityId("pl"),
              kind: "polyline",
              layer: target.layer,
              sheet_id: target.sheet_id,
              vertices: pts.map((p) => ({ x: p[0], y: p[1], bulge: 0 })),
              closed: Boolean(target.closed),
            });
          } else if (target.kind === "circle") {
            const dc = dist2D(op.side_point, target.center);
            const newR = Math.max(1e-4, target.radius_m + (dc < target.radius_m ? -op.distance_m : op.distance_m));
            next.entities.push({
              entity_id: newEntityId("cir"),
              kind: "circle",
              layer: target.layer,
              sheet_id: target.sheet_id,
              center: [...target.center],
              radius_m: newR,
            });
          }
        }
        break;
      }
      case "fillet_entities": {
        const idxA = next.entities.findIndex((e) => e.entity_id === op.entity_id_a);
        const idxB = next.entities.findIndex((e) => e.entity_id === op.entity_id_b);
        if (idxA >= 0 && idxB >= 0) {
          const entA = next.entities[idxA];
          const entB = next.entities[idxB];
          if (entA.kind === "line" && entB.kind === "line") {
            const [laNew, lbNew, arcNew] = filletLinesLocal(entA, entB, op.radius_m);
            next.entities[idxA] = laNew;
            next.entities[idxB] = lbNew;
            dirtyIds.add(laNew.entity_id);
            dirtyIds.add(lbNew.entity_id);
            if (arcNew) next.entities.push(arcNew);
          }
        }
        break;
      }
      case "chamfer_entities": {
        const idxA = next.entities.findIndex((e) => e.entity_id === op.entity_id_a);
        const idxB = next.entities.findIndex((e) => e.entity_id === op.entity_id_b);
        if (idxA >= 0 && idxB >= 0) {
          const entA = next.entities[idxA];
          const entB = next.entities[idxB];
          if (entA.kind === "line" && entB.kind === "line") {
            const [laNew, lbNew, chNew] = chamferLinesLocal(entA, entB, op.distance_a, op.distance_b);
            next.entities[idxA] = laNew;
            next.entities[idxB] = lbNew;
            dirtyIds.add(laNew.entity_id);
            dirtyIds.add(lbNew.entity_id);
            next.entities.push(chNew);
          }
        }
        break;
      }
      case "trim_entity": {
        const tIdx = next.entities.findIndex((e) => e.entity_id === op.target_id);
        if (tIdx >= 0) {
          const target = next.entities[tIdx];
          const cutterSet = new Set(op.cutting_ids);
          const cutters: Array<CadEntity | Wall2D> = [
            ...next.entities.filter((e) => cutterSet.has(e.entity_id)),
            ...walls.filter((w) => cutterSet.has(w.entity_id)),
          ];
          const pieces = trimEntityLocal(target, cutters, op.pick_point);
          if (pieces.length === 1) {
            next.entities[tIdx] = pieces[0];
          } else if (pieces.length > 1) {
            next.entities.splice(tIdx, 1, ...pieces);
          }
          dirtyIds.add(target.entity_id);
        }
        break;
      }
      case "extend_entity": {
        const tIdx = next.entities.findIndex((e) => e.entity_id === op.target_id);
        if (tIdx >= 0) {
          const target = next.entities[tIdx];
          const bndSet = new Set(op.boundary_ids);
          const boundaries: Array<CadEntity | Wall2D> = [
            ...next.entities.filter((e) => bndSet.has(e.entity_id)),
            ...walls.filter((w) => bndSet.has(w.entity_id)),
          ];
          next.entities[tIdx] = extendEntityLocal(target, boundaries, op.pick_point);
          dirtyIds.add(target.entity_id);
        }
        break;
      }
      case "delete_entities": {
        const idSet = new Set(op.entity_ids);
        next.entities = next.entities.filter((e) => !idSet.has(e.entity_id));
        next.walls = walls.filter((w) => !idSet.has(w.entity_id));
        next.openings = openings.filter((o) => !idSet.has(o.entity_id) && !idSet.has(o.host_wall_id));
        for (const eid of idSet) dirtyIds.add(eid);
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

  recomputeAssociativeDimensionsLocally(next, dirtyIds);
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
  diffMeta?: { addedIds?: string[]; modifiedIds?: string[]; removedIds?: string[] },
): OptimisticCadState {
  return {
    ...state,
    ghostProposal: {
      proposalId,
      label,
      ops: [...ops],
      previewDoc: applyOpsLocally(state.previewDoc, ops),
      createdAt: new Date().toISOString(),
      ...(diffMeta?.addedIds ? { addedIds: diffMeta.addedIds } : {}),
      ...(diffMeta?.modifiedIds ? { modifiedIds: diffMeta.modifiedIds } : {}),
      ...(diffMeta?.removedIds ? { removedIds: diffMeta.removedIds } : {}),
    },
  };
}

function pointToSegmentDistance(p: Point2D, a: Point2D, b: Point2D): number {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const l2 = dx * dx + dy * dy;
  if (l2 <= 1e-16) return dist2D(p, a);
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2));
  return Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy));
}

function wallSolidSegmentsAndDoors(
  walls: readonly Wall2D[],
  openings: readonly Opening2D[],
): {
  solidSegs: Array<{ a: Point2D; b: Point2D; halfThick: number }>;
  doorCenters: Map<string, Point2D>;
} {
  const solidSegs: Array<{ a: Point2D; b: Point2D; halfThick: number }> = [];
  const doorCenters = new Map<string, Point2D>();
  const openingsByWall = new Map<string, Opening2D[]>();

  for (const op of openings) {
    const arr = openingsByWall.get(op.host_wall_id) ?? [];
    arr.push(op);
    openingsByWall.set(op.host_wall_id, arr);
  }

  for (const w of walls) {
    const dx = w.end[0] - w.start[0];
    const dy = w.end[1] - w.start[1];
    const len = Math.hypot(dx, dy);
    if (len <= 1e-6) continue;
    const ux = dx / len;
    const uy = dy / len;
    const halfThick = Math.max(0.05, w.thickness_m * 0.5);
    const wOps = openingsByWall.get(w.entity_id) ?? [];
    const gaps: Array<[number, number]> = [];

    for (const op of wOps) {
      const centerDist = op.offset_reference === "start" ? op.offset_m : 0.5 * len + op.offset_m;
      const clampedCenter = Math.max(0, Math.min(len, centerDist));
      if (op.opening_kind === "door" || op.opening_kind === "opening") {
        doorCenters.set(op.entity_id, [w.start[0] + clampedCenter * ux, w.start[1] + clampedCenter * uy]);
        const s0 = Math.max(0, clampedCenter - op.width_m * 0.5);
        const s1 = Math.min(len, clampedCenter + op.width_m * 0.5);
        if (s1 > s0 + 1e-4) gaps.push([s0, s1]);
      }
    }

    if (gaps.length === 0) {
      solidSegs.push({ a: w.start, b: w.end, halfThick });
      continue;
    }

    gaps.sort((a, b) => a[0] - b[0]);
    let cur = 0;
    for (const [g0, g1] of gaps) {
      if (g0 > cur + 1e-4) {
        solidSegs.push({
          a: [w.start[0] + cur * ux, w.start[1] + cur * uy],
          b: [w.start[0] + g0 * ux, w.start[1] + g0 * uy],
          halfThick,
        });
      }
      cur = Math.max(cur, g1);
    }
    if (len > cur + 1e-4) {
      solidSegs.push({
        a: [w.start[0] + cur * ux, w.start[1] + cur * uy],
        b: w.end,
        halfThick,
      });
    }
  }

  return { solidSegs, doorCenters };
}

export function compute2DCodeSummary(doc: CadDocumentV1): {
  adaCircles: Array<{ center: Point2D; radius_m: number; ok: boolean; label: string }>;
  egressPaths: Array<{ points: Point2D[]; length_m: number; ok: boolean; status?: "pass" | "fail" | "pending" }>;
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

  const egressPaths: Array<{
    points: Point2D[];
    length_m: number;
    ok: boolean;
    status?: "pass" | "fail" | "pending";
  }> = [];

  if (adaCircles.length > 0) {
    if (doors.length === 0) {
      egressPaths.push({
        points: [adaCircles[0].center],
        length_m: 0,
        ok: false,
        status: "pending",
      });
    } else {
      const explicitExits = doors.filter((d) => d.is_exit);
      const targetExits = explicitExits.length > 0 ? explicitExits : doors;
      const { solidSegs, doorCenters } = wallSolidSegmentsAndDoors(walls, openings);

      const validExits = targetExits
        .map((d) => ({ door: d, pt: doorCenters.get(d.entity_id) }))
        .filter((item): item is { door: Opening2D; pt: Point2D } => Boolean(item.pt));

      if (validExits.length === 0) {
        egressPaths.push({
          points: [adaCircles[0].center],
          length_m: 0,
          ok: false,
          status: "pending",
        });
      } else {
        // Compute grid bounds covering walls, rooms, and doors
        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        const expand = (p: Point2D) => {
          if (p[0] < minX) minX = p[0];
          if (p[1] < minY) minY = p[1];
          if (p[0] > maxX) maxX = p[0];
          if (p[1] > maxY) maxY = p[1];
        };
        for (const w of walls) {
          expand(w.start);
          expand(w.end);
        }
        for (const a of adaCircles) expand(a.center);
        for (const ex of validExits) expand(ex.pt);
        minX -= 1.0;
        minY -= 1.0;
        maxX += 1.0;
        maxY += 1.0;

        const span = Math.max(1.0, maxX - minX, maxY - minY);
        const step = Math.max(0.25, span / 64);
        const nx = Math.max(4, Math.min(80, Math.ceil((maxX - minX) / step) + 1));
        const ny = Math.max(4, Math.min(80, Math.ceil((maxY - minY) / step) + 1));
        const stepX = (maxX - minX) / Math.max(1, nx - 1);
        const stepY = (maxY - minY) / Math.max(1, ny - 1);

        const toCell = (p: Point2D): [number, number] => [
          Math.max(0, Math.min(nx - 1, Math.round((p[0] - minX) / stepX))),
          Math.max(0, Math.min(ny - 1, Math.round((p[1] - minY) / stepY))),
        ];
        const cellXY = (ix: number, iy: number): Point2D => [minX + ix * stepX, minY + iy * stepY];

        const total = nx * ny;
        const blocked = new Uint8Array(total);
        for (let ix = 0; ix < nx; ix++) {
          const cx = minX + ix * stepX;
          for (let iy = 0; iy < ny; iy++) {
            const cy = minY + iy * stepY;
            for (let s = 0; s < solidSegs.length; s++) {
              const seg = solidSegs[s];
              if (pointToSegmentDistance([cx, cy], seg.a, seg.b) <= Math.max(seg.halfThick * 0.85, step * 0.35)) {
                blocked[ix * ny + iy] = 1;
                break;
              }
            }
          }
        }

        // Keep doorways/openings passable
        for (const dPt of doorCenters.values()) {
          const [dx, dy] = toCell(dPt);
          for (let ox = -1; ox <= 1; ox++) {
            for (let oy = -1; oy <= 1; oy++) {
              const cx = dx + ox;
              const cy = dy + oy;
              if (cx >= 0 && cx < nx && cy >= 0 && cy < ny) {
                blocked[cx * ny + cy] = 0;
              }
            }
          }
        }

        const distGrid = new Float64Array(total).fill(Infinity);
        const parent = new Int32Array(total).fill(-1);
        const exitIdxAt = new Int32Array(total).fill(-1);
        const heap: Array<{ d: number; idx: number }> = [];
        const heapPush = (d: number, idx: number) => {
          heap.push({ d, idx });
          let i = heap.length - 1;
          while (i > 0) {
            const p = (i - 1) >> 1;
            if (heap[p].d <= heap[i].d) break;
            const tmp = heap[p];
            heap[p] = heap[i];
            heap[i] = tmp;
            i = p;
          }
        };
        const heapPop = (): { d: number; idx: number } | undefined => {
          if (heap.length === 0) return undefined;
          const top = heap[0];
          const last = heap.pop()!;
          if (heap.length > 0) {
            heap[0] = last;
            let i = 0;
            while (true) {
              const l = 2 * i + 1;
              const r = l + 1;
              let s = i;
              if (l < heap.length && heap[l].d < heap[s].d) s = l;
              if (r < heap.length && heap[r].d < heap[s].d) s = r;
              if (s === i) break;
              const tmp = heap[i];
              heap[i] = heap[s];
              heap[s] = tmp;
              i = s;
            }
          }
          return top;
        };

        for (let ei = 0; ei < validExits.length; ei++) {
          const [sx, sy] = toCell(validExits[ei].pt);
          const sIdx = sx * ny + sy;
          blocked[sIdx] = 0;
          distGrid[sIdx] = 0;
          exitIdxAt[sIdx] = ei;
          heapPush(0, sIdx);
        }

        const dirs: Array<[number, number, number]> = [
          [-1, 0, stepX],
          [1, 0, stepX],
          [0, -1, stepY],
          [0, 1, stepY],
          [-1, -1, Math.hypot(stepX, stepY)],
          [1, -1, Math.hypot(stepX, stepY)],
          [-1, 1, Math.hypot(stepX, stepY)],
          [1, 1, Math.hypot(stepX, stepY)],
        ];

        while (heap.length > 0) {
          const cur = heapPop()!;
          if (cur.d > distGrid[cur.idx] + 1e-9) continue;
          const ix = Math.floor(cur.idx / ny);
          const iy = cur.idx % ny;
          for (const [dx, dy, cost] of dirs) {
            const nxI = ix + dx;
            const nyI = iy + dy;
            if (nxI < 0 || nxI >= nx || nyI < 0 || nyI >= ny) continue;
            const nIdx = nxI * ny + nyI;
            if (blocked[nIdx]) continue;
            if (dx !== 0 && dy !== 0 && (blocked[(ix + dx) * ny + iy] || blocked[ix * ny + (iy + dy)])) {
              continue;
            }
            const nd = cur.d + cost;
            if (nd < distGrid[nIdx] - 1e-9) {
              distGrid[nIdx] = nd;
              parent[nIdx] = cur.idx;
              exitIdxAt[nIdx] = exitIdxAt[cur.idx];
              heapPush(nd, nIdx);
            }
          }
        }

        const losClear = (a: Point2D, b: Point2D): boolean => {
          for (let s = 0; s < solidSegs.length; s++) {
            const seg = solidSegs[s];
            if (intersectLines(a, b, seg.a, seg.b, true, true, 1e-5)) {
              return false;
            }
          }
          return true;
        };

        const startPt = adaCircles[0].center;
        let [rx, ry] = toCell(startPt);
        if (blocked[rx * ny + ry] || !Number.isFinite(distGrid[rx * ny + ry])) {
          let bestCell: [number, number] | null = null;
          let bestD = Infinity;
          for (let ix = Math.max(0, rx - 3); ix <= Math.min(nx - 1, rx + 3); ix++) {
            for (let iy = Math.max(0, ry - 3); iy <= Math.min(ny - 1, ry + 3); iy++) {
              const idx = ix * ny + iy;
              if (!blocked[idx] && Number.isFinite(distGrid[idx])) {
                const cd = Math.hypot((ix - rx) * stepX, (iy - ry) * stepY);
                if (cd < bestD) {
                  bestD = cd;
                  bestCell = [ix, iy];
                }
              }
            }
          }
          if (bestCell) [rx, ry] = bestCell;
        }

        const startIdx = rx * ny + ry;
        if (!Number.isFinite(distGrid[startIdx])) {
          // Unreachable (walled off without doorway)
          const closestEx = validExits.reduce((best, cur) =>
            dist2D(startPt, cur.pt) < dist2D(startPt, best.pt) ? cur : best,
          );
          egressPaths.push({
            points: [startPt, closestEx.pt],
            length_m: Infinity,
            ok: false,
            status: "fail",
          });
        } else {
          const rawPts: Point2D[] = [startPt];
          let curIdx = startIdx;
          let guard = 0;
          while (curIdx >= 0 && guard++ < total) {
            const ix = Math.floor(curIdx / ny);
            const iy = curIdx % ny;
            rawPts.push(cellXY(ix, iy));
            curIdx = parent[curIdx];
          }
          const matchedExit = validExits[Math.max(0, exitIdxAt[startIdx])];
          rawPts.push(matchedExit.pt);

          // Line-of-sight smoothing
          const smoothed: Point2D[] = [rawPts[0]];
          let pIdx = 0;
          while (pIdx < rawPts.length - 1) {
            let far = rawPts.length - 1;
            while (far > pIdx + 1 && !losClear(rawPts[pIdx], rawPts[far])) {
              far--;
            }
            smoothed.push(rawPts[far]);
            pIdx = far;
          }

          let len = 0;
          for (let i = 0; i < smoothed.length - 1; i++) {
            len += dist2D(smoothed[i], smoothed[i + 1]);
          }
          const doorWidthOk = matchedExit.door.width_m >= 0.75;
          const ok = len <= 30.0 && doorWidthOk;
          egressPaths.push({
            points: smoothed,
            length_m: len,
            ok,
            status: ok ? "pass" : "fail",
          });
        }
      }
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
