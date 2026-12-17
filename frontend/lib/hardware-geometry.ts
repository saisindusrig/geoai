import * as THREE from "three";
import type { EditableModelComponent } from "@/lib/types";
import { resolveEffectiveProfile } from "@/lib/universal-math";
import {
  buildChamferedHexGeometry,
  buildFilletedSteelShape,
  buildHelicalSweepGeometry,
  buildIsoThreadedShankGeometry,
  buildMandrelSweptTube,
  mergeWithCreaseNormals,
  transformPart,
} from "@/lib/cad-math-utils";

export type HardwareGeometryDetail = "simplified" | "detailed";

const HARDWARE_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function hardwareGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry || !u.geometry.profile) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const hwProfiles = new Set([
    "hex_bolt",
    "tc_bolt",
    "anchor_bolt",
    "shear_stud",
    "screw",
    "machine_screw",
    "socket_screw",
    "anchor",
    "nail",
    "rivet",
    "hex_nut",
    "lock_nut",
    "channel_nut",
    "nut",
    "threaded_rod",
    "flat_washer",
    "lock_washer",
    "sealing_washer",
    "washer",
    "gasket",
    "seal",
    "steel_plate",
    "gusset_plate",
    "shim_pack",
    "plate",
    "unistrut_channel",
    "channel",
    "clamp",
  ]);
  if (!hwProfiles.has(prof)) return null;
  const keyParts = [
    detail,
    cid,
    prof,
    g.diameter_mm ?? "",
    g.length_mm ?? "",
    g.thickness_mm ?? "",
    g.width_mm ?? "",
    g.height_mm ?? "",
    g.head_width_mm ?? "",
    g.head_height_mm ?? "",
    g.head_type ?? "",
    g.thread_pitch_mm ?? "",
    g.outer_diameter_mm ?? "",
    g.inner_diameter_mm ?? "",
    g.nut_height_mm ?? "",
    g.hole_dia_mm ?? "",
    g.hole_rows ?? "",
    g.hole_cols ?? "",
    g.pitch_x_mm ?? "",
    g.pitch_y_mm ?? "",
    (g as Record<string, unknown>).vent_hole_dia_mm ?? "",
    (g as Record<string, unknown>).snipe_mm ?? "",
  ];
  return `hw:${keyParts.join("|")}`;
}

function buildHardwareBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = (component.universal?.identity?.catalog_id ?? "").toLowerCase();
  const vid = (component.universal?.identity?.variant ?? "").toLowerCase();
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const dMm = g.diameter_mm ?? 16;
  const dM = Math.max(0.004, dMm / 1000);
  const lM = Math.max(0.01, (g.length_mm ?? 50) / 1000);
  const tM = Math.max(0.002, (g.thickness_mm ?? 10) / 1000);
  const wM = Math.max(0.01, (g.width_mm ?? 100) / 1000);
  const hM = Math.max(0.01, (g.height_mm ?? 100) / 1000);
  const hwM = Math.max(dM * 1.2, (g.head_width_mm ?? dMm * 1.55) / 1000);
  const hhM = Math.max(0.002, (g.head_height_mm ?? dMm * 0.65) / 1000);
  const rNom = dM * 0.5;

  if (
    [
      "hex_bolt",
      "tc_bolt",
      "anchor_bolt",
      "shear_stud",
      "screw",
      "machine_screw",
      "socket_screw",
      "anchor",
      "nail",
      "rivet",
    ].includes(prof)
  ) {
    if (!detailed) {
      const shank = transformPart(new THREE.CylinderGeometry(rNom, rNom, lM, 6), Math.PI * 0.5, 0, 0);
      const head = transformPart(new THREE.CylinderGeometry(hwM * 0.52, hwM * 0.52, hhM, 6), Math.PI * 0.5, 0, 0, 0, 0, (lM + hhM) * 0.5);
      return mergeWithCreaseNormals([shank, head], 35);
    }
    const isPointedScrew = prof === "nail" || (prof === "screw" && !/machine|concrete/.test(cid));
    const parts: THREE.BufferGeometry[] = [
      buildIsoThreadedShankGeometry(dMm, lM, g.thread_pitch_mm, g.thread_length_mm, isPointedScrew),
    ];

    if (prof === "socket_screw") {
      const outerShp = new THREE.Shape();
      outerShp.absarc(0, 0, hwM * 0.52, 0, Math.PI * 2, false);
      const hexHole = new THREE.Path();
      const hr = hwM * 0.28;
      for (let i = 0; i < 6; i++) {
        const a = (i * Math.PI) / 3;
        if (i === 0) hexHole.moveTo(hr * Math.cos(a), hr * Math.sin(a));
        else hexHole.lineTo(hr * Math.cos(a), hr * Math.sin(a));
      }
      hexHole.closePath();
      outerShp.holes.push(hexHole);
      const wall = transformPart(new THREE.ExtrudeGeometry(outerShp, { depth: hhM * 0.55, bevelEnabled: false }), 0, 0, 0, 0, 0, lM * 0.5 + hhM * 0.45);
      const base = transformPart(new THREE.CylinderGeometry(hwM * 0.52, hwM * 0.52, hhM * 0.45, 20), Math.PI * 0.5, 0, 0, 0, 0, lM * 0.5 + hhM * 0.225);
      parts.push(base, wall);
    } else if (prof === "screw" && (g.head_type?.toLowerCase() === "countersunk" || /csk|drywall/.test(cid))) {
      parts.push(transformPart(new THREE.CylinderGeometry(hwM * 0.54, rNom, hhM, 20), Math.PI * 0.5, 0, 0, 0, 0, lM * 0.5 + hhM * 0.5));
    } else if (prof === "tc_bolt") {
      const dome = new THREE.SphereGeometry(hwM * 0.52, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.5);
      transformPart(dome, Math.PI * 0.5, 0, 0, 0, 0, lM * 0.5);
      const spline = transformPart(new THREE.CylinderGeometry(rNom * 0.72, rNom * 0.72, hhM * 0.85, 12), Math.PI * 0.5, 0, 0, 0, 0, -lM * 0.5 - hhM * 0.42);
      parts.push(dome, spline);
    } else if (prof === "shear_stud" || prof === "rivet" || prof === "nail") {
      parts.push(transformPart(new THREE.CylinderGeometry(hwM * 0.54, hwM * 0.54, hhM, 18), Math.PI * 0.5, 0, 0, 0, 0, lM * 0.5 + hhM * 0.5));
    } else {
      parts.push(transformPart(buildChamferedHexGeometry(hwM, hhM, 0, false), 0, 0, 0, 0, 0, lM * 0.5 + hhM * 0.5));
    }

    if (prof === "anchor" || prof === "anchor_bolt") {
      const sleeve = new THREE.CylinderGeometry(rNom * 1.24, rNom * 1.18, lM * 0.26, 16);
      parts.push(transformPart(sleeve, Math.PI * 0.5, 0, 0, 0, 0, -lM * 0.32));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (prof === "threaded_rod") {
    return detailed
      ? buildIsoThreadedShankGeometry(dMm, lM, g.thread_pitch_mm, lM, false)
      : transformPart(new THREE.CylinderGeometry(rNom, rNom, lM, 6), Math.PI * 0.5, 0, 0);
  }

  if (["hex_nut", "lock_nut", "channel_nut", "nut"].includes(prof)) {
    const nhM = Math.max(0.003, (g.nut_height_mm ?? dMm * 0.85) / 1000);
    if (!detailed) {
      return transformPart(new THREE.CylinderGeometry(hwM * 0.56, hwM * 0.56, nhM, 6), Math.PI * 0.5, 0, 0);
    }
    const parts: THREE.BufferGeometry[] = [buildChamferedHexGeometry(hwM, nhM, rNom * 0.88, true)];
    if (prof === "lock_nut") {
      const shp = new THREE.Shape();
      shp.absarc(0, 0, hwM * 0.44, 0, Math.PI * 2, false);
      const b = new THREE.Path();
      b.absarc(0, 0, rNom * 0.88, 0, Math.PI * 2, true);
      shp.holes.push(b);
      parts.push(transformPart(new THREE.ExtrudeGeometry(shp, { depth: nhM * 0.24, bevelEnabled: false }), 0, 0, 0, 0, 0, nhM * 0.42));
    } else if (prof === "channel_nut") {
      parts.push(new THREE.BoxGeometry(hwM * 1.45, hwM * 0.45, nhM * 0.65));
    }
    return mergeWithCreaseNormals(parts, 35);
  }

  if (["flat_washer", "sealing_washer", "washer", "gasket", "seal"].includes(prof)) {
    const rOut = Math.max(0.004, (g.outer_diameter_mm ?? dMm * 1.95) / 2000);
    const rIn = Math.max(0.002, Math.min(rOut * 0.84, (g.inner_diameter_mm ?? dMm * 1.05) / 2000));
    const segs = detailed ? 24 : 8;
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
    const hole = new THREE.Path();
    hole.absarc(0, 0, rIn, 0, Math.PI * 2, true);
    shp.holes.push(hole);
    const ring = new THREE.ExtrudeGeometry(shp, {
      depth: tM,
      bevelEnabled: detailed,
      bevelSegments: detailed ? 1 : 0,
      bevelSize: Math.min(tM * 0.25, (rOut - rIn) * 0.12),
      bevelThickness: Math.min(tM * 0.25, 0.001),
      curveSegments: segs,
    });
    return transformPart(ring, 0, 0, 0, 0, 0, -tM * 0.5);
  }

  if (prof === "lock_washer") {
    const rOut = Math.max(0.005, (g.outer_diameter_mm ?? dMm * 1.9) / 2000);
    const rIn = Math.max(0.002, Math.min(rOut * 0.82, (g.inner_diameter_mm ?? dMm * 1.06) / 2000));
    return detailed
      ? buildHelicalSweepGeometry(rIn, rOut, tM, tM * 1.45, 0.94, 24)
      : transformPart(new THREE.CylinderGeometry(rOut, rOut, tM, 8), Math.PI * 0.5, 0, 0);
  }

  if (["steel_plate", "gusset_plate", "shim_pack", "plate"].includes(prof)) {
    if (!detailed) return new THREE.BoxGeometry(wM, hM, tM);
    const snipeMm = Number((g as Record<string, unknown>).snipe_mm ?? 0);
    const snipeM = snipeMm > 0 ? Math.min(snipeMm / 1000, Math.min(wM, hM) * 0.35) : 0;
    const shp = new THREE.Shape();
    if (prof === "gusset_plate") {
      if (snipeM > 0.001) {
        shp.moveTo(-wM * 0.5 + snipeM, -hM * 0.5);
        shp.lineTo(wM * 0.5 - snipeM * 0.5, -hM * 0.5);
        shp.lineTo(wM * 0.5, -hM * 0.5 + snipeM * 0.5);
        shp.lineTo(wM * 0.5, 0);
        shp.lineTo(-wM * 0.15, hM * 0.5);
        shp.lineTo(-wM * 0.5, hM * 0.5);
        shp.lineTo(-wM * 0.5, -hM * 0.5 + snipeM);
      } else {
        shp.moveTo(-wM * 0.5, -hM * 0.5);
        shp.lineTo(wM * 0.5, -hM * 0.5);
        shp.lineTo(wM * 0.5, 0);
        shp.lineTo(-wM * 0.15, hM * 0.5);
        shp.lineTo(-wM * 0.5, hM * 0.5);
      }
      shp.closePath();
    } else {
      const ch = snipeM > 0.001 ? snipeM : Math.min(0.014, Math.min(wM, hM) * 0.06);
      shp.moveTo(-wM * 0.5 + ch, -hM * 0.5);
      shp.lineTo(wM * 0.5 - ch, -hM * 0.5);
      shp.lineTo(wM * 0.5, -hM * 0.5 + ch);
      shp.lineTo(wM * 0.5, hM * 0.5 - ch);
      shp.lineTo(wM * 0.5 - ch, hM * 0.5);
      shp.lineTo(-wM * 0.5 + ch, hM * 0.5);
      shp.lineTo(-wM * 0.5, hM * 0.5 - ch);
      shp.lineTo(-wM * 0.5, -hM * 0.5 + ch);
      shp.closePath();
    }
    const rows = Math.max(0, Math.round(g.hole_rows ?? 0));
    const cols = Math.max(0, Math.round(g.hole_cols ?? 0));
    const hr = Math.max(0.003, (g.hole_dia_mm ?? 22) / 2000);
    let minCenterDist = Infinity;
    if (rows > 0 && cols > 0 && hr * 2.2 < Math.min(wM, hM)) {
      const px = (g.pitch_x_mm ?? wM * 550) / 1000;
      const py = (g.pitch_y_mm ?? hM * 550) / 1000;
      for (let ri = 0; ri < rows; ri++) {
        for (let ci = 0; ci < cols; ci++) {
          const ox = (ci - (cols - 1) * 0.5) * px;
          const oy = (ri - (rows - 1) * 0.5) * py;
          if (Math.abs(ox) + hr < wM * 0.48 && Math.abs(oy) + hr < hM * 0.48) {
            minCenterDist = Math.min(minCenterDist, Math.hypot(ox, oy));
            const hp = new THREE.Path();
            hp.absarc(ox, oy, hr, 0, Math.PI * 2, true);
            shp.holes.push(hp);
          }
        }
      }
    }
    const ventMm = Number((g as Record<string, unknown>).vent_hole_dia_mm ?? 0);
    const vr = ventMm > 0 ? ventMm / 2000 : 0;
    if (vr > 0.003 && vr * 2.2 < Math.min(wM, hM) && minCenterDist > vr + hr + 0.001) {
      const vp = new THREE.Path();
      vp.absarc(0, 0, vr, 0, Math.PI * 2, true);
      shp.holes.push(vp);
    }
    const extr = new THREE.ExtrudeGeometry(shp, { depth: tM, bevelEnabled: false, curveSegments: 10 });
    return transformPart(extr, 0, 0, 0, 0, 0, -tM * 0.5);
  }

  if (["unistrut_channel", "channel"].includes(prof)) {
    if (!detailed) return new THREE.BoxGeometry(wM, hM, lM);
    const lip = Math.min(0.014, wM * 0.25);
    const shp = new THREE.Shape();
    const hw = wM * 0.5;
    const hh = hM * 0.5;
    const wt = Math.min(0.008, Math.max(0.002, tM));
    shp.moveTo(-hw, -hh);
    shp.lineTo(hw, -hh);
    shp.lineTo(hw, hh);
    shp.lineTo(hw - lip, hh);
    shp.lineTo(hw - lip, hh - wt);
    shp.lineTo(hw - wt, hh - wt);
    shp.lineTo(hw - wt, -hh + wt);
    shp.lineTo(-hw + wt, -hh + wt);
    shp.lineTo(-hw + wt, hh - wt);
    shp.lineTo(-hw + lip, hh - wt);
    shp.lineTo(-hw + lip, hh);
    shp.lineTo(-hw, hh);
    shp.closePath();
    const extr = new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false });
    return transformPart(extr, 0, 0, 0, 0, 0, -lM * 0.5);
  }

  if (prof === "clamp") {
    const rad = Math.max(0.004, dM * 0.4);
    const uPts: [number, number, number][] = [
      [wM * 0.5, -hM * 0.35, 0],
      [wM * 0.5, hM * 0.2, 0],
      [0, hM * 0.52, 0],
      [-wM * 0.5, hM * 0.2, 0],
      [-wM * 0.5, -hM * 0.35, 0],
    ];
    const uTube = buildMandrelSweptTube(uPts, rad, wM * 0.32, detailed ? 10 : 6);
    const saddle = transformPart(new THREE.BoxGeometry(wM * 1.25, 0.014, 0.03), 0, 0, 0, 0, -hM * 0.22, 0);
    return mergeWithCreaseNormals([uTube, saddle], 36);
  }

  return buildFilletedSteelShape("I", { dM: hM, bfM: wM, lengthM: lM });
}

export function getSharedHardwareGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = hardwareGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = HARDWARE_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildHardwareBufferGeometry(component, detail));
  HARDWARE_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearHardwareGeometryCache(): void {
  for (const geom of HARDWARE_GEOMETRY_CACHE.values()) {
    geom.dispose();
  }
  HARDWARE_GEOMETRY_CACHE.clear();
}

export function getHardwareGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return {
    cachedGeometries: HARDWARE_GEOMETRY_CACHE.size,
    keys: Array.from(HARDWARE_GEOMETRY_CACHE.keys()),
  };
}
