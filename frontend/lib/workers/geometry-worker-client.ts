import { readUserPreferences } from "@/lib/user-preferences";

export type GeometryWorkerAabbItem = {
  id: string;
  min: [number, number, number];
  max: [number, number, number];
  signature: string;
};

export type GeometryOverlapResult = {
  a: string;
  b: string;
  kind: "duplicate" | "envelope overlap";
};

type PendingJob = {
  resolve: (value: unknown) => void;
  reject: (err: Error) => void;
};

let geometryWorker: Worker | null = null;
let nextJobId = 0;
const pendingJobs = new Map<number, PendingJob>();

function getGeometryWorker(): Worker | null {
  if (typeof window === "undefined" || typeof Worker === "undefined") return null;
  if (!readUserPreferences().enableLocalWorkers) return null;
  if (geometryWorker) return geometryWorker;
  try {
    const worker = new Worker(new URL("./geometry-compute.worker.ts", import.meta.url), {
      type: "module",
    });
    worker.onmessage = (
      event: MessageEvent<
        | { id: number; ok: true; result: unknown }
        | { id: number; ok: false; error: string }
      >,
    ) => {
      const msg = event.data;
      const job = pendingJobs.get(msg.id);
      if (!job) return;
      pendingJobs.delete(msg.id);
      if (msg.ok) {
        job.resolve(msg.result);
      } else {
        job.reject(new Error(msg.error));
      }
    };
    worker.onerror = () => {
      for (const [, job] of pendingJobs) {
        job.reject(new Error("Geometry compute worker failed."));
      }
      pendingJobs.clear();
      worker.terminate();
      if (geometryWorker === worker) geometryWorker = null;
    };
    geometryWorker = worker;
    return worker;
  } catch {
    return null;
  }
}

export function runOverlapsInWorker(
  items: GeometryWorkerAabbItem[],
): Promise<GeometryOverlapResult[] | null> {
  const worker = getGeometryWorker();
  if (!worker) return Promise.resolve(null);
  const id = ++nextJobId;
  return new Promise<GeometryOverlapResult[]>((resolve, reject) => {
    pendingJobs.set(id, {
      resolve: (value) => resolve(value as GeometryOverlapResult[]),
      reject,
    });
    worker.postMessage({ id, kind: "overlaps", items });
  }).catch(() => null);
}

export function runBoundaryGridInWorker(
  ring: [number, number][],
  gridSize: number,
): Promise<{ points: [number, number][]; cellAreaM2: number } | null> {
  const worker = getGeometryWorker();
  if (!worker) return Promise.resolve(null);
  const id = ++nextJobId;
  return new Promise<{ points: [number, number][]; cellAreaM2: number }>((resolve, reject) => {
    pendingJobs.set(id, {
      resolve: (value) => resolve(value as { points: [number, number][]; cellAreaM2: number }),
      reject,
    });
    worker.postMessage({ id, kind: "boundaryGrid", ring, gridSize });
  }).catch(() => null);
}
