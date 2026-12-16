import * as THREE from "three";
import type { EditableModelComponent } from "@/lib/types";
import { resolveEffectiveProfile } from "@/lib/universal-math";
import {
  buildFilletedSteelShape,
  buildHelicalSweepGeometry,
  buildMandrelSweptTube,
  mergeWithCreaseNormals,
  transformPart,
} from "@/lib/cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const DETAILING_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function detailingGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry || !u.geometry.profile) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const detProfiles = new Set([
    "rebar_bar",
    "l_bar",
    "u_bar",
    "cranked_bar",
    "stirrup",
    "spiral",
    "dowel",
    "wwf_mesh",
    "coupler",
    "bar_chair",
    "cover_block",
    "pt_tendon",
    "pt_duct",
    "pt_anchorage",
    "waterstop",
    "joint_filler",
    "precast_embed",
    "sleeve_blockout",
  ]);
  if (!detProfiles.has(prof)) return null;
  const clKey = (g.centerline_m ?? [])
    .map((pt) => pt.map((v) => Number(v).toFixed(3)).join(","))
    .join(";");
  return `det:${detail}|${cid}|${prof}|${g.diameter_mm ?? ""}|${g.outer_diameter_mm ?? ""}|${g.inner_diameter_mm ?? ""}|${g.length_mm ?? ""}|${g.width_mm ?? ""}|${g.height_mm ?? ""}|${g.thickness_mm ?? ""}|${g.pitch_x_mm ?? ""}|${g.pitch_y_mm ?? ""}|${g.strand_count ?? ""}|${g.duct_profile ?? ""}|${g.bend_radius_mm ?? ""}|${g.mandrel_factor ?? ""}|${g.hook_angle_deg ?? ""}|${g.hook_length_mm ?? ""}|${clKey}`;
}

function buildDetailingBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const dM = Math.max(0.005, (g.diameter_mm ?? 16) / 1000);
  const odM = Math.max(0.01, (g.outer_diameter_mm ?? (g.diameter_mm ?? 20) * 1.45) / 1000);
  const idM = Math.max(0.004, (g.inner_diameter_mm ?? (g.diameter_mm ?? 20)) / 1000);
  const lM = Math.max(0.04, (g.length_mm ?? 1000) / 1000);
  const wM = Math.max(0.04, (g.width_mm ?? 300) / 1000);
  const hM = Math.max(0.04, (g.height_mm ?? 300) / 1000);
  const tM = Math.max(0.004, (g.thickness_mm ?? 12) / 1000);
  const radial = detailed ? 14 : 6;
  const posRef = component.transform?.position ?? [0, 0, 0];

  if (["rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "dowel", "pt_tendon", "pt_duct"].includes(prof)) {
    const radM = prof === "pt_duct" ? Math.max(0.02, odM * 0.5) : Math.max(0.004, dM * 0.5);
    if (g.centerline_m && g.centerline_m.length >= 2) {
      // Plan 02 detailing components (`det.*`) define centerlines in component-local meters.
      // Subtract `posRef` only for non-`det.` path components authored in global/project coords.
      const isLocalDet = !cid || cid.startsWith("det.");
      const rel: [number, number, number][] = isLocalDet
        ? g.centerline_m.map((p) => [p[0], p[1], p[2]])
        : g.centerline_m.map((p) => [p[0] - posRef[0], p[1] - posRef[1], p[2] - posRef[2]]);
      const mandrelCenterlineM =
        g.bend_radius_mm != null
          ? g.bend_radius_mm / 1000
          : g.mandrel_factor != null
            ? (g.mandrel_factor * 0.5 + 0.5) * dM
            : (prof === "stirrup" ? 1.5 : 2.5) * dM;
      return buildMandrelSweptTube(rel, radM, mandrelCenterlineM, radial);
    }
    if (prof === "stirrup") {
      const vidUp = vid.toUpperCase();
      if (vidUp.includes("DIA")) {
        const rh = Math.max(0.08, Math.min(wM, hM) * 0.44);
        const hk = Math.max(0.068, dM * 6.5);
        const diaPts: [number, number, number][] = [
          [0, -rh + hk, -radM],
          [0, -rh, -radM],
          [rh, 0, 0],
          [0, rh, 0],
          [-rh, 0, 0],
          [0, -rh, radM],
          [0, -rh + hk, radM],
        ];
        return buildMandrelSweptTube(diaPts, radM, dM * 1.5, radial);
      }
      const hw = wM * 0.45;
      const hh = hM * 0.45;
      const hook = Math.max(0.06, dM * 6);
      const stPts: [number, number, number][] = [
        [hw - hook, hh - hook, -radM],
        [hw, hh, 0],
        [-hw, hh, 0],
        [-hw, -hh, 0],
        [hw, -hh, 0],
        [hw, hh, radM],
        [hw - hook * 0.9, hh - hook * 0.3, radM],
      ];
      return buildMandrelSweptTube(stPts, radM, dM * 2, radial);
    }
    if (prof === "l_bar" || prof === "u_bar" || prof === "cranked_bar") {
      const pts: [number, number, number][] =
        prof === "l_bar"
          ? [
              [-lM * 0.5, 0, -Math.max(0.2, wM) * 0.4],
              [lM * 0.5, 0, -Math.max(0.2, wM) * 0.4],
              [lM * 0.5, 0, Math.max(0.2, wM) * 0.6],
            ]
          : prof === "cranked_bar"
            ? [
                [-lM * 0.5, 0, -Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5],
                [-Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5, 0, -Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5],
                [Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5, 0, Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5],
                [lM * 0.5, 0, Math.max(0.24, Math.min(lM * 0.35, hM)) * 0.5],
              ]
            : vid.toUpperCase().startsWith("CT")
              ? [
                  [-wM * 0.5 + 0.07, -0.07, 0],
                  [-wM * 0.5, 0, 0],
                  [wM * 0.5, 0, 0],
                  [wM * 0.5 - 0.07, 0.07, 0],
                ]
              : [
                  [-wM * 0.5, 0, lM * 0.6],
                  [-wM * 0.5, 0, -lM * 0.4],
                  [wM * 0.5, 0, -lM * 0.4],
                  [wM * 0.5, 0, lM * 0.6],
                ];
      return buildMandrelSweptTube(pts, radM, dM * 2.5, radial);
    }
    if (prof === "pt_duct") {
      const ductC = transformPart(new THREE.CylinderGeometry(radM, radM, lM, radial), Math.PI * 0.5, 0, 0);
      if (!detailed) return ductC;
      const parts: THREE.BufferGeometry[] = [ductC];
      const nRibs = Math.max(3, Math.min(18, Math.floor(lM / 0.12)));
      for (let i = 0; i < nRibs; i++) {
        const z = -lM * 0.45 + (i / Math.max(1, nRibs - 1)) * lM * 0.9;
        parts.push(transformPart(new THREE.TorusGeometry(radM * 1.08, Math.max(0.004, radM * 0.09), 6, 14), 0, 0, 0, 0, 0, z));
      }
      return mergeWithCreaseNormals(parts, 40);
    }
    const barC = transformPart(new THREE.CylinderGeometry(radM, radM, lM, radial), Math.PI * 0.5, 0, 0);
    if (!detailed || prof === "dowel") return barC;
    const parts: THREE.BufferGeometry[] = [barC];
    const nLug = Math.max(4, Math.min(16, Math.floor(lM / Math.max(0.03, dM * 1.2))));
    for (let i = 0; i < nLug; i++) {
      const z = -lM * 0.46 + (i / Math.max(1, nLug - 1)) * lM * 0.92;
      parts.push(transformPart(new THREE.CylinderGeometry(radM * 1.12, radM * 1.12, dM * 0.25, 10), Math.PI * 0.5, 0, 0, 0, 0, z));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (prof === "spiral") {
    const coilR = Math.max(0.08, odM * 0.5);
    const pitchM = Math.max(0.04, (g.pitch_y_mm ?? g.pitch_x_mm ?? 120) / 1000);
    const turns = Math.max(2, Math.min(20, lM / pitchM));
    return buildHelicalSweepGeometry(coilR - dM * 0.5, coilR + dM * 0.5, dM, pitchM, turns, detailed ? 24 : 8, true);
  }

  if (prof === "wwf_mesh") {
    const px = Math.max(0.08, (g.pitch_x_mm ?? g.spacing_mm ?? 150) / 1000);
    const py = Math.max(0.08, (g.pitch_y_mm ?? g.spacing_mm ?? 150) / 1000);
    const nx = Math.max(2, Math.min(12, Math.round(wM / px) + 1));
    const ny = Math.max(2, Math.min(12, Math.round(hM / py) + 1));
    const r = Math.max(0.003, dM * 0.5);
    const parts: THREE.BufferGeometry[] = [];
    for (let i = 0; i < nx; i++) {
      const x = -wM * 0.5 + (i / Math.max(1, nx - 1)) * wM;
      parts.push(transformPart(new THREE.CylinderGeometry(r, r, hM, detailed ? 8 : 5), 0, 0, 0, x, 0, r));
    }
    for (let j = 0; j < ny; j++) {
      const y = -hM * 0.5 + (j / Math.max(1, ny - 1)) * hM;
      parts.push(transformPart(new THREE.CylinderGeometry(r, r, wM, detailed ? 8 : 5), 0, 0, Math.PI * 0.5, 0, y, -r));
    }
    return mergeWithCreaseNormals(parts, 40);
  }

  if (prof === "pt_anchorage") {
    const parts: THREE.BufferGeometry[] = [
      new THREE.BoxGeometry(wM, hM, Math.max(0.028, tM)),
      transformPart(new THREE.CylinderGeometry(wM * 0.18, wM * 0.36, Math.max(0.12, lM * 0.65), detailed ? 18 : 8), Math.PI * 0.5, 0, 0, 0, 0, -Math.max(0.06, lM * 0.32)),
      transformPart(new THREE.CylinderGeometry(wM * 0.24, wM * 0.24, 0.045, detailed ? 16 : 8), Math.PI * 0.5, 0, 0, 0, 0, Math.max(0.025, tM)),
    ];
    return mergeWithCreaseNormals(parts, 36);
  }

  if (prof === "waterstop") {
    return buildFilletedSteelShape("WATERSTOP", { dM: tM, bfM: wM, twM: tM, lengthM: lM });
  }

  if (prof === "coupler" || prof === "sleeve_blockout") {
    const segs = vid.toUpperCase().includes("HEX") ? 6 : radial;
    const shp = new THREE.Shape();
    shp.absarc(0, 0, odM * 0.5, 0, Math.PI * 2, false);
    const bore = new THREE.Path();
    bore.absarc(0, 0, Math.min(odM * 0.42, idM * 0.5), 0, Math.PI * 2, true);
    shp.holes.push(bore);
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: detailed, bevelThickness: 0.003, bevelSize: 0.002, curveSegments: segs }), 0, 0, 0, 0, 0, -lM * 0.5);
  }

  if (prof === "bar_chair") {
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.CylinderGeometry(dM * 0.75, dM * 0.75, 0.015, detailed ? 12 : 6), Math.PI * 0.5, 0, 0, 0, 0, hM * 0.45),
    ];
    for (let i = 0; i < 3; i++) {
      const a = (i * Math.PI * 2) / 3;
      const dx = wM * 0.42 * Math.cos(a);
      const dy = wM * 0.42 * Math.sin(a);
      parts.push(
        buildMandrelSweptTube([[0, 0, hM * 0.45], [dx, dy, -hM * 0.45]], Math.max(0.003, dM * 0.22), 0.015, detailed ? 8 : 5),
      );
    }
    return mergeWithCreaseNormals(parts, 38);
  }

  if (prof === "cover_block") {
    return new THREE.CylinderGeometry(wM * 0.36, wM * 0.52, hM, 4);
  }

  if (prof === "precast_embed") {
    const parts: THREE.BufferGeometry[] = [new THREE.BoxGeometry(wM, hM, tM)];
    for (const sx of [-0.3 * wM, 0.3 * wM]) {
      parts.push(transformPart(new THREE.CylinderGeometry(0.008, 0.008, lM, 10), Math.PI * 0.5, 0, 0, sx, 0, -lM * 0.5));
      parts.push(transformPart(new THREE.CylinderGeometry(0.016, 0.016, 0.014, 10), Math.PI * 0.5, 0, 0, sx, 0, -lM));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  return new THREE.BoxGeometry(wM, lM, tM);
}

export function getSharedDetailingGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = detailingGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = DETAILING_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildDetailingBufferGeometry(component, detail));
  DETAILING_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearDetailingGeometryCache(): void {
  for (const geom of DETAILING_GEOMETRY_CACHE.values()) {
    geom.dispose();
  }
  DETAILING_GEOMETRY_CACHE.clear();
}

export function getDetailingGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return {
    cachedGeometries: DETAILING_GEOMETRY_CACHE.size,
    keys: Array.from(DETAILING_GEOMETRY_CACHE.keys()),
  };
}
