import * as THREE from "three";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";
import {
  buildMandrelSweptTube,
  buildToroidalElbowRun,
  mergeWithCreaseNormals,
  transformPart,
} from "./cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const MEP_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function mepGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  if (!["mep_pipe", "mep_duct_round", "mep_duct_rect", "mep_cable_tray", "mep_equipment", "mep_terminal", "mep_inline_valve"].includes(p)) {
    return null;
  }
  const clKey = (g.centerline_m ?? [])
    .map((pt) => pt.map((v) => Number(v).toFixed(3)).join(","))
    .join(";");
  return [
    "mep",
    detail,
    cid,
    vid,
    p,
    g.width_mm ?? 0,
    g.height_mm ?? 0,
    g.length_mm ?? 0,
    g.duct_width_mm ?? 0,
    g.duct_height_mm ?? 0,
    g.nominal_dia_mm ?? 0,
    g.diameter_mm ?? 0,
    g.elbow_radius_mm ?? 0,
    g.flange_count ?? 0,
    clKey,
  ].join("|");
}

function buildMepBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const p = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.05, (g.width_mm ?? 400) / 1000);
  const hM = Math.max(0.05, (g.height_mm ?? 300) / 1000);
  const lM = Math.max(0.15, (g.length_mm ?? 3000) / 1000);
  const posRef = component.transform?.position ?? [0, 0, 0];

  if (p === "mep_pipe" || p === "mep_duct_round") {
    const r = Math.max(0.018, (g.nominal_dia_mm ?? g.outer_diameter_mm ?? g.diameter_mm ?? 150) / 2000);
    const bendR = (g.elbow_radius_mm ?? r * 3000) / 1000;
    const flCount = g.flange_count ?? (detailed ? 2 : 0);
    if (g.centerline_m && g.centerline_m.length >= 2) {
      const rel: [number, number, number][] = g.centerline_m.map((pt) => [pt[0] - posRef[0], pt[1] - posRef[1], pt[2] - posRef[2]]);
      return buildToroidalElbowRun(rel, r, bendR, detailed ? 14 : 8, flCount);
    }
    return buildToroidalElbowRun([[-lM * 0.5, 0, 0], [lM * 0.5, 0, 0]], r, bendR, detailed ? 14 : 8, flCount);
  }

  if (p === "mep_duct_rect") {
    const dw = Math.max(0.1, (g.duct_width_mm ?? g.width_mm ?? 500) / 1000);
    const dh = Math.max(0.08, (g.duct_height_mm ?? g.height_mm ?? 300) / 1000);
    const pts: [number, number, number][] =
      g.centerline_m && g.centerline_m.length >= 2
        ? g.centerline_m.map((pt) => [pt[0] - posRef[0], pt[1] - posRef[1], pt[2] - posRef[2]])
        : [[-lM * 0.5, 0, 0], [lM * 0.5, 0, 0]];
    const parts: THREE.BufferGeometry[] = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = new THREE.Vector3(...pts[i]);
      const b = new THREE.Vector3(...pts[i + 1]);
      const seg = b.clone().sub(a);
      const len = Math.max(0.05, seg.length());
      const box = new THREE.BoxGeometry(len, dw, dh);
      const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(1, 0, 0), seg.normalize());
      box.applyQuaternion(q);
      const mid = a.clone().add(b).multiplyScalar(0.5);
      box.translate(mid.x, mid.y, mid.z);
      parts.push(box);
      if (detailed) {
        const collar = new THREE.BoxGeometry(0.032, dw + 0.055, dh + 0.055);
        collar.applyQuaternion(q);
        collar.translate(a.x, a.y, a.z);
        parts.push(collar);
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "mep_cable_tray") {
    const tw = Math.max(0.08, wM);
    const th = Math.max(0.04, hM);
    const pts: [number, number, number][] =
      g.centerline_m && g.centerline_m.length >= 2
        ? g.centerline_m.map((pt) => [pt[0] - posRef[0], pt[1] - posRef[1], pt[2] - posRef[2]])
        : [[-lM * 0.5, 0, 0], [lM * 0.5, 0, 0]];
    const parts: THREE.BufferGeometry[] = [
      buildMandrelSweptTube(pts, 0.012, 0.15, 6),
    ];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = new THREE.Vector3(...pts[i]);
      const b = new THREE.Vector3(...pts[i + 1]);
      const dir = b.clone().sub(a);
      const len = Math.max(0.1, dir.length());
      const mid = a.clone().add(b).multiplyScalar(0.5);
      const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(1, 0, 0), dir.normalize());
      for (const sy of [-tw * 0.5, tw * 0.5]) {
        const rail = new THREE.BoxGeometry(len, 0.012, th);
        rail.translate(0, sy, 0);
        rail.applyQuaternion(q);
        rail.translate(mid.x, mid.y, mid.z);
        parts.push(rail);
      }
      if (detailed) {
        const nRungs = Math.max(3, Math.min(16, Math.floor(len / 0.3)));
        for (let ri = 0; ri < nRungs; ri++) {
          const t = (ri + 0.5) / nRungs - 0.5;
          const rung = new THREE.BoxGeometry(0.022, tw, 0.014);
          rung.translate(t * len, 0, -th * 0.45);
          rung.applyQuaternion(q);
          rung.translate(mid.x, mid.y, mid.z);
          parts.push(rung);
        }
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "mep_equipment") {
    const parts: THREE.BufferGeometry[] = [
      new THREE.BoxGeometry(wM, lM, hM),
      transformPart(new THREE.BoxGeometry(wM * 1.06, lM * 1.06, Math.min(0.14, hM * 0.12)), 0, 0, 0, 0, 0, -hM * 0.5),
    ];
    if (detailed) {
      const pr = Math.min(wM, hM) * 0.15;
      parts.push(transformPart(new THREE.CylinderGeometry(pr, pr, wM * 0.25, 14), 0, 0, Math.PI * 0.5, wM * 0.55, 0, hM * 0.12));
      parts.push(transformPart(new THREE.CylinderGeometry(pr * 1.25, pr * 1.25, 0.03, 14), 0, 0, Math.PI * 0.5, wM * 0.68, 0, hM * 0.12));
      parts.push(transformPart(new THREE.CylinderGeometry(wM * 0.25, wM * 0.28, 0.1, 16), Math.PI * 0.5, 0, 0, 0, 0, hM * 0.5 + 0.05));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "mep_inline_valve") {
    const vU = vid.toUpperCase();
    const tM = Math.max(0.04, (g.thickness_mm ?? wM * 1000) / 1000);
    if (vU.includes("VALVE")) {
      const bodyR = Math.max(0.035, Math.min(wM, hM) * 0.30);
      const flR = bodyR * 1.45;
      const flT = Math.max(0.018, lM * 0.08);
      const whR = Math.max(0.06, wM * 0.42);
      return mergeWithCreaseNormals([
        transformPart(new THREE.CylinderGeometry(bodyR, bodyR, lM * 0.84, 12), 0, 0, Math.PI * 0.5),
        transformPart(new THREE.CylinderGeometry(flR, flR, flT, 12), 0, 0, Math.PI * 0.5, -0.5 * lM + flT * 0.5, 0, 0),
        transformPart(new THREE.CylinderGeometry(flR, flR, flT, 12), 0, 0, Math.PI * 0.5, 0.5 * lM - flT * 0.5, 0, 0),
        transformPart(new THREE.CylinderGeometry(Math.max(0.012, bodyR * 0.24), Math.max(0.012, bodyR * 0.24), Math.max(0.04, hM * 0.45), 8), Math.PI * 0.5, 0, 0, 0, 0, 0.22 * hM),
        transformPart(new THREE.CylinderGeometry(whR, whR, Math.max(0.016, hM * 0.06), 14), Math.PI * 0.5, 0, 0, 0, 0, 0.45 * hM),
      ], 36);
    }
    return mergeWithCreaseNormals([
      new THREE.BoxGeometry(wM, tM, hM * 0.80),
      transformPart(new THREE.CylinderGeometry(Math.max(0.02, Math.min(wM, tM) * 0.28), Math.max(0.02, Math.min(wM, tM) * 0.28), Math.max(0.03, hM * 0.35), 10), Math.PI * 0.5, 0, 0, 0, 0, 0.35 * hM),
    ], 36);
  }

  // mep_terminal (BMS controller, SHM accelerometer, sprinkler head rosette)
  const bezel = new THREE.BoxGeometry(wM, lM, hM);
  const probe = transformPart(new THREE.CylinderGeometry(Math.min(wM, lM) * 0.18, Math.min(wM, lM) * 0.12, hM * 0.9, 10), Math.PI * 0.5, 0, 0, 0, 0, -hM * 0.85);
  return mergeWithCreaseNormals([bezel, probe], 36);
}

export function getSharedMepGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = mepGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = MEP_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildMepBufferGeometry(component, detail));
  MEP_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearMepGeometryCache(): void {
  for (const geom of MEP_GEOMETRY_CACHE.values()) geom.dispose();
  MEP_GEOMETRY_CACHE.clear();
}

export function getMepGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return { cachedGeometries: MEP_GEOMETRY_CACHE.size, keys: Array.from(MEP_GEOMETRY_CACHE.keys()) };
}
