export interface SurveyBenchmarkPoint {
  id: string;
  lat: number;
  lng: number;
  elevationM: number | null;
}

/**
 * Parse a survey CSV file containing Point/ID, Latitude, Longitude, and optional Elevation (Z).
 */
export function parseSurveyCsv(text: string): SurveyBenchmarkPoint[] {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length === 0) return [];

  const firstCols = lines[0].split(/[,\t;]/).map((c) => c.trim().toLowerCase());
  const hasHeader = firstCols.some((c) => /^(id|name|point|pt|lat|latitude|lng|lon|longitude|z|elev|elevation)$/.test(c));

  let idIdx = 0;
  let latIdx = 1;
  let lngIdx = 2;
  let zIdx = 3;
  let startRow = 0;

  if (hasHeader) {
    startRow = 1;
    idIdx = firstCols.findIndex((c) => /^(id|name|point|pt)$/.test(c));
    latIdx = firstCols.findIndex((c) => /^(lat|latitude)$/.test(c));
    lngIdx = firstCols.findIndex((c) => /^(lng|lon|longitude)$/.test(c));
    zIdx = firstCols.findIndex((c) => /^(z|elev|elevation|rl)$/.test(c));
    if (latIdx < 0 || lngIdx < 0) return [];
  } else if (firstCols.length === 2 || firstCols.length === 3) {
    // Support headerless "lat,lng[,z]" as well as "id,lat,lng[,z]"
    const firstNum = Number(firstCols[0]);
    if (Number.isFinite(firstNum) && Math.abs(firstNum) <= 90) {
      idIdx = -1;
      latIdx = 0;
      lngIdx = 1;
      zIdx = firstCols.length >= 3 ? 2 : -1;
    }
  }

  const out: SurveyBenchmarkPoint[] = [];
  for (let i = startRow; i < lines.length; i++) {
    const cols = lines[i].split(/[,\t;]/).map((c) => c.trim());
    const lat = Number(cols[latIdx]);
    const lng = Number(cols[lngIdx]);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) continue;
    const rawZ = zIdx >= 0 && cols[zIdx] !== undefined && cols[zIdx] !== "" ? Number(cols[zIdx]) : Number.NaN;
    const id = idIdx >= 0 && cols[idIdx] ? cols[idIdx] : `BM-${out.length + 1}`;
    out.push({
      id,
      lat,
      lng,
      elevationM: Number.isFinite(rawZ) ? rawZ : null,
    });
  }
  return out;
}
