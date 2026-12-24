/**
 * Dedicated Web Worker & Transferable Client for 2D CAD Geometry Tessellation,
 * Flat Spatial Indexing, and OSNAP Queries.
 *
 * Uses Transferable ArrayBuffers (Float64Array / Uint32Array) off the main thread
 * when Web Workers are available, with automatic inline fallback in jsdom/Vitest/SSR.
 */

import type { CadDocumentV1, OsnapHit, OsnapOptions, Point2D } from "@/lib/arch-cad-kernel";
import { ArchSpatialIndex } from "@/lib/arch-cad-spatial";
import {
  computeDocumentCacheKey,
  processWorkerRequest,
  type ArchCadWorkerRequest,
  type ArchCadWorkerResponse,
  type WorkerOsnapResult,
  type WorkerPickBoxResult,
  type WorkerSyncDocResult,
  type WorkerTessellateResult,
} from "@/lib/arch-cad-worker-core";

export type {
  ArchCadWorkerRequest,
  ArchCadWorkerResponse,
  WorkerOsnapPayload,
  WorkerOsnapResult,
  WorkerPickBoxPayload,
  WorkerPickBoxResult,
  WorkerSyncDocPayload,
  WorkerSyncDocResult,
  WorkerTessellatePayload,
  WorkerTessellateResult,
} from "@/lib/arch-cad-worker-core";

export interface ArchCadWorkerClient {
  readonly mode: "web-worker" | "inline-fallback";
  syncDoc: (doc: CadDocumentV1, docKey?: string) => Promise<{
    docKey: string;
    count: number;
    durationMs: number;
    cached: boolean;
  }>;
  tessellateAndIndex: (doc: CadDocumentV1, maxSagittaM?: number, docKey?: string) => Promise<{
    index: ArchSpatialIndex;
    tessellatedPoints: Float64Array;
    tessellatedRanges: Uint32Array;
    durationMs: number;
  }>;
  queryOsnap: (
    cursor: Point2D,
    doc?: CadDocumentV1 | null,
    options?: OsnapOptions,
    docKey?: string,
  ) => Promise<OsnapHit | null>;
  pickBox: (minX: number, minY: number, maxX: number, maxY: number, encloseOnly?: boolean) => Promise<string[]>;
  terminate: () => void;
}

export function createArchCadWorkerClient(): ArchCadWorkerClient {
  let worker: Worker | null = null;
  let mode: "web-worker" | "inline-fallback" = "inline-fallback";
  let nextReqId = 1;
  let lastSyncedDoc: CadDocumentV1 | null = null;
  let lastSyncedKey: string | null = null;
  const pending = new Map<number, { resolve: (val: ArchCadWorkerResponse) => void; reject: (err: unknown) => void }>();

  if (typeof window !== "undefined" && typeof Worker !== "undefined") {
    try {
      worker = new Worker(new URL("./workers/arch-cad.worker.ts", import.meta.url), {
        type: "module",
      });
      mode = "web-worker";
      worker.onmessage = (ev: MessageEvent<ArchCadWorkerResponse>) => {
        const entry = pending.get(ev.data.requestId);
        if (entry) {
          pending.delete(ev.data.requestId);
          entry.resolve(ev.data);
        }
      };
      worker.onerror = () => {
        worker?.terminate();
        worker = null;
        mode = "inline-fallback";
        for (const [id, p] of pending.entries()) {
          pending.delete(id);
          p.reject(new Error("CAD Worker terminated"));
        }
      };
    } catch {
      worker = null;
      mode = "inline-fallback";
    }
  }

  const dispatch = (req: ArchCadWorkerRequest): Promise<ArchCadWorkerResponse> => {
    if (worker) {
      return new Promise((resolve, reject) => {
        pending.set(req.requestId, { resolve, reject });
        worker!.postMessage(req);
      });
    }
    const { response } = processWorkerRequest(req);
    return Promise.resolve(response);
  };

  return {
    get mode() {
      return mode;
    },
    async syncDoc(doc, docKey) {
      const resolvedKey = docKey ?? computeDocumentCacheKey(doc);
      if (lastSyncedDoc === doc && lastSyncedKey === resolvedKey) {
        return { docKey: resolvedKey, count: 0, durationMs: 0, cached: true };
      }
      const requestId = nextReqId++;
      const res = (await dispatch({
        type: "sync_doc",
        requestId,
        doc,
        docKey: resolvedKey,
      })) as WorkerSyncDocResult;
      lastSyncedDoc = doc;
      lastSyncedKey = res.docKey;
      return {
        docKey: res.docKey,
        count: res.count,
        durationMs: res.durationMs,
        cached: res.cached,
      };
    },
    async tessellateAndIndex(doc, maxSagittaM = 0.005, docKey) {
      const resolvedKey = docKey ?? computeDocumentCacheKey(doc);
      const requestId = nextReqId++;
      const res = (await dispatch({
        type: "tessellate_and_index",
        requestId,
        doc,
        maxSagittaM,
        docKey: resolvedKey,
      })) as WorkerTessellateResult;
      lastSyncedDoc = doc;
      lastSyncedKey = resolvedKey;
      const index = new ArchSpatialIndex({
        count: res.entityIds.length,
        entityIds: res.entityIds,
        bboxes: new Float64Array(res.bboxesBuffer),
        kinds: new Uint32Array(res.kindsBuffer),
        worldBounds: res.worldBounds,
      });
      return {
        index,
        tessellatedPoints: new Float64Array(res.tessellatedPointsBuffer),
        tessellatedRanges: new Uint32Array(res.tessellatedRangesBuffer),
        durationMs: res.durationMs,
      };
    },
    async queryOsnap(cursor, doc, options, docKey) {
      const requestId = nextReqId++;
      const resolvedKey = docKey ?? (doc ? computeDocumentCacheKey(doc) : lastSyncedKey ?? undefined);
      const alreadySynced =
        doc != null &&
        lastSyncedDoc === doc &&
        resolvedKey !== undefined &&
        lastSyncedKey === resolvedKey;
      const sendDoc = doc && !alreadySynced ? doc : undefined;
      if (sendDoc) {
        lastSyncedDoc = sendDoc;
        lastSyncedKey = resolvedKey ?? null;
      }
      const res = (await dispatch({
        type: "osnap_query",
        requestId,
        cursor,
        ...(sendDoc ? { doc: sendDoc } : {}),
        options,
        ...(resolvedKey ? { docKey: resolvedKey } : {}),
      })) as WorkerOsnapResult;
      return res.hit;
    },
    async pickBox(minX, minY, maxX, maxY, encloseOnly = false) {
      const requestId = nextReqId++;
      const res = (await dispatch({
        type: "pick_box",
        requestId,
        minX,
        minY,
        maxX,
        maxY,
        encloseOnly,
      })) as WorkerPickBoxResult;
      return res.entityIds;
    },
    terminate() {
      worker?.terminate();
      worker = null;
      lastSyncedDoc = null;
      lastSyncedKey = null;
      pending.clear();
    },
  };
}
