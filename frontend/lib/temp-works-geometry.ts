import * as THREE from "three";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";
import { mergeWithCreaseNormals, transformPart } from "./cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const TEMP_WORKS_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function tempWorksGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  if (!["formwork_panel", "scaffolding_bay", "tower_crane", "trench_shoring", "batching_plant"].includes(p)) {
    return null;
  }
  return `tw:${detail}|${cid}|${vid}|${p}|${g.width_mm ?? 0}|${g.height_mm ?? 0}|${g.length_mm ?? 0}|${g.thickness_mm ?? 0}|${g.tower_height_m ?? 0}`;
}

function buildTempWorksBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const vidUp = vid.toUpperCase();
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.01, (g.width_mm ?? 1800) / 1000);
  const hM = Math.max(0.01, (g.height_mm ?? 2400) / 1000);
  const lM = Math.max(0.01, (g.length_mm ?? 2400) / 1000);
  const tM = Math.max(0.01, (g.thickness_mm ?? 65) / 1000);

  if (p === "formwork_panel") {
    if (vidUp.includes("CHAMFER")) {
      const tri = new THREE.Shape();
      tri.moveTo(-wM * 0.5, -tM * 0.5);
      tri.lineTo(wM * 0.5, -tM * 0.5);
      tri.lineTo(-wM * 0.5, tM * 0.5);
      tri.closePath();
      return transformPart(new THREE.ExtrudeGeometry(tri, { depth: hM, bevelEnabled: false }), 0, 0, 0, 0, 0, -hM * 0.5);
    }
    if (vidUp.includes("DRIP")) {
      const trap = new THREE.Shape();
      trap.moveTo(-wM * 0.5, -tM * 0.5);
      trap.lineTo(wM * 0.5, -tM * 0.5);
      trap.lineTo(wM * 0.32, tM * 0.5);
      trap.lineTo(-wM * 0.32, tM * 0.5);
      trap.closePath();
      return transformPart(new THREE.ExtrudeGeometry(trap, { depth: hM, bevelEnabled: false }), 0, 0, 0, 0, 0, -hM * 0.5);
    }
    if (vidUp.includes("LINER")) {
      const linerParts: THREE.BufferGeometry[] = [
        transformPart(new THREE.BoxGeometry(wM, 0.45 * tM, hM), 0, 0, 0, 0, -0.275 * tM, 0),
      ];
      for (let i = 0; i < 8; i += 1) {
        const rx = (-3.5 + i) * (wM / 9);
        linerParts.push(transformPart(new THREE.BoxGeometry(wM / 18, 0.55 * tM, hM), 0, 0, 0, rx, 0.225 * tM, 0));
      }
      return mergeWithCreaseNormals(linerParts, 36);
    }
    const fw = Math.min(0.04, 0.2 * Math.min(wM, hM));
    const shp = new THREE.Shape();
    shp.moveTo(-wM * 0.5, -hM * 0.5);
    shp.lineTo(wM * 0.5, -hM * 0.5);
    shp.lineTo(wM * 0.5, hM * 0.5);
    shp.lineTo(-wM * 0.5, hM * 0.5);
    shp.closePath();
    const hole = new THREE.Path();
    hole.moveTo(-wM * 0.5 + fw, -hM * 0.5 + fw);
    hole.lineTo(wM * 0.5 - fw, -hM * 0.5 + fw);
    hole.lineTo(wM * 0.5 - fw, hM * 0.5 - fw);
    hole.lineTo(-wM * 0.5 + fw, hM * 0.5 - fw);
    hole.closePath();
    shp.holes.push(hole);
    const frame = transformPart(new THREE.ExtrudeGeometry(shp, { depth: tM, bevelEnabled: false }), 0, 0, 0, 0, 0, -tM * 0.5);
    const sheet = transformPart(new THREE.BoxGeometry(wM * 0.96, hM * 0.96, 0.008), 0, 0, 0, 0, 0, tM * 0.45);
    return mergeWithCreaseNormals([frame, sheet], 36);
  }

  if (p === "scaffolding_bay") {
    const parts: THREE.BufferGeometry[] = [];
    for (const sx of [-0.46 * wM, 0.46 * wM]) {
      for (const sy of [-0.46 * lM, 0.46 * lM]) {
        parts.push(transformPart(new THREE.CylinderGeometry(0.024, 0.024, hM, detailed ? 10 : 6), Math.PI * 0.5, 0, 0, sx, sy, 0));
      }
    }
    for (const zf of [-0.35, 0.0, 0.35]) {
      for (const sy of [-0.46 * lM, 0.46 * lM]) {
        parts.push(transformPart(new THREE.CylinderGeometry(0.02, 0.02, wM * 0.92, 8), 0, 0, Math.PI * 0.5, 0, sy, zf * hM));
      }
      for (const sx of [-0.46 * wM, 0.46 * wM]) {
        parts.push(transformPart(new THREE.CylinderGeometry(0.02, 0.02, lM * 0.92, 8), Math.PI * 0, 0, 0, sx, 0, zf * hM));
      }
    }
    parts.push(transformPart(new THREE.BoxGeometry(wM * 0.9, lM * 0.9, 0.045), 0, 0, 0, 0, 0, hM * 0.36));
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "tower_crane") {
    const twrH = Math.max(8, g.tower_height_m ?? hM);
    const mastW = Math.max(1.2, Math.min(2.4, wM * 0.8));
    const parts: THREE.BufferGeometry[] = [];
    for (const sx of [-mastW * 0.5, mastW * 0.5]) {
      for (const sy of [-mastW * 0.5, mastW * 0.5]) {
        parts.push(transformPart(new THREE.BoxGeometry(0.14, 0.14, twrH), 0, 0, 0, sx, sy, 0));
      }
    }
    parts.push(
      transformPart(new THREE.BoxGeometry(lM, 1.1, 1.35), 0, 0, 0, lM * 0.2, 0, twrH * 0.5 + 0.7),
      transformPart(new THREE.BoxGeometry(lM * 0.28, 1.6, 1.7), 0, 0, 0, -lM * 0.38, 0, twrH * 0.5 + 0.85),
      transformPart(new THREE.ConeGeometry(mastW * 0.85, Math.max(2.5, twrH * 0.14), 4), Math.PI * 0.5, 0, Math.PI * 0.25, 0, 0, twrH * 0.5 + Math.max(2.5, twrH * 0.14) * 0.5 + 1.2),
    );
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "trench_shoring") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.BoxGeometry(lM, 0.1, hM), 0, 0, 0, 0, -wM * 0.45, 0),
      transformPart(new THREE.BoxGeometry(lM, 0.1, hM), 0, 0, 0, 0, wM * 0.45, 0),
    ];
    for (const sx of [-0.32 * lM, 0.32 * lM]) {
      for (const sz of [-0.25 * hM, 0.25 * hM]) {
        parts.push(transformPart(new THREE.CylinderGeometry(0.065, 0.065, wM * 0.9, 8), 0, 0, 0, sx, 0, sz));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  // batching_plant
  const parts: THREE.BufferGeometry[] = [
    transformPart(new THREE.BoxGeometry(wM * 0.75, lM * 0.55, hM * 0.35), 0, 0, 0, 0, 0, -hM * 0.25),
    transformPart(new THREE.CylinderGeometry(wM * 0.16, wM * 0.16, hM * 0.72, 14), Math.PI * 0.5, 0, 0, -wM * 0.28, 0, hM * 0.12),
    transformPart(new THREE.CylinderGeometry(wM * 0.16, wM * 0.16, hM * 0.72, 14), Math.PI * 0.5, 0, 0, wM * 0.28, 0, hM * 0.12),
  ];
  return mergeWithCreaseNormals(parts, 36);
}

export function getSharedTempWorksGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = tempWorksGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = TEMP_WORKS_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildTempWorksBufferGeometry(component, detail));
  TEMP_WORKS_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearTempWorksGeometryCache(): void {
  for (const geom of TEMP_WORKS_GEOMETRY_CACHE.values()) geom.dispose();
  TEMP_WORKS_GEOMETRY_CACHE.clear();
}

export function getTempWorksGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return { cachedGeometries: TEMP_WORKS_GEOMETRY_CACHE.size, keys: Array.from(TEMP_WORKS_GEOMETRY_CACHE.keys()) };
}
