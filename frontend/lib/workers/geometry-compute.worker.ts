/// <reference lib="webworker" />

type AabbItem = {
  id: string;
  min: [number, number, number];
  max: [number, number, number];
  signature: string;
};

type OverlapResult = {
  a: string;
  b: string;
  kind: "duplicate" | "envelope overlap";
};

type GeometryWorkerRequest =
  | { id: number; kind: "overlaps"; items: AabbItem[] }
  | { id: number; kind: "boundaryGrid"; ring: [number, number][]; gridSize: number };

type GeometryWorkerResponse =
  | { id: number; ok: true; kind: "overlaps"; result: OverlapResult[] }
  | { id: number; ok: true; kind: "boundaryGrid"; result: { points: [number, number][]; cellAreaM2: number } }
  | { id: number; ok: false; error: string };

const EARTH_RADIUS_M = 6_378_137;

function haversineDistanceM(a: [number, number], b: [number, number]): number {
  const lat1 = (a[1] * Math.PI) / 180;
  const lat2 = (b[1] * Math.PI) / 180;
  const dLat = lat2 - lat1;
  const dLng = ((b[0] - a[0]) * Math.PI) / 180;
  const sinDLat = Math.sin(dLat / 2);
  const sinDLng = Math.sin(dLng / 2);
  const h = sinDLat * sinDLat + Math.cos(lat1) * Math.cos(lat2) * sinDLng * sinDLng;
  return 2 * EARTH_RADIUS_M * Math.atan2(Math.sqrt(h), Math.sqrt(Math.max(0, 1 - h)));
}

function pointInRing(lng: number, lat: number, ring: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0], yi = ring[i][1];
    const xj = ring[j][0], yj = ring[j][1];
    const intersect = (yi > lat) !== (yj > lat) && lng < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-15) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function computeOverlaps(items: AabbItem[]): OverlapResult[] {
  const result: OverlapResult[] = [];
  if (items.length < 2) return result;

  // Sweep-and-prune along X axis to avoid full O(n^2) intersection tests.
  const sorted = items.map((item, idx) => ({ item, idx })).sort((a, b) => a.item.min[0] - b.item.min[0]);
  for (let i = 0; i < sorted.length; i++) {
    const a = sorted[i].item;
    for (let j = i + 1; j < sorted.length; j++) {
      const b = sorted[j].item;
      if (b.min[0] > a.max[0]) break;
      const ox = Math.min(a.max[0], b.max[0]) - Math.max(a.min[0], b.min[0]);
      if (ox < 1e-6) continue;
      const oy = Math.min(a.max[1], b.max[1]) - Math.max(a.min[1], b.min[1]);
      if (oy < 1e-6) continue;
      const oz = Math.min(a.max[2], b.max[2]) - Math.max(a.min[2], b.min[2]);
      if (oz < 1e-6) continue;
      const [first, second] = sorted[i].idx < sorted[j].idx ? [a, b] : [b, a];
      result.push({
        a: first.id,
        b: second.id,
        kind: first.signature === second.signature ? "duplicate" : "envelope overlap",
      });
    }
  }
  return result;
}

function computeBoundaryGrid(
  ring: [number, number][],
  gridSize: number,
): { points: [number, number][]; cellAreaM2: number } {
  if (ring.length < 3) return { points: [], cellAreaM2: 0 };
  let minLng = Infinity, maxLng = -Infinity, minLat = Infinity, maxLat = -Infinity;
  for (const [lng, lat] of ring) {
    if (lng < minLng) minLng = lng;
    if (lng > maxLng) maxLng = lng;
    if (lat < minLat) minLat = lat;
    if (lat > maxLat) maxLat = lat;
  }
  const n = Math.max(2, gridSize);
  const midLat = (minLat + maxLat) / 2;
  const widthM = haversineDistanceM([minLng, midLat], [maxLng, midLat]);
  const heightM = haversineDistanceM([(minLng + maxLng) / 2, minLat], [(minLng + maxLng) / 2, maxLat]);
  const cellAreaM2 = (widthM / n) * (heightM / n);
  const points: [number, number][] = [];
  for (let r = 0; r < n; r++) {
    const lat = minLat + ((r + 0.5) / n) * (maxLat - minLat);
    for (let c = 0; c < n; c++) {
      const lng = minLng + ((c + 0.5) / n) * (maxLng - minLng);
      if (pointInRing(lng, lat, ring)) points.push([lng, lat]);
    }
  }
  return { points, cellAreaM2 };
}

self.onmessage = (event: MessageEvent<GeometryWorkerRequest>) => {
  const msg = event.data;
  try {
    if (msg.kind === "overlaps") {
      const response: GeometryWorkerResponse = {
        id: msg.id,
        ok: true,
        kind: "overlaps",
        result: computeOverlaps(msg.items),
      };
      self.postMessage(response);
      return;
    }
    const response: GeometryWorkerResponse = {
      id: msg.id,
      ok: true,
      kind: "boundaryGrid",
      result: computeBoundaryGrid(msg.ring, msg.gridSize),
    };
    self.postMessage(response);
  } catch (err) {
    const response: GeometryWorkerResponse = {
      id: msg.id,
      ok: false,
      error: err instanceof Error ? err.message : "Geometry worker failed.",
    };
    self.postMessage(response);
  }
};
