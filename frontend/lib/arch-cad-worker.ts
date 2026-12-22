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
  processWorkerRequest,
  type ArchCadWorkerRequest,
  type ArchCadWorkerResponse,
  type WorkerOsnapResult,
  type WorkerPickBoxResult,
  type WorkerTessellateResult,
} from "@/lib/arch-cad-worker-core";

export type {
  ArchCadWorkerRequest,
  ArchCadWorkerResponse,
  WorkerOsnapPayload,
  WorkerOsnapResult,
  WorkerPickBoxPayload,
  WorkerPickBoxResult,
  WorkerTessellatePayload,
  WorkerTessellateResult,
} from "@/lib/arch-cad-worker-core";

export interface ArchCadWorkerClient {
  readonly mode: "web-worker" | "inline-fallback";
  tessellateAndIndex: (doc: CadDocumentV1, maxSagittaM?: number) => Promise<{
    index: ArchSpatialIndex;
    tessellatedPoints: Float64Array;
    tessellatedRanges: Uint32Array;
    durationMs: number;
  }>;
  queryOsnap: (cursor: Point2D, doc: CadDocumentV1, options?: OsnapOptions) => Promise<OsnapHit | null>;
  pickBox: (minX: number, minY: number, maxX: number, maxY: number, encloseOnly?: boolean) => Promise<string[]>;
  terminate: () => void;
}

export function createArchCadWorkerClient(): ArchCadWorkerClient {
  let worker: Worker | null = null;
  let mode: "web-worker" | "inline-fallback" = "inline-fallback";
  let nextReqId = 1;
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
    async tessellateAndIndex(doc, maxSagittaM = 0.005) {
      const requestId = nextReqId++;
      const res = (await dispatch({
        type: "tessellate_and_index",
        requestId,
        doc,
        maxSagittaM,
      })) as WorkerTessellateResult;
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
    async queryOsnap(cursor, doc, options) {
      const requestId = nextReqId++;
      const res = (await dispatch({
        type: "osnap_query",
        requestId,
        cursor,
        doc,
        options,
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
      pending.clear();
    },
  };
}
