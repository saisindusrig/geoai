"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Eye, EyeOff, Lock, RefreshCw, Sparkles } from "lucide-react";
import {
  applyOpsLocally,
  applyOptimisticPreview,
  applyOrthoOrPolar,
  createDefaultCadDocument,
  createOptimisticState,
  dist2D,
  parseCommandLine,
  setGhostProposalPreview,
  type CadCommandOp,
  type CadDocumentV1,
  type CadSheetSpec,
  type OptimisticCadState,
  type OsnapHit,
  type Point2D,
} from "@/lib/arch-cad-kernel";
import { ArchSpatialIndex } from "@/lib/arch-cad-spatial";
import { createArchCadWorkerClient, type ArchCadWorkerClient } from "@/lib/arch-cad-worker";
import { computeDocumentCacheKey } from "@/lib/arch-cad-worker-core";
import {
  cad2dApi,
  Cad2DApiError,
  getDesktopCad2DBridge,
  subscribeCad2DEvents,
  type Cad2DBimSyncPreviewResponse,
  type Cad2DEngineInfo,
  type CadLockRecord,
  type Federated2DUnderlayPrimitive,
  type RepairPreview,
  type Staged2DDiffMetadata,
} from "@/lib/cad2d-api";
import type { AmbientFindingContract } from "@/lib/generated/stage1";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import { publishAssistant2DState, type StudioId } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import {
  computeFitCamera,
  renderArch2DCanvas,
  screenToWorld,
  worldToScreen,
  type Arch2DCamera,
} from "./arch-cad/Arch2DCanvasEngine";
import { Arch2DWebGLRenderer } from "./arch-cad/Arch2DWebGLRenderer";
import Arch2DDraftToolbar, { type Arch2DToolId } from "./arch-cad/Arch2DDraftToolbar";
import Arch2DCommandBar from "./arch-cad/Arch2DCommandBar";
import Arch2DStatusBar from "./arch-cad/Arch2DStatusBar";
import Arch2DSheetPanel from "./arch-cad/Arch2DSheetPanel";
import Arch2DEngineExportBar from "./arch-cad/Arch2DEngineExportBar";
import CadCraftWasmPane from "./arch-cad/CadCraftWasmPane";
import VisualConflictPicker from "./VisualConflictPicker";

export interface Studio2DWorkbenchProps {
  studioId?: StudioId;
  projectId: number;
  editableModel?: EditableModelDocument | null;
  selectedComponentIds?: string[];
  onSelectComponent?: (componentId: string | null) => void;
  onModelSynced?: () => void;
  onDraftSynced?: () => void;
  federatedUnderlay?: readonly Federated2DUnderlayPrimitive[] | null;
  federatedUnderlayOpacity?: number;
}

const MAX_PROJECTED_3D_OPS = 120;

const STUDIO_UNDERLAY_COLORS: Record<StudioId, string> = {
  architecture: "#0f766e",
  structural: "#1d4ed8",
  mepf: "#b45309",
  civil: "#047857",
};

const STUDIO_DEFAULT_LAYERS: Record<StudioId, { general: string; primary: string; revcloud: string; dims: string; anno: string }> = {
  architecture: { general: "0", primary: "A-WALL", revcloud: "A-REVCLOUD", dims: "A-DIMS", anno: "A-ANNO-SYMB" },
  structural: { general: "S-GRID", primary: "S-BEAM", revcloud: "S-REVCLOUD", dims: "S-DIMS", anno: "S-ANNO-SYMB" },
  mepf: { general: "M-HVAC-DUCT", primary: "M-HVAC-DUCT", revcloud: "M-REVCLOUD", dims: "M-DIMS", anno: "M-ANNO-SYMB" },
  civil: { general: "C-ALGN", primary: "C-CORR", revcloud: "C-REVCLOUD", dims: "C-DIMS", anno: "C-ANNO-SYMB" },
};

export interface ThreePointArcResult {
  center: Point2D;
  radius_m: number;
  start_deg: number;
  end_deg: number;
}

/**
 * Computes circumcircle arc parameters from 3 points (start, through, end)
 * oriented for counter-clockwise tessellation (`tessellateArc`) passing through `through`.
 */
export function computeThreePointArc(
  start: Point2D,
  through: Point2D,
  end: Point2D,
): ThreePointArcResult | null {
  const [x1, y1] = start;
  const [x2, y2] = through;
  const [x3, y3] = end;

  const denom = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2));
  if (!Number.isFinite(denom) || Math.abs(denom) <= 1e-9) {
    return null;
  }

  const s1 = x1 * x1 + y1 * y1;
  const s2 = x2 * x2 + y2 * y2;
  const s3 = x3 * x3 + y3 * y3;
  const cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / denom;
  const cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / denom;
  const radius = Math.hypot(x1 - cx, y1 - cy);
  if (!Number.isFinite(radius) || radius <= 1e-4) {
    return null;
  }

  const normDeg = (deg: number) => ((deg % 360) + 360) % 360;
  const a1 = normDeg((Math.atan2(y1 - cy, x1 - cx) * 180) / Math.PI);
  const a2 = normDeg((Math.atan2(y2 - cy, x2 - cx) * 180) / Math.PI);
  const a3 = normDeg((Math.atan2(y3 - cy, x3 - cx) * 180) / Math.PI);

  const ccwDelta = (from: number, to: number) => ((to - from) % 360 + 360) % 360;
  const isCcwOrder = ccwDelta(a1, a2) < ccwDelta(a1, a3);

  return {
    center: [cx, cy],
    radius_m: radius,
    start_deg: isCcwOrder ? a1 : a3,
    end_deg: isCcwOrder ? a3 : a1,
  };
}

function pickIsoLayerForComponent(comp: EditableModelComponent, studioId: StudioId = "architecture"): string {
  const cat = (comp.category ?? "").toLowerCase();
  const name = (comp.name ?? "").toLowerCase();
  if (studioId === "structural") {
    if (cat.includes("column") || name.includes("column")) return "S-COLS";
    if (cat.includes("beam") || name.includes("beam") || cat.includes("rafter")) return "S-BEAM";
    if (cat.includes("slab") || name.includes("slab") || cat.includes("floor")) return "S-SLAB";
    if (cat.includes("footing") || cat.includes("foundation") || cat.includes("pile")) return "S-FNDN";
    return "S-GRID";
  }
  if (studioId === "mepf") {
    if (cat.includes("duct") || name.includes("duct") || name.includes("hvac")) return "M-HVAC-DUCT";
    if (cat.includes("pipe") || name.includes("pipe") || cat.includes("fire")) return "P-PIPE";
    if (cat.includes("tray") || cat.includes("cable") || name.includes("power")) return "E-CABL-TRAY";
    return "M-EQPT";
  }
  if (studioId === "civil") {
    if (cat.includes("road") || cat.includes("corridor") || name.includes("corridor")) return "C-CORR";
    if (cat.includes("drain") || cat.includes("culvert") || name.includes("storm")) return "C-STRM";
    if (cat.includes("retaining") || name.includes("retaining")) return "C-WALL-RETN";
    if (cat.includes("borehole") || cat.includes("geotech")) return "G-BORE";
    return "C-ALGN";
  }
  if (cat.includes("wall") || name.includes("wall")) {
    return name.includes("interior") || name.includes("partition") ? "A-WALL-INTR" : "A-WALL";
  }
  if (cat.includes("door") || name.includes("door")) return "A-DOOR";
  if (cat.includes("window") || cat.includes("glaz") || name.includes("window")) return "A-GLAZ";
  if (cat.includes("room") || cat.includes("zone") || cat.includes("space")) return "A-AREA-IDEN";
  if (
    cat.includes("column") ||
    cat.includes("beam") ||
    cat.includes("slab") ||
    cat.includes("foundation") ||
    cat.includes("footing") ||
    cat.includes("pile") ||
    cat.includes("frame") ||
    cat.includes("struct") ||
    cat.includes("grid")
  ) {
    return "A-GRID";
  }
  return "0";
}

function transformLocalXY(
  lx: number,
  ly: number,
  pos: readonly [number, number, number],
  rotZDeg: number,
  scale: readonly [number, number, number],
): Point2D {
  const sx = lx * (Number.isFinite(scale[0]) ? scale[0] : 1);
  const sy = ly * (Number.isFinite(scale[1]) ? scale[1] : 1);
  const rad = ((Number.isFinite(rotZDeg) ? rotZDeg : 0) * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  return [pos[0] + sx * c - sy * s, pos[1] + sx * s + sy * c];
}

/**
 * Deterministically projects real 3D EditableModelDocument components onto the
 * ENU XY drafting plane as schema-valid CadCommandOp items.
 */
export function project3DModelToCadOps(
  model: EditableModelDocument | null | undefined,
  activeSheetId: string,
  studioId: StudioId = "architecture",
): CadCommandOp[] {
  if (!model || !Array.isArray(model.components) || model.components.length === 0) {
    return [];
  }

  const ops: CadCommandOp[] = [];
  for (const comp of model.components) {
    if (ops.length >= MAX_PROJECTED_3D_OPS) break;
    if (!comp || comp.visible === false || !comp.geometry) continue;

    const pos = comp.transform?.position ?? [0, 0, 0];
    const rotDeg = comp.transform?.rotation_deg ?? [0, 0, 0];
    const scale = comp.transform?.scale ?? [1, 1, 1];
    if (!Number.isFinite(pos[0]) || !Number.isFinite(pos[1])) continue;

    const geom = comp.geometry;
    const layer = pickIsoLayerForComponent(comp, studioId);
    const cat = (comp.category ?? "").toLowerCase();
    const name = (comp.name ?? "").toLowerCase();

    if (geom.kind === "box" || geom.kind === "extrusion") {
      if (geom.kind === "extrusion" && Array.isArray(geom.footprint_xy) && geom.footprint_xy.length >= 3) {
        const verts = geom.footprint_xy
          .filter((p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]))
          .map((p) => {
            const [x, y] = transformLocalXY(p[0], p[1], pos, rotDeg[2], scale);
            return { x, y, bulge: 0 };
          });
        if (verts.length >= 3) {
          ops.push({
            op: "add_polyline",
            sheet_id: activeSheetId,
            layer,
            vertices: verts,
            closed: true,
          });
        }
        continue;
      }

      if (!Array.isArray(geom.size) || geom.size.length < 3) continue;
      const sx = Math.abs(geom.size[0] * (Number.isFinite(scale[0]) ? scale[0] : 1));
      const sy = Math.abs(geom.size[1] * (Number.isFinite(scale[1]) ? scale[1] : 1));
      const sz = Math.abs(geom.size[2] * (Number.isFinite(scale[2]) ? scale[2] : 1));
      if (!Number.isFinite(sx) || !Number.isFinite(sy) || !Number.isFinite(sz)) continue;
      if (sx < 0.02 || sy < 0.02) continue;

      const isWall = cat.includes("wall") || name.includes("wall");
      const minDim = Math.min(sx, sy);
      const maxDim = Math.max(sx, sy);
      if (isWall && minDim <= 1.2 && maxDim >= 0.4) {
        const alongX = sx >= sy;
        const p0 = alongX
          ? transformLocalXY(-geom.size[0] * 0.5, 0, pos, rotDeg[2], scale)
          : transformLocalXY(0, -geom.size[1] * 0.5, pos, rotDeg[2], scale);
        const p1 = alongX
          ? transformLocalXY(geom.size[0] * 0.5, 0, pos, rotDeg[2], scale)
          : transformLocalXY(0, geom.size[1] * 0.5, pos, rotDeg[2], scale);
        if (dist2D(p0, p1) >= 0.05) {
          ops.push({
            op: "add_wall",
            sheet_id: activeSheetId,
            layer,
            start: p0,
            end: p1,
            thickness_m: Math.max(0.05, minDim),
            height_m: Math.max(0.5, sz),
            is_exterior: layer === "A-WALL",
          });
          continue;
        }
      }

      const hx = geom.size[0] * 0.5;
      const hy = geom.size[1] * 0.5;
      const corners: Array<[number, number]> = [
        [-hx, -hy],
        [hx, -hy],
        [hx, hy],
        [-hx, hy],
      ];
      ops.push({
        op: "add_polyline",
        sheet_id: activeSheetId,
        layer,
        vertices: corners.map(([lx, ly]) => {
          const [x, y] = transformLocalXY(lx, ly, pos, rotDeg[2], scale);
          return { x, y, bulge: 0 };
        }),
        closed: true,
      });
    } else if (geom.kind === "cylinder" || geom.kind === "sweep") {
      if (!Array.isArray(geom.start) || !Array.isArray(geom.end) || !Number.isFinite(geom.radius_m) || geom.radius_m <= 0) {
        continue;
      }
      const p0 = transformLocalXY(geom.start[0], geom.start[1], pos, rotDeg[2], scale);
      const p1 = transformLocalXY(geom.end[0], geom.end[1], pos, rotDeg[2], scale);
      const rScaled = geom.radius_m * Math.max(0.01, Math.abs(Number.isFinite(scale[0]) ? scale[0] : 1));
      if (dist2D(p0, p1) < 0.05) {
        ops.push({
          op: "add_circle",
          sheet_id: activeSheetId,
          layer,
          center: [0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])],
          radius_m: Math.max(0.05, rScaled),
        });
      } else {
        ops.push({
          op: "add_line",
          sheet_id: activeSheetId,
          layer,
          start: p0,
          end: p1,
        });
      }
    } else if (geom.kind === "cad_mesh" && Array.isArray(geom.bounds_m) && geom.bounds_m.length >= 6) {
      const [minX, minY, , maxX, maxY] = geom.bounds_m;
      if ([minX, minY, maxX, maxY].every((v) => Number.isFinite(v)) && maxX - minX >= 0.05 && maxY - minY >= 0.05) {
        const corners: Array<[number, number]> = [
          [minX, minY],
          [maxX, minY],
          [maxX, maxY],
          [minX, maxY],
        ];
        ops.push({
          op: "add_polyline",
          sheet_id: activeSheetId,
          layer,
          vertices: corners.map(([lx, ly]) => {
            const [x, y] = transformLocalXY(lx, ly, pos, rotDeg[2], scale);
            return { x, y, bulge: 0 };
          }),
          closed: true,
        });
      }
    }
  }

  return ops;
}

