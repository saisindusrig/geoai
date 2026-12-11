import { runBoundaryGridInWorker } from "@/lib/workers/geometry-worker-client";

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

export interface LineStation {
  lng: number;
  lat: number;
  distanceM: number;
}

/**
 * Sample evenly spaced chainage stations along a [lng, lat] polyline.
 */
export function sampleLineStations(coords: [number, number][], count = 40): LineStation[] {
  if (coords.length === 0) return [];
  if (coords.length === 1) return [{ lng: coords[0][0], lat: coords[0][1], distanceM: 0 }];

  const cumDist: number[] = [0];
  for (let i = 1; i < coords.length; i++) {
    cumDist.push(cumDist[i - 1] + haversineDistanceM(coords[i - 1], coords[i]));
  }
  const totalDist = cumDist[cumDist.length - 1];
  if (totalDist <= 0) return [{ lng: coords[0][0], lat: coords[0][1], distanceM: 0 }];

  const safeCount = Math.max(2, count);
  const stations: LineStation[] = [];
  let seg = 0;
  for (let i = 0; i < safeCount; i++) {
    const target = (totalDist * i) / (safeCount - 1);
    while (seg < cumDist.length - 2 && cumDist[seg + 1] < target) seg++;
    const segLen = cumDist[seg + 1] - cumDist[seg];
    const t = segLen > 0 ? Math.min(1, Math.max(0, (target - cumDist[seg]) / segLen)) : 0;
    const lng = coords[seg][0] + (coords[seg + 1][0] - coords[seg][0]) * t;
    const lat = coords[seg][1] + (coords[seg + 1][1] - coords[seg][1]) * t;
    stations.push({ lng, lat, distanceM: target });
  }
  return stations;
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

/**
 * Generate a uniform grid of [lng, lat] sample points inside a polygon ring and estimate cell area (m²).
 */
export function generateBoundaryGrid(
  ring: [number, number][],
  gridSize = 10,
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

/**
 * Offloads dense boundary grid generation (>20x20) to the local geometry Web Worker
 * when available, falling back seamlessly to synchronous generation.
 */
export async function generateBoundaryGridAsync(
  ring: [number, number][],
  gridSize = 10,
): Promise<{ points: [number, number][]; cellAreaM2: number }> {
  if (gridSize <= 20) {
    return generateBoundaryGrid(ring, gridSize);
  }
  const workerResult = await runBoundaryGridInWorker(ring, gridSize);
  return workerResult ?? generateBoundaryGrid(ring, gridSize);
}

export interface CutFillSummary {
  cutM3: number;
  fillM3: number;
  netM3: number;
  minM: number;
  maxM: number;
  meanM: number;
  sampleCount: number;
}

/**
 * Compute cut, fill, and net earthwork volumes (m³) relative to a target pad elevation (m MSL).
 */
export function computeCutFill(
  elevationsM: number[],
  cellAreaM2: number,
  targetLevelM: number,
): CutFillSummary | null {
  const valid = elevationsM.filter((z) => Number.isFinite(z));
  if (valid.length === 0 || !Number.isFinite(cellAreaM2) || cellAreaM2 <= 0) return null;

  let cutM3 = 0;
  let fillM3 = 0;
  let minM = Infinity;
  let maxM = -Infinity;
  let sum = 0;
  for (const z of valid) {
    if (z < minM) minM = z;
    if (z > maxM) maxM = z;
    sum += z;
    const diff = z - targetLevelM;
    if (diff > 0) cutM3 += diff * cellAreaM2;
    else fillM3 += -diff * cellAreaM2;
  }
  return {
    cutM3,
    fillM3,
    netM3: cutM3 - fillM3,
    minM,
    maxM,
    meanM: sum / valid.length,
    sampleCount: valid.length,
  };
}
