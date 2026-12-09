export interface UtmCoordinate {
  zone: number;
  hemisphere: "N" | "S";
  eastingM: number;
  northingM: number;
}

const WGS84_A = 6_378_137.0;
const WGS84_E2 = 0.006_694_379_990_14;
const UTM_K0 = 0.9996;

/**
 * Convert WGS84 latitude/longitude (degrees) to UTM Zone, Easting (m), and Northing (m).
 */
export function toUtm(latDeg: number, lngDeg: number): UtmCoordinate {
  const clampedLat = Math.max(-80, Math.min(84, latDeg));
  const normLng = ((((lngDeg + 180) % 360) + 360) % 360) - 180;
  const zone = Math.min(60, Math.max(1, Math.floor((normLng + 180) / 6) + 1));
  const hemisphere: "N" | "S" = clampedLat >= 0 ? "N" : "S";

  const lat = (clampedLat * Math.PI) / 180;
  const lng = (normLng * Math.PI) / 180;
  const lng0 = (((zone - 1) * 6 - 180 + 3) * Math.PI) / 180;

  const ep2 = WGS84_E2 / (1 - WGS84_E2);
  const sinLat = Math.sin(lat);
  const cosLat = Math.cos(lat);
  const tanLat = Math.tan(lat);

  const N = WGS84_A / Math.sqrt(1 - WGS84_E2 * sinLat * sinLat);
  const T = tanLat * tanLat;
  const C = ep2 * cosLat * cosLat;
  const A = cosLat * (lng - lng0);

  const e4 = WGS84_E2 * WGS84_E2;
  const e6 = e4 * WGS84_E2;
  const M =
    WGS84_A *
    ((1 - WGS84_E2 / 4 - (3 * e4) / 64 - (5 * e6) / 256) * lat -
      ((3 * WGS84_E2) / 8 + (3 * e4) / 32 + (45 * e6) / 1024) * Math.sin(2 * lat) +
      ((15 * e4) / 256 + (45 * e6) / 1024) * Math.sin(4 * lat) -
      ((35 * e6) / 3072) * Math.sin(6 * lat));

  const eastingM =
    UTM_K0 *
      N *
      (A +
        ((1 - T + C) * A * A * A) / 6 +
        ((5 - 18 * T + T * T + 72 * C - 58 * ep2) * Math.pow(A, 5)) / 120) +
    500_000;

  let northingM =
    UTM_K0 *
    (M +
      N *
        tanLat *
        ((A * A) / 2 +
          ((5 - T + 9 * C + 4 * C * C) * Math.pow(A, 4)) / 24 +
          ((61 - 58 * T + T * T + 600 * C - 330 * ep2) * Math.pow(A, 6)) / 720));

  if (clampedLat < 0) {
    northingM += 10_000_000;
  }

  return { zone, hemisphere, eastingM, northingM };
}

const NICE_SCALE_STEPS_M = [
  1, 2, 5, 10, 20, 50, 100, 200, 500,
  1_000, 2_000, 5_000, 10_000, 20_000, 50_000,
  100_000, 200_000, 500_000, 1_000_000, 2_000_000,
];

/**
 * Compute a round engineering scale bar length and pixel width for a given ground resolution.
 */
export function computeScaleBar(metersPerPixel: number, targetPx = 88): {
  meters: number;
  widthPx: number;
  label: string;
} | null {
  if (!Number.isFinite(metersPerPixel) || metersPerPixel <= 0) return null;
  const rawMeters = metersPerPixel * targetPx;
  let best = NICE_SCALE_STEPS_M[0];
  for (const step of NICE_SCALE_STEPS_M) {
    if (step <= rawMeters * 1.25) best = step;
  }
  const widthPx = Math.max(28, Math.min(140, Math.round(best / metersPerPixel)));
  const label = best >= 1_000 ? `${best / 1_000} km` : `${best} m`;
  return { meters: best, widthPx, label };
}