function findBestFederatedOsnap(
  cursor: Point2D,
  underlayItems: readonly Federated2DUnderlayPrimitive[],
  toleranceM: number,
): OsnapHit | null {
  let best: OsnapHit | null = null;
  const check = (pt: Point2D, mode: OsnapHit["mode"], entityId: string) => {
    const d = dist2D(cursor, pt);
    if (d <= toleranceM && (!best || d < best.distance_m)) {
      best = { point: pt, mode, entity_id: entityId, distance_m: d };
    }
  };
  for (const item of underlayItems) {
    if (item.start && item.end) {
      check(item.start, "endpoint", item.id);
      check(item.end, "endpoint", item.id);
      check([0.5 * (item.start[0] + item.end[0]), 0.5 * (item.start[1] + item.end[1])], "midpoint", item.id);
    }
    if (item.center) {
      check(item.center, "center", item.id);
    }
    if (Array.isArray(item.vertices)) {
      for (const v of item.vertices) {
        check([v.x, v.y], "endpoint", item.id);
      }
    }
    if (
      item.kind === "rect" &&
      typeof item.x === "number" &&
      typeof item.y === "number" &&
      typeof item.width === "number" &&
      typeof item.height === "number"
    ) {
      check([item.x, item.y], "endpoint", item.id);
      check([item.x + item.width, item.y], "endpoint", item.id);
      check([item.x + item.width, item.y + item.height], "endpoint", item.id);
      check([item.x, item.y + item.height], "endpoint", item.id);
    }
  }
  return best;
}

function pickFederatedUnderlayAtPoint(
  pt: Point2D,
  underlayItems: readonly Federated2DUnderlayPrimitive[],
  tol = 0.45,
): Federated2DUnderlayPrimitive | null {
  for (const item of underlayItems) {
    if (item.start && item.end) {
      const dx = item.end[0] - item.start[0];
      const dy = item.end[1] - item.start[1];
      const lenSq = dx * dx + dy * dy;
      if (lenSq > 1e-12) {
        const t = Math.max(0, Math.min(1, ((pt[0] - item.start[0]) * dx + (pt[1] - item.start[1]) * dy) / lenSq));
        const proj: Point2D = [item.start[0] + t * dx, item.start[1] + t * dy];
        if (dist2D(pt, proj) <= tol) return item;
      }
    } else if (item.center && typeof item.radius_m === "number") {
      if (Math.abs(dist2D(pt, item.center) - item.radius_m) <= tol || dist2D(pt, item.center) <= item.radius_m) {
        return item;
      }
    } else if (
      item.kind === "rect" &&
      typeof item.x === "number" &&
      typeof item.y === "number" &&
      typeof item.width === "number" &&
      typeof item.height === "number"
    ) {
      if (
        pt[0] >= item.x - tol &&
        pt[0] <= item.x + item.width + tol &&
        pt[1] >= item.y - tol &&
        pt[1] <= item.y + item.height + tol
      ) {
        return item;
      }
    } else if (Array.isArray(item.vertices) && item.vertices.length >= 2) {
      for (let i = 0; i < item.vertices.length - 1; i++) {
        const a = item.vertices[i];
        const b = item.vertices[i + 1];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const lenSq = dx * dx + dy * dy;
        if (lenSq > 1e-12) {
          const t = Math.max(0, Math.min(1, ((pt[0] - a.x) * dx + (pt[1] - a.y) * dy) / lenSq));
          if (dist2D(pt, [a.x + t * dx, a.y + t * dy]) <= tol) return item;
        }
      }
    }
  }
  return null;
}

