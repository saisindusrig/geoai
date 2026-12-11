import * as THREE from "three";
import { apiUrl, getAuthToken } from "@/lib/api";
import { putLocalCacheEntry } from "@/lib/local-cache";
import { detectLocalHardwareSync } from "@/lib/local-hardware";
import { readUserPreferences } from "@/lib/user-preferences";
import type { EditableGeometry, EditableModelDocument } from "@/lib/types";

type CadGeometry = Extract<EditableGeometry, { kind: "cad_mesh" }>;
type RawMesh = { positions: number[][]; triangles: number[][]; units: string };
type CompactCadMesh = {
  positions: Float32Array;
  indices: Uint32Array;
  byteLength: number;
};

const MAX_CACHED_MESH_COUNT = 500;
const meshes = new Map<string, CompactCadMesh>();
let cachedBytesTotal = 0;

const key = (geometry: CadGeometry) => `${geometry.catalog_id}:${geometry.mesh_hash}`;

export function validateCadMesh(value: unknown): RawMesh {
  const mesh = value as RawMesh;
  if (
    !mesh ||
    mesh.units !== "m" ||
    !Array.isArray(mesh.positions) ||
    !Array.isArray(mesh.triangles) ||
    mesh.positions.length > 250000 ||
    mesh.positions.length < 3 ||
    mesh.triangles.length > 500000 ||
    !mesh.triangles.length ||
    mesh.positions.some((p) => !Array.isArray(p) || p.length !== 3 || p.some((v) => typeof v !== "number" || !Number.isFinite(v))) ||
    mesh.triangles.some((t) => !Array.isArray(t) || t.length !== 3 || t.some((v) => !Number.isInteger(v) || v < 0 || v >= mesh.positions.length))
  ) {
    throw new Error("CAD mesh is invalid. Reload verified artifacts; mesh editing is unsupported.");
  }
  return mesh;
}

function packRawMesh(mesh: RawMesh, bounds: CadGeometry["bounds_m"]): CompactCadMesh {
  const cx = (bounds[0] + bounds[3]) / 2;
  const cy = (bounds[1] + bounds[4]) / 2;
  const cz = (bounds[2] + bounds[5]) / 2;
  const positions = new Float32Array(mesh.positions.length * 3);
  for (let i = 0; i < mesh.positions.length; i++) {
    const p = mesh.positions[i];
    const base = i * 3;
    positions[base] = p[0] - cx;
    positions[base + 1] = p[1] - cy;
    positions[base + 2] = p[2] - cz;
  }
  const indices = new Uint32Array(mesh.triangles.length * 3);
  for (let i = 0; i < mesh.triangles.length; i++) {
    const t = mesh.triangles[i];
    const base = i * 3;
    indices[base] = t[0];
    indices[base + 1] = t[1];
    indices[base + 2] = t[2];
  }
  return {
    positions,
    indices,
    byteLength: positions.byteLength + indices.byteLength,
  };
}

function storeCompactMesh(cacheKey: string, compact: CompactCadMesh, budgetBytes?: number): void {
  const existing = meshes.get(cacheKey);
  if (existing) {
    cachedBytesTotal = Math.max(0, cachedBytesTotal - existing.byteLength);
    meshes.delete(cacheKey);
  }
  meshes.set(cacheKey, compact);
  cachedBytesTotal += compact.byteLength;

  const limitBytes = budgetBytes ?? detectLocalHardwareSync().meshCacheBudgetBytes;
  while (meshes.size > MAX_CACHED_MESH_COUNT || (cachedBytesTotal > limitBytes && meshes.size > 1)) {
    const oldestKey = meshes.keys().next().value;
    if (!oldestKey) break;
    const evicted = meshes.get(oldestKey);
    meshes.delete(oldestKey);
    if (evicted) cachedBytesTotal = Math.max(0, cachedBytesTotal - evicted.byteLength);
  }
}

let meshWorker: Worker | null = null;
let meshWorkerId = 0;
const pendingWorkerJobs = new Map<
  number,
  { resolve: (value: CompactCadMesh) => void; reject: (err: Error) => void }
>();

