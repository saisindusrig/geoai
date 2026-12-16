import * as THREE from "three";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";
import {
  buildFilletedSteelShape,
  mergeWithCreaseNormals,
  transformPart,
} from "./cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const TRANSPORT_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function transportGeometrySignature(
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
      "transport_deck_span",
      "transport_pavement_segment",
      "transport_tunnel_ring",
      "transport_rail_segment",
      "transport_barrier",
      "transport_mast",
      "transport_cable_stay",
    ].includes(p)
  ) {
    return null;
  }
  return [
    `tr:${p}`,
    detail,
    cid,
    p,
    g.width_mm ?? 0,
    g.height_mm ?? 0,
    g.length_mm ?? 0,
    g.thickness_mm ?? 0,
    g.tunnel_outer_diameter_m ?? 0,
    g.lining_thickness_m ?? 0,
    g.track_gauge_m ?? 0,
    g.superelevation_pct ?? 0,
    (g.layer_thicknesses_m ?? []).join(","),
  ].join("|");
}

function buildTransportBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = (component.universal?.identity?.catalog_id ?? "").toLowerCase();
  const vid = component.universal?.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.25, (g.width_mm ?? 3600) / 1000);
  const hM = Math.max(0.25, (g.height_mm ?? 1400) / 1000);
  const lM = Math.max(0.5, (g.length_mm ?? 10000) / 1000);
  const tM = Math.max(0.08, (g.thickness_mm ?? 350) / 1000);

  if (p === "transport_rail_segment") {
    const gauge = Math.max(0.9, g.track_gauge_m ?? 1.435);
    const parts: THREE.BufferGeometry[] = [];
    // Sloped trapezoidal ballast / plinth
    const bShp = new THREE.Shape();
    bShp.moveTo(-wM * 0.5, -0.25);
    bShp.lineTo(wM * 0.5, -0.25);
    bShp.lineTo(wM * 0.5 - 0.35, 0.05);
    bShp.lineTo(-wM * 0.5 + 0.35, 0.05);
    bShp.closePath();
    parts.push(
      transformPart(new THREE.ExtrudeGeometry(bShp, { depth: lM, bevelEnabled: false }), 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0),
    );
    // Sleepers
    const nSlp = Math.max(3, Math.min(20, Math.floor(lM / 0.75)));
    for (let i = 0; i < nSlp; i++) {
      const x = -lM * 0.46 + (i / Math.max(1, nSlp - 1)) * lM * 0.92;
      parts.push(transformPart(new THREE.BoxGeometry(0.24, gauge + 0.9, 0.18), 0, 0, 0, x, 0, 0.05));
    }
    // EN 13674-1 60E1 Vignoles steel rails
    for (const sgn of [-0.5, 0.5]) {
      const rail = detailed
        ? buildFilletedSteelShape("RAIL60E1", { dM: 0.172, bfM: 0.15, lengthM: lM })
        : new THREE.BoxGeometry(0.15, 0.172, lM);
      transformPart(rail, 0, Math.PI * 0.5, 0, 0, sgn * gauge, 0.14);
      parts.push(rail);
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "transport_barrier") {
    const barrier = buildFilletedSteelShape("NJBARRIER", { dM: hM, bfM: wM, lengthM: lM });
    return transformPart(barrier, 0, Math.PI * 0.5, 0);
  }

  if (p === "transport_tunnel_ring") {
    const rOut = Math.max(1.0, (g.tunnel_outer_diameter_m ?? (g.outer_diameter_mm ?? 6400) / 1000) * 0.5);
    const lt = Math.max(0.15, g.lining_thickness_m ?? (g.wall_thickness_mm ?? 350) / 1000);
    const rIn = Math.max(0.5, rOut - lt);
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
    const bore = new THREE.Path();
    bore.absarc(0, 0, rIn, 0, Math.PI * 2, true);
    shp.holes.push(bore);
    const ring = new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false, curveSegments: detailed ? 28 : 14 });
    return transformPart(ring, 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0);
  }

  if (p === "transport_deck_span") {
    if (cid.includes("psc_i_girder") || cid.includes("girder") && !cid.includes("box")) {
      const deckSl = transformPart(new THREE.BoxGeometry(lM, wM, Math.min(0.32, hM * 0.25)), 0, 0, 0, 0, 0, hM * 0.38);
      const parts: THREE.BufferGeometry[] = [deckSl];
      const nG = Math.max(2, Math.min(6, Math.round(wM / 2.8)));
      const gH = hM * 0.72;
      for (let i = 0; i < nG; i++) {
        const y = -wM * 0.38 + (i / Math.max(1, nG - 1)) * wM * 0.76;
        const gir = buildFilletedSteelShape("I", { dM: gH, bfM: 0.65, twM: 0.2, tfM: 0.22, lengthM: lM });
        transformPart(gir, 0, Math.PI * 0.5, 0, 0, y, -hM * 0.12);
        parts.push(gir);
      }
      return mergeWithCreaseNormals(parts, 36);
    }
    const shp = new THREE.Shape();
    shp.moveTo(-wM * 0.5, hM * 0.5);
    shp.lineTo(wM * 0.5, hM * 0.5);
    shp.lineTo(wM * 0.5, hM * 0.34);
    shp.lineTo(wM * 0.34, hM * 0.28);
    shp.lineTo(wM * 0.26, -hM * 0.5);
    shp.lineTo(-wM * 0.26, -hM * 0.5);
    shp.lineTo(-wM * 0.34, hM * 0.28);
    shp.lineTo(-wM * 0.5, hM * 0.34);
    shp.closePath();
    const cell = new THREE.Path();
    cell.moveTo(-wM * 0.2, -hM * 0.34);
    cell.lineTo(wM * 0.2, -hM * 0.34);
    cell.lineTo(wM * 0.24, hM * 0.28);
    cell.lineTo(-wM * 0.24, hM * 0.28);
    cell.closePath();
    shp.holes.push(cell);
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false }), 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0);
  }

  if (p === "transport_pavement_segment") {
    const parts: THREE.BufferGeometry[] = [];
    const layers = g.layer_thicknesses_m?.length ? g.layer_thicknesses_m : [tM * 0.45, tM * 0.35, tM * 0.2];
    const totalT = layers.reduce((a, b) => a + b, 0);
    let zCur = -totalT * 0.5;
    layers.forEach((lt, idx) => {
      const box = transformPart(new THREE.BoxGeometry(lM, wM * (1.06 - idx * 0.03), Math.max(0.03, lt)), 0, 0, 0, 0, 0, zCur + lt * 0.5);
      parts.push(box);
      zCur += lt;
    });
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "transport_mast") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.CylinderGeometry(0.12, 0.16, hM, detailed ? 14 : 8), Math.PI * 0.5, 0, 0),
      transformPart(new THREE.BoxGeometry(wM, 0.16, 0.2), 0, 0, 0, wM * 0.45, 0, hM * 0.36),
      transformPart(new THREE.CylinderGeometry(0.035, 0.035, Math.hypot(wM * 0.7, hM * 0.28), 8), Math.PI * 0.5, 0.38, 0, wM * 0.35, 0, hM * 0.22),
    ];
    return mergeWithCreaseNormals(parts, 36);
  }

  // transport_cable_stay pylon + fanned stay harp
  const parts: THREE.BufferGeometry[] = [
    transformPart(new THREE.BoxGeometry(wM * 0.24, wM * 0.24, hM), 0, 0, 0, 0, -wM * 0.26, 0),
    transformPart(new THREE.BoxGeometry(wM * 0.24, wM * 0.24, hM), 0, 0, 0, 0, wM * 0.26, 0),
    transformPart(new THREE.BoxGeometry(wM * 0.22, wM * 0.54, hM * 0.07), 0, 0, 0, 0, 0, hM * 0.28),
  ];
  if (detailed) {
    for (let s = 1; s <= 4; s++) {
      for (const side of [-1, 1]) {
        const dx = side * s * (wM * 0.32);
        const dz = -hM * 0.38 - s * (hM * 0.06);
        const stay = new THREE.CylinderGeometry(0.035, 0.035, Math.hypot(dx, dz), 6);
        const v = new THREE.Vector3(dx, 0, dz).normalize();
        stay.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), v));
        stay.translate(dx * 0.5, 0, hM * 0.44 + dz * 0.5);
        parts.push(stay);
      }
    }
  }
  return mergeWithCreaseNormals(parts, 36);
}

export function getSharedTransportGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = transportGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = TRANSPORT_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildTransportBufferGeometry(component, detail));
  TRANSPORT_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearTransportGeometryCache(): void {
  for (const geom of TRANSPORT_GEOMETRY_CACHE.values()) geom.dispose();
  TRANSPORT_GEOMETRY_CACHE.clear();
}

export function getTransportGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return { cachedGeometries: TRANSPORT_GEOMETRY_CACHE.size, keys: Array.from(TRANSPORT_GEOMETRY_CACHE.keys()) };
}
