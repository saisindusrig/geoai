/**
 * High-DPI Canvas2D Architectural Drafting Renderer.
 *
 * Default theme: Print Light Mode (white ISO sheet on #f1f5f9 mat + CTB ink preview)
 * with 1-click Dark CAD Mode (#0b1120).
 */

import {
  compute2DCodeSummary,
  computeDimensionMeasurement,
  evaluateBSpline,
  evaluateEllipse,
  resolvePlotPen,
  tessellateArc,
  tessellateBulgeSegment,
  tessellatePolyline,
  type CadDocumentV1,
  type CadEntity,
  type CadSheetSpec,
  type GhostProposalOverlay,
  type OsnapHit,
  type Point2D,
  type Wall2D,
} from "@/lib/arch-cad-kernel";
import type { CadLockRecord } from "@/lib/cad2d-api";
import type { NamedSectionPlane } from "@/lib/editor-clipping";

export interface Arch2DCamera {
  centerX: number;
  centerY: number;
  pixelsPerMeter: number;
}

export interface Arch2DCompareOverlay {
  active: boolean;
  mode: "before" | "after" | "overlay" | "split_wipe";
  splitRatio: number;
  afterDoc?: CadDocumentV1 | null;
}

export interface Arch2DRenderState {
  doc: CadDocumentV1;
  activeSheet: CadSheetSpec;
  camera: Arch2DCamera;
  darkMode: boolean;
  /** Optional mat background override so white-sheet preview keeps the surrounding canvas dark. */
  matDarkMode?: boolean;
  showGrid: boolean;
  showLineweights: boolean;
  showAda: boolean;
  showEgress: boolean;
  ctbTable: string;
  selectedIds: readonly string[];
  hoveredId: string | null;
  draftPoints: readonly Point2D[];
  draftTool: string;
  cursorWorld: Point2D | null;
  osnapHit: OsnapHit | null;
  dynamicHud: { lengthM: number; angleDeg: number } | null;
  ghostProposal: GhostProposalOverlay | null;
  locks: readonly CadLockRecord[];
  sectionClipLine: { pxEnu: number; pyEnu: number; nxEnu: number; nyEnu: number; active: boolean } | null;
  namedSectionPlanes?: readonly NamedSectionPlane[];
  activeSectionLabel?: string;
  compareOverlay?: Arch2DCompareOverlay | null;
}

export function worldToScreen(
  pt: Point2D,
  camera: Arch2DCamera,
  width: number,
  height: number,
  yUp = true,
): [number, number] {
  const sx = width * 0.5 + (pt[0] - camera.centerX) * camera.pixelsPerMeter;
  const dy = (pt[1] - camera.centerY) * camera.pixelsPerMeter;
  const sy = yUp ? height * 0.5 - dy : height * 0.5 + dy;
  return [sx, sy];
}

export function screenToWorld(
  sx: number,
  sy: number,
  camera: Arch2DCamera,
  width: number,
  height: number,
  yUp = true,
): Point2D {
  const wx = camera.centerX + (sx - width * 0.5) / camera.pixelsPerMeter;
  const dy = (sy - height * 0.5) / camera.pixelsPerMeter;
  const wy = yUp ? camera.centerY - dy : camera.centerY + dy;
  return [wx, wy];
}

const PAPER_DIMS_MM: Record<string, [number, number]> = {
  A0: [1189, 841],
  A1: [841, 594],
  A2: [594, 420],
  A3: [420, 297],
  A4: [297, 210],
};

function parseScaleDenom(scaleLabel?: string): number {
  const m = /^1:(\d+)$/.exec((scaleLabel || "1:100").trim());
  return m ? Math.max(20, Math.min(500, Number(m[1]))) : 100;
}

export function computeSheetBounds(activeSheet: CadSheetSpec): {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  widthM: number;
  heightM: number;
} {
  const [rawWmm, rawHmm] = PAPER_DIMS_MM[activeSheet.paper_size] ?? PAPER_DIMS_MM.A3;
  const isLandscape = activeSheet.orientation !== "portrait";
  const wMm = isLandscape ? Math.max(rawWmm, rawHmm) : Math.min(rawWmm, rawHmm);
  const hMm = isLandscape ? Math.min(rawWmm, rawHmm) : Math.max(rawWmm, rawHmm);
  const scaleDenom = parseScaleDenom(activeSheet.scale_label);
  const widthM = (wMm / 1000) * scaleDenom;
  const heightM = (hMm / 1000) * scaleDenom;
  const minX = -widthM * 0.2;
  const minY = -heightM * 0.2;
  return { minX, minY, maxX: minX + widthM, maxY: minY + heightM, widthM, heightM };
}

export function computeFitCamera(
  activeSheet: CadSheetSpec,
  doc: CadDocumentV1,
  viewWidthPx: number,
  viewHeightPx: number,
  padding = 0.06,
): Arch2DCamera {
  const sb = computeSheetBounds(activeSheet);
  let minX = sb.minX;
  let minY = sb.minY;
  let maxX = sb.maxX;
  let maxY = sb.maxY;

  const expand = (x: number, y: number) => {
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  };

  for (const w of doc.walls ?? []) {
    expand(w.start[0], w.start[1]);
    expand(w.end[0], w.end[1]);
  }
  for (const ent of doc.entities ?? []) {
    if (ent.kind === "line") {
      expand(ent.start[0], ent.start[1]);
      expand(ent.end[0], ent.end[1]);
    } else if (ent.kind === "circle" || ent.kind === "arc") {
      expand(ent.center[0] - ent.radius_m, ent.center[1] - ent.radius_m);
      expand(ent.center[0] + ent.radius_m, ent.center[1] + ent.radius_m);
    } else if (ent.kind === "polyline") {
      for (const v of ent.vertices) expand(v.x, v.y);
    } else if (ent.kind === "text" || ent.kind === "mtext") {
      expand(ent.position[0], ent.position[1]);
    }
  }

  const spanX = Math.max(1, maxX - minX);
  const spanY = Math.max(1, maxY - minY);
  const usableW = Math.max(120, viewWidthPx * (1 - 2 * padding));
  const usableH = Math.max(100, viewHeightPx * (1 - 2 * padding));
  const ppm = Math.max(2, Math.min(200, Math.min(usableW / spanX, usableH / spanY)));

  return {
    centerX: (minX + maxX) * 0.5,
    centerY: (minY + maxY) * 0.5,
    pixelsPerMeter: ppm,
  };
}

