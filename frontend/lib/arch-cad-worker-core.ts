/**
 * Pure Web-Worker-safe CAD tessellation, spatial indexing, and OSNAP request processor.
 */

import {
  findBestOsnap,
  tessellateArc,
  tessellateBulgeSegment,
  tessellatePolyline,
  type CadDocumentV1,
  type OsnapHit,
  type OsnapOptions,
  type Point2D,
} from "@/lib/arch-cad-kernel";
import {
  ArchSpatialIndex,
  packDocumentSpatialBuffers,
  type SpatialPackedBuffers,
} from "@/lib/arch-cad-spatial";

export interface WorkerTessellatePayload {
  type: "tessellate_and_index";
  requestId: number;
  doc: CadDocumentV1;
  maxSagittaM?: number;
}

export interface WorkerOsnapPayload {
  type: "osnap_query";
  requestId: number;
  cursor: Point2D;
  doc: CadDocumentV1;
  options?: OsnapOptions;
}

export interface WorkerPickBoxPayload {
  type: "pick_box";
  requestId: number;
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  encloseOnly?: boolean;
}

export type ArchCadWorkerRequest =
  | WorkerTessellatePayload
  | WorkerOsnapPayload
  | WorkerPickBoxPayload;

export interface WorkerTessellateResult {
  type: "tessellate_and_index_result";
  requestId: number;
  entityIds: string[];
  bboxesBuffer: ArrayBuffer;
  kindsBuffer: ArrayBuffer;
  worldBounds: [number, number, number, number];
  tessellatedPointsBuffer: ArrayBuffer;
  tessellatedRangesBuffer: ArrayBuffer;
  durationMs: number;
}

export interface WorkerOsnapResult {
  type: "osnap_query_result";
  requestId: number;
  hit: OsnapHit | null;
}

export interface WorkerPickBoxResult {
  type: "pick_box_result";
  requestId: number;
  entityIds: string[];
}

export type ArchCadWorkerResponse =
  | WorkerTessellateResult
  | WorkerOsnapResult
  | WorkerPickBoxResult;

let workerSpatialIndex: ArchSpatialIndex | null = null;

export function executeTessellateAndIndex(
  doc: CadDocumentV1,
  maxSagittaM = 0.005,
): {
  packed: SpatialPackedBuffers;
  tessellatedPoints: Float64Array;
  tessellatedRanges: Uint32Array;
  durationMs: number;
} {
  const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
  const packed = packDocumentSpatialBuffers(doc);
  workerSpatialIndex = new ArchSpatialIndex(packed);

  const flatPts: number[] = [];
  const ranges: number[] = [];

  const pushPoly = (pts: Point2D[], entIndex: number) => {
    if (pts.length === 0) return;
    const startOffset = flatPts.length / 2;
    for (const [x, y] of pts) {
      flatPts.push(x, y);
    }
    ranges.push(startOffset, pts.length, entIndex);
  };

  let idx = 0;
  for (const w of doc.walls ?? []) {
    if (Math.abs(w.bulge ?? 0) > 1e-12) {
      pushPoly(tessellateBulgeSegment(w.start, w.end, w.bulge ?? 0, maxSagittaM), idx);
    }
    idx++;
  }
  for (const e of doc.entities) {
    if (e.kind === "polyline") {
      pushPoly(tessellatePolyline(e.vertices, Boolean(e.closed), maxSagittaM), idx);
    } else if (e.kind === "arc") {
      pushPoly(tessellateArc(e.center, e.radius_m, e.start_deg, e.end_deg, maxSagittaM), idx);
    }
    idx++;
  }

  const tessellatedPoints = new Float64Array(flatPts);
  const tessellatedRanges = new Uint32Array(ranges);
  const t1 = typeof performance !== "undefined" ? performance.now() : Date.now();
  return {
    packed,
    tessellatedPoints,
    tessellatedRanges,
    durationMs: Math.max(0, t1 - t0),
  };
}

export function processWorkerRequest(
  req: ArchCadWorkerRequest,
): { response: ArchCadWorkerResponse; transferables: Transferable[] } {
  if (req.type === "tessellate_and_index") {
    const { packed, tessellatedPoints, tessellatedRanges, durationMs } = executeTessellateAndIndex(
      req.doc,
      req.maxSagittaM ?? 0.005,
    );
    const bboxesBuffer = packed.bboxes.buffer as ArrayBuffer;
    const kindsBuffer = packed.kinds.buffer as ArrayBuffer;
    const tessellatedPointsBuffer = tessellatedPoints.buffer as ArrayBuffer;
    const tessellatedRangesBuffer = tessellatedRanges.buffer as ArrayBuffer;
    return {
      response: {
        type: "tessellate_and_index_result",
        requestId: req.requestId,
        entityIds: packed.entityIds,
        bboxesBuffer,
        kindsBuffer,
        worldBounds: packed.worldBounds,
        tessellatedPointsBuffer,
        tessellatedRangesBuffer,
        durationMs,
      },
      transferables: [bboxesBuffer, kindsBuffer, tessellatedPointsBuffer, tessellatedRangesBuffer],
    };
  }
  if (req.type === "osnap_query") {
    const hit = findBestOsnap(req.cursor, req.doc, req.options);
    return {
      response: {
        type: "osnap_query_result",
        requestId: req.requestId,
        hit,
      },
      transferables: [],
    };
  }
  const entityIds = workerSpatialIndex
    ? workerSpatialIndex.queryBox(req.minX, req.minY, req.maxX, req.maxY, Boolean(req.encloseOnly))
    : [];
  return {
    response: {
      type: "pick_box_result",
      requestId: req.requestId,
      entityIds,
    },
    transferables: [],
  };
}
