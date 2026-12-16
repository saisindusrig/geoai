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
      "bridge_pot_bearing",
      "bridge_finger_joint",
      "bridge_light_mast",
      "rail_turnout_frog",
      "tunnel_jet_fan",
      "aviation_aerobridge",
    ].includes(p)
  ) {
    return null;
  }
  return [
    `tr:${p}`,
    detail,
    cid,
    vid,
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

  if (p === "bridge_pot_bearing") {
    const radP = Math.max(0.035, Math.min(lM, wM) * 0.40);
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.BoxGeometry(lM, wM, Math.max(0.012, hM * 0.22)), 0, 0, 0, 0, 0, -0.39 * hM),
      transformPart(new THREE.CylinderGeometry(radP, radP, Math.max(0.016, hM * 0.44), detailed ? 20 : 12), Math.PI * 0.5, 0, 0),
      transformPart(new THREE.BoxGeometry(lM, wM, Math.max(0.012, hM * 0.22)), 0, 0, 0, 0, 0, 0.39 * hM),
    ];
    if (detailed) {
      const studR = Math.max(0.006, Math.min(lM, wM) * 0.038);
      for (const sx of [-1, 1]) {
        for (const sy of [-1, 1]) {
          parts.push(transformPart(new THREE.CylinderGeometry(studR, studR, Math.max(0.01, hM * 0.14), 8), Math.PI * 0.5, 0, 0, sx * 0.36 * lM, sy * 0.36 * wM, -0.57 * hM));
        }
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "bridge_finger_joint") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.BoxGeometry(Math.max(0.03, lM * 0.26), wM, hM), 0, 0, 0, -0.37 * lM, 0, 0),
      transformPart(new THREE.BoxGeometry(Math.max(0.03, lM * 0.26), wM, hM), 0, 0, 0, 0.37 * lM, 0, 0),
    ];
    const nF = detailed ? 8 : 4;
    const pitchY = wM / (nF + 1);
    for (let i = 0; i < nF; i++) {
      const fy = -0.5 * wM + (i + 1) * pitchY;
      const side = i % 2 === 0 ? -1 : 1;
      parts.push(transformPart(new THREE.BoxGeometry(Math.max(0.024, lM * 0.34), Math.max(0.016, pitchY * 0.44), Math.max(0.012, hM * 0.32)), 0, 0, 0, side * 0.06 * lM, fy, 0.32 * hM));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "bridge_light_mast") {
    const poleR = Math.max(0.045, Math.min(tM, 0.42) * 0.5);
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.CylinderGeometry(poleR * 0.56, poleR, Math.max(0.5, hM - 0.04), 8), Math.PI * 0.5, 0, 0, 0, 0, 0.02),
      transformPart(new THREE.BoxGeometry(Math.max(0.28, poleR * 3.2), Math.max(0.28, poleR * 3.2), 0.04), 0, 0, 0, 0, 0, -0.5 * hM + 0.02),
    ];
    const arms = vid.toUpperCase().includes("TWIN") ? [-1, 1] : [1];
    const armLen = Math.max(0.6, wM * 0.45);
    for (const sgn of arms) {
      parts.push(transformPart(new THREE.BoxGeometry(armLen, Math.max(0.05, poleR * 0.45), Math.max(0.06, poleR * 0.5)), 0, 0, 0, sgn * armLen * 0.52, 0, 0.44 * hM));
      parts.push(transformPart(new THREE.BoxGeometry(Math.max(0.26, armLen * 0.28), Math.max(0.14, poleR * 1.1), Math.max(0.07, poleR * 0.45)), 0, 0, 0, sgn * armLen * 0.96, 0, 0.42 * hM));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "rail_turnout_frog") {
    const slpT = Math.max(0.04, hM * 0.36);
    const railH = Math.max(0.04, hM * 0.48);
    const parts: THREE.BufferGeometry[] = [];
    const nS = Math.max(6, Math.min(14, Math.floor(lM / 0.8)));
    for (let i = 0; i < nS; i++) {
      const sx = -0.45 * lM + (i / Math.max(1, nS - 1)) * 0.90 * lM;
      parts.push(transformPart(new THREE.BoxGeometry(0.24, wM * 0.92, slpT), 0, 0, 0, sx, 0, -0.5 * hM + slpT * 0.5));
    }
    for (const sy of [-0.28 * wM, 0.28 * wM]) {
      parts.push(transformPart(new THREE.BoxGeometry(lM, Math.max(0.065, wM * 0.045), railH), 0, 0, 0, 0, sy, 0.5 * hM - railH * 0.5));
    }
    parts.push(transformPart(new THREE.BoxGeometry(lM * 0.84, Math.max(0.065, wM * 0.045), railH), 0, 0, Math.atan2(0.54 * wM, 0.80 * lM), 0.02 * lM, 0.01 * wM, 0.5 * hM - railH * 0.5));
    parts.push(transformPart(new THREE.BoxGeometry(Math.max(0.22, lM * 0.16), Math.max(0.18, wM * 0.10), railH * 0.85), 0, 0, 0, 0.04 * lM, 0, 0.5 * hM - railH * 0.45));
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "tunnel_jet_fan") {
    const rO = Math.max(0.12, ((g.diameter_mm ?? 1120) / 2000));
    const wt = Math.max(0.016, rO * 0.08);
    const rI = Math.max(0.05, rO - wt);
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rO, 0, Math.PI * 2, false);
    const bore = new THREE.Path();
    bore.absarc(0, 0, rI, 0, Math.PI * 2, true);
    shp.holes.push(bore);
    const shroud = transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM * 0.92, bevelEnabled: false, curveSegments: detailed ? 20 : 10 }), 0, Math.PI * 0.5, 0, -0.46 * lM, 0, 0);
    const hub = transformPart(new THREE.CylinderGeometry(Math.max(0.035, rI * 0.34), Math.max(0.035, rI * 0.34), lM * 0.36, 10), 0, 0, Math.PI * 0.5);
    const yoke = transformPart(new THREE.BoxGeometry(lM * 0.26, rO * 1.1, Math.max(0.035, hM * 0.12)), 0, 0, 0, 0, 0, rO + Math.max(0.02, hM * 0.07));
    return mergeWithCreaseNormals([shroud, hub, yoke], 36);
  }

  if (p === "aviation_aerobridge") {
    const vUpper = vid.toUpperCase();
    if (vUpper.includes("PAPI")) {
      const parts: THREE.BufferGeometry[] = [];
      for (let i = 0; i < 4; i++) {
        const x = -0.36 * lM + (i / 3) * 0.72 * lM;
        parts.push(transformPart(new THREE.BoxGeometry(Math.max(0.3, lM / 6), Math.max(0.25, tM), Math.max(0.2, hM * 0.75)), 0, 0, 0, x, 0, 0));
      }
      return mergeWithCreaseNormals(parts, 36);
    }
    if (vUpper.includes("ILS")) {
      return mergeWithCreaseNormals([
        transformPart(new THREE.CylinderGeometry(Math.max(0.06, tM * 0.18), Math.max(0.06, tM * 0.18), hM, 10), Math.PI * 0.5, 0, 0),
        transformPart(new THREE.BoxGeometry(wM, Math.max(0.08, tM * 0.22), Math.max(0.12, hM * 0.04)), 0, 0, 0, 0, 0, 0.40 * hM),
        transformPart(new THREE.BoxGeometry(wM * 0.75, Math.max(0.08, tM * 0.20), Math.max(0.12, hM * 0.04)), 0, 0, 0, 0, 0, 0.10 * hM),
      ], 36);
    }
    return mergeWithCreaseNormals([
      transformPart(new THREE.CylinderGeometry(Math.max(0.35, wM * 0.28), Math.max(0.35, wM * 0.28), hM * 0.92, 14), Math.PI * 0.5, 0, 0, -0.42 * lM, 0, -0.04 * hM),
      transformPart(new THREE.BoxGeometry(lM * 0.86, wM, Math.max(0.6, hM * 0.44)), 0, 0, 0, 0.04 * lM, 0, 0.20 * hM),
      transformPart(new THREE.CylinderGeometry(Math.max(0.18, wM * 0.12), Math.max(0.18, wM * 0.12), hM * 0.58, 10), Math.PI * 0.5, 0, 0, 0.34 * lM, 0, -0.20 * hM),
      transformPart(new THREE.BoxGeometry(Math.max(0.5, wM * 0.45), wM * 0.88, Math.max(0.22, hM * 0.10)), 0, 0, 0, 0.34 * lM, 0, -0.45 * hM),
    ], 36);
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