/**
 * Lift very dark custom saved strokes for dark-sheet screen contrast without
 * ever mutating the stored document color.
 */
export function ensureScreenStrokeContrast(color: string, darkMode: boolean): string {
  if (!darkMode) return color;
  const trimmed = color.trim().toLowerCase();
  const match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(trimmed);
  if (!match) return color;
  let hex = match[1];
  if (hex.length === 3) {
    hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
  }
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return lum < 0.14 ? "#F1F2F4" : color;
}

function renderArch2DCanvasSingle(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  state: Arch2DRenderState,
): void {
  const { doc, activeSheet, camera, darkMode } = state;
  const matDark = state.matDarkMode ?? darkMode;
  const yUp = doc.coord_system !== "y_down";
  const selectedSet = new Set(state.selectedIds);
  const layerMap = new Map(doc.layers.map((ly) => [ly.id, ly]));

  const toScr = (pt: Point2D) => worldToScreen(pt, camera, width, height, yUp);

  // 1. Mat Background (Print Light vs Graphite Dark)
  ctx.save();
  ctx.fillStyle = matDark ? "#18191C" : "#f1f5f9";
  ctx.fillRect(0, 0, width, height);

  // 2. ISO 5457 Paper Sheet Frame in World Coordinates
  const [rawWmm, rawHmm] = PAPER_DIMS_MM[activeSheet.paper_size] ?? PAPER_DIMS_MM.A3;
  const isLandscape = activeSheet.orientation !== "portrait";
  const wMm = isLandscape ? Math.max(rawWmm, rawHmm) : Math.min(rawWmm, rawHmm);
  const hMm = isLandscape ? Math.min(rawWmm, rawHmm) : Math.max(rawWmm, rawHmm);
  const scaleDenom = parseScaleDenom(activeSheet.scale_label);
  const sheetWorldW = (wMm / 1000) * scaleDenom;
  const sheetWorldH = (hMm / 1000) * scaleDenom;
  const sheetMinX = -sheetWorldW * 0.2;
  const sheetMinY = -sheetWorldH * 0.2;
  const [pTLx, pTLy] = toScr([sheetMinX, sheetMinY + sheetWorldH]);
  const [pBRx, pBRy] = toScr([sheetMinX + sheetWorldW, sheetMinY]);
  const rectX = Math.min(pTLx, pBRx);
  const rectY = Math.min(pTLy, pBRy);
  const rectW = Math.abs(pBRx - pTLx);
  const rectH = Math.abs(pBRy - pTLy);

  if (!darkMode) {
    ctx.fillStyle = "rgba(15, 23, 42, 0.08)";
    ctx.fillRect(rectX + 4, rectY + 4, rectW, rectH);
  }
  ctx.fillStyle = darkMode ? "#1E2024" : "#ffffff";
  ctx.fillRect(rectX, rectY, rectW, rectH);
  ctx.strokeStyle = darkMode ? "#4A505A" : "#0f172a";
  ctx.lineWidth = 1.4;
  ctx.strokeRect(rectX, rectY, rectW, rectH);

  // Inner ISO 5457 margin border
  const marginPx = Math.max(6, Math.min(14, rectW * 0.02));
  if (rectW > 80 && rectH > 60) {
    ctx.strokeStyle = darkMode ? "#383C44" : "#475569";
    ctx.lineWidth = 0.8;
    ctx.strokeRect(rectX + marginPx, rectY + marginPx, rectW - 2 * marginPx, rectH - 2 * marginPx);
  }

  // 3. Drafting Grid
  if (state.showGrid && camera.pixelsPerMeter >= 4) {
    const stepM = camera.pixelsPerMeter > 40 ? 0.5 : camera.pixelsPerMeter > 14 ? 1.0 : 5.0;
    const minWorld = screenToWorld(0, height, camera, width, height, yUp);
    const maxWorld = screenToWorld(width, 0, camera, width, height, yUp);
    const x0 = Math.floor(Math.min(minWorld[0], maxWorld[0]) / stepM) * stepM;
    const x1 = Math.ceil(Math.max(minWorld[0], maxWorld[0]) / stepM) * stepM;
    const y0 = Math.floor(Math.min(minWorld[1], maxWorld[1]) / stepM) * stepM;
    const y1 = Math.ceil(Math.max(minWorld[1], maxWorld[1]) / stepM) * stepM;

    ctx.lineWidth = 0.6;
    ctx.strokeStyle = darkMode ? "rgba(184, 192, 204, 0.14)" : "rgba(148, 163, 184, 0.25)";
    ctx.beginPath();
    for (let x = x0; x <= x1 && (x1 - x0) / stepM < 250; x += stepM) {
      const [sx] = toScr([x, 0]);
      ctx.moveTo(sx, 0);
      ctx.lineTo(sx, height);
    }
    for (let y = y0; y <= y1 && (y1 - y0) / stepM < 250; y += stepM) {
      const [, sy] = toScr([0, y]);
      ctx.moveTo(0, sy);
      ctx.lineTo(width, sy);
    }
    ctx.stroke();

    // Origin crosshair
    const [ox, oy] = toScr([0, 0]);
    ctx.strokeStyle = darkMode ? "rgba(255, 255, 255, 0.45)" : "rgba(15, 118, 110, 0.35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(ox - 10, oy);
    ctx.lineTo(ox + 10, oy);
    ctx.moveTo(ox, oy - 10);
    ctx.lineTo(ox, oy + 10);
    ctx.stroke();
  }

  // Helper to resolve pen color and pixel width
  const resolvePen = (layerId: string, overrideColor?: string | null, overrideLw?: number | null) => {
    const ly = layerMap.get(layerId);
    const aci = ly?.aci_color ?? 7;
    const lwMm = overrideLw ?? ly?.lineweight_mm ?? 0.25;
    const pen = resolvePlotPen(aci, lwMm, state.ctbTable, darkMode);
    let color = overrideColor || (state.ctbTable === "presentation-color.ctb" && ly?.color_hex ? ly.color_hex : pen.plot_color_hex);
    if (darkMode && state.ctbTable === "presentation-color.ctb" && (!overrideColor && aci === 7)) {
      color = "#F1F2F4";
    }
    color = ensureScreenStrokeContrast(color, darkMode);
    const pxWidth = state.showLineweights ? Math.max(1.0, pen.lineweight_mm * 3.8) : 1.25;
    return { color, pxWidth, frozen: Boolean(ly?.frozen) };
  };

  // 4. Underlays (XREF / PDF / Raster)
  for (const ul of doc.underlays ?? []) {
    const [ux, uy] = toScr(ul.origin_xy ?? [0, 0]);
    const boxSize = Math.max(40, 12 * (ul.scale ?? 1) * camera.pixelsPerMeter);
    ctx.save();
    ctx.globalAlpha = ul.opacity ?? 0.35;
    ctx.strokeStyle = "#94a3b8";
    ctx.setLineDash([4, 4]);
    ctx.strokeRect(ux, uy - boxSize, boxSize, boxSize);
    ctx.fillStyle = darkMode ? "#94a3b8" : "#64748b";
    ctx.font = "10px monospace";
    ctx.fillText(`UNDERLAY: ${ul.source_kind.toUpperCase()} (${ul.underlay_id})`, ux + 6, uy - boxSize + 14);
    ctx.restore();
  }

  // 5. Room Zones
  for (const rm of doc.rooms ?? []) {
    if (rm.polygon_xy.length < 3) continue;
    const ly = layerMap.get(rm.layer);
    if (ly?.frozen) continue;
    ctx.save();
    ctx.beginPath();
    rm.polygon_xy.forEach((pt, idx) => {
      const [sx, sy] = toScr(pt);
      if (idx === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    });
    ctx.closePath();
    ctx.fillStyle = darkMode ? "rgba(255, 255, 255, 0.1)" : "rgba(15, 118, 110, 0.08)";
    ctx.fill();
    ctx.strokeStyle = darkMode ? "rgba(255, 255, 255, 0.45)" : "rgba(15, 118, 110, 0.4)";
    ctx.lineWidth = 1;
    ctx.stroke();

    // Room centroid label
    let cx = 0;
    let cy = 0;
    for (const p of rm.polygon_xy) {
      cx += p[0];
      cy += p[1];
    }
    cx /= rm.polygon_xy.length;
    cy /= rm.polygon_xy.length;
    const [scx, scy] = toScr([cx, cy]);
    ctx.fillStyle = darkMode ? "#FFFFFF" : "#0f766e";
    ctx.font = "600 11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(rm.name, scx, scy - 4);
    ctx.font = "10px monospace";
    ctx.fillText(`${rm.area_m2.toFixed(1)} m²`, scx, scy + 10);
    ctx.restore();
  }

  // 6. Multi-Layer Walls
  type GhostDiffStyle = false | "added" | "modified" | "removed";
  const ghostStroke = (style: Exclude<GhostDiffStyle, false>): string => {
    if (style === "added") return darkMode ? "#4ADE80" : "#16A34A";
    if (style === "modified") return darkMode ? "#F5B94A" : "#D97706";
    return darkMode ? "#F87171" : "#DC2626";
  };
  const ghostFill = (style: Exclude<GhostDiffStyle, false>): string => {
    if (style === "added") return "rgba(22, 163, 74, 0.18)";
    if (style === "modified") return "rgba(217, 119, 6, 0.18)";
    return "rgba(220, 38, 38, 0.14)";
  };

  const drawWall = (w: Wall2D, ghost: GhostDiffStyle = false) => {
    const pen = resolvePen(w.layer, w.color_hex, w.lineweight_mm ?? 0.5);
    if (pen.frozen) return;
    const isSelected = selectedSet.has(w.entity_id);
    const isHovered = state.hoveredId === w.entity_id;

    const pts =
      Math.abs(w.bulge ?? 0) > 1e-12
        ? tessellateBulgeSegment(w.start, w.end, w.bulge ?? 0, 0.01)
        : [w.start, w.end];
    if (pts.length < 2) return;

    const halfT = w.thickness_m * 0.5;
    const leftPts: Point2D[] = [];
    const rightPts: Point2D[] = [];
    for (let i = 0; i < pts.length; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[Math.min(pts.length - 1, i + 1)];
      const dx = p1[0] - p0[0];
      const dy = p1[1] - p0[1];
      const L = Math.max(1e-9, Math.hypot(dx, dy));
      const nx = -dy / L;
      const ny = dx / L;
      leftPts.push([pts[i][0] + halfT * nx, pts[i][1] + halfT * ny]);
      rightPts.push([pts[i][0] - halfT * nx, pts[i][1] - halfT * ny]);
    }
    const ring = [...leftPts, ...rightPts.reverse()];

    ctx.save();
    if (ghost) {
      ctx.globalAlpha = ghost === "removed" ? 0.5 : 0.65;
      ctx.setLineDash(ghost === "removed" ? [3, 3] : [5, 4]);
    }
    ctx.beginPath();
    ring.forEach((pt, i) => {
      const [sx, sy] = toScr(pt);
      if (i === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    });
    ctx.closePath();
    ctx.fillStyle = ghost
      ? ghostFill(ghost)
      : isSelected
        ? darkMode ? "rgba(117, 212, 197, 0.18)" : "rgba(15, 118, 110, 0.22)"
        : darkMode
          ? "rgba(51, 65, 85, 0.7)"
          : "rgba(15, 23, 42, 0.12)";
    ctx.fill();
    ctx.strokeStyle = ghost
      ? ghostStroke(ghost)
      : isSelected
        ? darkMode ? "#75D4C5" : "#0f766e"
        : isHovered
          ? darkMode ? "#38BDF8" : "#0284c7"
          : pen.color;
    ctx.lineWidth = ghost ? Math.max(1.8, pen.pxWidth) : isSelected ? pen.pxWidth + 1.2 : pen.pxWidth;
    ctx.stroke();

    // Multi-layer cavity divider lines
    if (!ghost && (w.wall_layers?.length ?? 0) > 1 && camera.pixelsPerMeter >= 12) {
      ctx.strokeStyle = darkMode ? "rgba(148,163,184,0.45)" : "rgba(100,116,139,0.55)";
      ctx.lineWidth = 0.75;
      ctx.beginPath();
      pts.forEach((pt, i) => {
        const [sx, sy] = toScr(pt);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.stroke();
    }
    ctx.restore();
  };

  for (const w of doc.walls ?? []) {
    drawWall(w, false);
  }

  // 7. Openings (Doors with swing arcs & Windows)
  const wallMap = new Map((doc.walls ?? []).map((w) => [w.entity_id, w]));
  for (const op of doc.openings ?? []) {
    const host = wallMap.get(op.host_wall_id);
    if (!host) continue;
    const dx = host.end[0] - host.start[0];
    const dy = host.end[1] - host.start[1];
    const len = Math.max(1e-6, Math.hypot(dx, dy));
    const ux = dx / len;
    const uy = dy / len;
    const nx = -uy;
    const ny = ux;
    const centerDist = op.offset_reference === "start" ? op.offset_m : len * 0.5 + op.offset_m;
    const cx = host.start[0] + centerDist * ux;
    const cy = host.start[1] + centerDist * uy;
    const hw = op.width_m * 0.5;
    const ht = host.thickness_m * 0.5;
    const pA: Point2D = [cx - hw * ux, cy - hw * uy];
    const pB: Point2D = [cx + hw * ux, cy + hw * uy];

    const [ax, ay] = toScr(pA);
    const [bx, by] = toScr(pB);

    ctx.save();
    // Clear wall fill behind opening
    ctx.strokeStyle = darkMode ? "#18191C" : "#ffffff";
    ctx.lineWidth = Math.max(3, host.thickness_m * camera.pixelsPerMeter + 1);
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(bx, by);
    ctx.stroke();

    if (op.opening_kind === "door") {
      const swingDir = op.swing_inward === false ? -1 : 1;
      const hinge = op.swing_side === "right" ? pB : pA;
      const leafEnd: Point2D = [
        hinge[0] + swingDir * op.width_m * nx,
        hinge[1] + swingDir * op.width_m * ny,
      ];
      const [hx, hy] = toScr(hinge);
      const [lx, ly] = toScr(leafEnd);

      // Door leaf
      ctx.strokeStyle = darkMode ? "#fbbf24" : "#b45309";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(hx, hy);
      ctx.lineTo(lx, ly);
      ctx.stroke();

      // Door swing arc
      const latch = op.swing_side === "right" ? pA : pB;
      const [lax, lay] = toScr(latch);
      const rPx = Math.hypot(lx - hx, ly - hy);
      const aStart = Math.atan2(lay - hy, lax - hx);
      const aEnd = Math.atan2(ly - hy, lx - hx);
      let diff = aEnd - aStart;
      while (diff > Math.PI) diff -= 2 * Math.PI;
      while (diff < -Math.PI) diff += 2 * Math.PI;
      ctx.setLineDash([3, 3]);
      ctx.lineWidth = 1.0;
      ctx.beginPath();
      ctx.arc(hx, hy, rPx, aStart, aStart + diff, diff < 0);
      ctx.stroke();
    } else {
      // Window double glazing bar
      ctx.strokeStyle = darkMode ? "#38bdf8" : "#0284c7";
      ctx.lineWidth = 1.5;
      const [f0x, f0y] = toScr([pA[0] + ht * 0.4 * nx, pA[1] + ht * 0.4 * ny]);
      const [f1x, f1y] = toScr([pB[0] + ht * 0.4 * nx, pB[1] + ht * 0.4 * ny]);
      const [g0x, g0y] = toScr([pA[0] - ht * 0.4 * nx, pA[1] - ht * 0.4 * ny]);
      const [g1x, g1y] = toScr([pB[0] - ht * 0.4 * nx, pB[1] - ht * 0.4 * ny]);
      ctx.beginPath();
      ctx.moveTo(f0x, f0y);
      ctx.lineTo(f1x, f1y);
      ctx.moveTo(g0x, g0y);
      ctx.lineTo(g1x, g1y);
      ctx.stroke();
    }
    ctx.restore();
  }

  // 8. CAD Entities
  const drawEntity = (ent: CadEntity, ghost: GhostDiffStyle = false) => {
    const pen = resolvePen(ent.layer, ent.color_hex, ent.lineweight_mm);
    if (pen.frozen) return;
    const isSel = selectedSet.has(ent.entity_id);
    const isHov = state.hoveredId === ent.entity_id;
    const strokeCol = ghost
      ? ghostStroke(ghost)
      : isSel
        ? darkMode ? "#75D4C5" : "#0f766e"
        : isHov
          ? darkMode ? "#38BDF8" : "#0284c7"
          : pen.color;

    ctx.save();
    if (ghost) {
      ctx.globalAlpha = ghost === "removed" ? 0.55 : 0.72;
      ctx.setLineDash(ghost === "removed" ? [3, 3] : [5, 4]);
    }
    ctx.strokeStyle = strokeCol;
    ctx.fillStyle = strokeCol;
    ctx.lineWidth = ghost ? Math.max(1.8, pen.pxWidth) : isSel ? pen.pxWidth + 1.2 : pen.pxWidth;

    switch (ent.kind) {
      case "line": {
        const [x0, y0] = toScr(ent.start);
        const [x1, y1] = toScr(ent.end);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
        break;
      }
      case "polyline": {
        const pts = tessellatePolyline(ent.vertices, Boolean(ent.closed), 0.01);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          if (ent.closed) ctx.closePath();
          ctx.stroke();
        }
        break;
      }
      case "circle": {
        const [cx, cy] = toScr(ent.center);
        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(1, ent.radius_m * camera.pixelsPerMeter), 0, Math.PI * 2);
        ctx.stroke();
        break;
      }
      case "arc": {
        const pts = tessellateArc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg, 0.01);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
        break;
      }
      case "bspline": {
        const pts = evaluateBSpline(ent.control_points, ent.degree ?? 3, ent.knots, ent.weights, 48);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
        break;
      }
      case "ellipse": {
        const pts = evaluateEllipse(
          ent.center,
          ent.major_axis,
          ent.ratio,
          ent.start_param ?? 0,
          ent.end_param ?? Math.PI * 2,
          64,
        );
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
        break;
      }
      case "hatch": {
        if (ent.outer_loop.length >= 3) {
          ctx.beginPath();
          ent.outer_loop.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.closePath();
          ctx.globalAlpha = 0.16;
          ctx.fill();
          ctx.globalAlpha = 1;
          ctx.stroke();
        }
        break;
      }
      case "text":
      case "mtext": {
        const [tx, ty] = toScr(ent.position);
        const fontSize = Math.max(9, Math.min(26, (ent.height_m ?? 0.25) * camera.pixelsPerMeter));
        ctx.save();
        ctx.translate(tx, ty);
        if (ent.rotation_deg) ctx.rotate((-(ent.rotation_deg) * Math.PI) / 180);
        ctx.font = `${Math.round(fontSize)}px sans-serif`;
        ctx.textAlign = ent.anchor === "middle" ? "center" : ent.anchor === "end" ? "end" : "start";
        ctx.fillText(ent.text, 0, 0);
        ctx.restore();
        break;
      }
      case "dimension": {
        const dx = ent.p2[0] - ent.p1[0];
        const dy = ent.p2[1] - ent.p1[1];
        const L = Math.max(1e-6, Math.hypot(dx, dy));
        const nx = -dy / L;
        const ny = dx / L;
        const off = ent.offset_m ?? 0.6;
        const d1: Point2D = [ent.p1[0] + off * nx, ent.p1[1] + off * ny];
        const d2: Point2D = [ent.p2[0] + off * nx, ent.p2[1] + off * ny];
        const [s1x, s1y] = toScr(ent.p1);
        const [s2x, s2y] = toScr(ent.p2);
        const [sd1x, sd1y] = toScr(d1);
        const [sd2x, sd2y] = toScr(d2);

        ctx.strokeStyle = isSel ? (darkMode ? "#75D4C5" : "#0f766e") : darkMode ? "#F87171" : "#dc2626";
        ctx.lineWidth = 1.0;
        ctx.beginPath();
        // Extension lines
        ctx.moveTo(s1x, s1y);
        ctx.lineTo(sd1x, sd1y);
        ctx.moveTo(s2x, s2y);
        ctx.lineTo(sd2x, sd2y);
        // Dimension line
        ctx.moveTo(sd1x, sd1y);
        ctx.lineTo(sd2x, sd2y);
        // _ARCHTICK 45-deg slash ticks
        for (const [tx, ty] of [
          [sd1x, sd1y],
          [sd2x, sd2y],
        ]) {
          ctx.moveTo(tx - 4, ty + 4);
          ctx.lineTo(tx + 4, ty - 4);
        }
        ctx.stroke();

        const meas = computeDimensionMeasurement(ent);
        const label = ent.label_text || meas.label;
        const midX = 0.5 * (sd1x + sd2x);
        const midY = 0.5 * (sd1y + sd2y);
        ctx.fillStyle = darkMode ? "#fca5a5" : "#991b1b";
        ctx.font = "600 10px monospace";
        ctx.textAlign = "center";
        ctx.fillText(label, midX, midY - 5);
        break;
      }
      case "revision_cloud": {
        if (ent.vertices.length >= 3) {
          ctx.strokeStyle = "#dc2626";
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          for (let i = 0; i < ent.vertices.length; i++) {
            const a = toScr(ent.vertices[i]);
            const b = toScr(ent.vertices[(i + 1) % ent.vertices.length]);
            const mx = 0.5 * (a[0] + b[0]);
            const my = 0.5 * (a[1] + b[1]);
            const dx = b[0] - a[0];
            const dy = b[1] - a[1];
            const nx = -dy * 0.18;
            const ny = dx * 0.18;
            if (i === 0) ctx.moveTo(a[0], a[1]);
            ctx.quadraticCurveTo(mx + nx, my + ny, b[0], b[1]);
          }
          ctx.closePath();
          ctx.stroke();
        }
        break;
      }
      case "detail_callout": {
        const [cx, cy] = toScr(ent.center);
        const rPx = Math.max(8, ent.radius_m * camera.pixelsPerMeter);
        ctx.strokeStyle = "#2563eb";
        ctx.setLineDash([5, 3]);
        ctx.beginPath();
        ctx.arc(cx, cy, rPx, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = "#2563eb";
        ctx.font = "600 10px monospace";
        ctx.fillText(`${ent.callout_id} (${ent.target_scale ?? "1:20"})`, cx + rPx + 4, cy);
        break;
      }
      case "section_cut_marker": {
        const rawPath =
          ent.path_points && ent.path_points.length >= 2
            ? ent.path_points
            : [ent.start, ent.end];
        const drawPts =
          ent.is_curved && rawPath.length >= 3
            ? evaluateBSpline(rawPath, Math.min(3, rawPath.length - 1), undefined, undefined, 48)
            : rawPath;
        const [ax, ay] = toScr(drawPts[0]);
        const [bx, by] = toScr(drawPts[drawPts.length - 1]);
        ctx.save();
        ctx.strokeStyle = darkMode ? "#38bdf8" : "#0f766e";
        ctx.lineWidth = 2.0;
        ctx.setLineDash([10, 4, 2, 4]);
        ctx.beginPath();
        drawPts.forEach((pt, idx) => {
          const [sx, sy] = toScr(pt);
          if (idx === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.stroke();
        ctx.setLineDash([]);
        const tag = ent.section_label.split("-")[0] || "A";
        for (const [px, py] of [
          [ax, ay],
          [bx, by],
        ]) {
          ctx.fillStyle = darkMode ? "#38bdf8" : "#0f766e";
          ctx.beginPath();
          ctx.arc(px, py, 9, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = darkMode ? "#0b1120" : "#ffffff";
          ctx.font = "700 9px sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(tag, px, py);
        }
        if (typeof ent.pitch_deg === "number" && Math.abs(ent.pitch_deg - 90) > 1) {
          const midPt = drawPts[Math.floor(drawPts.length / 2)];
          const [mx, my] = toScr(midPt);
          ctx.fillStyle = darkMode ? "#bae6fd" : "#0f766e";
          ctx.font = "600 9px monospace";
          ctx.textAlign = "center";
          ctx.fillText(`${ent.section_label} · ${Math.round(ent.pitch_deg)}°`, mx, my - 10);
        }
        ctx.restore();
        break;
      }
      case "leader": {
        if (ent.points.length >= 2) {
          ctx.beginPath();
          ent.points.forEach((p, i) => {
            const [sx, sy] = toScr(p);
            if (i === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
          const last = toScr(ent.points[ent.points.length - 1]);
          ctx.font = "10px sans-serif";
          ctx.fillText(ent.text, last[0] + 4, last[1] - 3);
        }
        break;
      }
      default:
        break;
    }
    ctx.restore();
  };

  for (const ent of doc.entities) {
    drawEntity(ent, false);
  }

  // 9. Ghost Proposal Diff Overlay (added / modified / removed)
  if (state.ghostProposal) {
    const baseWallsMap = new Map((doc.walls ?? []).map((w) => [w.entity_id, w]));
    const baseEntsMap = new Map(doc.entities.map((e) => [e.entity_id, e]));
    const prevWallsMap = new Map((state.ghostProposal.previewDoc.walls ?? []).map((w) => [w.entity_id, w]));
    const prevEntsMap = new Map(state.ghostProposal.previewDoc.entities.map((e) => [e.entity_id, e]));
    const addedSet = new Set(state.ghostProposal.addedIds ?? []);
    const modifiedSet = new Set(state.ghostProposal.modifiedIds ?? []);
    const removedSet = new Set(state.ghostProposal.removedIds ?? []);

    for (const w of state.ghostProposal.previewDoc.walls ?? []) {
      const baseW = baseWallsMap.get(w.entity_id);
      if (!baseW || addedSet.has(w.entity_id)) {
        drawWall(w, "added");
      } else if (modifiedSet.has(w.entity_id) || JSON.stringify(baseW) !== JSON.stringify(w)) {
        drawWall(w, "modified");
      }
    }
    for (const e of state.ghostProposal.previewDoc.entities) {
      const baseE = baseEntsMap.get(e.entity_id);
      if (!baseE || addedSet.has(e.entity_id)) {
        drawEntity(e, "added");
      } else if (modifiedSet.has(e.entity_id) || JSON.stringify(baseE) !== JSON.stringify(e)) {
        drawEntity(e, "modified");
      }
    }
    for (const w of doc.walls ?? []) {
      if (removedSet.has(w.entity_id) || !prevWallsMap.has(w.entity_id)) {
        drawWall(w, "removed");
      }
    }
    for (const e of doc.entities) {
      if (removedSet.has(e.entity_id) || !prevEntsMap.has(e.entity_id)) {
        drawEntity(e, "removed");
      }
    }
  }

  // 10. Live 2D Code Overlays (ADA 1500 mm Turning Circles + Shortest Egress Path)
  if (state.showAda || state.showEgress) {
    const summary = compute2DCodeSummary(doc);
    if (state.showAda) {
      for (const ada of summary.adaCircles) {
        const [cx, cy] = toScr(ada.center);
        const rPx = ada.radius_m * camera.pixelsPerMeter;
        ctx.save();
        ctx.strokeStyle = ada.ok ? (darkMode ? "#FFFFFF" : "#0f766e") : darkMode ? "#F87171" : "#dc2626";
        ctx.fillStyle = ada.ok ? (darkMode ? "rgba(255, 255, 255, 0.08)" : "rgba(15, 118, 110, 0.08)") : "rgba(220, 38, 38, 0.1)";
        ctx.setLineDash([4, 3]);
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(4, rPx), 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = ada.ok ? (darkMode ? "#FFFFFF" : "#0f766e") : darkMode ? "#F87171" : "#dc2626";
        ctx.font = "600 9px monospace";
        ctx.textAlign = "center";
        ctx.fillText(`ADA ⌀1.5m ${ada.ok ? "✓" : "✕"}`, cx, cy + 3);
        ctx.restore();
      }
    }
    if (state.showEgress) {
      for (const eg of summary.egressPaths) {
        if (eg.points.length === 0) continue;
        const isPending = eg.status === "pending";
        const isOk = !isPending && eg.ok;
        const strokeColor = isPending ? "#D97706" : isOk ? "#ea580c" : "#DC2626";
        ctx.save();
        ctx.strokeStyle = strokeColor;
        ctx.setLineDash([6, 4]);
        ctx.lineWidth = 2;
        if (eg.points.length >= 2) {
          ctx.beginPath();
          eg.points.forEach((p, idx) => {
            const [sx, sy] = toScr(p);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
        const midIdx = Math.max(0, Math.floor((eg.points.length - 1) / 2));
        const mid =
          eg.points.length >= 2
            ? toScr([
                0.5 * (eg.points[midIdx][0] + eg.points[midIdx + 1][0]),
                0.5 * (eg.points[midIdx][1] + eg.points[midIdx + 1][1]),
              ])
            : toScr(eg.points[0]);
        ctx.setLineDash([]);
        ctx.fillStyle = strokeColor;
        ctx.font = "600 10px monospace";
        const label = isPending
          ? "Egress Pending"
          : isOk
            ? `Egress ${eg.length_m.toFixed(1)} m ✓`
            : Number.isFinite(eg.length_m)
              ? `Egress ${eg.length_m.toFixed(1)} m ✕`
              : "Egress Blocked ✕";
        ctx.fillText(label, mid[0] + 4, mid[1] - 6);
        ctx.restore();
      }
    }
  }

  // 11. Interactive Section Clip Line (synchronized to 3D viewport)
  if (state.sectionClipLine?.active) {
    const { pxEnu, pyEnu, nxEnu, nyEnu } = state.sectionClipLine;
    // Tangent perpendicular to normal
    const tx = -nyEnu;
    const ty = nxEnu;
    const halfSpan = Math.max(8, sheetWorldW * 0.45);
    const pStart: Point2D = [pxEnu - tx * halfSpan, pyEnu - ty * halfSpan];
    const pEnd: Point2D = [pxEnu + tx * halfSpan, pyEnu + ty * halfSpan];
    const [ax, ay] = toScr(pStart);
    const [bx, by] = toScr(pEnd);
    const [mx, my] = toScr([pxEnu, pyEnu]);
    const [nxTip, nyTip] = toScr([pxEnu + nxEnu * 1.4, pyEnu + nyEnu * 1.4]);

    ctx.save();
    ctx.strokeStyle = darkMode ? "#FFFFFF" : "#0f766e";
    ctx.lineWidth = 2.2;
    ctx.setLineDash([12, 5, 3, 5]);
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(bx, by);
    ctx.stroke();
    ctx.setLineDash([]);

    // Cut direction arrow
    ctx.beginPath();
    ctx.moveTo(mx, my);
    ctx.lineTo(nxTip, nyTip);
    ctx.stroke();

    const activeTag = state.activeSectionLabel?.split("-")[0] || "A";
    for (const [px, py] of [
      [ax, ay],
      [bx, by],
    ]) {
      ctx.fillStyle = darkMode ? "#ffffff" : "#0F766E";
      ctx.beginPath();
      ctx.arc(px, py, 10, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = darkMode ? "#18191C" : "#ffffff";
      ctx.font = "700 10px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(activeTag, px, py);
    }
    ctx.restore();
  }

  // 11b. Active Named Section Planes (A-A, B-B, C-C) including curved/oblique cuts
  for (const sec of state.namedSectionPlanes ?? []) {
    if (!sec.active) continue;
    const tag = sec.label.split("-")[0] || sec.id;
    const nLen = Math.hypot(sec.nxEnu, sec.nyEnu) || 1;
    const nx = (sec.nxEnu / nLen) * (sec.flipped ? -1 : 1);
    const ny = (sec.nyEnu / nLen) * (sec.flipped ? -1 : 1);
    const drawPts =
      sec.pathPointsEnu && sec.pathPointsEnu.length >= 2
        ? sec.pathPointsEnu.length >= 3
          ? evaluateBSpline(sec.pathPointsEnu, Math.min(3, sec.pathPointsEnu.length - 1), undefined, undefined, 48)
          : sec.pathPointsEnu
        : (() => {
            const tx = -ny;
            const ty = nx;
            const halfSpan = Math.max(6, sheetWorldW * 0.38);
            return [
              [sec.pxEnu - tx * halfSpan, sec.pyEnu - ty * halfSpan] as Point2D,
              [sec.pxEnu + tx * halfSpan, sec.pyEnu + ty * halfSpan] as Point2D,
            ];
          })();
    const [ax, ay] = toScr(drawPts[0]);
    const [bx, by] = toScr(drawPts[drawPts.length - 1]);
    const [mx, my] = toScr([sec.pxEnu, sec.pyEnu]);
    const [nxTip, nyTip] = toScr([sec.pxEnu + nx * 1.2, sec.pyEnu + ny * 1.2]);
    ctx.save();
    ctx.strokeStyle = darkMode ? "#38bdf8" : "#0284c7";
    ctx.lineWidth = 1.8;
    ctx.setLineDash([8, 4, 2, 4]);
    ctx.beginPath();
    drawPts.forEach((pt, idx) => {
      const [sx, sy] = toScr(pt);
      if (idx === 0) ctx.moveTo(sx, sy);
      else ctx.lineTo(sx, sy);
    });
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(mx, my);
    ctx.lineTo(nxTip, nyTip);
    ctx.stroke();
    for (const [px, py] of [
      [ax, ay],
      [bx, by],
    ]) {
      ctx.fillStyle = darkMode ? "#38bdf8" : "#0284c7";
      ctx.beginPath();
      ctx.arc(px, py, 9, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = darkMode ? "#0b1120" : "#ffffff";
      ctx.font = "700 9px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(tag, px, py);
    }
    ctx.restore();
  }

  // 12. Collaborator Lock Badges
  for (const lk of state.locks.slice(0, 6)) {
    const ent =
      doc.entities.find((e) => e.entity_id === lk.target_id) ??
      (doc.walls ?? []).find((w) => w.entity_id === lk.target_id);
    if (!ent) continue;
    let anchor: Point2D = [0, 0];
    if ("start" in ent) anchor = ent.start;
    else if ("center" in ent) anchor = ent.center;
    else if ("position" in ent) anchor = ent.position;
    const [lx, ly] = toScr(anchor);
    ctx.save();
    ctx.fillStyle = darkMode ? "#ffffff" : "#0F766E";
    ctx.fillRect(lx + 6, ly - 20, 118, 16);
    ctx.fillStyle = darkMode ? "#18191C" : "#ffffff";
    ctx.font = "600 9px monospace";
    ctx.fillText(`⊕ ${lk.holder_name || `User #${lk.holder_user_id}`} · ${lk.target_id.slice(0, 8)}`, lx + 10, ly - 9);
    ctx.restore();
  }

  // 13. Draft Rubber-Band Preview & OSNAP Badge & Dynamic Input HUD
  if (state.draftPoints.length > 0 && state.cursorWorld) {
    ctx.save();
    ctx.strokeStyle = darkMode ? "#75D4C5" : "#0f766e";
    ctx.lineWidth = 1.6;
    ctx.setLineDash([4, 3]);
    if (state.draftTool === "ellipse" && state.draftPoints.length === 1) {
      const center = state.draftPoints[0];
      const maj: Point2D = [state.cursorWorld[0] - center[0], state.cursorWorld[1] - center[1]];
      const pts = evaluateEllipse(center, maj, 0.5, 0, Math.PI * 2, 48);
      if (pts.length >= 2) {
        ctx.beginPath();
        pts.forEach((p, idx) => {
          const [sx, sy] = toScr(p);
          if (idx === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.stroke();
      }
    } else if (state.draftTool === "spline" && state.draftPoints.length >= 2) {
      const ctrl = [...state.draftPoints, state.cursorWorld];
      const pts = evaluateBSpline(ctrl, Math.min(3, ctrl.length - 1), undefined, undefined, 48);
      if (pts.length >= 2) {
        ctx.beginPath();
        pts.forEach((p, idx) => {
          const [sx, sy] = toScr(p);
          if (idx === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.stroke();
      }
    } else {
      ctx.beginPath();
      state.draftPoints.forEach((p, idx) => {
        const [sx, sy] = toScr(p);
        if (idx === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      const [cx, cy] = toScr(state.cursorWorld);
      ctx.lineTo(cx, cy);
      ctx.stroke();
    }
    ctx.restore();
  }

  if (state.osnapHit) {
    const [ox, oy] = toScr(state.osnapHit.point);
    ctx.save();
    ctx.strokeStyle = "#d97706";
    ctx.lineWidth = 2;
    ctx.strokeRect(ox - 5, oy - 5, 10, 10);
    ctx.fillStyle = "#d97706";
    ctx.font = "700 9px monospace";
    ctx.fillText(state.osnapHit.mode.slice(0, 4).toUpperCase(), ox + 8, oy - 6);
    ctx.restore();
  }

  if (state.dynamicHud && state.cursorWorld) {
    const [cx, cy] = toScr(state.cursorWorld);
    const txt = `${state.dynamicHud.lengthM.toFixed(3)} m ∠ ${state.dynamicHud.angleDeg.toFixed(1)}°`;
    ctx.save();
    ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
    ctx.fillRect(cx + 14, cy + 12, 134, 20);
    ctx.fillStyle = "#FFFFFF";
    ctx.font = "600 10px monospace";
    ctx.fillText(txt, cx + 20, cy + 25);
    ctx.restore();
  }

  // 14. ISO 7200 Title Block (bottom-right of paper sheet)
  if (rectW > 220 && rectH > 140) {
    const tbW = Math.min(230, rectW * 0.42);
    const tbH = 54;
    const tbX = rectX + rectW - marginPx - tbW;
    const tbY = rectY + rectH - marginPx - tbH;
    ctx.save();
    ctx.fillStyle = darkMode ? "rgba(37, 39, 43, 0.94)" : "rgba(255, 255, 255, 0.96)";
    ctx.fillRect(tbX, tbY, tbW, tbH);
    ctx.strokeStyle = darkMode ? "#4A505A" : "#0f172a";
    ctx.lineWidth = 1;
    ctx.strokeRect(tbX, tbY, tbW, tbH);

    ctx.fillStyle = darkMode ? "#F1F2F4" : "#0f172a";
    ctx.font = "700 10px sans-serif";
    ctx.fillText(activeSheet.title.slice(0, 32), tbX + 8, tbY + 16);
    ctx.fillStyle = darkMode ? "#B8C0CC" : "#475569";
    ctx.font = "10px monospace";
    ctx.fillText(
      `${activeSheet.sheet_id} · ${activeSheet.scale_label} · ${activeSheet.paper_size}`,
      tbX + 8,
      tbY + 32,
    );
    ctx.fillText(
      `${activeSheet.suitability_code ?? "S0"} · ${activeSheet.cde_state ?? "WIP"} · ${activeSheet.readiness_state ?? "PRELIMINARY"}`,
      tbX + 8,
      tbY + 46,
    );
    ctx.restore();
  }

  ctx.restore();
}

export function renderArch2DCanvas(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  state: Arch2DRenderState,
): void {
  const cmp = state.compareOverlay;
  if (!cmp?.active || !cmp.afterDoc) {
    renderArch2DCanvasSingle(ctx, width, height, state);
    return;
  }

  if (cmp.mode === "before") {
    renderArch2DCanvasSingle(ctx, width, height, {
      ...state,
      ghostProposal: null,
      compareOverlay: null,
    });
    return;
  }

  if (cmp.mode === "after") {
    renderArch2DCanvasSingle(ctx, width, height, {
      ...state,
      doc: cmp.afterDoc,
      ghostProposal: null,
      compareOverlay: null,
    });
    return;
  }

  if (cmp.mode === "overlay") {
    renderArch2DCanvasSingle(ctx, width, height, {
      ...state,
      ghostProposal: state.ghostProposal ?? {
        proposalId: "compare-overlay",
        label: "Staged",
        ops: [],
        previewDoc: cmp.afterDoc,
        createdAt: "",
      },
      compareOverlay: null,
    });
    return;
  }

  // Split-Wipe: clip left [0 .. splitX] to Before (saved) and right [splitX .. width] to After (staged)
  const clampedRatio = Number.isFinite(cmp.splitRatio)
    ? Math.min(1, Math.max(0, cmp.splitRatio))
    : 0.5;
  const splitX = Math.round(clampedRatio * width);
  const canClip = typeof ctx.rect === "function" && typeof ctx.clip === "function";

  // Left (Before)
  ctx.save();
  if (canClip) {
    ctx.beginPath();
    ctx.rect(0, 0, splitX, height);
    ctx.clip();
  }
  renderArch2DCanvasSingle(ctx, width, height, {
    ...state,
    ghostProposal: null,
    compareOverlay: null,
  });
  ctx.restore();

  // Right (After)
  ctx.save();
  if (canClip) {
    ctx.beginPath();
    ctx.rect(splitX, 0, Math.max(0, width - splitX), height);
    ctx.clip();
  }
  renderArch2DCanvasSingle(ctx, width, height, {
    ...state,
    doc: cmp.afterDoc,
    ghostProposal: null,
    compareOverlay: null,
  });
  ctx.restore();

  // Crisp split divider line
  ctx.save();
  ctx.strokeStyle = state.darkMode ? "#38BDF8" : "#0F766E";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(splitX, 0);
  ctx.lineTo(splitX, height);
  ctx.stroke();
  ctx.restore();
}