function getMeshWorker(): Worker | null {
  if (typeof window === "undefined" || typeof Worker === "undefined") return null;
  if (!readUserPreferences().enableLocalWorkers) return null;
  if (meshWorker) return meshWorker;
  try {
    const worker = new Worker(new URL("./workers/cad-mesh.worker.ts", import.meta.url), {
      type: "module",
    });
    worker.onmessage = (
      event: MessageEvent<
        | { id: number; ok: true; positions: Float32Array; indices: Uint32Array }
        | { id: number; ok: false; error: string }
      >,
    ) => {
      const msg = event.data;
      const job = pendingWorkerJobs.get(msg.id);
      if (!job) return;
      pendingWorkerJobs.delete(msg.id);
      if (msg.ok) {
        job.resolve({
          positions: msg.positions,
          indices: msg.indices,
          byteLength: msg.positions.byteLength + msg.indices.byteLength,
        });
      } else {
        job.reject(new Error(msg.error));
      }
    };
    worker.onerror = () => {
      for (const [, job] of pendingWorkerJobs) {
        job.reject(new Error("CAD mesh worker encountered an error."));
      }
      pendingWorkerJobs.clear();
      worker.terminate();
      if (meshWorker === worker) meshWorker = null;
    };
    meshWorker = worker;
    return worker;
  } catch {
    return null;
  }
}

async function decodeAndVerifyMesh(
  bytes: ArrayBuffer,
  geometry: CadGeometry,
): Promise<CompactCadMesh> {
  const worker = getMeshWorker();
  if (worker) {
    const id = ++meshWorkerId;
    return new Promise<CompactCadMesh>((resolve, reject) => {
      pendingWorkerJobs.set(id, { resolve, reject });
      worker.postMessage(
        { id, bytes, expectedHash: geometry.mesh_hash, bounds: geometry.bounds_m },
        [bytes],
      );
    });
  }

  if (bytes.byteLength > 32000000) throw new Error("CAD mesh exceeds its limit.");
  const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))]
    .map((v) => v.toString(16).padStart(2, "0"))
    .join("");
  if (hash !== geometry.mesh_hash) throw new Error("CAD mesh content hash mismatch.");
  const validated = validateCadMesh(JSON.parse(new TextDecoder().decode(bytes)));
  return packRawMesh(validated, geometry.bounds_m);
}

export async function loadCadMeshes(document: EditableModelDocument) {
  const refs = document.components
    .filter((c) => c.geometry.kind === "cad_mesh")
    .map((c) => c.geometry as CadGeometry);
  const unique = [...new Map(refs.map((g) => [key(g), g])).values()];
  const persistToIdb = readUserPreferences().enableLocalAssetCache;

  await Promise.all(
    unique.map(async (geometry) => {
      if (
        !/^[a-f0-9]{64}$/.test(geometry.mesh_hash) ||
        !Number.isSafeInteger(geometry.catalog_id) ||
        geometry.catalog_id <= 0
      ) {
        throw new Error("Invalid CAD reference.");
      }
      // Reauthorize even when bytes are cached; no anonymous/public artifact URL.
      const token = getAuthToken();
      const response = await fetch(
        apiUrl(
          `/api/projects/${document.project_id}/experimental-cad/catalogs/${geometry.catalog_id}/meshes/${geometry.mesh_hash}`,
        ),
        {
          credentials: "include",
          cache: "no-store",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        },
      );
      if (!response.ok) {
        throw new Error(`CAD mesh unavailable or unauthorized (${response.status}).`);
      }
      const bytes = await response.arrayBuffer();
      if (bytes.byteLength > 32000000) throw new Error("CAD mesh exceeds its limit.");
      const compact = await decodeAndVerifyMesh(bytes, geometry);
      const cacheKey = key(geometry);
      storeCompactMesh(cacheKey, compact);
      if (persistToIdb) {
        void putLocalCacheEntry(
          `cad:${document.project_id}:${cacheKey}`,
          { positions: compact.positions, indices: compact.indices },
          compact.byteLength,
        );
      }
    }),
  );
}

export function cadBufferGeometry(geometry: CadGeometry) {
  const mesh = meshes.get(key(geometry));
  if (!mesh) throw new Error("Verified CAD mesh has not loaded.");
  const buffer = new THREE.BufferGeometry();
  // Native artifacts retain project-local coordinates. The editable node uses
  // a component-local pivot at its bounds center, without altering those bytes.
  buffer.setAttribute("position", new THREE.BufferAttribute(mesh.positions, 3));
  buffer.setIndex(new THREE.BufferAttribute(mesh.indices, 1));
  buffer.computeVertexNormals();
  return buffer;
}

export function getCadMeshCacheStats(): { count: number; bytes: number } {
  return { count: meshes.size, bytes: cachedBytesTotal };
}

export function clearCadMeshMemoryCache(): void {
  meshes.clear();
  cachedBytesTotal = 0;
}
