import * as THREE from "three";
import type { EditableModelComponent } from "@/lib/types";
import { resolveEffectiveProfile } from "@/lib/universal-math";
import {
  buildHelicalSweepGeometry,
  mergeWithCreaseNormals,
  transformPart,
} from "@/lib/cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const GEOTECH_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function geotechGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry || !u.geometry.profile) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const geoProfiles = new Set([
    "sloped_footing",
    "ring_foundation",
    "pile",
    "helical_pile",
    "micropile",
    "caisson",
    "sheet_pile_wall",
    "retaining_wall",
    "soil_stratum",
    "terrain_surface",
    "excavation_cut",
    "water_table",
    "borehole",
    "concrete_member",
  ]);
  if (!geoProfiles.has(prof)) return null;
  const gridSig = g.elevation_grid ? `${g.elevation_grid.length}x${g.elevation_grid[0]?.length ?? 0}` : "";
  return `geo:${detail}|${cid}|${prof}|${g.width_mm ?? ""}|${g.height_mm ?? ""}|${g.thickness_mm ?? ""}|${g.diameter_mm ?? ""}|${g.length_mm ?? ""}|${g.outer_diameter_mm ?? ""}|${g.inner_diameter_mm ?? ""}|${g.top_width_mm ?? ""}|${g.top_height_mm ?? ""}|${g.stem_thickness_mm ?? ""}|${gridSig}`;
}

function buildElevationGridGeometry(grid: number[][], widthM: number, heightM: number, baseThk: number): THREE.BufferGeometry {
  const rows = grid.length;
  const cols = grid[0].length;
  const positions: number[] = [];
  const p = (r: number, c: number): [number, number, number] => [
    ((c / Math.max(1, cols - 1)) - 0.5) * widthM,
    ((r / Math.max(1, rows - 1)) - 0.5) * heightM,
    grid[r][c],
  ];
  const pushTri = (a: [number, number, number], b: [number, number, number], c: [number, number, number]) => {
    positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
  };
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      const p00 = p(r, c);
      const p10 = p(r + 1, c);
      const p01 = p(r, c + 1);
      const p11 = p(r + 1, c + 1);
      pushTri(p00, p01, p11);
      pushTri(p00, p11, p10);
      const b00: [number, number, number] = [p00[0], p00[1], p00[2] - baseThk];
      const b10: [number, number, number] = [p10[0], p10[1], p10[2] - baseThk];
      const b01: [number, number, number] = [p01[0], p01[1], p01[2] - baseThk];
      const b11: [number, number, number] = [p11[0], p11[1], p11[2] - baseThk];
      pushTri(b00, b11, b01);
      pushTri(b00, b10, b11);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.computeVertexNormals();
  return g;
}

function buildGeotechBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.2, (g.width_mm ?? 2000) / 1000);
  const hM = Math.max(0.2, (g.height_mm ?? 2000) / 1000);
  const tM = Math.max(0.1, (g.thickness_mm ?? 500) / 1000);
  const dM = Math.max(0.08, (g.diameter_mm ?? 600) / 1000);
  const lM = Math.max(0.5, (g.length_mm ?? 12000) / 1000);
  const circ = detailed ? 24 : 10;

  if (["pile", "helical_pile", "micropile", "caisson", "borehole"].includes(prof)) {
    const rOuter = prof === "caisson" && g.outer_diameter_mm ? g.outer_diameter_mm / 2000 : dM * 0.5;
    if (prof === "caisson" && g.inner_diameter_mm && g.inner_diameter_mm > 50) {
      const shp = new THREE.Shape();
      shp.absarc(0, 0, rOuter, 0, Math.PI * 2, false);
      const hole = new THREE.Path();
      hole.absarc(0, 0, Math.min(rOuter * 0.88, g.inner_diameter_mm / 2000), 0, Math.PI * 2, true);
      shp.holes.push(hole);
      return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false, curveSegments: circ }), 0, 0, 0, 0, 0, -lM * 0.5);
    }
    const shaft = transformPart(new THREE.CylinderGeometry(rOuter, rOuter, lM, circ), Math.PI * 0.5, 0, 0);
    if (prof === "helical_pile") {
      const flightA = transformPart(buildHelicalSweepGeometry(rOuter * 0.95, rOuter * 2.4, 0.02, rOuter * 0.85, 1.05, detailed ? 22 : 10), 0, 0, 0, 0, 0, -lM * 0.42);
      const flightB = transformPart(buildHelicalSweepGeometry(rOuter * 0.95, rOuter * 2.0, 0.02, rOuter * 0.75, 1.05, detailed ? 20 : 10), 0, 0, 0, 0, 0, -lM * 0.25);
      return mergeWithCreaseNormals([shaft, flightA, flightB], 36);
    }
    if (detailed && prof === "pile") {
      const shoe = transformPart(new THREE.ConeGeometry(rOuter * 1.02, rOuter * 1.4, circ), -Math.PI * 0.5, 0, 0, 0, 0, -lM * 0.5 - rOuter * 0.7);
      return mergeWithCreaseNormals([shaft, shoe], 36);
    }
    return shaft;
  }

  if (prof === "ring_foundation") {
    const rOut = Math.max(0.5, (g.outer_diameter_mm ?? wM * 1000) / 2000);
    const rIn = Math.max(0.1, Math.min(rOut * 0.85, (g.inner_diameter_mm ?? rOut * 1100) / 2000));
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
    const hole = new THREE.Path();
    hole.absarc(0, 0, rIn, 0, Math.PI * 2, true);
    shp.holes.push(hole);
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: tM, bevelEnabled: detailed, bevelSize: 0.04, bevelThickness: 0.04, curveSegments: circ }), 0, 0, 0, 0, 0, -tM * 0.5);
  }

  if (prof === "sloped_footing") {
    const tw = (g.top_width_mm ?? wM * 420) / 1000;
    const th = (g.top_height_mm ?? hM * 420) / 1000;
    const padH = tM * 0.4;
    const slopeH = tM * 0.6;
    const base = transformPart(new THREE.BoxGeometry(wM, hM, padH), 0, 0, 0, 0, 0, -tM * 0.5 + padH * 0.5);
    const scaleX = tw / wM;
    const frustum = new THREE.CylinderGeometry(tw * 0.707, wM * 0.707, slopeH, 4, 1);
    frustum.rotateY(Math.PI * 0.25);
    frustum.scale(1, 1, (hM / wM + th / Math.max(0.1, tw)) * 0.5 || 1);
    transformPart(frustum, Math.PI * 0.5, 0, 0, 0, 0, -tM * 0.5 + padH + slopeH * 0.5);
    void scaleX;
    return mergeWithCreaseNormals([base, frustum], 35);
  }

  if (prof === "concrete_member") {
    const pad = transformPart(new THREE.BoxGeometry(wM, hM, tM * 0.65), 0, 0, 0, 0, 0, -tM * 0.175);
    const strap = transformPart(new THREE.BoxGeometry(wM * 0.78, hM * 0.28, tM * 0.4), 0, 0, 0, 0, 0, tM * 0.28);
    return mergeWithCreaseNormals([pad, strap], 35);
  }

  if (prof === "sheet_pile_wall") {
    const unitW = 0.6;
    const nCells = Math.max(1, Math.min(12, Math.round(wM / unitW)));
    const hd = Math.min(0.24, hM * 0.45);
    const wt = Math.max(0.012, (g.wall_thickness_mm ?? 13) / 1000);
    const shp = new THREE.Shape();
    const xStart = -0.5 * nCells * unitW;
    shp.moveTo(xStart, -hd);
    for (let i = 0; i < nCells; i++) {
      const cx = xStart + i * unitW;
      shp.lineTo(cx + 0.22 * unitW, -hd);
      shp.lineTo(cx + 0.42 * unitW, hd);
      shp.lineTo(cx + 0.84 * unitW, hd);
      shp.lineTo(cx + unitW, -hd);
    }
    for (let i = nCells - 1; i >= 0; i--) {
      const cx = xStart + i * unitW;
      shp.lineTo(cx + unitW, -hd - wt);
      shp.lineTo(cx + 0.84 * unitW, hd - wt);
      shp.lineTo(cx + 0.42 * unitW, hd - wt);
      shp.lineTo(cx + 0.22 * unitW, -hd - wt);
      shp.lineTo(cx, -hd - wt);
    }
    shp.closePath();
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false }), 0, 0, 0, 0, 0, -lM * 0.5);
  }

  if (prof === "retaining_wall") {
    const toe = wM * 0.26;
    const stem = Math.max(0.22, (g.stem_thickness_mm ?? 380) / 1000);
    const shp = new THREE.Shape();
    shp.moveTo(-wM * 0.5, -hM * 0.5);
    shp.lineTo(wM * 0.5, -hM * 0.5);
    shp.lineTo(wM * 0.5, -hM * 0.36);
    shp.lineTo(-wM * 0.5 + toe + stem, -hM * 0.36);
    shp.lineTo(-wM * 0.5 + toe + stem * 0.78, hM * 0.5);
    shp.lineTo(-wM * 0.5 + toe, hM * 0.5);
    shp.lineTo(-wM * 0.5 + toe, -hM * 0.36);
    shp.lineTo(-wM * 0.5, -hM * 0.36);
    shp.closePath();
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false }), 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0);
  }

  if (prof === "excavation_cut") {
    const fr = new THREE.CylinderGeometry(wM * 0.707, wM * 0.46, tM, 4);
    fr.rotateY(Math.PI * 0.25);
    fr.scale(1, 1, hM / wM);
    return transformPart(fr, Math.PI * 0.5, 0, 0);
  }

  if ((prof === "terrain_surface" || prof === "soil_stratum") && g.elevation_grid && g.elevation_grid.length >= 2 && g.elevation_grid[0].length >= 2) {
    return buildElevationGridGeometry(g.elevation_grid, wM, hM, tM);
  }

  if (prof === "terrain_surface" || prof === "soil_stratum") {
    const nx = detailed ? 10 : 4;
    const ny = detailed ? 10 : 4;
    const autoGrid: number[][] = [];
    for (let r = 0; r < ny; r++) {
      const row: number[] = [];
      for (let c = 0; c < nx; c++) {
        const u = c / Math.max(1, nx - 1) - 0.5;
        const v = r / Math.max(1, ny - 1) - 0.5;
        row.push(0.5 * tM + 0.14 * tM * Math.sin(u * Math.PI * 2) * Math.cos(v * Math.PI * 2));
      }
      autoGrid.push(row);
    }
    return buildElevationGridGeometry(autoGrid, wM, hM, tM);
  }

  return new THREE.BoxGeometry(wM, hM, tM);
}

export function getSharedGeotechGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = geotechGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = GEOTECH_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildGeotechBufferGeometry(component, detail));
  GEOTECH_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearGeotechGeometryCache(): void {
  for (const geom of GEOTECH_GEOMETRY_CACHE.values()) {
    geom.dispose();
  }
  GEOTECH_GEOMETRY_CACHE.clear();
}

export function getGeotechGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return {
    cachedGeometries: GEOTECH_GEOMETRY_CACHE.size,
    keys: Array.from(GEOTECH_GEOMETRY_CACHE.keys()),
  };
}
