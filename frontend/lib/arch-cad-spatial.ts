/**
 * Flat Typed-Array Spatial Index (Float64Array / Uint32Array) for 2D CAD Picking,
 * OSNAP Candidate Filtering, and Marquee Selection.
 *
 * Designed for zero-GC Worker <-> Main Thread transfer via Transferable ArrayBuffers.
 */

import {
  tessellateArc,
  tessellateBulgeSegment,
  tessellatePolyline,
  type CadDocumentV1,
  type CadEntity,
  type Point2D,
  type Wall2D,
} from "@/lib/arch-cad-kernel";

export interface SpatialPackedBuffers {
  count: number;
  entityIds: string[];
  /** [minX, minY, maxX, maxY] * count */
  bboxes: Float64Array;
  /** Entity kind codes: 0=entity, 1=wall, 2=room */
  kinds: Uint32Array;
  worldBounds: [number, number, number, number];
}

export function computeEntityBBox(item: CadEntity | Wall2D): [number, number, number, number] {
  if (item.kind === "wall") {
    const pts =
      Math.abs(item.bulge ?? 0) > 1e-12
        ? tessellateBulgeSegment(item.start, item.end, item.bulge ?? 0, 0.02)
        : [item.start, item.end];
    const pad = Math.max(0.02, item.thickness_m * 0.5);
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const [x, y] of pts) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
    return [minX - pad, minY - pad, maxX + pad, maxY + pad];
  }
  switch (item.kind) {
    case "line":
    case "section_cut_marker":
      return [
        Math.min(item.start[0], item.end[0]),
        Math.min(item.start[1], item.end[1]),
        Math.max(item.start[0], item.end[0]),
        Math.max(item.start[1], item.end[1]),
      ];
    case "circle":
    case "detail_callout":
      return [
        item.center[0] - item.radius_m,
        item.center[1] - item.radius_m,
        item.center[0] + item.radius_m,
        item.center[1] + item.radius_m,
      ];
    case "arc": {
      const pts = tessellateArc(item.center, item.radius_m, item.start_deg, item.end_deg, 0.05);
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of pts) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return [minX, minY, maxX, maxY];
    }
    case "ellipse": {
      const r = Math.hypot(item.major_axis[0], item.major_axis[1]);
      return [item.center[0] - r, item.center[1] - r, item.center[0] + r, item.center[1] + r];
    }
    case "polyline": {
      const pts = tessellatePolyline(item.vertices, Boolean(item.closed), 0.05);
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of pts) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : [0, 0, 0, 0];
    }
    case "hatch": {
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of item.outer_loop) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : [0, 0, 0, 0];
    }
    case "revision_cloud": {
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of item.vertices) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : [0, 0, 0, 0];
    }
    case "bspline": {
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of item.control_points) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : [0, 0, 0, 0];
    }
    case "dimension":
      return [
        Math.min(item.p1[0], item.p2[0]) - 0.5,
        Math.min(item.p1[1], item.p2[1]) - 0.5,
        Math.max(item.p1[0], item.p2[0]) + 0.5,
        Math.max(item.p1[1], item.p2[1]) + 0.5,
      ];
    case "leader": {
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of item.points) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : [0, 0, 0, 0];
    }
    case "text":
    case "mtext": {
      const h = item.height_m ?? 0.25;
      const w = Math.max(h * 2, item.text.length * h * 0.6);
      return [item.position[0], item.position[1] - h, item.position[0] + w, item.position[1] + h];
    }
    case "block_insert":
      return [item.insert[0] - 0.5, item.insert[1] - 0.5, item.insert[0] + 0.5, item.insert[1] + 0.5];
    case "underlay": {
      const ox = item.origin_xy?.[0] ?? 0;
      const oy = item.origin_xy?.[1] ?? 0;
      const sc = item.scale ?? 1;
      return [ox - 10 * sc, oy - 10 * sc, ox + 10 * sc, oy + 10 * sc];
    }
    default:
      return [0, 0, 0, 0];
  }
}

