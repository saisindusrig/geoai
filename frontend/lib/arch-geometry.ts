import * as THREE from "three";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";
import { mergeWithCreaseNormals, transformPart } from "./cad-math-utils";
import { buildShellGridGeometry, hashShellGrid } from "./structural-geometry";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const ARCH_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function archGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  if (
    ![
      "masonry_wall",
      "drywall_partition",
      "curtain_wall",
      "cladding_panel",
      "louver_screen",
      "door_assembly",
      "window_assembly",
      "roof_assembly",
      "floor_finish",
      "ceiling_grid",
      "ada_ramp",
      "railing_guard",
      "elevator_system",
      "escalator_system",
      "fitout_module",
      "bmu_maintenance",
    ].includes(p)
  ) {
    return null;
  }
  const opKey = (g.hosted_openings ?? [])
    .map((op) => `${op.offset_m ?? 0}:${op.sill_height_m ?? 0}:${op.width_m ?? 0}:${op.height_m ?? 0}`)
    .join(";");
  const gridSig = hashShellGrid(
    g.shell_grid,
    component.transform?.position ?? [0, 0, 0],
    g.thickness_mm ?? 120,
  );
  return [
    "arch",
    detail,
    cid,
    p,
    g.width_mm ?? 0,
    g.height_mm ?? 0,
    g.length_mm ?? 0,
    g.thickness_mm ?? 0,
    g.mullion_spacing_m ?? 0,
    g.transom_spacing_m ?? 0,
    g.roof_pitch_deg ?? 0,
    g.opening_width_m ?? 0,
    g.opening_height_m ?? 0,
    opKey,
    gridSig,
  ].join("|");
}

function buildArchBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.1, (g.width_mm ?? 1000) / 1000);
  const hM = Math.max(0.1, (g.height_mm ?? 3000) / 1000);
  const lM = Math.max(0.1, (g.length_mm ?? g.width_mm ?? 4000) / 1000);
  const tM = Math.max(0.015, (g.thickness_mm ?? 120) / 1000);

  if (
    (p === "curtain_wall" || p === "cladding_panel" || p === "roof_assembly") &&
    g.shell_grid &&
    g.shell_grid.length >= 2 &&
    g.shell_grid[0].length >= 2
  ) {
    return buildShellGridGeometry(g.shell_grid, component.transform?.position ?? [0, 0, 0], Math.max(0.02, tM));
  }

  if (p === "curtain_wall") {
    const span = Math.max(wM, lM);
    const frameW = 0.065;
    const parts: THREE.BufferGeometry[] = [new THREE.BoxGeometry(span, Math.max(0.02, tM * 0.22), hM)];
    if (detailed) {
      const mSp = Math.max(0.8, g.mullion_spacing_m ?? 1.5);
      const tSp = Math.max(0.8, g.transom_spacing_m ?? 1.5);
      const nM = Math.max(2, Math.min(14, Math.round(span / mSp) + 1));
      const nT = Math.max(2, Math.min(8, Math.round(hM / tSp) + 1));
      for (let i = 0; i < nM; i++) {
        const x = -span * 0.5 + (i / Math.max(1, nM - 1)) * span;
        parts.push(transformPart(new THREE.BoxGeometry(frameW, tM, hM), 0, 0, 0, x, 0, 0));
      }
      for (let j = 0; j < nT; j++) {
        const z = -hM * 0.5 + (j / Math.max(1, nT - 1)) * hM;
        parts.push(transformPart(new THREE.BoxGeometry(span, tM, frameW), 0, 0, 0, 0, 0, z));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "door_assembly" || p === "window_assembly") {
    const opW = g.opening_width_m ?? wM;
    const opH = g.opening_height_m ?? hM;
    const fw = 0.065;
    const shp = new THREE.Shape();
    shp.moveTo(-opW * 0.5, -opH * 0.5);
    shp.lineTo(opW * 0.5, -opH * 0.5);
    shp.lineTo(opW * 0.5, opH * 0.5);
    shp.lineTo(-opW * 0.5, opH * 0.5);
    shp.closePath();
    const hole = new THREE.Path();
    hole.moveTo(-opW * 0.5 + fw, -opH * 0.5 + fw);
    hole.lineTo(opW * 0.5 - fw, -opH * 0.5 + fw);
    hole.lineTo(opW * 0.5 - fw, opH * 0.5 - fw);
    hole.lineTo(-opW * 0.5 + fw, opH * 0.5 - fw);
    hole.closePath();
    shp.holes.push(hole);
    const frame = transformPart(new THREE.ExtrudeGeometry(shp, { depth: Math.max(0.08, tM), bevelEnabled: false }), Math.PI * 0.5, 0, 0, 0, tM * 0.5, 0);
    const parts: THREE.BufferGeometry[] = [
      frame,
      new THREE.BoxGeometry(Math.max(0.05, opW - 2 * fw), Math.max(0.025, tM * 0.3), Math.max(0.05, opH - 2 * fw)),
    ];
    if (detailed && p === "window_assembly") {
      parts.push(transformPart(new THREE.BoxGeometry(opW + 0.08, Math.max(0.14, tM * 1.4), 0.032), 0, 0, 0, 0, 0, -opH * 0.5 - 0.016));
      parts.push(new THREE.BoxGeometry(0.045, Math.max(0.06, tM * 0.8), opH - 2 * fw));
    } else if (detailed && p === "door_assembly") {
      parts.push(transformPart(new THREE.CylinderGeometry(0.012, 0.012, 0.14, 10), 0, 0, Math.PI * 0.5, opW * 0.36, -tM * 0.38, -opH * 0.04));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "masonry_wall" || p === "drywall_partition" || p === "cladding_panel" || p === "louver_screen") {
    const wallLen = g.length_mm ? lM : wM;
    const ops = g.hosted_openings ?? [];
    if (p === "louver_screen" && detailed) {
      const parts: THREE.BufferGeometry[] = [
        transformPart(new THREE.BoxGeometry(0.06, tM, hM), 0, 0, 0, -wallLen * 0.48, 0, 0),
        transformPart(new THREE.BoxGeometry(0.06, tM, hM), 0, 0, 0, wallLen * 0.48, 0, 0),
      ];
      const nB = Math.max(4, Math.min(18, Math.floor(hM / 0.16)));
      for (let i = 0; i < nB; i++) {
        const z = -hM * 0.45 + (i / Math.max(1, nB - 1)) * hM * 0.9;
        parts.push(transformPart(new THREE.BoxGeometry(wallLen - 0.08, tM * 0.85, 0.018), 0.48, 0, 0, 0, 0, z));
      }
      return mergeWithCreaseNormals(parts, 36);
    }
    if (ops.length > 0 && detailed) {
      const shp = new THREE.Shape();
      shp.moveTo(-wallLen * 0.5, -hM * 0.5);
      shp.lineTo(wallLen * 0.5, -hM * 0.5);
      shp.lineTo(wallLen * 0.5, hM * 0.5);
      shp.lineTo(-wallLen * 0.5, hM * 0.5);
      shp.closePath();
      for (const op of ops) {
        const ow = Math.max(0.2, Number(op.width_m ?? 1.0));
        const oh = Math.max(0.2, Number(op.height_m ?? 1.5));
        const ox = -wallLen * 0.5 + Number(op.offset_m ?? wallLen * 0.5);
        const oz = -hM * 0.5 + Number(op.sill_height_m ?? 0) + oh * 0.5;
        if (Math.abs(ox) + ow * 0.5 < wallLen * 0.49 && Math.abs(oz) + oh * 0.5 < hM * 0.49) {
          const hp = new THREE.Path();
          hp.moveTo(ox - ow * 0.5, oz - oh * 0.5);
          hp.lineTo(ox + ow * 0.5, oz - oh * 0.5);
          hp.lineTo(ox + ow * 0.5, oz + oh * 0.5);
          hp.lineTo(ox - ow * 0.5, oz + oh * 0.5);
          hp.closePath();
          shp.holes.push(hp);
        }
      }
      return transformPart(new THREE.ExtrudeGeometry(shp, { depth: tM, bevelEnabled: false }), Math.PI * 0.5, 0, 0, 0, tM * 0.5, 0);
    }
    return new THREE.BoxGeometry(wallLen, tM, hM);
  }

  if (p === "railing_guard" || p === "ada_ramp") {
    const span = Math.max(wM, lM);
    const parts: THREE.BufferGeometry[] = [];
    if (p === "ada_ramp") {
      const rampSlope = Math.min(0.15, hM / Math.max(1, span));
      parts.push(transformPart(new THREE.BoxGeometry(span, wM, tM), 0, -Math.atan(rampSlope), 0));
    }
    parts.push(
      transformPart(new THREE.CylinderGeometry(0.025, 0.025, span, detailed ? 10 : 6), 0, 0, Math.PI * 0.5, 0, 0, hM * 0.48),
      transformPart(new THREE.CylinderGeometry(0.016, 0.016, span, detailed ? 8 : 5), 0, 0, Math.PI * 0.5, 0, 0, hM * 0.05),
    );
    const nPosts = Math.max(2, Math.min(10, Math.floor(span / 1.2) + 1));
    for (let i = 0; i < nPosts; i++) {
      const x = -span * 0.5 + (i / Math.max(1, nPosts - 1)) * span;
      parts.push(transformPart(new THREE.BoxGeometry(0.04, 0.04, hM), 0, 0, 0, x, 0, 0));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "elevator_system" || p === "escalator_system") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.BoxGeometry(wM, 0.2, lM), 0, 0, 0, 0, -hM * 0.48, 0),
      transformPart(new THREE.BoxGeometry(wM, 0.2, lM), 0, 0, 0, 0, hM * 0.48, 0),
      transformPart(new THREE.BoxGeometry(0.2, hM, lM), 0, 0, 0, -wM * 0.48, 0, 0),
      transformPart(new THREE.BoxGeometry(0.2, hM, lM), 0, 0, 0, wM * 0.48, 0, 0),
    ];
    if (p === "elevator_system") {
      parts.push(new THREE.BoxGeometry(wM * 0.72, hM * 0.72, Math.min(2.4, lM * 0.25)));
    } else if (detailed) {
      const nSteps = Math.max(5, Math.min(16, Math.floor(lM / 0.4)));
      for (let i = 0; i < nSteps; i++) {
        const f = i / Math.max(1, nSteps - 1) - 0.5;
        parts.push(transformPart(new THREE.BoxGeometry(wM * 0.72, 0.32, 0.22), 0, 0, 0, 0, f * hM * 0.5, f * lM * 0.8));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "roof_assembly" || p === "floor_finish" || p === "ceiling_grid") {
    const parts: THREE.BufferGeometry[] = [new THREE.BoxGeometry(wM, lM, tM)];
    if (detailed && (p === "roof_assembly" || p === "ceiling_grid")) {
      const pitch = p === "ceiling_grid" ? 0.6 : 0.3;
      const nRib = Math.max(3, Math.min(12, Math.floor(wM / pitch)));
      for (let i = 0; i < nRib; i++) {
        const x = -wM * 0.45 + (i / Math.max(1, nRib - 1)) * wM * 0.9;
        parts.push(transformPart(new THREE.BoxGeometry(0.024, lM, tM * 0.45), 0, 0, 0, x, 0, tM * 0.55));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  return new THREE.BoxGeometry(wM, lM, Math.max(tM, hM * 0.25));
}

export function getSharedArchGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = archGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = ARCH_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildArchBufferGeometry(component, detail));
  ARCH_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearArchGeometryCache(): void {
  for (const geom of ARCH_GEOMETRY_CACHE.values()) geom.dispose();
  ARCH_GEOMETRY_CACHE.clear();
}

export function getArchGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return { cachedGeometries: ARCH_GEOMETRY_CACHE.size, keys: Array.from(ARCH_GEOMETRY_CACHE.keys()) };
}
