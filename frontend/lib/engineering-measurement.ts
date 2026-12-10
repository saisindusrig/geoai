import { haversineM } from "./geo";
import { boundaryError } from "./boundary-validation";
import { verticesToPolygon } from "./map-draw";

export type MeasurementMode = "distance" | "area" | "height" | "slope" | "depth" | "clearance";
export type MeasurementPoint = {
  longitude: number; latitude: number; elevation: number | null;
  source: string; dataset: number | null; version: number | null;
  horizontalReference: string; verticalReference: string;
  status: string; classification: "VISUAL_REFERENCE" | "SURVEY_DERIVED" | "ENGINEERING_RESULT" | "UNKNOWN";
  modelPosition?: [number, number, number];
};

export type MeasurementReadout = {
  points: MeasurementPoint[];
  status: "collecting" | "sampling" | "complete" | "error";
  message?: string;
};

export function measurementValues(kind: MeasurementMode, points: MeasurementPoint[]) {
  const a = points[0], b = points[1];
  if (!a) return {};
  if (kind === "height") return { elevation_m: a.elevation, model_height_m: a.modelPosition?.[2] ?? null };
  if (kind === "area") {
    if (points.length < 3 || measurementAreaError(points)) return { area_m2: null };
    const radians = Math.PI / 180, radius = 6371008.8;
    const positions = points.every(point => point.modelPosition)
      ? points.map(point => point.modelPosition!.slice(0, 2))
      : points.map(point => [longitudeDelta(point.longitude, a.longitude) * radians * radius * Math.cos(a.latitude * radians), (point.latitude - a.latitude) * radians * radius]);
    const area = Math.abs(positions.reduce((sum,point,index) => { const next = positions[(index + 1) % positions.length]; return sum + point[0] * next[1] - next[0] * point[1]; },0)) / 2;
    return { area_m2: area };
  }
  if (!b) return {};
  const localA = a.modelPosition, localB = b.modelPosition;
  const horizontal = localA && localB
    ? Math.hypot(localB[0] - localA[0], localB[1] - localA[1])
    : haversineM([a.longitude,a.latitude],[b.longitude,b.latitude]);
  const vertical = localA && localB ? localB[2] - localA[2]
    : a.elevation === null || b.elevation === null || a.verticalReference === "UNKNOWN" || a.verticalReference !== b.verticalReference
      ? null : b.elevation - a.elevation;
  return { horizontal_m: horizontal, vertical_delta_m: vertical,
    distance_m: vertical === null ? null : Math.hypot(horizontal,vertical),
    grade_percent: vertical === null || horizontal === 0 ? null : vertical / horizontal * 100,
    angle_deg: vertical === null || horizontal === 0 ? null : Math.atan2(vertical,horizontal) * 180 / Math.PI,
    clearance_m: vertical === null ? null : Math.abs(vertical) };
}
const longitudeDelta = (longitude: number, origin: number) => (longitude - origin + 540) % 360 - 180;

export function measurementAreaError(points: MeasurementPoint[]) {
  if (!points.length) return null;
  const origin = points[0].longitude;
  return boundaryError(verticesToPolygon(points.map(point => [longitudeDelta(point.longitude, origin), point.latitude])));
}

export function measurementClassification(points: MeasurementPoint[], requiresElevation = true) {
  if (points.length && points.every(point => point.modelPosition)) return "MODEL_RELATIVE";
  if (!points.length || points.some(point => point.classification === "UNKNOWN" || requiresElevation && point.elevation === null)) return "UNKNOWN";
  if (points.some(point => point.classification === "VISUAL_REFERENCE")) return "VISUAL_REFERENCE";
  if (points.some(point => point.classification === "SURVEY_DERIVED")) return "SURVEY_DERIVED";
  return "ENGINEERING_RESULT";
}