export function packDocumentSpatialBuffers(doc: CadDocumentV1): SpatialPackedBuffers {
  const items: Array<{ id: string; bbox: [number, number, number, number]; kindCode: number }> = [];

  for (const w of doc.walls ?? []) {
    items.push({ id: w.entity_id, bbox: computeEntityBBox(w), kindCode: 1 });
  }
  for (const e of doc.entities) {
    items.push({ id: e.entity_id, bbox: computeEntityBBox(e), kindCode: 0 });
  }
  for (const r of doc.rooms ?? []) {
    if (r.polygon_xy.length >= 3) {
      let minX = Infinity;
      let minY = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      for (const [x, y] of r.polygon_xy) {
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
      items.push({ id: r.entity_id || r.room_id, bbox: [minX, minY, maxX, maxY], kindCode: 2 });
    }
  }

  const count = items.length;
  const bboxes = new Float64Array(count * 4);
  const kinds = new Uint32Array(count);
  const entityIds: string[] = new Array(count);

  let wMinX = Infinity;
  let wMinY = Infinity;
  let wMaxX = -Infinity;
  let wMaxY = -Infinity;

  for (let i = 0; i < count; i++) {
    const it = items[i];
    entityIds[i] = it.id;
    kinds[i] = it.kindCode;
    const base = i * 4;
    bboxes[base] = it.bbox[0];
    bboxes[base + 1] = it.bbox[1];
    bboxes[base + 2] = it.bbox[2];
    bboxes[base + 3] = it.bbox[3];
    if (it.bbox[0] < wMinX) wMinX = it.bbox[0];
    if (it.bbox[1] < wMinY) wMinY = it.bbox[1];
    if (it.bbox[2] > wMaxX) wMaxX = it.bbox[2];
    if (it.bbox[3] > wMaxY) wMaxY = it.bbox[3];
  }

  const worldBounds: [number, number, number, number] =
    count > 0 && Number.isFinite(wMinX) ? [wMinX, wMinY, wMaxX, wMaxY] : [0, 0, 20, 14];

  return { count, entityIds, bboxes, kinds, worldBounds };
}

/**
 * Uniform spatial hash grid over flat Float64Array bboxes + Uint32Array cell lists.
 */
export class ArchSpatialIndex {
  readonly count: number;
  readonly entityIds: string[];
  readonly bboxes: Float64Array;
  readonly kinds: Uint32Array;
  readonly worldBounds: [number, number, number, number];
  private readonly gridCols: number;
  private readonly gridRows: number;
  private readonly cellW: number;
  private readonly cellH: number;
  private readonly buckets: Map<number, Uint32Array>;
  private readonly seenStamp: Uint32Array;
  private queryStamp = 0;

  constructor(packed: SpatialPackedBuffers, gridDim?: number) {
    this.count = packed.count;
    this.entityIds = packed.entityIds;
    this.bboxes = packed.bboxes;
    this.kinds = packed.kinds;
    this.worldBounds = packed.worldBounds;
    const resolvedDim =
      gridDim !== undefined
        ? Math.max(4, gridDim)
        : Math.max(16, Math.min(128, Math.ceil(Math.sqrt(Math.max(16, packed.count)))));
    this.gridCols = resolvedDim;
    this.gridRows = resolvedDim;
    this.seenStamp = new Uint32Array(this.count);

    const spanX = Math.max(1.0, this.worldBounds[2] - this.worldBounds[0]);
    const spanY = Math.max(1.0, this.worldBounds[3] - this.worldBounds[1]);
    this.cellW = spanX / this.gridCols;
    this.cellH = spanY / this.gridRows;

    const tmp = new Map<number, number[]>();
    for (let i = 0; i < this.count; i++) {
      const base = i * 4;
      const c0 = this.clampCol(Math.floor((this.bboxes[base] - this.worldBounds[0]) / this.cellW));
      const r0 = this.clampRow(Math.floor((this.bboxes[base + 1] - this.worldBounds[1]) / this.cellH));
      const c1 = this.clampCol(Math.floor((this.bboxes[base + 2] - this.worldBounds[0]) / this.cellW));
      const r1 = this.clampRow(Math.floor((this.bboxes[base + 3] - this.worldBounds[1]) / this.cellH));
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          const key = r * this.gridCols + c;
          let arr = tmp.get(key);
          if (!arr) {
            arr = [];
            tmp.set(key, arr);
          }
          arr.push(i);
        }
      }
    }

    this.buckets = new Map();
    for (const [k, list] of tmp.entries()) {
      this.buckets.set(k, new Uint32Array(list));
    }
  }

  static fromDocument(doc: CadDocumentV1): ArchSpatialIndex {
    return new ArchSpatialIndex(packDocumentSpatialBuffers(doc));
  }

  private clampCol(c: number): number {
    return Math.max(0, Math.min(this.gridCols - 1, c));
  }

  private clampRow(r: number): number {
    return Math.max(0, Math.min(this.gridRows - 1, r));
  }

  queryBoxIndices(minX: number, minY: number, maxX: number, maxY: number, encloseOnly = false): number[] {
    if (this.count === 0) return [];
    const c0 = this.clampCol(Math.floor((minX - this.worldBounds[0]) / this.cellW));
    const r0 = this.clampRow(Math.floor((minY - this.worldBounds[1]) / this.cellH));
    const c1 = this.clampCol(Math.floor((maxX - this.worldBounds[0]) / this.cellW));
    const r1 = this.clampRow(Math.floor((maxY - this.worldBounds[1]) / this.cellH));

    this.queryStamp += 1;
    if (this.queryStamp >= 0xffffffff) {
      this.seenStamp.fill(0);
      this.queryStamp = 1;
    }
    const stamp = this.queryStamp;
    const out: number[] = [];
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const bucket = this.buckets.get(r * this.gridCols + c);
        if (!bucket) continue;
        for (let k = 0; k < bucket.length; k++) {
          const idx = bucket[k];
          if (this.seenStamp[idx] === stamp) continue;
          this.seenStamp[idx] = stamp;
          const base = idx * 4;
          const bx0 = this.bboxes[base];
          const by0 = this.bboxes[base + 1];
          const bx1 = this.bboxes[base + 2];
          const by1 = this.bboxes[base + 3];
          if (encloseOnly) {
            if (bx0 >= minX && by0 >= minY && bx1 <= maxX && by1 <= maxY) {
              out.push(idx);
            }
          } else {
            if (bx1 >= minX && bx0 <= maxX && by1 >= minY && by0 <= maxY) {
              out.push(idx);
            }
          }
        }
      }
    }
    return out;
  }

  queryBox(minX: number, minY: number, maxX: number, maxY: number, encloseOnly = false): string[] {
    const indices = this.queryBoxIndices(minX, minY, maxX, maxY, encloseOnly);
    const out: string[] = new Array(indices.length);
    for (let i = 0; i < indices.length; i++) {
      out[i] = this.entityIds[indices[i]];
    }
    return out;
  }

  pickPoint(pt: Point2D, toleranceM = 0.25): string[] {
    return this.queryBox(pt[0] - toleranceM, pt[1] - toleranceM, pt[0] + toleranceM, pt[1] + toleranceM, false);
  }
}
