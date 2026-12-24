/**
 * Pure Web-Worker-safe CAD tessellation, persistent spatial indexing, and OSNAP request processor.
 */

import {
  evaluateBSpline,
  evaluateEllipse,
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

export interface WorkerSyncDocPayload {
  type: "sync_doc";
  requestId: number;
  doc: CadDocumentV1;
  docKey?: string;
}

export interface WorkerTessellatePayload {
  type: "tessellate_and_index";
  requestId: number;
  doc: CadDocumentV1;
  maxSagittaM?: number;
  docKey?: string;
}

export interface WorkerOsnapPayload {
  type: "osnap_query";
  requestId: number;
  cursor: Point2D;
  doc?: CadDocumentV1 | null;
  options?: OsnapOptions;
  docKey?: string;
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
  | WorkerSyncDocPayload
  | WorkerTessellatePayload
  | WorkerOsnapPayload
  | WorkerPickBoxPayload;

export interface WorkerSyncDocResult {
  type: "sync_doc_result";
  requestId: number;
  docKey: string;
  count: number;
  durationMs: number;
  cached: boolean;
}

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
  | WorkerSyncDocResult
  | WorkerTessellateResult
  | WorkerOsnapResult
  | WorkerPickBoxResult;

let workerCachedDoc: CadDocumentV1 | null = null;
let workerCachedDocKey: string | null = null;
let workerSpatialIndex: ArchSpatialIndex | null = null;

export function clearWorkerSpatialCache(): void {
  workerCachedDoc = null;
  workerCachedDocKey = null;
  workerSpatialIndex = null;
}

export function computeDocumentCacheKey(doc: CadDocumentV1): string {
  const walls = doc.walls ?? [];
  const ents = doc.entities ?? [];
  const openings = doc.openings ?? [];
  const rooms = doc.rooms ?? [];
  const firstW = walls[0]?.entity_id ?? "";
  const lastW = walls[walls.length - 1];
  const lastWCoord = lastW ? `${lastW.entity_id}:${lastW.start[0]},${lastW.start[1]},${lastW.end[0]},${lastW.end[1]}` : "";
  const firstE = ents[0]?.entity_id ?? "";
  const lastE = ents[ents.length - 1]?.entity_id ?? "";
  const revHash =
    typeof doc.metadata?.revision_hash === "string" ? doc.metadata.revision_hash : "";
  return `${revHash}|w=${walls.length}:${firstW}:${lastWCoord}|e=${ents.length}:${firstE}:${lastE}|o=${openings.length}|r=${rooms.length}`;
}

function ensureWorkerIndexForDoc(doc: CadDocumentV1, explicitKey?: string): { cached: boolean; docKey: string } {
  const key = explicitKey ?? computeDocumentCacheKey(doc);
  if (
    workerSpatialIndex !== null &&
    workerCachedDoc !== null &&
    (doc === workerCachedDoc || workerCachedDocKey === key) &&
    workerSpatialIndex.count >= (doc.walls?.length ?? 0) + doc.entities.length
  ) {
    return { cached: true, docKey: key };
  }
  const packed = packDocumentSpatialBuffers(doc);
  workerSpatialIndex = new ArchSpatialIndex(packed);
  workerCachedDoc = doc;
  workerCachedDocKey = key;
  return { cached: false, docKey: key };
}

export function executeTessellateAndIndex(
  doc: CadDocumentV1,
  maxSagittaM = 0.005,
  docKey?: string,
): {
  packed: SpatialPackedBuffers;
  tessellatedPoints: Float64Array;
  tessellatedRanges: Uint32Array;
  durationMs: number;
} {
  const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
  const packed = packDocumentSpatialBuffers(doc);
  workerSpatialIndex = new ArchSpatialIndex(packed);
  workerCachedDoc = doc;
  workerCachedDocKey = docKey ?? computeDocumentCacheKey(doc);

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
    } else if (e.kind === "bspline") {
      pushPoly(evaluateBSpline(e.control_points, e.degree ?? 3, e.knots, e.weights, 64), idx);
    } else if (e.kind === "ellipse") {
      pushPoly(
        evaluateEllipse(
          e.center,
          e.major_axis,
          e.ratio,
          e.start_param ?? 0,
          e.end_param ?? Math.PI * 2,
          64,
        ),
        idx,
      );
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
  if (req.type === "sync_doc") {
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    const { cached, docKey } = ensureWorkerIndexForDoc(req.doc, req.docKey);
    const t1 = typeof performance !== "undefined" ? performance.now() : Date.now();
    return {
      response: {
        type: "sync_doc_result",
        requestId: req.requestId,
        docKey,
        count: workerSpatialIndex?.count ?? 0,
        durationMs: Math.max(0, t1 - t0),
        cached,
      },
      transferables: [],
    };
  }
  if (req.type === "tessellate_and_index") {
    const { packed, tessellatedPoints, tessellatedRanges, durationMs } = executeTessellateAndIndex(
      req.doc,
      req.maxSagittaM ?? 0.005,
      req.docKey,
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
    let targetDoc: CadDocumentV1 | null = workerCachedDoc;
    if (req.doc) {
      ensureWorkerIndexForDoc(req.doc, req.docKey);
      targetDoc = req.doc;
    }
    const hit = targetDoc
      ? findBestOsnap(req.cursor, targetDoc, req.options, workerSpatialIndex)
      : null;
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
