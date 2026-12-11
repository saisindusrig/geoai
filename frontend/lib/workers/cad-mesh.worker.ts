/// <reference lib="webworker" />

type CadMeshWorkerRequest = {
  id: number;
  bytes: ArrayBuffer;
  expectedHash: string;
  bounds: [number, number, number, number, number, number];
};

type CadMeshWorkerResponse =
  | { id: number; ok: true; positions: Float32Array; indices: Uint32Array }
  | { id: number; ok: false; error: string };

type RawMesh = {
  positions: number[][];
  triangles: number[][];
  units: string;
};

function validateAndPackMesh(
  raw: unknown,
  bounds: [number, number, number, number, number, number],
): { positions: Float32Array; indices: Uint32Array } {
  const mesh = raw as RawMesh;
  if (
    !mesh ||
    mesh.units !== "m" ||
    !Array.isArray(mesh.positions) ||
    !Array.isArray(mesh.triangles) ||
    mesh.positions.length > 250000 ||
    mesh.positions.length < 3 ||
    mesh.triangles.length > 500000 ||
    !mesh.triangles.length
  ) {
    throw new Error("CAD mesh is invalid. Reload verified artifacts; mesh editing is unsupported.");
  }

  const cx = (bounds[0] + bounds[3]) / 2;
  const cy = (bounds[1] + bounds[4]) / 2;
  const cz = (bounds[2] + bounds[5]) / 2;

  const posCount = mesh.positions.length;
  const positions = new Float32Array(posCount * 3);
  for (let i = 0; i < posCount; i++) {
    const p = mesh.positions[i];
    if (
      !Array.isArray(p) ||
      p.length !== 3 ||
      typeof p[0] !== "number" ||
      typeof p[1] !== "number" ||
      typeof p[2] !== "number" ||
      !Number.isFinite(p[0]) ||
      !Number.isFinite(p[1]) ||
      !Number.isFinite(p[2])
    ) {
      throw new Error("CAD mesh is invalid. Reload verified artifacts; mesh editing is unsupported.");
    }
    const base = i * 3;
    positions[base] = p[0] - cx;
    positions[base + 1] = p[1] - cy;
    positions[base + 2] = p[2] - cz;
  }

  const triCount = mesh.triangles.length;
  const indices = new Uint32Array(triCount * 3);
  for (let i = 0; i < triCount; i++) {
    const t = mesh.triangles[i];
    if (
      !Array.isArray(t) ||
      t.length !== 3 ||
      !Number.isInteger(t[0]) ||
      !Number.isInteger(t[1]) ||
      !Number.isInteger(t[2]) ||
      t[0] < 0 ||
      t[0] >= posCount ||
      t[1] < 0 ||
      t[1] >= posCount ||
      t[2] < 0 ||
      t[2] >= posCount
    ) {
      throw new Error("CAD mesh is invalid. Reload verified artifacts; mesh editing is unsupported.");
    }
    const base = i * 3;
    indices[base] = t[0];
    indices[base + 1] = t[1];
    indices[base + 2] = t[2];
  }

  return { positions, indices };
}

self.onmessage = async (event: MessageEvent<CadMeshWorkerRequest>) => {
  const { id, bytes, expectedHash, bounds } = event.data;
  try {
    if (bytes.byteLength > 32000000) {
      throw new Error("CAD mesh exceeds its limit.");
    }
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    const hash = [...new Uint8Array(digest)].map((v) => v.toString(16).padStart(2, "0")).join("");
    if (hash !== expectedHash) {
      throw new Error("CAD mesh content hash mismatch.");
    }
    const decoded = JSON.parse(new TextDecoder().decode(bytes)) as unknown;
    const { positions, indices } = validateAndPackMesh(decoded, bounds);
    const response: CadMeshWorkerResponse = { id, ok: true, positions, indices };
    self.postMessage(response, [positions.buffer, indices.buffer]);
  } catch (err) {
    const response: CadMeshWorkerResponse = {
      id,
      ok: false,
      error: err instanceof Error ? err.message : "CAD mesh worker failed.",
    };
    self.postMessage(response);
  }
};