function renderFederated2DUnderlay(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  camera: Arch2DCamera,
  yUp: boolean,
  underlayItems: readonly Federated2DUnderlayPrimitive[],
  opacity: number,
): void {
  if (underlayItems.length === 0) return;
  const toScr = (pt: Point2D) => worldToScreen(pt, camera, width, height, yUp);

  ctx.save();
  ctx.globalAlpha = Math.max(0.1, Math.min(0.85, opacity));
  ctx.setLineDash([6, 4]);
  ctx.lineWidth = 1.25;

  for (const item of underlayItems) {
    const color = item.color_hex || STUDIO_UNDERLAY_COLORS[item.owner_studio] || "#64748b";
    ctx.strokeStyle = color;
    ctx.fillStyle = color;

    if ((item.kind === "line" || item.kind === "wall") && item.start && item.end) {
      const [ax, ay] = toScr(item.start);
      const [bx, by] = toScr(item.end);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(bx, by);
      ctx.stroke();
    } else if (item.kind === "circle" && item.center && typeof item.radius_m === "number") {
      const [cx, cy] = toScr(item.center);
      ctx.beginPath();
      ctx.arc(cx, cy, Math.max(2, item.radius_m * camera.pixelsPerMeter), 0, Math.PI * 2);
      ctx.stroke();
    } else if (item.kind === "rect" && typeof item.x === "number" && typeof item.y === "number" && typeof item.width === "number" && typeof item.height === "number") {
      const [p0x, p0y] = toScr([item.x, item.y]);
      const [p1x, p1y] = toScr([item.x + item.width, item.y + item.height]);
      ctx.strokeRect(
        Math.min(p0x, p1x),
        Math.min(p0y, p1y),
        Math.abs(p1x - p0x),
        Math.abs(p1y - p0y),
      );
    } else if (Array.isArray(item.vertices) && item.vertices.length >= 2) {
      ctx.beginPath();
      item.vertices.forEach((v, idx) => {
        const [sx, sy] = toScr([v.x, v.y]);
        if (idx === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      if (item.closed) ctx.closePath();
      ctx.stroke();
    }
  }

  ctx.restore();
}

const DEFAULT_BUILTIN_ENGINES: Cad2DEngineInfo[] = [
  {
    engine_id: "ezdxf",
    label: "ezdxf Built-in Kernel",
    license: "MIT",
    available: true,
    builtin: true,
    supported_formats: ["dxf"],
    binary_path: null,
  },
  {
    engine_id: "reportlab",
    label: "ReportLab Vector PDF Plotter",
    license: "BSD-3-Clause",
    available: true,
    builtin: true,
    supported_formats: ["pdf"],
    binary_path: null,
  },
  {
    engine_id: "struvocivil-svg",
    label: "StruvoCivil Vector SVG Plotter",
    license: "MIT",
    available: true,
    builtin: true,
    supported_formats: ["svg", "zip"],
    binary_path: null,
  },
];

export default function Studio2DWorkbench({
  studioId = "architecture",
  projectId,
  editableModel,
  selectedComponentIds,
  onSelectComponent,
  onModelSynced,
  onDraftSynced,
  federatedUnderlay: propFederatedUnderlay,
  federatedUnderlayOpacity = 0.35,
}: Studio2DWorkbenchProps) {
  const sectionClipLine = useProjectStore((s) => s.sectionClipLine);
  const setSectionClipLine = useProjectStore((s) => s.setSectionClipLine);
  const namedSectionPlanes = useProjectStore((s) => s.namedSectionPlanes);
  const activeSectionId = useProjectStore((s) => s.activeSectionId);
  const upsertNamedSectionPlane = useProjectStore((s) => s.upsertNamedSectionPlane);
  const setActiveSectionId = useProjectStore((s) => s.setActiveSectionId);
  const compareActive = useProjectStore((s) => s.compareActive);
  const compareMode = useProjectStore((s) => s.compareMode);
  const compareSplitRatio = useProjectStore((s) => s.compareSplitRatio);
  const activeRepairPreviewId = useProjectStore((s) => s.activeRepairPreviewId);
  const repairPreviewsById = useProjectStore((s) => s.repairPreviewsById);
  const setAmbientCheckResult = useProjectStore((s) => s.setAmbientCheckResult);
  const markRepairPreviewApplied = useProjectStore((s) => s.markRepairPreviewApplied);
  const dismissAmbientFinding = useProjectStore((s) => s.dismissAmbientFinding);
  const setCompareActive = useProjectStore((s) => s.setCompareActive);
  const setCompareMode = useProjectStore((s) => s.setCompareMode);
  const setActiveRepairPreviewId = useProjectStore((s) => s.setActiveRepairPreviewId);
  const setAmbientBusyFindingId = useProjectStore((s) => s.setAmbientBusyFindingId);
  const apiStudioId = studioId === "architecture" ? undefined : studioId;
  const studioLayers = STUDIO_DEFAULT_LAYERS[studioId] ?? STUDIO_DEFAULT_LAYERS.architecture;

  const [cadState, setCadState] = useState<OptimisticCadState>(() =>
    createOptimisticState(createDefaultCadDocument(), `"cad-${projectId}-0-init"`, 0),
  );
  const [locks, setLocks] = useState<CadLockRecord[]>([]);
  const [fetchedUnderlay, setFetchedUnderlay] = useState<Federated2DUnderlayPrimitive[]>([]);
  const [showUnderlay, setShowUnderlay] = useState(true);
  const [readOnlyNotice, setReadOnlyNotice] = useState<string | null>(null);
  const [engines, setEngines] = useState<Cad2DEngineInfo[]>(DEFAULT_BUILTIN_ENGINES);
  const [driftDetected, setDriftDetected] = useState(false);
  const [staleBanner, setStaleBanner] = useState<string | null>(null);
  const [enginePopoverMsg, setEnginePopoverMsg] = useState<string | null>(null);
  const [cmdError, setCmdError] = useState<string | null>(null);
  const [cmdStatus, setCmdStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [lastExportId, setLastExportId] = useState<string | null>(null);
  const [redoSteps, setRedoSteps] = useState(0);

  // Canvas & Tool State
  const [activeTool, setActiveTool] = useState<Arch2DToolId>("select");
  const [sectionLabel, setSectionLabel] = useState<"A-A" | "B-B" | "C-C">("A-A");
  const [curvedSectionMode, setCurvedSectionMode] = useState(false);
  const [sectionPitchDeg, setSectionPitchDeg] = useState(90);
  const deviceDarkMode = useDeviceDarkMode();
  const [whiteSheetPreview, setWhiteSheetPreview] = useState(false);
  const [printLight, setPrintLight] = useState(false);
  useEffect(() => {
    const onBeforePrint = () => setPrintLight(true);
    const onAfterPrint = () => setPrintLight(false);
    window.addEventListener("beforeprint", onBeforePrint);
    window.addEventListener("afterprint", onAfterPrint);
    return () => {
      window.removeEventListener("beforeprint", onBeforePrint);
      window.removeEventListener("afterprint", onAfterPrint);
    };
  }, []);
  // White-sheet preview only changes the sheet surface; surrounding canvas and tools keep following the device.
  // Print preview recolors both mat and sheet to crisp white + dark linework, then restores on afterprint.
  const darkMode = deviceDarkMode && !whiteSheetPreview && !printLight;
  const matDarkMode = deviceDarkMode && !printLight;
  const [snapEnabled, setSnapEnabled] = useState(true);
  const [gridEnabled, setGridEnabled] = useState(true);
  const [orthoEnabled, setOrthoEnabled] = useState(false);
  const [polarEnabled, setPolarEnabled] = useState(true);
  const [osnapEnabled, setOsnapEnabled] = useState(true);
  const [lwtEnabled, setLwtEnabled] = useState(true);
  const [adaEnabled, setAdaEnabled] = useState(studioId === "architecture");
  const [egressEnabled, setEgressEnabled] = useState(studioId === "architecture");
  const [wasmActive, setWasmActive] = useState(false);

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [draftPoints, setDraftPoints] = useState<Point2D[]>([]);
  const [cursorWorld, setCursorWorld] = useState<Point2D | null>(null);
  const [osnapHit, setOsnapHit] = useState<OsnapHit | null>(null);
  const [dynamicHud, setDynamicHud] = useState<{ lengthM: number; angleDeg: number } | null>(null);
  const [camera, setCamera] = useState<Arch2DCamera>(() =>
    computeFitCamera(createDefaultCadDocument().sheets![0], createDefaultCadDocument(), 720, 480),
  );
  const [viewportSize, setViewportSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  const [isNarrowPane, setIsNarrowPane] = useState(false);

  // BIM Sync State
  const [bimPreview, setBimPreview] = useState<Cad2DBimSyncPreviewResponse | null>(null);
  const [bimPreviewLoading, setBimPreviewLoading] = useState(false);
  const [bimCommitLoading, setBimCommitLoading] = useState(false);

  const workbenchRef = useRef<HTMLElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const glCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const glRendererRef = useRef<Arch2DWebGLRenderer | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const workerRef = useRef<ArchCadWorkerClient | null>(null);
  const syncedDocKeyRef = useRef<string | null>(null);
  const spatialIndexRef = useRef<ArchSpatialIndex>(ArchSpatialIndex.fromDocument(cadState.previewDoc));
  const panDragRef = useRef<{ startX: number; startY: number; origCX: number; origCY: number } | null>(null);
  const draggingSectionRef = useRef<boolean>(false);
  const userAdjustedCameraRef = useRef<boolean>(false);
  const lastPointRef = useRef<Point2D>([0, 0]);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  const activeUnderlay = useMemo<readonly Federated2DUnderlayPrimitive[]>(
    () => (propFederatedUnderlay !== undefined ? propFederatedUnderlay ?? [] : fetchedUnderlay),
    [propFederatedUnderlay, fetchedUnderlay],
  );

  const doc = cadState.previewDoc;
  const docKey = useMemo(
    () =>
      `${cadState.cadEtag}:${cadState.journalSeq}:${cadState.pendingCommandCount}:${computeDocumentCacheKey(doc)}`,
    [cadState.cadEtag, cadState.journalSeq, cadState.pendingCommandCount, doc],
  );
  const sheets = useMemo<CadSheetSpec[]>(
    () => (doc.sheets && doc.sheets.length > 0 ? doc.sheets : createDefaultCadDocument().sheets!),
    [doc.sheets],
  );
  const activeSheetId = doc.active_sheet_id ?? sheets[0].sheet_id;
  const activeSheet = useMemo(
    () => sheets.find((s) => s.sheet_id === activeSheetId) ?? sheets[0],
    [sheets, activeSheetId],
  );
  const ctbTable = activeSheet.plot_style ?? doc.plot_style_table ?? "monochrome.ctb";
  const projected3DOps = useMemo(
    () => project3DModelToCadOps(editableModel, activeSheetId, studioId),
    [editableModel, activeSheetId, studioId],
  );
  const isSheetEmpty = doc.entities.length === 0 && (doc.walls?.length ?? 0) === 0;

  // Sync external 3D selection -> 2D highlighted entity IDs
  useEffect(() => {
    if (!selectedComponentIds) return;
    const timer = window.setTimeout(() => {
      if (selectedComponentIds.length === 0) {
        setSelectedIds([]);
        return;
      }
      const selSet = new Set(selectedComponentIds);
      const matched: string[] = [];
      for (const w of doc.walls ?? []) {
        const uid = (w as { element_uid?: string }).element_uid ?? (w.xdata?.element_uid as string | undefined);
        if (selSet.has(w.entity_id) || (uid && selSet.has(uid))) matched.push(w.entity_id);
      }
      for (const ent of doc.entities) {
        const uid = (ent as { element_uid?: string }).element_uid ?? (ent.xdata?.element_uid as string | undefined);
        if (selSet.has(ent.entity_id) || (uid && selSet.has(uid))) matched.push(ent.entity_id);
      }
      setSelectedIds(matched);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [selectedComponentIds, doc.entities, doc.walls]);

  // Reset tool & notice when switching studios
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setActiveTool("select");
      setDraftPoints([]);
      setReadOnlyNotice(null);
      setAdaEnabled(studioId === "architecture");
      setEgressEnabled(studioId === "architecture");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [studioId]);

  const fitCameraToSheet = useCallback(
    (targetDoc = doc, targetSheet = activeSheet) => {
      const container = containerRef.current;
      const w = container && container.clientWidth > 0 ? container.clientWidth : viewportSize.w || 720;
      const h = container && container.clientHeight > 0 ? container.clientHeight : viewportSize.h || 480;
      userAdjustedCameraRef.current = false;
      setCamera(computeFitCamera(targetSheet, targetDoc, w, h));
    },
    [doc, activeSheet, viewportSize.w, viewportSize.h],
  );

  // Measure workbench width for narrow split-pane auto-collapse
  useEffect(() => {
    const el = workbenchRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const updateWidth = () => {
      const w = el.clientWidth;
      if (w > 0) setIsNarrowPane(w < 900);
    };
    updateWidth();
    const ro = new ResizeObserver(updateWidth);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Measure canvas container for crisp resizing + automatic Zoom-to-Fit until user pans/zooms
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const syncSize = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      if (w > 0 && h > 0) {
        setViewportSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
        if (!userAdjustedCameraRef.current) {
          setCamera(computeFitCamera(activeSheet, doc, w, h));
        }
      }
    };
    syncSize();
    const ro = new ResizeObserver(syncSize);
    ro.observe(el);
    return () => ro.disconnect();
  }, [wasmActive, activeSheet, doc]);

  // Reset auto-fit when switching sheets or paper scales
  useEffect(() => {
    userAdjustedCameraRef.current = false;
    const el = containerRef.current;
    const w = el && el.clientWidth > 0 ? el.clientWidth : 720;
    const h = el && el.clientHeight > 0 ? el.clientHeight : 480;
    setCamera(computeFitCamera(activeSheet, doc, w, h));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSheetId, activeSheet.scale_label, activeSheet.paper_size, activeSheet.orientation]);

  const runAmbientBackgroundCheck = useCallback(async () => {
    if (typeof cad2dApi.backgroundCheck !== "function") return;
    if (!Number.isSafeInteger(projectId) || projectId <= 0) return;
    try {
      const dismissedIds = useProjectStore.getState().dismissedFindingIds;
      const res = await cad2dApi.backgroundCheck(projectId, {
        studioId: apiStudioId,
        dismissedFindingIds: dismissedIds,
      });
      if (res && typeof res === "object" && Array.isArray(res.findings)) {
        setAmbientCheckResult(res);
      }
    } catch {
      // Optional / gated background check: never disrupt drafting on error
    }
  }, [projectId, apiStudioId, setAmbientCheckResult]);

  const refreshDocument = useCallback(async () => {
    try {
      const res = await (apiStudioId
        ? cad2dApi.getDocument(projectId, apiStudioId)
        : cad2dApi.getDocument(projectId));
      setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
      setLocks(res.locks ?? []);
      setDriftDetected(Boolean(res.drift_detected));
      setStaleBanner(null);
      void runAmbientBackgroundCheck();
    } catch {
      // Keep local default document if offline / unmounted test
    }
    if (propFederatedUnderlay === undefined && typeof cad2dApi.fetchFederated2DUnderlay === "function") {
      try {
        const ul = await cad2dApi.fetchFederated2DUnderlay(projectId, studioId);
        if (Array.isArray(ul?.items)) setFetchedUnderlay(ul.items);
      } catch {
        // Optional federated underlay endpoint
      }
    }
  }, [projectId, apiStudioId, studioId, propFederatedUnderlay, runAmbientBackgroundCheck]);

  // Initial load + Engine list + Underlay + SSE subscription
  useEffect(() => {
    let cancelled = false;
    const getDocPromise = apiStudioId
      ? cad2dApi.getDocument(projectId, apiStudioId)
      : cad2dApi.getDocument(projectId);
    void getDocPromise
      .then((res) => {
        if (cancelled) return;
        setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
        setLocks(res.locks ?? []);
        setDriftDetected(Boolean(res.drift_detected));
        setStaleBanner(null);
        void runAmbientBackgroundCheck();
      })
      .catch(() => {});

    const listEngPromise = apiStudioId
      ? cad2dApi.listEngines(projectId, apiStudioId)
      : cad2dApi.listEngines(projectId);
    void listEngPromise
      .then((res) => {
        if (!cancelled && Array.isArray(res.engines) && res.engines.length > 0) {
          setEngines(res.engines);
        }
      })
      .catch(() => {});

    if (propFederatedUnderlay === undefined && typeof cad2dApi.fetchFederated2DUnderlay === "function") {
      void cad2dApi
        .fetchFederated2DUnderlay(projectId, studioId)
        .then((res) => {
          if (!cancelled && Array.isArray(res?.items)) {
            setFetchedUnderlay(res.items);
          }
        })
        .catch(() => {});
    }

    const unsubscribe = subscribeCad2DEvents(projectId, {
      studioId: apiStudioId,
      onDeltaApplied: (ev) => {
        const seq = Number(ev.payload?.journal_seq ?? 0);
        if (seq > 0) {
          void refreshDocument();
        }
      },
      onCheckpointOrSync: () => {
        void refreshDocument();
      },
    });
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [projectId, apiStudioId, studioId, propFederatedUnderlay, refreshDocument, runAmbientBackgroundCheck]);

  // Web Worker tessellation & flat spatial index sync
  useEffect(() => {
    const client = createArchCadWorkerClient();
    workerRef.current = client;
    return () => {
      client.terminate();
      workerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const client = workerRef.current;
    if (!client) {
      spatialIndexRef.current = ArchSpatialIndex.fromDocument(doc);
      syncedDocKeyRef.current = docKey;
      return;
    }
    let cancelled = false;
    void client.tessellateAndIndex(doc, 0.005, docKey).then((res) => {
      if (!cancelled) {
        spatialIndexRef.current = res.index;
        syncedDocKeyRef.current = docKey;
      }
    });
    return () => {
      cancelled = true;
    };
  }, [doc, docKey]);

  // Optional WebGL2 Layer initialization
  useEffect(() => {
    const glCanvas = glCanvasRef.current;
    if (!glCanvas) return;
    const renderer = new Arch2DWebGLRenderer(glCanvas);
    glRendererRef.current = renderer.isSupported() ? renderer : null;
    return () => {
      renderer.dispose();
      glRendererRef.current = null;
    };
  }, []);

  // Canvas2D (+ optional WebGL2 + federated read-only underlay) render pass
  useEffect(() => {
    if (wasmActive) return;
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return;

    const w = Math.max(300, container.clientWidth || 720);
    const h = Math.max(240, container.clientHeight || 480);
    const dpr = typeof window !== "undefined" ? Math.min(2, window.devicePixelRatio || 1) : 1;

    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    const glRenderer = glRendererRef.current;
    if (glRenderer && glCanvasRef.current) {
      glCanvasRef.current.width = Math.round(w * dpr);
      glCanvasRef.current.height = Math.round(h * dpr);
      glRenderer.uploadSegments(doc);
      glRenderer.render(
        {
          width: w,
          height: h,
          centerX: camera.centerX,
          centerY: camera.centerY,
          pixelsPerMeter: camera.pixelsPerMeter,
        },
        darkMode,
      );
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const activeRepairPreview = activeRepairPreviewId
      ? (repairPreviewsById[activeRepairPreviewId] ?? null)
      : null;
    let compareBeforeDoc: CadDocumentV1 = doc;
    let compareAfterDoc: CadDocumentV1 | null = null;
    if (compareActive) {
      if (activeRepairPreview) {
        compareBeforeDoc =
          (activeRepairPreview.before_doc as CadDocumentV1 | null | undefined) ?? doc;
        if (activeRepairPreview.after_doc) {
          compareAfterDoc = activeRepairPreview.after_doc as unknown as CadDocumentV1;
        } else if (Array.isArray(activeRepairPreview.after_ops) && activeRepairPreview.after_ops.length > 0) {
          compareAfterDoc = applyOpsLocally(
            compareBeforeDoc,
            activeRepairPreview.after_ops as unknown as CadCommandOp[],
          );
        }
      } else if (cadState.ghostProposal?.previewDoc) {
        compareBeforeDoc = doc;
        compareAfterDoc = cadState.ghostProposal.previewDoc;
      } else if (cadState.dirty && cadState.authoritativeDoc !== cadState.previewDoc) {
        compareBeforeDoc = cadState.authoritativeDoc;
        compareAfterDoc = cadState.previewDoc;
      }
    }

    renderArch2DCanvas(ctx, w, h, {
      doc: compareBeforeDoc,
      activeSheet,
      camera,
      darkMode,
      matDarkMode,
      showGrid: gridEnabled,
      showLineweights: lwtEnabled,
      showAda: adaEnabled,
      showEgress: egressEnabled,
      ctbTable,
      selectedIds,
      hoveredId,
      draftPoints,
      draftTool: activeTool,
      cursorWorld,
      osnapHit,
      dynamicHud,
      ghostProposal: cadState.ghostProposal,
      locks,
      sectionClipLine: sectionClipLine ?? null,
      namedSectionPlanes,
      activeSectionLabel: sectionLabel,
      compareOverlay:
        compareActive && compareAfterDoc
          ? {
              active: true,
              mode: compareMode,
              splitRatio: compareSplitRatio,
              afterDoc: compareAfterDoc,
            }
          : null,
    });

    if (showUnderlay && activeUnderlay.length > 0) {
      renderFederated2DUnderlay(
        ctx,
        w,
        h,
        camera,
        doc.coord_system !== "y_down",
        activeUnderlay,
        federatedUnderlayOpacity,
      );
    }
  }, [
    wasmActive,
    doc,
    cadState.authoritativeDoc,
    cadState.previewDoc,
    cadState.dirty,
    activeSheet,
    camera,
    darkMode,
    matDarkMode,
    gridEnabled,
    lwtEnabled,
    adaEnabled,
    egressEnabled,
    ctbTable,
    selectedIds,
    hoveredId,
    draftPoints,
    activeTool,
    cursorWorld,
    osnapHit,
    dynamicHud,
    cadState.ghostProposal,
    locks,
    sectionClipLine,
    namedSectionPlanes,
    sectionLabel,
    viewportSize,
    showUnderlay,
    activeUnderlay,
    federatedUnderlayOpacity,
    compareActive,
    compareMode,
    compareSplitRatio,
    activeRepairPreviewId,
    repairPreviewsById,
  ]);

  const handleApiError = useCallback((err: unknown) => {
    if (err instanceof Cad2DApiError) {
      if (err.isStaleEtag || err.isPreconditionRequired) {
        setStaleBanner(err.message);
      } else if (err.isEngineUnavailable) {
        if (err.availableEngines) setEngines(err.availableEngines);
        setEnginePopoverMsg(err.message);
      }
      setCmdError(err.message);
      return;
    }
    setCmdError(err instanceof Error ? err.message : "CAD 2D operation failed.");
  }, []);

  const commitOps = useCallback(
    async (ops: CadCommandOp[], refreshTopology = true) => {
      if (ops.length === 0) return;
      setCmdError(null);
      setReadOnlyNotice(null);
      setCadState((prev) => applyOptimisticPreview(prev, ops));
      setBusy(true);
      try {
        const res = await (apiStudioId
          ? cad2dApi.applyCommands(
              projectId,
              { commands: ops, refresh_topology: refreshTopology },
              cadState.cadEtag,
              apiStudioId,
            )
          : cad2dApi.applyCommands(
              projectId,
              { commands: ops, refresh_topology: refreshTopology },
              cadState.cadEtag,
            ));
        setCadState((prev) => ({
          ...createOptimisticState(res.document, res.cad_etag, res.journal_seq),
          ghostProposal: prev.ghostProposal,
        }));
        setRedoSteps(0);
        setCmdStatus(`Applied ${res.applied_count} op(s) · seq #${res.journal_seq}`);
        onDraftSynced?.();
        void runAmbientBackgroundCheck();
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusy(false);
      }
    },
    [projectId, apiStudioId, cadState.cadEtag, handleApiError, onDraftSynced, runAmbientBackgroundCheck],
  );

  const handleUndo = useCallback(async () => {
    setBusy(true);
    setCmdError(null);
    try {
      const res = await (apiStudioId
        ? cad2dApi.undo(projectId, cadState.cadEtag, undefined, apiStudioId)
        : cad2dApi.undo(projectId, cadState.cadEtag));
      setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
      setRedoSteps((s) => s + 1);
      setCmdStatus(`Undone · seq #${res.journal_seq}`);
      void runAmbientBackgroundCheck();
    } catch (err) {
      handleApiError(err);
    } finally {
      setBusy(false);
    }
  }, [projectId, apiStudioId, cadState.cadEtag, handleApiError, runAmbientBackgroundCheck]);

  const handleRedo = useCallback(async () => {
    setBusy(true);
    setCmdError(null);
    try {
      const res = await (apiStudioId
        ? cad2dApi.redo(projectId, cadState.cadEtag, undefined, apiStudioId)
        : cad2dApi.redo(projectId, cadState.cadEtag));
      setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
      setRedoSteps((s) => Math.max(0, s - 1));
      setCmdStatus(`Redone · seq #${res.journal_seq}`);
      void runAmbientBackgroundCheck();
    } catch (err) {
      handleApiError(err);
    } finally {
      setBusy(false);
    }
  }, [projectId, apiStudioId, cadState.cadEtag, handleApiError, runAmbientBackgroundCheck]);

  const handleCheckpoint = useCallback(async () => {
    setBusy(true);
    setCmdError(null);
    try {
      const res = await (apiStudioId
        ? cad2dApi.checkpoint(projectId, cadState.cadEtag, "CAD 2D checkpoint", undefined, apiStudioId)
        : cad2dApi.checkpoint(projectId, cadState.cadEtag, "CAD 2D checkpoint"));
      setCadState((prev) => ({
        ...prev,
        authoritativeDoc: prev.previewDoc,
        dirty: false,
        pendingCommandCount: 0,
        cadEtag: res.cad_etag,
        journalSeq: res.journal_seq,
      }));
      setDriftDetected(Boolean(res.drift_detected));
      setCmdStatus(`Checkpoint rev #${res.revision_number} saved`);
      onDraftSynced?.();
    } catch (err) {
      handleApiError(err);
    } finally {
      setBusy(false);
    }
  }, [projectId, apiStudioId, cadState.cadEtag, handleApiError, onDraftSynced]);

  const handleExecuteCommand = useCallback(
    (commandLine: string) => {
      const trimmed = commandLine.trim().toUpperCase();
      if (trimmed === "ZOOM" || trimmed === "ZE" || trimmed === "Z E" || trimmed === "ZOOM E" || trimmed === "ZOOM EXTENTS") {
        fitCameraToSheet();
        setCmdStatus("Zoomed to fit sheet extents");
        setCmdError(null);
        return;
      }
      try {
        const parsed = parseCommandLine(commandLine, {
          lastPoint: lastPointRef.current,
          activeSheetId,
          activeLayer: studioLayers.general,
        });
        lastPointRef.current = parsed.lastPoint;
        if (parsed.historyAction === "undo") {
          void handleUndo();
          return;
        }
        if (parsed.historyAction === "redo") {
          void handleRedo();
          return;
        }
        if (parsed.ops.length > 0) {
          void commitOps(parsed.ops, true);
        }
      } catch (err) {
        setCmdError(err instanceof Error ? err.message : "Invalid command");
      }
    },
    [activeSheetId, studioLayers.general, commitOps, fitCameraToSheet, handleUndo, handleRedo],
  );

  const handleProject3DTo2D = useCallback(async () => {
    if (projected3DOps.length === 0) return;
    setCmdError(null);
    setCadState((prev) => applyOptimisticPreview(prev, projected3DOps));
    setBusy(true);
    try {
      const res = await (apiStudioId
        ? cad2dApi.applyCommands(
            projectId,
            { commands: projected3DOps, refresh_topology: true },
            cadState.cadEtag,
            apiStudioId,
          )
        : cad2dApi.applyCommands(
            projectId,
            { commands: projected3DOps, refresh_topology: true },
            cadState.cadEtag,
          ));
      setCadState((prev) => ({
        ...createOptimisticState(res.document, res.cad_etag, res.journal_seq),
        ghostProposal: prev.ghostProposal,
      }));
      fitCameraToSheet(res.document, activeSheet);
      setCmdStatus(`Projected ${res.applied_count} 3D element(s) onto ${activeSheet.title}`);
      onDraftSynced?.();
    } catch (err) {
      handleApiError(err);
    } finally {
      setBusy(false);
    }
  }, [projected3DOps, projectId, apiStudioId, cadState.cadEtag, fitCameraToSheet, activeSheet, handleApiError, onDraftSynced]);

  const handleExport = useCallback(
    async (ext: "dxf" | "pdf" | "svg" | "png" | "dwg" | "fcstd" | "zip", publish = false) => {
      setBusy(true);
      setEnginePopoverMsg(null);
      setCmdError(null);
      try {
        const artifact =
          publish && ext === "zip" && apiStudioId && typeof cad2dApi.publishBatch === "function"
            ? await cad2dApi.publishBatch(projectId, apiStudioId, { ctb: ctbTable, format: "zip" })
            : await cad2dApi.exportSheet(projectId, ext, {
                sheetId: activeSheetId,
                ctb: ctbTable,
                publish,
                ...(apiStudioId ? { studioId: apiStudioId } : {}),
              });
        if (artifact.exportId) {
          setLastExportId(artifact.exportId);
        }
        const objUrl = URL.createObjectURL(artifact.blob);
        try {
          const a = document.createElement("a");
          a.href = objUrl;
          a.download = artifact.filename;
          document.body.appendChild(a);
          a.click();
          a.remove();
        } finally {
          window.setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
        }
        setCmdStatus(`Exported ${artifact.filename} via ${artifact.engineId} (${artifact.licenseName})`);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusy(false);
      }
    },
    [projectId, apiStudioId, activeSheetId, ctbTable, handleApiError],
  );

  const handleImportFile = useCallback(
    async (file: File) => {
      setBusy(true);
      setCmdError(null);
      try {
        const res = await cad2dApi.importFile(projectId, file, cadState.cadEtag, {
          mode: "merge",
          tracePdfVectors: true,
          ...(apiStudioId ? { studioId: apiStudioId } : {}),
        });
        setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
        setCmdStatus(`Imported ${file.name}`);
        onDraftSynced?.();
        void runAmbientBackgroundCheck();
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusy(false);
      }
    },
    [projectId, apiStudioId, cadState.cadEtag, handleApiError, onDraftSynced, runAmbientBackgroundCheck],
  );

  // Ambient CAD repair preview actions (Compare | Apply | Dismiss)
  useEffect(() => {
    const onCompare = (ev: Event) => {
      const detail = (
        ev as CustomEvent<{
          finding?: AmbientFindingContract;
          preview?: RepairPreview | null;
          studioId?: StudioId;
        }>
      ).detail;
      if (detail?.studioId && detail.studioId !== studioId) return;
      const preview = detail?.preview;
      if (!preview) return;
      const ops = (preview.after_ops ?? []) as unknown as CadCommandOp[];
      if (ops.length > 0) {
        setCadState((prev) =>
          setGhostProposalPreview(
            prev,
            preview.preview_id,
            preview.title ?? detail.finding?.title ?? "Ambient Repair Preview",
            ops,
            { modifiedIds: preview.affected_ids },
          ),
        );
      }
      setActiveRepairPreviewId(preview.preview_id);
      setCompareMode("split_wipe");
    };

    const onApply = (ev: Event) => {
      const detail = (
        ev as CustomEvent<{
          finding?: AmbientFindingContract;
          preview?: RepairPreview;
          studioId?: StudioId;
          handled?: boolean;
        }>
      ).detail;
      if (!detail || (detail.studioId && detail.studioId !== studioId)) return;
      if (!detail.preview) return;
      detail.handled = true;
      const preview = detail.preview;
      const finding = detail.finding;
      const ops = (preview.after_ops ?? []) as unknown as CadCommandOp[];
      void (async () => {
        if (finding) setAmbientBusyFindingId(finding.findingId);
        try {
          if (ops.length > 0) {
            await commitOps(ops, true);
          } else if (preview.after_doc) {
            const nextDoc = preview.after_doc as unknown as CadDocumentV1;
            setCadState((prev) => ({
              ...prev,
              previewDoc: nextDoc,
              ghostProposal: null,
            }));
          }
          markRepairPreviewApplied(preview.preview_id);
          setCompareActive(false);
          setCadState((prev) => ({ ...prev, ghostProposal: null }));
        } finally {
          if (finding) setAmbientBusyFindingId(null);
        }
      })();
    };

    const onDismiss = (ev: Event) => {
      const detail = (
        ev as CustomEvent<{
          finding?: AmbientFindingContract;
          studioId?: StudioId;
          handled?: boolean;
        }>
      ).detail;
      if (!detail || (detail.studioId && detail.studioId !== studioId)) return;
      if (!detail.finding) return;
      detail.handled = true;
      const finding = detail.finding;
      void (async () => {
        setAmbientBusyFindingId(finding.findingId);
        try {
          if (typeof cad2dApi.dismissAmbientRepair === "function") {
            const res = await cad2dApi
              .dismissAmbientRepair(
                projectId,
                {
                  finding_id: finding.findingId,
                  code: finding.code,
                  affected_entity_ids: finding.affectedEntityIds,
                },
                cadState.cadEtag,
                apiStudioId,
              )
              .catch(() => null);
            if (res?.cad_etag) {
              setCadState((prev) => ({
                ...prev,
                cadEtag: res.cad_etag!,
                journalSeq:
                  typeof res.journal_seq === "number" ? res.journal_seq : prev.journalSeq,
              }));
            }
          }
          // Dismissing leaves all CAD entities untouched
          dismissAmbientFinding(finding.findingId);
          setCadState((prev) =>
            prev.ghostProposal?.proposalId === finding.repairPreviewId
              ? { ...prev, ghostProposal: null }
              : prev,
          );
        } finally {
          setAmbientBusyFindingId(null);
        }
      })();
    };

    window.addEventListener("struvo:ambient-repair-compare", onCompare);
    window.addEventListener("struvo:ambient-repair-apply", onApply);
    window.addEventListener("struvo:ambient-repair-dismiss", onDismiss);
    return () => {
      window.removeEventListener("struvo:ambient-repair-compare", onCompare);
      window.removeEventListener("struvo:ambient-repair-apply", onApply);
      window.removeEventListener("struvo:ambient-repair-dismiss", onDismiss);
    };
  }, [
    studioId,
    projectId,
    apiStudioId,
    cadState.cadEtag,
    commitOps,
    markRepairPreviewApplied,
    dismissAmbientFinding,
    setActiveRepairPreviewId,
    setCompareActive,
    setCompareMode,
    setAmbientBusyFindingId,
  ]);

  // Menu bar + Assistant custom events bridge
  useEffect(() => {
    const onImportEvent = () => importInputRef.current?.click();
    const onExportEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<{ ext?: "dxf" | "pdf" | "svg" | "zip"; publish?: boolean }>).detail;
      if (detail?.ext) {
        void handleExport(detail.ext, Boolean(detail.publish));
      }
    };
    const onGhostProposal = (ev: Event) => {
      const detail = (
        ev as CustomEvent<{
          proposalId?: string;
          label?: string;
          title?: string;
          ops?: CadCommandOp[];
          proposedOps?: CadCommandOp[];
        }>
      ).detail;
      const ops = detail?.ops?.length ? detail.ops : detail?.proposedOps;
      if (ops?.length) {
        const pid = detail?.proposalId ?? "ai-ghost";
        const label = detail?.label ?? detail?.title ?? "Assistant Draft Proposal";
        setCadState((prev) =>
          setGhostProposalPreview(
            prev,
            pid,
            label,
            ops,
          ),
        );
        const store = useProjectStore.getState();
        store.setStaged2dDiff({
          proposalId: pid,
          label,
          added: ops.length,
          modified: 0,
          removed: 0,
          ops: ops as unknown as Array<Record<string, unknown>>,
        });
        store.setIsDraftPreviewActive(true);
        store.setReviewDrawerOpen(true);
      }
    };
    window.addEventListener("struvo:cad2d-import", onImportEvent);
    window.addEventListener("struvo:cad2d-export", onExportEvent);
    window.addEventListener("struvo:cad2d-ghost-proposal", onGhostProposal);
    return () => {
      window.removeEventListener("struvo:cad2d-import", onImportEvent);
      window.removeEventListener("struvo:cad2d-export", onExportEvent);
      window.removeEventListener("struvo:cad2d-ghost-proposal", onGhostProposal);
    };
  }, [handleExport]);

  const storeIsDraftPreviewActive = useProjectStore((s) => s.isDraftPreviewActive);
  const storeStaged2dDiff = useProjectStore((s) => s.staged2dDiff);
  const setManualDirty2d = useProjectStore((s) => s.setManualDirty2d);

  // Sync ghost preview overlay with staged2dDiff and clear cleanly on dismiss without touching unsaved 2D work
  useEffect(() => {
    let cancelled = false;
    if (!storeIsDraftPreviewActive || !storeStaged2dDiff) {
      if (cadState.ghostProposal) {
        void Promise.resolve().then(() => {
          if (!cancelled) {
            setCadState((prev) => (prev.ghostProposal ? { ...prev, ghostProposal: null } : prev));
          }
        });
      }
      return () => {
        cancelled = true;
      };
    }
    const diffMeta = storeStaged2dDiff as Staged2DDiffMetadata;
    const ops = (diffMeta.ops ?? []) as unknown as CadCommandOp[];
    if (ops.length > 0 && !cadState.ghostProposal) {
      const pid = diffMeta.proposalId ?? "ai-ghost";
      const label = diffMeta.label ?? "Assistant Draft Proposal";
      void Promise.resolve().then(() => {
        if (!cancelled) {
          setCadState((prev) =>
            setGhostProposalPreview(prev, pid, label, ops, {
              addedIds: diffMeta.added_ids,
              modifiedIds: diffMeta.modified_ids,
              removedIds: diffMeta.removed_ids,
            }),
          );
        }
      });
    }
    return () => {
      cancelled = true;
    };
  }, [storeIsDraftPreviewActive, storeStaged2dDiff, cadState.ghostProposal]);

  // Publish 2D dirty state into Assistant context & draftWorkspaceSlice without clobbering 3D editor fields
  useEffect(() => {
    publishAssistant2DState(projectId, cadState.dirty);
    setManualDirty2d(cadState.dirty);
    return () => {
      publishAssistant2DState(projectId, false);
      setManualDirty2d(false);
    };
  }, [projectId, cadState.dirty, setManualDirty2d]);

  // Unified studio history bridge: listen for geoai:cad2d-history & emit geoai:cad2d-history-state
  useEffect(() => {
    const onCad2DHistory = (ev: Event) => {
      const detail = (ev as CustomEvent<{ action?: "undo" | "redo"; studioId?: StudioId }>).detail;
      if (detail?.studioId && detail.studioId !== studioId) return;
      if (detail?.action === "undo") {
        void handleUndo();
      } else if (detail?.action === "redo") {
        void handleRedo();
      }
    };
    window.addEventListener("geoai:cad2d-history", onCad2DHistory);
    return () => {
      window.removeEventListener("geoai:cad2d-history", onCad2DHistory);
    };
  }, [studioId, handleUndo, handleRedo]);

  useEffect(() => {
    const undoAvailable = cadState.journalSeq > 0 || cadState.dirty;
    const redoAvailable = redoSteps > 0;
    window.dispatchEvent(
      new CustomEvent("geoai:cad2d-history-state", {
        detail: {
          studioId,
          undoAvailable,
          redoAvailable,
          etag: cadState.cadEtag,
        },
      }),
    );
  }, [studioId, cadState.journalSeq, cadState.dirty, redoSteps, cadState.cadEtag]);

  const handleOpenLastExportInLocalCad = useCallback(async () => {
    const bridge = getDesktopCad2DBridge();
    if (!bridge?.openExportedFile || !lastExportId) return;
    setCmdError(null);
    let toolId: string | undefined;
    const listed = await bridge.listLocalTools?.();
    const tools = listed?.tools ?? [];
    const preferred = tools.find((t) => (t as { isDefault?: boolean }).isDefault) ?? tools[0];
    if (preferred) {
      toolId = preferred.toolId;
    } else if (bridge.pickLocalTool) {
      const picked = await bridge.pickLocalTool();
      if (!picked.ok || !picked.toolId) {
        if (!picked.canceled) setCmdError(picked.error ?? picked.reason ?? "No local CAD tool selected.");
        return;
      }
      toolId = picked.toolId;
    }
    if (!toolId) {
      setCmdError("Select a local CAD executable first.");
      return;
    }
    const opened = await bridge.openExportedFile({ exportId: lastExportId, toolId });
    if (!opened.ok) {
      setCmdError(opened.error ?? opened.reason ?? "Could not open exported file in local CAD.");
      return;
    }
    setCmdStatus("Opened verified export in local CAD application.");
  }, [lastExportId]);

  // Keyboard shortcuts (F8 Ortho, Esc Cancel, Ctrl+S Checkpoint, Ctrl+Z/Y Undo/Redo)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA");
      if (e.key === "F8") {
        e.preventDefault();
        setOrthoEnabled((v) => !v);
      } else if (e.key === "Escape") {
        setDraftPoints([]);
        setActiveTool("select");
      } else if (!isInput && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void handleCheckpoint();
      } else if (!isInput && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        void handleUndo();
      } else if (!isInput && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        void handleRedo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleCheckpoint, handleUndo, handleRedo]);

  const resolveCanvasPoint = async (clientX: number, clientY: number): Promise<Point2D> => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return [0, 0];
    const rect = canvas.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    const w = Math.max(300, container.clientWidth || rect.width || 720);
    const h = Math.max(240, container.clientHeight || rect.height || 480);
    const rawWorld = screenToWorld(sx, sy, camera, w, h, doc.coord_system !== "y_down");

    const tolM = 12 / camera.pixelsPerMeter;
    let hit: OsnapHit | null = null;
    if (osnapEnabled && workerRef.current) {
      const sendDoc = syncedDocKeyRef.current === docKey ? undefined : doc;
      hit = await workerRef.current.queryOsnap(
        rawWorld,
        sendDoc,
        {
          toleranceM: tolM,
          fromPoint: draftPoints[draftPoints.length - 1] ?? null,
        },
        docKey,
      );
      syncedDocKeyRef.current = docKey;
    }
    if (osnapEnabled && showUnderlay && activeUnderlay.length > 0) {
      const fedHit = findBestFederatedOsnap(rawWorld, activeUnderlay, tolM);
      if (fedHit && (!hit || fedHit.distance_m < hit.distance_m)) {
        hit = fedHit;
      }
    }
    setOsnapHit(hit);
    const basePt = hit ? hit.point : rawWorld;
    const anchor = draftPoints[draftPoints.length - 1] ?? null;
    const tracked = applyOrthoOrPolar(basePt, anchor, {
      ortho: orthoEnabled,
      polar: polarEnabled,
      snapGridM: snapEnabled ? 0.1 : null,
    });
    if (anchor) {
      setDynamicHud({ lengthM: tracked.lengthM, angleDeg: tracked.angleDeg });
    } else {
      setDynamicHud(null);
    }
    return tracked.point;
  };

  const handleCanvasPointerDown = async (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (e.button === 1 || (e.button === 0 && e.altKey)) {
      userAdjustedCameraRef.current = true;
      panDragRef.current = {
        startX: e.clientX,
        startY: e.clientY,
        origCX: camera.centerX,
        origCY: camera.centerY,
      };
      return;
    }

    const pt = await resolveCanvasPoint(e.clientX, e.clientY);
    lastPointRef.current = pt;

    // Live draggable Section A-A clip line
    if (
      activeTool === "select" &&
      sectionClipLine?.active &&
      Math.abs(
        (pt[0] - sectionClipLine.pxEnu) * sectionClipLine.nxEnu +
          (pt[1] - sectionClipLine.pyEnu) * sectionClipLine.nyEnu,
      ) <= 0.6
    ) {
      draggingSectionRef.current = true;
      return;
    }

    if (activeTool === "select") {
      const hits = spatialIndexRef.current.pickPoint(pt, 0.35);
      if (hits.length > 0) {
        const hitId = hits[0];
        const hitItem =
          (doc.walls ?? []).find((w) => w.entity_id === hitId) ??
          doc.entities.find((ent) => ent.entity_id === hitId) ??
          (doc.rooms ?? []).find((r) => r.entity_id === hitId || r.room_id === hitId);
        const resolvedUid =
          (hitItem as { element_uid?: string } | undefined)?.element_uid ??
          (hitItem?.xdata?.element_uid as string | undefined);
        setReadOnlyNotice(null);
        setSelectedIds(hits.slice(0, 1));
        onSelectComponent?.(resolvedUid || hitId || null);
        return;
      }
      if (showUnderlay && activeUnderlay.length > 0) {
        const fedHit = pickFederatedUnderlayAtPoint(pt, activeUnderlay);
        if (fedHit) {
          const ownerLabel = STUDIO_REGISTRY[fedHit.owner_studio]?.label ?? fedHit.owner_studio;
          setSelectedIds([]);
          setReadOnlyNotice(`Owned by ${ownerLabel} — Read-only`);
          onSelectComponent?.(fedHit.element_uid ?? fedHit.id);
          return;
        }
      }
      setReadOnlyNotice(null);
      setSelectedIds([]);
      onSelectComponent?.(null);
      return;
    }

    // 3-point Arc Tool: start -> through -> end
    if (activeTool === "arc") {
      if (draftPoints.length < 2) {
        setDraftPoints((prev) => [...prev, pt]);
        return;
      }
      const pStart = draftPoints[0];
      const pThrough = draftPoints[1];
      setDraftPoints([]);
      const arcParams = computeThreePointArc(pStart, pThrough, pt);
      if (!arcParams) {
        setCmdError("Arc points cannot be collinear or coincident. Pick 3 distinct points.");
        return;
      }
      void commitOps([
        {
          op: "add_arc",
          sheet_id: activeSheetId,
          layer: studioLayers.general,
          center: arcParams.center,
          radius_m: arcParams.radius_m,
          start_deg: arcParams.start_deg,
          end_deg: arcParams.end_deg,
        },
      ]);
      return;
    }

    // 1-click placement discipline tools
    if (
      activeTool === "stair" ||
      activeTool === "column" ||
      activeTool === "footing" ||
      activeTool === "equipment" ||
      activeTool === "riser" ||
      activeTool === "borehole"
    ) {
      const [cx, cy] = pt;
      if (activeTool === "riser" || activeTool === "borehole") {
        const layer = activeTool === "riser" ? "M-RISR" : "G-BORE";
        const r = activeTool === "riser" ? 0.35 : 0.4;
        void commitOps([
          { op: "add_circle", sheet_id: activeSheetId, layer, center: [cx, cy], radius_m: r },
        ]);
        return;
      }
      const dimsByTool: Record<string, { hx: number; hy: number; layer: string }> = {
        stair: { hx: 1.2, hy: 1.8, layer: "A-STRS" },
        column: { hx: 0.225, hy: 0.225, layer: "S-COLS" },
        footing: { hx: 1.0, hy: 1.0, layer: "S-FNDN" },
        equipment: { hx: 0.8, hy: 0.6, layer: "M-EQPT" },
      };
      const spec = dimsByTool[activeTool];
      void commitOps([
        {
          op: "add_polyline",
          sheet_id: activeSheetId,
          layer: spec.layer,
          vertices: [
            { x: cx - spec.hx, y: cy - spec.hy, bulge: 0 },
            { x: cx + spec.hx, y: cy - spec.hy, bulge: 0 },
            { x: cx + spec.hx, y: cy + spec.hy, bulge: 0 },
            { x: cx - spec.hx, y: cy + spec.hy, bulge: 0 },
          ],
          closed: true,
        },
      ]);
      return;
    }

    if (activeTool === "section") {
      if (curvedSectionMode) {
        setDraftPoints((prev) => [...prev, pt]);
        return;
      }
      if (draftPoints.length === 0) {
        setDraftPoints([pt]);
      } else {
        const p0 = draftPoints[0];
        const dx = pt[0] - p0[0];
        const dy = pt[1] - p0[1];
        const L = Math.max(1e-6, Math.hypot(dx, dy));
        const nx = -dy / L;
        const ny = dx / L;
        const tiltRad = ((90 - sectionPitchDeg) * Math.PI) / 180;
        const hScale = Math.cos(tiltRad);
        const nz = Math.sin(tiltRad);
        const px = 0.5 * (p0[0] + pt[0]);
        const py = 0.5 * (p0[1] + pt[1]);
        const azDeg = ((Math.atan2(ny, nx) * 180) / Math.PI + 360) % 360;
        setSectionClipLine({
          pxEnu: px,
          pyEnu: py,
          nxEnu: nx,
          nyEnu: ny,
          active: true,
        });
        upsertNamedSectionPlane({
          id: `sec-${sectionLabel}`,
          label: sectionLabel,
          pxEnu: px,
          pyEnu: py,
          pzEnu: 0,
          nxEnu: nx * hScale,
          nyEnu: ny * hScale,
          nzEnu: nz,
          flipped: false,
          active: true,
        });
        setActiveSectionId(`sec-${sectionLabel}`);
        setDraftPoints([]);
        void commitOps([
          {
            op: "add_section_cut_marker",
            sheet_id: activeSheetId,
            layer: studioLayers.anno,
            start: p0,
            end: pt,
            section_label: sectionLabel,
            view_direction: "left",
            pitch_deg: sectionPitchDeg,
            azimuth_deg: azDeg,
          },
        ]);
      }
      return;
    }

    if (activeTool === "ellipse") {
      if (draftPoints.length === 0) {
        setDraftPoints([pt]);
      } else {
        const p0 = draftPoints[0];
        setDraftPoints([]);
        const dx = pt[0] - p0[0];
        const dy = pt[1] - p0[1];
        const maj: Point2D = Math.hypot(dx, dy) > 0.05 ? [dx, dy] : [1.0, 0];
        void commitOps([
          {
            op: "add_ellipse",
            sheet_id: activeSheetId,
            layer: studioLayers.general,
            center: p0,
            major_axis: maj,
            ratio: 0.5,
          },
        ]);
      }
      return;
    }

    // 2-point segment tools (common + structural/mepf/civil linear runs)
    if (
      activeTool === "wall" ||
      activeTool === "line" ||
      activeTool === "dim" ||
      activeTool === "circle" ||
      activeTool === "detail" ||
      activeTool === "grid" ||
      activeTool === "beam" ||
      activeTool === "duct" ||
      activeTool === "pipe" ||
      activeTool === "tray" ||
      activeTool === "retaining_wall"
    ) {
      if (draftPoints.length === 0) {
        setDraftPoints([pt]);
        return;
      }
      const p0 = draftPoints[0];
      setDraftPoints([]);
      if (activeTool === "wall") {
        void commitOps([{ op: "add_wall", sheet_id: activeSheetId, layer: "A-WALL", start: p0, end: pt, thickness_m: 0.23, height_m: 3.2 }]);
      } else if (activeTool === "retaining_wall") {
        void commitOps([{ op: "add_wall", sheet_id: activeSheetId, layer: "C-WALL-RETN", start: p0, end: pt, thickness_m: 0.4, height_m: 3.5, is_exterior: false }]);
      } else if (activeTool === "line") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: studioLayers.general, start: p0, end: pt }]);
      } else if (activeTool === "grid") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: "S-GRID", start: p0, end: pt }]);
      } else if (activeTool === "beam") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: "S-BEAM", start: p0, end: pt }]);
      } else if (activeTool === "duct") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: "M-HVAC-DUCT", start: p0, end: pt }]);
      } else if (activeTool === "pipe") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: "P-PIPE", start: p0, end: pt }]);
      } else if (activeTool === "tray") {
        void commitOps([{ op: "add_line", sheet_id: activeSheetId, layer: "E-CABL-TRAY", start: p0, end: pt }]);
      } else if (activeTool === "dim") {
        void commitOps([{ op: "add_dimension", sheet_id: activeSheetId, layer: studioLayers.dims, dim_kind: "aligned", p1: p0, p2: pt, offset_m: 0.6 }]);
      } else if (activeTool === "circle") {
        void commitOps([{ op: "add_circle", sheet_id: activeSheetId, layer: studioLayers.general, center: p0, radius_m: Math.max(0.1, dist2D(p0, pt)) }]);
      } else if (activeTool === "detail") {
        void commitOps([
          {
            op: "add_detail_callout",
            sheet_id: activeSheetId,
            layer: studioLayers.anno,
            center: p0,
            radius_m: Math.max(0.4, dist2D(p0, pt)),
            callout_id: "D-01",
            target_scale: "1:20",
          },
        ]);
      }
      return;
    }

    if (activeTool === "door" || activeTool === "window") {
      const targetWall = (doc.walls ?? []).find((w) => {
        const dx = w.end[0] - w.start[0];
        const dy = w.end[1] - w.start[1];
        const len = Math.max(1e-6, Math.hypot(dx, dy));
        const t = ((pt[0] - w.start[0]) * dx + (pt[1] - w.start[1]) * dy) / (len * len);
        const cx = w.start[0] + Math.max(0, Math.min(1, t)) * dx;
        const cy = w.start[1] + Math.max(0, Math.min(1, t)) * dy;
        return dist2D(pt, [cx, cy]) <= Math.max(0.4, w.thickness_m);
      });
      if (!targetWall) {
        setCmdError("Click near a wall to place a door or window.");
        return;
      }
      const dx = targetWall.end[0] - targetWall.start[0];
      const dy = targetWall.end[1] - targetWall.start[1];
      const len = Math.max(1e-6, Math.hypot(dx, dy));
      const t = ((pt[0] - targetWall.start[0]) * dx + (pt[1] - targetWall.start[1]) * dy) / (len * len);
      const offsetM = (Math.max(0.1, Math.min(0.9, t)) - 0.5) * len;
      void commitOps([
        {
          op: "add_opening",
          sheet_id: activeSheetId,
          host_wall_id: targetWall.entity_id,
          opening_kind: activeTool === "door" ? "door" : "window",
          offset_m: offsetM,
          width_m: activeTool === "door" ? 0.9 : 1.5,
        },
      ]);
      return;
    }

    // Multi-point tools: polyline, room, revcloud, slab, alignment, corridor, drainage
    setDraftPoints((prev) => [...prev, pt]);
  };

  const handleCanvasPointerMove = async (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (panDragRef.current) {
      const dx = e.clientX - panDragRef.current.startX;
      const dy = e.clientY - panDragRef.current.startY;
      setCamera((c) => ({
        ...c,
        centerX: panDragRef.current!.origCX - dx / c.pixelsPerMeter,
        centerY: panDragRef.current!.origCY + dy / c.pixelsPerMeter,
      }));
      return;
    }

    const pt = await resolveCanvasPoint(e.clientX, e.clientY);
    setCursorWorld(pt);

    if (draggingSectionRef.current && sectionClipLine?.active) {
      setSectionClipLine({
        ...sectionClipLine,
        pxEnu: pt[0],
        pyEnu: pt[1],
      });
      return;
    }

    if (activeTool === "select") {
      const hits = spatialIndexRef.current.pickPoint(pt, 0.25);
      setHoveredId(hits[0] ?? null);
    }
  };

  const handleCanvasPointerUp = () => {
    panDragRef.current = null;
    draggingSectionRef.current = false;
  };

  const handleCanvasDoubleClick = () => {
    if (draftPoints.length >= 2 && activeTool === "spline") {
      const pts = [...draftPoints];
      setDraftPoints([]);
      void commitOps([
        {
          op: "add_bspline",
          sheet_id: activeSheetId,
          layer: studioLayers.general,
          control_points: pts,
          degree: Math.min(3, pts.length - 1),
        },
      ]);
      return;
    }
    if (draftPoints.length >= 2 && activeTool === "section" && curvedSectionMode) {
      const pts = [...draftPoints];
      setDraftPoints([]);
      const p0 = pts[0];
      const p1 = pts[pts.length - 1];
      const dx = p1[0] - p0[0];
      const dy = p1[1] - p0[1];
      const L = Math.max(1e-6, Math.hypot(dx, dy));
      const nx = -dy / L;
      const ny = dx / L;
      const tiltRad = ((90 - sectionPitchDeg) * Math.PI) / 180;
      const hScale = Math.cos(tiltRad);
      const nz = Math.sin(tiltRad);
      const mid = pts[Math.floor(pts.length / 2)];
      const azDeg = ((Math.atan2(ny, nx) * 180) / Math.PI + 360) % 360;
      setSectionClipLine({
        pxEnu: mid[0],
        pyEnu: mid[1],
        nxEnu: nx,
        nyEnu: ny,
        active: true,
      });
      upsertNamedSectionPlane({
        id: `sec-${sectionLabel}`,
        label: sectionLabel,
        pxEnu: mid[0],
        pyEnu: mid[1],
        pzEnu: 0,
        nxEnu: nx * hScale,
        nyEnu: ny * hScale,
        nzEnu: nz,
        pathPointsEnu: pts,
        flipped: false,
        active: true,
      });
      setActiveSectionId(`sec-${sectionLabel}`);
      void commitOps([
        {
          op: "add_section_cut_marker",
          sheet_id: activeSheetId,
          layer: studioLayers.anno,
          start: p0,
          end: p1,
          path_points: pts,
          is_curved: true,
          section_label: sectionLabel,
          view_direction: "left",
          pitch_deg: sectionPitchDeg,
          azimuth_deg: azDeg,
        },
      ]);
      return;
    }
    if (
      draftPoints.length >= 2 &&
      (activeTool === "polyline" ||
        activeTool === "room" ||
        activeTool === "revcloud" ||
        activeTool === "slab" ||
        activeTool === "alignment" ||
        activeTool === "corridor" ||
        activeTool === "drainage")
    ) {
      const pts = [...draftPoints];
      setDraftPoints([]);
      if (activeTool === "revcloud" && pts.length >= 3) {
        void commitOps([
          {
            op: "add_revision_cloud",
            sheet_id: activeSheetId,
            layer: studioLayers.revcloud,
            vertices: pts,
          },
        ]);
      } else {
        const layerMap: Record<string, string> = {
          room: "A-AREA-IDEN",
          slab: "S-SLAB",
          alignment: "C-ALGN",
          corridor: "C-CORR",
          drainage: "C-STRM",
          polyline: studioLayers.general,
        };
        const closed = activeTool === "room" || activeTool === "slab";
        void commitOps([
          {
            op: "add_polyline",
            sheet_id: activeSheetId,
            layer: layerMap[activeTool] ?? studioLayers.general,
            vertices: pts.map((p) => ({ x: p[0], y: p[1], bulge: 0 })),
            closed,
          },
        ]);
      }
    }
  };

  const studioLabel = STUDIO_REGISTRY[studioId]?.label ?? studioId;

  return (
    <section
      ref={workbenchRef}
      data-testid={studioId === "architecture" ? "arch-2d-workbench" : "studio-2d-workbench"}
      data-studio-id={studioId}
      data-theme={darkMode ? "dark-cad" : "print-light"}
      data-sheet-preview={whiteSheetPreview ? "white" : undefined}
      data-print-preview={printLight ? "white" : undefined}
      className="flex h-full w-full flex-col overflow-hidden bg-white text-slate-900 dark:bg-[#18191C] dark:text-[#F1F2F4]"
    >
      {/* Hidden file input triggered by WorkspaceMenuBar Import Underlay */}
      <input
        ref={importInputRef}
        type="file"
        accept=".dxf,.pdf,.png,.jpg,.jpeg,.webp,.dwg"
        className="sr-only"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void handleImportFile(f);
          e.currentTarget.value = "";
        }}
      />

      {/* Sheet Bar + Engine Status + Export/Publish + Advanced CAD Popover */}
      <Arch2DEngineExportBar
        studioId={studioId}
        sheets={sheets}
        activeSheetId={activeSheetId}
        wasmActive={wasmActive}
        onSelectSheet={(sid) => {
          setWasmActive(false);
          const req = apiStudioId
            ? cad2dApi.upsertSheet(projectId, sid, { activate: true }, cadState.cadEtag, apiStudioId)
            : cad2dApi.upsertSheet(projectId, sid, { activate: true }, cadState.cadEtag);
          void req
            .then((res) => {
              setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
            })
            .catch(() => {
              setCadState((prev) => ({
                ...prev,
                previewDoc: { ...prev.previewDoc, active_sheet_id: sid },
              }));
            });
        }}
        onToggleWasm={() => setWasmActive((v) => !v)}
        onAddSheet={() => {
          const nextIdx = sheets.length + 1;
          const sid = `sheet-detail-${nextIdx}`;
          const req = apiStudioId
            ? cad2dApi.upsertSheet(
                projectId,
                sid,
                { title: `Detail ${nextIdx}`, view_kind: "detail", paper_size: "A3", scale_label: "1:20", activate: true },
                cadState.cadEtag,
                apiStudioId,
              )
            : cad2dApi.upsertSheet(
                projectId,
                sid,
                { title: `Detail ${nextIdx}`, view_kind: "detail", paper_size: "A3", scale_label: "1:20", activate: true },
                cadState.cadEtag,
              );
          void req
            .then((res) => setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq)))
            .catch(handleApiError);
        }}
        onUndo={() => void handleUndo()}
        onRedo={() => void handleRedo()}
        onZoomFit={() => {
          fitCameraToSheet();
          setCmdStatus("Zoomed to fit sheet extents");
        }}
        onCheckpoint={() => void handleCheckpoint()}
        onImportFile={(file) => void handleImportFile(file)}
        onExportFormat={(ext, pub) => void handleExport(ext, pub)}
        engines={engines}
        dirty={cadState.dirty}
        busy={busy}
        cadEtag={cadState.cadEtag}
        journalSeq={cadState.journalSeq}
        ctbTable={ctbTable}
        enginePopoverMessage={enginePopoverMsg}
        lastExportId={lastExportId}
        onOpenExportInLocalCad={() => void handleOpenLastExportInLocalCad()}
      />

      {/* Drift / Stale ETag / Ghost Proposal Banners */}
      {(driftDetected || staleBanner || cadState.ghostProposal) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50 px-3 py-1 text-[11px] text-amber-950 dark:border-[#F5B94A]/40 dark:bg-[#332714]">
          {staleBanner && (
            <div className="flex items-center gap-2">
              <AlertCircle className="size-3.5 text-amber-700 dark:text-[#FCD581]" />
              <span>{staleBanner}</span>
              <button
                type="button"
                onClick={() => void refreshDocument()}
                className="inline-flex cursor-pointer items-center gap-1 rounded bg-amber-700 px-2 py-0.5 text-[10.5px] font-semibold text-white"
              >
                <RefreshCw className="size-3" /> Reload Latest
              </button>
            </div>
          )}

          {driftDetected && (
            <div className="flex items-center gap-2">
              <span>2D CAD cursor differs from 3D revision head (undo drift detected).</span>
              <button
                type="button"
                onClick={() =>
                  void (apiStudioId
                    ? cad2dApi.reconcileHead(projectId, "restore_2d_to_revision", cadState.cadEtag, undefined, apiStudioId)
                    : cad2dApi.reconcileHead(projectId, "restore_2d_to_revision", cadState.cadEtag)
                  )
                    .then(() => refreshDocument())
                    .catch(handleApiError)
                }
                className="cursor-pointer rounded border border-amber-400 bg-white px-2 py-0.5 text-[10.5px] font-semibold dark:bg-[#25272B]"
              >
                Restore 2D to Revision
              </button>
              <button
                type="button"
                onClick={() =>
                  void (apiStudioId
                    ? cad2dApi.reconcileHead(projectId, "advance_revision_to_2d", cadState.cadEtag, undefined, apiStudioId)
                    : cad2dApi.reconcileHead(projectId, "advance_revision_to_2d", cadState.cadEtag)
                  )
                    .then(() => refreshDocument())
                    .catch(handleApiError)
                }
                className="cursor-pointer rounded border border-[#0F766E] bg-[#0F766E] px-2 py-0.5 text-[10.5px] font-semibold text-white hover:bg-[#0D625B] dark:border-[#75D4C5]"
              >
                Advance Revision to 2D
              </button>
            </div>
          )}

          {cadState.ghostProposal && (
            <div className="flex items-center gap-2">
              <Sparkles className="size-3.5 text-teal-700 dark:text-[#75D4C5]" />
              <span>Ghost Proposal: {cadState.ghostProposal.label}</span>
              <button
                type="button"
                onClick={() => {
                  const ops = cadState.ghostProposal?.ops ?? [];
                  setCadState((prev) => ({ ...prev, ghostProposal: null }));
                  void commitOps(ops, true);
                }}
                className="cursor-pointer rounded border border-[#0F766E] bg-[#0F766E] px-2 py-0.5 text-[10.5px] font-semibold text-white hover:bg-[#0D625B] dark:border-[#75D4C5]"
              >
                Apply Ghost Ops
              </button>
              <button
                type="button"
                onClick={() => setCadState((prev) => ({ ...prev, ghostProposal: null }))}
                className="cursor-pointer rounded border border-slate-300 bg-white px-2 py-0.5 text-[10.5px] dark:border-[#4A505A] dark:bg-[#25272B]"
              >
                Dismiss
              </button>
            </div>
          )}
        </div>
      )}

      {/* Main Drafting Body: Tool Rail + Canvas / WASM + Contextual Inspector */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {!wasmActive && (
          <Arch2DDraftToolbar
            studioId={studioId}
            activeTool={activeTool}
            onSelectTool={(t) => {
              setDraftPoints([]);
              setActiveTool(t);
            }}
          />
        )}

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {wasmActive ? (
            <CadCraftWasmPane
              doc={doc}
              busy={busy}
              onApplyDxfDiff={async (dxfText) => {
                setBusy(true);
                try {
                  const res = await (apiStudioId
                    ? cad2dApi.wasmBridgeDiff(
                        projectId,
                        { dxf_text: dxfText, apply: true },
                        cadState.cadEtag,
                        apiStudioId,
                      )
                    : cad2dApi.wasmBridgeDiff(
                        projectId,
                        { dxf_text: dxfText, apply: true },
                        cadState.cadEtag,
                      ));
                  setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
                  setCmdStatus(`WASM DXF diff applied (${res.op_count} ops)`);
                  onDraftSynced?.();
                } catch (err) {
                  handleApiError(err);
                } finally {
                  setBusy(false);
                }
              }}
            />
          ) : (
            <div ref={containerRef} className="relative min-h-0 flex-1 overflow-hidden">
              <canvas
                ref={glCanvasRef}
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 h-full w-full"
              />
              <canvas
                ref={canvasRef}
                data-testid="arch-2d-canvas"
                aria-label={`${studioLabel} ${activeSheet.title} 2D CAD Canvas`}
                onPointerDown={(e) => void handleCanvasPointerDown(e)}
                onPointerMove={(e) => void handleCanvasPointerMove(e)}
                onPointerUp={handleCanvasPointerUp}
                onDoubleClick={handleCanvasDoubleClick}
                onWheel={(e) => {
                  userAdjustedCameraRef.current = true;
                  const factor = e.deltaY < 0 ? 1.12 : 0.89;
                  setCamera((c) => ({
                    ...c,
                    pixelsPerMeter: Math.max(2, Math.min(240, c.pixelsPerMeter * factor)),
                  }));
                }}
                className="relative z-10 h-full w-full cursor-crosshair touch-none"
              />

              {/* Federated Underlay Toggle & Read-Only Ownership Badge */}
              {(activeUnderlay.length > 0 || readOnlyNotice) && (
                <div className="pointer-events-auto absolute left-3 top-2.5 z-20 flex flex-wrap items-center gap-1.5">
                  {activeUnderlay.length > 0 && (
                    <button
                      type="button"
                      data-testid="studio-2d-underlay-toggle"
                      aria-pressed={showUnderlay}
                      onClick={() => setShowUnderlay((v) => !v)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-200 bg-white/95 px-2 py-1 text-[10.5px] font-medium text-slate-700 shadow-xs transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B]/95 dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
                    >
                      {showUnderlay ? <Eye className="size-3 text-teal-700 dark:text-[#75D4C5]" /> : <EyeOff className="size-3 text-slate-400 dark:text-[#94A3B8]" />}
                      <span>Federated Underlay ({activeUnderlay.length})</span>
                    </button>
                  )}
                  {readOnlyNotice && (
                    <div
                      data-testid="studio-2d-readonly-badge"
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50/95 px-2.5 py-1 text-[10.5px] font-semibold text-amber-900 shadow-xs dark:border-[#F5B94A]/40 dark:text-[#FDE68A]"
                    >
                      <Lock className="size-3 text-amber-700 dark:text-[#FCD581]" />
                      <span>{readOnlyNotice}</span>
                    </div>
                  )}
                </div>
              )}

              {/* Multi-Section Switcher & Oblique/Curved Cut Controls */}
              {(activeTool === "section" || namedSectionPlanes.length > 0) && (
                <div
                  data-testid="studio-2d-section-switcher"
                  className="pointer-events-auto absolute right-3 top-2.5 z-20 flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-card/95 px-2.5 py-1 text-[10.5px] text-card-foreground shadow-xs backdrop-blur-xs"
                >
                  {(["A-A", "B-B", "C-C"] as const).map((lbl) => {
                    const secId = `sec-${lbl}`;
                    const selected = activeSectionId === secId || (!activeSectionId && sectionLabel === lbl);
                    const exists = namedSectionPlanes.some((p) => (p.id === secId || p.label === lbl) && p.active);
                    return (
                      <button
                        key={lbl}
                        type="button"
                        aria-pressed={selected}
                        onClick={() => {
                          setSectionLabel(lbl);
                          setActiveSectionId(secId);
                        }}
                        className={`cursor-pointer rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold transition-colors ${
                          selected
                            ? "bg-primary text-primary-foreground"
                            : exists
                              ? "border border-primary/50 bg-primary/10 text-primary"
                              : "bg-muted text-muted-foreground hover:bg-muted/80"
                        }`}
                      >
                        {lbl}
                      </button>
                    );
                  })}
                  {activeTool === "section" && (
                    <>
                      <button
                        type="button"
                        aria-pressed={curvedSectionMode}
                        onClick={() => {
                          setDraftPoints([]);
                          setCurvedSectionMode((v) => !v);
                        }}
                        className={`cursor-pointer rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                          curvedSectionMode
                            ? "bg-primary text-primary-foreground"
                            : "bg-muted text-muted-foreground hover:bg-muted/80"
                        }`}
                      >
                        Curved Path
                      </button>
                      <label className="flex items-center gap-1 font-mono text-[10px] text-muted-foreground">
                        <span>Pitch</span>
                        <input
                          type="number"
                          min={15}
                          max={165}
                          step={5}
                          value={sectionPitchDeg}
                          onChange={(ev) =>
                            setSectionPitchDeg(
                              Math.max(15, Math.min(165, Number(ev.target.value) || 90)),
                            )
                          }
                          aria-label="2D Section Pitch Degrees"
                          className="w-11 rounded border border-border bg-background px-1 py-0.5 text-center text-[10px] text-foreground"
                        />
                        <span>°</span>
                      </label>
                    </>
                  )}
                </div>
              )}

              {isSheetEmpty && projected3DOps.length > 0 && (
                <div
                  data-testid="arch-2d-empty-project3d-card"
                  className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center p-4"
                >
                  <div className="pointer-events-auto flex max-w-xs flex-col items-center gap-2 rounded-xl border border-slate-200/90 bg-white/95 px-4 py-3 text-center shadow-md backdrop-blur-xs dark:bg-[#25272B]/95">
                    <div className="text-xs font-semibold text-slate-800 dark:text-[#F1F2F4]">
                      Blank {studioLabel} 2D Sheet
                    </div>
                    <p className="text-[11px] leading-snug text-slate-600 dark:text-[#B8C0CC]">
                      Generate a starting 2D plan directly from the live 3D model, or pick a drafting tool.
                    </p>
                    <button
                      type="button"
                      data-testid="arch-2d-project-3d-btn"
                      disabled={busy}
                      onClick={() => void handleProject3DTo2D()}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#0F766E] bg-[#0F766E] px-3 py-1.5 text-[11px] font-semibold text-white shadow-xs transition-colors duration-150 hover:bg-[#0D625B] disabled:cursor-not-allowed disabled:opacity-50 dark:border-[#75D4C5]"
                    >
                      <Sparkles className="size-3.5" />
                      <span>
                        Project 3D Model → 2D Plan ({projected3DOps.length} elements)
                      </span>
                    </button>
                  </div>
                </div>
              )}

              <VisualConflictPicker
                projectId={projectId}
                onFocusBbox={(bbox) => {
                  const [minX, minY, maxX, maxY] = bbox;
                  const el = containerRef.current;
                  const vw = el?.clientWidth || 720;
                  const vh = el?.clientHeight || 480;
                  const spanX = Math.max(1.5, maxX - minX);
                  const spanY = Math.max(1.5, maxY - minY);
                  const ppm = Math.max(4, Math.min(180, Math.min((vw * 0.55) / spanX, (vh * 0.55) / spanY)));
                  userAdjustedCameraRef.current = true;
                  setCamera({
                    centerX: 0.5 * (minX + maxX),
                    centerY: 0.5 * (minY + maxY),
                    pixelsPerMeter: ppm,
                  });
                }}
                onResolved={(res) => {
                  const next2d = (res.staged2dSummary ?? res.staged2dDiff) as
                    | Staged2DDiffMetadata
                    | null
                    | undefined;
                  if (next2d?.ops?.length) {
                    const pid = next2d.proposalId ?? res.draft?.draftId ?? "ai-ghost";
                    const label = next2d.label ?? res.draft?.summary ?? "Resolved Draft Preview";
                    setCadState((prev) =>
                      setGhostProposalPreview(prev, pid, label, next2d.ops as unknown as CadCommandOp[], {
                        addedIds: next2d.added_ids,
                        modifiedIds: next2d.modified_ids,
                        removedIds: next2d.removed_ids,
                      }),
                    );
                  }
                }}
              />
            </div>
          )}

          <Arch2DCommandBar
            onExecuteCommand={handleExecuteCommand}
            onQuickAiPrompt={(prompt) => {
              window.dispatchEvent(new CustomEvent("geoai:open-site-assistant", { detail: { prompt } }));
            }}
            lastError={cmdError}
            lastStatus={cmdStatus}
            disabled={busy}
          />
        </div>

        <Arch2DSheetPanel
          doc={doc}
          activeSheet={activeSheet}
          selectedIds={selectedIds}
          locks={locks}
          bimPreview={bimPreview}
          bimPreviewLoading={bimPreviewLoading}
          bimCommitLoading={bimCommitLoading}
          autoCollapse={isNarrowPane}
          onToggleLayerProp={(layerId, prop) => {
            const target = doc.layers.find((l) => l.id === layerId);
            if (!target) return;
            void commitOps([
              {
                op: "set_layer",
                layer_id: layerId,
                [prop]: !target[prop],
              },
            ]);
          }}
          onAcquireLock={(target_kind, target_id) => {
            void (apiStudioId
              ? cad2dApi.acquireLock(projectId, { target_kind, target_id, studio_id: apiStudioId }, apiStudioId)
              : cad2dApi.acquireLock(projectId, { target_kind, target_id })
            )
              .then((r) => {
                setLocks((prev) => [...prev.filter((l) => l.target_id !== target_id), r.lock]);
                setCmdStatus(`Locked ${target_id}`);
              })
              .catch(handleApiError);
          }}
          onReleaseLock={(target_kind, target_id) => {
            void (apiStudioId
              ? cad2dApi.releaseLock(projectId, { target_kind, target_id, studio_id: apiStudioId }, apiStudioId)
              : cad2dApi.releaseLock(projectId, { target_kind, target_id })
            )
              .then(() => {
                setLocks((prev) => prev.filter((l) => l.target_id !== target_id));
                setCmdStatus(`Released lock ${target_id}`);
              })
              .catch(handleApiError);
          }}
          onCalibrateUnderlay={(pts_src, pts_dst) => {
            void (apiStudioId
              ? cad2dApi.calibrateUnderlay(projectId, { pts_src, pts_dst }, cadState.cadEtag, apiStudioId)
              : cad2dApi.calibrateUnderlay(projectId, { pts_src, pts_dst }, cadState.cadEtag)
            )
              .then((res) => {
                setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
                setCmdStatus(`Underlay calibrated (scale ${res.transform.scale.toFixed(3)})`);
              })
              .catch(handleApiError);
          }}
          onAttachXref={(source_ref_id) => {
            void (apiStudioId
              ? cad2dApi.attachXref(projectId, { source_ref_id, mode: "overlay" }, cadState.cadEtag, apiStudioId)
              : cad2dApi.attachXref(projectId, { source_ref_id, mode: "overlay" }, cadState.cadEtag)
            )
              .then((res) => {
                setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
                setCmdStatus(`XREF ${source_ref_id} attached`);
              })
              .catch(handleApiError);
          }}
          onBindXref={(xrefId) => {
            void (apiStudioId
              ? cad2dApi.bindXref(projectId, xrefId, cadState.cadEtag, apiStudioId)
              : cad2dApi.bindXref(projectId, xrefId, cadState.cadEtag)
            )
              .then((res) => {
                setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
                setCmdStatus(`XREF ${xrefId} bound`);
              })
              .catch(handleApiError);
          }}
          onUpdateSheetTitleBlock={(patch) => {
            void (apiStudioId
              ? cad2dApi.upsertSheet(projectId, activeSheetId, patch, cadState.cadEtag, apiStudioId)
              : cad2dApi.upsertSheet(projectId, activeSheetId, patch, cadState.cadEtag)
            )
              .then((res) => {
                setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq));
              })
              .catch(handleApiError);
          }}
          onPreviewBimSync={() => {
            setBimPreviewLoading(true);
            setCmdError(null);
            void (apiStudioId
              ? cad2dApi.previewBimSync(projectId, apiStudioId)
              : cad2dApi.previewBimSync(projectId)
            )
              .then((res) => {
                setBimPreview(res);
                setCmdStatus(`BIM Sync preview ready (${res.wall_count} walls)`);
              })
              .catch(handleApiError)
              .finally(() => setBimPreviewLoading(false));
          }}
          onCommitBimSync={() => {
            setBimCommitLoading(true);
            setCmdError(null);
            void (apiStudioId
              ? cad2dApi.commitBimSync(projectId, cadState.cadEtag, undefined, apiStudioId)
              : cad2dApi.commitBimSync(projectId, cadState.cadEtag)
            )
              .then((res) => {
                setCmdStatus(`BIM Sync committed rev #${res.revision_number}`);
                setCadState((prev) => ({ ...prev, dirty: false, cadEtag: res.cad_etag }));
                onModelSynced?.();
                onDraftSynced?.();
              })
              .catch(handleApiError)
              .finally(() => setBimCommitLoading(false));
          }}
          onSolveConstraints={() => void commitOps([{ op: "solve_constraints" }], false)}
        />
      </div>

      {/* Bottom 28px Status Bar */}
      <Arch2DStatusBar
        cursorWorld={cursorWorld}
        snapEnabled={snapEnabled}
        onToggleSnap={() => setSnapEnabled((v) => !v)}
        gridEnabled={gridEnabled}
        onToggleGrid={() => setGridEnabled((v) => !v)}
        orthoEnabled={orthoEnabled}
        onToggleOrtho={() => setOrthoEnabled((v) => !v)}
        polarEnabled={polarEnabled}
        onTogglePolar={() => setPolarEnabled((v) => !v)}
        osnapEnabled={osnapEnabled}
        onToggleOsnap={() => setOsnapEnabled((v) => !v)}
        lwtEnabled={lwtEnabled}
        onToggleLwt={() => setLwtEnabled((v) => !v)}
        adaEnabled={adaEnabled}
        onToggleAda={() => setAdaEnabled((v) => !v)}
        egressEnabled={egressEnabled}
        onToggleEgress={() => setEgressEnabled((v) => !v)}
        ctbTable={ctbTable}
        onChangeCtb={(nextCtb) => {
          setCadState((prev) => ({
            ...prev,
            previewDoc: applyOpsLocally(prev.previewDoc, []),
          }));
          void (apiStudioId
            ? cad2dApi.upsertSheet(projectId, activeSheetId, { plot_style: nextCtb }, cadState.cadEtag, apiStudioId)
            : cad2dApi.upsertSheet(projectId, activeSheetId, { plot_style: nextCtb }, cadState.cadEtag)
          )
            .then((res) => setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq)))
            .catch(() => {
              setCadState((prev) => ({
                ...prev,
                previewDoc: {
                  ...prev.previewDoc,
                  plot_style_table: nextCtb,
                  sheets: (prev.previewDoc.sheets ?? []).map((s) =>
                    s.sheet_id === activeSheetId ? { ...s, plot_style: nextCtb } : s,
                  ),
                },
              }));
            });
        }}
        scaleLabel={activeSheet.scale_label}
        onChangeScale={(scale_label) => {
          void (apiStudioId
            ? cad2dApi.upsertSheet(projectId, activeSheetId, { scale_label }, cadState.cadEtag, apiStudioId)
            : cad2dApi.upsertSheet(projectId, activeSheetId, { scale_label }, cadState.cadEtag)
          )
            .then((res) => setCadState(createOptimisticState(res.document, res.cad_etag, res.journal_seq)))
            .catch(() => {
              setCadState((prev) => ({
                ...prev,
                previewDoc: {
                  ...prev.previewDoc,
                  sheets: (prev.previewDoc.sheets ?? []).map((s) =>
                    s.sheet_id === activeSheetId ? { ...s, scale_label } : s,
                  ),
                },
              }));
            });
        }}
        darkMode={darkMode}
        whiteSheetPreview={deviceDarkMode && whiteSheetPreview}
        onToggleDarkMode={() => setWhiteSheetPreview((v) => !v)}
      />
    </section>
  );
}
