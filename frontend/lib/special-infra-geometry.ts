import * as THREE from "three";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";
import {
  buildFilletedSteelShape,
  buildNacaAirfoilBlade,
  mergeWithCreaseNormals,
  transformPart,
} from "./cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const SPECIAL_INFRA_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function specialInfraGeometrySignature(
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
      "hyd_dam_monolith",
      "hyd_canal_lining",
      "hyd_penstock",
      "wat_tank_shell",
      "ind_silo_cooling_tower",
      "mar_breakwater_armor",
      "eng_wind_tower",
      "eng_lattice_pylon",
      "eng_solar_array",
      "structural_footing",
      "eot_bridge_crane",
      "hyd_radial_gate",
      "mar_fender_bollard",
    ].includes(p)
  ) {
    return null;
  }
  return [
    `si:${p}`,
    detail,
    cid,
    vid,
    p,
    g.width_mm ?? 0,
    g.height_mm ?? 0,
    g.length_mm ?? 0,
    g.thickness_mm ?? 0,
    g.outer_diameter_mm ?? 0,
    g.crest_width_m ?? 0,
    g.tank_diameter_m ?? 0,
    g.shell_thickness_m ?? 0,
    g.tower_height_m ?? 0,
    g.top_diameter_m ?? 0,
    g.base_diameter_m ?? 0,
  ].join("|");
}

function buildSpecialInfraBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.5, (g.width_mm ?? 4000) / 1000);
  const hM = Math.max(0.5, (g.height_mm ?? 4000) / 1000);
  const lM = Math.max(0.5, (g.length_mm ?? 6000) / 1000);
  const tM = Math.max(0.15, (g.thickness_mm ?? 500) / 1000);
  const segs = detailed ? 28 : 12;

  if (p === "hyd_dam_monolith") {
    const dam = buildFilletedSteelShape("CREAGER_DAM", {
      dM: hM,
      bfM: wM,
      lengthM: lM,
      crestWidthM: g.crest_width_m ?? 5.0,
    });
    return transformPart(dam, 0, Math.PI * 0.5, 0);
  }

  if (p === "hyd_canal_lining") {
    const tw = wM * 0.5;
    const bw = wM * 0.28;
    const wt = Math.max(0.12, tM);
    const shp = new THREE.Shape();
    shp.moveTo(-tw, hM * 0.5);
    shp.lineTo(-bw, -hM * 0.5);
    shp.lineTo(bw, -hM * 0.5);
    shp.lineTo(tw, hM * 0.5);
    shp.lineTo(tw - wt, hM * 0.5);
    shp.lineTo(bw - wt * 0.6, -hM * 0.5 + wt);
    shp.lineTo(-bw + wt * 0.6, -hM * 0.5 + wt);
    shp.lineTo(-tw + wt, hM * 0.5);
    shp.closePath();
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false }), 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0);
  }

  if (p === "hyd_penstock") {
    const rOut = Math.max(0.25, (g.outer_diameter_mm ?? wM * 1000) / 2000);
    const wt = Math.max(0.015, g.shell_thickness_m ?? (g.wall_thickness_mm ?? 24) / 1000);
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
    const hole = new THREE.Path();
    hole.absarc(0, 0, Math.max(0.1, rOut - wt), 0, Math.PI * 2, true);
    shp.holes.push(hole);
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false, curveSegments: segs }), 0, Math.PI * 0.5, 0, -lM * 0.5, 0, 0),
    ];
    if (detailed) {
      for (const sx of [-0.34 * lM, 0, 0.34 * lM]) {
        parts.push(transformPart(new THREE.CylinderGeometry(rOut * 1.12, rOut * 1.12, 0.08, segs), 0, 0, Math.PI * 0.5, sx, 0, 0));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "ind_silo_cooling_tower" || p === "wat_tank_shell" || p === "eng_wind_tower") {
    const rBot = Math.max(0.5, (g.base_diameter_m ?? g.tank_diameter_m ?? wM) * 0.5);
    const rTop = Math.max(0.4, (g.top_diameter_m ?? rBot * 2) * 0.5);
    const twrH = Math.max(1, g.tower_height_m ?? hM);
    if (p === "eng_wind_tower" && vid.includes("FOUND-OCT")) {
      return transformPart(new THREE.CylinderGeometry(rBot, rBot, twrH, 8), Math.PI * 0.5, 0, 0);
    }

    if (p === "ind_silo_cooling_tower" && rBot > rTop * 1.12) {
      const zT = twrH * 0.72;
      const bP = zT / Math.sqrt(Math.max(0.08, (rBot / Math.max(0.5, rTop)) ** 2 - 1));
      const pts: THREE.Vector2[] = [new THREE.Vector2(0, -twrH * 0.5)];
      for (let k = 0; k <= 14; k++) {
        const zk = (k / 14) * twrH;
        const rk = rTop * Math.sqrt(1 + ((zk - zT) / bP) ** 2);
        pts.push(new THREE.Vector2(rk, zk - twrH * 0.5));
      }
      pts.push(new THREE.Vector2(0, twrH * 0.5));
      return transformPart(new THREE.LatheGeometry(pts, segs), Math.PI * 0.5, 0, 0);
    }

    const shell = transformPart(new THREE.CylinderGeometry(rTop, rBot, twrH, segs), Math.PI * 0.5, 0, 0);
    if (p !== "eng_wind_tower") {
      return shell;
    }
    const parts: THREE.BufferGeometry[] = [shell];
    const nacelle = transformPart(new THREE.BoxGeometry(rTop * 3.1, rTop * 1.3, rTop * 1.3), 0, 0, 0, 0, 0, twrH * 0.5 + rTop * 0.65);
    const spinner = transformPart(new THREE.ConeGeometry(rTop * 0.65, rTop * 1.25, 16), 0, 0, -Math.PI * 0.5, rTop * 1.9, 0, twrH * 0.5 + rTop * 0.65);
    parts.push(nacelle, spinner);
    const blLen = Math.max(10, twrH * 0.42);
    for (let b = 0; b < 3; b++) {
      const ang = (b * Math.PI * 2) / 3;
      const blade = buildNacaAirfoilBlade(blLen, rTop * 0.9, rTop * 0.25);
      blade.rotateX(ang);
      blade.translate(rTop * 1.65, 0, twrH * 0.5 + rTop * 0.65);
      parts.push(blade);
    }
    return mergeWithCreaseNormals(parts, 38);
  }

  if (p === "mar_breakwater_armor") {
    const legR = Math.max(0.2, wM * 0.16);
    const legL = Math.max(0.6, hM * 0.56);
    const dirs: [number, number, number][] = [
      [0, 0, 1],
      [0.94, 0, -0.33],
      [-0.47, 0.81, -0.33],
      [-0.47, -0.81, -0.33],
    ];
    const parts: THREE.BufferGeometry[] = [];
    for (const [dx, dy, dz] of dirs) {
      const v = new THREE.Vector3(dx, dy, dz).normalize();
      const leg = new THREE.CylinderGeometry(legR * 0.78, legR * 1.08, legL, detailed ? 14 : 8);
      leg.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), v));
      leg.translate(v.x * legL * 0.5, v.y * legL * 0.5, v.z * legL * 0.5);
      const cap = new THREE.SphereGeometry(legR * 0.78, detailed ? 12 : 8, 8);
      cap.translate(v.x * legL, v.y * legL, v.z * legL);
      parts.push(leg, cap);
    }
    return mergeWithCreaseNormals(parts, 40);
  }

  if (p === "eng_lattice_pylon") {
    const rB = Math.max(0.8, wM * 0.5);
    const rT = Math.max(0.35, (g.top_diameter_m ?? 1.8) * 0.5);
    const twrH = Math.max(3, g.tower_height_m ?? hM);
    const parts: THREE.BufferGeometry[] = [];
    for (const sx of [-1, 1]) {
      for (const sy of [-1, 1]) {
        const p0 = new THREE.Vector3(sx * rB, sy * rB, -twrH * 0.5);
        const p1 = new THREE.Vector3(sx * rT, sy * rT, twrH * 0.5);
        const d = p1.clone().sub(p0);
        const leg = new THREE.CylinderGeometry(0.08, 0.12, d.length(), 6);
        leg.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().normalize()));
        const mid = p0.add(p1).multiplyScalar(0.5);
        leg.translate(mid.x, mid.y, mid.z);
        parts.push(leg);
      }
    }
    // Cross arms near tower crown
    for (const zFrac of [0.22, 0.4]) {
      parts.push(transformPart(new THREE.BoxGeometry(rT * 6.5, 0.25, 0.25), 0, 0, 0, 0, 0, twrH * zFrac));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "eng_solar_array") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.CylinderGeometry(0.08, 0.1, hM * 0.75, 10), Math.PI * 0.5, 0, 0, 0, 0, -hM * 0.1),
      transformPart(new THREE.BoxGeometry(wM, lM, 0.055), 0, 0.35, 0, 0, 0, hM * 0.25),
    ];
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "eot_bridge_crane") {
    return mergeWithCreaseNormals([
      transformPart(new THREE.BoxGeometry(wM, Math.max(0.18, tM * 0.20), Math.max(0.28, hM * 0.54)), 0, 0, 0, 0, -0.28 * tM, 0.08 * hM),
      transformPart(new THREE.BoxGeometry(wM, Math.max(0.18, tM * 0.20), Math.max(0.28, hM * 0.54)), 0, 0, 0, 0, 0.28 * tM, 0.08 * hM),
      transformPart(new THREE.BoxGeometry(Math.max(0.26, wM * 0.06), tM, Math.max(0.22, hM * 0.44)), 0, 0, 0, -0.47 * wM, 0, 0.04 * hM),
      transformPart(new THREE.BoxGeometry(Math.max(0.26, wM * 0.06), tM, Math.max(0.22, hM * 0.44)), 0, 0, 0, 0.47 * wM, 0, 0.04 * hM),
      transformPart(new THREE.BoxGeometry(Math.max(0.45, wM * 0.12), tM * 0.46, Math.max(0.22, hM * 0.28)), 0, 0, 0, 0, 0, 0.38 * hM),
      transformPart(new THREE.BoxGeometry(Math.max(0.22, wM * 0.05), Math.max(0.16, tM * 0.14), Math.max(0.18, hM * 0.22)), 0, 0, 0, 0, 0, -0.32 * hM),
    ], 36);
  }

  if (p === "hyd_radial_gate") {
    if (vid.toUpperCase().includes("SLUICE")) {
      return mergeWithCreaseNormals([
        transformPart(new THREE.BoxGeometry(wM * 0.88, Math.max(0.08, tM * 0.48), hM * 0.78), 0, 0, 0, 0, 0, -0.08 * hM),
        transformPart(new THREE.BoxGeometry(Math.max(0.12, wM * 0.06), tM, hM), 0, 0, 0, -0.47 * wM, 0, 0),
        transformPart(new THREE.BoxGeometry(Math.max(0.12, wM * 0.06), tM, hM), 0, 0, 0, 0.47 * wM, 0, 0),
        transformPart(new THREE.BoxGeometry(wM, tM, Math.max(0.16, hM * 0.08)), 0, 0, 0, 0, 0, 0.46 * hM),
      ], 36);
    }
    const parts: THREE.BufferGeometry[] = [];
    for (let k = 0; k < 4; k++) {
      const ang = (-1.5 + k) * 0.28;
      parts.push(transformPart(new THREE.BoxGeometry(wM * 0.24, Math.max(0.08, tM * 0.08), hM * 0.88), 0, 0, 0, (-1.5 + k) * wM * 0.24, 0.38 * tM - 0.16 * tM * Math.abs(ang), 0.04 * hM));
    }
    for (const sgn of [-1, 1]) {
      for (const zOff of [-0.25 * hM, 0.25 * hM]) {
        const p0 = new THREE.Vector3(sgn * 0.36 * wM, 0.28 * tM, zOff);
        const p1 = new THREE.Vector3(sgn * 0.44 * wM, -0.44 * tM, -0.10 * hM);
        const dir = p1.clone().sub(p0);
        const arm = new THREE.CylinderGeometry(Math.max(0.06, wM * 0.025), Math.max(0.06, wM * 0.025), dir.length(), 8);
        arm.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()));
        const mid = p0.add(p1).multiplyScalar(0.5);
        arm.translate(mid.x, mid.y, mid.z);
        parts.push(arm);
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "mar_fender_bollard") {
    if (vid.toUpperCase().includes("BOLLARD")) {
      const baseH = Math.max(0.03, hM * 0.14);
      return mergeWithCreaseNormals([
        transformPart(new THREE.BoxGeometry(wM, tM, baseH), 0, 0, 0, 0, 0, -0.5 * hM + baseH * 0.5),
        transformPart(new THREE.CylinderGeometry(Math.max(0.045, Math.min(wM, tM) * 0.22), Math.max(0.045, Math.min(wM, tM) * 0.26), Math.max(0.08, hM * 0.62), 12), Math.PI * 0.5, 0, 0, 0, 0, -0.06 * hM),
        transformPart(new THREE.CylinderGeometry(Math.max(0.04, Math.min(wM, tM) * 0.18), Math.max(0.04, Math.min(wM, tM) * 0.18), Math.max(0.12, wM * 0.88), 12), 0, 0, Math.PI * 0.5, 0, 0, 0.34 * hM),
      ], 36);
    }
    return mergeWithCreaseNormals([
      transformPart(new THREE.CylinderGeometry(Math.max(0.04, Math.min(wM, hM) * 0.20), Math.max(0.06, Math.min(wM, hM) * 0.34), Math.max(0.08, tM * 0.72), 14), 0, 0, 0, 0, -0.14 * tM, 0),
      transformPart(new THREE.BoxGeometry(wM, Math.max(0.04, tM * 0.22), hM), 0, 0, 0, 0, 0.39 * tM, 0),
    ], 36);
  }

  // structural_footing (quay wall / jetty deck + relief platform)
  const deck = transformPart(new THREE.BoxGeometry(wM, lM, hM * 0.28), 0, 0, 0, 0, 0, hM * 0.36);
  const parts: THREE.BufferGeometry[] = [deck];
  for (const sy of [-0.35 * lM, 0.35 * lM]) {
    for (const sx of [-0.35 * wM, 0.35 * wM]) {
      parts.push(transformPart(new THREE.CylinderGeometry(0.28, 0.28, hM * 0.72, 12), Math.PI * 0.5, 0, 0, sx, sy, -hM * 0.14));
    }
  }
  return mergeWithCreaseNormals(parts, 36);
}

export function getSharedSpecialInfraGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = specialInfraGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = SPECIAL_INFRA_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildSpecialInfraBufferGeometry(component, detail));
  SPECIAL_INFRA_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearSpecialInfraGeometryCache(): void {
  for (const geom of SPECIAL_INFRA_GEOMETRY_CACHE.values()) geom.dispose();
  SPECIAL_INFRA_GEOMETRY_CACHE.clear();
}

export function getSpecialInfraGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return { cachedGeometries: SPECIAL_INFRA_GEOMETRY_CACHE.size, keys: Array.from(SPECIAL_INFRA_GEOMETRY_CACHE.keys()) };
}
